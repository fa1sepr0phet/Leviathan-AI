#!/usr/bin/python3 -I
"""Run a single operator-selected project with disposable, bounded build space."""
import engineering_roots as roots
import tempfile
import json
import os
from pathlib import Path
import re
import subprocess
import select
import time
import uuid
from localhttp import ToolError
import sys
BASE=Path(__file__).resolve().parents[1]

def project_root(project):
    roots.identity(project)
    return roots.WORKSPACE/project

def job(request,snapshot=None,output_file=None):
    import trusted_task
    import consent
    name=request['project']
    expected={}
    ctx=trusted_task.JOB.get()
    if ctx and ctx.get('run'):
        with consent.db() as c:
            row=trusted_task.applicable(c,ctx)
            if row:
                expected[name]=trusted_task.binding(c,row,name)
                if not expected[name]:raise ToolError('authorization_declined')
                if request['action'] in ('run','verify_project'):
                    for peer in trusted_task.members(c,row):
                        if peer==name:continue
                        pin=trusted_task.binding(c,row,peer)
                        if pin:
                            trusted_task.decision(c,ctx,consent.RUN,{'project':peer})
                            expected[peer]=pin
    budget=[0,0]
    with tempfile.TemporaryDirectory(dir=BASE/'private',prefix='job-input-') as tmp:
        stage=Path(tmp)
        roots.capture(name,stage/'input',expected.get(name),budget)
        peers=[]
        for i,(peer,pin) in enumerate(expected.items()):
            if peer!=name:
                src=stage/str(i)
                import delivery, hashlib
                key=hashlib.sha256('/'.join((ctx['user'],ctx['chat'],peer)).encode()).hexdigest()
                retained=delivery.CHECKOUTS/(key+'.tar')
                if retained.is_file():
                    if roots.identity(peer)!=pin:raise ToolError('authorization_declined')
                    roots.capture_peer(retained,src,budget)
                else:
                    roots.capture(peer,src,pin,budget)
                peers.append((src,'/projects/'+peer))
        return run_job(request,stage/'input',peers,snapshot,output_file)

def run_job(request,root,peers,snapshot,output_file):
    unit='leviathan-job-'+uuid.uuid4().hex
    cmd=['systemd-run','--unit='+unit,'--user','--pipe','--wait','--quiet','--collect','--service-type=exec',
        '-p','NoNewPrivileges=yes','-p','MemoryMax=4G','-p','MemorySwapMax=0','-p','TasksMax=90',
        '-p','CPUQuota=240%','-p','RuntimeMaxSec=105','-p','LimitFSIZE=268435456',
        '-p','LimitNOFILE=384','-p','LimitCORE=0','-p','UMask=0077',
        '/usr/bin/bwrap','--die-with-parent','--new-session','--unshare-all','--unshare-user','--disable-userns','--cap-drop','ALL',
        '--clearenv','--setenv','HOME','/tmp/home','--setenv','LANG','C.UTF-8','--setenv','PATH',
        '/android/build-tools/36.0.0:/node/bin:/extras:/ts/bin:/kotlin/bin:/powershell:/jdk25/bin:/jadx/bin:/usr/bin:/bin',
        '--setenv','ANDROID_HOME','/android','--setenv','POWERSHELL_TELEMETRY_OPTOUT','1','--setenv','JAVA_HOME','/jdk25',
        '--setenv','GHIDRA_INSTALL_DIR','/ghidra','--setenv','REA_JADX_MCP_JAR','/jadx-mcp.jar',
        '--setenv','XDG_CACHE_HOME','/tmp/cache','--proc','/proc','--dev','/dev',
        '--size','536870912','--tmpfs','/tmp','--dir','/tmp/home','--tmpfs','/run']
    for d in ('bin','lib','lib64','libexec','sbin','share','include'):
        p=Path('/usr')/d
        if p.is_dir():
            cmd+=['--ro-bind',str(p),str(p)]
    for d in ('bin','lib','lib64','sbin'):
        cmd+=['--symlink',os.readlink('/'+d),'/'+d]
    for src,dst in [(BASE/'packages/android','/android'),(BASE/'settings/passwd','/etc/passwd'),(BASE/'settings/group','/etc/group'),(Path('/usr/lib/jvm/java-25-openjdk-amd64'),'/jdk25'),
                    (Path('/etc/java-25-openjdk'),'/etc/java-25-openjdk'),
                    (BASE/'packages/kotlinc','/kotlin'),(BASE/'packages/powershell','/powershell'),
                    (BASE/'packages/typescript/node_modules/typescript','/ts'),(Path('/etc/alternatives'),'/etc/alternatives'),(Path('/etc/java-21-openjdk'),'/etc/java-21-openjdk'),(Path('/etc/ld.so.cache'),'/etc/ld.so.cache'),
                    (BASE/'packages/node-v24.24.0-linux-x64','/node'),(BASE/'packages/debs/usr/bin/rg','/extras/rg'),
                    (BASE/'packages/ghidra/ghidra_12.2_PUBLIC','/ghidra'),(BASE/'packages/jadx','/jadx'),
                    (BASE/'packages/apktool.jar','/apktool.jar'),(BASE/'packages/jadx-mcp.jar','/jadx-mcp.jar'),
                    (BASE/'packages/rea/package','/rea'),(BASE/'bin/inside-job.py','/inside.py'),(BASE/'bin/fileops.py','/helpers/fileops.py'),(root,'/input'),*peers]:
        if not src.exists() and (src.is_relative_to(BASE/'packages') or dst in ('/jdk25','/etc/java-25-openjdk','/etc/java-21-openjdk')):
            continue
        cmd+=['--ro-bind',str(src),dst]
    # Hide any Unix sockets, FIFOs or hardlinked host files a user may have copied.
    # Mount only a vetted ordinary-file tree. Reject special files before any job starts.
    if output_file is not None:
        cmd+=['--bind',str(output_file),'/next.tar']
    if snapshot is not None:cmd+=['--ro-bind',str(snapshot),'/previous.tar']
    cmd+=['--remount-ro','/','--chdir','/tmp','/usr/bin/python3','-I','/inside.py']
    payload=json.dumps(request,ensure_ascii=False).encode()
    if len(payload)>(request.get('chunk_limit',0)*6+12000 if request['action'] in ('write_file','append_file','apply_patch') else 48000):
        raise ToolError('request_too_large')
    import trusted_task
    ctx=trusted_task.JOB.get()
    def check_task():
        if ctx and ctx.get('run'):
            import consent
            with consent.db() as c:
                if trusted_task.applicable(c,ctx):
                    for name in [request['project'], *(dst.removeprefix('/projects/') for _,dst in peers)]:
                        trusted_task.decision(c,ctx,consent.RUN,{'project':name})
    check_task()
    end=time.monotonic()+115
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as proc:
        try:
            proc.stdin.write(payload)
            proc.stdin.close()
            output=bytearray()
            while True:
                check_task()
                remaining=end-time.monotonic()
                if remaining<=0:raise ToolError('execution_timeout')
                if not select.select([proc.stdout],[],[],min(1,remaining))[0]:continue
                chunk=os.read(proc.stdout.fileno(),32768)
                if not chunk:
                    break
                output.extend(chunk)
                if len(output)>120000:
                    raise ToolError('request_too_large')
            if proc.wait(timeout=max(.1,end-time.monotonic())):
                raise ToolError('execution_timeout' if time.monotonic()>end-13 else 'execution_failed')
            return json.loads(output)
        finally:
            if proc.poll() is None:
                proc.kill()
                subprocess.run(['systemctl','--user','stop',unit],timeout=8,
                               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

if __name__=='__main__':
    print(json.dumps(job(json.load(sys.stdin)),indent=2))
