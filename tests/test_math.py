import unittest

from ia import Interpreter, Lexer, Parser
from ia.errors import IaRuntimeError


def run(source):
    statements = Parser(Lexer(source).tokenize()).parse()
    return Interpreter().interpret(statements)


class MathTests(unittest.TestCase):
    def test_math_builtins(self):
        output = run(
            """
            print abs(-3);
            print sum([1, 2, 3]);
            print min([4, 2, 8]);
            print max([4, 2, 8]);
            print sqrt(9);
            """
        )
        self.assertEqual(output, ["3", "6", "2", "8", "3.0"])

    def test_math_errors(self):
        with self.assertRaises(IaRuntimeError):
            run("print sqrt(-1);")
        with self.assertRaises(IaRuntimeError):
            run("print min([]);")
        with self.assertRaises(IaRuntimeError):
            run('print sum([1, "x"]);')


if __name__ == "__main__":
    unittest.main()
