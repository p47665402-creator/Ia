import io
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

from ia import Interpreter, Lexer, Parser, VM, runtime
from ia.compiler import compile_program
from ia.errors import IaError


def parse(source):
    return Parser(Lexer(source).tokenize()).parse()


def outcome(source, vm=False):
    try:
        statements = parse(source)
        if vm:
            return "ok", VM().run(compile_program(statements))
        return "ok", Interpreter().interpret(statements)
    except IaError as error:
        return type(error).__name__, str(error)


@dataclass
class EffectOutcome:
    status: str
    output: list[str]
    error_type: str | None
    error: str | None
    state: dict[str, str]
    files: dict[str, str]
    prompt: str


def effect_outcome(source, vm, root, state_names=(), input_text=""):
    root = Path(root)
    prompt_stream = io.StringIO()
    if vm:
        engine = VM(
            input_stream=io.StringIO(input_text), prompt_stream=prompt_stream,
            base_dir=root, root_dir=root,
        )
    else:
        engine = Interpreter(
            input_stream=io.StringIO(input_text), prompt_stream=prompt_stream,
            base_dir=root, root_dir=root,
        )
    try:
        statements = parse(source)
        if vm:
            output = engine.run(compile_program(statements))
        else:
            output = engine.interpret(statements)
        status = "ok"
        error_type = None
        error = None
    except Exception as exception:
        status = "error"
        error_type = type(exception).__name__
        error = str(exception)
        output = list(engine.output)
    state = {
        name: (
            runtime.format_value(engine.globals.values[name])
            if name in engine.globals.values
            else "<absent>"
        )
        for name in state_names
    }
    files = {
        str(path.relative_to(root)): path.read_text(encoding="utf-8")
        for path in root.rglob("*")
        if path.is_file() and not path.is_symlink()
    }
    return EffectOutcome(
        status, list(output), error_type, error, state, files,
        prompt_stream.getvalue(),
    )


class VMCompatibilityTests(unittest.TestCase):
    def assert_effect_pair(self, source, state_names=(), initial_files=None, input_text=""):
        with tempfile.TemporaryDirectory() as interpreter_dir, tempfile.TemporaryDirectory() as vm_dir:
            for directory in (interpreter_dir, vm_dir):
                for name, content in (initial_files or {}).items():
                    path = Path(directory, name)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(content, encoding="utf-8")
            interpreter_result = effect_outcome(
                source, False, interpreter_dir, state_names, input_text
            )
            vm_result = effect_outcome(
                source, True, vm_dir, state_names, input_text
            )
        self.assertEqual(interpreter_result, vm_result)

    def test_valid_programs_have_identical_results(self):
        sources = [
            "fn add(a, b) { return a + b; } print add(2, 3);",
            "let values = [1, 2, 3]; print sum(values);",
            "try { throw \"x\"; } catch (error) { print error; }",
            "fn values() { yield 1; yield 2; } let g = values(); print next(g);",
            "let squares = [x * x for x in [1, 2, 3]]; print squares;",
            "print 1 + 2 * 3; print 7 / 2; print 7 % 2;",
            'print "a" + "b"; print [1] + [2];',
            "let a = [1, 2]; a[-1] = 4; print a[-1];",
            'let t = (1, "a"); print t; print t[-1];',
            "let s = {1, 2, 1}; print s; print contains(s, 2);",
            'let d = {"a": 1}; print d["a"]; print keys(d);',
            "print map(fn (x) { return x * 2; }, (1, 2, 3));",
            "print filter(fn (x) { return x > 1; }, {1, 2, 3});",
            "print reduce(fn (a, b) { return a + b; }, (1, 2, 3), 0);",
            'print join((1, 2, 3), "-"); print unique((1, 1, 2));',
            'print zip((1, 2), "ab"); print enumerate({"a": 1});',
            "print reverse((1, 2, 3)); print sort((3, 1, 2));",
            "fn values() { yield 1; yield 2; } print map(fn (x) { return x * 3; }, values());",
            "fn outer(x) { return fn (y) { return x + y; }; } let f = outer(3); print f(4);",
            "fn first() { return second(); } fn second() { return 2; } print first();",
            "class A { fn value() { return 1; } } class B extends A { fn value() { return super.value() + 1; } } print B().value();",
            "try { throw \"x\"; } catch (e) { print e; } finally { print \"finally\"; }",
            "let x: float = 1; print x;",
        ]
        for source in sources:
            with self.subTest(source=source):
                self.assertEqual(outcome(source), outcome(source, vm=True))

    def test_common_errors_have_identical_results(self):
        sources = [
            "print 1 / 0;",
            "let x: int = \"s\";",
            "print missing;",
            "throw \"boom\";",
            "print [1][true];",
            "print range(true);",
            "print range(1, 2, true);",
            "print [1][4];",
            'print {"a": 1}["b"];',
            'print 1 + "a";',
            'print 1 < "a";',
            "break;",
            "yield 1;",
            'fn f(a: int) { return a; } print f("x");',
            'fn f(): int { return "x"; } print f();',
        ]
        for source in sources:
            with self.subTest(source=source):
                self.assertEqual(outcome(source), outcome(source, vm=True))

    def test_final_state_and_prompts_match(self):
        cases = [
            (
                "let result = 0; for (let i = 0; i < 5; i = i + 1) { result = result + i; } let values = [result, 2]; print values;",
                ("result", "values"),
                None,
                "",
            ),
            (
                "class A { fn value() { return 2; } } class B extends A { fn value() { return super.value() + 3; } } let result = B().value();",
                ("result",),
                None,
                "",
            ),
            (
                "fn values() { yield 1; yield 2; yield 3; } let g = values(); let result = [next(g), next(g), next(g)];",
                ("result",),
                None,
                "",
            ),
            (
                "let a = [1]; let b = a; push(b, 2); let result = a;",
                ("result",),
                None,
                "",
            ),
            (
                'let result = input("Prénom : ");',
                ("result",),
                None,
                "Moussa\n",
            ),
            (
                'let result = input("Titre : ");',
                ("result",),
                None,
                "",
            ),
        ]
        for source, state_names, initial_files, input_text in cases:
            with self.subTest(source=source):
                self.assert_effect_pair(
                    source, state_names, initial_files, input_text
                )

    def test_file_effects_match_even_on_errors(self):
        cases = [
            (
                'let files = import "files"; files.write("note.txt", "hello"); let result = files.read("note.txt");',
                ("result",),
            ),
            (
                'let files = import "files"; files.write("partial.txt", "written"); throw "stop";',
                (),
            ),
        ]
        for source, state_names in cases:
            with self.subTest(source=source):
                self.assert_effect_pair(source, state_names)

    def test_module_effects_match(self):
        self.assert_effect_pair(
            'let module = import "extra.ia"; let result = module.value; print result;',
            ("result",),
            {"extra.ia": "export let value = 4;\n"},
        )


if __name__ == "__main__":
    unittest.main()
