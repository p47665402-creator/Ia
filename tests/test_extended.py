import unittest

from ia import Interpreter, Lexer, Parser
from ia.errors import IaRuntimeError, IaSyntaxError


def run(source):
    statements = Parser(Lexer(source).tokenize()).parse()
    return Interpreter().interpret(statements)


class ExtendedLanguageTests(unittest.TestCase):
    def test_class_constructor_methods_and_properties(self):
        output = run(
            """
            class Counter {
              fn init(start) { this.value = start; }
              fn increment(amount) { this.value = this.value + amount; }
              fn get() { return this.value; }
            }
            let c = Counter(3);
            c.increment(2);
            print c.get();
            c.value = 10;
            print c.value;
            print type(Counter);
            print type(c);
            """
        )
        self.assertEqual(output, ["5", "10", "class", "object"])

    def test_inheritance_and_inherited_constructor(self):
        output = run(
            """
            class Animal {
              fn init(name) { this.name = name; }
              fn speak() { return "animal"; }
              fn getName() { return this.name; }
            }
            class Dog extends Animal {
              fn speak() { return "woof"; }
            }
            class Puppy extends Dog {}
            let p = Puppy("Rex");
            print p.speak();
            print p.getName();
            """
        )
        self.assertEqual(output, ["woof", "Rex"])

    def test_throw_catch_and_finally(self):
        output = run(
            """
            try { throw "oops"; } catch (e) { print e; } finally { print "finally"; }
            try { print 1 / 0; } catch (e) { print "caught"; } finally { print "done"; }
            """
        )
        self.assertEqual(output, ["oops", "finally", "caught", "done"])

    def test_finally_runs_on_return(self):
        output = run(
            """
            fn f() {
              try { return 7; } finally { print "cleanup"; }
            }
            print f();
            """
        )
        self.assertEqual(output, ["cleanup", "7"])

    def test_uncaught_throw_is_an_ia_error(self):
        with self.assertRaises(IaRuntimeError):
            run('throw "boom";')

    def test_lambda_and_higher_order_function(self):
        output = run(
            """
            let twice = fn (x) { return x * 2; };
            let apply = fn (f, x) { return f(x); };
            print apply(twice, 5);
            """
        )
        self.assertEqual(output, ["10"])

    def test_comprehension_with_filter_and_closure(self):
        output = run(
            """
            let factor = 3;
            let values = [x * factor for x in [1, 2, 3] if x > 1];
            print values;
            let chars = [c for c in "ab"];
            print chars;
            """
        )
        self.assertEqual(output, ["[6, 9]", '["a", "b"]'])

    def test_invalid_superclass_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run("class Bad extends 1 {}")

    def test_unknown_property_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run("class A {} let a = A(); print a.missing;")

    def test_try_requires_catch_or_finally(self):
        with self.assertRaises(IaSyntaxError):
            run("try { print 1; }")

    def test_class_body_requires_methods(self):
        with self.assertRaises(IaSyntaxError):
            run("class A { let x = 1; }")


if __name__ == "__main__":
    unittest.main()
