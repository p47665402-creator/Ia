import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from ia import Interpreter, Lexer, Parser
from ia.cli import main
from ia.errors import IaRuntimeError, IaSyntaxError


def run(source):
    statements = Parser(Lexer(source).tokenize()).parse()
    return Interpreter().interpret(statements)


class GeneralLanguageTests(unittest.TestCase):
    def test_variables_arithmetic_and_assignment(self):
        output = run(
            "let x = 2; x = x + 3; let y = x * 4; print x; print y; print 10 / 4;"
        )
        self.assertEqual(output, ["5", "20", "2.5"])

    def test_recursive_function(self):
        output = run(
            """
            fn fib(n) {
              if (n < 2) { return n; }
              return fib(n - 1) + fib(n - 2);
            }
            print fib(10);
            """
        )
        self.assertEqual(output, ["55"])

    def test_closure_captures_environment(self):
        output = run(
            """
            fn makeAdder(x) {
              fn inner(y) { return x + y; }
              return inner;
            }
            let add2 = makeAdder(2);
            print add2(5);
            """
        )
        self.assertEqual(output, ["7"])

    def test_function_without_return_returns_none(self):
        output = run("fn noop() { let x = 1; } print noop();")
        self.assertEqual(output, ["none"])

    def test_conditions_and_short_circuit(self):
        output = run(
            """
            print false and (1 / 0 == 0);
            print true or (1 / 0 == 0);
            print not false;
            print !0;
            if (2 > 1) { print "oui"; } else { print "non"; }
            """
        )
        self.assertEqual(output, ["false", "true", "true", "true", "oui"])

    def test_while_loop(self):
        output = run("let i = 0; while (i < 4) { i = i + 1; } print i;")
        self.assertEqual(output, ["4"])

    def test_for_loop_break_and_continue(self):
        output = run(
            """
            let total = 0;
            for (let i = 0; i < 6; i = i + 1) {
              if (i == 2) { continue; }
              if (i == 4) { break; }
              total = total + i;
            }
            print total;
            """
        )
        self.assertEqual(output, ["4"])

    def test_arrays_index_assignment_and_builtins(self):
        output = run(
            """
            let a = [1, 2];
            push(a, 3);
            a[0] = 9;
            print len(a);
            print a[0];
            print pop(a);
            print len(a);
            """
        )
        self.assertEqual(output, ["3", "9", "3", "2"])

    def test_dictionaries_and_index_assignment(self):
        output = run(
            """
            let d = {"x": 1};
            d["y"] = 2;
            print d["x"];
            print d["y"];
            print keys(d);
            print values(d);
            """
        )
        self.assertEqual(output, ["1", "2", '["x", "y"]', "[1, 2]"])

    def test_conversions_range_and_type(self):
        output = run(
            """
            print range(1, 6, 2);
            print range(3, 0, -1);
            print int("12") + float("0.5");
            print str(true);
            print bool("");
            print type([1]);
            """
        )
        self.assertEqual(
            output, ["[1, 3, 5]", "[3, 2, 1]", "12.5", "true", "false", "array"]
        )

    def test_range_and_conversion_errors(self):
        with self.assertRaises(IaRuntimeError):
            run("print range(0, 100001);")
        with self.assertRaises(IaRuntimeError):
            run("print range(0, 999999999999999999999);")
        with self.assertRaises(IaRuntimeError):
            run('print int("abc");')

    def test_negative_indices(self):
        output = run("let a = [10, 20, 30]; print a[-1]; a[-2] = 99; print a[1];")
        self.assertEqual(output, ["30", "99"])

    def test_unknown_variable_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run("print absent;")

    def test_division_by_zero_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run("print 1 / 0;")

    def test_return_outside_function_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run("return 1;")

    def test_break_outside_loop_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run("break;")

    def test_invalid_index_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run("let a = [1]; print a[4];")

    def test_wrong_function_arity_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run("fn add(a, b) { return a + b; } print add(1);")

    def test_missing_semicolon_is_a_syntax_error(self):
        with self.assertRaises(IaSyntaxError):
            run("print 1")

    def test_duplicate_parameter_is_a_syntax_error(self):
        with self.assertRaises(IaSyntaxError):
            run("fn bad(a, a) { return a; }")


class GeneralCliTests(unittest.TestCase):
    def test_cli_executes_source_file(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "programme.ia"
            source.write_text(
                "fn add(a, b) { return a + b; } print add(2, 3);",
                encoding="utf-8",
            )
            output = io.StringIO()
            with redirect_stdout(output):
                result = main([str(source)])
        self.assertEqual(result, 0)
        self.assertEqual(output.getvalue(), "5\n")


if __name__ == "__main__":
    unittest.main()
