import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from ia.cli import main
from ia.compiler import compile_program
from ia.errors import IaRuntimeError, IaSyntaxError
from ia.interpreter import Interpreter
from ia.lexer import Lexer
from ia.parser import Parser
from ia.vm import VM


def parse(source):
    return Parser(Lexer(source).tokenize()).parse()


ENGINES = {
    "interpreter": lambda source: Interpreter().interpret(parse(source)),
    "vm": lambda source: VM().run(compile_program(parse(source))),
}


class RobustnessTests(unittest.TestCase):
    def assert_output(self, source, expected):
        for name, run in ENGINES.items():
            with self.subTest(engine=name):
                self.assertEqual(run(source), expected)

    def assert_error(self, source, message):
        for name, run in ENGINES.items():
            with self.subTest(engine=name):
                with self.assertRaisesRegex(IaRuntimeError, message):
                    run(source)

    def test_deep_recursion_is_supported(self):
        self.assert_output(
            "fn f(n) { if (n > 0) { return 1 + f(n - 1); } return 0; } print f(900);",
            ["900"],
        )

    def test_infinite_recursion_is_an_ia_error(self):
        self.assert_error("fn f() { return f(); } f();", "Profondeur d’appel")

    def test_recursion_through_generators_is_bounded(self):
        self.assert_error(
            "fn g() { for (x in g()) { yield x; } } next(g());", "Profondeur d’appel"
        )

    def test_numeric_overflow_is_an_ia_error(self):
        big = "let x = 10; for (let i = 0; i < 9; i += 1) { x *= x; } "
        self.assert_error(big + "print x / 3;", "Dépassement")
        self.assert_error(big + "print x + 0.5;", "Dépassement")

    def test_huge_integers_are_bounded(self):
        self.assert_error("let x = 3; while (true) { x *= x; }", "Entier trop grand")

    def test_cyclic_array_can_be_printed(self):
        self.assert_output("let a = [1]; push(a, a); print a;", ["[1, [...]]"])

    def test_cyclic_comparison_is_an_ia_error(self):
        self.assert_error(
            "let a = []; push(a, a); let b = []; push(b, b); print a == b;",
            "trop profonde",
        )

    def test_nested_equality_keeps_bool_distinct_from_int(self):
        self.assert_output(
            'print [1] == [true]; print {"a": 1} == {"a": true}; print [1] == [1.0];',
            ["false", "false", "true"],
        )

    def test_generator_keeps_thrown_value(self):
        self.assert_output(
            """
            class E extends Exception {}
            fn g() { throw E("m"); yield 1; }
            try { next(g()); } catch (e) { print e.message; }
            try { for (let v in [1]) { for (let w in g()) {} } } catch (e) { print e; }
            """,
            ["m", "E: m"],
        )

    def test_compound_assignment(self):
        self.assert_output(
            """
            let x = 10; x += 5; x -= 3; x *= 2; x /= 4; print x;
            let a = [7]; a[0] %= 4; print a;
            let d = {"n": "a"}; d.n += "b"; print d.n;
            """,
            ["6.0", "[3]", "ab"],
        )

    def test_compound_assignment_rejects_call_in_target(self):
        with self.assertRaisesRegex(IaSyntaxError, "n’accepte pas d’appel"):
            parse("a[f()] += 1;")

    def test_block_comments(self):
        self.assert_output("/* un\n deux */ print /* x */ 1;", ["1"])
        with self.assertRaisesRegex(IaSyntaxError, "Commentaire non terminé"):
            parse("/* oubli")

    def test_cli_keeps_output_printed_before_an_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "p.ia"
            path.write_text('print "avant"; throw "boom";', encoding="utf-8")
            for flags in ([], ["--vm"]):
                with self.subTest(flags=flags):
                    out, err = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(out):
                        with contextlib.redirect_stderr(err):
                            code = main([*flags, str(path)])
                    self.assertEqual(code, 1)
                    self.assertEqual(out.getvalue(), "avant\n")
                    self.assertIn("boom", err.getvalue())


if __name__ == "__main__":
    unittest.main()
