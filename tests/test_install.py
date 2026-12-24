import io
import unittest
from contextlib import redirect_stdout

from ia.cli import main as ia_main
from ia_native.cli import main as native_main


class InstallationTests(unittest.TestCase):
    def assert_version(self, main, expected):
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as context:
            main(["--version"])
        self.assertEqual(context.exception.code, 0)
        self.assertIn(expected, output.getvalue())

    def test_ia_version(self):
        self.assert_version(ia_main, "ia 0.1.0")

    def test_ia_native_version(self):
        self.assert_version(native_main, "ia-native 0.1.0")


if __name__ == "__main__":
    unittest.main()
