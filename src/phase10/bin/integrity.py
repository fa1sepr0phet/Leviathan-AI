#!/usr/bin/python3 -I
"""Verify installed Phase 10 program files. User documents and mutable data are excluded."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import sys
D=Path(__file__).resolve().parents[1]
P=Path('@ROOT@')
A=P/'runtime/acceptance'
ROOTS={'packages':D/'packages','browser':A/'browsers','playwright':A/'qa-venv'}
RECEIPT=D/'component-inventory.json.gz'
def identity(p):
    if p.is_symlink():
        return 'link:'+os.readlink(p)
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()
def inventory():
    out={}
    for prefix,base in ROOTS.items():
        for directory,dirs,files in os.walk(base):
            dirs[:]=[name for name in dirs if name!='__pycache__']
            for name in files+[name for name in dirs if (Path(directory)/name).is_symlink()]:
                p=Path(directory)/name
                if p.suffix!='.pyc' and (p.is_symlink() or p.is_file()):
                    out[prefix+'/'+str(p.relative_to(base))]=identity(p)
    return out
def verify(full):
    checks=json.loads((P/'config/production-manifest.json').read_text())['checksums']
    selected={f:h for f,h in checks.items() if f.startswith('phase10/')}
    if not selected:
        raise RuntimeError('Phase 10 manifest entries missing')
    for rel,h in selected.items():
        if identity(P/rel)!=h:
            raise RuntimeError('File integrity failed: '+rel)
    if full:
        with gzip.open(RECEIPT,'rt') as stream:
            known=json.load(stream)
        current=inventory()
        if known!=current:
            raise RuntimeError('Component inventory changed. Inspect before updating the inventory.')
        print('Verified',len(known),'runtime files or symlinks and',len(selected),'Phase 10 manifest entries.')
if __name__=='__main__':
    if sys.argv[1:]==['--record'] and not RECEIPT.exists():
        with gzip.open(RECEIPT,'xt') as f:
            json.dump(inventory(),f,sort_keys=True)
    elif sys.argv[1:]==['--startup']:
        verify(False)
    elif not sys.argv[1:]:
        verify(True)
    else:
        raise SystemExit('Use no arguments for full verification')
