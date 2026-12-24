"""Fail closed on changed installed programs, settings, profiles and unit templates."""

import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
manifest = json.loads((root / "config/production-manifest.json").read_bytes())
for rel, expected in manifest["checksums"].items():
    if not rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
        raise SystemExit("Invalid integrity record")
    with (root / rel).open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise SystemExit("Managed file integrity failure: " + rel)
