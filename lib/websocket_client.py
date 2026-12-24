"""Authenticate the local WebUI service before sending any HTTP bytes."""
import http.client
import json
import os
from pathlib import Path
import socket
import stat
import struct
import subprocess
import urllib.error


def service_peer(prefix, pid):
    result = subprocess.run(
        ["/usr/bin/systemctl", "--user", "show", "leviathan-web.service",
         "--property=ActiveState,MainPID,FragmentPath,ControlGroup"],
        capture_output=True, text=True, check=True, timeout=8)
    props = dict(line.split("=", 1) for line in result.stdout.splitlines())
    group = props["ControlGroup"]
    if (props["ActiveState"] != "active" or not group.endswith("/leviathan-web.service")
            or Path(props["FragmentPath"]).resolve(strict=True) != prefix / "services/leviathan-web.service"):
        raise ValueError("WebUI unit identity mismatch")
    if "0::" + group not in Path(f"/proc/{pid}/cgroup").read_text().splitlines():
        raise ValueError("Unix peer is outside the WebUI service")
    supervisor = int(props["MainPID"])
    while pid > 1 and pid != supervisor:
        pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
    if supervisor <= 1 or pid != supervisor:
        raise ValueError("Unix peer does not belong to the active service invocation")


class Connection(http.client.HTTPConnection):
    def __init__(self, prefix):
        super().__init__("localhost", timeout=180)
        self.prefix = Path(prefix)

    def connect(self):
        uid = os.getuid()
        prefix = self.prefix
        if not prefix.is_absolute() or prefix.resolve(strict=True) != prefix:
            raise ValueError("Invalid WebUI installation path")
        directory = os.open("/", os.O_DIRECTORY)
        peer = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            path = prefix / "runtime/ipc/web"
            current = Path("/")
            for part in path.parts[1:]:
                child = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                os.close(directory)
                directory = child
                current /= part
                info = os.fstat(directory)
                if current.is_relative_to(prefix) and (info.st_uid != uid or info.st_mode & 0o077):
                    raise ValueError("Unsafe WebUI socket directory")
            def identity():
                info = os.stat("s.sock", dir_fd=directory, follow_symlinks=False)
                if (not stat.S_ISSOCK(info.st_mode) or info.st_uid != uid
                        or stat.S_IMODE(info.st_mode) != 0o600):
                    raise ValueError("Unsafe WebUI socket")
                return info.st_dev, info.st_ino
            before = identity()
            peer.settimeout(self.timeout)
            peer.connect(f"/proc/self/fd/{directory}/s.sock")
            pid, owner, _ = struct.unpack("3i", peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if owner != uid or pid <= 1 or before != identity():
                raise ValueError("WebUI socket identity changed")
            service_peer(prefix, pid)
            self.sock = peer
        except BaseException:
            peer.close()
            raise
        finally:
            os.close(directory)


def request(prefix, path, data=None, token=None, *, raw=None, content_type="application/json"):
    if not path.startswith("/") or path.startswith("//"):
        raise ValueError("Invalid WebUI request path")
    body = raw if raw is not None else json.dumps(data).encode() if data is not None else None
    headers = {"Content-Type": content_type}
    if token:
        headers["Authorization"] = "Bearer " + token
    conn = Connection(prefix)
    try:
        conn.request("GET" if body is None else "POST", path, body, headers)
        response = conn.getresponse()
        if not 200 <= response.status < 300:
            raise urllib.error.HTTPError("private WebUI", response.status, "WebUI request declined", {}, None)
        return json.load(response)
    finally:
        conn.close()
