import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from ia import Interpreter, Lexer, Parser, VM
from ia.cli import main
from ia.compiler import compile_program
from ia.errors import IaRuntimeError
from ia.isolated import _child_environment, run_isolated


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

    def test_isolated_does_not_use_preexec_on_macos(self):
        with mock.patch("ia.isolated.sys.platform", "darwin"), mock.patch(
            "ia.isolated.subprocess.Popen", side_effect=OSError("arrêt")
        ) as popen:
            with redirect_stderr(io.StringIO()):
                result = run_isolated(["python"])
        self.assertEqual(result, 1)
        self.assertIsNone(popen.call_args.kwargs["preexec_fn"])

    def test_isolated_environment_is_minimal(self):
        with mock.patch.dict(
            os.environ, {"PATH": "/usr/bin", "IA_SECRET": "secret"}, clear=True
        ):
            environment = _child_environment()
        self.assertNotIn("IA_SECRET", environment)
        self.assertEqual(environment["PATH"], "/usr/bin")
        self.assertEqual(environment["PYTHONUNBUFFERED"], "1")

    def test_output_limit_stops_process(self):
        output = io.StringIO()
        errors = io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            result = run_isolated(
                [sys.executable, "-c", "print('x' * 10000)"],
                timeout=3,
                max_output_bytes=32,
            )
        self.assertEqual(result, 1)
        self.assertIn("volumineuse", errors.getvalue())
        self.assertLessEqual(len(output.getvalue()), 32)

    def test_invalid_timeouts_and_output_limits(self):
        for timeout in (0, -1, float("nan"), float("inf")):
            with self.subTest(timeout=timeout):
                with self.assertRaises(ValueError):
                    run_isolated(["python"], timeout=timeout)
        for limit in (0, -1):
            with self.subTest(limit=limit):
                with self.assertRaises(ValueError):
                    run_isolated(["python"], max_output_bytes=limit)

    def test_cli_output_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "output.ia")
            path.write_text('print "' + ("x" * 100) + '";\n', encoding="utf-8")
            result, _, errors = self.run_cli(
                ["--isolated", "--max-output-bytes", "16", str(path)]
            )
        self.assertEqual(result, 1)
        self.assertIn("volumineuse", errors)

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
