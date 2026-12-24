"""Check a root-relative Git source tar against the reviewed release commit."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tarfile

# Open WebUI v0.14.0, commit f8e9e6cef585b4bb83029d717ac4bef47ddb2a28.
# These independent pins are also checked when reviewing the upstream notices.
ORIGINALS = {
    "notices/Open-WebUI-LICENSE": "5f1bd74c48bf13ab0f82e177ad9e637313b92533d20ead2593d49347a47fc232",
    "notices/Open-WebUI-LICENSE_HISTORY": "b1567cc9763241a41569e01f08272a167dac57273f717b95b31ba7b5ec935e17",
    "notices/Open-WebUI-LICENSE_NOTICE": "9de72254becbb9a317410a459447be7e8f042b911a846c58307319c77e50df00",
    "LICENSE": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
}
PATCH = "patches/open-webui-0.14.0.patch"
NOTICES = "THIRD_PARTY_NOTICES.md"
SCOPE = (
    "Original Leviathan code is licensed under Apache-2.0. "
    "The included Open WebUI patch contains upstream code covered by Open WebUI's applicable licenses. "
    "Separately installed software and model weights retain their respective licenses."
)


def verify(archive, revision):
    expected = {}
    tree = subprocess.check_output(["git", "ls-tree", "-rz", revision])
    for record in tree.rstrip(b"\0").split(b"\0"):
        header, path = record.split(b"\t", 1)
        mode, kind, oid = header.split()
        if kind != b"blob" or mode not in (b"100644", b"100755"):
            raise ValueError("Unexpected source tree entry")
        expected[path.decode()] = oid.decode()

    seen = set()
    texts = {}
    required = {*ORIGINALS, "README.md", NOTICES, PATCH}
    manifest = "manifests/attribution.sha256"
    with tarfile.open(archive, "r:*") as tar:
        for entry in tar:
            if entry.isdir():
                continue
            name = entry.name
            if name not in expected or name in seen or not entry.isfile() or entry.size > 2_000_000:
                raise ValueError(f"Unexpected archive entry: {name}")
            data = tar.extractfile(entry).read()
            oid = subprocess.check_output(["git", "hash-object", "--stdin"], input=data).decode().strip()
            if oid != expected[name]:
                raise ValueError(f"Archive differs from reviewed commit: {name}")
            seen.add(name)
            if name in required or name == manifest:
                texts[name] = data
    missing = (expected.keys() | required | {manifest}) - seen
    if missing:
        raise ValueError(f"Missing archive files: {sorted(missing)}")
    digests = {name: hashlib.sha256(texts[name]).hexdigest() for name in required}
    for name, pin in ORIGINALS.items():
        if digests[name] != pin:
            raise ValueError(f"Original license or notice differs: {name}")
    actual = texts[manifest].decode().splitlines()
    if sorted(actual) != sorted(f"{sha}  {name}" for name, sha in digests.items()):
        raise ValueError("Distribution attribution manifest differs")
    readme = " ".join(texts["README.md"].decode().split())
    notice = texts[NOTICES].decode()
    if SCOPE not in readme or any(f"]({path})" not in readme for path in (*ORIGINALS, NOTICES)):
        raise ValueError("Incomplete README license scope or notice links")
    for term in ("MIT", "BSD-3-Clause", "Open WebUI License", f"]({PATCH})",
                 *(f"]({path})" for path in ORIGINALS if path.startswith("notices/"))):
        if term not in notice:
            raise ValueError(f"Incomplete third-party attribution: {term}")
    print(f"Verified {len(seen)} packaged source files against {revision} and all required attributions.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--revision", default="HEAD")
    args = parser.parse_args()
    try:
        verify(args.archive, args.revision)
    except (ValueError, OSError, tarfile.TarError) as exc:
        parser.exit(1, f"Release attribution check failed: {exc}\n")
