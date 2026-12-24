import tempfile
import unittest
from pathlib import Path

from ia import Interpreter, Lexer, Parser, VM, compile_program


def parse(source):
    return Parser(Lexer(source).tokenize()).parse()


class ForwardFunctionTests(unittest.TestCase):
    def assert_same_as_interpreter(self, source):
        statements = parse(source)
        expected = Interpreter().interpret(statements)
        actual = VM().run(compile_program(statements))
        self.assertEqual(actual, expected)

    def test_top_level_and_block_hoisting(self):
        self.assert_same_as_interpreter(
            """
            fn first(): int { return second(); }
            print first();
            fn second(): int { return 2; }
            """
        )
        self.assert_same_as_interpreter(
            """
            {
              print local();
              fn local(): int { return 3; }
            }
            """
        )

    def test_module_hoisting(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "forward.ia").write_text(
                "export let value = first();\n"
                "export fn first(): int { return second(); }\n"
                "export fn second(): int { return 4; }\n",
                encoding="utf-8",
            )
            statements = parse(
                'let forward = import "forward.ia"; print forward.value;'
            )
            expected = Interpreter(base_dir=root, root_dir=root).interpret(statements)
            actual = VM(base_dir=root, root_dir=root).run(
                compile_program(statements)
            )
            self.assertEqual(actual, expected)
            self.assertEqual(actual, ["4"])


if __name__ == "__main__":
    unittest.main()
