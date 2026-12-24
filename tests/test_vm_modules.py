import tempfile
import unittest
from pathlib import Path

from ia import Lexer, Parser, VM, compile_program
from ia.errors import IaRuntimeError


def run(root, source):
    statements = Parser(Lexer(source).tokenize()).parse()
    return VM(base_dir=root, root_dir=root).run(compile_program(statements))


class VMModuleTests(unittest.TestCase):
    def test_standard_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = run(
                root,
                """
                let json = import "json";
                let data = json.parse('{"a":[1,true]}');
                print json.stringify(data);
                let regex = import "regex";
                print regex.search("[0-9]+", "Ia 2026");
                let dates = import "dates";
                print dates.add_days("2024-01-31", 1);
                let math = import "math";
                print math.pow(2, 5);
                let files = import "files";
                files.write("note.txt", "bonjour");
                print files.read("note.txt");
                print files.exists("note.txt");
                """,
            )
            self.assertEqual(
                output,
                ['{"a":[1,true]}', "2026", "2024-02-01", "32.0", "bonjour", "true"],
            )
            self.assertEqual((root / "note.txt").read_text(encoding="utf-8"), "bonjour")

    def test_project_modules_nested_imports_and_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "nested.ia").write_text("export let value = 7;\n", encoding="utf-8")
            (root / "helper.ia").write_text(
                'let nested = import "nested.ia";\n'
                "export let value = nested.value;\n"
                "export fn double(x) { return x * 2; }\n",
                encoding="utf-8",
            )
            (root / "counter.ia").write_text(
                "let count = 0;\n"
                "export fn next() { count = count + 1; return count; }\n",
                encoding="utf-8",
            )
            output = run(
                root,
                """
                let helper = import "helper.ia";
                print helper.value;
                print helper.double(4);
                let counter = import "counter.ia";
                print counter.next();
                print counter.next();
                let again = import "counter.ia";
                print again.next();
                """,
            )
            self.assertEqual(output, ["7", "8", "1", "2", "3"])

    def test_circular_import_and_export_outside_module(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.ia").write_text('let b = import "b.ia";\n', encoding="utf-8")
            (root / "b.ia").write_text('let a = import "a.ia";\n', encoding="utf-8")
            with self.assertRaises(IaRuntimeError):
                run(root, 'let a = import "a.ia";')
            with self.assertRaises(IaRuntimeError):
                run(root, "export let value = 1;")


if __name__ == "__main__":
    unittest.main()
