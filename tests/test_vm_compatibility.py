import unittest

from ia import Interpreter, Lexer, Parser, VM
from ia.compiler import compile_program
from ia.errors import IaError


def parse(source):
    return Parser(Lexer(source).tokenize()).parse()


def outcome(source, vm=False):
    try:
        statements = parse(source)
        if vm:
            return "ok", VM().run(compile_program(statements))
        return "ok", Interpreter().interpret(statements)
    except IaError as error:
        return type(error).__name__, str(error)


class VMCompatibilityTests(unittest.TestCase):
    def test_valid_programs_have_identical_results(self):
        sources = [
            "fn add(a, b) { return a + b; } print add(2, 3);",
            "let values = [1, 2, 3]; print sum(values);",
            "try { throw \"x\"; } catch (error) { print error; }",
            "fn values() { yield 1; yield 2; } let g = values(); print next(g);",
            "let squares = [x * x for x in [1, 2, 3]]; print squares;",
        ]
        for source in sources:
            with self.subTest(source=source):
                self.assertEqual(outcome(source), outcome(source, vm=True))

    def test_common_errors_have_identical_results(self):
        sources = [
            "print 1 / 0;",
            "let x: int = \"s\";",
            "print missing;",
            "throw \"boom\";",
        ]
        for source in sources:
            with self.subTest(source=source):
                self.assertEqual(outcome(source), outcome(source, vm=True))


if __name__ == "__main__":
    unittest.main()
