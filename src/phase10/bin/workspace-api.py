import engineering_roots as roots
import delivery
import task_evidence as evidence
import analysis_contract
import shutil
import trusted_task as trusted
import lifecycle
import workspace_files as wf
import fcntl
import base64
import ctypes
import errno
import hashlib
import subprocess
import tempfile
import consent
import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path
from localhttp import ERRORS, Handler, ToolError, chat_context, fields, post, serve
from workjob import BASE,job,project_root

RUN='Run workspace command'
MODES=['artifact','procedures','function','assembly','managed','android','javascript']
CACHE=delivery.CHECKOUTS
CACHE.mkdir(mode=0o700,exist_ok=True)
LEGACY=Path(os.environ['XDG_RUNTIME_DIR'])/'leviathan-tool-checkouts'
cache_lock=threading.RLock()
def collect():
    cutoff=time.time()-delivery.settings()['checkout_days']*86400
    for item in CACHE.glob('*.tar'):
        if item.name.endswith('.next.tar'):item.unlink(missing_ok=True)
        elif item.stat().st_mtime<cutoff:
            item.with_suffix('.expired').touch(mode=0o600)
            item.unlink()
            item.with_suffix('.verification.json').unlink(missing_ok=True)
            lifecycle.statefile(item).unlink(missing_ok=True)
            if item.with_suffix('.history').is_dir():shutil.rmtree(item.with_suffix('.history'))
    with (delivery.PRIVATE/'delivery.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        delivery.prune()

def janitor():
    while True:
        time.sleep(15)
        with cache_lock:
            try:collect()
            except (sqlite3.Error,OSError):pass

def spec():
    endpoints={}
    project={'type':'string','minLength':1,'maxLength':511,'pattern':'^'+roots.PATTERN+'$','description':'Exact assigned workspace-relative directory ID, including organizational parents.'}
    for action,name,description,props,required in (
        ('run','test_project','Run Bash offline. A chat with a scoped workspace grant retains its disposable checkout between calls. Allow once starts fresh. Read workspace_state and exit_code. Shell limit 12000 UTF-8 bytes. Use write_file or append_file for source.',{'command':{'type':'string','minLength':1,'maxLength':12000}},['command']),
        ('inspect','inspect_artifact','Inspect an original workspace artifact offline using REA. Supply a relative path. Function and assembly require a symbol. Owner-assigned projects use the task authorization.',{'path':{'type':'string','minLength':1,'maxLength':1024},'mode':{'type':'string','enum':MODES},'symbol':{'type':'string','maxLength':256}},['mode','path'])):
        endpoints['/'+action]={'post':{'operationId':name,'description':description,'requestBody':{'required':True,'content':{'application/json':{'schema':{'type':'object','properties':{'project':project,**props},'required':['project',*required],'additionalProperties':False}}}},'responses':{'200':{'description':'Sandbox result. Nonzero exit_code includes bounded diagnostics.'},'default':{'description':'error.code, message and request_id. Stop on a consent error.'}}}}
    # An object parameter invokes llama.cpp's JSON-schema grammar in Qwen's tool protocol.
    # Keep the flat HTTP routes for existing clients. Publish just one schema per operation.
    for old,new in [('/run','/jobs'),('/inspect','/artifacts')]:
        entry=endpoints.pop(old)
        body=entry['post']['requestBody']['content']['application/json']
        inner=body['schema']
        inner['properties']['project']=dict(project)
        inner['description']='JSON object. Supply each named field separately.'
        body['schema']={'type':'object','properties':{'job':inner},'required':['job'],'additionalProperties':False}
        endpoints[new]=entry
    for route,name,desc in [
        ('/projects/list','list_projects','Browse workspace directory IDs. Pass optional parent for nested IDs and offset for pagination. Only explicitly assigned projects allow content access.'),
        ('/projects/create','create_project','Create the assigned empty Git project. Trusted assignments are authorized at task submission. Supply only the new top-level project ID.'),
        ('/projects/export','export_project','Deliver a checked Git patch up to 48000 bytes to this saved chat under the active assignment or operator approval. For a complete ZIP use export_archive.')]:
        op={'operationId':name,'description':desc,'responses':{'200':{'description':'Project result'},'default':{'description':'Structured tool error'}}}
        if name!='list_projects':
            op['requestBody']={'required':True,'content':{'application/json':{'schema':{'type':'object','properties':{'project':project},'required':['project'],'additionalProperties':False}}}}
        else:
            op['requestBody']={'content':{'application/json':{'schema':{'type':'object','properties':{'parent':project,'offset':{'type':'integer','minimum':0}},'additionalProperties':False}}}}
        endpoints[route]={'post':op}
    command_schema=endpoints['/jobs']['post']['requestBody']['content']['application/json']['schema']['properties']['job']
    command_schema['properties']['expected_exit_codes']={'type':'array','minItems':1,'maxItems':8,'uniqueItems':True,'items':{'type':'integer','minimum':0,'maximum':255},'description':'Declare expected process statuses before execution, e.g. [2] for a negative CLI probe. This never verifies a test suite.'}
    wf.schema(endpoints)
    endpoints['/deliveries/list']={'post':dict(endpoints['/projects/list']['post'],operationId='list_deliveries',description='List up to 50 most recent previously approved deliveries in this saved conversation, including after checkout cleanup or expiry. Returns view and download links. Takes no arguments.')}
    endpoints['/deliveries/list']['post']['requestBody']={'content':{'application/json':{'schema':{'type':'object','properties':{},'additionalProperties':False}}}}
    return {'openapi':'3.1.0','info':{'title':'Leviathan Workspace','version':'1.2'},'paths':endpoints}

def checked_probe(result):
    if not isinstance(result,dict) or 'exit_code' not in result:return checked(result)
    return result

def checked(result,request=None):
    if not isinstance(result,dict):raise ToolError('execution_failed')
    if 'error' in result:
        code=result['error']
        raise ToolError(code if isinstance(code,str) and code in ERRORS else 'execution_failed')
    if request and request.get('action')=='run' and 'exit_code' in result:
        codes=request.get('expected_exit_codes',[0])
        kind=evidence.classify(request['command'],result,codes)
        if kind=='expected_negative':return dict(result,expected_exit_codes=codes,command_observation=kind)
        if result['exit_code'] not in codes or evidence.failed_text(result):
            result['error']={'code':'execution_failed','message':'Observed status or diagnostics did not meet the command expectation.'}
            return result
    if result.get('exit_code',0)!=0:
        result['error']={'code':'execution_failed','message':'The command ran and returned a nonzero status. Inspect its output and correct the code or command.'}
    return result

def checkout_path(gid,ctx,project):
    key=hashlib.sha256((ctx['user']+'/'+ctx['chat']+'/'+project).encode()).hexdigest()
    path=CACHE/(key+'.tar')
    if not path.exists() and not path.with_suffix('.expired').exists():
        old=list(LEGACY.glob('*.'+key+'.tar'))
        if len(old)>1:raise ToolError('checkout_not_found','Multiple legacy checkouts exist. Ask the operator to select one.')
        if old:
            with tempfile.NamedTemporaryFile(dir=CACHE,delete=False) as f:
                import shutil
                with old[0].open('rb') as source:shutil.copyfileobj(source,f)
                f.flush();os.fsync(f.fileno());os.replace(f.name,path)
    return path

def scoped_job(request,grant,ctx):
    gid=grant.get('lease')
    if not ctx or not isinstance(gid,str) or not re.fullmatch('[0-9a-f]{24}',gid):raise ToolError('authorization_unavailable')
    with cache_lock:
        collect()
        previous=checkout_path(gid,ctx,request['project'])
        if previous.with_suffix('.expired').exists():raise ToolError('checkout_not_found','The retention period ended. Ask the operator about a delivered copy.')
        if not previous.exists() and len(list(CACHE.glob('*.tar')))>=8:raise ToolError('request_too_large','Eight checkouts are retained. Ask the operator to archive and clean up an unused checkout.')
        pending=previous.with_suffix('.next.tar')
        pending.touch(mode=0o600,exist_ok=False)
        try:
            try:result=checked(job(request,previous if previous.exists() else None,pending),request)
            except ToolError as exc:
                if exc.code=='offset_conflict' and request['action']=='apply_patch':
                    raise ToolError('offset_conflict','File preserved. Read the current range. old_text must match exactly once, including whitespace.') from None
                if exc.code=='invalid_arguments' and request['action']=='apply_patch':
                    raise ToolError('invalid_arguments','Patch rejected by git apply. Check the unified diff headers, hunk counts, and exact existing context lines. Alternatively pass path, exact old_text and replacement content.') from None
                if exc.code=='offset_conflict' and request['action']=='write_file':
                    raise ToolError('offset_conflict','File preserved. Use a small apply_patch for a local edit. For an intentional whole-file replacement, read the existing size and pass it in expected_bytes.') from None
                if exc.code=='request_too_large' and request['action'] in ('write_file','append_file','apply_patch'):
                    raise ToolError('request_too_large',f"Maximum {request['chunk_limit']} UTF-8 bytes per chunk, {request['file_limit']} per managed text file and 256 MiB per retained checkout.") from None
                raise
            if not 0<pending.stat().st_size<=256*1024*1024:raise ToolError('request_too_large')
            # Admission authorized the offline work. Preserve its bytes even if the lease
            # expired mid-call. Recheck authorization before returning any result.
            with consent.db() as policy:
                policy.execute('begin immediate')
                row=('allow',) if grant.get('trusted') and allowed(policy,ctx,request['project']) else policy.execute('select decision from grants where id=?',(gid,)).fetchone()
                if not row or row[0]!='allow':raise ToolError('authorization_declined')
                try:allowed(policy,ctx,request['project'])
                except ToolError as exc:
                    if exc.code!='authorization_expired':raise
                if previous.exists() and request['action'] in ('write_file','append_file','apply_patch','run'):
                    old=lifecycle.fingerprint(previous)[1]
                    if old!=lifecycle.fingerprint(pending)[1]:
                        history=previous.with_suffix('.history')
                        history.mkdir(mode=0o700,exist_ok=True)
                        version=history/(old+'.tar')
                        if not version.exists():os.link(previous,version)
                        for stale in sorted(history.glob('*.tar'),key=lambda p:p.stat().st_mtime_ns,reverse=True)[8:]:stale.unlink()
                os.replace(pending,previous)
            with wf.live(ctx,request['project'],grant):pass
            return dict(result,workspace_state='retained_for_this_chat')
        finally:pending.unlink(missing_ok=True)

def approve(title,data,ctx):
    result=post(BASE/'ipc/approval/consent.sock','/approve',{'operation':title,'value':data,'context':ctx})
    if not isinstance(result,dict) or result.get('allowed') is not True:raise ToolError('authorization_unavailable')
    return result

def allowed(c,ctx,project):
    return trusted.decision(c,ctx,RUN,{'project':project}) or consent.evaluate(c,ctx['user'],ctx['chat'],RUN,project,'')

def projects(path,data,ctx):
    if not ctx:raise ToolError('authorization_unavailable','Open a chat with a stable WebUI identity to manage projects.')
    if path=='/projects/list':
        fields(data,[],['parent','offset'])
        parent=data.get('parent','')
        offset=data.get('offset',0)
        if not isinstance(parent,str) or type(offset)!=int or offset<0:raise ToolError('invalid_arguments')
        with consent.db() as c:
            active=trusted.applicable(c,ctx)
            if active:
                if active['preset'] not in trusted.DEV:raise ToolError('authorization_declined')
                ids,next_offset=roots.entries(parent,offset)
                assigned=trusted.members(c,active)
                if active['project'] and active['project'] not in assigned:assigned.append(active['project'])
                return {'projects':ids,'assigned':assigned,'next_offset':next_offset}
            if parent or offset:raise ToolError('authorization_declined')
            names=c.execute("SELECT DISTINCT target FROM grants WHERE principal=? AND chat IN (?, '*') AND operation=? AND decision='allow' AND expires>? ORDER BY target",(ctx['user'],ctx['chat'],RUN,time.time()))
            result=[]
            for row in names:
                name=row[0]
                if not consent.PROJECT.fullmatch(name):continue
                try:
                    if allowed(c,ctx,name) and project_root(name):result.append(name)
                except ToolError:continue
            return {'projects':result}
    fields(data,['project'])
    name=data['project']
    roots.validate(name)
    if path=='/projects/create':
        root=BASE/'workspace'/name
        if os.path.lexists(root):raise ToolError('project_exists')
        admission=approve(consent.CREATE,data,ctx);minutes=admission.get('minutes',30)
        with tempfile.TemporaryDirectory(dir=BASE/'private') as tmp,consent.db() as c:
            new=Path(tmp)/'project'
            new.mkdir(mode=0o700)
            env={'HOME':tmp,'PATH':'/usr/bin:/bin','GIT_CONFIG_NOSYSTEM':'1'}
            for args in (['init','-q','--template='],['-c','user.name=Leviathan','-c','user.email=local@invalid','commit','--allow-empty','-qm','Empty workspace']):
                subprocess.run(['/usr/bin/git','-C',str(new),*args],env=env,check=True,capture_output=True,timeout=10)
            c.execute('BEGIN IMMEDIATE')
            if admission.get('trusted'):trusted.decision(c,ctx,consent.CREATE,data)
            else:allowed(c,ctx,name)
            # Linux renameat2 publishes the initialized tree without replacing any existing entry.
            rename=ctypes.CDLL(None,use_errno=True).renameat2
            parent,_,leaf=name.rpartition('/')
            with roots.directory(parent) as directory:
                failed=rename(-100,os.fsencode(new),directory,os.fsencode(leaf),1)
                error=ctypes.get_errno()
            if failed:
                if error==errno.EEXIST:raise ToolError('project_exists')
                raise ToolError('execution_failed')
            if admission.get('trusted'):
                dev,ino=roots.identity(name)
                c.execute('insert or replace into owner_projects values(?,?,?,?,?)',(name,ctx['user'],ctx['chat'],dev,ino))
                c.execute('insert or replace into owner_task_roots values(?,?,?,?,?)',(ctx['chat'],ctx['user'],name,dev,ino))
                c.execute('update owner_tasks set project=coalesce(project,?) where chat=?',(name,ctx['chat']))
                return {'project':name,'created':True,'workspace_state':'authorized_for_this_task'}
            consent.add(c,ctx['user'],ctx['chat'],RUN,name,'allow',minutes)
        return {'project':name,'created':True,'workspace_state':'authorized_for_this_chat','minutes':minutes}
    return files('export_project',{'project':name},ctx)

def files(action,req,ctx):
    if not ctx:raise ToolError('authorization_unavailable')
    name=req['project']
    project_root(name)
    with cache_lock:
        collect()
        snap=checkout_path(None,ctx,name)
        if action=='renew_workspace':return wf.renew(ctx,name,approve,snap)
        grant=wf.grant(ctx,name)
        if action=='analysis_report':
            with consent.db() as c:
                owner=trusted.applicable(c,ctx)
                declared=json.loads(owner['scope']).get('analysis') if owner and owner['project']==name else None
            if not declared:raise ToolError('unsupported_operation','Only the authenticated owner can declare an Analysis contract at task creation.')
            contract=analysis_contract.parse(declared[0])
            if not snap.exists():scoped_job(wf.validate('list_files',{'job':{'project':name}}),grant,ctx)
            def inspect(mode,symbol):
                args={'project':name,'path':contract['path'],'mode':mode}
                if symbol:args['symbol']=symbol
                approve(consent.INSPECT,args,ctx)
                return checked(job(dict(args,action='inspect')))
            def probe(argv):
                approve(RUN,{'project':name,'command':__import__('shlex').join(['./'+contract['path'],*argv])},ctx)
                return checked_probe(job(dict(project=name,action='analysis_probe',subject=contract['path'],argv=argv)))
            records=analysis_contract.collect(contract,inspect,probe)
            report=analysis_contract.render(contract,records)
            matched=all(r.get('matched',True) for r in records)
            result=dict(analysis_evidence=records,artifact_sha256=records[0]['artifact_sha256'],analysis_report=report,checks_matched=matched)
            path=contract.get('report','chat')
            if path!='chat' and matched:
                import tarfile
                raw=report.encode();sha=hashlib.sha256(raw).hexdigest()
                with tarfile.open(snap,'r:') as archive:
                    matches=[m for m in archive if m.name.removeprefix('./')==path]
                    if matches and (len(matches)!=1 or not matches[0].isreg() or hashlib.file_digest(archive.extractfile(matches[0]),'sha256').hexdigest()!=sha):
                        raise ToolError('offset_conflict','Report destination already contains different contents.')
                if not matches:files('write_file',wf.validate('write_file',{'job':dict(project=name,path=path,content=report)}),ctx)
                receipt=files('export_file',dict(project=name,path=path),ctx)
                if not receipt.get('delivered') or receipt.get('sha256')!=sha:raise ToolError('execution_failed','Report delivery lacks a matching receipt.')
                result.update(receipt)
            with wf.live(ctx,name,grant):return result
        if action=='plan_task':
            if not snap.exists():
                scoped_job(wf.validate('list_files',{'job':{'project':name}}),grant,ctx)
            return {'planned':True}
        if action=='task_status':
            with wf.live(ctx,name,grant),delivery.ui_db() as ui:
                delivery.owned(ui,ctx)
                base=" from chat_message where chat_id=? and user_id=? and role='user'"
                args=(ctx['chat'],ctx['user'])
                index=req.get('message_offset',0)
                count=ui.execute("select count(*)"+base,args).fetchone()[0]
                rows=ui.execute("select id"+base+" order by created_at,rowid limit 32 offset ?",(*args,index))
                ids=[row[0] for row in rows]
                source_id=req.get('message_id',ids[0] if ids else '')
                selected=ui.execute('select content'+base+' and id=?',(*args,source_id)).fetchone()
                if not selected and source_id:raise ToolError('file_not_found')
                content=json.loads(selected[0]) if selected else ''
                if not isinstance(content,str):content=json.dumps(content,ensure_ascii=False)
                offset=req.get('offset',0)
                saved=snap.with_suffix('.verification.json')
                evidence=json.loads(saved.read_text()) if snap.is_file() and saved.is_file() else None
                if evidence:evidence['matches_current_revision']=evidence['revision']==delivery.sha(snap)
            checkpoint=None
            if snap.is_file():
                read=job(dict(action='read_file',project=name,path='TASK.md',chunk_limit=65536,file_limit=4194304),snapshot=snap)
                if 'error' not in read:checkpoint=read['content']
                elif read['error']!='file_not_found':raise ToolError('execution_failed')
            with wf.live(ctx,name,grant):
                if snap.is_file():os.utime(snap,None)
                return {'project':name,'checkout_retained':snap.is_file(),'checkpoint':checkpoint,'last_verification':evidence,
                        'requirement_message_ids':ids,'next_message_offset':index+len(ids) if index+len(ids)<count else None,'message_count':count,'selected_message':source_id,
                        'original_user_text_scope':'Historical user message. Apply its requirements to the relevant task and follow the current user request for this turn.',
                        'original_user_text':content[offset:offset+4096],'next_offset':offset+4096 if offset+4096<len(content) else None}
        if action in ('write_file','append_file','apply_patch') or (action in ('list_files','read_file') and not snap.exists()):
            return scoped_job(req,grant,ctx)
        if not snap.is_file():raise ToolError('checkout_not_found')
        if action in ('export_archive','export_file','export_project'):
            kind={'export_archive':'archive','export_file':'file','export_project':'patch'}[action]
            subject={'project':name}
            if kind!='patch':subject['kind']=kind
            if kind=='file':subject['path']=req['path']
            if grant.get('trusted'):
                with consent.db() as c:trusted.decision(c,ctx,consent.EXPORT,subject)
            with wf.live(ctx,name,grant):
                reused=delivery.reuse(snap,name,ctx,kind,req.get('path'))
                if reused:return reused
            approve(consent.EXPORT,subject,ctx)
            patch=None
            if kind=='patch':
                result=checked(job({'action':'export','project':name},snapshot=snap))
                patch=base64.b64decode(result['patch'],validate=True)
                if not 0<len(patch)<=48000:raise ToolError('request_too_large')
            with (delivery.PRIVATE/'delivery.lock').open('a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX)
                return delivery.publish(snap,name,ctx,kind,req.get('path'),lambda:wf.live(ctx,name,grant),patch)
        result=checked(job(req,snapshot=snap))
        if action=='verify_project' and req.get('run_tests'):
            suite=project_root(name)/'acceptance'
            result['operator_tests']={'state':'unexecuted','reason':'No operator acceptance directory in the original project.'}
            if os.path.lexists(suite):
                if suite.is_symlink() or not suite.is_dir() or any(p.is_symlink() for p in suite.rglob('*')):raise ToolError('invalid_arguments','Operator acceptance tests must be an ordinary directory with no links.')
                independent=checked(job(dict(req,operator_tests=True),snapshot=snap))
                result['operator_tests']={**independent['tests'],'source_changes_during_tests':independent['source_changes_during_tests'],'diagnostics':independent.get('diagnostics','')}
                if independent['verification_state']!='passed':result['verification_state']='incomplete_or_failed'
        with wf.live(ctx,name,grant):
            os.utime(snap,None)
            if action=='verify_project':
                rev=delivery.sha(snap)
                result['revision']=rev
                result['delivered']=[]
                with delivery.ui_db() as ui:
                    for path,r in delivery.receipts():
                        if r['revision']==rev and r['user']==ctx['user'] and r['chat']==ctx['chat'] and r['project']==name and r['storage']==str(delivery.UI):
                            record=ui.execute('select path from file where id=? and user_id=?',(r['id'],ctx['user'])).fetchone()
                            if record and Path(record[0]).is_file() and delivery.sha(Path(record[0]))==r['sha256']:
                                result['delivered'].append({k:r[k] for k in ('filename','kind','bytes','sha256')})
                summary={k:result[k] for k in ('revision','syntax','tests','operator_tests','verification_state','python_version') if k in result}
                summary['verified_at']=int(time.time())
                if req.get('run_tests'):
                    with tempfile.NamedTemporaryFile(mode='w',dir=CACHE,delete=False) as f:
                        json.dump(summary,f);f.flush();os.fsync(f.fileno())
                    os.replace(f.name,snap.with_suffix('.verification.json'))
            return dict(result,workspace_state='retained_for_this_chat')

class API(Handler):
    def body_limit(self):
        if self.path in ('/files/write_file','/files/append_file','/files/apply_patch'):return delivery.settings()['chunk_bytes']*6+12000
        return 48000
    def do_GET(self):
        if self.path=='/openapi.json':self.respond(spec())
        else:self.respond({'error':{'code':'unsupported_operation','message':ERRORS['unsupported_operation'][1]}},404)
    def action(self,path,data):
        ctx=chat_context(self.headers)
        if path in ('/operator/cancel_assignment','/operator/revoke_assignment','/operator/resume_budget'):
            fields(data,['project'])
            if not ctx or ctx.get('run'):raise ToolError('authorization_unavailable')
            with delivery.ui_db() as ui:delivery.owned(ui,ctx)
            with consent.db() as c:
                trusted.schema(c);c.execute('begin immediate')
                task=c.execute('select * from owner_tasks where owner=? and chat=?',(ctx['user'],ctx['chat'])).fetchone()
                if not task or not trusted.assigned(c,task,data['project']) or trusted.config().get('owner')!=ctx['user']:raise ToolError('authorization_declined')
                if path.endswith('/resume_budget'):
                    trusted.resume(c,task)
                    return {'assignment':'active','next_step':'Continue in the same conversation.'}
                state='cancelled' if path.endswith('/cancel_assignment') else 'revoked'
                if task['status']=='active':
                    c.execute('update owner_tasks set status=? where chat=?',(state,ctx['chat']))
                else:state=task['status']
                return {'assignment':state}
        if path=='/operator/check':
            fields(data,[])
            if not ctx or not ctx.get('run'):raise ToolError('authorization_unavailable')
            with consent.db() as c:
                if not trusted.applicable(c,ctx):raise ToolError('authorization_declined')
            return {'active':True}
        if path=='/operator/cancel':
            fields(data,[])
            if not ctx or not ctx.get('run'):raise ToolError('authorization_unavailable')
            with consent.db() as c:
                trusted.schema(c)
                c.execute("update owner_tasks set status='cancelled' where owner=? and chat=? and run=? and status='active'",(ctx['user'],ctx['chat'],ctx['run']))
            return {'cancelled':True}
        if path=='/operator/assign':
            fields(data,['preset','parent','new_chat'])
            if not ctx or not ctx.get('run') or type(data['new_chat'])!=bool:raise ToolError('invalid_arguments')
            with consent.db() as c,delivery.ui_db() as ui:
                return trusted.admit(c,ctx,data['preset'],data['parent'],data['new_chat'],ui)
        if path=='/operator/adjudicate_failure':
            fields(data,['project','revision','failure_id','reason'])
            if not ctx or ctx.get('run') or ctx['user']!=trusted.config().get('owner'):raise ToolError('authorization_declined')
            with delivery.ui_db() as ui:delivery.owned(ui,ctx)
            with consent.db() as c:
                c.row_factory=sqlite3.Row
                task=c.execute('select * from owner_tasks where owner=? and chat=?',(ctx['user'],ctx['chat'])).fetchone()
                if not task or not trusted.assigned(c,task,data['project']):raise ToolError('authorization_declined')
                active=dict(ctx,run=task['run'])
                if not trusted.applicable(c,active):raise ToolError('authorization_declined')
            with cache_lock:
                grant=wf.grant(active,data['project'])
                with wf.live(active,data['project'],grant):
                    snap=checkout_path(None,ctx,data['project'])
                    if not snap.is_file() or lifecycle.fingerprint(snap)[0]!=data['revision']:raise ToolError('offset_conflict')
                    s=lifecycle.load(snap)
                    if not isinstance(data['reason'],str) or not 12<=len(data['reason'].strip())<=500:raise ToolError('invalid_arguments')
                    entry=next((x for x in s['failures'] if x['id']==data['failure_id'] and x['blocking'] and 'resolution' not in x),None)
                    if not entry:raise ToolError('invalid_arguments','Select an unresolved blocking failure.')
                    entry['resolution']={'kind':'operator_adjudication','revision':data['revision'],'reason':data['reason'].strip(),'at':int(time.time())}
                    evidence.sync(s);lifecycle.save(snap,s)
                    return {'adjudicated':entry['id'],'verification_unchanged':True}
        if path in ('/operator/review','/operator/export_file','/operator/export_archive','/operator/renew_workspace'):
            if not ctx or ctx.get('run'):raise ToolError('authorization_unavailable')
            with delivery.ui_db() as ui:delivery.owned(ui,ctx)
            name=data.get('job',data).get('project')
            with consent.db() as c:
                trusted.schema(c)
                task=c.execute('select * from owner_tasks where owner=? and chat=?',(ctx['user'],ctx['chat'])).fetchone()
                if task:
                    if not trusted.assigned(c,task,name):raise ToolError('authorization_declined')
                    ctx=dict(ctx,run=task['run'])
                    trusted.applicable(c,ctx)
            if path!='/operator/review':path=path.replace('/operator/','/files/',1)
        token=trusted.JOB.set(ctx)
        try:return self.operate(path,data,ctx)
        finally:trusted.JOB.reset(token)

    def operate(self,path,data,ctx):
        if path in ('/operator/status','/operator/review'):
            fields(data,['project','revision','justification'] if path.endswith('/review') else ['project'])
            name=data['project']
            if not ctx or not isinstance(name,str) or not consent.PROJECT.fullmatch(name):raise ToolError('invalid_arguments')
            with delivery.ui_db() as ui:delivery.owned(ui,ctx)
            with cache_lock:
                key=hashlib.sha256((ctx['user']+'/'+ctx['chat']+'/'+name).encode()).hexdigest()
                snap=CACHE/(key+'.tar')
                ledger=lifecycle.load(snap)
                if not lifecycle.statefile(snap).is_file():ledger['state']='No recorded lifecycle verification'
                if path.endswith('/review'):
                    reason=data['justification']
                    if not isinstance(reason,str) or not 12<=len(reason.strip())<=1600:raise ToolError('invalid_arguments','Record the original requirement that justifies these test changes.')
                    grant=wf.grant(ctx,name)
                    with wf.live(ctx,name,grant):
                        if not snap.is_file() or lifecycle.fingerprint(snap)[0]!=data['revision'] or ledger.get('revision')!=data['revision']:
                            raise ToolError('invalid_arguments','The reviewed revision has changed.')
                        ledger['review']={'revision':data['revision'],'justification':reason.strip(),'flags':ledger.get('review_flags',[])}
                        ledger['review_flags']=[]
                        lifecycle.save(snap,ledger)
                if path=='/operator/status':
                    with consent.db() as c:
                        trusted.schema(c)
                        row=c.execute('select * from owner_tasks where owner=? and chat=?',(ctx['user'],ctx['chat'])).fetchone()
                        if row and not trusted.assigned(c,row,name):row=None
                    if row:
                        state=lifecycle.snapshot(ledger);state['assignment']='budget_exhausted' if row['status']=='active' and row['deadline']<=time.time() else row['status']
                        if snap.exists():state['retained_files'],state['more_retained_files']=lifecycle.retained_files(snap)
                        return state
                try:
                    grant=wf.grant(ctx,name)
                    with wf.live(ctx,name,grant):
                        state=lifecycle.snapshot(ledger)
                        if snap.is_file():
                            state['retained_files'],state['more_retained_files']=lifecycle.retained_files(snap)
                        return state
                except ToolError as exc:
                    return {'state':'AWAITING_AUTHORIZATION','reason':exc.code,'retained':snap.is_file()}
        args=data.get('job',data) if isinstance(data,dict) else {}
        project=args.get('project') if isinstance(args,dict) else None
        action={'/jobs':'test_project','/run':'test_project','/projects/export':'export_project'}.get(path,path.removeprefix('/files/'))
        if not ctx or not isinstance(project,str) or not consent.PROJECT.fullmatch(project) or not (path.startswith('/files/') or path in ('/jobs','/run','/projects/export')):
            return self.dispatch(path,data,ctx)
        with cache_lock:
            snap=checkout_path(None,ctx,project)
            s=lifecycle.load(snap)
            turn=lifecycle.turn(ctx)
            attempt=None
            grant=None
            try:
                grant=wf.grant(ctx,project) if action not in ('renew_workspace','test_project') else None
                if action=='test_project':
                    with consent.db() as db:grant=allowed(db,ctx,project)
                lease=(grant or {}).get('task_key') or (grant or {}).get('lease')
                if grant and turn and snap.exists():
                    lifecycle.begin_attempt(s,turn,lease)
                    lifecycle.refresh(snap,s)
                    attempt=lifecycle.digest([action,args,s.get('revision'),s.get('artifact_revision'),lease])
                    if action=='read_file' and s.get('failed_attempts',{}).get(attempt) and s['attempts'].get(attempt,0)>=lifecycle.limits()['same_call']:
                        s.update(state='CHECKPOINTED',reason='This exact read request failed repeatedly. Review the last error and correct the file or pagination arguments.')
                        lifecycle.save(snap,s)
                        return {'executed':False,'end_turn':True,'task_state':lifecycle.snapshot(s)}
                    if action=='read_file':wf.validate(action,data)
                    page=lifecycle.repeated_read(s,args) if action=='read_file' else None
                    if page:
                        reason=lifecycle.read_pause(page)
                        s.update(state='CHECKPOINTED',reason=reason)
                        lifecycle.save(snap,s)
                        return {'executed':False,'end_turn':True,'task_state':lifecycle.snapshot(s)}
                    if action!='read_file' and s['attempts'].get(attempt,0)>=lifecycle.limits()['same_call'] and (action not in ('export_file','export_archive','export_project') or s.get('failed_attempts',{}).get(attempt)):
                        s.update(state='CHECKPOINTED',reason='The same operation was repeated without a relevant change. Review the last result.')
                        lifecycle.save(snap,s)
                        return {'executed':False,'end_turn':True,'task_state':lifecycle.snapshot(s)}
                result=self.dispatch(path,data,ctx)
            except ToolError as exc:
                if snap.is_file() or (grant and grant.get('trusted')):
                    evidence.initialize(s)
                    kind='authorization_failure' if exc.code.startswith('authorization_') else ('infrastructure_failure' if exc.code in ('execution_timeout','upstream_unavailable','internal_service_error','execution_failed') else 'tool_failure')
                    key='operation:'+action+':'+evidence.digest(args)
                    evidence.record(s,kind,key,{'code':exc.code,'args_hash':evidence.digest(args)},exc.code,action in ('verify_project','analysis_report') and kind!='authorization_failure')
                    lifecycle.save(snap,s)
                if snap.is_file() and exc.code.startswith('authorization_'):
                    if s.get('state')!='AWAITING_AUTHORIZATION':s['paused_from']=s.get('state','IMPLEMENTING')
                    s.update(state='AWAITING_AUTHORIZATION',reason=exc.code,attempts={})
                    lifecycle.save(snap,s)
                elif snap.is_file() and attempt:
                    if action=='verify_project':s.update(verification=None,state='CORRECTING')
                    s.setdefault('failed_attempts',{})[attempt]=True
                    s['attempts'][attempt]=s['attempts'].get(attempt,0)+1
                    lifecycle.save(snap,s)
                raise
            if result.get('workspace_state')=='fresh_copy_discarded' or not snap.is_file():return result
            if attempt:s.get('failed_attempts',{}).pop(attempt,None)
            if attempt:s['attempts'][attempt]=s['attempts'].get(attempt,0)+1
            if grant and grant.get('trusted'):
                with consent.db() as c:
                    active=trusted.applicable(c,ctx)
                    declared=json.loads(active['scope']).get('deliver',[])
                    contract=json.loads(active['scope']).get('analysis')
                    if contract:
                        s['task_type']='analysis'
                        s['analysis_contract']=analysis_contract.parse(contract[0])
                if declared:s['required_deliveries']=list(dict.fromkeys(declared+s.get('required_deliveries',[])))
            evidence.initialize(s)
            lifecycle.observe(snap,s,action,args,result,turn,lease)
            if action=='task_status' and s['state']=='COMPLETED' and not s.get('analysis_contract'):
                with wf.live(ctx,project,grant),delivery.ui_db() as ui:
                    delivery.owned(ui,ctx)
                    available={}
                    for folder,r in delivery.receipts():
                        if (r['storage'],r['user'],r['chat'],r['project'],r.get('artifact_revision'))!=(str(delivery.UI),ctx['user'],ctx['chat'],project,s.get('artifact_revision')):continue
                        row=ui.execute('select f.path from file f join chat_file cf on cf.file_id=f.id where f.id=? and f.user_id=? and cf.chat_id=?',(r['id'],ctx['user'],ctx['chat'])).fetchone()
                        if row and Path(row[0]).is_file() and delivery.sha(Path(row[0]))==r['sha256']:
                            target={'archive':'@archive','patch':'@patch'}.get(r['kind'],r['source'])
                            available[target]=delivery.receipt_result(r)
                    targets=s.get('required_deliveries',['@archive'])
                    result['existing_receipts']=[available[target] for target in targets if target in available]
                    if set(targets)-available.keys():
                        s.update(state='EXPORTING',reason='A required delivery no longer has an accessible receipt.')
                        lifecycle.save(snap,s)
                    result['end_turn']=True
                    result['task_state']=lifecycle.snapshot(s)
            if s.get('state')=='COMPLETED' and result.get('end_turn') and grant and grant.get('trusted'):
                with consent.db() as c:
                    active=trusted.applicable(c,ctx)
                    if active['project']==project:trusted.finish(c,ctx)
                    else:result.pop('end_turn',None)
            return result

    def dispatch(self,path,data,ctx):
        if path=='/deliveries/list':
            fields(data,[]);
            if not ctx:raise ToolError('authorization_unavailable')
            with delivery.ui_db() as c:
                delivery.owned(c,ctx)
                recent=[]
                for _,r in delivery.receipts():
                    if r['user']==ctx['user'] and r['chat']==ctx['chat'] and r['storage']==str(delivery.UI):
                        row=c.execute('select path from file where id=? and user_id=?',(r['id'],ctx['user'])).fetchone()
                        if row and Path(row[0]).is_file() and Path(row[0]).stat().st_size==r['bytes'] and delivery.sha(Path(row[0]))==r['sha256']:
                            url='/api/v1/files/'+r['id']+'/content'
                            recent.append({**{k:r[k] for k in ('id','filename','bytes','sha256','created','project','revision','kind')},'view_url':url,'download_url':url+'?attachment=true'})
                return {'deliveries':sorted(recent,key=lambda x:x['created'],reverse=True)[:50]}
        if path.startswith('/files/') and path[7:] in wf.NAMES:
            name=path[7:]
            return files(name,wf.validate(name,data),ctx)
        if path in ('/projects/list','/projects/create','/projects/export'):
            return projects(path,data,ctx)
        if path in ('/jobs','/artifacts'):
            fields(data,['job'])
            data=data['job'];path='/run' if path=='/jobs' else '/inspect'
        if path not in ('/run','/inspect'):raise ToolError('unsupported_operation')
        if path=='/run':fields(data,['project','command'],['expected_exit_codes'])
        else:fields(data,['project','mode','path'],['symbol'])
        if any(not isinstance(v,str) or '\x00' in v for k,v in data.items() if k!='expected_exit_codes'):raise ToolError('invalid_arguments')
        root=project_root(data['project'])
        if path=='/run':
            codes=data.get('expected_exit_codes',[0])
            if not isinstance(codes,list) or not 1<=len(codes)<=8 or any(type(i) is not int or not 0<=i<=255 for i in codes) or len(set(codes))!=len(codes):raise ToolError('invalid_arguments','expected_exit_codes must contain 1–8 distinct integers from 0 through 255.')
            if not data['command'].strip():raise ToolError('invalid_arguments','Supply a nonempty Bash command.')
            if len(data['command'].encode())>12000:raise ToolError('request_too_large','Bash commands allow 12000 UTF-8 bytes. Use write_file and append_file for source.')
        else:
            p=Path(data['path'])
            if not data['path'].strip() or len(data['path'])>1024 or p.is_absolute() or '..' in p.parts or data['mode'] not in MODES or len(data.get('symbol',''))>256:
                raise ToolError('invalid_arguments','Use a relative artifact path and a supported mode.')
            if data['mode'] in ('function','assembly') and not data.get('symbol','').strip():raise ToolError('invalid_arguments','This analysis mode requires a symbol.')
            dest=(root/p).resolve()
            if not dest.is_relative_to(root):raise ToolError('invalid_arguments','Select an artifact inside the workspace.')
            if not dest.exists():raise ToolError('file_not_found')
        
        title=RUN if path=='/run' else 'Inspect artifact'
        grant=approve(title,data,ctx)
        request=dict(data,action=path[1:])
        if path=='/run' and 'lease' in grant:return scoped_job(request,grant,ctx)
        result=checked(job(request),request)
        if path=='/run':result['workspace_state']='fresh_copy_discarded'
        return result

if __name__=='__main__':
    threading.Thread(target=janitor,daemon=True).start()
    serve(BASE/'ipc/workspace/tools.sock',API,parallel=True)
