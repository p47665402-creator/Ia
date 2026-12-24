import unittest

from ia import Interpreter, Lexer, Parser
from ia.compiler import compile_program
from ia.errors import IaRuntimeError
from ia.vm import VM


def parse(source):
    return Parser(Lexer(source).tokenize()).parse()


class VMClassTests(unittest.TestCase):
    def assert_same_as_interpreter(self, source):
        statements = parse(source)
        expected = Interpreter().interpret(statements)
        actual = VM().run(compile_program(statements))
        self.assertEqual(actual, expected)

    def test_methods_properties_inheritance_and_super(self):
        self.assert_same_as_interpreter(
            """
            class Person {
              fn init(name) { this.name = name; }
              fn greet() { return "Bonjour " + this.name; }
            }
            class Employee extends Person {
              fn init(name) { super(name); }
              fn greet() { return super.greet() + "!"; }
            }
            let person = Person("Moussa");
            let employee = Employee("Alice");
            print person.greet();
            print employee.greet();
            person.age = 30;
            print person.age;
            """
        )

    def test_interfaces_abstract_classes_and_custom_exceptions(self):
        self.assert_same_as_interpreter(
            """
            interface Named { fn name(): string; }
            abstract class Base implements Named {
              fn name(): string;
              fn twice() { return this.name() + this.name(); }
            }
            class Concrete extends Base {
              fn name(): string { return "Ia"; }
            }
            let concrete = Concrete();
            print concrete.twice();
            print type(Named);
            class MyError extends Exception { }
            try { throw MyError("custom"); } catch (error) { print error.message; }
            print MyError("boom");
            """
        )

    def test_class_errors(self):
        sources = [
            "abstract class Base { fn value(): int; } let base = Base();",
            "interface Named { fn name(): string; } class Person implements Named { }",
            "interface Named { fn name(x: int): string; } class Person implements Named { fn name(): string { return \"x\"; } }",
            "abstract class Base { fn value(): int; } class Concrete extends Base { }",
            "print super;",
            "class A { } let a = A(); print a.missing;",
            "class A extends 1 { }",
            "abstract class A { fn value(); fn value() { return 1; } }",
            "class A { fn value() { return super; } } let a = A(); a.value();",
        ]
        for source in sources:
            with self.subTest(source=source):
                with self.assertRaises(IaRuntimeError):
                    VM().run(compile_program(parse(source)))


if __name__ == "__main__":
    unittest.main()
