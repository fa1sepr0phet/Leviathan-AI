"""Install the reviewed Linux Firefox tree used by the offline renderer."""
import hashlib
import os
from pathlib import Path
import shutil
import stat
import tempfile
import zipfile


def install_browser(archive, browsers, pin):
    if browsers.resolve() != browsers:
        raise ValueError("Unsafe browser installation path")
    browsers.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = browsers / ("firefox-" + pin["revision"])
    if target.is_symlink():
        raise ValueError("Unsafe browser revision directory")
    with archive.open("rb") as stream:
        if (os.fstat(stream.fileno()).st_size != pin["bytes"] or
                hashlib.file_digest(stream, "sha256").hexdigest() != pin["sha256"]):
            raise ValueError("Browser archive does not match the release manifest")
        stream.seek(0)
        with zipfile.ZipFile(stream) as contents, tempfile.TemporaryDirectory(dir=browsers) as temp:
            stage = Path(temp) / "payload"
            stage.mkdir()
            for item in contents.infolist():
                parts = item.filename.rstrip("/").split("/")
                kind = stat.S_IFMT(item.external_attr >> 16)
                if (parts[0] != "firefox" or any(s in ("", ".", "..") for s in parts)
                        or "\\" in item.filename or kind not in (stat.S_IFDIR, stat.S_IFREG)):
                    raise ValueError("Unexpected browser archive member")
                dst = stage.joinpath(*parts)
                if item.is_dir():
                    dst.mkdir(parents=True, exist_ok=True)
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                with contents.open(item) as source, dst.open("xb") as out:
                    shutil.copyfileobj(source, out)
                dst.chmod(0o700 if item.external_attr >> 16 & stat.S_IXUSR else 0o600)
            if not target.exists():
                stage.rename(target)
                return
            def tree(path):
                result = {}
                for entry in path.rglob("*"):
                    if entry.is_symlink() or not (entry.is_dir() or entry.is_file()):
                        raise ValueError("Unexpected browser filesystem entry")
                    identity = "directory"
                    if entry.is_file():
                        with entry.open("rb") as f:
                            identity = hashlib.file_digest(f, "sha256").hexdigest()
                    result[entry.relative_to(path)] = (identity, entry.stat().st_mode & 0o777)
                return result
            if tree(stage) != tree(target):
                raise ValueError("Existing Firefox tree differs from the verified archive")
