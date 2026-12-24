import hashlib
import http.client
import http.server
import json
import os
import re
import secrets
import socket
import socketserver
import subprocess
import sys
from pathlib import Path

ERRORS = {
    'offset_conflict': (409,'The current byte count differs. Read the file size before retrying an append.'),
    'invalid_arguments': (422, 'Check the tool schema, required fields, types and limits.'),
    'authorization_declined': (403, 'Permission was denied or revoked. Stop this operation and ask the operator.'),
    'authorization_expired': (403, 'Approval expired. Ask the operator to renew it before retrying.'),
    'authorization_unavailable': (503, 'The approval service or desktop is unavailable. Ask the operator.'),
    'unsupported_operation': (404, 'Use an operation offered by this tool.'),
    'destination_not_allowed': (403, 'Use a permitted public HTTPS destination. Cross-host redirects require a separate request.'),
    'project_exists': (409, 'The project identifier already exists. Ask the operator to authorize that workspace or select a new identifier.'),
    'no_changes': (409, 'There are no exportable changes relative to the project input. Check that the work used a retained checkout.'),
    'checkout_not_found': (409, 'Run the work in a retained checkout in this chat before exporting.'),
    'workspace_not_found': (404, 'Use the exact existing top-level workspace folder named by the operator.'),
    'file_not_found': (404, 'Check the relative path in the selected workspace or the public document URL.'),
    'request_too_large': (413, 'Reduce the input, project, or generated workspace size and retry.'),
    'upstream_unavailable': (502, 'The upstream service could not return usable data. Try another authorized source.'),
    'execution_timeout': (504, 'The operation timed out. Reduce the work per call.'),
    'execution_failed': (422, 'The sandbox or analysis job failed. Check the selected operation, inputs and resource limits.'),
    'internal_service_error': (500, 'The tool service failed. Give the operator the request ID.'),
}

class ToolError(ValueError):
    def __init__(self,code,message=None):
        self.code=code
        self.message=message or ERRORS[code][1]
        super().__init__(self.message)

class Connection(http.client.HTTPConnection):
    def __init__(self,path,timeout=45):
        super().__init__('localhost',timeout=timeout)
        self.path=str(path)
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)

def post(path,url,data):
    dependency='authorization_unavailable' if url=='/approve' else 'upstream_unavailable'
    conn=Connection(path,timeout=110)
    try:
        conn.request('POST',url,json.dumps(data).encode(),{'Content-Type':'application/json'})
        r=conn.getresponse()
        raw=r.read(2_000_001)
        if len(raw)>2_000_000:
            raise ToolError('request_too_large')
        obj=json.loads(raw)
        if r.status!=200:
            error=obj.get('error') if isinstance(obj,dict) else None
            code=error.get('code') if isinstance(error,dict) else None
            raise ToolError(code if isinstance(code,str) and code in ERRORS else dependency)
        return obj
    except (OSError,http.client.HTTPException,json.JSONDecodeError) as e:
        raise ToolError(dependency) from e
    finally:
        conn.close()

def fields(data,required,optional=()):
    if not isinstance(data,dict) or not set(required)<=data.keys() or data.keys()-set(required)-set(optional):
        raise ToolError('invalid_arguments','Expected fields: '+', '.join(required)+('. Optional: '+', '.join(optional) if optional else '')+'.')

def chat_context(headers):
    user=headers.get('X-Leviathan-User','')
    chat=headers.get('X-Leviathan-Chat','')
    uuid=r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}'
    if re.fullmatch(uuid,user) and re.fullmatch(r'(?:local|temporary):[A-Za-z0-9_-]{1,128}:'+uuid,chat):
        chat='temp.'+hashlib.sha256(chat.encode()).hexdigest()
    if re.fullmatch(uuid,user) and (re.fullmatch(uuid,chat) or re.fullmatch(r'temp\.[0-9a-f]{64}',chat)):
        run=headers.get('X-Leviathan-Run','')
        return {'user':user.lower(),'chat':chat.lower(),**({'run':run.lower()} if re.fullmatch(uuid,run) else {})}
    return {}

class Handler(http.server.BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(15)
    def log_message(self,*args):
        pass
    def read_body(self,limit):
        if self.headers.get('Transfer-Encoding'):
            raise ToolError('invalid_arguments')
        try:n=int(self.headers.get('Content-Length','-1'))
        except ValueError:raise ToolError('invalid_arguments') from None
        if n<0:raise ToolError('invalid_arguments')
        if n>limit:raise ToolError('request_too_large',f'JSON request exceeds {limit} bytes. Split the payload.')
        data=self.rfile.read(n)
        if len(data)!=n:raise ToolError('invalid_arguments')
        return data
    def respond(self,data,code=200):
        body=json.dumps(data,ensure_ascii=True).encode()
        self.send_response(code)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(body)
    def do_POST(self):
        try:
            data=json.loads(self.read_body(self.body_limit() if hasattr(self,"body_limit") else 48000))
            if not isinstance(data,dict):raise ToolError('invalid_arguments')
            self.respond(self.action(self.path,data))
            return
        except ToolError as exc:
            code,message=exc.code,exc.message
        except (UnicodeError,json.JSONDecodeError,RecursionError):
            code='invalid_arguments';message=ERRORS[code][1]
        except (TimeoutError,subprocess.TimeoutExpired):
            code='execution_timeout';message=ERRORS[code][1]
        except Exception:
            code='internal_service_error';message=ERRORS[code][1]
        rid=secrets.token_hex(6)
        print(f'tool_error request={rid} code={code}',file=sys.stderr,flush=True)
        try:self.respond({'error':{'code':code,'message':message,'request_id':rid}},ERRORS[code][0])
        except (BrokenPipeError,ConnectionResetError):pass

def serve(path,handler,parallel=False):
    path=Path(path)
    if path.is_socket():path.unlink()
    os.umask(0o077)
    server_type=socketserver.ThreadingUnixStreamServer if parallel else socketserver.UnixStreamServer
    with server_type(str(path),handler) as server:
        server.serve_forever()
