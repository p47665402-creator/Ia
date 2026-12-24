import importlib
import io
import os
import platform
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from ia_native.cli import main
from ia_native.validator import validate_program


class CliTests(unittest.TestCase):
    def test_generate_produces_valid_hex_code(self):
        output = io.StringIO()
        with redirect_stdout(output):
            result = main(["generate", "Bonjour"])
        self.assertEqual(result, 0)
        code = bytes.fromhex(output.getvalue().strip())
        validated = validate_program(code)
        self.assertEqual(validated.writes[0].message, "Bonjour")

    def test_validate_reports_program_metadata(self):
        from ia_native.generator import generate_program

        output = io.StringIO()
        with redirect_stdout(output):
            result = main(["validate", generate_program(["test"]).hex()])
        self.assertEqual(result, 0)
        self.assertIn('"exit_code": 0', output.getvalue())
        self.assertIn('"test"', output.getvalue())

    def test_main_module_is_importable(self):
        module = importlib.import_module("ia_native.__main__")
        self.assertIs(module.main, main)

    def test_native_package_imports_without_resource(self):
        code = (
            "import builtins\n"
            "original = builtins.__import__\n"
            "def blocked(name, *args, **kwargs):\n"
            "    if name == 'resource':\n"
            "        raise ImportError('blocked')\n"
            "    return original(name, *args, **kwargs)\n"
            "builtins.__import__ = blocked\n"
            "import ia_native\n"
        )
        environment = os.environ.copy()
        environment["PYTHONPATH"] = str(
            Path(__file__).resolve().parents[1] / "src"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            env=environment,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(
        platform.system() == "Linux" and platform.machine() == "x86_64",
        "nécessite Linux x86-64",
    )
    def test_run_executes_generated_program(self):
        output = io.StringIO()
        with redirect_stdout(output):
            result = main(["run", "Bonjour CLI\n"])
        self.assertEqual(result, 0)
        self.assertEqual(output.getvalue(), "Bonjour CLI\n")


if __name__ == "__main__":
    unittest.main()
