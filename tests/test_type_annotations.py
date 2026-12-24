import unittest

from ia.errors import IaRuntimeError, IaSyntaxError
from ia.lexer import Lexer
from ia.parser import Parser
from ia.interpreter import Interpreter


def run_ia(source: str) -> list[str]:
    tokens = Lexer(source).tokenize()
    statements = Parser(tokens).parse()
    interpreter = Interpreter()
    return interpreter.interpret(statements)


class TestTypeAnnotations(unittest.TestCase):
    def test_let_with_int_annotation(self):
        output = run_ia("let x: int = 42; print x;")
        self.assertEqual(output, ["42"])

    def test_let_with_string_annotation(self):
        output = run_ia('let name: string = "Alice"; print name;')
        self.assertEqual(output, ["Alice"])

    def test_let_with_float_annotation(self):
        output = run_ia("let pi: float = 3.14; print pi;")
        self.assertEqual(output, ["3.14"])

    def test_let_with_bool_annotation(self):
        output = run_ia("let active: bool = true; print active;")
        self.assertEqual(output, ["true"])

    def test_let_with_array_annotation(self):
        output = run_ia("let numbers: array = [1, 2, 3]; print len(numbers);")
        self.assertEqual(output, ["3"])

    def test_let_with_dictionary_annotation(self):
        output = run_ia('let user: dictionary = {"name": "Bob"}; print user["name"];')
        self.assertEqual(output, ["Bob"])

    def test_let_type_mismatch_int(self):
        with self.assertRaises(IaRuntimeError) as context:
            run_ia('let x: int = "hello";')
        self.assertIn("Type incompatible", str(context.exception))
        self.assertIn("attendu 'int'", str(context.exception))

    def test_let_type_mismatch_string(self):
        with self.assertRaises(IaRuntimeError) as context:
            run_ia("let name: string = 42;")
        self.assertIn("Type incompatible", str(context.exception))

    def test_let_unknown_type(self):
        with self.assertRaises(IaRuntimeError) as context:
            run_ia("let x: unknown_type = 42;")
        self.assertIn("Type inconnu", str(context.exception))

    def test_function_with_parameter_types(self):
        output = run_ia("""
            fn add(a: int, b: int): int {
                return a + b;
            }
            print add(2, 3);
        """)
        self.assertEqual(output, ["5"])

    def test_function_with_return_type(self):
        output = run_ia("""
            fn get_name(): string {
                return "Ia";
            }
            print get_name();
        """)
        self.assertEqual(output, ["Ia"])

    def test_function_parameter_type_mismatch(self):
        with self.assertRaises(IaRuntimeError) as context:
            run_ia("""
                fn double(x: int): int {
                    return x * 2;
                }
                double("hello");
            """)
        self.assertIn("Type incompatible", str(context.exception))

    def test_function_return_type_mismatch(self):
        with self.assertRaises(IaRuntimeError) as context:
            run_ia("""
                fn get_number(): string {
                    return 42;
                }
                get_number();
            """)
        self.assertIn("Type incompatible", str(context.exception))

    def test_function_without_annotations_still_works(self):
        output = run_ia("""
            fn add(a, b) {
                return a + b;
            }
            print add(2, 3);
        """)
        self.assertEqual(output, ["5"])

    def test_anonymous_function_with_types(self):
        output = run_ia("""
            let multiply = fn(a: int, b: int): int {
                return a * b;
            };
            print multiply(4, 5);
        """)
        self.assertEqual(output, ["20"])

    def test_class_method_with_types(self):
        output = run_ia("""
            class Calculator {
                fn add(a: int, b: int): int {
                    return a + b;
                }
            }
            let calc = Calculator();
            print calc.add(10, 20);
        """)
        self.assertEqual(output, ["30"])

    def test_mixed_annotations(self):
        output = run_ia("""
            let count: int = 0;
            let name: string = "test";
            let active: bool = true;
            let scores: array = [1, 2, 3];
            print count;
            print name;
            print active;
            print len(scores);
        """)
        self.assertEqual(output, ["0", "test", "true", "3"])


if __name__ == "__main__":
    unittest.main()
