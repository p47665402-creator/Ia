import unittest

from ia import Interpreter, Lexer, Parser
from ia.compiler import compile_program
from ia.errors import IaRuntimeError
from ia.vm import VM


def parse(source):
    return Parser(Lexer(source).tokenize()).parse()


class VMGeneratorTests(unittest.TestCase):
    def assert_same_as_interpreter(self, source):
        statements = parse(source)
        expected = Interpreter().interpret(statements)
        actual = VM().run(compile_program(statements))
        self.assertEqual(actual, expected)

    def test_lazy_generators_next_and_for_in(self):
        self.assert_same_as_interpreter(
            """
            fn values(n) {
              let i = 0;
              while (i < n) {
                print "start";
                yield i;
                i = i + 1;
              }
              return 99;
            }
            let generated = values(3);
            print "created";
            print next(generated);
            print "between";
            for (let value in generated) { print value; }
            """
        )

    def test_generator_methods_comprehensions_and_close(self):
        self.assert_same_as_interpreter(
            """
            class A { fn values() { yield 1; } }
            class B extends A {
              fn values() {
                for (let x in super.values()) { yield x; }
                yield 2;
              }
            }
            let b = B();
            let mapped = [x * 2 for x in b.values()];
            print mapped;
            fn with_cleanup() {
              try { yield 1; } finally { print "cleanup"; }
            }
            let generated = with_cleanup();
            print next(generated);
            close(generated);
            close(generated);
            let unstarted = with_cleanup();
            close(unstarted);
            print "closed";
            """
        )

    def test_generator_errors(self):
        sources = [
            "yield 1;",
            "print next(1);",
            "fn values() { yield 1; } let g = values(); print next(g); print next(g);",
            "fn values() { yield 1 / 0; } let g = values(); next(g);",
        ]
        for source in sources:
            with self.subTest(source=source):
                with self.assertRaises(IaRuntimeError):
                    VM().run(compile_program(parse(source)))


if __name__ == "__main__":
    unittest.main()
