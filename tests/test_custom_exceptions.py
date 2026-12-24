import unittest

from ia import Interpreter, Lexer, Parser
from ia.errors import IaRuntimeError


def run(source):
    statements = Parser(Lexer(source).tokenize()).parse()
    return Interpreter().interpret(statements)


class CustomExceptionTests(unittest.TestCase):
    def test_base_exception_message(self):
        output = run(
            'try { throw Exception("boom"); } catch (error) { print error.message; }'
        )
        self.assertEqual(output, ["boom"])

    def test_custom_exception_inherits_constructor(self):
        output = run(
            """
            class MyError extends Exception { }
            try { throw MyError("custom"); } catch (error) { print error.message; }
            """
        )
        self.assertEqual(output, ["custom"])

    def test_custom_exception_constructor_uses_super(self):
        output = run(
            """
            class MyError extends Exception {
              fn init(value) { super(value); }
            }
            try { throw MyError("custom"); } catch (error) { print error.message; }
            """
        )
        self.assertEqual(output, ["custom"])

    def test_exception_format_contains_name_and_message(self):
        output = run(
            'class MyError extends Exception { } print MyError("boom");'
        )
        self.assertEqual(output, ["MyError: boom"])

    def test_uncaught_custom_exception_has_readable_error(self):
        with self.assertRaises(IaRuntimeError) as context:
            run('class MyError extends Exception { } throw MyError("boom");')
        self.assertIn("MyError: boom", str(context.exception))

    def test_exception_constructor_validates_arity(self):
        with self.assertRaises(IaRuntimeError):
            run("Exception();")

    def test_custom_exception_can_be_caught_with_finally(self):
        output = run(
            """
            class MyError extends Exception { }
            try {
              throw MyError("custom");
            } catch (error) {
              print error.message;
            } finally {
              print "finally";
            }
            """
        )
        self.assertEqual(output, ["custom", "finally"])


if __name__ == "__main__":
    unittest.main()
