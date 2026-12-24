import unittest

from ia import Interpreter, Lexer, Parser
from ia.errors import IaRuntimeError


def run(source):
    statements = Parser(Lexer(source).tokenize()).parse()
    return Interpreter().interpret(statements)


class GeneratorTests(unittest.TestCase):
    def test_generator_is_lazy(self):
        output = run(
            'fn gen() { print "body"; yield 1; } '
            'let g = gen(); print "created"; print next(g); close(g);'
        )
        self.assertEqual(output, ["created", "body", "1"])

    def test_for_in_and_yield_inside_loop(self):
        output = run(
            "fn gen() { for (let i in [1, 2, 3]) { yield i; } } "
            "let g = gen(); for (let x in g) { print x; }"
        )
        self.assertEqual(output, ["1", "2", "3"])

    def test_next_and_close(self):
        output = run(
            "fn gen() { yield 1; yield 2; } let g = gen(); "
            "print next(g); print next(g); close(g); print \"closed\";"
        )
        self.assertEqual(output, ["1", "2", "closed"])

    def test_close_before_first_iteration(self):
        output = run(
            'fn gen() { print "body"; yield 1; } let g = gen(); '
            'close(g); print "closed";'
        )
        self.assertEqual(output, ["closed"])

    def test_generator_type_and_tuple_conversion(self):
        output = run(
            "fn gen() { yield 1; yield 2; } let g = gen(); "
            "print type(g); print tuple(g);"
        )
        self.assertEqual(output, ["generator", "(1, 2)"])

    def test_generator_with_parameters(self):
        output = run(
            "fn gen(x: int): int { yield x; return x; } "
            "let g = gen(4); print next(g); close(g);"
        )
        self.assertEqual(output, ["4"])

    def test_generator_with_while_loop(self):
        output = run(
            "fn gen() { let i = 0; while (i < 3) { yield i; i = i + 1; } } "
            "let g = gen(); for (let x in g) { print x; }"
        )
        self.assertEqual(output, ["0", "1", "2"])

    def test_nested_generator_function(self):
        output = run(
            "fn outer() { fn inner() { yield 1; } return inner(); } "
            "let g = outer(); for (let x in g) { print x; }"
        )
        self.assertEqual(output, ["1"])

    def test_anonymous_generator(self):
        output = run(
            "let f = fn() { yield 1; yield 2; }; let g = f(); "
            "for (let x in g) { print x; }"
        )
        self.assertEqual(output, ["1", "2"])

    def test_exhausted_generator_is_an_error_with_next(self):
        with self.assertRaises(IaRuntimeError):
            run("fn gen() { yield 1; } let g = gen(); print next(g); next(g);")

    def test_generator_error_propagates(self):
        with self.assertRaises(IaRuntimeError):
            run('fn gen() { yield 1; throw "boom"; } let g = gen(); print next(g); next(g);')

    def test_yield_outside_generator_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run("yield 1;")

    def test_generator_parameter_type_is_checked(self):
        with self.assertRaises(IaRuntimeError):
            run('fn gen(x: int) { yield x; } gen("wrong");')


if __name__ == "__main__":
    unittest.main()
