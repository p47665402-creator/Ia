import unittest

from ia.checker import TypeChecker
from ia.errors import IaSyntaxError
from ia.linter import Linter

import test_robustness
from test_robustness import parse


class LanguageV2Tests(unittest.TestCase):
    assert_output = test_robustness.RobustnessTests.assert_output
    assert_error = test_robustness.RobustnessTests.assert_error

    def test_each_loop_turn_has_its_own_variable(self):
        self.assert_output(
            """
            let a = []; for (let x in [1, 2, 3]) { a.push(fn() { return x; }); }
            let b = []; for (let i = 0; i < 3; i += 1) { b.push(fn() { return i; }); }
            print [f() for f in a]; print [f() for f in b];
            """,
            ["[1, 2, 3]", "[0, 1, 2]"],
        )

    def test_loop_body_can_still_change_the_counter(self):
        self.assert_output(
            """
            for (let i = 0; i < 6; i += 1) { i += 1; print i; }
            for (let i = 0; i < 3; i += 1) { if (i == 1) { continue; } print i; }
            let x = 0; for (x in [4, 5]) {} print x;
            """,
            ["1", "3", "5", "0", "2", "5"],
        )

    def test_bool_and_int_keys_are_distinct(self):
        self.assert_output(
            """
            let d = {1: "un", true: "vrai", (0,): "z", (false,): "f"};
            print d; print d[true]; print d[1]; print d[(false,)];
            print contains({1: 2}, true); print keys({true: 1});
            d[false] = "faux"; print len([k for k in d]);
            print {x: x for x in [true, 1]};
            """,
            [
                '{1: "un", true: "vrai", (0,): "z", (false,): "f"}',
                "vrai", "un", "f", "false", "[true]", "5", "{true: true, 1: 1}",
            ],
        )

    def test_methods_on_values(self):
        self.assert_output(
            """
            print "Ab".upper(); print " a,b ".trim().split(",").join("-");
            let a = [3, 1, 2]; a.push(4); print a.sort(); print a.pop(); print a.len();
            print a.map(fn(x) { return x * 2; }).filter(fn(x) { return x > 2; });
            print a.reduce(fn(s, x) { return s + x; }, 10);
            let s = {1, 2}; s.add(3); print s.contains(3);
            let d = {"upper": 1}; print d.upper;
            """,
            ["AB", "a-b", "[1, 2, 3, 4]", "4", "3", "[6, 4]", "16", "true", "1"],
        )

    def test_unknown_method_is_an_error(self):
        self.assert_error('"a".push(1);', "Propriété inaccessible 'push'")

    def test_default_parameters(self):
        self.assert_output(
            """
            fn f(a, b = a + 1, c: string = "x") { return str(a) + str(b) + c; }
            print f(1); print f(1, 5); print f(1, 5, "y");
            class P { fn init(n = "Poi") { this.n = n; } }
            print P().n; print P("z").n;
            fn g(n = 2) { yield n; } print next(g()); print next(g(7));
            let h = fn(x = []) { x.push(1); return x.len(); }; print h(); print h();
            """,
            ["12x", "15x", "15y", "Poi", "z", "2", "7", "1", "1"],
        )

    def test_default_parameter_errors(self):
        self.assert_error("fn f(a, b = 1) {} f();", "attend 1 à 2")
        self.assert_error('fn f(a: int = "x") {} f();', "Type incompatible")
        with self.assertRaisesRegex(IaSyntaxError, "obligatoire"):
            parse("fn f(a = 1, b) {}")

    def test_static_tools_understand_defaults(self):
        source = "let base = 2; fn f(a, b: int = base) { return a + b; } print f(1);"
        self.assertEqual(TypeChecker().check(parse(source)), [])
        self.assertEqual(Linter().lint(parse(source)), [])
        issues = TypeChecker().check(parse('fn f(a: int = "x") {} f();'))
        self.assertEqual(len(issues), 1)


if __name__ == "__main__":
    unittest.main()
