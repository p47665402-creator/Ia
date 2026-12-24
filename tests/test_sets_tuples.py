import unittest

from ia import Interpreter, Lexer, Parser
from ia.errors import IaRuntimeError


def run(source):
    statements = Parser(Lexer(source).tokenize()).parse()
    return Interpreter().interpret(statements)


class SetsTuplesTests(unittest.TestCase):
    def test_tuple_literal_indexing_and_length(self):
        output = run(
            'let t = (1, "a", true); print t; print t[0]; print t[-1]; print len(t);'
        )
        self.assertEqual(output, ['(1, "a", true)', "1", "true", "3"])

    def test_empty_and_single_element_tuples(self):
        output = run(
            "let empty = (); let single = (1,); "
            "print empty; print single; print len(empty); print len(single);"
        )
        self.assertEqual(output, ["()", "(1,)", "0", "1"])

    def test_tuple_conversion_and_iteration(self):
        output = run(
            "let t = tuple([1, 2]); for (let x in t) { print x; } print type(t);"
        )
        self.assertEqual(output, ["1", "2", "tuple"])

    def test_tuple_is_immutable(self):
        with self.assertRaises(IaRuntimeError):
            run("let t = (1, 2); t[0] = 3;")

    def test_set_literal_removes_duplicates(self):
        output = run("let s = {1, 2, 1}; print s; print len(s);")
        self.assertEqual(output, ["{1, 2}", "2"])

    def test_set_conversion_empty_set_and_type(self):
        output = run(
            "let s = set([1, 2, 2]); let empty = set(); "
            "print s; print empty; print type(s);"
        )
        self.assertEqual(output, ["{1, 2}", "set()", "set"])

    def test_set_add_remove_and_contains(self):
        output = run(
            "let s = {1}; add(s, 2); add(s, 2); print contains(s, 2); "
            "remove(s, 1); print s; print len(s);"
        )
        self.assertEqual(output, ["true", "{2}", "1"])

    def test_set_iteration_and_tuple_contains(self):
        output = run(
            "let s = {1, 2}; for (let x in s) { print x; } "
            "print contains((1, 2), 2);"
        )
        self.assertEqual(output, ["1", "2", "true"])

    def test_set_equality_ignores_order(self):
        output = run("print {1, 2} == {2, 1}; print {1} == {2};")
        self.assertEqual(output, ["true", "false"])

    def test_set_and_tuple_type_annotations(self):
        output = run(
            "let t: tuple = (1, 2); let s: set = {1}; "
            "print type(t); print type(s);"
        )
        self.assertEqual(output, ["tuple", "set"])

    def test_dictionary_syntax_is_preserved(self):
        output = run('let d = {"a": 1, "b": 2}; print d; print d["a"];')
        self.assertEqual(output, ['{"a": 1, "b": 2}', "1"])

    def test_grouping_is_preserved(self):
        output = run("let x = (1 + 2) * 3; print x;")
        self.assertEqual(output, ["9"])

    def test_set_and_tuple_errors(self):
        with self.assertRaises(IaRuntimeError):
            run("let s = {1}; remove(s, 2);")
        with self.assertRaises(IaRuntimeError):
            run("add([1], 2);")
        with self.assertRaises(IaRuntimeError):
            run("set(1);")
        with self.assertRaises(IaRuntimeError):
            run("tuple(1);")


if __name__ == "__main__":
    unittest.main()
