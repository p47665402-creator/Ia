import unittest

from ia import Lexer, Parser
from ia.checker import TypeChecker


def check(source):
    statements = Parser(Lexer(source).tokenize()).parse()
    return TypeChecker().check(statements)


class TypeInferenceTests(unittest.TestCase):
    def test_array_and_comprehension_element_types(self):
        self.assertEqual(
            check(
                """
                let numbers = [1, 2, 3];
                let first: int = numbers[0];
                let squares = [value * 2 for value in numbers];
                let square: int = squares[0];
                let generated: int = range(3)[0];
                let word: string = split("a,b", ",")[0];
                """
            ),
            [],
        )
        issues = check(
            """
            let numbers = [1, 2];
            let wrong: string = numbers[0];
            let squares = [value * 2 for value in numbers];
            let also_wrong: string = squares[0];
            """
        )
        self.assertEqual(len(issues), 2)
        self.assertTrue(all("obtenu 'int'" in issue.message for issue in issues))

    def test_tuple_and_dictionary_types(self):
        self.assertEqual(
            check(
                """
                let pair = (1, "a");
                let first: int = pair[0];
                let second: string = pair[1];
                let dictionary = {"a": 1, "b": 2};
                let value: int = dictionary["a"];
                """
            ),
            [],
        )
        issues = check(
            """
            let pair = (1, "a");
            let wrong: string = pair[0];
            let dictionary = {"a": 1};
            dictionary[1];
            """
        )
        self.assertEqual(len(issues), 2)
        self.assertIn("obtenu 'int'", issues[0].message)
        self.assertIn("Clé de dictionnaire incompatible", issues[1].message)

    def test_heterogeneous_collections_remain_dynamic(self):
        self.assertEqual(
            check(
                """
                let values = [1, "a"];
                let value: string = values[0];
                let dictionary = {"a": 1, 2: "x"};
                let item: string = dictionary["a"];
                """
            ),
            [],
        )

    def test_method_calls_and_constructors_are_checked(self):
        source = """
            class Person {
              fn init(name: string) { this.name = name; }
              fn greet(prefix: string): string { return prefix; }
            }
            let person = Person("Ia");
            person.greet(1);
            Person(2);
        """
        issues = check(source)
        self.assertEqual(len(issues), 2)
        self.assertIn("Person.greet", issues[0].message)
        self.assertIn("Person", issues[1].message)

    def test_inherited_methods_and_class_annotations(self):
        self.assertEqual(
            check(
                """
                class Person {
                  fn init(name: string) { this.name = name; }
                  fn greet(prefix: string): string { return prefix; }
                }
                class Employee extends Person { }
                let person: Person = Person("Ia");
                let message: string = person.greet("Bonjour");
                let employee = Employee("Alice");
                let other: string = employee.greet("Salut");
                """
            ),
            [],
        )

    def test_class_annotations_accept_subclasses(self):
        source = """
            class Person { }
            class Employee extends Person { }
            let person: Person = Employee();
        """
        self.assertEqual(check(source), [])
        issues = check(
            """
            class Person { }
            class Employee extends Person { }
            let employee: Employee = Person();
            """
        )
        self.assertEqual(len(issues), 1)
        self.assertIn("attendu 'object<Employee>'", issues[0].message)

    def test_missing_non_none_return_is_reported_conservatively(self):
        issues = check("fn f(): int { let value = 1; }")
        self.assertEqual(len(issues), 1)
        self.assertIn("doit retourner 'int'", issues[0].message)
        self.assertEqual(check("fn f(): none { let value = 1; }"), [])
        self.assertEqual(check("fn f(): int { if (true) { return 1; } }"), [])
        issues = check("fn outer(): int { fn inner(): int { return 1; } }")
        self.assertEqual(len(issues), 1)
        self.assertIn("outer", issues[0].message)

    def test_forward_function_declarations(self):
        self.assertEqual(
            check(
                """
                fn first(): int { return second(); }
                fn second(): int { return 2; }
                let value: int = first();
                """
            ),
            [],
        )
        issues = check(
            """
            fn first(): int { return second("x"); }
            fn second(value: int): int { return value; }
            """
        )
        self.assertEqual(len(issues), 1)
        self.assertIn("Argument 1 de 'second'", issues[0].message)


if __name__ == "__main__":
    unittest.main()
