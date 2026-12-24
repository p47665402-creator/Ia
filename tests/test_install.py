import io
import unittest
from contextlib import redirect_stdout

import ia
import ia_native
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
        self.assert_version(ia_main, f"ia {ia.__version__}")

    def test_ia_native_version(self):
        self.assert_version(native_main, f"ia-native {ia_native.__version__}")


if __name__ == "__main__":
    unittest.main()
