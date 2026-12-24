import tempfile
import unittest
from pathlib import Path

from ia import Interpreter, Lexer, Parser
from ia.errors import IaRuntimeError


def run_with_files(files, source):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for name, content in files.items():
            (root / name).write_text(content, encoding="utf-8")
        statements = Parser(Lexer(source).tokenize()).parse()
        return Interpreter(base_dir=root).interpret(statements)


class ModuleTests(unittest.TestCase):
    def test_import_and_export(self):
        output = run_with_files(
            {
                "math.ia": """
                export let pi = 3.14159;
                export fn add(a, b) { return a + b; }
                let hidden = 99;
                """
            },
            """
            let math = import "math.ia";
            print math.add(2, 3);
            print math.pi;
            """,
        )
        self.assertEqual(output, ["5", "3.14159"])

    def test_nested_import(self):
        output = run_with_files(
            {
                "a.ia": "export let value = 42;",
                "b.ia": """
                let a = import "a.ia";
                export fn get() { return a.value; }
                """,
            },
            'let b = import "b.ia"; print b.get();',
        )
        self.assertEqual(output, ["42"])

    def test_module_cache_reuses_module_state(self):
        output = run_with_files(
            {
                "counter.ia": """
                let counter = 0;
                export fn next() {
                  counter = counter + 1;
                  return counter;
                }
                """
            },
            """
            let a = import "counter.ia";
            let b = import "counter.ia";
            print a.next();
            print b.next();
            """,
        )
        self.assertEqual(output, ["1", "2"])

    def test_circular_import_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run_with_files(
                {
                    "a.ia": 'let b = import "b.ia"; export let a = 1;',
                    "b.ia": 'let a = import "a.ia"; export let b = 2;',
                },
                'let a = import "a.ia";',
            )

    def test_import_from_project_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "shared.ia").write_text("export let value = 42;", encoding="utf-8")
            (root / "examples").mkdir()
            statements = Parser(
                Lexer('let shared = import "../shared.ia"; print shared.value;').tokenize()
            ).parse()
            output = Interpreter(
                base_dir=root / "examples", root_dir=root
            ).interpret(statements)
        self.assertEqual(output, ["42"])

    def test_export_outside_module_is_an_error(self):
        statements = Parser(Lexer("export let x = 1;").tokenize()).parse()
        with self.assertRaises(IaRuntimeError):
            Interpreter().interpret(statements)

    def test_missing_module_is_an_error(self):
        statements = Parser(Lexer('let m = import "missing.ia";').tokenize()).parse()
        with self.assertRaises(IaRuntimeError):
            Interpreter().interpret(statements)


if __name__ == "__main__":
    unittest.main()
