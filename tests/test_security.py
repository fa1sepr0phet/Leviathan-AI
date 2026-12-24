"""Release boundary regressions using disposable, synthetic fixtures."""
import hashlib
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import manage
import payload
import websocket_client


class PayloadTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.files = set(payload.TOP) | {t + "/sample.py" for t in payload.TREES}
        for name in self.files:
            dest = self.root / name
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(b"approved\n")
        digest = hashlib.sha256(b"approved\n").hexdigest()
        self.index = self.root / payload.INDEX
        self.lines = {name: f"{digest}  {name}\n" for name in self.files}
        self.index.write_text("".join(self.lines.values()))

    def rejected(self):
        with self.assertRaises((ValueError, OSError)):
            with payload.snapshot(self.root):
                self.fail("Published an unverified snapshot")

    def test_valid_and_private(self):
        with payload.snapshot(self.root) as stage:
            self.assertEqual((stage / "lib/sample.py").read_bytes(), b"approved\n")
            self.assertEqual(stage.stat().st_mode & 0o777, 0o700)
            self.assertEqual((stage / "install").stat().st_mode & 0o777, 0o700)
            self.assertEqual((stage / "lib/sample.py").stat().st_mode & 0o777, 0o600)

    def test_modified(self):
        (self.root / "lib/sample.py").write_text("modified")
        self.rejected()

    def test_unlisted_python(self):
        (self.root / "src/extra.py").touch()
        self.rejected()

    def test_unlisted_shell(self):
        (self.root / "src/extra.sh").touch()
        self.rejected()

    def test_missing_manifest_entry(self):
        self.index.write_text(self.index.read_text().replace(self.lines["lib/sample.py"], ""))
        self.rejected()

    def test_missing_file(self):
        (self.root / "examples/sample.py").unlink()
        self.rejected()

    def test_file_and_directory_links(self):
        dest = self.root / "src/sample.py"
        dest.unlink()
        dest.symlink_to(self.root / "lib/sample.py")
        self.rejected()
        dest.unlink()
        dest.parent.rmdir()
        dest.parent.symlink_to(self.root / "lib", target_is_directory=True)
        self.rejected()

    def test_traversal(self):
        self.index.write_text(self.index.read_text().replace("src/sample.py", "src/../fix.py"))
        self.rejected()

    def test_duplicate_or_parent_conflict(self):
        original = self.index.read_text()
        for name in ("src/sample.py", "src/sample.py/sub"):
            with self.subTest(name=name):
                self.index.write_text(original + "0" * 64 + "  " + name + "\n")
                self.rejected()

    def test_change_between_checks(self):
        original = payload.inventory
        calls = []
        def modify_after_first_pass(fd, entries):
            original(fd, entries)
            if calls:
                (self.root / "lib/sample.py").write_text("changed while staging")
            calls.append(True)
        with patch.object(payload, "inventory", modify_after_first_pass):
            self.rejected()

    def test_changes_after_snapshot_cannot_enter_install(self):
        with payload.snapshot(self.root) as stage:
            (self.root / "lib/sample.py").write_text("new source")
            self.assertEqual((stage / "lib/sample.py").read_bytes(), b"approved\n")

    def test_destination_link(self):
        (self.root / "redirect").symlink_to(self.root / "lib")
        with self.assertRaises(ValueError):
            manage.publish(self.root, self.root / "redirect/sample.py", b"replacement")
        self.assertEqual((self.root / "lib/sample.py").read_bytes(), b"approved\n")


class OwnerBootstrapTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "runtime/ipc/web/s.sock"
        for name in ("runtime", "runtime/ipc", "runtime/ipc/web", "config"):
            (self.root / name).mkdir(mode=0o700)
        self.initial = self.root / "config/owner-initial-password"
        self.initial.write_text("synthetic-test-value")

    def test_unrelated_tcp_listener_receives_nothing(self):
        # A clean VM selects the actual expected port. Other targets use a
        # disposable port and reject any attempted TCP connection independently.
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 3000 if os.getenv("LEVIATHAN_TEST_FREE_WEB_PORT") == "1" else 0))
            listener.listen()
            listener.setblocking(False)
            with patch("socket.create_connection", side_effect=AssertionError("Unexpected TCP attempt")):
                with self.assertRaises(FileNotFoundError):
                    manage.signin({"email": "owner@example.test"}, self.root)
            with self.assertRaises(BlockingIOError):
                listener.accept()

    def test_unrelated_unix_service_receives_no_request(self):
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(str(self.path))
            self.path.chmod(0o600)
            server.listen()
            with self.assertRaises((OSError, ValueError, subprocess.CalledProcessError)):
                manage.signin({"email": "owner@example.test"}, self.root)
            with server.accept()[0] as conn:
                self.assertEqual(conn.recv(128), b"")

    def test_stale_socket(self):
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(str(self.path))
            self.path.chmod(0o600)
        with self.assertRaises(ConnectionRefusedError):
            websocket_client.request(self.root, "/health")

    def test_socket_permissions_and_link(self):
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(str(self.path))
            self.path.chmod(0o666)
            with self.assertRaisesRegex(ValueError, "Unsafe WebUI socket"):
                websocket_client.request(self.root, "/health")
            self.path.rename(self.path.with_suffix(".other"))
            self.path.symlink_to(self.path.with_suffix(".other"))
            with self.assertRaisesRegex(ValueError, "Unsafe WebUI socket"):
                websocket_client.request(self.root, "/health")

    def test_private_directory_required(self):
        self.path.parent.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "directory"):
            websocket_client.request(self.root, "/health")
