import unittest

from ia import Interpreter, Lexer, Parser, VM
from ia.compiler import compile_program
from ia.errors import IaRuntimeError


def run(source, vm=False):
    statements = Parser(Lexer(source).tokenize()).parse()
    if vm:
        return VM().run(compile_program(statements))
    return Interpreter().interpret(statements)


class RegexSecurityTests(unittest.TestCase):
    def test_regular_expressions_work_in_both_modes(self):
        source = """
        let regex = import "regex";
        print regex.match("^a", "abc");
        print regex.search("[0-9]+", "abc123");
        print regex.replace("a", "aba", "x");
        print regex.split(",", "a,b");
        """
        expected = ["true", "123", "xbx", '["a", "b"]']
        self.assertEqual(run(source), expected)
        self.assertEqual(run(source, vm=True), expected)

    def test_pattern_and_text_limits(self):
        sources = [
            'let regex = import "regex"; regex.match("' + ("a" * 1025) + '", "a");',
            'let regex = import "regex"; regex.search("a", "' + ("a" * 65537) + '");',
        ]
        for source in sources:
            with self.subTest(source=source[:80]):
                with self.assertRaises(IaRuntimeError):
                    run(source)

    def test_replacement_expansion_is_bounded(self):
        source = (
            'let regex = import "regex"; '
            'regex.replace("a", "xx", "' + ("a" * 40000) + '");'
        )
        with self.assertRaises(IaRuntimeError):
            run(source)

    def test_costly_regex_times_out_in_both_modes(self):
        source = (
            'let regex = import "regex"; '
            'print regex.search("(a+)+$", "' + ("a" * 40) + '!");'
        )
        for vm in (False, True):
            with self.subTest(vm=vm):
                with self.assertRaises(IaRuntimeError) as context:
                    run(source, vm=vm)
                self.assertIn("coûteuse", str(context.exception))


if __name__ == "__main__":
    unittest.main()
