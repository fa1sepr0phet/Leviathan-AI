"""Acquire verified upstream artifacts and build the selected local CPU/CUDA runtime."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import fcntl

ROOT = Path(__file__).resolve().parents[1]
CACHE = (
    Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    / "leviathan-ai"
    / "v1"
)
PYTHON = (
    "https://github.com/astral-sh/python-build-standalone/releases/download/20251014/cpython-3.12.12%2B20251014-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz",
    "c74addcd1b033a6e4d60ead3ab47fcc995569027e01d3061c4a934f363c4a0cf",
)
COMMIT = "fc35562ba46fbbf8e30cac85edbb39642c37d248"
LLAMA = (
    "https://codeload.github.com/ggml-org/llama.cpp/tar.gz/" + COMMIT,
    "f046ef183301f9b7d617d81951582a2217f2eaa1b6a3c74b740f643eea6a716f",
)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def get(url, digest, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        if sha(dest) != digest:
            raise ValueError("Cached artifact integrity mismatch: " + dest.name)
        return dest
    tmp = dest.with_suffix(".part")
    subprocess.run(
        [
            "curl",
            "--fail",
            "--show-error",
            "--silent",
            "--location",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--retry",
            "3",
            "-o",
            tmp,
            url,
        ],
        check=True,
    )
    if sha(tmp) != digest:
        raise ValueError("Download integrity mismatch: " + dest.name)
    tmp.replace(dest)
    return dest


def unpack(path, dest):
    if dest.exists():
        return
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        with tarfile.open(path) as archive:
            archive.extractall(tmp, filter="data")
        (top,) = Path(tmp).iterdir()
        top.rename(dest)


def run(args):
    subprocess.run(args, check=True)


def prepare(cuda):
    os.umask(0o077)
    CACHE.mkdir(parents=True, exist_ok=True)
    with (CACHE / "build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        py = CACHE / "python"
        src = CACHE / "llama"
        unpack(get(*PYTHON, CACHE / "python.tgz"), py)
        unpack(get(*LLAMA, CACHE / "source.tgz"), src)
        env = CACHE / "installer-env"
        run([py / "bin/python3", "-m", "venv", env])
        run(
            [
                env / "bin/python",
                "-m",
                "pip",
                "--isolated",
                "download",
                "--no-deps",
                "--only-binary=:all:",
                "--require-hashes",
                "-r",
                ROOT / "manifests/webui.lock",
                "-d",
                CACHE / "wheels",
            ]
        )
        for backend in (["cpu", "cuda"] if cuda else ["cpu"]):
            build = CACHE / ("build-" + backend)
            run(
                [
                    "cmake",
                    "-S",
                    src,
                    "-B",
                    build,
                    "-G",
                    "Ninja",
                    "-DCMAKE_BUILD_TYPE=Release",
                    "-DGGML_NATIVE=ON",
                    "-DGGML_OPENMP=ON",
                    "-DBUILD_SHARED_LIBS=ON",
                    "-DLLAMA_BUILD_TESTS=OFF",
                    "-DLLAMA_BUILD_TOOLS=ON",
                    "-DLLAMA_BUILD_EXAMPLES=OFF",
                    "-DLLAMA_BUILD_SERVER=ON",
                    "-DLLAMA_BUILD_UI=OFF",
                    "-DLLAMA_USE_PREBUILT_UI=OFF",
                    "-DFETCHCONTENT_FULLY_DISCONNECTED=ON",
                    "-DGGML_CUDA=" + ("ON" if backend == "cuda" else "OFF"),
                    *(
                        ["-DCMAKE_CUDA_ARCHITECTURES=native"]
                        if backend == "cuda"
                        else []
                    ),
                ]
            )
            run(
                [
                    "cmake",
                    "--build",
                    build,
                    "--target",
                    "llama-server",
                    "-j",
                    str(min(8, len(os.sched_getaffinity(0)))),
                ]
            )
            folder = build / "bin"
            files = [folder / "llama-server", *folder.glob("*.so*")]
            (build / "receipt.json").write_text(
                json.dumps({f.name: sha(f) for f in files}, indent=2)
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cuda", action="store_true")
    prepare(parser.parse_args().cuda)
