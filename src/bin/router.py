"""Local profile router for the single llama.cpp slot."""
import asyncio
import fcntl
from functools import partial
import hmac
import json
import logging
import os
import signal
import socket

from developer_budget import admit
import aiohttp
from aiohttp import web

from platformlib import (BACKEND_SOCKET, CONTROL_SOCKET, P, ROUTER_SOCKET, STATE,
                         TARGET, atomic, backend_target, boot_default, inventory, key, qualified)

BODY_LIMIT = 2 * 1024 * 1024
QUEUE_LIMIT = 8
QUEUE_SECONDS = 180
LOAD_SECONDS = 180
BACKEND_UNIT = 'leviathan-api.service'
LOG = logging.getLogger('leviathan.router')


class Failure(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code


def error(status, code, message):
    return web.json_response({'error': {'message': message, 'type': code, 'code': code}},
                             status=status)


def unique_fields(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError('Duplicate JSON field')
        result[name] = value
    return result


def invalid_constant(value):
    raise ValueError('Invalid JSON number')


class Backend:
    def __init__(self, client):
        self.client = client
        self.transition = None

    async def unit(self, verb):
        args = ['show', '--property=ActiveState', '--value'] if verb == 'state' else [verb]
        proc = await asyncio.create_subprocess_exec(
            '/usr/bin/systemctl', '--user', *args, BACKEND_UNIT,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), 40)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            raise Failure(503, 'manager_timeout', 'Backend manager timed out.')
        if proc.returncode:
            raise Failure(503, 'manager_failure', 'Backend manager failed. Inspect the API service journal.')
        return out.decode().strip()

    async def alias(self):
        try:
            async with asyncio.timeout(2):
                for path in ('/health', '/v1/models'):
                    async with self.client.get('http://localhost' + path, allow_redirects=False) as response:
                        if response.status != 200:
                            return None
                        data = await response.json()
                    if path == '/health' and data.get('status') != 'ok':
                        return None
                models = data['data']
                return models[0]['id'] if len(models) == 1 else None
        except (aiohttp.ClientError, OSError, TimeoutError, ValueError, KeyError, IndexError):
            return None

    async def ready(self, name):
        try:
            async with asyncio.timeout(LOAD_SECONDS):
                while True:
                    actual = await self.alias()
                    if actual == name:
                        return
                    if actual:
                        raise Failure(503, 'alias_mismatch', 'Backend reported a different model.')
                    if await self.unit('state') in {'inactive', 'failed', 'deactivating'}:
                        reason_path = STATE / 'backend-failure'
                        reason = reason_path.read_text().strip() if reason_path.exists() else ''
                        if reason not in {'RAM admission', 'VRAM admission or safety floor', 'integrity verification'}:
                            reason = 'backend initialization'
                        raise Failure(503, 'load_failed', f'Profile failed during {reason}. Inspect leviathan logs.')
                    await asyncio.sleep(.35)
        except TimeoutError:
            raise Failure(503, 'load_timeout', 'Backend readiness timed out.')

    async def load(self, name):
        qualified(name)
        await self.unit('stop')  # synchronous completion includes teardown of the entire cgroup
        atomic(TARGET, name + '\n')
        await self.unit('start')
        await self.ready(name)

    async def ensure(self, name):
        try:
            qualified(name)
        except (ValueError, KeyError, OSError):
            raise Failure(503, 'integrity_failure', 'Requested profile failed qualification or inventory checks.')
        old = await self.alias()
        if old == name:
            return
        self.transition = name
        try:
            # Adopt a healthy in-flight boot/start instead of replacing it.
            if old is None and backend_target() == name and await self.unit('state') in {'active', 'activating'}:
                await self.ready(name)
            else:
                await self.load(name)
        except (Failure, OSError, ValueError) as exc:
            LOG.warning('profile load failed target=%s', name)
            await self.unit('stop')
            if old and old != name:
                try:
                    self.transition = old
                    await self.load(old)
                    LOG.info('restored previous profile=%s', old)
                except (Failure, ValueError, OSError):
                    await self.unit('stop')
                    LOG.error('previous profile recovery failed profile=%s', old)
            if isinstance(exc, Failure):
                raise
            raise Failure(503, 'load_failed', 'Profile could not be loaded. Inspect the API service journal.')
        finally:
            self.transition = None


class Router:
    def __init__(self, backend, secret):
        self.backend = backend
        self.auth = ('Bearer ' + secret).encode()
        self.lock = asyncio.Lock()  # asyncio guarantees FIFO for waiting acquisitions
        self.queued = 0
        self.readers = 0
        self.requested = None
        self.inferring = False
        self.jobs = set()
        self.closing = False

    async def handle(self, request, *, admin=False):
        path = request.raw_path
        method = request.method
        try:
            if method == 'GET' and path == '/health':
                return web.json_response({'status': 'ok'})
            supplied = request.headers.getall('Authorization', [])
            if len(supplied) != 1 or not hmac.compare_digest(self.auth, supplied[0].encode()):
                return error(401, 'invalid_api_key', 'Valid bearer authentication is required.')
            if method == 'GET' and path == '/v1/models':
                return web.json_response({'object': 'list', 'data': [
                    {'id': n, 'object': 'model', 'created': 0, 'owned_by': 'leviathan', 'connection_type': 'local'}
                    for n in inventory()]})
            if method == 'GET' and path == '/status' and admin:
                return web.json_response(dict(boot_default=boot_default(), active=await self.backend.alias(),
                    requested=self.requested, transition=self.backend.transition,
                    active_requests=int(self.inferring), queued_requests=self.queued))
            control = admin and path in {'/switch', '/ensure'}
            if method != 'POST' or not (path == '/v1/chat/completions' or control):
                return error(404, 'unknown_endpoint', 'Unknown API endpoint.')
            if self.closing or self.queued >= QUEUE_LIMIT or self.readers >= QUEUE_LIMIT:
                return error(429, 'queue_full', 'Service busy. Retry later.')
            if request.content_type != 'application/json' or 'Content-Encoding' in request.headers:
                return error(415, 'invalid_encoding', 'Send an uncompressed application/json body.')
            if (request.content_length or 0) > BODY_LIMIT:
                return error(413, 'body_too_large', 'Request exceeds 2 MiB.')
            self.readers += 1
            try:
                async with asyncio.timeout(10):
                    raw = await request.read()
                data = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_fields, parse_constant=invalid_constant)
                if not isinstance(data, dict):
                    raise ValueError()
                name = data.get('model')
                if not isinstance(name, str) or name not in inventory():
                    return error(400, 'invalid_model', 'Unknown or unavailable qualified profile.')
                if not control and (not isinstance(data.get('messages'), list) or not data['messages']
                                    or not all(isinstance(m, dict) and isinstance(m.get('role'), str)
                                               for m in data['messages'])
                                    or not isinstance(data.get('stream', False), bool)):
                    return error(400, 'invalid_request', 'Supply chat messages and a boolean stream option.')
                del data
            finally:
                self.readers -= 1
            if self.queued >= QUEUE_LIMIT:
                return error(429, 'queue_full', 'Service busy. Retry later.')
            self.queued += 1
            try:
                async with asyncio.timeout(QUEUE_SECONDS):
                    await self.lock.acquire()
            except TimeoutError:
                raise Failure(503, 'queue_timeout', 'Timed out waiting for the inference slot.')
            finally:
                self.queued -= 1
            disconnected = asyncio.Event()
            job = asyncio.create_task(self.owned(request, path, name, raw, control, disconnected))
            self.jobs.add(job)
            job.add_done_callback(self.finished)
            try:
                return await asyncio.shield(job)
            except asyncio.CancelledError:
                disconnected.set()
                raise
        except web.HTTPRequestEntityTooLarge:
            return error(413, 'body_too_large', 'Request exceeds 2 MiB.')
        except Failure as exc:
            return error(exc.status, exc.code, str(exc))
        except (ValueError, UnicodeError, RecursionError):
            return error(400, 'invalid_json', 'Invalid request JSON.')
        except TimeoutError:
            return error(408, 'request_timeout', 'Request timed out.')
        except Exception:
            LOG.error('request failed')
            return error(503, 'service_error', 'Local service unavailable.')

    def finished(self, job):
        self.jobs.discard(job)
        if not job.cancelled():
            job.exception()  # retrieve an exception even when the HTTP peer has left

    async def owned(self, request, path, name, raw, control, disconnected):
        self.requested = name
        try:
            if self.closing:
                raise Failure(503, 'shutting_down', 'Router is shutting down.')
            if path == '/ensure':
                name = await self.backend.alias() or name
            await self.backend.ensure(name)
            if disconnected.is_set():
                return web.Response(status=499)
            if control:
                if path == '/switch':
                    atomic(P / 'config/selected', name + '\n')
                return web.json_response({'active': name})
            self.inferring = True
            if name=='developer':
                body=json.loads(raw)
                if body.pop('leviathan_development_task',False) is True:
                    allocation,problem=await admit(self.backend.client,body,qualified(name)['context'])
                    if problem:return error(422,'development_context_budget',problem)
                    LOG.info('Developer prompt_tokens=%d output_budget=%d',*allocation)
                    raw=json.dumps(body,ensure_ascii=False).encode()
            return await self.forward(request, raw, disconnected)
        finally:
            self.inferring = False
            self.requested = None
            self.lock.release()

    async def forward(self, request, raw, disconnected):
        downstream = None
        try:
            async with self.backend.client.post('http://localhost/v1/chat/completions', data=raw,
                    headers={'Content-Type': 'application/json'}, allow_redirects=False) as upstream:
                downstream = web.StreamResponse(status=upstream.status, headers={
                    'Content-Type': upstream.headers.get('Content-Type', 'application/octet-stream'),
                    'Cache-Control': 'no-store'})
                if not disconnected.is_set():
                    try:
                        await downstream.prepare(request)
                    except (OSError, RuntimeError):
                        disconnected.set()
                # Drain an admitted generation after disconnect. EOF owns the slot, including
                # the interval after [DONE]. Do not race asynchronous llama.cpp cancellation.
                async for chunk in upstream.content.iter_any():
                    if not disconnected.is_set():
                        try:
                            async with asyncio.timeout(15):
                                await downstream.write(chunk)
                        except (OSError, RuntimeError, TimeoutError):
                            disconnected.set()
                            if request.transport:
                                request.transport.abort()
                return downstream
        except (OSError, TimeoutError, aiohttp.ClientError):
            if downstream is not None and downstream.prepared:
                if request.transport:
                    request.transport.abort()  # never manufacture a successful stream ending
                return downstream
            raise Failure(502, 'backend_unavailable', 'Backend connection failed during inference.')


async def serve():
    os.umask(0o077)
    with (STATE / 'router.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        credential = key()
        async with aiohttp.ClientSession(connector=aiohttp.UnixConnector(path=str(BACKEND_SOCKET)),
                timeout=aiohttp.ClientTimeout(total=1800, sock_connect=3, sock_read=600),
                headers={'Authorization': 'Bearer ' + credential},
                trust_env=False, auto_decompress=False, skip_auto_headers={'Accept-Encoding'}) as client:
            router = Router(Backend(client), credential)
            runners = []
            stop = asyncio.Event()
            for sig in (signal.SIGTERM, signal.SIGINT):
                asyncio.get_running_loop().add_signal_handler(sig, stop.set)
            try:
                for path in (CONTROL_SOCKET, ROUTER_SOCKET):
                    app = web.Application(client_max_size=BODY_LIMIT)
                    app.router.add_route('*', '/{tail:.*}', partial(router.handle, admin=path == CONTROL_SOCKET))
                    runner = web.AppRunner(app, access_log=None, handler_cancellation=True,
                                           auto_decompress=False, tcp_keepalive=False, keepalive_timeout=10, max_headers=40,
                                           max_field_size=8192, shutdown_timeout=2240)
                    await runner.setup()
                    runners.append(runner)
                    if path.is_socket():
                        path.unlink()
                    await web.UnixSite(runner, str(path), backlog=32).start()
                await web.TCPSite(runners[-1], '127.0.0.1', 8080, backlog=32).start()
                notify = os.environ.get('NOTIFY_SOCKET')
                if notify:
                    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
                        s.sendto(b'READY=1', notify.replace('@', '\0', 1) if notify.startswith('@') else notify)
                await stop.wait()
            finally:
                router.closing = True
                await asyncio.gather(*(runner.cleanup() for runner in runners))
                if router.jobs:
                    await asyncio.gather(*tuple(router.jobs), return_exceptions=True)
                for path in (CONTROL_SOCKET, ROUTER_SOCKET):
                    if path.is_socket():
                        path.unlink()


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(name)s %(message)s')
    logging.getLogger('aiohttp.server').disabled = True  # parser diagnostics may contain wire data
    asyncio.run(serve())
