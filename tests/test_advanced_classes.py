import unittest

from ia import Interpreter, Lexer, Parser
from ia.errors import IaRuntimeError, IaSyntaxError


def run(source):
    statements = Parser(Lexer(source).tokenize()).parse()
    return Interpreter().interpret(statements)


class AdvancedClassesTests(unittest.TestCase):
    def test_super_method(self):
        output = run(
            """
            class A { fn greet() { return "A"; } }
            class B extends A { fn greet() { return super.greet() + "B"; } }
            let b = B(); print b.greet();
            """
        )
        self.assertEqual(output, ["AB"])

    def test_super_constructor(self):
        output = run(
            """
            class A { fn init(x) { this.x = x; } }
            class B extends A { fn init(x) { super(x); } }
            let b = B(42); print b.x;
            """
        )
        self.assertEqual(output, ["42"])

    def test_super_in_generator_method(self):
        output = run(
            """
            class A { fn values() { yield 1; } }
            class B extends A {
              fn values() {
                for (let x in super.values()) { yield x; }
                yield 2;
              }
            }
            let b = B(); for (let x in b.values()) { print x; }
            """
        )
        self.assertEqual(output, ["1", "2"])

    def test_interface_implementation_and_type(self):
        output = run(
            """
            interface Named { fn name(): string; }
            class Person implements Named {
              fn name(): string { return "Ia"; }
            }
            let person = Person(); print person.name(); print type(Named);
            """
        )
        self.assertEqual(output, ["Ia", "interface"])

    def test_multiple_interfaces(self):
        output = run(
            """
            interface A { fn a(): int; }
            interface B { fn b(): int; }
            class C implements A, B {
              fn a(): int { return 1; }
              fn b(): int { return 2; }
            }
            let c = C(); print c.a(); print c.b();
            """
        )
        self.assertEqual(output, ["1", "2"])

    def test_missing_interface_method_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run(
                "interface Named { fn name(): string; } "
                "class Person implements Named { }"
            )

    def test_incompatible_interface_signature_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run(
                "interface Named { fn name(x: int): string; } "
                "class Person implements Named { fn name(): string { return \"x\"; } }"
            )

    def test_abstract_class_cannot_be_instantiated(self):
        with self.assertRaises(IaRuntimeError):
            run("abstract class Base { fn value(): int; } let base = Base();")

    def test_concrete_class_must_implement_abstract_methods(self):
        with self.assertRaises(IaRuntimeError):
            run(
                "abstract class Base { fn value(): int; } "
                "class Concrete extends Base { }"
            )

    def test_abstract_class_can_have_concrete_methods(self):
        output = run(
            """
            abstract class Base {
              fn value(): int;
              fn twice() { return this.value() * 2; }
            }
            class Concrete extends Base { fn value(): int { return 3; } }
            let concrete = Concrete(); print concrete.twice();
            """
        )
        self.assertEqual(output, ["6"])

    def test_super_outside_method_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run("print super;")

    def test_interface_cannot_contain_method_body(self):
        with self.assertRaises(IaSyntaxError):
            run("interface Bad { fn value() { return 1; } }")

    def test_concrete_class_cannot_contain_signature(self):
        with self.assertRaises(IaSyntaxError):
            run("class Bad { fn value(): int; }")


if __name__ == "__main__":
    unittest.main()
