"""Owner-selected, reproducible inspection of an unchanged original subject."""
import hashlib
import json
import re

from localhttp import ToolError
from delivery import relative
from task_evidence import digest, failed_text

def parse(raw):
    try:
        c=json.loads(raw)
        if not isinstance(c,dict) or set(c)-{'path','symbol','probes','report'}:raise ValueError
        relative(c['path'])
        if 'symbol' in c and not re.fullmatch(r'[\w.$:@-]{1,128}',c['symbol']):raise ValueError
        probes=c.get('probes',[])
        if not isinstance(probes,list) or len(probes)>8:raise ValueError
        for p in probes:
            if set(p)!={'argv','exit','stdout'} or type(p['exit']) is not int or not 0<=p['exit']<=255:raise ValueError
            if not isinstance(p['stdout'],str) or len(p['stdout'].encode())>1024:raise ValueError
            if not isinstance(p['argv'],list) or len(p['argv'])>16 or any(not isinstance(a,str) or len(a)>128 or not a.isprintable() for a in p['argv']):raise ValueError
        report=c.get('report','chat')
        if report!='chat' and (relative(report)==c['path'] or not report.endswith('.md')):raise ValueError
        return c
    except (KeyError,ValueError,TypeError):raise ToolError('invalid_arguments','Analysis requires a relative path, optional symbol, explicit argv/exit/stdout probes and chat or a new .md report path.') from None

def collect(contract,inspect,probe):
    path=contract['path']
    records=[]
    def static(mode):
        result=inspect(mode,contract.get('symbol') if mode=='function' else None)
        try:
            ev=json.loads(result['evidence'])
            ident=ev['subject']['identity']
            if not re.fullmatch('[0-9a-f]{64}',ident['sha256']) or ev['subject']['name']!=path.rsplit('/',1)[-1]:raise ValueError
            if mode=='artifact':
                if ev['operation']!='inspect_analysis_view' or not ident.get('format'):raise ValueError
                details={'format':ident['format'],'architecture':ident.get('architecture')}
            else:
                code=ev['normalized_result']
                if ev['operation']!='procedure_pseudo_code' or ev['provider']['id']!='ghidra' or not isinstance(code,str) or not code.strip() or ev.get('parameters',{}).get('procedure')!=contract['symbol']:raise ValueError
                details={'symbol':contract['symbol'],'decompilation':code[:3500],'excerpt_truncated':len(code)>3500}
            return dict(operation=ev['operation'],artifact_sha256=ident['sha256'],provider=ev['provider']['id'],
                        receipt=digest(result),evidence_id=ev['evidence_id'],**details)
        except (KeyError,ValueError,TypeError):raise ToolError('execution_failed','Static evidence was missing, incomplete or did not identify the requested subject.') from None
    records.append(static('artifact'))
    if contract.get('symbol'):records.append(static('function'))
    sha=records[0]['artifact_sha256']
    if any(x['artifact_sha256']!=sha for x in records):raise ToolError('offset_conflict','Subject changed during static analysis.')
    for spec in contract.get('probes',[]):
        result=probe(spec['argv'])
        if result.get('artifact_sha256')!=sha:raise ToolError('offset_conflict','The dynamic and static subjects differ.')
        matched=(type(result.get('exit_code')) is int and result['exit_code']==spec['exit'] and
                 result.get('stdout')==spec['stdout'] and result.get('stderr')=='' and result.get('truncated') is False)
        records.append(dict(operation='execute original',argv=spec['argv'],expected_exit=spec['exit'],expected_stdout=spec['stdout'],
                            matched=matched,receipt=digest(result),**result))
    return records

def render(contract,records):
    data=json.dumps(records,ensure_ascii=True,indent=2)
    fence='`'*(1+max([2]+[len(x) for x in re.findall(r'`+',data)]))
    return ('## Analysis evidence\n\nSubject '+json.dumps(contract['path'])+'\n\n'+fence+'json\n'+data+'\n'+fence+
            '\n\nCoverage is limited to the recorded subject, static operations and exact probes. Other inputs and source-level interpretations remain unverified.\n')

def verified(contract,result):
    """Require the complete server-side receipt set, including any requested delivery."""
    records=result.get('analysis_evidence')
    if not isinstance(records,list) or not records or not all(isinstance(r,dict) for r in records):return False
    sha=result.get('artifact_sha256')
    if not isinstance(sha,str) or not re.fullmatch('[0-9a-f]{64}',sha):return False
    if any(r.get('artifact_sha256')!=sha or not re.fullmatch('[0-9a-f]{64}',str(r.get('receipt',''))) for r in records):return False
    first=records[0]
    if first.get('operation')!='inspect_analysis_view' or not first.get('format') or not first.get('evidence_id'):return False
    i=1
    if contract.get('symbol'):
        if i>=len(records):return False
        f=records[i];i+=1
        if f.get('symbol')!=contract['symbol'] or f.get('provider')!='ghidra' or f.get('operation')!='procedure_pseudo_code' or not f.get('decompilation'):return False
    probes=contract.get('probes',[])
    if len(records)-i!=len(probes):return False
    for spec,r in zip(probes,records[i:]):
        if (r.get('operation')!='execute original' or r.get('argv')!=spec['argv'] or type(r.get('exit_code')) is not int
                or r['exit_code']!=spec['exit'] or r.get('stdout')!=spec['stdout'] or r.get('stderr')!='' or r.get('truncated') is not False):return False
    text=render(contract,records)
    if result.get('analysis_report')!=text:return False
    path=contract.get('report','chat')
    if path!='chat':
        return (result.get('delivered') is True and result.get('source') in (None,path) and
                result.get('filename')==path.rsplit('/',1)[-1] and result.get('sha256')==hashlib.sha256(text.encode()).hexdigest())
    return True
