"""Scan staged Git blobs locally. Emit rule names and paths only."""

import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=root)


rules = {
    "private key": rb"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----",
    "provider credential": rb"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|sk-(?:proj-)?[A-Za-z0-9_-]{32,}|AKIA[A-Z0-9]{16}|hf_[a-zA-Z0-9]{25,})",
    "bearer literal": rb"(?i)Bearer\s+[A-Za-z0-9_./+-]{20,}",
    "password in URL": rb"://[^@/\s\x22\x27:]+:[^@/\s\x22\x27]{8,}@",
    "signed token": rb"eyJ[A-Za-z0-9_-]{12,}\.eyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{10,}",
    "local home": rb"/home/(?!USER\b|example\b)[a-z][a-z0-9_-]+/",
    "database": rb"\ASQLite format 3\x00",
}


def scan():
    seen = 0
    problems = []
    for blob in git("ls-files", "--stage", "-z").split(b"\x00"):
        if not blob:
            continue
        ref, name = blob.split(b"\t", 1)
        mode, oid, stage = ref.split()
        path = name.decode()
        seen += 1
        if mode not in (b"100644", b"100755") or stage != b"0":
            problems.append((path, "unexpected Git object"))
            continue
        data = git("cat-file", "blob", oid.decode())
        if len(data) > 2_000_000 or b"\x00" in data:
            problems.append((path, "binary or large file"))
        if re.search(
            r"(?i)(?:^|/)(?:\.env|\.codex|conversations|private|backups|exports|sessions)(?:/|$)|\.(?:gguf|sqlite3?|db|pem|qcow2|bin|key|whl|jar)$",
            path,
        ):
            problems.append((path, "excluded path"))
        problems.extend(
            (path, tag) for tag, rule in rules.items() if re.search(rule, data)
        )
    for file, tag in problems:
        print(tag, file, file=sys.stderr)
    if not seen or problems:
        return 1
    print("Local staged-blob scan passed:", seen, "files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(scan())
