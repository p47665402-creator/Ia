import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from ia import Interpreter, Lexer, Parser
from ia.cli import main
from ia.errors import IaRuntimeError


def run_with_input(source, input_text):
    prompts = io.StringIO()
    interpreter = Interpreter(
        input_stream=io.StringIO(input_text),
        prompt_stream=prompts,
    )
    statements = Parser(Lexer(source).tokenize()).parse()
    output = interpreter.interpret(statements)
    return output, prompts.getvalue()


class InputTests(unittest.TestCase):
    def test_reads_two_integers_and_displays_sum(self):
        output, prompts = run_with_input(
            """
            let a = int(input("Premier : "));
            let b = int(input("Deuxième : "));
            print a + b;
            """,
            "12\n8\n",
        )
        self.assertEqual(output, ["20"])
        self.assertEqual(prompts, "Premier : Deuxième : ")

    def test_input_without_prompt(self):
        output, prompts = run_with_input("print input();", "hello\n")
        self.assertEqual(output, ["hello"])
        self.assertEqual(prompts, "")

    def test_end_of_input_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run_with_input("input();", "")


class InputCliTests(unittest.TestCase):
    def test_cli_reads_standard_input(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "sum.ia"
            source.write_text(
                'let a = int(input("A : ")); '
                'let b = int(input("B : ")); '
                "print a + b;",
                encoding="utf-8",
            )
            output = io.StringIO()
            with patch("sys.stdin", io.StringIO("12\n8\n")):
                with redirect_stdout(output):
                    result = main([str(source)])
        self.assertEqual(result, 0)
        self.assertEqual(output.getvalue(), "A : B : 20\n")


if __name__ == "__main__":
    unittest.main()
