import unittest

from ia import Interpreter, Lexer, Parser
from ia.errors import IaRuntimeError


def run(source):
    statements = Parser(Lexer(source).tokenize()).parse()
    return Interpreter().interpret(statements)


class IteratorTests(unittest.TestCase):
    def test_zip_and_enumerate(self):
        output = run(
            """
            print zip([1, 2, 3], ["a", "b"]);
            print enumerate(["a", "b"]);
            """
        )
        self.assertEqual(output, ['[[1, "a"], [2, "b"]]', '[[0, "a"], [1, "b"]]'])

    def test_reverse(self):
        output = run('print reverse([1, 2, 3]); print reverse("abc");')
        self.assertEqual(output, ["[3, 2, 1]", "cba"])

    def test_unique(self):
        output = run(
            """
            print unique([1, 2, 1, 3, 2]);
            print unique([[1], [1], [2]]);
            """
        )
        self.assertEqual(output, ["[1, 2, 3]", "[[1], [2]]"])

    def test_starts_and_ends_with(self):
        output = run(
            """
            print starts_with("Ia Lang", "Ia");
            print starts_with("Ia Lang", "Lang");
            print ends_with("Ia Lang", "Lang");
            print ends_with("Ia Lang", "Ia");
            """
        )
        self.assertEqual(output, ["true", "false", "true", "false"])

    def test_iteration_errors(self):
        with self.assertRaises(IaRuntimeError):
            run("print zip([1], 2);")
        with self.assertRaises(IaRuntimeError):
            run("print enumerate(1);")
        with self.assertRaises(IaRuntimeError):
            run("print reverse(1);")
        with self.assertRaises(IaRuntimeError):
            run("print unique(1);")

    def test_string_errors(self):
        with self.assertRaises(IaRuntimeError):
            run("print starts_with(1, \"a\");")
        with self.assertRaises(IaRuntimeError):
            run("print ends_with(\"a\", 1);")


if __name__ == "__main__":
    unittest.main()
