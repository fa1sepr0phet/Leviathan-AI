#!/usr/bin/python3
"""Operator CLI and private, check-only consent socket."""
import argparse
import hashlib
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from localhttp import Handler, ToolError, chat_context, fields, serve
from netguard import domain
import trusted_task as trusted

BASE=Path(__file__).resolve().parents[1]
PRIVATE=BASE/'private'
POLICY=PRIVATE/'tool-policy.sqlite3'
RUN='Run workspace command'
DOC='Retrieve URL'
SEARCH='Search online'
INSPECT='Inspect artifact'
CREATE='Create empty Git project and allow offline commands in this chat for 30 minutes'
EXPORT='Deliver the specified retained artifact to local exports and this WebUI chat'
RENEW='Renew offline development access to the retained checkout for this chat for 30 minutes'
PROJECT=trusted.roots.PROJECT
DEFAULT_MINUTES=30

def db():
    c=sqlite3.connect(POLICY,timeout=5)
    c.row_factory=sqlite3.Row
    c.execute('CREATE TABLE IF NOT EXISTS grants (id TEXT PRIMARY KEY, principal TEXT, chat TEXT, operation TEXT, target TEXT, decision TEXT, expires INTEGER)')
    return c

def request_key(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()

def ticket(data):
    return PRIVATE/'grants'/request_key(data)

def add(c,user,chat,op,target,decision,minutes):
    # Grants are replaceable; retained checkout identity is independent of lease ID.
    c.execute('DELETE FROM grants WHERE principal=? AND chat=? AND operation=? AND target=?',(user,chat,op,target))
    gid=secrets.token_hex(12)
    c.execute('INSERT INTO grants VALUES (?,?,?,?,?,?,?)',(gid,user,chat,op,target,decision,int(time.time()+60*minutes)))
    return gid

def evaluate(c,user,chat,op,subject,exact):
    rows=c.execute('SELECT * FROM grants WHERE principal=? AND chat IN (?,?) AND operation=? AND target IN (?,?) ORDER BY (chat=?) DESC, expires DESC',(user,chat,'*',op,subject,exact,chat)).fetchall()
    now=time.time()
    for row in rows:
        if row['decision']=='revoked' or (row['decision']=='deny' and row['expires']>now):
            raise ToolError('authorization_declined')
    for row in rows:
        if row['expires']>now and row['decision']=='allow':
            return {'allowed':True,'lease':row['id'],'expires':row['expires']}
    if any(row['decision']=='allow' for row in rows):
        raise ToolError('authorization_expired')
    return None

def dialog(req):
    labels=req['labels']
    cmd=['/usr/bin/zenity','--text-info','--title=Leviathan tool permission','--width=760','--height=500','--timeout=60','--ok-label=Allow once','--cancel-label=Deny']
    cmd.extend('--extra-button='+label for label in labels)
    try:
        r=subprocess.run(cmd,input=req['display'],capture_output=True,text=True,timeout=65)
        chosen=r.stdout.strip()
        if chosen in labels and r.returncode in (0,1):return chosen
        if r.returncode==5:return 'expired'
        if r.returncode==0 and not chosen:return 'once'
        if r.returncode==1 and not chosen and not any(x in r.stderr.lower() for x in ('cannot open display','failed to open display','gtk_init','failed to connect')):return 'deny'
    except subprocess.TimeoutExpired:return 'expired'
    except OSError:pass
    return 'unavailable'

def desktop(data,context,subject):
    labels=[]
    if context and data.get('operation') in (CREATE,RENEW):
        labels=['Approve for 60 minutes','Approve for 120 minutes']
    elif context and subject:
        labels=['Allow this chat (30 min)','Allow this scope across my chats (30 min)']
        if data['operation']==RUN:labels.extend(['Allow this chat (60 min)','Allow this chat (120 min)'])
    # Show untrusted strings as JSON, escaping controls and Unicode direction overrides.
    display=json.dumps(data,ensure_ascii=True,indent=2)
    if labels and not subject:
        display+='\n\nAllow once issues a 30-minute development grant for this project and chat. Select a duration button for a longer grant. Export requires its own approval.'
    elif labels:
        display+='\n\nScoped approval covers '+json.dumps(subject,ensure_ascii=True)+' for this operation. Workspace command approval permits offline editing and execution. A domain grant permits public HTTPS requests to that exact host, including URL paths and query strings. Review what may be sent.\nChat: '+context['chat']
    cmd=['/usr/bin/systemd-run','--user','--quiet','--pipe','--wait','--collect','--service-type=exec','-p','RuntimeMaxSec=70','/usr/bin/python3','-B',str(Path(__file__).resolve()),'--desktop']
    try:
        r=subprocess.run(cmd,input=json.dumps({'display':display,'labels':labels}),capture_output=True,text=True,timeout=74)
        choice=json.loads(r.stdout) if r.returncode==0 else 'unavailable'
    except subprocess.TimeoutExpired:choice='expired'
    except (OSError,ValueError):choice='unavailable'
    if choice=='once':return 'once'
    if choice in ('Approve for 60 minutes','Approve for 120 minutes') and choice in labels:return int(choice.split()[2])
    if choice in ('Allow this chat (60 min)','Allow this chat (120 min)') and choice in labels:return ('chat',int(choice.split('(')[1].split()[0]))
    if choice in labels:return 'chat' if choice==labels[0] else '*'
    if choice=='deny':return 'deny'
    raise ToolError('authorization_expired' if choice=='expired' else 'authorization_unavailable')

def authorize(data):
    fields(data,['operation','value'],['context'])
    op,value=data['operation'],data['value']
    if op not in (SEARCH,DOC,RUN,INSPECT,CREATE,EXPORT,RENEW):raise ToolError('unsupported_operation')
    context=data.get('context',{})
    if not isinstance(context,dict):raise ToolError('invalid_arguments')
    ctx=chat_context({'X-Leviathan-User':str(context.get('user','')),'X-Leviathan-Chat':str(context.get('chat','')),'X-Leviathan-Run':str(context.get('run',''))})
    if context!=ctx:raise ToolError('invalid_arguments')
    user,chat=ctx.get('user',''),ctx.get('chat','')
    exact_req={'operation':op,'value':value}
    exact='exact:'+request_key(exact_req)
    subject=''
    if op in (RUN,INSPECT,CREATE,EXPORT,RENEW):
        if not isinstance(value,dict) or not isinstance(value.get('project'),str) or not PROJECT.fullmatch(value['project']):raise ToolError('invalid_arguments')
        if op==RUN:subject=value['project']
    elif not isinstance(value,str) or not value or len(value)>2048:raise ToolError('invalid_arguments')
    elif op==DOC:subject=domain(value)
    with db() as c:
        verdict=trusted.decision(c,ctx,op,value) or evaluate(c,user,chat,op,subject,exact)
        if verdict:return verdict
        approval=dict(exact_req,context={k:ctx[k] for k in ('user','chat') if k in ctx}) if op in (CREATE,EXPORT,RENEW) else exact_req
        f=ticket(approval)
        try:
            age=time.time()-f.stat().st_mtime
            f.unlink()
            if not 0<=age<=120:raise ToolError('authorization_expired')
            return {'allowed':True}
        except FileNotFoundError:pass
    choice=desktop(approval,ctx,subject)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        existing=evaluate(c,user,chat,op,subject,exact)
        if choice=='deny':
            add(c,user,chat,op,exact,'deny',5)
        elif existing:return existing
        elif type(choice)==int and op in (CREATE,RENEW) and choice in (60,120):return {'allowed':True,'minutes':choice}
        elif choice=='once':return {'allowed':True}
        else:
            scope,minutes=choice if isinstance(choice,tuple) else (choice,DEFAULT_MINUTES)
            gid=add(c,user,chat if scope=='chat' else '*',op,subject,'allow',minutes)
            return {'allowed':True,'lease':gid,'expires':c.execute('SELECT expires FROM grants WHERE id=?',(gid,)).fetchone()[0]}
    raise ToolError('authorization_declined')

class Consent(Handler):
    def action(self,path,data):
        if path=='/public-reference':
            fields(data,['context','query'])
            ctx,query=data['context'],data['query']
            if not isinstance(ctx,dict) or not isinstance(query,str) or len(query)>400:raise ToolError('invalid_arguments')
            with db() as c:
                row=trusted.applicable(c,ctx)
                if not row:return {'trusted':False}
                exact='exact:'+request_key({'operation':SEARCH,'value':query})
                try:evaluate(c,ctx['user'],ctx['chat'],SEARCH,'',exact)
                except ToolError as exc:
                    if exc.code!='authorization_expired':raise
                scope=json.loads(row['scope'])
                if query in scope['queries']:return {'query':query}
                if len(scope['queries'])+len(scope['urls'])!=1:
                    raise ToolError('destination_not_allowed','Select one of the public references declared by the owner.')
                return {'url':scope['urls'][0]} if scope['urls'] else {'query':scope['queries'][0]}
        if path=='/search-results':
            fields(data,['context','query','links'])
            ctx=data['context'];links=data['links']
            if not isinstance(links,list) or len(links)>5:raise ToolError('invalid_arguments')
            with db() as c:
                c.execute('begin immediate')
                if trusted.decision(c,ctx,SEARCH,data['query']):
                    for link in links:
                        domain(link)
                        c.execute('insert or ignore into owner_links values(?,?)',(ctx['chat'],link))
            return {'registered':True}
        if path!='/approve':raise ToolError('unsupported_operation')
        return authorize(data)

def cli():
    parser=argparse.ArgumentParser(description='Manage operator-issued local tool permissions.')
    commands=parser.add_subparsers(dest='action',required=True)
    for name in ('grant','deny'):
        p=commands.add_parser(name)
        session=p.add_mutually_exclusive_group(required=True)
        session.add_argument('--chat',help='saved Open WebUI chat UUID from its URL')
        session.add_argument('--all-my-chats',action='store_true',help='installation owner, across chats')
        scope=p.add_mutually_exclusive_group(required=True)
        scope.add_argument('--workspace');scope.add_argument('--domain')
        p.add_argument('--minutes',type=int,default=DEFAULT_MINUTES)
    commands.add_parser('list')
    commands.add_parser('revoke').add_argument('id')
    commands.add_parser('forget',help='remove a denial, revocation or expired record').add_argument('id')
    args=parser.parse_args()
    with db() as c:
        if args.action=='list':
            for r in c.execute('SELECT * FROM grants ORDER BY expires DESC'):
                status='expired' if r['expires']<=time.time() and r['decision']!='revoked' else r['decision']
                print(r['id'],status,r['chat'] or 'once',r['operation'],r['target'],time.strftime('%F %T',time.localtime(r['expires'])))
            return
        if args.action=='forget':
            if c.execute("DELETE FROM grants WHERE id=? AND (decision!='allow' OR expires<=?)",(args.id,time.time())).rowcount!=1:parser.error('Revoke an active grant before forgetting it')
            return
        if args.action=='revoke':
            if c.execute("UPDATE grants SET decision='revoked' WHERE id=?",(args.id,)).rowcount!=1:parser.error('Unknown grant ID')
            return
        if not 1<=args.minutes<=480:parser.error('Minutes must be between 1 and 480')
        p=Path('@ROOT@/conversations/webui.db')
        with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) as ui:
            if args.chat:
                row=ui.execute('SELECT user_id FROM chat WHERE id=?',(args.chat,)).fetchone()
                if not row:parser.error('Unknown saved chat')
                user,chat=row[0],args.chat
            else:
                rows=ui.execute("SELECT id FROM user WHERE role='admin'").fetchall()
                if len(rows)!=1:parser.error('Select a saved chat')
                user,chat=rows[0][0],'*'
        if args.workspace is not None:
            target=args.workspace;op=RUN
            if not PROJECT.fullmatch(target) or (BASE/'workspace'/target).is_symlink() or not (BASE/'workspace'/target).is_dir():parser.error('Select an existing workspace folder')
        else:
            target=domain('https://'+args.domain);op=DOC
            if target!=args.domain:parser.error('Use one lowercase public hostname')
        print(add(c,user,chat,op,target,'allow' if args.action=='grant' else 'deny',args.minutes))

if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:]==['--grant-stdin']:
        data=json.load(sys.stdin)
        if data.get('operation') in (CREATE,EXPORT,RENEW):
            fields(data,['operation','value','context'])
            ctx=data['context']
            if not isinstance(ctx,dict) or not ctx or ctx!=chat_context({'X-Leviathan-User':str(ctx.get('user','')),'X-Leviathan-Chat':str(ctx.get('chat',''))}):
                raise ToolError('invalid_arguments','Project creation and export require a specific user and chat.')
        else:
            fields(data,['operation','value'])
        ticket(data).touch()
    elif sys.argv[1:]==['--desktop']:
        print(json.dumps(dialog(json.load(sys.stdin))))
    elif sys.argv[1:]:cli()
    else:serve(BASE/'ipc/approval/consent.sock',Consent)
