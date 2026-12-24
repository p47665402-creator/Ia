import unittest

from ia import Interpreter, Lexer, Parser
from ia.errors import IaRuntimeError


def run(source):
    statements = Parser(Lexer(source).tokenize()).parse()
    return Interpreter().interpret(statements)


class ForInTests(unittest.TestCase):
    def test_for_in_array(self):
        output = run("for (let x in [1, 2, 3]) { print x; }")
        self.assertEqual(output, ["1", "2", "3"])

    def test_for_in_string_and_dictionary(self):
        output = run(
            """
            for (let c in "ab") { print c; }
            for (let key in {"a": 1, "b": 2}) { print key; }
            """
        )
        self.assertEqual(output, ["a", "b", "a", "b"])

    def test_for_in_assignment(self):
        output = run("let x = 0; for (x in [1, 2]) { print x; } print x;")
        self.assertEqual(output, ["1", "2", "2"])

    def test_for_in_break_and_continue(self):
        output = run(
            """
            let total = 0;
            for (let x in [1, 2, 3, 4]) {
              if (x == 2) { continue; }
              if (x == 4) { break; }
              total = total + x;
            }
            print total;
            """
        )
        self.assertEqual(output, ["4"])

    def test_for_in_zip(self):
        output = run(
            """
            for (let pair in zip([1, 2], ["a", "b"])) {
              print pair[0];
              print pair[1];
            }
            """
        )
        self.assertEqual(output, ["1", "a", "2", "b"])

    def test_for_in_errors(self):
        with self.assertRaises(IaRuntimeError):
            run("for (let x in 1) { print x; }")
        with self.assertRaises(IaRuntimeError):
            run("for (unknown in [1]) { print unknown; }")


if __name__ == "__main__":
    unittest.main()
