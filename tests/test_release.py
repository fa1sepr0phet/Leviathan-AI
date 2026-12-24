import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "src/phase10/bin"))
import manage
import task_evidence
import engineering_roots
from localhttp import ToolError


class ReleaseSafety(unittest.TestCase):
    def test_integrity_corruption(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            target = root / "app"
            target.write_bytes(b"original")
            manage.save(
                root / "config/production-manifest.json",
                {"checksums": {"app": manage.sha(target)}},
            )
            manage.verify_files(root)
            target.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "Changed managed"):
                manage.verify_files(root)

    def test_foreign_install(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
            manage, "HOME", Path(folder)
        ):
            root = Path(folder) / "app"
            root.mkdir(mode=0o700)
            config = dict(
                uid=os.getuid(), gid=os.getgid(), identity="local", prefix=str(root)
            )
            with self.assertRaisesRegex(ValueError, "Foreign destination"):
                manage.validate_target(config)
            (root / ".installation").write_text("local")
            self.assertEqual(manage.validate_target(config), root)

    def test_space_gate(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as d, patch.object(
            manage, "check_release"
        ), patch.object(manage, "bindcheck"), patch(
            "shutil.disk_usage", return_value=SimpleNamespace(free=0)
        ):
            p = Path(d) / "absent"
            with self.assertRaisesRegex(ValueError, "Insufficient free space"):
                manage.install(
                    {"models": ["small"], "registered": {}, "components": ["core"]},
                    p,
                    [],
                    True,
                )
            self.assertFalse(p.exists())

    def test_invalid_platform(self):
        with patch("sys.argv", ["manage", "configure", "--dry-run"]), patch(
            "os.getuid", return_value=101
        ), patch("os.uname") as uname:
            uname.return_value.machine = "aarch64"
            with self.assertRaisesRegex(ValueError, "Ubuntu 26.04"):
                manage.main()

    def test_expected_negative(self):
        r = dict(exit_code=2, stdout="", stderr="", truncated=False)
        self.assertEqual(
            task_evidence.classify("./demo bad", r, [2]), "expected_negative"
        )
        self.assertNotEqual(
            task_evidence.classify("pytest", r, [2]), "expected_negative"
        )
        self.assertFalse(task_evidence.suite_ok(dict(run=0, passed=0)))

    def test_workspace_path(self):
        self.assertEqual(engineering_roots.validate("shared/fees"), "shared/fees")
        with self.assertRaises(ToolError):
            engineering_roots.validate("../outside")

    def test_runtime_retry_and_symlink_integrity(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            build = root / "build"
            source = build / "bin"
            source.mkdir(parents=True)
            (source / "lib.so.1").write_bytes(b"fixture")
            (source / "lib.so").symlink_to("lib.so.1")
            dest = root / "runtime"
            hashes = {f.name: manage.sha(f) for f in source.iterdir()}
            manage.install_runtime(build, dest, hashes)
            manage.install_runtime(build, dest, hashes)
            self.assertTrue((dest / "lib.so").is_symlink())
            (dest / "lib.so").unlink()
            (dest / "lib.so").symlink_to(source / "lib.so.1")
            with self.assertRaisesRegex(ValueError, "Existing runtime differs"):
                manage.install_runtime(build, dest, hashes)
