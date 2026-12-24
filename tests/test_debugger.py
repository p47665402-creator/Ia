import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from ia import Interpreter, Lexer, Parser
from ia.cli import main
from ia.debugger import Debugger


class DebuggerTests(unittest.TestCase):
    def run_debug(self, source, commands):
        errors = io.StringIO()
        debugger = Debugger(
            input_stream=io.StringIO(commands),
            output_stream=errors,
            source=source,
        )
        statements = Parser(Lexer(source).tokenize()).parse()
        output = Interpreter(debugger=debugger).interpret(statements)
        return output, errors.getvalue()

    def test_breakpoint_and_variable_inspection(self):
        output, errors = self.run_debug(
            "let x = 1;\nprint x;",
            "break 2\ncontinue\ninfo\ncontinue\n",
        )
        self.assertEqual(output, ["1"])
        self.assertIn("Point d’arrêt ajouté ligne 2", errors)
        self.assertIn("x = 1", errors)

    def test_next_skips_function_body(self):
        source = (
            "fn add(a, b) {\n"
            "  return a + b;\n"
            "}\n"
            "let result = add(2, 3);\n"
            "print result;"
        )
        output, errors = self.run_debug(source, "next\nnext\ncontinue\n")
        self.assertEqual(output, ["5"])
        self.assertIn("ia-debug ligne 5", errors)
        self.assertNotIn("ia-debug ligne 2", errors)

    def test_backtrace_and_function_arguments(self):
        source = (
            "fn add(a, b) {\n"
            "  return a + b;\n"
            "}\n"
            "let result = add(2, 3);\n"
            "print result;"
        )
        output, errors = self.run_debug(
            source,
            "break 2\ncontinue\nbt\ninfo\ncontinue\n",
        )
        self.assertEqual(output, ["5"])
        self.assertIn("#0 add (ligne 2)", errors)
        self.assertIn("#1 <module> (appel ligne 4)", errors)
        self.assertIn("a = 2", errors)
        self.assertIn("b = 3", errors)

    def test_list_and_breakpoint_management(self):
        output, errors = self.run_debug(
            "let x = 1;\nprint x;",
            "list\nbreak 2\nbreak\nclear 2\ncontinue\n",
        )
        self.assertEqual(output, ["1"])
        self.assertIn("=>    1 let x = 1;", errors)
        self.assertIn("      2 print x;", errors)
        self.assertIn("Point d’arrêt : ligne 2", errors)
        self.assertIn("Point d’arrêt supprimé ligne 2", errors)

    def test_generator_breakpoint(self):
        source = (
            "fn values() {\n"
            "  yield 1;\n"
            "}\n"
            "for (let value in values()) {\n"
            "  print value;\n"
            "}"
        )
        output, errors = self.run_debug(
            source,
            "break 2\ncontinue\nbt\ncontinue\n",
        )
        self.assertEqual(output, ["1"])
        self.assertIn("#0 values (ligne 2)", errors)

    def test_cli_debug_uses_stderr_for_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "debug.ia")
            path.write_text("let x = 1;\nprint x;\n", encoding="utf-8")
            output = io.StringIO()
            errors = io.StringIO()
            commands = io.StringIO("break 2\ncontinue\ninfo\ncontinue\n")
            with patch("sys.stdin", commands), redirect_stdout(output), redirect_stderr(errors):
                result = main(["--debug", str(path)])
            self.assertEqual(result, 0)
            self.assertEqual(output.getvalue(), "1\n")
            self.assertIn("ia-debug ligne 2", errors.getvalue())
            self.assertIn("x = 1", errors.getvalue())

    def test_cli_quit_stops_debugging(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "quit.ia")
            path.write_text("print 1;\n", encoding="utf-8")
            output = io.StringIO()
            errors = io.StringIO()
            with patch("sys.stdin", io.StringIO("quit\n")), redirect_stdout(output), redirect_stderr(errors):
                result = main(["--debug", str(path)])
            self.assertEqual(result, 0)
            self.assertEqual(output.getvalue(), "")
            self.assertIn("ia-debug ligne 1", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
