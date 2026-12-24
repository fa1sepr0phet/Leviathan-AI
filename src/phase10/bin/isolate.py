#!/usr/bin/python3 -I
import errno
import os
import socket
import stat
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parents[1]
IPC = BASE/'ipc'
PKG = BASE/'packages'
BACKEND = Path('@ROOT@/runtime/llama-fc35562-cpu')

def clear_stale_listener(name):
    paths = {'embed': IPC/'embedding/s.sock', 'searx': IPC/'engine/search.sock'}
    path = paths[name]
    parent = path.parent.stat()
    if path.parent.resolve() != path.parent or parent.st_uid != os.getuid() or parent.st_mode & 0o077:
        raise RuntimeError('Unexpected socket directory ownership or permissions')
    try:
        entry = path.lstat()
    except FileNotFoundError:
        return
    if not stat.S_ISSOCK(entry.st_mode) or entry.st_uid != os.getuid():
        raise RuntimeError('Unexpected object at the service socket path')
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(1)
        error = client.connect_ex(str(path))
    if error != errno.ECONNREFUSED:
        raise RuntimeError('Service socket is live or cannot be classified as stale')
    if not os.path.samestat(entry, path.lstat()):
        raise RuntimeError('Service socket changed during startup')
    path.unlink()

def namespace(kind):
    cmd = ['/usr/bin/bwrap','--die-with-parent','--new-session','--unshare-all','--cap-drop','ALL',
           '--proc','/proc','--dev','/dev','--size','536870912','--tmpfs','/tmp','--tmpfs','/run',
           '--clearenv','--setenv','HOME','/tmp','--setenv','LANG','C.UTF-8','--setenv','PATH','/usr/bin:/bin',
           '--ro-bind','/usr','/usr','--chdir','/tmp']
    for name in ('bin','lib','lib64','sbin'):
        cmd += ['--symlink',os.readlink('/'+name),'/'+name]
    def mount(src,dst,write=False):
        cmd.extend(['--bind' if write else '--ro-bind',str(src),str(dst)])
    for f in ('ld.so.cache','localtime','passwd','group','nsswitch.conf'):
        mount('/etc/'+f,'/etc/'+f)
    if kind in ('egress','research'):
        cmd += ['--share-net']
        for f in ('ssl/certs','resolv.conf','hosts','ca-certificates'):
            if Path('/etc',f).exists():
                mount('/etc/'+f,'/etc/'+f)
        mount(BASE/'bin','/app')
        if kind=='egress':
            mount(IPC/'egress','/out',True)
            return cmd+['/usr/bin/python3','-B','/app/netguard.py','/out/proxy.sock']
        mount(IPC/'engine','/engine')
        mount(IPC/"approval","/approval")
        mount(IPC/"render","/render")
        mount(IPC/'ui','/ui',True)
        return cmd+['/usr/bin/python3','-B','/app/research.py']
    if kind=='documents':
        mount(BASE/'bin','/app')
        mount(IPC/'documents','/docs',True)
        return cmd+['/usr/bin/python3','-B','/app/documents.py']
    if kind.startswith('pg'):
        for f in ('lib/postgresql','share/postgresql'):
            mount(PKG/'debs/usr'/f,'/pgdist/usr/'+f)
        mount(BASE/'state/pg','/data',True)
        mount(IPC/'vector','/pg',True)
        binpath='/pgdist/usr/lib/postgresql/18/bin/'
        if kind=='pg-bootstrap':
            return cmd+[binpath+'postgres','--single','-D','/data','postgres']
        if kind=='pg-init':
            return cmd+[binpath+'initdb','-D','/data','-L','/pgdist/usr/share/postgresql/18','--username=maintenance','--no-locale','--encoding=UTF8','--auth-local=trust','--auth-host=reject']
        if kind=='pg-sql':
            return cmd+[binpath+'psql','-v','ON_ERROR_STOP=1','-h','/pg','-U','maintenance','postgres']
        return cmd+[binpath+'postgres','-D','/data','-k','/pg','-c','listen_addresses=','-c','log_statement=none','-c','log_min_error_statement=panic','-c','max_connections=32']
    if kind=='embed':
        mount(BACKEND,'/llama')
        mount(PKG/'embedding','/model')
        mount(IPC/'embedding','/emb',True)
        return cmd+['--setenv','LD_LIBRARY_PATH','/llama','/llama/llama-server','--model','/model/minilm.gguf',
                    '--alias','minilm','--embeddings','--pooling','mean','--host','/emb/s.sock','--offline','--no-agent',
                    '--no-ui','--no-ui-mcp-proxy','--no-mmproj','--device','none','-t','3','-c','2048','-b','512','-ub','512','-np','1','--log-disable']
    raise ValueError('Unknown service')

if __name__=='__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'clear-stale-listener':
        clear_stale_listener(sys.argv[2])
        sys.exit(0)
    argv=namespace(sys.argv[1])
    os.execv(argv[0],argv)
