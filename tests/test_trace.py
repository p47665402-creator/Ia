import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from ia import Interpreter, Lexer, Parser
from ia.cli import main


class TraceTests(unittest.TestCase):
    def test_trace_contains_executed_statements(self):
        source = "let x = 1;\nprint x;"
        trace = io.StringIO()
        statements = Parser(Lexer(source).tokenize()).parse()
        output = Interpreter(trace_stream=trace).interpret(statements)
        self.assertEqual(output, ["1"])
        self.assertIn("--> ligne 1 (LetStatement)", trace.getvalue())
        self.assertIn("--> ligne 2 (PrintStatement)", trace.getvalue())

    def test_trace_covers_generator_statements(self):
        source = """
        fn values() { yield 1; }
        let generated = values();
        for (let value in generated) { print value; }
        """
        trace = io.StringIO()
        statements = Parser(Lexer(source).tokenize()).parse()
        output = Interpreter(trace_stream=trace).interpret(statements)
        self.assertEqual(output, ["1"])
        self.assertIn("YieldStatement", trace.getvalue())

    def test_cli_trace_uses_stderr_for_trace(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "trace.ia")
            path.write_text("let x = 1;\nprint x;\n", encoding="utf-8")
            output = io.StringIO()
            errors = io.StringIO()
            with redirect_stdout(output), redirect_stderr(errors):
                result = main(["--trace", str(path)])
            self.assertEqual(result, 0)
            self.assertEqual(output.getvalue(), "1\n")
            self.assertIn("LetStatement", errors.getvalue())
            self.assertIn("ligne 2", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
