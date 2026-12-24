#!/usr/bin/python3
import fcntl,signal,socket,stat,sys,time
from platformlib import *
from gpu import Device,Memory
import ctypes
os.umask(0o077)
kind=sys.argv[1]
base=BACKEND_SOCKET.parent if kind=='api' else R/'ipc'/kind
base.mkdir(mode=0o700,exist_ok=True)
sock=base/'s.sock'
lock=(STATE/(kind+'.lock')).open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
children=[]
stopping=False
def stop(sig,frame):
    global stopping
    stopping=True
signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
def run(cmd,env=None):
    child=subprocess.Popen(cmd,env=env,stdin=subprocess.DEVNULL);children.append(child);return child
def free(dev):
    mem=Memory();dev.call('MemoryInfo',ctypes.byref(mem));return mem.free/2**20
def service():
    # A stopped instance may leave its own socket inode behind.
    if base.resolve() != base or base.stat().st_uid != os.getuid() or base.stat().st_mode & 0o077:
        raise ValueError('Unsafe service socket directory')
    if os.path.lexists(sock):
        info=sock.lstat()
        if not stat.S_ISSOCK(info.st_mode) or info.st_uid!=os.getuid():
            raise ValueError('Unsafe service socket entry')
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as probe:
            try:probe.connect(str(sock))
            except ConnectionRefusedError:pass
            else:raise ValueError('Service socket is already in use')
        if sock.lstat().st_ino!=info.st_ino:raise ValueError('Service socket changed')
        sock.unlink()
    safe_env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','HOME':'/tmp','PYTHONDONTWRITEBYTECODE':'1','OMP_DYNAMIC':'FALSE','TZ':'UTC'}
    dev=None
    if kind=='api':
        (STATE/'backend-failure').unlink(missing_ok=True)
        testing=len(sys.argv)==3
        cfg=read(Path(sys.argv[2])) if testing else qualified(backend_target())
        model=next(m for m in read(P/'config/models.json') if m['id']==cfg['model'])
        backend=R/('llama-fc35562-'+cfg['backend'])
        expected=read(backend/'sha256.json')
        for f,h in expected.items():
            if digest(backend/f)!=h:raise ValueError(f'Runtime checksum failed: {f}')
        for f,h in read(P/'config'/('host-'+cfg['backend']+'.json')).items():
            if digest(f)!=h:raise ValueError('Host library changed; requalify this profile: '+f)
        modelpath=Path(model['path'])
        if digest(modelpath)!=model['sha256']:raise ValueError('Model checksum failed: '+str(modelpath))
        if int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:')))<cfg['min_available_mib']*1024:raise ValueError('Insufficient available host memory for this profile')
        reserve=cfg.get('vram_reserve',1536)
        cores=cfg['cores']
        generation_cores=cfg.get('generation_cores',cores)
        prefill_cores=cfg.get('prefill_cores',cores)

        for label,pool in (
            ('process',cores),
            ('generation',generation_cores),
            ('prefill',prefill_cores)
        ):
            if not pool or len(pool)!=len(set(pool)):
                raise ValueError(f'Invalid {label} CPU pool')
            if not set(pool).issubset(os.sched_getaffinity(0)):
                raise ValueError(f'{label} CPU pool contains unavailable CPUs')

        if not set(generation_cores).issubset(cores):
            raise ValueError('Generation cores outside process affinity')
        if not set(prefill_cores).issubset(cores):
            raise ValueError('Prefill cores outside process affinity')

        mask=','.join(map(str,cores))
        ngpu=cfg['backend']=='cuda'
        if ngpu:
            dev=Device();dev.stock()
            if free(dev)<cfg['expected_MiB']+reserve:raise ValueError(f'Insufficient free VRAM for {cfg["name"]}: need {cfg["expected_MiB"]+reserve} MiB')
        argv=[str(backend/'llama-server'),'-m',str(modelpath),'--alias',cfg['name'],'--host',str(sock),'--api-key-file',str(P/'config/api.key'),'-np','1','-c',str(cfg['context']),'-b',str(cfg['batch']),'-ub',str(cfg['microbatch']),'-t',str(len(generation_cores)),'-tb',str(len(prefill_cores)),'--cpu-mask',hex(sum(1<<i for i in generation_cores)),'--cpu-strict','1','-ctk',cfg['kv'],'-ctv',cfg['kv'],'-fa',cfg['flash'],'--fit','off','--offline','--no-agent','--no-ui','--no-ui-mcp-proxy','--no-mmproj','--no-context-shift','--cache-prompt','--cache-ram',str(cfg.get('cache_ram',512)),'--sleep-idle-seconds','-1','--threads-http','3','--jinja','--reasoning',cfg.get('reasoning_mode','on' if cfg.get('thinking',False) else 'off'),'--temp',str(cfg.get('temperature',0)),'--seed','42','--cors-origins','http://127.0.0.1:3000','--no-warmup','--no-slots']
        for param,flag in (
            ('top_p','--top-p'),
            ('top_k','--top-k'),
            ('min_p','--min-p'),
            ('repeat_penalty','--repeat-penalty'),
        ):
            if param in cfg:
                argv += [flag,str(cfg[param])]
        for param,flag in (
            ('reasoning_budget','--reasoning-budget'),
            ('reasoning_format','--reasoning-format'),
            ('reasoning_effort','--reasoning-effort'),
        ):
            if param in cfg:
                argv += [flag,str(cfg[param])]
        if 'load_mode' in cfg:
            argv+=['--load-mode',cfg['load_mode']]
        if testing and cfg.get('startup_audit'):argv+=['--verbosity','5']
        if ngpu:
            argv+=['-ngl',str(cfg.get('gpu_layers',99))]
            if cfg['model'] in ('moe','coder-moe'):argv+=['--n-cpu-moe',str(cfg.get('cpu_moe',25))]
            else:argv+=['-ot','^token_embd.weight$=CUDA0']
        else:argv+=['--device','none','-ngl','0']
        ns=namespace([backend,modelpath,P/'config/api.key'],[base],ngpu)
        if 'prefill_cores' in cfg or 'generation_cores' in cfg:
            argv+=['--cpu-mask-batch',
                   hex(sum(1<<i for i in prefill_cores)),
                   '--cpu-strict-batch','1']

        proc=run(['/usr/bin/taskset','-c',mask]+ns+['--setenv','LD_LIBRARY_PATH',str(backend),'--setenv','OMP_NUM_THREADS',str(len(generation_cores)),'--setenv','OMP_PLACES',','.join('{%d}'%i for i in generation_cores),'--setenv','OMP_PROC_BIND','close']+argv,safe_env)
    else:
        v=R/'webui-0.14.0';py=R/'python-3.12.12'
        config=P/'config'
        inputs=[config/name for name in ('webui.json','api.key','ui-signing.key')]
        if not (P/'installed.json').exists():inputs.append(config/'owner-initial-password')
        phase10=Path('@ROOT@/phase10/ipc')
        tool_sockets=[phase10/name for name in ('ui','embedding','documents','workspace','vector')]
        ns=namespace([v,py,R/'ipc/api',P/'bin/web-inner.sh',P/'bin/web-app.py',*inputs,*tool_sockets],[P/'conversations',P/'knowledge',base])
        proc=run(ns+[str(P/'bin/web-inner.sh')],safe_env)
        port=3000
    end=time.monotonic()+150
    while not stopping and not sock.is_socket():
        if proc.poll() is not None:raise RuntimeError(f'{kind} exited before opening socket ({proc.returncode})')
        if dev and free(dev)<reserve:raise ValueError('VRAM floor during startup')
        if time.monotonic()>end:raise RuntimeError('Timed out waiting for application socket')
        time.sleep(.1)
    if stopping:return 0
    if kind=='web':
        run(['/usr/bin/socat',f'TCP4-LISTEN:{port},bind=127.0.0.1,reuseaddr,fork',f'UNIX-CONNECT:{sock}'])
    while not stopping:
        if any(p.poll() is not None for p in children):raise RuntimeError(f'{kind} child stopped unexpectedly')
        if dev and free(dev)<reserve:raise ValueError(f'Free VRAM below {reserve} MiB. Close competing GPU programs before restarting.')
        time.sleep(.1)
    return 0
try:
    sys.exit(service())
except (ValueError,FileNotFoundError) as exc:
    if kind=='api':
        message=str(exc)
        reason=('VRAM admission or safety floor' if 'VRAM' in message else
                'RAM admission' if 'host memory' in message else
                'integrity verification' if any(x in message for x in ('integrity','checksum','library','inventory')) else
                'backend initialization')
        atomic(STATE/'backend-failure',reason+'\n')
    print(str(exc),file=sys.stderr,flush=True);sys.exit(75)
finally:
    # Ask the actual application inside the PID namespace to drain and exit.
    if stopping and children and children[0].poll() is None:
        todo=[children[0].pid]; app=None
        while todo:
            pid=todo.pop()
            try:
                procdir=Path('/proc')/str(pid)
                name=(procdir/'comm').read_text().strip()
                cmd=(procdir/'cmdline').read_bytes().split(b'\0')
                if name=='llama-server' or (name.startswith('python') and os.fsencode(P/'bin/web-app.py') in cmd):app=pid;break
                todo.extend(map(int,(procdir/'task'/str(pid)/'children').read_text().split()))
            except (OSError,ValueError):continue
        if app:
            try:
                os.kill(app, signal.SIGINT if kind=='api' else signal.SIGTERM)
                children[0].wait(timeout=15)
                print(kind+' graceful application exit',flush=True)
            except (ProcessLookupError,subprocess.TimeoutExpired):pass
    for p in reversed(children):
        if p.poll() is None:p.terminate()
    for p in children:
        try:p.wait(timeout=15)
        except subprocess.TimeoutExpired:p.kill();p.wait()
