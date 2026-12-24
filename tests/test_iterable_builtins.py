import unittest

from ia import Interpreter, Lexer, Parser, VM
from ia.compiler import compile_program
from ia.errors import IaRuntimeError


def run(source, vm=False):
    statements = Parser(Lexer(source).tokenize()).parse()
    if vm:
        return VM().run(compile_program(statements))
    return Interpreter().interpret(statements)


class IterableBuiltinTests(unittest.TestCase):
    def assert_both(self, source, expected):
        self.assertEqual(run(source), expected)
        self.assertEqual(run(source, vm=True), expected)

    def test_callbacks_accept_tuples_sets_and_generators(self):
        source = """
        fn double(x) { return x * 2; }
        fn positive(x) { return x > 1; }
        fn add(a, b) { return a + b; }
        fn values() { yield 1; yield 2; yield 2; }
        print map(double, (1, 2, 3));
        print filter(positive, {1, 2, 3});
        print reduce(add, (1, 2, 3), 0);
        print map(double, values());
        print filter(positive, values());
        """
        self.assert_both(
            source,
            ["[2, 4, 6]", "[2, 3]", "6", "[2, 4, 4]", "[2, 2]"],
        )

    def test_collection_builtins_accept_iterables(self):
        source = """
        fn values() { yield 1; yield 2; yield 2; }
        print join((1, 2, 3), "-");
        print join("ab", "-");
        print join(values(), "-");
        print unique((1, 1, 2, 2));
        print unique(values());
        print reverse((1, 2, 3));
        print reverse(values());
        print reverse("abc");
        print sort((3, 1, 2));
        """
        self.assert_both(
            source,
            [
                "1-2-3",
                "a-b",
                "1-2-2",
                "[1, 2]",
                "[1, 2]",
                "[3, 2, 1]",
                "[2, 2, 1]",
                "cba",
                "[1, 2, 3]",
            ],
        )

    def test_zip_and_enumerate_accept_iterables(self):
        source = """
        fn values() { yield "a"; yield "b"; }
        print zip((1, 2), "ab");
        print zip(values(), (1, 2));
        print enumerate({"a": 1, "b": 2});
        print enumerate(values());
        """
        self.assert_both(
            source,
            [
                '[[1, "a"], [2, "b"]]',
                '[["a", 1], ["b", 2]]',
                '[[0, "a"], [1, "b"]]',
                '[[0, "a"], [1, "b"]]',
            ],
        )

    def test_invalid_iterables_raise_in_both_modes(self):
        sources = [
            "print map(fn (x) { return x; }, 1);",
            'print join(1, "-");',
            "print reverse(1);",
            "print sort(1);",
        ]
        for source in sources:
            for vm in (False, True):
                with self.subTest(source=source, vm=vm):
                    with self.assertRaises(IaRuntimeError):
                        run(source, vm=vm)


if __name__ == "__main__":
    unittest.main()
