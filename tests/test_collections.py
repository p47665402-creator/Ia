import unittest

from ia import Interpreter, Lexer, Parser
from ia.errors import IaRuntimeError


def run(source):
    statements = Parser(Lexer(source).tokenize()).parse()
    return Interpreter().interpret(statements)


class CollectionTests(unittest.TestCase):
    def test_map(self):
        output = run(
            """
            let double = fn (x) { return x * 2; };
            print map(double, [1, 2, 3]);
            """
        )
        self.assertEqual(output, ["[2, 4, 6]"])

    def test_filter_and_reduce(self):
        output = run(
            """
            print filter(fn (x) { return x > 1; }, [1, 2, 3]);
            print reduce(fn (acc, x) { return acc + x; }, [1, 2, 3], 0);
            print reduce(fn (acc, x) { return acc + x; }, [1, 2, 3]);
            """
        )
        self.assertEqual(output, ["[2, 3]", "6", "6"])

    def test_sort_and_contains(self):
        output = run(
            """
            print sort([3, 1, 2]);
            print sort(["b", "a"]);
            print contains([1, 2], 2);
            print contains("abc", "b");
            let d = {"x": 1};
            print contains(d, "x");
            """
        )
        self.assertEqual(output, ["[1, 2, 3]", '["a", "b"]', "true", "true", "true"])

    def test_split_and_join(self):
        output = run(
            """
            print split("a,b,c", ",");
            print join(["a", "b", "c"], "-");
            print join([1, 2], ",");
            """
        )
        self.assertEqual(output, ['["a", "b", "c"]', "a-b-c", "1,2"])

    def test_replace_trim_and_case(self):
        output = run(
            """
            print replace("a-b", "-", "+");
            print trim("  ia  ");
            print lower("ABC");
            print upper("abc");
            """
        )
        self.assertEqual(output, ["a+b", "ia", "abc", "ABC"])

    def test_callable_and_reduce_errors(self):
        with self.assertRaises(IaRuntimeError):
            run("print map(1, [1]);")
        with self.assertRaises(IaRuntimeError):
            run("print reduce(fn (a, b) { return a + b; }, []);")

    def test_sort_and_string_errors(self):
        with self.assertRaises(IaRuntimeError):
            run('print sort([1, "a"]);')
        with self.assertRaises(IaRuntimeError):
            run('print split("a", "");')
        with self.assertRaises(IaRuntimeError):
            run('print replace("a", "", "b");')


if __name__ == "__main__":
    unittest.main()
