"""Public IPv4 HTTPS only. Connect to exactly the address that passed validation."""
import asyncio
import ipaddress
import os
import re
import socket
import sys
from urllib.parse import urlsplit
from localhttp import ToolError

ENGINES = {'www.google.com', 'www.bing.com', 'search.brave.com', 'html.duckduckgo.com',
           'duckduckgo.com', 'en.wikipedia.org', 'www.google.com.hk', 'en.wikimedia.org',
           'api.github.com', 'www.startpage.com', 'en.wikipedia.org'}
HOST = re.compile(r'(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}\Z')

def domain(url):
    if len(url) > 2048 or any(ord(c) <= 32 or ord(c) >= 127 for c in url) or '\\' in url:
        raise ToolError('destination_not_allowed')
    try:
        u = urlsplit(url)
    except ValueError:
        raise ToolError('destination_not_allowed') from None
    h = u.hostname or ''
    if u.scheme != 'https' or not HOST.fullmatch(h) or u.netloc.lower() not in {h, h + ':443'}:
        raise ToolError('destination_not_allowed')
    return h

def resolve(host):
    try:
        ips = [r[4][0] for r in socket.getaddrinfo(host,443,socket.AF_INET,socket.SOCK_STREAM)]
    except OSError:
        raise ToolError('upstream_unavailable') from None
    if not ips:raise ToolError('upstream_unavailable')
    for value in ips:
        ip = ipaddress.ip_address(value)
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise ToolError('destination_not_allowed')
    return ips[0]

async def tunnel(reader, writer):
    upstream = None
    try:
        async with asyncio.timeout(16):
            head = await reader.readuntil(b'\r\n\r\n')
            method, target, _ = head.split(b'\r\n')[0].decode('ascii').split()
            if method != 'CONNECT' or target not in {h + ':443' for h in ENGINES}:
                raise ValueError('Destination denied')
            ip = await asyncio.to_thread(resolve,target[:-4])
            remote, upstream = await asyncio.open_connection(ip,443)
            writer.write(b'HTTP/1.1 200 Connection Established\r\n\r\n')
            await writer.drain()

            async def relay(src,dst,limit):
                while data := await src.read(65536):
                    limit -= len(data)
                    if limit < 0:
                        raise ValueError('Transfer limit')
                    dst.write(data)
                    await dst.drain()
                if dst.can_write_eof():
                    dst.write_eof()
            async with asyncio.TaskGroup() as group:
                group.create_task(relay(reader,upstream,128*1024))
                group.create_task(relay(remote,writer,4*1024*1024))
    except (Exception, asyncio.CancelledError):
        pass
    finally:
        writer.close()
        if upstream:
            upstream.close()

async def main(path):
    if os.path.exists(path):
        os.unlink(path)
    server = await asyncio.start_unix_server(tunnel,path,limit=8192)
    async with server:
        await server.serve_forever()

if __name__ == '__main__':
    asyncio.run(main(sys.argv[1]))
