#!/usr/bin/python3 -B
"""Local workspace publication and operator retention controls."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tarfile
import tempfile
import time
import uuid
import zipfile
from localhttp import ToolError

BASE=Path(__file__).resolve().parents[1]
PRIVATE=BASE/'private'
CHECKOUTS=PRIVATE/'retained-checkouts'
EXPORTS=BASE/'exports/artifacts'
# This setting belongs to the service process, never to tool arguments.
UI=Path(os.environ.get('LEVIATHAN_DELIVERY_WEBUI_DATA',str(Path('@ROOT@/conversations'))))
DEFAULTS={'checkout_days':30,'artifact_days':0,'chunk_bytes':65536,'file_bytes':4194304,'artifact_bytes':67108864}
def settings():
    path=PRIVATE/'delivery-settings.json'
    overrides=json.loads(path.read_text()) if path.exists() else {}
    bounds={'checkout_days':(1,365),'artifact_days':(0,3650),'chunk_bytes':(4096,131072),'file_bytes':(131072,8388608),'artifact_bytes':(131072,134217728)}
    if not isinstance(overrides,dict) or overrides.keys()-bounds.keys():raise ValueError('Invalid delivery settings')
    for key,value in overrides.items():
        lo,hi=bounds[key]
        if type(value)!=int or not lo<=value<=hi:raise ValueError('Invalid delivery limit')
    return DEFAULTS|overrides

def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def relative(name):
    if not isinstance(name,str) or not name or len(name.encode())>1024 or any(x in ('','.','..','.git') or len(x.encode())>245 for x in name.split('/')) or any(ord(c)<32 or c=='\\' for c in name):
        raise ToolError('invalid_arguments','Use an ordinary relative project path without links, dot components or Git metadata.')
    return name

def materialize(snapshot,dest,kind,selected,max_bytes):
    """Treat the sandbox snapshot as hostile. Never extract its paths on the host."""
    members={};dirs=set();total=0
    with tarfile.open(snapshot,'r:') as source:
        for index,m in enumerate(source):
            if index>40000:raise ToolError('request_too_large')
            name=m.name.removeprefix('./')
            if name in ('.','') or '.git' in name.split('/'):continue
            relative(name)
            if name in members or name in dirs:raise ToolError('invalid_arguments')
            if m.isdir():dirs.add(name)
            else:members[name]=m
        names=[selected] if kind=='file' else sorted(members)
        if selected and selected not in members:raise ToolError('file_not_found')
        for name in set(names)|dirs:
            if any(str(p) in members for p in Path(name).parents):raise ToolError('invalid_arguments','An ancestor is a link or non-directory.')
        for name in names:
            m=members[name]
            if not m.isreg() or m.size<0 or m.sparse:raise ToolError('invalid_arguments','Export accepts ordinary files only. Remove links or special files from the selection.')
            total+=m.size
        if total>max_bytes:raise ToolError('request_too_large',f'Export is limited to {max_bytes} uncompressed bytes.')
        if kind=='file':
            with dest.open('xb') as out,source.extractfile(members[selected]) as inp:shutil.copyfileobj(inp,out)
        else:
            with zipfile.ZipFile(dest,'x',zipfile.ZIP_DEFLATED,compresslevel=3) as archive:
                for folder in sorted(dirs):archive.mkdir(folder+'/')
                for name in names:
                    with archive.open(name,'w') as out,source.extractfile(members[name]) as inp:shutil.copyfileobj(inp,out)
    if dest.stat().st_size>max_bytes:raise ToolError('request_too_large')

def ui_db():
    return sqlite3.connect((UI/'webui.db').as_uri()+'?mode=rw',uri=True,timeout=10)

def owned(c,ctx):
    if not c.execute('select 1 from chat join user on chat.user_id=user.id where chat.id=? and user.id=?',(ctx['chat'],ctx['user'])).fetchone():
        raise ToolError('authorization_unavailable','Export needs the originating saved chat. Save this conversation before exporting.')

def receipt_result(record):
    url='/api/v1/files/'+record['id']+'/content'
    local='exports/artifacts/'+record['id']+'/files/'+record['filename']
    return {**{k:record[k] for k in ('id','filename','bytes','sha256','revision','source_revision','kind')},'delivered':True,'view_url':url,'download_url':url+'?attachment=true','operator_file':local,'artifact':local}

def reuse(snapshot,project,ctx,kind,selected):
    import lifecycle
    with ui_db() as c:
        owned(c,ctx)
        identity=None
        for path,r in receipts():
            if (r['chat'],r['user'],r['project'],r['kind'],r['source'],r['storage'])!=(ctx['chat'],ctx['user'],project,kind,selected,str(UI)):continue
            if identity is None:identity=lifecycle.fingerprint(snapshot)[1]
            if r.get('artifact_revision')!=identity:continue
            file=c.execute('select path from file where user_id=? and id=?',(ctx['user'],r['id'])).fetchone()
            if file and Path(file[0]).is_file() and sha(Path(file[0]))==r['sha256'] and sha(path.parent/'files'/r['filename'])==r['sha256']:
                return dict(receipt_result(r),reused=True)
    return None

def publish(snapshot,project,ctx,kind,selected,guard,patch=None):
    with ui_db() as c:owned(c,ctx)
    if EXPORTS.is_symlink() or EXPORTS.parent.is_symlink():raise ToolError('execution_failed','The operator export directory must be a regular directory.')
    EXPORTS.mkdir(parents=True,mode=0o700,exist_ok=True)
    identity=str(uuid.uuid4());filename=Path(selected).name if selected else Path(project).name+('.patch' if kind=='patch' else '.zip')
    folder=EXPORTS/identity
    local=folder/'files'/filename
    # A neutral storage suffix also prevents MIME inference from active source filenames.
    upload=UI/'uploads'/(identity+'.bin')
    made_folder=made_upload=False
    try:
        folder.mkdir(mode=0o700);made_folder=True
        local.parent.mkdir(mode=0o700)
        if kind=='patch':local.write_bytes(patch)
        else:materialize(snapshot,local,kind,selected,settings()['artifact_bytes'])
        with local.open('rb') as saved:os.fsync(saved.fileno())
        digest=sha(local);size=local.stat().st_size
        with local.open('rb') as inp,upload.open('xb') as out:
            made_upload=True;shutil.copyfileobj(inp,out);out.flush();os.fsync(out.fileno())
        now=int(time.time());url='/api/v1/files/'+identity+'/content'
        with local.open('rb') as f:
            try:
                import codecs
                sample=codecs.getincrementaldecoder('utf-8')().decode(f.read(8192),final=size<=8192)
                plain=all(c.isprintable() or c in '\r\n\t' for c in sample)
            except UnicodeError:plain=False
        receipt={'id':identity,'filename':filename,'bytes':size,'sha256':digest,'project':project,'kind':kind,'source':selected,
                 'revision':sha(snapshot),'created':now,'user':ctx['user'],'chat':ctx['chat'],'storage':str(UI)}
        import lifecycle
        source_revision,artifact_revision=lifecycle.fingerprint(snapshot)
        receipt.update(source_revision=source_revision,artifact_revision=artifact_revision)
        (folder/'receipt.json').write_text(json.dumps(receipt))
        with guard(),ui_db() as c:
            c.execute('begin immediate');owned(c,ctx)
            meta={'name':filename,'size':size,'content_type':'text/plain' if plain and kind!='archive' else 'application/octet-stream','chat_id':ctx['chat'],'revision':source_revision,'sha256':digest}
            c.execute('insert into file(id,user_id,filename,meta,created_at,hash,data,updated_at,path) values(?,?,?,?,?,?,?,?,?)',(identity,ctx['user'],filename,json.dumps(meta),now,digest,'{}',now,str(upload)))
            c.execute('insert into chat_file(id,user_id,chat_id,file_id,created_at,updated_at) values(?,?,?,?,?,?)',(str(uuid.uuid4()),ctx['user'],ctx['chat'],identity,now,now))
        operator_file='exports/artifacts/'+identity+'/files/'+filename
        return {'id':identity,'revision':receipt['revision'],'source_revision':source_revision,'delivered':True,'artifact':operator_file,'filename':filename,'bytes':size,'sha256':digest,'view_url':url,'download_url':url+'?attachment=true','operator_file':operator_file,**({'git_apply_check':'passed'} if kind=='patch' else {})}
    except BaseException:
        if made_folder:shutil.rmtree(folder)
        if made_upload:upload.unlink(missing_ok=True)
        raise

def receipts():
    if EXPORTS.is_symlink() or EXPORTS.parent.is_symlink():raise ValueError('Invalid export directory')
    for path in EXPORTS.glob('*/receipt.json'):
        if path.parent.is_symlink() or path.is_symlink() or not path.is_file():continue
        try:identifier=str(uuid.UUID(path.parent.name))
        except ValueError:continue
        receipt=json.loads(path.read_text())
        if identifier==path.parent.name==receipt.get('id'):yield path,receipt

def remove(path,r):
    identity=str(uuid.UUID(r['id']))
    if path.parent!=EXPORTS/identity or r.get('storage')!=str(UI):raise ValueError('Mismatched storage')
    with ui_db() as c:
        c.execute('begin immediate')
        c.execute('delete from chat_file where file_id=? and user_id=?',(identity,r['user']))
        c.execute('delete from file where id=? and user_id=?',(identity,r['user']))
    (UI/'uploads'/(identity+'.bin')).unlink(missing_ok=True)
    shutil.rmtree(path.parent)

def prune():
    days=settings()['artifact_days']
    if not days:return
    cutoff=time.time()-days*86400
    for path,r in receipts():
        if r['created']<cutoff and r.get('storage')==str(UI):remove(path,r)

if __name__=='__main__':
    import fcntl
    os.umask(0o077)
    parser=argparse.ArgumentParser(description='List or remove delivered artifacts and their WebUI copies.')
    sub=parser.add_subparsers(dest='operation',required=True)
    sub.add_parser('list');sub.add_parser('prune');sub.add_parser('delete').add_argument('id',type=uuid.UUID)
    args=parser.parse_args()
    with (PRIVATE/'delivery.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if args.operation=='prune':prune()
        else:
            for path,r in receipts():
                if r.get('storage')!=str(UI):continue
                if args.operation=='list':print(r['id'],r['filename'],r['bytes'],r['sha256'])
                elif r['id']==str(args.id):remove(path,r);break
            else:
                if args.operation=='delete':parser.error('Unknown artifact ID')
