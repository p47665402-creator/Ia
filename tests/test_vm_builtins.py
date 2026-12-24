import unittest

from ia import Interpreter, Lexer, Parser
from ia.compiler import compile_program
from ia.errors import IaRuntimeError
from ia.vm import VM


def parse(source):
    return Parser(Lexer(source).tokenize()).parse()


class VMBuiltinTests(unittest.TestCase):
    def assert_same_as_interpreter(self, source):
        statements = parse(source)
        expected = Interpreter().interpret(statements)
        actual = VM().run(compile_program(statements))
        self.assertEqual(actual, expected)

    def test_pure_builtins(self):
        self.assert_same_as_interpreter(
            """
            print split("a,b,c", ",");
            print join(["a", "b"], "-");
            print replace("a-b", "-", "+");
            print trim("  x  ");
            print lower("ABC");
            print upper("abc");
            print zip([1, 2], ["a", "b"]);
            print enumerate(["a", "b"]);
            print reverse([1, 2]);
            print reverse("abc");
            print unique([1, 1, 2, 2, 3]);
            print starts_with("abc", "ab");
            print ends_with("abc", "bc");
            print sort([3, 1, 2]);
            print sort(["b", "a"]);
            print keys({"a": 1, "b": 2});
            print values({"a": 1, "b": 2});
            print tuple([1, 2]);
            print tuple("ab");
            """
        )

    def test_higher_order_functions_execute_vm_callbacks(self):
        self.assert_same_as_interpreter(
            """
            fn twice(x) { return x * 2; }
            fn positive(x) { return x > 0; }
            fn add(a, b) { return a + b; }
            fn make_adder(n) {
              fn add_value(x) { return x + n; }
              return add_value;
            }
            print map(twice, [1, 2, 3]);
            print filter(positive, [-1, 0, 2]);
            print reduce(add, [1, 2, 3]);
            print reduce(add, [1, 2, 3], 10);
            print map(make_adder(5), [1, 2]);
            print map(str, [1, true]);
            """
        )

    def test_methods_and_constructors_as_callbacks(self):
        self.assert_same_as_interpreter(
            """
            class A {
              fn init(v) { this.v = v; }
              fn plus(x) { return this.v + x; }
              fn add(a, b) { return a + b + this.v; }
            }
            class Box { fn init(v) { this.v = v; } }
            let a = A(10);
            print map(a.plus, [1, 2]);
            print filter(a.plus, [1, 2]);
            print reduce(a.add, [1, 2], 0);
            print map(Box, [1, 2]);
            """
        )

    def test_generators_can_be_converted_to_collections(self):
        self.assert_same_as_interpreter(
            """
            fn values() { yield 1; yield 2; }
            print tuple(values());
            print set(values());
            """
        )

    def test_callback_exceptions_reach_the_callers_handler(self):
        self.assert_same_as_interpreter(
            """
            fn convert(value) {
              if (value == 2) { throw "bad"; }
              return value;
            }
            try { print map(convert, [1, 2]); }
            catch (error) { print error; }
            """
        )

    def test_higher_order_errors(self):
        sources = [
            "map(1, [1]);",
            "map(str, 1);",
            "filter(str, 1);",
            "reduce(str, []);",
            "fn f() { return 1; } map(f, [1]);",
            "fn f(x) { throw \"callback\"; } map(f, [1]);",
        ]
        for source in sources:
            with self.subTest(source=source):
                with self.assertRaises(IaRuntimeError):
                    VM().run(compile_program(parse(source)))


if __name__ == "__main__":
    unittest.main()
