"""Durable, chat/project-scoped observations. Callers hold the workspace lock."""
import hashlib
import json
import os
import tarfile
import tempfile
from pathlib import Path

import delivery
import task_evidence as evidence

DEFAULTS={'same_call':2,'unverified_writes':8,'unsuccessful_verifications':4}
def limits():
    p=delivery.PRIVATE/'lifecycle-settings.json'
    data=json.loads(p.read_text()) if p.is_file() else {}
    if not isinstance(data,dict) or any(k not in DEFAULTS or type(v)!=int or not 1<=v<=100 for k,v in data.items()):
        raise ValueError('Invalid lifecycle limits')
    return DEFAULTS|data

def digest(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def statefile(snap):
    return snap.with_suffix('.task.json')

def load(snap):
    p=statefile(snap)
    return evidence.initialize(json.loads(p.read_text())) if p.exists() else {'state':'PLANNING','writes':0,'attempts':{},'verification':None,'exports':[]}

def save(snap,s):
    with tempfile.NamedTemporaryFile('w',dir=snap.parent,delete=False) as f:
        json.dump(s,f);f.flush();os.fsync(f.fileno())
    os.replace(f.name,statefile(snap))

def fingerprint(snap):
    source={}; archive={}
    with tarfile.open(snap,'r:') as t:
        for m in t:
            path=m.name.removeprefix('./');parts=Path(path).parts
            if '.git' in parts:continue
            value=hashlib.file_digest(t.extractfile(m),'sha256').hexdigest() if m.isreg() else (str(m.type),m.linkname)
            archive[path]=(m.mode,value)
            if not m.isdir() and path!='TASK.md' and '__pycache__' not in parts:
                source[path]=value
    return digest(source),digest(archive)

def retained_files(snap):
    # Return names and sizes only. File contents still go through approved publication.
    found=[]
    with tarfile.open(snap,'r:') as archive:
        for m in archive:
            name=m.name.removeprefix('./')
            if not m.isreg() or not name or {'.git','__pycache__'}.intersection(Path(name).parts):continue
            if len(found)>=100:return sorted(found),True
            found.append((name,m.size))
    return sorted(found),False

def turn(ctx):
    with delivery.ui_db() as ui:
        row=ui.execute("select id from chat_message where chat_id=? and user_id=? and role='user' order by created_at desc,rowid desc limit 1",(ctx['chat'],ctx['user'])).fetchone()
    return row[0] if row else None

def snapshot(s):
    result={k:s[k] for k in ('state','attempt_id','attempt_history','revision','artifact_revision','verification','exports','reason','request_id','required_deliveries','review_flags','last_write','known_failure','review','task_type','analysis_verification') if k in s}
    items=s.get('failures',[])
    result['observation_count']=len(items)
    result['failure_count']=sum(e['kind']!='expected_negative' for e in items)
    blocking=[e['id'] for e in items if e['blocking'] and not e.get('resolution')]
    result['blocking_failure_count']=len(blocking)
    result['blocking_failure_ids']=blocking[-16:]
    result['recent_observations']=items[-8:]
    return result

def begin_attempt(s,turn,lease):
    new_turn=turn!=s.get('turn')
    if new_turn and s.get('turn'):
        past=s.setdefault('attempt_history',[])
        past.append({'attempt_id':s['turn'],'state':s['state'],'reason':s.get('reason'),'revision':s.get('revision')})
        del past[:-8]
    if new_turn or lease!=s.get('lease'):
        s.update(attempts={},failed_attempts={},turn=turn,lease=lease,misses=0,writes=0,failed_calls=0,read_pages={},read_selectors={},read_epoch=0,inspection_checks=[])
        if s.get('state')=='CHECKPOINTED':
            s['state']='CORRECTING' if s.get('known_failure') else 'INSPECTING'
            s.pop('reason',None)
    s['attempt_id']=turn

def read_selector(args):
    selection=['lines',args['start_line'],args.get('line_count',40)] if 'start_line' in args else ['bytes',args.get('offset',0)]
    return digest([args['path'],selection])

def record_read(s,args,result,threshold):
    if 'content' not in result:return
    start,end=result['start_offset'],result['end_offset']
    ident=digest([args['path'],start,end,hashlib.sha256(result['content'].encode()).hexdigest()])
    pages=s.setdefault('read_pages',{})
    page=pages.get(ident)
    if page is None:
        s['read_epoch']=s.get('read_epoch',0)+1
        page={'path':args['path'],'lines':[result['start_line'],result['end_line']],'bytes':[start,end],'seen':0}
        pages[ident]=page
    if page.get('warned_at')==s.get('read_epoch',0):
        # An unfamiliar selector can still yield the identical last page.
        result.update(end_turn=True,executed=True)
        s.update(state='CHECKPOINTED',reason=read_pause(page))
    page['seen']+=1
    result['read_progress']={'occurrence':page['seen'],'inspected':[{'path':x['path'],'lines':x['lines'],'bytes':x['bytes']} for x in list(pages.values())[-16:]]}
    if page['seen']>=threshold:
        page['warned_at']=s['read_epoch']
        result['read_progress']['next_action']='These exact bytes have already been inspected or reached the configured read limit. Use this excerpt for the regression test or patch, or select a different relevant range. Repeating this range without new evidence will pause the turn.'
    s.setdefault('read_selectors',{})[read_selector(args)]=ident

def read_pause(page):
    return f"Read paused for {page['path']} at bytes {page['bytes'][0]}–{page['bytes'][1]} (end exclusive). A prior result supplied this excerpt and a recovery hint. Resume with a targeted test, edit or different range."

def repeated_read(s,args):
    page=s.get('read_pages',{}).get(s.get('read_selectors',{}).get(read_selector(args)))
    return page if page and page.get('warned_at')==s.get('read_epoch',0) else None

def refresh(snap,s):
    if snap.exists():
        stat=snap.stat();key=[stat.st_ino,stat.st_size,stat.st_mtime_ns]
        if key!=s.get('stamp'):
            revision,archive=fingerprint(snap)
            if revision!=s.get('revision'):
                s.pop('analysis_verification',None)
                s.update(state='IMPLEMENTING',verification=None,exports=[],attempts={},failed_attempts={},failed_calls=0,read_pages={},read_selectors={},read_epoch=0,writes=s.get('writes',0)+1)
            elif archive!=s.get('artifact_revision'):
                s['exports']=[]
                s['read_epoch']=s.get('read_epoch',0)+1
            s.update(revision=revision,artifact_revision=archive,stamp=key)
def observe(snap,s,action,args,result,turn_id,lease):
    evidence.initialize(s)
    refresh(snap,s)
    begin_attempt(s,turn_id,lease)
    s.setdefault('request_id',turn_id)
    s.pop('reason',None)
    if action=='read_file':record_read(s,args,result,limits()['same_call'])
    if action in ('test_project','verify_project'):
        if action=='verify_project' and args.get('run_tests') and evidence.verification_ok(args,result):
            evidence.resolve(s,'operation:'+action+':'+evidence.digest(args),result)
        observation=digest([action,args,result.get('exit_code'),result.get('verification_state'),result.get('tests'),result.get('diagnostics')])
        history=s.setdefault('inspection_checks',[])
        if observation not in history:
            history.append(observation);del history[:-64]
            s['read_epoch']=s.get('read_epoch',0)+1
    if action=='plan_task':
        s.update(required_deliveries=list(dict.fromkeys(s.get('required_deliveries',[])+args['deliverables'])),state='PLANNING')
    if action in ('write_file','append_file','apply_patch') and (result.get('written') or result.get('applied')):
        s['last_write']={'path':args.get('path'),'revision':s['revision'],'attempt_id':turn_id}
        if action=='write_file' and args['path'].endswith('.py'):
            result['next_action']='Saved. For a regression or repair, run the relevant tests on this revision now. Use verify_project with the source and test paths and run_tests=true. An identical rewrite adds no evidence.'
    if action=='renew_workspace':
        s['state']=s.pop('paused_from',s.get('state','IMPLEMENTING'))
        if s['state']=='AWAITING_AUTHORIZATION':s['state']='CORRECTING' if s.get('known_failure') else 'IMPLEMENTING'
    if action=='verify_project' and args.get('run_tests'):
        suite=result.get('tests');ind=result.get('operator_tests')
        suite=suite if isinstance(suite,dict) else {}
        ind=ind if isinstance(ind,dict) else {}
        review=result.get('test_review',{})
        flags=list(review.get('flags',[]))
        interfaces=review.get('interfaces',[])
        previous=s.get('interfaces',{})
        for name in args.get('paths',[]):
            visible=[entry for entry in interfaces if entry.startswith(name+': ')]
            removed=set(previous.get(name,[]))-set(visible)
            if removed:flags.append('Public interface changed: '+', '.join(sorted(removed))[:400])
            previous[name]=visible
        s['interfaces']=previous
        old=s.get('expectations',{})
        new=review.get('expectations',{})
        if any(k in new and new[k]!=v for k,v in old.items()):flags.append('An observed test changed. Check the justification in TASK.md and review against the original requirement.')
        s['expectations']=new
        approved=s.get('review',{})
        approved_flags=approved.get('flags',[]) if approved.get('revision')==s.get('revision') else []
        prior=s.get('test_inventory',{})
        if set(prior)-set(review.get('assertions',{})):flags.append('Previously observed tests were removed. Review against original requirements.')
        if any(n>review.get('assertions',{}).get(k,0) for k,n in prior.items()):flags.append('Previously observed assertion count decreased. Review the changed expectations.')
        flags=[f for f in dict.fromkeys(s.get('review_flags',[])+flags) if f not in approved_flags][:24]
        s['test_inventory']={k:max(n,prior.get(k,0)) for k,n in (prior|review.get('assertions',{})).items()}
        s.update(verification={'revision':s.get('revision'),'syntax':result.get('syntax',{}),'imports':result.get('imports',{}),'tests':suite,'independent_tests':ind.get('state'),'verified':False,'interfaces':review.get('interfaces',[])},review_flags=flags)
        failed=sum(v for group in (suite,ind) for k in ('errors','failures') if type(v:=group.get(k,0)) is int)
        passed=evidence.verification_ok(args,result)
        s['verification']['verified']=passed
        s['verification']['policy_version']=2
        if not passed:result['verification_state']='incomplete_or_failed'
        if passed:
            evidence.resolve(s,'project_suite',result,args['paths'])
            if evidence.suite_ok(ind):evidence.resolve(s,'independent_suite',result,args['paths'])
            s.update(state='CORRECTING' if s['known_failure'] else 'REVIEWING',misses=0,best=None,writes=0)
        else:
            if s.get('best') is None or failed<s['best']:s.update(best=failed,misses=0)
            else:s['misses']=s.get('misses',0)+1
            independent_error=ind.get('diagnostics') if ind.get('state')=='failed' else None
            failure=result.get('import_error') or independent_error or result.get('diagnostics') or 'Verification incomplete or failed.'
            independent_pending=ind.get('state')=='unexecuted' and 'reason' in ind
            key='project_suite' if independent_pending or evidence.suite_ok(ind) else 'independent_suite'
            evidence.record(s,'required_verification_failure',key,result,failure,True,args['paths'])
            s.update(state='CORRECTING',writes=0)
    if action=='test_project':evidence.command(s,args,result)
    if action=='analysis_report':
        requirement='analysis:'+evidence.digest(s['analysis_contract'])
        import analysis_contract
        if result.get('checks_matched') is True and analysis_contract.verified(s['analysis_contract'],result):
            evidence.resolve(s,requirement,result)
            evidence.resolve(s,'operation:'+action+':'+evidence.digest(args),result)
            s['analysis_verification']={'revision':s.get('revision'),'artifact_sha256':result['artifact_sha256'],'receipt':evidence.digest(result['analysis_evidence'])}
            s['state']='CORRECTING' if s.get('known_failure') else 'COMPLETED'
        else:
            evidence.record(s,'required_verification_failure',requirement,result,'A required analysis probe disagreed with the owner contract.',True)
            s['state']='CORRECTING'
        result['end_turn']=True
    exp=action in ('export_file','export_archive','export_project')
    if exp and result.get('delivered'):
        target={'export_archive':'@archive','export_project':'@patch'}.get(action,args.get('path'))
        s['exports']=list(dict.fromkeys(s['exports']+[target]))
        verified=s.get('verification') or {}
        required=s.get('required_deliveries',['@archive'])
        if not set(required)-set(s['exports']):
            s['state']='COMPLETED' if not s.get('analysis_contract') and verified.get('policy_version')==2 and verified.get('revision')==s.get('revision') and verified.get('verified') and verified.get('independent_tests')=='passed' and not s.get('review_flags') and not s.get('known_failure') else 'REVIEWING'
            result['end_turn']=True
        elif 'required_deliveries' not in s:result['end_turn']=True
        else:s['state']='EXPORTING'
    if result.get('error') and result.get('command_observation') not in ('exploratory_failure','expected_negative'):s['failed_calls']=s.get('failed_calls',0)+1
    policy=limits()
    if not exp and (s.get('failed_calls',0)>=policy['unsuccessful_verifications'] or s.get('writes',0)>=policy['unverified_writes'] or s.get('misses',0)>=policy['unsuccessful_verifications']):
        s.update(state='CHECKPOINTED',reason='Progress budget reached. Review the recorded failures and run a focused verification.')
        result['end_turn']=True
    if action=='task_status' and not snap.exists():s['state']='PLANNING'
    save(snap,s)
    result['task_state']=snapshot(s) if action in ('task_status','verify_project') else {k:s[k] for k in ('state','attempt_id','revision','reason','known_failure') if k in s}
