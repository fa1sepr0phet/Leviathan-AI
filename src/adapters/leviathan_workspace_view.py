"""Owner-scoped local WebUI workspace record. Render saved tool data strictly as text."""
from html import escape
import http.client
import json
import os
import re
import sqlite3
from pathlib import Path
from uuid import UUID
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_for_filename
from pygments.util import ClassNotFound
from open_webui.utils.auth import get_verified_user

router=APIRouter(prefix='/api/v1/leviathan/workspace')
root=Path(os.environ['DATA_DIR'])
def owned(chat,user):
    c=sqlite3.connect((root/'webui.db').as_uri()+'?mode=ro',uri=True)
    if not c.execute('select 1 from chat where id=? and user_id=?',(chat,user.id)).fetchone():
        c.close();raise HTTPException(404)
    return c
def page(title,body):
    style='body{font:16px system-ui;max-width:80rem;margin:2rem auto;padding:0 1rem;color:#222;background:#fafafa}h1,h2{line-height:1.2}summary{cursor:pointer;padding:.5rem 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:white;padding:.7rem}article,form{background:#fff;border:1px solid #aaa;padding:.8rem;margin:.6rem 0}a{color:#064b88}input,button,select{font:inherit;margin:.3rem;padding:.3rem}code{overflow-wrap:anywhere}'+HtmlFormatter().get_style_defs('.highlight')
    return HTMLResponse('<!doctype html><html lang="en"><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>'+escape(title)+'</title><style>'+style+'</style><main><h1>'+escape(title)+'</h1>'+body+'</main></html>',headers={'Cache-Control':'private, no-store','Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'self'",'Referrer-Policy':'same-origin','X-Content-Type-Options':'nosniff'})
def records(c,chat,user):
    query="select output from chat_message where chat_id=? and user_id=? and role='assistant' order by created_at,rowid"
    events=[];projects=set()
    for raw, in c.execute(query,(chat,user.id)):
        calls={}
        for item in json.loads(raw or 'null') or []:
            if item.get('type')=='function_call' and item.get('tool_id')=='server:workspace':
                try:
                    args=json.loads(item.get('arguments','{}'));p=args.get('job',args).get('project')
                except (ValueError,AttributeError,TypeError):p=None
                if isinstance(p,str) and re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9._ -]{0,95}(?:/[A-Za-z0-9_][A-Za-z0-9._ -]{0,95}){0,7}',p):projects.add(p)
                else:p=None
                calls[item['call_id']]=(item.get('name','Tool'),p)
            if item.get('type')=='function_call_output' and item.get('call_id') in calls:
                name,p=calls[item['call_id']]
                txt='\n'.join(x.get('text','') for x in item.get('output',[]) if isinstance(x,dict))
                try:data=json.loads(txt)
                except ValueError:data=txt
                events.append((name,p,item.get('status','unknown'),data))
    return events,projects
def work(op,chat,user,data):
    conn=http.client.HTTPConnection('127.0.0.1',8834,timeout=195)
    try:
        conn.request('POST','/operator/'+op,json.dumps(data if op in ('status','review','revoke_assignment','cancel_assignment','resume_budget') else {'job':data}),{'Content-Type':'application/json','X-Leviathan-User':user.id,'X-Leviathan-Chat':chat})
        r=conn.getresponse();return r.status,json.load(r)
    except (ValueError,OSError):return 503,{'error':{'code':'workspace_unavailable'}}
    finally:conn.close()
def format_result(data):
    return escape(json.dumps(data,ensure_ascii=False,indent=2) if not isinstance(data,str) else data)
def files(c,chat,user):
    return c.execute('select f.id,f.filename,f.meta,f.hash,f.path from file f join chat_file cf on cf.file_id=f.id where cf.chat_id=? and cf.user_id=? and f.user_id=? order by f.created_at desc',(chat,user.id,user.id)).fetchall()
@router.get('/{chat_id}')
def record(chat_id:UUID,offset:int=0,user=Depends(get_verified_user)):
    chat=str(chat_id);url='/api/v1/leviathan/workspace/'+chat
    with owned(chat,user) as c:
        events,projects=records(c,chat,user);delivered=files(c,chat,user)
    body='<a href="/c/'+chat+'">Back to conversation</a><h2>Task status</h2>'
    for project in sorted(projects):
        matching=[(name,status,d) for name,p,status,d in events if p==project]
        state=next((d['task_state'] for name,status,d in reversed(matching) if isinstance(d,dict) and isinstance(d.get('task_state'),dict)),{})
        if matching and 'authorization_' in str(matching[-1][2].get('error','') if isinstance(matching[-1][2],dict) else ''):state={'state':'AWAITING_AUTHORIZATION'}
        if not state:
            exports=[(st,d) for op,st,d in matching if op in ('export_archive','export_file','export_project')]
            state={'state':'No recorded lifecycle verification','last_tool':matching[-1][0] if matching else None,
                   'failed_export_calls':sum(st=='failed' for st,_ in exports),'successful_export_receipts':sum(isinstance(d,dict) and d.get('delivered') is True for _,d in exports)}
        code,live=work('status',chat,user,{'project':project})
        if code==200 and live.get('state')!='No recorded lifecycle verification':state=live
        retained=state.pop('retained_files',[])
        more=state.pop('more_retained_files',False)
        controls='<button name=op value=renew_workspace>Request authorization renewal</button>'
        assignment=live.get('assignment') if code==200 else None
        if assignment=='active':
            controls='<button name=op value=cancel_assignment>Cancel assignment</button><button name=op value=revoke_assignment>Revoke task authorization</button>'
        elif assignment=='budget_exhausted':controls='<button name=op value=resume_budget>Resume task budget</button>'
        elif assignment:controls=''
        body+='<article><strong>' +escape(project)+'</strong><pre>'+format_result(state or {'state':'No recorded lifecycle verification','last_tool':matching[-1][0] if matching else 'Unknown'})+'</pre><form method="post" action="'+url+'/action"><input type=hidden name=project value="'+escape(project,quote=True)+'">'+controls+'<button name=op value=export_archive>Export project ZIP</button><label>Retained file <input name=path placeholder="src/example.py"></label><button name=op value=export_file>Export file</button></form></article>'
        if retained:
            body+='<details><summary>Retained checkout files · '+escape(project)+'</summary>'
            for name,size in retained:
                body+='<form method=post action="'+url+'/action"><input type=hidden name=project value="'+escape(project,quote=True)+'"><input type=hidden name=path value="'+escape(name,quote=True)+'"><code>'+escape(name)+'</code> · '+str(int(size))+' bytes <button name=op value=export_file>Request export</button></form>'
            body+=('<p>Showing up to 100 paths. Use the path field for other files.</p>' if more else '')+'</details>'
        if state.get('review_flags'):
            body+='<form method=post action="'+url+'/action"><input type=hidden name=project value="'+escape(project,quote=True)+'"><input type=hidden name=revision value="'+escape(state['revision'],quote=True)+'"><label>Review justification <input required minlength=12 maxlength=1600 name=justification></label><button name=op value=review>Record operator review</button></form>'
    body+='<h2>Delivered files</h2>'
    count=0
    for id,name,meta,sha,path in delivered:
        meta=json.loads(meta or '{}')
        if not meta.get('sha256') or meta.get('chat_id')!=chat:continue
        count+=1;id=str(UUID(id));n=escape(name);u='/api/v1/files/'+id+'/content'
        body+='<article><strong>'+n+'</strong> · '+str(int(meta['size']))+' bytes · <a href="'+u+'?attachment=true">Download '+n+'</a>'
        if meta.get('content_type')=='text/plain':body+=' · <a href="'+url+'/preview/'+id+'">Preview '+n+'</a>'
        body+='<br>SHA-256 <code>'+escape(str(sha))+'</code><br>Revision <code>'+escape(meta.get('revision','Unavailable in legacy upload metadata'))+'</code></article>'
    if not count:body+='<p>No delivered files. Retained checkout files require an approved export.</p>'
    body+='<h2>Tool execution results</h2>'
    offset=max(0,offset)
    body+='<p>'+str(len(events))+' recorded tool results. '
    if offset:body+='<a href="?offset='+str(max(0,offset-30))+'">Newer results</a> '
    if offset+30<len(events):body+='<a href="?offset='+str(offset+30)+'">Older results</a>'
    body+='</p>'
    for name,project,status,data in list(reversed(events))[offset:offset+30]:
        body+='<details><summary>'+escape(name)+' · '+escape(status)+' · '+escape(project or '')+'</summary><pre>'+format_result(data)+'</pre></details>'
    return page('Workspace record',body)
@router.get('/{chat_id}/preview/{file_id}')
def preview(chat_id:UUID,file_id:UUID,user=Depends(get_verified_user)):
    chat=str(chat_id);id=str(file_id)
    with owned(chat,user) as c:
        row=next((r for r in files(c,chat,user) if r[0]==id),None)
    if not row:raise HTTPException(404)
    _,name,raw,sha,path=row;meta=json.loads(raw)
    expected=root/'uploads'/(id+'.bin')
    if meta.get('chat_id')!=chat or meta.get('content_type')!='text/plain' or meta.get('sha256')!=sha or Path(path)!=expected or expected.is_symlink():raise HTTPException(404)
    with expected.open('rb') as f:data=f.read(98305)
    text=data[:98304].decode(errors='replace')
    try:markup=highlight(text,get_lexer_for_filename(name),HtmlFormatter())
    except ClassNotFound:markup='<pre>'+escape(text)+'</pre>'
    return page(name,('<p>Preview limited to 96 KiB.</p>' if len(data)>98304 else '')+'<a href="/api/v1/files/'+id+'/content?attachment=true">Download original</a>'+markup)
@router.post('/{chat_id}/action')
def action(chat_id:UUID,request:Request,project:str=Form(...),op:str=Form(...),path:str=Form(''),revision:str=Form(''),justification:str=Form(''),user=Depends(get_verified_user)):
    chat=str(chat_id)
    if request.headers.get('origin')!=str(request.base_url).rstrip('/'):raise HTTPException(403)
    with owned(chat,user) as c:_,projects=records(c,chat,user)
    if project not in projects or op not in ('renew_workspace','export_file','export_archive','review','revoke_assignment','cancel_assignment','resume_budget'):raise HTTPException(403)
    args={'project':project}
    if op=='review':args.update(revision=revision,justification=justification)
    if op=='export_file':args['path']=path
    status,data=work(op,chat,user,args)
    return page('Workspace operation', '<a href="/api/v1/leviathan/workspace/'+chat+'">Open updated workspace record</a><pre>'+format_result(data)+'</pre>')
