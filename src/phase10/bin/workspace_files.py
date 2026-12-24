"""Scoped file tools and their WebUI schemas."""
from contextlib import contextmanager
import json
import os
import time
from pathlib import Path
import consent
import delivery
from localhttp import fields, ToolError
from workjob import project_root

NAMES={
 'analysis_report':('Execute the owner-declared Analysis contract on its original subject. Return actual static evidence and any explicit offline probes. Emit an in-chat report or deliver the requested Markdown. Supply only project.',['project'],[]),
 'plan_task':('Register required deliverables for this task. Use relative file paths, @archive or @patch. Maintain original requirements, interfaces, test expectations, failure history and justified test changes in TASK.md.',['project','deliverables'],[]),
 'task_status':('Resume this saved chat and project. Returns TASK.md, last verification and original user-message references. Page message references with message_offset. Supply message_id and a character offset to retrieve original requirements.',['project'],['message_id','offset','message_offset']),
 'list_files':('List up to 100 checkout paths. Pass next_offset to continue.',['project'],['offset']),
 'read_file':('Use either start_line and optional line_count (1–100), or a UTF-8 byte offset. Omit offset on line reads. Returns inclusive actual line span, half-open byte span, and up to 8192 UTF-8 bytes. Check read_progress and reuse visible source. If a line is clipped, continue at next_offset.',['project','path'],['offset','start_line','line_count']),
 'write_file':('Atomically create or replace a UTF-8 source file. Supply literal content as a separate field. For a small correction to a large file, use a short apply_patch covering only the changed lines. Full replacements are atomic. Prior versions are kept by the service. expected_bytes is an optional optimistic check.',['project','path','content'],['expected_bytes']),
 'append_file':('Append one UTF-8 chunk at the exact existing byte count returned by write_file.',['project','path','offset','content'],[]),
 'apply_patch':('Edit existing source without rewriting the file: pass path, old_text copied exactly once from read_file, and content containing the replacement. Omit path and old_text for a unified Git diff in content.',['project','content'],['path','old_text']),
 'verify_project':('Compile the named Python files and optionally run Python unittest discovery offline. Reports counts and delivery evidence. An original acceptance/ directory supplies independent read-only tests in a separate sandbox. Check operator_tests and verification_state.',['project','paths'],['run_tests']),
 'export_file':('Deliver one ordinary file, including binaries, to this saved chat. Return the exact view and download links.',['project','path'],[]),
 'export_archive':('Deliver the entire project as a ZIP, including source, tests and empty directories. Git internals are excluded.',['project'],[]),
 'renew_workspace':('Only for interactive recovery when access is missing. Active task access renews transparently. Cannot override denial.',['project'],[])}
def schema(endpoints):
    limits=delivery.settings()
    types={'deliverables':{'type':'array','items':{'type':'string'},'minItems':1,'maxItems':32},'expected_bytes':{'type':'integer','minimum':0},'message_id':{'type':'string','maxLength':160},'project':{'type':'string','description':'Exact directory ID from the assignment or list_projects.assigned. Put the filename in path, never in project.','pattern':'^'+consent.PROJECT.pattern.removesuffix(r'\Z')+'$','maxLength':511},'path':{'type':'string','maxLength':1024},
           'paths':{'type':'array','items':{'type':'string','maxLength':1024},'minItems':1,'maxItems':32},
           'message_offset':{'type':'integer','minimum':0},'start_line':{'type':'integer','minimum':1},'line_count':{'type':'integer','minimum':1,'maximum':100},'offset':{'type':'integer','minimum':0},'content':{'type':'string','maxLength':limits['chunk_bytes']},'run_tests':{'type':'boolean'}}
    types['old_text']={'type':'string','minLength':1,'maxLength':limits['chunk_bytes']}
    for name,(desc,required,opt) in NAMES.items():
        if 'content' in required:desc+=f" Up to {limits['chunk_bytes']} UTF-8 bytes per call and {limits['file_bytes']} per text file."
        if name.startswith('export_'):desc+=f" Limit {limits['artifact_bytes']} bytes. Report delivery only on delivered=true."
        job={'type':'object','properties':{k:types[k] for k in required+opt},'required':required,'additionalProperties':False}
        body={'type':'object','properties':{'job':job},'required':['job'],'additionalProperties':False}
        endpoints['/files/'+name]={'post':{'operationId':name,'description':desc,'requestBody':{'required':True,'content':{'application/json':{'schema':body}}},'responses':{'200':{'description':'Workspace receipt'},'default':{'description':'Structured error'}}}}

def validate(name,data):
    fields(data,['job']);req=data['job'];_,required,opt=NAMES[name];fields(req,required,opt)
    project_root(req['project'])
    limits=delivery.settings()
    if 'expected_bytes' in req and (type(req['expected_bytes'])!=int or not 0<=req['expected_bytes']<=2**31):raise ToolError('invalid_arguments')
    if 'message_offset' in req and (type(req['message_offset'])!=int or not 0<=req['message_offset']<=2**31):raise ToolError('invalid_arguments')
    if 'message_id' in req and (not isinstance(req['message_id'],str) or not 1<=len(req['message_id'])<=160):raise ToolError('invalid_arguments')
    if 'path' in req:delivery.relative(req['path'])
    if 'deliverables' in req:
        targets=req['deliverables']
        if not isinstance(targets,list) or not 1<=len(targets)<=32:raise ToolError('invalid_arguments')
        for target in targets:
            if target not in ('@archive','@patch'):delivery.relative(target)
    if 'paths' in req:
        if not isinstance(req['paths'],list) or not 1<=len(req['paths'])<=32:raise ToolError('invalid_arguments')
        for path in req['paths']:delivery.relative(path)
    if 'run_tests' in req and type(req['run_tests'])!=bool:raise ToolError('invalid_arguments')
    if 'start_line' in req or 'line_count' in req:
        if 'offset' in req:raise ToolError('invalid_arguments','Use start_line and optional line_count for line reads. Omit offset entirely, or use offset alone for byte reads.')
        if type(req.get('start_line'))!=int or not 1<=req['start_line']<=2**31 or type(req.get('line_count',40))!=int or not 1<=req.get('line_count',40)<=100:raise ToolError('invalid_arguments')
    if 'offset' in req and (type(req['offset'])!=int or not 0<=req['offset']<=2**31):raise ToolError('invalid_arguments')
    if name=='apply_patch' and ('path' in req or 'old_text' in req):
        if 'path' not in req or not isinstance(req.get('old_text'),str) or not req['old_text']:
            raise ToolError('invalid_arguments','For an exact edit supply path, nonempty old_text and replacement content.')
    if 'content' in req:
        if not isinstance(req['content'],str):raise ToolError('invalid_arguments')
        if len(req['content'].encode())+len(req.get('old_text','').encode())>limits['chunk_bytes']:
            raise ToolError('request_too_large',f"Use up to {limits['chunk_bytes']} UTF-8 bytes per write, append or patch. Append at the observed byte offset.")
    return dict(req,action=name,chunk_limit=limits['chunk_bytes'],file_limit=limits['file_bytes'])

def grant(ctx,project):
    if not ctx:raise ToolError('authorization_unavailable')
    with consent.db() as c:g=consent.trusted.decision(c,ctx,consent.RUN,{'project':project}) or consent.evaluate(c,ctx['user'],ctx['chat'],consent.RUN,project,'')
    if not g:raise ToolError('authorization_declined','Ask the operator for a scoped workspace grant for this saved chat.')
    return g

@contextmanager
def live(ctx,project,g):
    with consent.db() as c:
        c.execute('begin immediate')
        current=consent.trusted.decision(c,ctx,consent.RUN,{'project':project}) or consent.evaluate(c,ctx['user'],ctx['chat'],consent.RUN,project,'')
        if not current or current.get('task_key',current['lease'])!=g.get('task_key',g['lease']):raise ToolError('authorization_declined')
        yield

def renew(ctx,project,approve,snapshot):
    if not snapshot.is_file():raise ToolError('checkout_not_found','There is no retained checkout for this project and chat.')
    def prior(c):
        try:return consent.evaluate(c,ctx['user'],ctx['chat'],consent.RUN,project,'')
        except ToolError as exc:
            if exc.code!='authorization_expired':raise
    with consent.db() as c:
        valid=consent.trusted.decision(c,ctx,consent.RENEW,{'project':project}) or prior(c)
        if valid:return {'renewed':True,'project':project,'workspace_state':'retained_for_this_chat','already_authorized':True}
    minutes=approve(consent.RENEW,{'project':project},ctx).get('minutes',30)
    with consent.db() as c:
        c.execute('begin immediate');prior(c)
        consent.add(c,ctx['user'],ctx['chat'],consent.RUN,project,'allow',minutes)
    os.utime(snapshot,None)
    return {'renewed':True,'minutes':minutes,'project':project,'workspace_state':'retained_for_this_chat'}
