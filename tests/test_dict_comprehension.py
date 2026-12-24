import unittest

from ia import Interpreter, Lexer, Parser
from ia.errors import IaRuntimeError


def run(source):
    statements = Parser(Lexer(source).tokenize()).parse()
    return Interpreter().interpret(statements)


class DictionaryComprehensionTests(unittest.TestCase):
    def test_basic_comprehension(self):
        output = run("let d = {x: x * 2 for x in [1, 2, 3]}; print d;")
        self.assertEqual(output, ["{1: 2, 2: 4, 3: 6}"])

    def test_comprehension_with_filter(self):
        output = run(
            "let d = {x: x * x for x in [1, 2, 3, 4] if x % 2 == 0}; print d;"
        )
        self.assertEqual(output, ["{2: 4, 4: 16}"])

    def test_computed_string_keys(self):
        output = run(
            'let d = {"key_" + str(x): x for x in [1, 2]}; print d;'
        )
        self.assertEqual(output, ['{"key_1": 1, "key_2": 2}'])

    def test_duplicate_keys_keep_last_value(self):
        output = run("let d = {x % 2: x for x in [1, 2, 3]}; print d;")
        self.assertEqual(output, ["{1: 3, 0: 2}"])

    def test_comprehension_over_string_and_tuple(self):
        output = run(
            'let a = {c: len(c) for c in "ab"}; '
            'let b = {x: x for x in (1, 2)}; '
            "print a; print b;"
        )
        self.assertEqual(output, ['{"a": 1, "b": 1}', "{1: 1, 2: 2}"])

    def test_comprehension_over_generator(self):
        output = run(
            "fn values() { yield 1; yield 2; } "
            "let d = {x: x * 10 for x in values()}; print d;"
        )
        self.assertEqual(output, ["{1: 10, 2: 20}"])

    def test_unhashable_key_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run("let d = {[1]: x for x in [1]};")

    def test_non_iterable_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run("let d = {x: x for x in 1};")


if __name__ == "__main__":
    unittest.main()
