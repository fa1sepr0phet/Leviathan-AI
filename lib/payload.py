"""Trusted, standard-library-only bootstrap for the reviewed release."""
import contextlib
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = {"install-dependencies", "configure", "install", "verify", "update", "uninstall"}
TOP = COMMANDS | {"VERSION"}
TREES = {"src", "patches", "manifests", "examples", "lib"}
INDEX = "manifests/release.sha256"
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
REGULAR = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def safe_name(name):
    parts = name.split("/")
    if (not all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", s) for s in parts)
            or not (name in TOP or len(parts) > 1 and parts[0] in TREES)):
        raise ValueError("Invalid release path")
    return parts


def parse(raw):
    entries = {}
    for line in raw.decode("ascii").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (\S+)", line)
        if not match:
            raise ValueError("Invalid release manifest line")
        digest, name = match.groups()
        safe_name(name)
        if name in entries or name == INDEX:
            raise ValueError("Duplicate or recursive release entry")
        entries[name] = digest
    for name in entries:
        if any(str(a) in entries for a in Path(name).parents):
            raise ValueError("Conflicting release entries")
    if not TOP <= entries.keys() or not all(any(n.startswith(t + "/") for n in entries) for t in TREES):
        raise ValueError("Incomplete release manifest")
    return entries


def read_asset(rootfd, name):
    parts = safe_name(name)
    fd = os.dup(rootfd)
    try:
        for component in parts[:-1]:
            child = os.open(component, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        leaf = os.open(parts[-1], REGULAR, dir_fd=fd)
        with os.fdopen(leaf, "rb") as stream:
            if not stat.S_ISREG(os.fstat(leaf).st_mode):
                raise ValueError("Nonregular release asset")
            data = stream.read(2_000_001)
            if len(data) > 2_000_000:
                raise ValueError("Release asset exceeds limit")
            return data
    finally:
        os.close(fd)


def inventory(rootfd, entries):
    directories = {str(p) for name in entries for p in Path(name).parents}
    def inspect(fd, parent):
        for name in os.listdir(fd):
            if not parent and name not in TOP | TREES:
                continue
            path = parent + "/" + name if parent else name
            if path in directories:
                child = os.open(name, DIRECTORY, dir_fd=fd)
                try:
                    inspect(child, path)
                finally:
                    os.close(child)
            elif path not in entries and path != INDEX:
                raise ValueError("Unexpected release asset: " + path)
    inspect(rootfd, "")


@contextlib.contextmanager
def snapshot(root):
    fd = os.open(root, DIRECTORY)
    try:
        raw = read_asset(fd, INDEX)
        entries = parse(raw)
        inventory(fd, entries)
        with tempfile.TemporaryDirectory(prefix="leviathan-release-") as temp:
            stage = Path(temp)
            for name, digest in entries.items():
                data = read_asset(fd, name)
                if hashlib.sha256(data).hexdigest() != digest:
                    raise ValueError("Release integrity mismatch: " + name)
                dest = stage / name
                dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with dest.open("xb") as out:
                    out.write(data)
                dest.chmod(0o700 if name in COMMANDS or data.startswith(b"#!") else 0o600)
            (stage / INDEX).write_bytes(raw)
            inventory(fd, entries)
            for name, expected in entries.items():
                if hashlib.sha256(read_asset(fd, name)).hexdigest() != expected:
                    raise ValueError("Source changed during staging: " + name)
            if read_asset(fd, INDEX) != raw:
                raise ValueError("Manifest changed during staging")
            yield stage
    finally:
        os.close(fd)


def main():
    command, *args = sys.argv[1:]
    if command not in COMMANDS | {"--check"}:
        raise ValueError("Unknown release command")
    with snapshot(ROOT) as stage:
        if command == "--check":
            print("Verified release inventory and staged bytes.")
            return 0
        if command == "install-dependencies":
            argv = ["/bin/bash", stage / "lib/install-packages", *args]
        else:
            argv = ["/usr/bin/python3", "-IB", "-c",
                    "import sys; sys.path.insert(0, sys.argv.pop(1)); "
                    "from manage import run_cli; run_cli()",
                    str(stage / "lib"), command, *args]
        return subprocess.run(argv, cwd=Path.cwd()).returncode


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
