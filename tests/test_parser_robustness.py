import unittest

from ia import Lexer, Parser
from ia.errors import IaSyntaxError
from ia.lexer import MAX_SOURCE_CHARACTERS


class ParserRobustnessTests(unittest.TestCase):
    def test_malformed_inputs_raise_syntax_errors(self):
        sources = [
            "print ;",
            "let x = ;",
            "fn f( {",
            "if (true) {",
            "[1, 2",
            '"unterminated',
        ]
        for source in sources:
            with self.subTest(source=source):
                with self.assertRaises(IaSyntaxError):
                    Parser(Lexer(source).tokenize()).parse()

    def test_excessive_expression_nesting_is_rejected(self):
        source = "print " + ("(" * 250) + "1" + (")" * 250) + ";"
        with self.assertRaises(IaSyntaxError):
            Parser(Lexer(source).tokenize()).parse()

    def test_excessive_block_nesting_is_rejected(self):
        source = ("{" * 250) + ("}" * 250)
        with self.assertRaises(IaSyntaxError):
            Parser(Lexer(source).tokenize()).parse()

    def test_source_size_limit(self):
        with self.assertRaises(IaSyntaxError):
            Lexer("x" * (MAX_SOURCE_CHARACTERS + 1))


if __name__ == "__main__":
    unittest.main()
