"""Owner task admission. The private WebUI bridge admits a saved operator turn before inference."""
import engineering_roots as roots
import contextvars
import json
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path
from localhttp import ToolError
from netguard import domain

ROOT=Path(__file__).resolve().parents[1]
CONFIG=Path(os.environ.get('LEVIATHAN_OWNER_CONFIG', ROOT/'private/owner-mode.json'))
JOB=contextvars.ContextVar('owner_job',default=None)
DEV=('leviathan-developer','leviathan-workspace')
PRESETS=(*DEV,'leviathan-research','leviathan-library','leviathan-ai')
NAME=roots.PROJECT
def config():
    if not CONFIG.exists():return {'enabled':False}
    cfg=json.loads(CONFIG.read_text())
    if type(cfg.get('minutes')) is not int or not 1<=cfg['minutes']<=480:raise ToolError('authorization_unavailable')
    return cfg

def schema(c):
    c.execute('create table if not exists owner_tasks(chat text primary key, owner text not null, preset text not null, project text, run text not null, status text not null, deadline real not null, lease text not null, lease_until real not null, scope text not null)')
    c.execute('create table if not exists owner_projects(name text primary key, owner text not null, chat text not null, dev integer not null, ino integer not null)')
    c.execute('create table if not exists owner_task_roots(chat text not null, owner text not null, name text not null, dev integer, ino integer, primary key(chat,owner,name))')
    c.execute('create table if not exists owner_links(chat text not null, link text not null, primary key(chat,link))')
def deny(msg):raise ToolError('authorization_declined',msg)
def owner_id(value):
    prefix=str(roots.WORKSPACE)+'/'
    value=value.strip().strip('`')
    if value.startswith(prefix):
        value=value[len(prefix):]
    return roots.validate(value)

def prose_project(text):
    # Read only the owner's opening assignment paragraph. Never scan attachments,
    # tool replies, quoted code blocks or model-generated messages for permissions.
    first=text.strip().split('\n\n',1)[0].split('```',1)[0][:1800]
    if not first or first.startswith(('>', '"', "'")):return None
    # An operand must follow a positive assignment verb or the explicit ownership
    # declaration. Never search arbitrary prose, pasted transcripts or later sentences.
    token=r'(`[^`\r\n]+`|[A-Za-z0-9_./-]+)(?=\s|[,:;!?]|$)'
    label=r'(?:workspace project|project|repository|repo)\s+'
    verbs=r'(?:please\s+)?(?:inspect|analy[sz]e|review|work on|use|open|test|fix|repair|build|edit|compile|create)\s+'
    qualifiers=r'(?:(?:the|my|our|existing|new|authorized)\s+){0,3}'
    own=(r'i authorize (?:static |offline )?(?:reverse engineering|analysis|inspection|testing|development) '
         r'(?:of|on)\s+(?:(?:my|our|the|own|locally|compiled|authorized)\s+)*'
         r'(?:(?:executable|program|binary|apk|application)(?:\s+named\s+[A-Za-z0-9_.-]+)?\s+in\s+)?')
    for prefix in (verbs+qualifiers+label,own+label):
        match=re.match(prefix+token,first,re.I)
        if match:return owner_id(match[1].rstrip('.'))
    match=re.match(verbs+token,first,re.I)
    if match:
        value=owner_id(match[1].rstrip('.'))
        try:roots.identity(value)
        except ToolError as exc:
            if exc.code!='workspace_not_found':raise
        else:return value
    return None

def members(c,row):
    return [v[0] for v in c.execute('select name from owner_task_roots where chat=? and owner=? order by name',(row['chat'],row['owner']))]

def bind(c,ctx,name):
    previous=c.execute('select 1 from owner_task_roots where chat=? and owner=? and name=?',(ctx['chat'],ctx['user'],name)).fetchone()
    if previous:return
    try:dev,ino=roots.identity(name)
    except ToolError as exc:
        if exc.code!='workspace_not_found':raise
        dev=ino=None
    c.execute('insert into owner_task_roots values(?,?,?,?,?)',(ctx['chat'],ctx['user'],name,dev,ino))

def binding(c,row,name):
    entry=c.execute('select dev,ino from owner_task_roots where chat=? and owner=? and name=?',(row['chat'],row['owner'],name)).fetchone()
    if entry:
        return tuple(entry) if entry[0] is not None else None
    if row['project']==name and registered(c,row['owner'],name):
        return roots.identity(name)
    return None

def assigned(c,row,name):
    return row['project']==name or name in members(c,row)

def scope(text,prose=True):
    # Only leading operator declarations can release text to the Internet.
    result={'urls':[],'queries':[],'deliver':[],'withhold':[]};project=None
    for line in text.splitlines()[:12]:
        name,sep,value=line.strip().partition(':')
        value=value.strip()
        if not sep or name.lower() not in ('project','projects','analysis','public url','public search','deliver'):break
        if name.lower() in ('project','projects'):
            ids=[owner_id(item) for item in value.split(',')]
            if project is None:project=ids[0]
            result.setdefault('projects',[]).extend(ids)
            if len(result['projects'])>16:raise ToolError('invalid_arguments','Assign up to sixteen projects in one task.')
        elif name.lower()=='analysis':
            from analysis_contract import parse
            if result.get('analysis'):raise ToolError('invalid_arguments','Declare one analysis contract.')
            result['analysis']=[json.dumps(parse(value),sort_keys=True)]
        elif name.lower()=='deliver':
            from delivery import relative
            for target in value.split(','):
                target=target.strip()
                if target=='@none':
                    result['withhold']=['exports'];continue
                if target not in ('@archive','@patch'):relative(target)
                result['deliver'].append(target)
        elif name.lower()=='public url':
            domain(value);result['urls'].append(value)
        elif 0<len(value)<=400 and value.isprintable():result['queries'].append(value)
        else:raise ToolError('invalid_arguments','Supply a public search phrase of at most 400 characters.')
    if re.search(r"\b(?:no (?:tests? or )?exports?|do not export|don't export)\b",text,re.I):result['withhold']=['exports']
    if project is None and prose:
        project=prose_project(text)
        if project:result['projects']=[project]
    return project,result

def scope_research(text):
    return scope(text,prose=False)

def admit(c,ctx,preset,parent,new_chat,ui):
    import consent
    cfg=config()
    if not cfg['enabled'] or cfg['owner']!=ctx.get('user') or preset not in PRESETS:return {'trusted':False}
    run=ctx.get('run');chat=ctx['chat'];user=ctx['user']
    if not run or not parent:return {'trusted':False}
    # Independent check against the authenticated user's saved turn, selected assistant and chat.
    row=ui.execute("""select u.content from chat_message u join chat_message a on a.chat_id=u.chat_id
        join chat ch on ch.id=u.chat_id join user p on p.id=ch.user_id
        where u.id=? and a.id=? and a.parent_id=? and u.role='user' and a.role='assistant'
        and a.model_id=? and a.user_id=p.id and u.user_id=p.id and p.id=? and p.role='admin'
        and ch.id=? and coalesce(a.done,0)=0""",(chat+'-'+parent,chat+'-'+run,parent,preset,user,chat)).fetchone()
    if not row:deny('The saved operator turn does not match this assistant request.')
    text=json.loads(row[0])
    if not isinstance(text,str):return {'trusted':False}
    project,permission=scope(text) if preset in DEV else scope_research(text)
    named=permission.pop('projects',[])
    if permission.get('analysis'):
        if preset not in DEV or len(named)!=1:raise ToolError('invalid_arguments','Declare one Project for an Analysis contract.')
        report=json.loads(permission['analysis'][0]).get('report','chat')
        if permission['deliver'] and permission['deliver']!=[report] or report!='chat' and permission['withhold']:
            raise ToolError('invalid_arguments','Declare the same downloadable report in Analysis and Deliver.')
        permission['deliver']=[] if report=='chat' else [report]
        if report=='chat':permission['withhold']=['exports']
    if not permission['urls'] and not permission['queries']:
        # Standalone, explicitly requested public searches contain only the submitted terms.
        simple=re.fullmatch(r'(?:research|search(?: online)?(?: for)?)\s+([^\r\n]{1,400})',text.strip(),re.I)
        if simple and simple[1].isprintable():
            target=simple[1].strip()
            if target.startswith('https://'):domain(target);permission['urls']=[target]
            else:permission['queries']=[target]
        elif re.search(r'\bofficial Python(?: 3(?:\.12)?)? (?:docs|documentation)\b',text,re.I):
            permission['urls']=['https://docs.python.org/3.12/']
    if project and preset not in DEV:deny('This preset has no development workspace.')
    if preset not in (*DEV,'leviathan-research'):return {'trusted':False}
    schema(c);c.execute('begin immediate')
    task=c.execute('select * from owner_tasks where chat=?',(chat,)).fetchone()
    if task:
        if task['owner']!=user or task['preset']!=preset:deny('Select the original assistant or start a new assignment.')
        if task['status']!='active' or task['deadline']<=time.time():return {'trusted':False,'closed':True}
        if len(set(members(c,task))|set(named))>16:raise ToolError('invalid_arguments','Assign up to sixteen projects in one task.')
        old=json.loads(task['scope'])
        if permission.get('analysis') and old.get('analysis')!=permission['analysis']:deny('Use a fresh owner assignment to change its analysis contract.')
        if old.get('analysis') and (set(named)-{task['project']} or permission.get('deliver') and permission['deliver']!=old['deliver']):deny('Use a fresh assignment to change analysis scope.')
        for k in permission:old[k]=list(dict.fromkeys(old.get(k,[])+permission[k]))[:64]
        c.execute('update owner_tasks set run=?,scope=?,project=coalesce(project,?) where chat=?',(run,json.dumps(old),project,chat))
        permission=old
    else:
        if text.splitlines()[:1]==['Interactive workspace'] or not(new_chat or project or any(permission.values())):return {'trusted':False}
        if preset=='leviathan-research' and not any(permission.values()):
            # Explicit research preset, simple standalone public question; never forward attachments or history.
            return {'trusted':False}
        if preset in DEV and c.execute("select 1 from owner_tasks where status='active' and preset in (?,?) and deadline>?",(*DEV,time.time())).fetchone():deny('One development assignment is already active. Finish or cancel it with owner-task.')
        c.execute('insert into owner_tasks values(?,?,?,?,?,?,?,?,?,?)',(chat,user,preset,project,run,'active',time.time()+60*cfg['minutes'],secrets.token_hex(12),0,json.dumps(permission)))
    for name in named:bind(c,ctx,name)
    current=c.execute('select * from owner_tasks where chat=?',(chat,)).fetchone()
    return {'trusted':True,'project':current['project'],'projects':members(c,current),'public':permission}

def applicable(c,ctx):
    if not ctx:return None
    schema(c)
    row=c.execute('select * from owner_tasks where chat=? and owner=?',(ctx['chat'],ctx['user'])).fetchone()
    if not row:return None
    cfg=config()
    if not cfg['enabled'] or row['owner']!=cfg['owner'] or not ctx.get('run') or row['run']!=ctx['run'] or row['status']!='active':deny('This assignment is closed, revoked, or superseded. Check the workspace record.')
    if row['deadline']<=time.time():raise ToolError('authorization_expired','Execution budget reached. The checkout is retained; the operator may resume the assignment.')
    return row

def registered(c,owner,name):
    root=ROOT/'workspace'/name
    if root.is_symlink() or not root.is_dir():return False
    st=root.stat()
    return bool(c.execute('select 1 from owner_projects where name=? and owner=? and dev=? and ino=?',(name,owner,st.st_dev,st.st_ino)).fetchone())

def decision(c,ctx,op,value):
    import consent
    row=applicable(c,ctx)
    if not row:return None
    scope=json.loads(row['scope'])
    name=value.get('project') if isinstance(value,dict) else None
    exact='exact:'+consent.request_key({'operation':op,'value':value})
    subject=name if op in (consent.RUN,consent.CREATE,consent.EXPORT,consent.RENEW,consent.INSPECT) else domain(value) if op==consent.DOC else ''
    for operation,target in [(op,subject)]+([(consent.RUN,name)] if name else []):
        try:consent.evaluate(c,ctx['user'],ctx['chat'],operation,target,exact)
        except ToolError as e:
            if e.code!='authorization_expired':raise
    if op in (consent.SEARCH,consent.DOC):
        ok=value in scope['queries'] if op==consent.SEARCH else (value in scope['urls'] or bool(c.execute('select 1 from owner_links where chat=? and link=?',(ctx['chat'],value)).fetchone()))
        if not ok:deny('Public retrieval is limited to the operator’s Public URL and Public search declarations and their search results.')
    elif op in (consent.CREATE,consent.RUN,consent.EXPORT,consent.RENEW,consent.INSPECT):
        if row['preset'] not in DEV or not isinstance(name,str) or not NAME.fullmatch(name):deny('This task has no matching workspace.')
        if op==consent.EXPORT:
            kind=value.get('kind','patch')
            item={'archive':'@archive','patch':'@patch','file':value.get('path')}.get(kind)
            if 'exports' in scope.get('withhold',[]) or (scope['deliver'] and item not in scope['deliver']):
                deny('This delivery is outside the scope set by the operator. The checkout is retained.')
        roots.validate(name)
        # A denied or revoked workspace also protects intersecting subtrees.
        for target, in c.execute("select target from grants where principal=? and chat in (?, '*') and operation=? and (decision='revoked' or (decision='deny' and expires>?))",(ctx['user'],ctx['chat'],consent.RUN,time.time())):
            if target==name or target.startswith(name+'/') or name.startswith(target+'/'):deny('This project intersects a denied workspace.')
        if op==consent.CREATE:
            if '/' in name and not assigned(c,row,name):deny('Name a nested project explicitly before creating it.')
            if (row['project'] or members(c,row)) and not assigned(c,row,name):deny('Select a fresh project within this assignment.')
            if binding(c,row,name) or os.path.lexists(roots.WORKSPACE/name):raise ToolError('project_exists')
        else:
            pinned=binding(c,row,name)
            if pinned is None and name in members(c,row):
                try:roots.identity(name)
                except ToolError as exc:
                    if exc.code=='workspace_not_found':raise ToolError('workspace_not_found','This assigned project does not exist yet. Use create_project with its exact ID.') from None
                    raise
            if pinned is None:
                # Only diagnose a file argument under an already pinned project.
                for assigned_name in members(c,row):
                    if name.startswith(assigned_name+'/') and binding(c,row,assigned_name)==roots.identity(assigned_name):
                        parent,_,leaf=name.rpartition('/')
                        try:
                            with roots.directory(parent) as fd:
                                import stat
                                is_file=stat.S_ISREG(os.stat(leaf,dir_fd=fd,follow_symlinks=False).st_mode)
                        except (ToolError,OSError):continue
                        if is_file:raise ToolError('invalid_arguments',f'Use project "{assigned_name}" and pass "{name[len(assigned_name)+1:]}" separately as path.')
            if pinned is None or pinned!=roots.identity(name):deny('This project has no matching assignment and directory identity. Name it in an owner assignment.')
    else:deny('Operation outside this assignment.')
    # A stable task id is separate from the service-side lease generation. The latter is never a model argument.
    lease=row['lease'];until=row['lease_until'];now=time.time()
    if until<=now:
        until=min(row['deadline'],now+300)
        lease=secrets.token_hex(12)
        c.execute('update owner_tasks set lease=?,lease_until=? where chat=?',(lease,until,ctx['chat']))
    return {'allowed':True,'trusted':True,'lease':lease,'task_key':row['chat'],'expires':until}

def resume(c,row):
    cfg=config()
    if not cfg['enabled'] or row['owner']!=cfg['owner'] or row['status']!='active' or row['deadline']>time.time():
        deny('Only a budget-exhausted active assignment may resume.')
    if row['preset'] in DEV and c.execute("select 1 from owner_tasks where chat!=? and preset in (?,?) and status='active' and deadline>?",(row['chat'],*DEV,time.time())).fetchone():
        deny('Another development assignment is active.')
    c.execute("update owner_tasks set deadline=?,run='',lease_until=0 where chat=?",(time.time()+60*cfg['minutes'],row['chat']))

def finish(c,ctx):
    if ctx.get('run'):
        c.execute("update owner_tasks set status='completed' where chat=? and owner=? and run=? and status='active'",(ctx['chat'],ctx['user'],ctx['run']))
