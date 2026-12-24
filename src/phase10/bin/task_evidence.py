"""Revision-bound workspace observations. A process status is not a test oracle."""
import hashlib
import json
import re
import shlex
import uuid

FAIL = re.compile(r'^\s*(?:FAIL(?:ED|URES?)?\b|ERROR:|Ran 0 tests\b)', re.I | re.M)
TEST = re.compile(r'\b(?:unittest|pytest|ctest|cargo|make|gradle[w]?|mvn|jest|test\w*|verify\w*|check\w*|lint\w*|build\w*|gcc|g\+\+|clang|javac)\b', re.I)

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def failed_text(result):
    return any(FAIL.search(str(result.get(k,''))) for k in ('stdout','stderr','diagnostics'))

def simple_args(command):
    if re.search(r'[;&|<>$`\n\\*?]',command):
        return []
    try:return shlex.split(command)
    except ValueError:return []

def classify(command,result,codes,analysis=False):
    rc=result.get('exit_code')
    argv=simple_args(command)
    test=bool(TEST.search(command))
    if rc in (126,127) and ('not found' in str(result.get('stderr','')).lower() or 'permission denied' in str(result.get('stderr','')).lower()):
        return 'invocation_failure'
    # A CLI may print an error message when it correctly rejects invalid input.
    # Test failure banners still require investigation, even with an expected exit.
    suite_failure=any(re.search(r'^\s*(?:FAIL(?:ED|URES?)?\b|Ran 0 tests\b)',str(result.get(k,'')),re.I|re.M) for k in ('stdout','stderr'))
    if rc in codes and type(rc) is int and 0<rc<=255 and argv and not test and not suite_failure and not result.get('truncated'):
        return 'expected_negative'
    if type(rc) is int and rc==0 and rc in codes and not failed_text(result):
        return 'command_returned'
    if test or failed_text(result):return 'required_verification_failure'
    if argv and (analysis or argv[0].startswith('./') or argv[0] in ('nm','file','readelf','rg','grep','which','ls','objdump','type')):
        return 'exploratory_failure'
    return 'unclassified_execution_failure'

def initialize(s):
    if 'failures' not in s:
        s['failures']=[]
        if s.get('known_failure'):
            record(s,'legacy_unclassified','legacy',{},s['known_failure'],True)
            s['failures'][-1]['id']=digest(['legacy',s.get('revision'),s['known_failure']])[:32]
    return s

def record(s,kind,requirement,observed,message,blocking,paths=()):
    entry={'id':uuid.uuid4().hex,'kind':kind,'requirement':requirement,
           'revision':s.get('revision'),'attempt':s.get('attempt_id'),'evidence_sha256':digest(observed),
           'message':str(message)[-900:],'blocking':blocking,'paths':sorted(paths)}
    s['failures'].append(entry)
    sync(s)
    return entry['id']

def sync(s):
    pending=[e for e in s['failures'] if e['blocking'] and 'resolution' not in e]
    s['known_failure']=pending[-1]['message'] if pending else None

def resolve(s,requirement,observed,paths=()):
    for entry in s['failures']:
        if entry['requirement']==requirement and 'resolution' not in entry and set(entry['paths'])<=set(paths):
            entry['resolution']={'kind':'reverified','revision':s.get('revision'),'evidence_sha256':digest(observed),'attempt':s.get('attempt_id')}
    sync(s)

def suite_ok(v):
    if not isinstance(v,dict) or failed_text(v):return False
    keys=('run','passed','failures','errors','skipped','expected_failures','unexpected_successes')
    return (all(type(v.get(k)) is int and v[k]>=0 for k in keys) and v['run']>0
            and v['run']==v['passed'] and all(v[k]==0 for k in keys[2:])
            and v.get('state')=='passed' and v.get('successful') is True)

def verification_ok(args,res):
    paths=set(args.get('paths',[]))
    independent=res.get('operator_tests',{})
    return bool(paths and isinstance(independent,dict) and all(isinstance(res.get(k),dict) for k in ('syntax','imports')) and res.get('verification_state')=='passed' and res.get('runner_exit_code')==0
                and all(set(res.get(k,{}))==paths and all(v=='passed' for v in res[k].values()) for k in ('syntax','imports'))
                and not res.get('source_changes_during_tests') and not failed_text(res) and not res.get('truncated')
                and suite_ok(res.get('tests')) and (suite_ok(independent) or independent.get('state')=='unexecuted' and 'reason' in independent))

def command(s,args,res):
    cmd=args['command'];key='command:'+digest(cmd)
    kind=classify(cmd,res,args.get('expected_exit_codes',[0]),bool(s.get('analysis_contract')))
    res['command_observation']=kind
    if kind=='command_returned':
        # A successful lookup resolves its own exploratory/launch problem only.
        for e in s['failures']:
            if e['requirement']==key and e['kind'] in ('exploratory_failure','invocation_failure') and not e.get('resolution'):
                e['resolution']={'kind':'command_ran','revision':s.get('revision'),'evidence_sha256':digest(res)}
        sync(s)
        return
    blocking=kind in ('required_verification_failure','unclassified_execution_failure')
    if kind=='required_verification_failure' and simple_args(cmd) in (['python3','-m','unittest','discover'],['python','-m','unittest','discover']):
        key='project_suite'
    res['observation_id']=record(s,kind,key,res,'Sandbox command returned '+str(res.get('exit_code'))+' ('+kind+').',blocking)
    if blocking:s.update(state='CORRECTING',verification=None)
