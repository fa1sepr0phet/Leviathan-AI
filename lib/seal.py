"""Maintainer command. Seal only Git-indexed regular files in release payload roots."""
import hashlib
from pathlib import Path
import subprocess

from payload import INDEX, ROOT, TOP, TREES, safe_name

names = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
for name in sorted(n for n in names if n):
    if name == INDEX or not (name in TOP or name.split("/")[0] in TREES):
        continue
    safe_name(name)
    path = ROOT / name
    if not path.is_file() or path.resolve() != path:
        raise ValueError("Missing regular release source")
    print(hashlib.sha256(path.read_bytes()).hexdigest() + "  " + name)
