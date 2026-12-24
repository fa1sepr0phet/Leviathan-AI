"""Provision user-scoped components. No shared database cluster is created."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from dependencies import CACHE, ROOT, get, sha, unpack

SEARX = "docker.io/searxng/searxng@sha256:3ef88db494711025b27edfc1139f172ac0963b9672d4bd207420d929594146a8"


def run(*args, **kw):
    return subprocess.run(args, check=True, **kw)


def setup(p, c, ui, managed):
    d = p / "phase10"
    pkg = d / "packages"
    cs = c["components"]
    if "research" in cs:
        secret = p / "config/searx.key"
        from manage import create_secret

        settings = d / "settings/settings.yml"
        settings.write_text(
            (ROOT / "manifests/searx.yml")
            .read_text()
            .replace("@FRESH@", create_secret(secret))
        )
        managed.append(settings)
        run("podman", "pull", SEARX)
    if "library" in cs:
        from manage import MODELS, create_secret

        m = MODELS["minilm"]
        embedding = get(m["url"], m["sha256"], CACHE / m["filename"])
        destination = pkg / "embedding/minilm.gguf"
        destination.parent.mkdir(exist_ok=True)
        if destination.resolve() != destination:
            raise ValueError("Unsafe embedding destination")
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as staged:
            temp = Path(staged.name)
            try:
                with embedding.open("rb") as source:
                    shutil.copyfileobj(source, staged)
                staged.flush()
                if sha(temp) != m["sha256"]:
                    raise ValueError("Embedding integrity mismatch")
                temp.replace(destination)
            finally:
                temp.unlink(missing_ok=True)
        with tempfile.TemporaryDirectory(dir=p) as tmp:
            run(
                "apt-get",
                "download",
                "postgresql-18",
                "postgresql-client-18",
                "postgresql-18-pgvector",
                cwd=tmp,
            )
            for file in Path(tmp).glob("*.deb"):
                run("dpkg-deb", "-x", file, pkg / "debs")
        isolate = d / "bin/isolate.py"
        pg = d / "state/pg"
        if not (pg / "PG_VERSION").exists():
            run(isolate, "pg-init")
        pwd = create_secret(p / "config/vector.key")
        # Offline single-user bootstrap. The password travels over stdin.
        run(
            isolate,
            "pg-bootstrap",
            input=(
                "DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='leviathan') THEN CREATE ROLE leviathan LOGIN; END IF; END $$;\nALTER ROLE leviathan PASSWORD '"
                + pwd
                + "';\nCREATE EXTENSION IF NOT EXISTS vector;\nGRANT CREATE ON SCHEMA public TO leviathan;\n"
            ).encode(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        (pg / "pg_hba.conf").write_text(
            "local postgres leviathan scram-sha-256\nlocal all all reject\n"
        )
        ui["PGVECTOR_DB_URL"] = (
            "postgresql://leviathan:" + pwd + "@/postgres?host=" + str(d / "ipc/vector")
        )
    if "analysis" in cs:
        components = json.loads((ROOT / "manifests/analysis.json").read_bytes())
        for name, info in components.items():
            archive = get(info["url"], info["sha256"], CACHE / info["filename"])
            if name == "node":
                unpack(archive, pkg / "node-v24.24.0-linux-x64")
            if name == "rea":
                dest = pkg / "rea/package"
                dest.parent.mkdir(exist_ok=True)
                unpack(archive, dest)
                if not (dest / "npm-shrinkwrap.json").is_file():
                    raise ValueError("Missing upstream pinned dependency tree")
                run(
                    "npm",
                    "ci",
                    "--omit=dev",
                    "--ignore-scripts",
                    "--no-audit",
                    "--no-fund",
                    cwd=dest,
                    env=dict(
                        os.environ,
                        PATH=str(pkg / "node-v24.24.0-linux-x64/bin")
                        + ":/usr/bin:/bin",
                    ),
                )
            if name in ("jadx-mcp", "apktool"):
                shutil.copyfile(archive, pkg / (name + ".jar"))
            if name == "jadx" and not (pkg / "jadx").exists():
                with tempfile.TemporaryDirectory(dir=p) as t:
                    run("unzip", "-q", archive, "-d", t)
                    Path(t).rename(pkg / "jadx")
            if name == "ghidra" and not (pkg / "ghidra").exists():
                with tempfile.TemporaryDirectory(dir=p) as t:
                    run("unzip", "-q", archive, "-d", t)
                    (pkg / "ghidra").mkdir()
                    (Path(t) / "ghidra_12.2_PUBLIC").rename(
                        pkg / "ghidra/ghidra_12.2_PUBLIC"
                    )
    if "render" in cs:
        env = p / "runtime/acceptance/qa-venv"
        browsers = p / "runtime/acceptance/browsers"
        run(p / "runtime/python-3.12.12/bin/python3", "-m", "venv", env)
        run(
            env / "bin/python",
            "-m",
            "pip",
            "--isolated",
            "install",
            "--require-hashes",
            "-r",
            ROOT / "manifests/render.lock",
        )
        run(
            env / "bin/python",
            "-m",
            "playwright",
            "install",
            "firefox",
            env=dict(
                os.environ,
                PLAYWRIGHT_BROWSERS_PATH=str(browsers),
                PLAYWRIGHT_HOST_PLATFORM_OVERRIDE="ubuntu24.04-x64",
            ),
        )
