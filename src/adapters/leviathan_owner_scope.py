"""Authenticated top-level WebUI assignment bridge, private workspace relay only."""
import asyncio
import contextvars
import http.client
import json
import re
from fastapi import HTTPException
_public=contextvars.ContextVar('leviathan_public_targets',default=())
_headers=contextvars.ContextVar('leviathan_operator_headers',default={})
def public_query(suggested):
    approved=_public.get()
    return suggested if not approved or suggested in approved else approved[0]
def current_headers():return _headers.get().copy()
def exchange(path,body,headers):
    con=http.client.HTTPConnection('127.0.0.1',8834,timeout=12)
    try:
        con.request('POST','/operator/'+path,json.dumps(body),{'Content-Type':'application/json',**headers})
        res=con.getresponse();data=json.load(res)
        if res.status!=200:raise HTTPException(res.status,data.get('error',{}).get('message','Assignment unavailable.'))
        return data
    finally:con.close()
async def begin(request,user,meta,new_chat,single):
    _headers.set({});_public.set(())
    if user.role!='admin' or not single or getattr(request.state,'internal',False) or getattr(request.state,'subagent',False):return
    msg=meta.get('user_message') or {}
    if msg.get('role')!='user' or not isinstance(msg.get('content'),str) or (msg.get('meta') or {}).get('internal'):return
    preset=meta.get('model_id')
    if preset not in ('leviathan-developer','leviathan-workspace','leviathan-research'):return
    chat,run,parent=(meta.get('chat_id',''),meta.get('message_id',''),msg.get('id',''))
    if not all(isinstance(x,str) and re.fullmatch('[0-9a-f-]{36}',x) for x in (chat,run,parent)):return
    headers={'X-Leviathan-User':user.id,'X-Leviathan-Chat':chat,'X-Leviathan-Run':run}
    data=await asyncio.to_thread(exchange,'assign',dict(preset=preset,parent=parent,new_chat=new_chat),headers)
    if data.get('trusted'):
        _headers.set(headers)
        _public.set(tuple(data['public']['queries']+data['public']['urls']))
    return data
async def check_active():
    headers=current_headers()
    if not headers:return None
    try:
        await asyncio.to_thread(exchange,'check',{},headers)
    except (OSError,ValueError,http.client.HTTPException,HTTPException):
        return 'No further inference was scheduled. Check the assignment in Workspace record to resume an exhausted budget or inspect a cancellation.'
    return None

async def cancel(user,meta):
    h=current_headers()
    if h and h.get('X-Leviathan-User')==user.id and h.get('X-Leviathan-Run')==meta.get('message_id'):
        await asyncio.to_thread(exchange,'cancel',{},h)
def guidance(data):
    contract=(data.get('public') or {}).get('analysis')
    if contract:
        return ('The owner declared a read-only analysis contract for project '+str(data['project'])+
                '. Call analysis_report with this project in job. It collects actual evidence and produces the requested report. Do not edit the subject or substitute a source test suite. Contract: '+contract[0])
    return ('Authenticated local assignment. Work through the requested steps in the assigned offline project. '
            'Use the exact assigned relative IDs. Open an existing project directly; create only a missing project. ' 
            'For builds, other assigned existing projects are read-only under /projects/<id>. Deliver the primary project last. Ordinary authorized tools and owner delivery already have task permission. '
            'Do not request renewal or poll status routinely. Use write_file for complete replacements, apply_patch for local edits, '
            'and the sandbox for rg searches and test execution. Use only declared public targets in research_documentation. '
            'Keep operator decisions and independent tests intact. Capture real test output before final verification. '
            'An independently supplied acceptance suite, current passing verification and delivered receipts are required for COMPLETED. '
            'Task scope: '+json.dumps({'project':data.get('project'),'projects':data.get('projects',[]),'public':data.get('public')},ensure_ascii=True))
