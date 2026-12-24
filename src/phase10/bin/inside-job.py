import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tarfile

def rea(request,work):
    target=(work/request['path']).resolve(strict=True)
    if not target.is_relative_to(work):
        raise ValueError('Target outside project')
    mode=request['mode']
    child=subprocess.Popen(['/node/bin/node','/rea/scripts/rea.mjs','mcp'],stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,cwd=work)
    def send(msg):
        child.stdin.write(json.dumps({'jsonrpc':'2.0',**msg}).encode()+b'\n')
        child.stdin.flush()
    def call(i,method,params):
        send({'id':i,'method':method,'params':params})
        while line:=child.stdout.readline(8_000_000):
            msg=json.loads(line)
            if msg.get('id')==i:
                if 'error' in msg:
                    raise ValueError(str(msg['error'])[:300])
                return msg['result']
        raise ValueError('REA subprocess ended')
    def tool(i,name,args):
        response=call(i,'tools/call',{'name':name,'arguments':args})
        if response.get('isError'):
            raise ValueError(str(response.get('content',''))[:1400])
        return response
    try:
        call(1,'initialize',{'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'Leviathan','version':'1'}})
        send({'method':'notifications/initialized'})
        args={'path':str(target),'detail':'summary'}
        if mode=='javascript':
            name='analyze_javascript_application'
            args={'input_path':str(target),'detail':'summary'}
        elif mode in ('procedures','function','assembly'):
            tool(2,'open_binary',{'path':str(target),'provider_id':'ghidra'})
            name={'procedures':'list_procedures','function':'procedure_pseudo_code','assembly':'procedure_assembly'}[mode]
            args={'detail':'summary'}
            if mode in ('function','assembly'):
                args={'procedure':request['symbol']}
                if mode=='function':
                    args['detail']='complete'
        else:
            name={'artifact':'inspect_artifact','managed':'inspect_managed_artifact','android':'inspect_android_package'}[mode]
        reply=tool(3,name,args)
        return '\n'.join(c.get('text','') for c in reply.get('content',[]))[:8500]
    finally:
        child.terminate()
        try:
            child.wait(timeout=2)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()

def main():
    req=json.load(sys.stdin)
    # Symlinks resolve inside the isolated root, and the source mount is read only.
    work=Path('/tmp/work')
    if Path('/previous.tar').is_file():
        work.mkdir()
        with tarfile.open('/previous.tar','r:') as archive:
            archive.extractall(work,filter='data')
    else:
        shutil.copytree('/input',work,symlinks=True)
    if req['action'] in ('write_file','append_file','read_file','list_files','apply_patch','verify_project'):
        sys.path.insert(0,'/helpers')
        from fileops import operate,verify
        try:result=verify(work,req) if req['action']=='verify_project' else operate(work,req)
        except (ValueError,UnicodeError):return {'error':'invalid_arguments'}
        if 'error' not in result and Path('/next.tar').is_file():
            with tarfile.open('/next.tar','w',dereference=False) as archive:archive.add(work,arcname='.')
        return result
    if req['action']=='export':
        # Use an independent index so an existing dirty or non-Git input is the baseline.
        index=Path('/tmp/export-index')
        ignores=Path('/tmp/export-ignores')
        ignores.write_text('__pycache__/\n.pytest_cache/\n')
        subprocess.run(['/usr/bin/git','init','--bare','--template=',str(index)],
                       check=True,capture_output=True,timeout=10)
        def git(directory,args,**kw):
            cmd=['/usr/bin/git','--no-pager','--git-dir='+str(index),'--work-tree='+str(directory),
                 '-c','core.excludesFile='+str(ignores),*args]
            return subprocess.run(cmd,cwd=directory,stderr=subprocess.DEVNULL,timeout=25,check=True,**kw)
        baseline=Path('/input')
        git(baseline,['add','-A','--','.'],stdout=subprocess.DEVNULL)
        tree=git(baseline,['write-tree'],stdout=subprocess.PIPE,text=True).stdout.strip()
        # The two work trees can have the same sizes and mtimes; bypass stat-cache shortcuts.
        git(work,['read-tree','--empty'],stdout=subprocess.DEVNULL)
        git(work,['add','-A','--','.'],stdout=subprocess.DEVNULL)
        with tempfile.TemporaryFile() as out:
            git(work,['diff','--cached','--binary','--no-ext-diff','--no-textconv',tree,'--','.'],stdout=out)
            if out.tell()>48000:return {'error':'request_too_large'}
            out.seek(0)
            patch=out.read()
        if not patch:return {'error':'no_changes'}
        git(baseline,['apply','--check','--binary','-'],input=patch,stdout=subprocess.DEVNULL)
        import base64
        return {'patch':base64.b64encode(patch).decode('ascii')}
    if req['action']=='analysis_probe':
        import hashlib
        target=(Path('/input')/req['subject']).resolve(strict=True)
        if not target.is_relative_to('/input') or not target.is_file():raise ValueError
        with target.open('rb') as stream:sha=hashlib.file_digest(stream,'sha256').hexdigest()
        with tempfile.TemporaryFile() as out,tempfile.TemporaryFile() as err:
            proc=subprocess.run([str(target),*req['argv']],cwd=work,stdin=subprocess.DEVNULL,stdout=out,stderr=err,timeout=25)
            sizes=out.tell(),err.tell();out.seek(0);err.seek(0)
            return dict(artifact_sha256=sha,exit_code=proc.returncode,stdout=out.read(2048).decode(errors='replace'),stderr=err.read(2048).decode(errors='replace'),truncated=max(sizes)>2048)
    if req['action']=='inspect':
        return {'evidence':rea(req,work)}
    with tempfile.TemporaryFile() as out,tempfile.TemporaryFile() as err:
        p=subprocess.run(['/bin/bash','--noprofile','--norc','-c',req['command']],cwd=work,
                         stdin=subprocess.DEVNULL,stdout=out,stderr=err,timeout=60)
        n=out.tell()
        out.seek(0)
        if Path('/next.tar').is_file():
            with tarfile.open('/next.tar','w',dereference=False) as archive:
                archive.add(work,arcname='.')
        written=err.tell();err.seek(0)
        stdout=out.read(12000).decode(errors='replace');stderr=err.read(12000).decode(errors='replace')
        return {'exit_code':p.returncode,'stdout':stdout,'stderr':stderr,'output':(stdout+'\n'+stderr)[:12000],'truncated':n>12000 or written>12000 or n+written>12000}
try:
    result=main()
except FileNotFoundError:
    result={'error':'file_not_found'}
except subprocess.TimeoutExpired:
    result={'error':'execution_timeout'}
except OSError as exc:
    result={'error':'request_too_large' if exc.errno in (27,28) else 'execution_failed'}
except Exception:
    result={'error':'execution_failed'}
print(json.dumps(result))
