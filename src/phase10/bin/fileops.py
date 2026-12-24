"""Offline text-file operations. The caller runs this module in a fresh private namespace."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

def location(root, name):
    if not isinstance(name,str) or not name or len(name.encode())>1024 or any(ord(c)<32 or c=='\\' for c in name):
        raise ValueError
    parts=name.split('/')
    if any(p in ('','.','..','.git') for p in parts):raise ValueError
    p=root
    for part in parts:
        p=p/part
        if p.is_symlink():raise ValueError
    if p.exists() and (not p.is_file() or p.stat().st_nlink!=1):raise ValueError
    return p

def operate(work,req):
    action=req['action'];limit=req['chunk_limit'];maximum=req['file_limit']
    if action=='list_files':
        names=[]
        for root,dirs,files in os.walk(work):
            dirs[:]=sorted(d for d in dirs if d not in ('.git','__pycache__') and not (Path(root)/d).is_symlink())
            for f in sorted(files):
                p=Path(root)/f
                if p.is_file() and not p.is_symlink():
                    names.append(str(p.relative_to(work)))
                    if len(names)>40000:return {'error':'request_too_large'}
        names.sort();i=req.get('offset',0)
        return {'files':names[i:i+100],'total':len(names),'next_offset':i+100 if i+100<len(names) else None}
    if action=='apply_patch' and 'old_text' not in req:
        raw=req['content'].encode()
        if len(raw)>limit:return {'error':'request_too_large'}
        # git apply rejects paths outside the worktree and symlink traversal by default.
        args=['/usr/bin/git','-c','core.hooksPath=/dev/null','apply','-p1','--whitespace=nowarn']
        for flags in (['--check'],[]):
            proc=subprocess.run(args+flags+['-'],cwd=work,input=raw,capture_output=True,timeout=20)
            if proc.returncode:return {'error':'invalid_arguments'}
        return {'applied':True}
    path=location(work,req['path'])
    if action=='read_file':
        size=path.stat().st_size
        if 'start_line' in req:
            if size>maximum:return {'error':'request_too_large'}
            data=path.read_bytes()
            total=data.count(b'\n')+int(bool(data) and not data.endswith(b'\n'))
            first_line=req['start_line']
            offset=size
            selected_end=size
            if first_line<=total:
                offset=0
                for _ in range(first_line-1):offset=data.index(b'\n',offset)+1
                selected_end=offset
                for _ in range(req.get('line_count',40)):
                    newline=data.find(b'\n',selected_end)
                    if newline<0:
                        selected_end=size
                        break
                    selected_end=newline+1
            raw=data[offset:min(selected_end,offset+8192)]
            truncated=selected_end-offset>len(raw)
        else:
            offset=min(req.get('offset',0),size)
            with path.open('rb') as f:
                f.seek(offset);raw=f.read(8192)
                # Count the preceding LF-delimited source lines without unbounded allocation.
                f.seek(0);remaining=min(offset,size);first_line=1
                while remaining:
                    chunk=f.read(min(remaining,65536))
                    if not chunk:break
                    first_line+=chunk.count(b'\n');remaining-=len(chunk)
            truncated=offset+len(raw)<size
        try:text=raw.decode()
        except UnicodeDecodeError as exc:
            if exc.reason!='unexpected end of data' or len(raw)!=8192:raise ValueError from None
            raw=raw[:exc.start];text=raw.decode();truncated=True
        end=offset+len(raw)
        result={'path':req['path'],'bytes':size,'content':text,'start_offset':offset,'end_offset':end,
                'returned_bytes':len(raw),'start_line':first_line if raw else None,
                'end_line':first_line+raw.count(b'\n')-int(raw.endswith(b'\n')) if raw else None,
                'next_offset':end if end<size else None,'truncated':truncated}
        if 'start_line' in req:result['total_lines']=total
        return result
    data=req['content'].encode()
    if len(data)>limit:return {'error':'request_too_large'}
    if action=='apply_patch':
        old=req['old_text'].encode()
        if len(old)+len(data)>limit or path.stat().st_size>maximum:return {'error':'request_too_large'}
        if not old:raise ValueError
        current=path.read_bytes()
        current.decode('utf-8')
        start=current.find(old)
        if start<0 or current.find(old,start+1)>=0:return {'error':'offset_conflict'}
        data=current[:start]+data+current[start+len(old):]
        if len(data)>maximum:return {'error':'request_too_large'}
    if action=='write_file':
        current_size=path.stat().st_size if path.exists() else 0
        expected=req.get('expected_bytes')
        if expected is not None and expected!=current_size:return {'error':'offset_conflict'}
    if action=='append_file':
        if not path.exists() or path.stat().st_size!=req['offset']:return {'error':'offset_conflict'}
        if path.stat().st_size+len(data)>maximum:return {'error':'request_too_large'}
        data=path.read_bytes()+data
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        tmp=Path(f.name)
        try:
            f.write(data);f.flush()
            if path.exists():os.fchmod(f.fileno(),path.stat().st_mode & 0o777)
            os.replace(tmp,path)
        finally:tmp.unlink(missing_ok=True)
    receipt={'path':req['path'],'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
    if action=='write_file' and 4*len(data)<current_size:
        receipt['change_notice']='Full replacement removed over three quarters of the previous file. Review the diff before verification.'
    receipt['applied' if action=='apply_patch' else 'written']=True
    return receipt

def verify(work,req):
    import json
    import platform
    result={'python_version':platform.python_version(),'syntax':{},'tests':{'state':'unexecuted'}}
    before={}
    for name in req['paths']:
        path=location(work,name)
        if not path.exists():result['syntax'][name]='missing';continue
        if path.stat().st_size>req['file_limit']:result['syntax'][name]='too_large';continue
        source=path.read_bytes();before[name]=hashlib.sha256(source).digest()
        try:compile(source,name,'exec',dont_inherit=True);state='passed'
        except (SyntaxError,ValueError):state='failed'
        result['syntax'][name]=state
    # Run imports only inside the bounded offline verification job.
    import ast
    result['imports']={}
    review={'expectations':{},'assertions':{},'interfaces':[],'flags':[]}
    for name in req['paths']:
        if result['syntax'].get(name)!='passed':
            result['imports'][name]='unexecuted'
            continue
        loader="""import sys,pathlib,importlib,runpy
p=pathlib.Path(sys.argv[1]).resolve()
names=[] if p.stem=='__init__' else [p.stem]
parent=p.parent
while (parent/'__init__.py').is_file():
    names.insert(0,parent.name)
    parent=parent.parent
sys.path[:0]=[str(parent),'.']
if names and all(n.isidentifier() for n in names):
    mod=importlib.import_module('.'.join(names))
    if pathlib.Path(getattr(mod,'__file__','') or '').resolve()!=p:
        raise ImportError('The module name resolves to another file')

else:runpy.run_path(str(p),run_name='__leviathan_import_check__')
"""
        with tempfile.TemporaryFile() as err:
            proc=subprocess.run(['/usr/bin/python3','-IB','-c',loader,name],cwd=work,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=err,timeout=15)
            result['imports'][name]='passed' if proc.returncode==0 else 'failed'
            if proc.returncode:
                err.seek(max(0,err.tell()-1500))
                result['import_error']=err.read().decode(errors='replace')
        tree=ast.parse(location(work,name).read_bytes())
        for node in tree.body:
            if isinstance(node,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)) and not node.name.startswith('_'):
                signature=node.name if isinstance(node,ast.ClassDef) else node.name+'('+ast.unparse(node.args)+')'
                if len(review['interfaces'])<60:review['interfaces'].append((name+': '+signature)[:240])
    for path in sorted(work.rglob('test*.py'))[:128]:
        if path.is_symlink() or path.stat().st_size>req['file_limit']:continue
        try:tree=ast.parse(path.read_bytes())
        except (ValueError,SyntaxError):continue
        for n in ast.walk(tree):
            if not isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) or not n.name.startswith('test'):continue
            if len(review['assertions'])>=256:break
            key=str(path.relative_to(work))+':'+n.name
            nodes=list(ast.walk(n))
            assertions=sum(isinstance(x,ast.Assert) or (isinstance(x,ast.Call) and isinstance(x.func,ast.Attribute) and x.func.attr.startswith('assert')) for x in nodes)
            review['expectations'][key]=hashlib.sha256(ast.dump(n,include_attributes=False).encode()).hexdigest()
            review['assertions'][key]=assertions
            if not assertions and len(review['flags'])<12:review['flags'].append('Review test without a direct assertion: '+key)
            if any(isinstance(x,ast.ExceptHandler) and (x.type is None or getattr(x.type,'id','') in ('AssertionError','Exception','BaseException')) and not any(isinstance(y,ast.Raise) for y in ast.walk(x)) for x in nodes) and len(review['flags'])<12:
                review['flags'].append('Review caught exceptions or assertions in '+key)
    result['test_review']=review
    if not req.get('run_tests',False):return result
    script="""import json,sys,unittest
sys.path.insert(0,'.')
suite=unittest.defaultTestLoader.discover(sys.argv[1])
class Counts(unittest.TextTestResult):
    passed=0
    def addSuccess(self,test):
        super().addSuccess(test)
        self.passed+=1
r=unittest.TextTestRunner(verbosity=1,resultclass=Counts).run(suite)
print(json.dumps(dict(run=r.testsRun,passed=r.passed,failures=len(r.failures),errors=len(r.errors),skipped=len(r.skipped),expected_failures=len(r.expectedFailures),unexpected_successes=len(r.unexpectedSuccesses),successful=r.wasSuccessful())))
"""
    with tempfile.TemporaryFile() as output,tempfile.TemporaryFile() as diag:
        start='/input/acceptance' if req.get('operator_tests') else '.'
        p=subprocess.run(['/usr/bin/python3','-IB','-c',script,start],cwd=work,stdout=output,stderr=diag,timeout=60)
        stdout_bytes=output.tell();stderr_bytes=diag.tell()
        output.seek(max(0,stdout_bytes-4096));diag.seek(max(0,stderr_bytes-2500))
        result['diagnostics']=diag.read().decode(errors='replace')
        lines=output.read().splitlines()
        result.update(stdout=b'\n'.join(lines[:-1]).decode(errors='replace'),stderr=result['diagnostics'],truncated=stdout_bytes>4096 or stderr_bytes>2500,runner_exit_code=p.returncode)
        try:
            counts=json.loads(lines[-1])
            state='failed' if p.returncode or not counts['successful'] else 'unexecuted' if not counts['run'] else 'partial' if counts['skipped'] or counts['expected_failures'] else 'passed'
            result['tests']=dict(counts,state=state)
        except (IndexError,KeyError,TypeError,ValueError):result['tests']={'state':'execution_failed','exit_code':p.returncode}
    changed=[]
    for name,digest in before.items():
        try:
            path=location(work,name)
            if path.stat().st_size>req['file_limit'] or hashlib.sha256(path.read_bytes()).digest()!=digest:changed.append(name)
        except (ValueError,OSError):changed.append(name)
    result['source_changes_during_tests']=changed
    result['verification_state']='passed' if not changed and all(v=='passed' for v in result['imports'].values()) and all(v=='passed' for v in result['syntax'].values()) and result['tests']['state']=='passed' else 'incomplete_or_failed'
    return result
