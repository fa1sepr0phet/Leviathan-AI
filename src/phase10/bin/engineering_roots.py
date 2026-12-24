"""Canonical workspace IDs and bounded, descriptor-relative input capture on Linux."""
import contextlib
import os
from pathlib import Path
import re
import shutil
import stat

from localhttp import ToolError

BASE = Path(__file__).resolve().parents[1]
WORKSPACE = BASE / 'workspace'
SEGMENT = r'[A-Za-z0-9_][A-Za-z0-9._ -]{0,95}'
PATTERN = rf'{SEGMENT}(?:/{SEGMENT}){{0,7}}'
PROJECT = re.compile(PATTERN + r'\Z')
FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
DIR = FLAGS | os.O_DIRECTORY

def validate(name):
    if (not isinstance(name, str) or len(name) > 511 or not PROJECT.fullmatch(name)
            or any(part.endswith(' ') for part in name.split('/'))):
        raise ToolError('invalid_arguments', 'Use a workspace-relative project ID, with up to eight ordinary path components.')
    return name

def mount_id(fd):
    with open(f'/proc/self/fdinfo/{fd}') as info:
        return next(line.split()[1] for line in info if line.startswith('mnt_id:'))

@contextlib.contextmanager
def directory(name=''):
    if name:
        validate(name)
    fd = os.open(WORKSPACE, DIR)
    try:
        mount = mount_id(fd)
        for part in name.split('/') if name else ():
            try:
                child = os.open(part, DIR, dir_fd=fd)
            except FileNotFoundError:
                raise ToolError('workspace_not_found') from None
            except (NotADirectoryError, PermissionError):
                raise ToolError('invalid_arguments', 'Project components must be ordinary, accessible directories.') from None
            os.close(fd)
            fd = child
            if mount_id(fd) != mount or os.fstat(fd).st_uid != os.getuid():
                raise ToolError('authorization_declined', 'Project must be owner-controlled and on the workspace filesystem.')
        yield fd
    finally:
        os.close(fd)

def identity(name):
    validate(name)
    with directory(name) as fd:
        st=os.fstat(fd)
        return st.st_dev, st.st_ino

def entries(parent, offset):
    if parent:
        validate(parent)
    with directory(parent) as fd:
        names=[]
        for entry in sorted(os.listdir(fd)):
            path=f'{parent}/{entry}' if parent else entry
            if not PROJECT.fullmatch(path) or len(path)>511:
                continue
            try:
                identity(path)
            except (ToolError, FileNotFoundError):
                continue
            names.append(path)
        return names[offset:offset+100], (offset+100 if offset+100<len(names) else None)

def capture(name, dest, expected, budget):
    """Capture regular files without following host links, including during concurrent changes."""
    def visit(src, target, mount, depth):
        if depth>128:
            raise ToolError('request_too_large')
        for entry in os.listdir(src):
            budget[0]+=1
            if budget[0]>40000:
                raise ToolError('request_too_large')
            p=target/entry
            st=os.stat(entry,dir_fd=src,follow_symlinks=False)
            if stat.S_ISLNK(st.st_mode):
                link=os.readlink(entry,dir_fd=src)
                if os.path.isabs(link):
                    raise ToolError('invalid_arguments','Absolute links cannot be included in a checkout.')
                p.symlink_to(link)
                links.append(p)
                continue
            isdir=stat.S_ISDIR(st.st_mode)
            if not isdir and not stat.S_ISREG(st.st_mode):
                raise ToolError('invalid_arguments','Special files cannot be included in a checkout.')
            fd=os.open(entry,(DIR if isdir else FLAGS|os.O_NONBLOCK),dir_fd=src)
            try:
                current=os.fstat(fd)
                if (not os.path.samestat(st,current) or mount_id(fd)!=mount or
                        (not isdir and (not stat.S_ISREG(current.st_mode) or current.st_nlink!=1))):
                    raise ToolError('invalid_arguments','Workspace inputs changed or contain hard links or mounted files.')
                if isdir:
                    p.mkdir(mode=0o700)
                    visit(fd,p,mount,depth+1)
                else:
                    budget[1]+=current.st_size
                    if budget[1]>320*1024*1024:
                        raise ToolError('request_too_large')
                    with p.open('xb') as out:
                        remaining=current.st_size
                        while remaining:
                            block=os.read(fd,min(1024*1024,remaining))
                            if not block:
                                break
                            out.write(block)
                            remaining-=len(block)
                    if remaining or os.read(fd,1) or os.fstat(fd).st_ctime_ns!=current.st_ctime_ns:
                        raise ToolError('offset_conflict','Workspace inputs changed during capture. Retry after the owner finishes editing.')
                    p.chmod(0o700 if current.st_mode & 0o111 else 0o600)
            finally:
                os.close(fd)
    links=[]
    dest.mkdir(mode=0o700,parents=True)
    with directory(name) as fd:
        st=os.fstat(fd)
        if expected and expected!=(st.st_dev,st.st_ino):
            raise ToolError('authorization_declined','The assigned directory was replaced. Assign its new identity in a fresh task.')
        visit(fd,dest,mount_id(fd),0)
    for link in links:
        try:
            safe=link.resolve().is_relative_to(dest)
        except (OSError, RuntimeError):
            safe=False
        if not safe:
            raise ToolError('invalid_arguments','A link leaves the assigned project.')

def capture_peer(snapshot, dest, budget):
    """Import regular files from a retained peer using the same relative-path rules as export."""
    import tarfile
    from delivery import relative
    # Do not use extractall on the host. The staging directory starts empty, and
    # only directories and exclusive, ordinary files are ever created inside it.
    dest.mkdir(mode=0o700)
    with tarfile.open(snapshot, 'r:') as tar:
        seen=set()
        for member in tar:
            budget[0]+=1
            if budget[0]>40000:raise ToolError('request_too_large')
            name=member.name.removeprefix('./')
            if name in ('','.'):continue
            if '.git' in name.split('/'):continue
            relative(name)
            if name in seen:raise ToolError('invalid_arguments','Duplicate entry in peer checkout.')
            seen.add(name)
            path=dest/name
            if member.isdir():
                path.mkdir(parents=True,exist_ok=True)
                continue
            if not member.isreg() or member.sparse or member.size<0:
                raise ToolError('invalid_arguments','Shared checkout inputs must be ordinary files or directories.')
            budget[1]+=member.size
            if budget[1]>320*1024*1024:raise ToolError('request_too_large')
            path.parent.mkdir(parents=True,exist_ok=True)
            with tar.extractfile(member) as inp,path.open('xb') as out:
                shutil.copyfileobj(inp,out)
            path.chmod(0o700 if member.mode & 0o111 else 0o600)
