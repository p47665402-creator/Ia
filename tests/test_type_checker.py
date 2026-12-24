import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from ia import Lexer, Parser
from ia.checker import TypeChecker
from ia.cli import main


def check(source):
    statements = Parser(Lexer(source).tokenize()).parse()
    return TypeChecker().check(statements)


class TypeCheckerTests(unittest.TestCase):
    def test_valid_annotations_and_function_call(self):
        issues = check(
            """
            let x: int = 42;
            fn add(a: int, b: int): int { return a + b; }
            let result: int = add(2, 3);
            """
        )
        self.assertEqual(issues, [])

    def test_let_type_mismatch(self):
        issues = check('let x: int = "hello";')
        self.assertEqual(len(issues), 1)
        self.assertIn("attendu 'int'", issues[0].message)
        self.assertIn("obtenu 'string'", issues[0].message)

    def test_function_argument_mismatch(self):
        issues = check(
            """
            fn add(a: int, b: int): int { return a + b; }
            add(2, "x");
            """
        )
        self.assertEqual(len(issues), 1)
        self.assertIn("Argument 2", issues[0].message)

    def test_function_return_mismatch(self):
        issues = check('fn f(): int { return "x"; }')
        self.assertEqual(len(issues), 1)
        self.assertIn("Type de retour", issues[0].message)

    def test_function_arity_mismatch(self):
        issues = check(
            """
            fn add(a: int, b: int): int { return a + b; }
            add(1);
            """
        )
        self.assertEqual(len(issues), 1)
        self.assertIn("argument(s)", issues[0].message)

    def test_int_is_accepted_for_float(self):
        self.assertEqual(check("let x: float = 1;"), [])

    def test_bool_is_not_accepted_for_int(self):
        issues = check("let x: int = true;")
        self.assertEqual(len(issues), 1)
        self.assertIn("obtenu 'bool'", issues[0].message)

    def test_unknown_dynamic_values_are_allowed(self):
        issues = check(
            """
            fn identity(x) { return x; }
            let x: int = identity("hello");
            """
        )
        self.assertEqual(issues, [])

    def test_unknown_annotation_is_reported(self):
        issues = check("let x: mystery = 1;")
        self.assertEqual(len(issues), 1)
        self.assertIn("Type inconnu 'mystery'", issues[0].message)

    def test_invalid_arithmetic_is_reported(self):
        issues = check('let x = 1 + "a";')
        self.assertEqual(len(issues), 1)
        self.assertIn("incompatibles", issues[0].message)

    def test_cli_check_accepts_valid_program(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "valid.ia")
            path.write_text("let x: int = 1;", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                result = main(["--check", str(path)])
            self.assertEqual(result, 0)
            self.assertIn("Aucune erreur", output.getvalue())

    def test_cli_check_rejects_invalid_program(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "invalid.ia")
            path.write_text('let x: int = "x";', encoding="utf-8")
            errors = io.StringIO()
            with redirect_stderr(errors):
                result = main(["--check", str(path)])
            self.assertEqual(result, 1)
            self.assertIn("attendu 'int'", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
