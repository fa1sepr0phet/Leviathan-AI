import unittest
from fee import handling_fee


class FeeTests(unittest.TestCase):
    def test_endpoints(self):
        self.assertEqual(handling_fee(1), 175)
        self.assertEqual(handling_fee(12), 450)

    def test_invalid(self):
        for value in (0, 13, True, 1.5):
            with self.subTest(value=value), self.assertRaises(ValueError):
                handling_fee(value)
