import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from ia import Lexer, Parser
from ia.cli import main
from ia.linter import Linter


def lint(source, include_unused_functions=False, include_constant_conditions=False):
    statements = Parser(Lexer(source).tokenize()).parse()
    issues = Linter().lint(statements)
    if not include_unused_functions:
        issues = [issue for issue in issues if issue.code != "UNUSED_FUNCTION"]
    if not include_constant_conditions:
        issues = [issue for issue in issues if issue.code != "CONSTANT_CONDITION"]
    return issues


class LinterTests(unittest.TestCase):
    def test_unused_parameter_is_reported(self):
        issues = lint("fn f(x) { return 1; }")
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, "UNUSED_PARAMETER")

    def test_used_parameter_is_accepted(self):
        self.assertEqual(lint("fn f(x) { return x; }"), [])

    def test_unused_local_variable_is_reported(self):
        issues = lint("fn f() { let x = 1; return 2; }")
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, "UNUSED_VARIABLE")

    def test_used_local_variable_is_accepted(self):
        self.assertEqual(lint("fn f() { let x = 1; return x; }"), [])

    def test_captured_variable_is_considered_used(self):
        source = """
        fn outer() {
          let x = 1;
          fn inner() { return x; }
          return inner();
        }
        """
        self.assertEqual(lint(source), [])

    def test_unreachable_code_after_return_is_reported(self):
        issues = lint('fn f() { return 1; print "x"; }')
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, "UNREACHABLE_CODE")

    def test_unreachable_code_after_break_is_reported(self):
        issues = lint('fn f() { while (true) { break; print "x"; } }')
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, "UNREACHABLE_CODE")

    def test_top_level_variables_are_not_reported(self):
        self.assertEqual(lint("let x = 1;"), [])

    def test_unused_import_is_reported(self):
        issues = lint('let json = import "json";')
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, "UNUSED_IMPORT")

    def test_used_and_exported_imports_are_accepted(self):
        source = """
        let json = import "json";
        export let config = import "files";
        print json.stringify({"a": 1});
        """
        self.assertEqual(lint(source), [])

    def test_duplicate_dictionary_key_is_reported(self):
        issues = lint('let d = {"a": 1, "a": 2};')
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, "DUPLICATE_KEY")

    def test_distinct_and_dynamic_keys_are_accepted(self):
        source = """
        let key = "a";
        let d = {"a": 1, "b": 2, key: 3, key: 4};
        """
        self.assertEqual(lint(source), [])

    def test_equivalent_numeric_keys_are_reported(self):
        issues = lint('let d = {1: "a", 1.0: "b"};')
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, "DUPLICATE_KEY")

    def test_unused_function_is_reported(self):
        issues = lint("fn helper() { return 1; }", include_unused_functions=True)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, "UNUSED_FUNCTION")

    def test_used_and_exported_functions_are_accepted(self):
        source = """
        fn helper() { return 1; }
        export fn exported_helper() { return 2; }
        print helper();
        """
        self.assertEqual(lint(source, include_unused_functions=True), [])

    def test_recursive_unused_function_is_reported(self):
        source = """
        fn factorial(n) {
          if (n == 0) { return 1; }
          return n * factorial(n - 1);
        }
        """
        issues = lint(source, include_unused_functions=True)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, "UNUSED_FUNCTION")

    def test_function_used_by_another_function_is_accepted(self):
        source = """
        fn helper() { return 1; }
        fn caller() { return helper(); }
        print caller();
        """
        self.assertEqual(lint(source, include_unused_functions=True), [])

    def test_class_methods_are_not_reported_as_module_functions(self):
        self.assertEqual(lint("class A { fn helper() { } }"), [])

    def test_constant_if_condition_is_reported(self):
        issues = lint('if (true) { print "x"; }', include_constant_conditions=True)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, "CONSTANT_CONDITION")

    def test_constant_while_condition_is_reported(self):
        issues = lint('while (false) { print "x"; }', include_constant_conditions=True)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, "CONSTANT_CONDITION")

    def test_dynamic_and_numeric_conditions_are_accepted(self):
        self.assertEqual(lint('let x = true; if (x) { print "x"; }'), [])
        self.assertEqual(lint('if (1) { print "x"; }'), [])

    def test_cli_lint_accepts_clean_program(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "clean.ia")
            path.write_text("fn f(x) { return x; } print f(1);", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                result = main(["--lint", str(path)])
            self.assertEqual(result, 0)
            self.assertIn("Aucun problème", output.getvalue())

    def test_cli_lint_rejects_findings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "finding.ia")
            path.write_text("fn f(x) { return 1; }", encoding="utf-8")
            errors = io.StringIO()
            with redirect_stderr(errors):
                result = main(["--lint", str(path)])
            self.assertEqual(result, 1)
            self.assertIn("UNUSED_PARAMETER", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
