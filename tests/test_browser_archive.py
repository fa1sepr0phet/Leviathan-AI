import hashlib
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from zipfile import ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from browser_archive import install_browser


class BrowserArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.archive = self.root / "browser.zip"
        self.browsers = self.root / "browsers"

    def fixture(self, name="firefox/firefox", mode=stat.S_IFREG | 0o755):
        with ZipFile(self.archive, "w") as z:
            item = ZipInfo(name)
            item.external_attr = mode << 16
            z.writestr(item, b"synthetic fixture")
        raw = self.archive.read_bytes()
        return {"revision": "1522", "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

    def test_install_retry_and_tampered_tree(self):
        pin = self.fixture()
        install_browser(self.archive, self.browsers, pin)
        install_browser(self.archive, self.browsers, pin)
        binary = self.browsers / "firefox-1522/firefox/firefox"
        self.assertEqual(binary.stat().st_mode & 0o777, 0o700)
        binary.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "tree differs"):
            install_browser(self.archive, self.browsers, pin)

    def test_wrong_digest_and_size(self):
        pin = self.fixture()
        for override in ({"bytes": 1}, {"sha256": "0" * 64}):
            with self.subTest(override=override), self.assertRaisesRegex(ValueError, "manifest"):
                install_browser(self.archive, self.browsers, pin | override)
        self.assertFalse((self.browsers / "firefox-1522").exists())

    def test_unsafe_members(self):
        for name, mode in (("firefox/../escape", stat.S_IFREG), ("firefox/link", stat.S_IFLNK)):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "archive member"):
                install_browser(self.archive, self.browsers, self.fixture(name, mode))
        self.assertFalse((self.browsers / "firefox-1522").exists())
