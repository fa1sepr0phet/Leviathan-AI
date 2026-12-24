"""Print the reproducible software payload inventory from the release tree."""

from pathlib import Path
import hashlib

root = Path(__file__).resolve().parents[1]
names = [
    "configure",
    "install",
    "install-dependencies",
    "update",
    "verify",
    "uninstall",
    "VERSION",
]
files = [root / n for n in names]
for dirname in ("lib", "src", "patches", "manifests", "examples"):
    files.extend(
        p
        for p in (root / dirname).rglob("*")
        if p.is_file() and p.name != "release.sha256" and "__pycache__" not in p.parts
    )
for p in sorted(files):
    if p.is_symlink():
        raise ValueError("Unexpected payload symlink")
    print(hashlib.sha256(p.read_bytes()).hexdigest() + "  " + str(p.relative_to(root)))
