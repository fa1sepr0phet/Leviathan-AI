"""Apply reviewed same-schema Python service updates with an idle-slot check."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from dependencies import ROOT, sha


def apply(p, c, units, dry):
    from manage import (
        check_release,
        confined,
        verify_files,
        require,
        read,
        save,
        installed_release,
        ctl,
        ready,
        bindcheck,
    )

    check_release()
    manifest = verify_files(p)
    previous = read(p / "installed.json")
    current = installed_release()
    if previous["release"] == current:
        print("Already at this release.")
        return
    bindcheck(p, units)
    base = p / "config/release-payload.sha256"
    require(
        base.is_file() and sha(base) == previous["release"],
        "Missing verified update baseline",
    )

    def hashes(path):
        return {
            name: checksum
            for checksum, name in (
                line.split("  ", 1) for line in path.read_text().splitlines()
            )
        }

    old = hashes(base)
    new = hashes(ROOT / "manifests/release.sha256")
    changed = {k for k in old.keys() | new.keys() if old.get(k) != new.get(k)}
    supported = lambda k: k == "VERSION" or (
        k.startswith(("src/bin/", "src/phase10/bin/", "src/adapters/"))
        and k.endswith(".py")
        and k in old
        and k in new
    )
    require(
        all(supported(k) for k in changed),
        "This update changes installation format, dependencies or schema. A version-specific migration is required.",
    )
    status = subprocess.check_output([p / "bin/leviathan", "status"], text=True)
    state = json.loads(status[status.index("{") :])
    require(
        not any(state[k] for k in ("active_requests", "queued_requests", "transition")),
        "Inference is busy.",
    )
    require(
        not subprocess.check_output(
            [
                "systemctl",
                "--user",
                "list-units",
                "--state=running",
                "--no-legend",
                "leviathan-job-*",
            ]
        ),
        "Workspace jobs are active.",
    )
    import sqlite3

    policy = p / "phase10/private/tool-policy.sqlite3"
    if policy.exists():
        with sqlite3.connect(policy.as_uri() + "?mode=ro", uri=True) as conn:
            table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='owner_tasks'"
            ).fetchone()
            if table:
                require(
                    not conn.execute(
                        "SELECT 1 FROM owner_tasks WHERE status='active' AND deadline>unixepoch()"
                    ).fetchone(),
                    "An owner task is active.",
                )
    targets = {}
    for k in sorted(changed - {"VERSION"}):
        relative = k.removeprefix("src/")
        if relative.startswith("adapters/"):
            relative = (
                "runtime/webui-0.14.0/lib/python3.12/site-packages/" + Path(k).name
            )
        require(relative in manifest["checksums"], "Unsupported managed path")
        data = (ROOT / k).read_text().replace("@ROOT@", str(p)).encode()
        compile(data, relative, "exec")
        targets[confined(p, p / relative)] = data
    if dry:
        print("Compatible code update:", len(targets), "files.")
        return
    backup = p / "updates" / previous["release"]
    require(
        not backup.exists(),
        "Update backup already present. Inspect it before retrying.",
    )
    backup.mkdir(parents=True)
    records = [
        *targets,
        base,
        p / "installed.json",
        p / "prepared.json",
        p / "config/production-manifest.json",
    ]
    for f in records:
        copy = backup / f.relative_to(p)
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, copy)
    ctl("stop", *units)
    try:
        for f, data in targets.items():
            with tempfile.NamedTemporaryFile(dir=f.parent, delete=False) as stream:
                stream.write(data)
                os.fchmod(stream.fileno(), f.stat().st_mode & 0o777)
            os.replace(stream.name, f)
            manifest["checksums"][str(f.relative_to(p))] = sha(f)
        save(p / "config/production-manifest.json", manifest)
        verify_files(p)
        shutil.copyfile(ROOT / "manifests/release.sha256", base)
        for f in (p / "installed.json", p / "prepared.json"):
            save(f, read(f) | {"release": current})
        ctl("start", *units)
        ready(p)
    except BaseException:
        ctl("stop", *units)
        for f in records:
            shutil.copy2(backup / f.relative_to(p), f)
        verify_files(p)
        ctl("start", *units)
        raise
    print("Updated. Previous managed files retained at", backup)
