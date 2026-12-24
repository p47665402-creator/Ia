import io
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from ia import Interpreter, Lexer, Parser, VM
from ia.cli import main
from ia.compiler import compile_program
from ia.errors import IaRuntimeError
from ia.isolated import run_isolated


def parse(source):
    return Parser(Lexer(source).tokenize()).parse()


class IsolationTests(unittest.TestCase):
    def run_cli(self, arguments):
        output = io.StringIO()
        errors = io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            result = main(arguments)
        return result, output.getvalue(), errors.getvalue()

    @unittest.skipUnless(os.name == "posix", "nécessite POSIX")
    def test_isolated_runs_interpreter_and_vm(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "simple.ia")
            path.write_text('print "ok";\n', encoding="utf-8")
            for extra in ([], ["--vm"]):
                with self.subTest(extra=extra):
                    result, output, errors = self.run_cli(
                        ["--isolated", *extra, str(path)]
                    )
                    self.assertEqual(result, 0, errors)
                    self.assertEqual(output, "ok\n")

    @unittest.skipUnless(os.name == "posix", "nécessite POSIX")
    def test_isolated_stops_infinite_loop(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "loop.ia")
            path.write_text("while (true) { }\n", encoding="utf-8")
            result, _, errors = self.run_cli(
                ["--isolated", "--timeout", "0.5", str(path)]
            )
            self.assertEqual(result, 1)
            self.assertIn("délai", errors)

    def test_isolated_closes_stdin_and_inherited_fds(self):
        with mock.patch(
            "ia.isolated.subprocess.Popen", side_effect=OSError("arrêt")
        ) as popen:
            with redirect_stderr(io.StringIO()):
                result = run_isolated(["python"])
        self.assertEqual(result, 1)
        arguments = popen.call_args.kwargs
        self.assertEqual(arguments["stdin"], subprocess.DEVNULL)
        self.assertTrue(arguments["close_fds"])

    def test_max_steps_bounds_api_execution(self):
        statements = parse("while (true) { }")
        with self.assertRaises(IaRuntimeError):
            Interpreter().interpret(statements, max_steps=100)
        with self.assertRaises(IaRuntimeError):
            VM().run(compile_program(statements), max_steps=100)

    @unittest.skipUnless(os.name == "posix", "nécessite POSIX")
    def test_sandbox_rejects_symlink_escape(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside_directory:
            root = Path(directory)
            outside = Path(outside_directory) / "outside.txt"
            outside.write_text("secret", encoding="utf-8")
            (root / "link.txt").symlink_to(outside)
            statements = parse(
                'let files = import "files"; files.read("link.txt");'
            )
            with self.assertRaises(IaRuntimeError):
                Interpreter(base_dir=root, root_dir=root).interpret(statements)


if __name__ == "__main__":
    unittest.main()
