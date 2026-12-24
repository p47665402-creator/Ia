import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from ia import Interpreter, Lexer, Parser
from ia.cli import main
from ia.compiler import compile_program, disassemble
from ia.errors import IaRuntimeError
from ia.vm import VM


def parse(source):
    return Parser(Lexer(source).tokenize()).parse()


def run_vm(source):
    return VM().run(compile_program(parse(source)))


class CompilerVMTests(unittest.TestCase):
    def assert_same_as_interpreter(self, source):
        statements = parse(source)
        expected = Interpreter().interpret(statements)
        actual = VM().run(compile_program(statements))
        self.assertEqual(actual, expected)

    def test_expressions_and_short_circuit(self):
        self.assert_same_as_interpreter(
            """
            let x = 2;
            let y = 3;
            print x + y * 4;
            print -x;
            print not false;
            print false and missing;
            print true or missing;
            print "a" + "b";
            print [1] + [2];
            """
        )

    def test_loops_break_continue_and_scopes(self):
        self.assert_same_as_interpreter(
            """
            let total = 0;
            for (let i = 0; i < 6; i = i + 1) {
              if (i == 1) { continue; }
              if (i == 4) { break; }
              {
                let current = i;
                total = total + current;
              }
            }
            let j = 0;
            while (j < 3) {
              j = j + 1;
              if (j == 2) { continue; }
              total = total + j;
            }
            print total;
            {
              let total = 100;
              print total;
            }
            print total;
            """
        )

    def test_exceptions_and_finally(self):
        self.assert_same_as_interpreter(
            """
            try { throw "oops"; } catch (e) { print e; } finally { print "finally"; }
            try { print 1 / 0; } catch (e) { print "caught"; } finally { print "done"; }
            try {
              try { throw "inner"; } catch (e) { print e; throw "outer"; }
              finally { print "inner-finally"; }
            } catch (e) { print e; } finally { print "outer-finally"; }
            """
        )

    def test_exception_control_flow(self):
        self.assert_same_as_interpreter(
            """
            fn f() {
              try { return 7; } finally { print "cleanup"; }
            }
            fn g() {
              try { throw "x"; } catch (e) { print e; return 3; }
              finally { print "catch-cleanup"; }
            }
            let total = 0;
            for (let i = 0; i < 4; i = i + 1) {
              try {
                if (i == 1) { continue; }
                if (i == 3) { break; }
                total = total + i;
              } finally { print "loop-cleanup"; }
            }
            print f();
            print g();
            print total;
            """
        )

    def test_comprehensions(self):
        self.assert_same_as_interpreter(
            """
            let values = [1, 2, 3, 4];
            let squares = [x * x for x in values if x % 2 == 0];
            let mapped = {str(x): x * x for x in values if x > 2};
            let nested = [[y for y in [1, 2]] for x in [3, 4]];
            print squares;
            print mapped;
            print nested;
            """
        )

    def test_type_annotations(self):
        self.assert_same_as_interpreter(
            """
            let x: int = 1;
            fn add(a: int, b: int): int { return a + b; }
            fn identity(value: string): string { return value; }
            print add(x, 2);
            print identity("ok");
            """
        )

    def test_none_type_annotations(self):
        self.assert_same_as_interpreter(
            """
            let nothing: none = none;
            fn noop(): none { return; }
            fn implicit(): none { let value = 1; }
            let anonymous = fn(): none { return; };
            print nothing;
            print noop();
            print implicit();
            print anonymous();
            """
        )

    def test_type_annotation_errors(self):
        sources = [
            'let x: int = "s";',
            'fn f(a: int): int { return "x"; } print f(1);',
            'fn f(): int { let x = 1; } print f();',
            'fn f(a: int): int { return a; } print f("x");',
            'let x: unknown = 1;',
        ]
        for source in sources:
            with self.subTest(source=source):
                with self.assertRaises(IaRuntimeError):
                    run_vm(source)

    def test_set_literals_operations_and_iteration(self):
        self.assert_same_as_interpreter(
            """
            let values = {1, 2, 2, 3};
            print values;
            print len(values);
            print contains(values, 2);
            add(values, 2);
            add(values, 4);
            remove(values, 1);
            print values;
            print {1, 2} == {2, 1};
            let copy = set(values);
            print copy == values;
            print set([1, 1, 2]);
            print set();
            print bool(set());
            print type(values);
            let total = 0;
            for (let value in values) { total = total + value; }
            print total;
            """
        )

    def test_set_errors(self):
        sources = [
            "remove({1}, 2);",
            "add([], 1);",
            "set(1);",
            "contains(1, 1);",
        ]
        for source in sources:
            with self.subTest(source=source):
                with self.assertRaises(IaRuntimeError):
                    run_vm(source)

    def test_for_in_iterates_supported_collections(self):
        self.assert_same_as_interpreter(
            """
            let total = 0;
            for (let value in [1, 2, 3]) { total = total + value; }
            for (let value in (4, 5)) { total = total + value; }
            let text = "";
            for (let char in "ab") { text = text + char; }
            let keys = "";
            for (let key in {"x": 1, "y": 2}) { keys = keys + key; }
            let current = 0;
            for (current in [6]) { total = total + current; }
            print total;
            print text;
            print keys;
            print current;
            """
        )

    def test_for_in_break_continue_and_nested_loops(self):
        self.assert_same_as_interpreter(
            """
            let total = 0;
            for (let value in [1, 2, 3, 4]) {
              if (value == 2) { continue; }
              if (value == 4) { break; }
              total = total + value;
            }
            for (let x in [1, 2]) {
              for (let y in [3, 4]) {
                if (y == 4) { break; }
                total = total + x * y;
              }
            }
            print total;
            """
        )

    def test_functions_recursion_closures_and_anonymous_functions(self):
        self.assert_same_as_interpreter(
            """
            fn fact(n) {
              if (n <= 1) { return 1; }
              return n * fact(n - 1);
            }
            fn outer(x) {
              return fn(y) { return x + y; };
            }
            let add2 = outer(2);
            let anonymous = fn(a) { return a * 2; };
            print fact(6);
            print add2(5);
            print anonymous(4);
            """
        )

    def test_dictionary_literals_and_indexing(self):
        self.assert_same_as_interpreter(
            """
            let labels = {"a": 1, "b": 2};
            labels["a"] = 5;
            print labels;
            print labels["b"];
            print len(labels);
            """
        )

    def test_function_values_are_formatted_like_the_interpreter(self):
        self.assert_same_as_interpreter(
            """
            fn named() { return 1; }
            print named;
            print [named];
            print (named,);
            """
        )

    def test_arrays_tuples_indexing_and_builtins(self):
        self.assert_same_as_interpreter(
            """
            let values = [1, 2, 3];
            values[1] = 8;
            push(values, 4);
            print values;
            print values[-1];
            print (10, 20)[0];
            print len(values);
            print sum(values);
            print min(values);
            print max(values);
            print range(1, 4);
            print pop(values);
            print values;
            print int("4") + float("0.5");
            print bool([]);
            print type(values);
            print sqrt(9);
            """
        )

    def test_input(self):
        statements = parse('let name = input("Nom : "); print name;')
        prompts = io.StringIO()
        output = VM(
            input_stream=io.StringIO("Moussa\n"), prompt_stream=prompts
        ).run(compile_program(statements))
        self.assertEqual(output, ["Moussa"])
        self.assertEqual(prompts.getvalue(), "Nom : ")

    def test_cli_compile_and_vm(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "program.ia")
            path.write_text(
                "fn add(a, b) { return a + b; }\n"
                "let values = [1, 2, 3];\n"
                "print add(values[0], values[2]);\n",
                encoding="utf-8",
            )
            compile_output = io.StringIO()
            with redirect_stdout(compile_output):
                compile_result = main(["--compile", str(path)])
            self.assertEqual(compile_result, 0)
            self.assertIn("FUNCTION <fn add>", compile_output.getvalue())
            self.assertIn("HALT", compile_output.getvalue())
            vm_output = io.StringIO()
            with redirect_stdout(vm_output):
                vm_result = main(["--vm", str(path)])
            self.assertEqual(vm_result, 0)
            self.assertEqual(vm_output.getvalue(), "4\n")

    def test_cli_rejects_sandbox_with_vm_modes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "program.ia")
            path.write_text("print 1;\n", encoding="utf-8")
            errors = io.StringIO()
            with redirect_stderr(errors):
                result = main(["--vm", "--sandbox", str(path)])
            self.assertEqual(result, 1)
            self.assertIn("--sandbox", errors.getvalue())

    def test_disassemble_contains_instruction_addresses(self):
        program = compile_program(parse("print 1;"))
        lines = disassemble(program)
        self.assertTrue(lines[0].startswith("0000 ligne 1:"))
        self.assertEqual(lines[-1].split()[-1], "HALT")

    def test_unsupported_features_are_explicit(self):
        sources = [
            "return 1;",
            "break;",
        ]
        for source in sources:
            with self.subTest(source=source):
                with self.assertRaises(IaRuntimeError):
                    run_vm(source)

    def test_range_limits_and_builtin_type_names(self):
        self.assert_same_as_interpreter(
            """
            fn named() { return 1; }
            print type(len);
            print type(named);
            print join([named], ",");
            """
        )
        for source in [
            "print range(0, 100001);",
            "print range(0, 999999999999999999999);",
            "print range(1, 2, 0);",
        ]:
            with self.subTest(source=source):
                with self.assertRaises(IaRuntimeError):
                    run_vm(source)

    def test_identity_equality_for_functions_and_objects(self):
        self.assert_same_as_interpreter(
            """
            class A { }
            let first = A();
            let second = A();
            print first == first;
            print first == second;
            fn f() { }
            let alias = f;
            print f == f;
            print f == alias;
            """
        )

    def test_runtime_errors_are_ia_errors(self):
        sources = [
            "print 1 / 0;",
            "throw \"boom\";",
            "print [1][4];",
            "print missing;",
            "fn identity(value) { return value; } print identity();",
        ]
        for source in sources:
            with self.subTest(source=source):
                with self.assertRaises(IaRuntimeError):
                    run_vm(source)


if __name__ == "__main__":
    unittest.main()
