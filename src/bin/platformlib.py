import hashlib,json,os,subprocess,tempfile,urllib.request
from pathlib import Path
P=Path('@ROOT@')
R=P/'runtime'; STATE=R/'state'
def read(path):return json.loads(path.read_text())
def atomic(path,data):
    with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as stream:
        tmp=Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(tmp,path)
            directory=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(directory)
            finally:os.close(directory)
        finally:tmp.unlink(missing_ok=True)
def profile(name):
    if name not in PROFILE_NAMES:raise ValueError('Unknown profile: '+name)
    return read(P/'profiles'/(name+'.json'))
def digest(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def namespace(ro=(),rw=(),gpu=False):
    # No host home, desktop sockets, host network or writable system tree.
    a=['/usr/bin/bwrap','--die-with-parent','--new-session','--unshare-net','--unshare-pid','--unshare-ipc','--unshare-uts','--proc','/proc','--dev','/dev','--tmpfs','/tmp','--tmpfs','/run','--ro-bind','/usr','/usr','--ro-bind','/sys','/sys']
    for s in ['lib','lib64','bin','sbin']:a+=['--symlink',os.readlink('/'+s),'/'+s]
    for f in ['ld.so.cache','passwd','group','localtime','hosts','nsswitch.conf','ssl']:
        path='/etc/'+f;a+=['--ro-bind',path,path]
    if gpu:
        for f in Path('/dev').glob('nvidia*'):
            if f.is_char_device():a+=['--dev-bind',str(f),str(f)]
    for flag,items in [('--ro-bind',ro),('--bind',rw)]:
        for p in items:a+=[flag,str(p),str(p)]
    return a+['--chdir','/tmp']
def key():return (P/'config/api.key').read_text().strip()
def api(path,data=None,timeout=10):
    req=urllib.request.Request('http://127.0.0.1:8080'+path,data=json.dumps(data).encode() if data is not None else None,headers={'Authorization':'Bearer '+key(),'Content-Type':'application/json'})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=timeout) as res:return json.load(res)

PROFILE_NAMES = ('unleashed', 'unleashed-fast', 'daily', 'extended', 'turbo', 'precision', 'cpu', 'developer')
BACKEND_SOCKET = R / 'ipc/backend/s.sock'
ROUTER_SOCKET = R / 'ipc/api/s.sock'
CONTROL_SOCKET = STATE / 'router-control.sock'
TARGET = Path('/run/user') / str(os.getuid()) / 'leviathan-backend-target'

def boot_default():
    return (P / 'config/selected').read_text().strip()

def backend_target():
    try:
        return TARGET.read_text().strip()
    except FileNotFoundError:
        return boot_default()

def qualified(name):
    if name not in PROFILE_NAMES:
        raise ValueError('Unknown profile')
    path = P / 'profiles' / (name + '.json')
    raw = path.read_bytes()
    registry = read(P / 'config/qualified.json')
    expected = read(P / 'config/production-manifest.json')['profiles'].get(name)
    cfg = json.loads(raw)
    if (cfg.get('qualified') is not True or cfg.get('name') != name
            or expected != registry.get(name) or expected != hashlib.sha256(raw).hexdigest()):
        raise ValueError('Profile integrity check failed')
    model = next((m for m in read(P / 'config/models.json') if m['id'] == cfg['model']), None)
    if not model or Path(model['path']).stat().st_size != model['bytes']:
        raise ValueError('Model inventory check failed')
    return cfg

def inventory():
    valid = {}
    for name in PROFILE_NAMES:
        try:
            valid[name] = qualified(name)
        except (ValueError, KeyError, OSError):
            continue
    return valid
