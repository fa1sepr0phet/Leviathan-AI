"""Install the verified Leviathan distribution for one local Unix account."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import platform
import time
import urllib.error
import urllib.request
from pathlib import Path

from websocket_client import request as web_request
from payload import parse
from dependencies import CACHE, ROOT, get, sha

HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "leviathan-ai"
UNITS = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "systemd/user"
M = ROOT / "manifests"
MODELS = json.loads((M / "models-v1.json").read_bytes())
COMPONENTS = {"core", "workspace", "library", "research", "analysis", "cuda", "render"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(p):
    return json.loads(p.read_bytes())


def save(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        f.write((json.dumps(value, indent=2) + "\n").encode())
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, p)


def cmd(*a, **kw):
    return subprocess.run(a, check=True, **kw)


def ctl(*a):
    cmd("systemctl", "--user", *a)


def http(path, data=None, token=None):
    req = urllib.request.Request(
        "http://127.0.0.1:" + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": "Bearer " + token} if token else {}),
        },
    )
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
        req, timeout=180
    ) as r:
        return json.load(r)


def config(args):
    path = CONFIG / "installation.json"
    if path.exists():
        existing = read(path)
        if args.command == "configure":
            options = {x.split("=")[0] for x in sys.argv[2:]}
            selected = set(args.components.split(",")) | {"core"}
            if "render" in selected:
                selected.add("research")
            if selected & {"analysis", "research"}:
                selected.add("workspace")
            desired = dict(
                prefix=str(Path(args.prefix or HOME / "leviathan-ai").absolute()),
                components=sorted(selected),
                models=args.models.split(","),
                email=args.email,
                threads=args.threads,
                context=args.context,
                reserve=args.reserve,
                gpu_layers=args.gpu_layers,
                cpu_moe=args.cpu_moe,
            )
            for field, value in desired.items():
                require(
                    "--" + field.replace("_", "-") not in options
                    or existing.get(field) == value,
                    "Existing configuration differs for " + field,
                )
            for registration in args.register:
                name, _, file = registration.partition("=")
                require(
                    existing["registered"].get(name) == str(Path(file).resolve()),
                    "Existing model registration differs",
                )
        return existing
    require(args.command == "configure", "Run ./configure first.")
    prefix = Path(args.prefix or HOME / "leviathan-ai").absolute()
    require(
        prefix.is_relative_to(HOME)
        and prefix != HOME
        and prefix.resolve() == prefix
        and re.fullmatch(r"/[A-Za-z0-9_./-]+", str(prefix))
        and len(os.fsencode(prefix)) < 67,
        "Choose a short, new, nonsymlink path below your home without spaces.",
    )
    require(not prefix.exists(), "Installation directory already exists.")
    comps = set(args.components.split(",")) | {"core"}
    require(comps <= COMPONENTS, "Unknown component")
    if "analysis" in comps:
        comps.add("workspace")
    if "render" in comps:
        comps.add("research")
    if "research" in comps:
        comps.add("workspace")
    ids = args.models.split(",")
    require(
        ids
        and len(set(ids)) == len(ids)
        and all(x in MODELS and x != "minilm" for x in ids),
        "Unknown or duplicate generator",
    )
    require(
        not {"small", "q4"} <= set(ids), "Select one dense CPU control per installation"
    )
    existing = {}
    for v in args.register:
        name, sep, source = v.partition("=")
        require(
            sep and name in ids,
            "Use --register MODEL=/absolute/path with a selected model",
        )
        source = Path(source).resolve(strict=True)
        require(
            source.is_file()
            and source.stat().st_size == MODELS[name]["bytes"]
            and sha(source) == MODELS[name]["sha256"],
            "Registered weight differs from manifest",
        )
        existing[name] = str(source)
    require(
        all(MODELS[x]["url"] or x in existing for x in ids),
        "Local quantizations require --register",
    )
    require(
        re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", args.email or ""),
        "Supply a local owner email with --email (used only for login).",
    )
    cores = sorted(os.sched_getaffinity(0))
    require(
        1 <= args.threads <= len(cores)
        and 1024 <= args.context <= 65536
        and args.reserve >= 1024,
        "Invalid thread, context or VRAM setting",
    )
    require(
        0 <= args.gpu_layers <= 99 and 0 <= args.cpu_moe <= 48,
        "Invalid GPU or expert placement",
    )
    c = dict(
        gpu_layers=args.gpu_layers,
        cpu_moe=args.cpu_moe,
        version=1,
        prefix=str(prefix),
        uid=os.getuid(),
        gid=os.getgid(),
        components=sorted(comps),
        models=ids,
        registered=existing,
        email=args.email,
        threads=args.threads,
        context=args.context,
        reserve=args.reserve,
        identity=secrets.token_hex(16),
    )
    if not args.dry_run:
        save(path, c)
    return c


def units_for(c):
    names = ["api", "router", "web"]
    if "workspace" in c["components"]:
        names += ["consent", "workspace"]
    if "research" in c["components"]:
        names += ["research", "search-egress", "searx"]
    if "render" in c["components"]:
        names += ["render"]
    if "library" in c["components"]:
        names += ["vector", "embedding", "documents"]
    return ["leviathan-" + x + ".service" for x in names]


def validate_target(c):
    p = Path(c["prefix"])
    require(
        os.getuid() == c["uid"]
        and os.getgid() == c["gid"]
        and p.is_relative_to(HOME)
        and p != HOME
        and p.resolve() == p,
        "Target identity or path changed",
    )
    if p.exists():
        require(p.stat().st_uid == os.getuid() and not p.stat().st_mode & 0o077,
                "Unsafe installation directory")
        require(
            not (p / ".installation").is_symlink() and (p / ".installation").is_file()
            and (p / ".installation").read_text() == c["identity"],
            "Foreign destination",
        )
    return p


def bindcheck(p, units):
    for u in units:
        dest = UNITS / u
        require(
            not os.path.lexists(dest)
            or dest.is_symlink()
            and dest.readlink() == p / "services" / u,
            "Conflicting systemd unit " + u,
        )
        result = subprocess.run(
            ["systemctl", "--user", "show", "-p", "FragmentPath", "--value", u],
            capture_output=True,
            text=True,
            check=True,
        )
        if result.stdout.strip():
            require(
                Path(result.stdout.strip()).resolve() == p / "services" / u,
                "Service already provided elsewhere: " + u,
            )
    if not (p / "prepared.json").exists():
        for port in (3000, 8080):
            with socket.socket() as s:
                s.bind(("127.0.0.1", port))


def create_secret(path):
    if not path.exists():
        with path.open("x") as f:
            f.write(secrets.token_urlsafe(36))
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_mode & 0o077 == 0,
        "Unsafe credential file",
    )
    return path.read_text().strip()


def verify_files(p):
    m = read(p / "config/production-manifest.json")
    for k, v in m["checksums"].items():
        require(sha(p / k) == v, "Changed managed file: " + k)
    for b in (p / "runtime").glob("llama-*"):
        for k, v in read(b / "sha256.json").items():
            require(sha(b / k) == v, "Changed inference runtime: " + k)
    return m


def install_runtime(build, dest, files):
    """Publish one complete library tree and verify an existing tree before reuse."""
    for name, expected in files.items():
        original = build / "bin" / name
        require(
            Path(name).name == name
            and original.resolve().parent == (build / "bin").resolve(),
            "Invalid library path",
        )
        require(sha(original) == expected, "Build output changed")
    if dest.exists():
        require(
            not dest.is_symlink() and read(dest / "sha256.json") == files,
            "Existing runtime receipt differs",
        )
        require(
            {p.name for p in dest.iterdir()} == set(files) | {"sha256.json"},
            "Unexpected runtime files",
        )
        for name, expected in files.items():
            original, installed = build / "bin" / name, dest / name
            require(
                original.is_symlink() == installed.is_symlink()
                and (
                    not installed.is_symlink()
                    or original.readlink() == installed.readlink()
                )
                and installed.resolve().parent == dest.resolve()
                and sha(installed) == expected,
                "Existing runtime differs: " + name,
            )
        return
    with tempfile.TemporaryDirectory(dir=dest.parent) as scratch:
        stage = Path(scratch) / "runtime"
        stage.mkdir()
        for name in files:
            shutil.copy2(build / "bin" / name, stage / name, follow_symlinks=False)
        save(stage / "sha256.json", files)
        stage.rename(dest)


def confined(prefix, path):
    if not path.is_relative_to(prefix) or path == prefix or path.resolve() != path:
        raise ValueError("Unsafe installation destination")
    return path


def publish(prefix, path, data, executable=False):
    """Publish bytes obtained from the verified snapshot, with private install modes."""
    confined(prefix, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(data).hexdigest()
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fchmod(out.fileno(), 0o700 if executable else 0o600)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    require(sha(path) == digest, "Published bytes differ from verified input")


def prepare(p, c, units):
    runtime = p / "runtime"
    d = p / "phase10"
    cfg = p / "config"
    for part in (
        "bin",
        "config",
        "conversations",
        "knowledge",
        "models",
        "profiles",
        "services",
        "phase10/private/grants",
        "phase10/private/retained-checkouts",
        "phase10/workspace",
        "phase10/exports",
        "phase10/settings",
        "phase10/packages",
        "phase10/state/pg",
        "runtime/state",
        "runtime/ipc/backend",
        "runtime/ipc/api",
        "runtime/ipc/web",
    ):
        confined(p, p / part).mkdir(parents=True, exist_ok=True)
    for part in (
        "ui",
        "workspace",
        "embedding",
        "documents",
        "vector",
        "approval",
        "render",
        "egress",
        "engine",
    ):
        confined(p, d / "ipc" / part).mkdir(parents=True, exist_ok=True)
    managed = []
    entries = parse((M / "release.sha256").read_bytes())
    for src in (ROOT / name for name in entries if name.startswith("src/")):
        if not src.is_file() or src.is_relative_to(ROOT / "src/adapters"):
            continue
        if src.parent.name == "services" and src.name not in units:
            continue
        dst = p / src.relative_to(ROOT / "src")
        text = src.read_text().replace("@ROOT@", str(p))
        if src.parent.name == "services":
            lines = []
            for line in text.splitlines():
                if line == "[Service]":
                    lines.extend(
                        [
                            line,
                            "ExecStartPre=/usr/bin/python3 -IB @ROOT@/bin/verify-start.py".replace(
                                "@ROOT@", str(p)
                            ),
                        ]
                    )
                    continue
                if line.startswith("CPUAffinity="):
                    line = "CPUAffinity=" + " ".join(
                        map(
                            str, sorted(os.sched_getaffinity(0))[: min(c["threads"], 4)]
                        )
                    )
                if line.startswith(("Wants=", "After=")):
                    directive, dep = line.split("=")
                    keep = [
                        n
                        for n in dep.split()
                        if n in units or not n.startswith("leviathan-")
                    ]
                    if not keep:
                        continue
                    line = directive + "=" + " ".join(keep)
                lines.append(line)
            text = "\n".join(lines) + "\n\n[Install]\nWantedBy=default.target\n"
        publish(p, dst, text.encode(), text.startswith("#!"))
        managed.append(dst)
    (d / "settings/passwd").write_text(
        f"worker:x:{os.getuid()}:{os.getgid()}:Workspace:/tmp/home:/bin/sh\n"
    )
    (d / "settings/group").write_text(f"worker:x:{os.getgid()}:\n")
    create_secret(cfg / "api.key")
    create_secret(cfg / "ui-signing.key")
    create_secret(cfg / "owner-initial-password")
    require(
        (CACHE / "build-cpu/receipt.json").is_file(),
        "Run install-dependencies to build this machine’s runtime",
    )
    for backend in (["cpu", "cuda"] if "cuda" in c["components"] else ["cpu"]):
        build = CACHE / ("build-" + backend)
        files = read(build / "receipt.json")
        dest = runtime / ("llama-fc35562-" + backend)
        install_runtime(build, dest, files)
        managed.append(dest / "sha256.json")
        env = dict(os.environ, LD_LIBRARY_PATH=str(dest))
        libs = subprocess.check_output(
            ["ldd", dest / "llama-server"], env=env, text=True
        )
        require("not found" not in libs, "Missing runtime library")
        paths = re.findall(r"(/[^\s]+) \(0x", libs)
        host = {f: sha(f) for f in paths if not Path(f).is_relative_to(dest)}
        require(any("ld-linux" in f for f in host), "Host loader inventory missing")
        save(cfg / ("host-" + backend + ".json"), host)
        managed.append(cfg / ("host-" + backend + ".json"))
    unpacked = runtime / "python-3.12.12"
    if not unpacked.exists():
        with tempfile.TemporaryDirectory(dir=runtime) as tmp:
            staged = Path(tmp) / "python"
            shutil.copytree(CACHE / "python", staged, symlinks=True)
            staged.rename(unpacked)
    v = runtime / "webui-0.14.0"
    py = unpacked / "bin/python3"
    confined(p, v)
    cmd(py, "-m", "venv", v)
    cmd(
        v / "bin/python",
        "-m",
        "pip",
        "--isolated",
        "install",
        "--disable-pip-version-check",
        "--no-deps",
        "--no-index",
        "--force-reinstall",
        "--require-hashes",
        "--find-links",
        CACHE / "wheels",
        "-r",
        M / "webui.lock",
    )
    site = v / "lib/python3.12/site-packages"
    originals = read(M / "webui-originals.json")
    # Re-extract only the five pinned upstream files before applying the reviewed patch.
    import zipfile

    wheel = next((CACHE / "wheels").glob("open_webui-0.14.0-*.whl"))
    require(sha(wheel) in (M / "webui.lock").read_text(), "WebUI wheel hash mismatch")
    with zipfile.ZipFile(wheel) as z:
        for f, h in originals.items():
            data = z.read(f)
            require(hashlib.sha256(data).hexdigest() == h, "Upstream source mismatch")
            publish(p, site / f, data)
            managed.append(site / f)
    cmd(
        "patch",
        "--batch",
        "--fuzz=0",
        "-s",
        "-p1",
        "-i",
        ROOT / "patches/open-webui-0.14.0.patch",
        cwd=site,
    )
    for f in (ROOT / name for name in entries if name.startswith("src/adapters/")):
        publish(p, site / f.name, f.read_bytes())
        managed.append(site / f.name)
    inventory = []
    for name in c["models"]:
        m = MODELS[name]
        path = (
            Path(c["registered"][name])
            if name in c["registered"]
            else get(m["url"], m["sha256"], p / "models" / m["filename"])
        )
        with path.open("rb") as stream:
            require(stream.read(4) == b"GGUF", "Invalid GGUF header")
        require(
            path.stat().st_size == m["bytes"] and sha(path) == m["sha256"],
            "Model integrity mismatch",
        )
        inventory.append(
            dict(id=name, path=str(path), bytes=m["bytes"], sha256=m["sha256"])
        )
    profiles = {}
    for model in c["models"]:
        names = {
            "small": (["cpu", "daily"] if "q4" not in c["models"] else ["cpu"]),
            "q4": ["cpu", "daily", "extended", "turbo"],
            "coder-moe": ["developer"],
            "moe": ["unleashed", "unleashed-fast"],
            "q8": ["precision"],
        }[model]
        for name in names:
            require(name not in profiles, "Conflicting selected profiles")
            prof = read(M / (name + ".json"))
            prof["model"] = model
            cores = sorted(os.sched_getaffinity(0))[: c["threads"]]
            prof.update(
                cores=cores,
                context=(
                    min(2048, c["context"])
                    if model == "small" and name == "cpu"
                    else c["context"]
                ),
                vram_reserve=max(c["reserve"], prof.get("vram_reserve", 0)),
                min_available_mib=(MODELS[model]["bytes"] >> 20)
                + max(2048, c["context"] // 4),
            )
            prof["gpu_layers"] = c.get("gpu_layers", 99)
            if model in ("moe", "coder-moe") and c.get("cpu_moe") is not None:
                prof["cpu_moe"] = c["cpu_moe"]
            for k in ("prefill_cores", "generation_cores"):
                prof.pop(k, None)
            if "cuda" not in c["components"] or model == "small":
                prof.update(
                    backend="cpu",
                    expected_MiB=0,
                    batch=min(128, prof["batch"]),
                    microbatch=min(32, prof["microbatch"]),
                )
                prof.pop("load_mode", None)
            f = p / "profiles" / (name + ".json")
            save(f, prof)
            profiles[name] = sha(f)
            managed.append(f)
    save(cfg / "models.json", inventory)
    save(cfg / "qualified.json", profiles)
    (cfg / "selected").write_text(next(iter(profiles)) + "\n")
    ui = read(M / "webui.json")
    ui.update(
        WEBUI_ADMIN_EMAIL=c["email"],
        WEBUI_ADMIN_NAME="Local owner",
        ENABLE_PLUGINS="False",
        ENABLE_WEB_SEARCH=str("research" in c["components"]),
        BYPASS_EMBEDDING_AND_RETRIEVAL=str("library" not in c["components"]),
        EMBEDDING_OPENAI_API_KEY="local",
        PGVECTOR_DB_URL="postgresql://unused@/postgres?host=" + str(d / "ipc/vector"),
    )
    tools = json.loads(ui["TOOL_SERVER_CONNECTIONS"])
    ui["TOOL_SERVER_CONNECTIONS"] = json.dumps(
        [
            t
            for t in tools
            if ("workspace" if t["info"]["id"] == "workspace" else "research")
            in c["components"]
        ]
    )
    from optional import setup

    setup(p, c, ui, managed)
    save(cfg / "webui.json", ui)
    managed += [
        cfg / n for n in ("models.json", "qualified.json", "webui.json", "selected")
    ] + [d / "settings" / n for n in ("passwd", "group")]
    save(
        cfg / "production-manifest.json",
        dict(
            checksums={str(f.relative_to(p)): sha(f) for f in managed},
            profiles=profiles,
        ),
    )
    relevant = [
        "bubblewrap",
        "socat",
        "git",
        "cmake",
        "gcc",
        "g++",
        "ninja-build",
        "python3",
        "podman",
        "python3-bs4",
        "poppler-utils",
        "openjdk-25-jdk-headless",
        "npm",
    ]
    versions = {}
    for package in relevant:
        result = subprocess.run(
            ["dpkg-query", "-W", "-f=${Status} ${Version}", package],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0 and result.stdout.startswith("install ok installed "):
            versions[package] = result.stdout.split()[-1]
    save(
        cfg / "build-provenance.json",
        dict(
            packages=versions,
            architecture=platform.machine(),
            kernel=platform.release(),
            managed_models=[m["sha256"] for m in inventory],
            source_commit="fc35562ba46fbbf8e30cac85edbb39642c37d248",
        ),
    )
    return profiles


def signin(c, p):
    reply = web_request(
        p, "/api/v1/auths/signin",
        dict(
            email=c["email"],
            password=(p / "config/owner-initial-password").read_text().strip(),
        ),
    )
    require(reply["role"] == "admin", "Unable to verify fresh local owner")
    return reply


def bootstrap(p, c, profiles):
    account = signin(c, p)
    token = account["token"]
    default = next(iter(profiles))
    for preset in read(M / "presets.json"):
        name = preset["id"].split("-")[-1]
        component = {
            "research": "research",
            "developer": "workspace",
            "workspace": "workspace",
            "library": "library",
        }.get(name, "core")
        if component not in c["components"]:
            continue
        if preset["base_model_id"] not in profiles:
            preset["base_model_id"] = default
        if name in ("developer", "workspace") and "research" not in c["components"]:
            for key in ("toolIds", "defaultToolIds"):
                if key in preset["meta"]:
                    preset["meta"][key] = [
                        v for v in preset["meta"][key] if v != "server:developer-docs"
                    ]
        try:
            old = web_request(p, "/api/v1/models/model?id=" + preset["id"], token=token)
        except urllib.error.HTTPError as exc:
            if exc.code not in (401, 404):
                raise
            old = None
        if not old:
            web_request(p, "/api/v1/models/create", preset, token)
        else:
            require(
                old["user_id"] == account["id"]
                and old["base_model_id"] == preset["base_model_id"],
                "Existing preset conflict",
            )
    if {"library", "workspace"} <= set(c["components"]):
        # Run under the pinned private environment, which includes requests.
        seed = ROOT / "lib/seed_knowledge.py"
        result = cmd(
            p / "runtime/webui-0.14.0/bin/python",
            "-B",
            seed,
            p,
            input=json.dumps(account).encode(),
            stdout=subprocess.PIPE,
        )
        env = read(p / "config/webui.json")
        env.update(json.loads(result.stdout))
        manifest = verify_files(p)
        save(p / "config/webui.json", env)
        manifest["checksums"]["config/webui.json"] = sha(p / "config/webui.json")
        save(p / "config/production-manifest.json", manifest)
        ctl("restart", "leviathan-web.service")
        ready(p)
    save(
        p / "phase10/private/owner-mode.json",
        dict(enabled=True, owner=account["id"], minutes=120),
    )


def ready(p):
    for _ in range(120):
        try:
            if web_request(p, "/health").get("status"):
                return
        except (OSError, ValueError):
            pass
        time.sleep(1)
    raise RuntimeError(
        "WebUI did not become ready. Inspect journalctl --user -u leviathan-web."
    )


def installed_release():
    return sha(ROOT / "manifests/release.sha256")


def check_release():
    cmd("sha256sum", "--quiet", "--check", "manifests/release.sha256", cwd=ROOT)


def install(c, p, units, dry):
    check_release()
    bindcheck(p, units)
    available = shutil.disk_usage(p if p.exists() else p.parent).free
    need = (
        sum(
            MODELS[x]["bytes"]
            for x in c["models"]
            if x not in c["registered"]
            and not (p / "models" / MODELS[x]["filename"]).exists()
        )
        + 3 * 1024**3
    )
    if "analysis" in c["components"]:
        need += 4 * 1024**3
    require(available >= need, "Insufficient free space in destination")
    require(
        (CACHE / "build-cpu/receipt.json").exists(), "Run install-dependencies first"
    )
    if dry:
        return
    if not p.exists():
        p.mkdir(mode=0o700)
        (p / ".installation").write_text(c["identity"])
    if not (p / "prepared.json").exists():
        profiles = prepare(p, c, units)
        # Pin package and toolchain trees separately from mutable application state.
        cmd(
            p / "phase10/bin/integrity.py",
            *(
                ()
                if (p / "phase10/component-inventory.json.gz").exists()
                else ("--record",)
            ),
        )
        save(
            p / "prepared.json",
            dict(profiles=list(profiles), release=installed_release()),
        )
    else:
        require(
            read(p / "prepared.json")["release"] == installed_release(),
            "Prepared release differs. Use its matching checkout.",
        )
        verify_files(p)
        profiles = read(p / "prepared.json")["profiles"]
    UNITS.mkdir(parents=True, exist_ok=True)
    for name in units:
        link = UNITS / name
        if not link.exists():
            link.symlink_to(p / "services" / name)
    ctl("daemon-reload")
    ctl("enable", *units)
    ctl("start", *units)
    ready(p)
    if not (p / "installed.json").exists():
        bootstrap(p, c, profiles)
        shutil.copyfile(
            ROOT / "manifests/release.sha256", p / "config/release-payload.sha256"
        )
        save(p / "installed.json", dict(release=installed_release(), units=units))
    print(
        "Open http://127.0.0.1:3000. The initial owner password is in",
        p / "config/owner-initial-password",
    )


def verify(p, c, units):
    verify_files(p)
    cmd(p / "phase10/bin/integrity.py")
    for u in units:
        cmd("systemctl", "--user", "is-active", "--quiet", u)
    key = (p / "config/api.key").read_text().strip()
    try:
        http("8080/v1/models")
    except urllib.error.HTTPError as e:
        require(e.code == 401, "Unexpected anonymous discovery response")
    else:
        raise ValueError("Anonymous router access")
    names = {x["id"] for x in http("8080/v1/models", token=key)["data"]}
    require(names == set(read(p / "config/qualified.json")), "Model registry mismatch")
    for m in read(p / "config/models.json"):
        require(sha(m["path"]) == m["sha256"], "Model failed integrity check")
    model = (p / "config/selected").read_text().strip()
    result = http(
        "8080/v1/chat/completions",
        dict(
            model=model,
            messages=[dict(role="user", content="Reply with the number 4.")],
            max_tokens=24,
        ),
        key,
    )
    require(bool(result["choices"][0]["message"]["content"]), "Empty inference result")
    ready(p)
    lines = subprocess.check_output(["ss", "-H", "-lnt"], text=True).splitlines()
    for port in (8080, 3000):
        addrs = [l.split()[3] for l in lines if l.split()[3].endswith(":" + str(port))]
        require(
            addrs == ["127.0.0.1:" + str(port)], "Unexpected listener for " + str(port)
        )
    print(
        "Verified local inference, protected registry, WebUI, bindings, managed files and services."
    )


def uninstall(p, c, units, dry):
    require((p / "prepared.json").is_file(), "No managed installation")
    for u in units:
        link = UNITS / u
        require(
            not os.path.lexists(link)
            or link.is_symlink()
            and link.readlink() == p / "services" / u,
            "Foreign service: " + u,
        )
    if dry:
        print("Would unregister", *units, "and retain", p)
        return
    for u in reversed(units):
        link = UNITS / u
        if link.is_symlink():
            ctl("disable", "--now", u)
            if link.is_symlink():
                link.unlink()
    ctl("daemon-reload")
    print("Services unregistered. All files, weights and owner data retained at", p)


def main():
    os.umask(0o077)
    a = argparse.ArgumentParser()
    a.add_argument(
        "command", choices=["configure", "install", "verify", "update", "uninstall"]
    )
    a.add_argument("--dry-run", action="store_true")
    a.add_argument("--prefix")
    a.add_argument("--email")
    a.add_argument("--components", default="core,workspace")
    a.add_argument("--models", default="small")
    a.add_argument("--register", action="append", default=[])
    a.add_argument("--threads", type=int, default=min(4, len(os.sched_getaffinity(0))))
    a.add_argument("--context", type=int, default=4096)
    a.add_argument("--gpu-layers", type=int, default=99)
    a.add_argument("--cpu-moe", type=int, default=30)
    a.add_argument("--reserve", type=int, default=1024)
    args = a.parse_args()
    require(os.getuid() != 0, "Run under the intended non-root account")
    require(
        os.uname().machine == "x86_64"
        and 'VERSION_ID="26.04"' in Path("/etc/os-release").read_text(),
        "Requires Ubuntu 26.04 amd64",
    )
    if (
        args.command == "configure"
        and not (CONFIG / "installation.json").exists()
        and not args.email
        and sys.stdin.isatty()
    ):
        args.email = input("Local owner sign-in email: ").strip()
    if not args.dry_run:
        CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    from contextlib import nullcontext

    with (
        (CONFIG / "operation.lock").open("a") if not args.dry_run else nullcontext()
    ) as lock:
        if lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        c = config(args)
        p = validate_target(c)
        units = units_for(c)
        if args.command == "configure":
            print(
                "Configuration:",
                CONFIG,
                "; target:",
                p,
                "; components:",
                ", ".join(c["components"]),
            )
            return
        if args.command == "install":
            install(c, p, units, args.dry_run)
        elif args.command == "uninstall":
            uninstall(p, c, units, args.dry_run)
        elif args.command == "verify":
            verify(p, c, units)
        else:
            from upgrade import apply

            apply(p, c, units, args.dry_run)


def run_cli():
    try:
        main()
    except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as e:
        sys.exit(str(e))


if __name__ == "__main__":
    sys.exit("Use the verified release command entry points.")
