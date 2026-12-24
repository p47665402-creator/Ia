import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from ia import linux_sandbox
from ia.cli import main


class SandboxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sys.platform.startswith("linux") and not linux_sandbox.is_available():
            raise unittest.SkipTest("namespaces Linux indisponibles")

    def test_sandbox_allows_local_file_operations(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "program.ia")
            path.write_text(
                'let files = import "files";\n'
                'files.write("note.txt", "bonjour");\n'
                'print files.read("note.txt");\n',
                encoding="utf-8",
            )
            output = io.StringIO()
            with redirect_stdout(output):
                result = main(["--sandbox", str(path)])
            self.assertEqual(result, 0)
            self.assertEqual(output.getvalue(), "bonjour\n")
            self.assertFalse(Path(directory, "note.txt").exists())

    def test_sandbox_rejects_path_escape(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "escape.ia")
            path.write_text(
                'let files = import "files"; files.read("../outside.txt");',
                encoding="utf-8",
            )
            errors = io.StringIO()
            with redirect_stderr(errors):
                result = main(["--sandbox", str(path)])
            self.assertEqual(result, 1)
            self.assertIn("hors du projet", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
