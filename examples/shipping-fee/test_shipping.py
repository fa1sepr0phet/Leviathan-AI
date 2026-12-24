"""Black-box acceptance examples. Pass the path to a compiled shipping executable."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class ShippingTests(unittest.TestCase):
    binary = None

    @classmethod
    def setUpClass(cls):
        if cls.binary is None:
            temp = tempfile.TemporaryDirectory()
            cls.addClassCleanup(temp.cleanup)
            cls.binary = Path(temp.name) / "shipping"
            source = Path(__file__).with_name("shipping.c")
            subprocess.run(["cc", "-std=c17", "-Wall", "-Wextra", "-Werror", "-O0",
                            str(source), "-o", str(cls.binary)], check=True)

    def check_process(self, args, status, stdout):
        result = subprocess.run([self.binary, *args], capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (status, stdout, b""))

    def test_published_quotes(self):
        for count, cents in [("1", 255), ("8", 360), ("9", 370), ("23", 510), ("24", 520)]:
            with self.subTest(count=count):
                self.check_process([count], 0, f"{cents}\n".encode())

    def test_rejected_quantities(self):
        for args in [[], [""], ["0"], ["25"], ["-1"], ["9x"], ["1", "2"], ["9" * 40]]:
            with self.subTest(args=args):
                self.check_process(args, 2, b"")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    ShippingTests.binary = parser.parse_args().binary.resolve(strict=True)
    unittest.main(argv=[sys.argv[0]], verbosity=2)
