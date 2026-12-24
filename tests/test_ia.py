import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from ia.cli import main
from ia.errors import IaRuntimeError, IaSyntaxError
from ia.interpreter import Interpreter, SimulatedAIClient
from ia.lexer import Lexer
from ia.parser import Parser


class RecordingClient:
    def __init__(self, result="réponse"):
        self.result = result
        self.prompts = []

    def ask(self, prompt):
        self.prompts.append(prompt)
        return self.result


def run_source(source, client=None):
    statements = Parser(Lexer(source).tokenize()).parse()
    return Interpreter(client or SimulatedAIClient()).run(statements)


class LexerTests(unittest.TestCase):
    def test_keywords_literals_and_comments(self):
        tokens = Lexer('let x = 42; // commentaire\nprint "a\\n";').tokenize()
        self.assertEqual(
            [token.type for token in tokens],
            [
                "LET",
                "IDENT",
                "EQUAL",
                "NUMBER",
                "SEMICOLON",
                "PRINT",
                "STRING",
                "SEMICOLON",
                "EOF",
            ],
        )
        self.assertEqual(tokens[3].value, 42)
        self.assertEqual(tokens[6].value, "a\n")

    def test_invalid_character(self):
        with self.assertRaises(IaSyntaxError):
            Lexer("let x = @;").tokenize()


class InterpreterTests(unittest.TestCase):
    def test_arithmetic_and_variables(self):
        output = run_source(
            "let x = 2; let y = 3; print x * y + 1; print 10 / 4; print -x;"
        )
        self.assertEqual(output, ["7", "2.5", "-2"])

    def test_strings_booleans_and_comparisons(self):
        output = run_source(
            'print "Bonjour " + "Ada"; '
            "print true and not false; "
            "print 2 < 3; "
            "print none;"
        )
        self.assertEqual(output, ["Bonjour Ada", "true", "true", "none"])

    def test_boolean_operators_short_circuit(self):
        output = run_source(
            "print false and (1 / 0 == 0); print true or (1 / 0 == 0);"
        )
        self.assertEqual(output, ["false", "true"])

    def test_prompt_is_interpolated_before_calling_client(self):
        client = RecordingClient("réponse du modèle")
        output = run_source(
            'let modele = prompt "Réponds en une phrase. Question : {{question}}"; '
            'let reponse = ask modele with { question: "Capitale de la France ?" }; '
            "print reponse;",
            client,
        )
        self.assertEqual(output, ["réponse du modèle"])
        self.assertEqual(
            client.prompts,
            ["Réponds en une phrase. Question : Capitale de la France ?"],
        )

    def test_ask_accepts_a_string_and_simulated_client(self):
        output = run_source('print ask "Bonjour {{nom}}" with { nom: "Ada" };')
        self.assertEqual(output, ["[réponse simulée] Bonjour Ada"])

    def test_missing_prompt_input_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run_source('print ask "Bonjour {{nom}}" with {};')

    def test_unknown_variable_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run_source("print absent;")

    def test_division_by_zero_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run_source("print 1 / 0;")

    def test_missing_semicolon_is_a_syntax_error(self):
        with self.assertRaises(IaSyntaxError):
            run_source("print 1")

    def test_duplicate_prompt_input_is_a_syntax_error(self):
        with self.assertRaises(IaSyntaxError):
            run_source('ask "x" with { a: 1, a: 2 };')


class CliTests(unittest.TestCase):
    def test_cli_executes_a_source_file(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "programme.ia"
            source.write_text('print "ok";', encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                result = main([str(source)])
        self.assertEqual(result, 0)
        self.assertEqual(output.getvalue(), "ok\n")


if __name__ == "__main__":
    unittest.main()
