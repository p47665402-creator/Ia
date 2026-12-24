import os
import random
import unittest

from ia import Interpreter, Lexer, Parser, VM, runtime
from ia.compiler import compile_program
from ia.errors import IaError, IaSyntaxError
from ia_native.errors import ProgramValidationError
from ia_native.generator import generate_program
from ia_native.validator import validate_program


def fuzz_scale() -> int:
    raw = os.environ.get("IA_FUZZ_SCALE", "1")
    try:
        value = int(raw)
    except ValueError as error:
        raise ValueError("IA_FUZZ_SCALE doit être un entier") from error
    if value <= 0:
        raise ValueError("IA_FUZZ_SCALE doit être strictement positif")
    return min(value, 4)


SCALE = fuzz_scale()
MAX_STEPS = 2000

FRAGMENTS = (
    "let ", "fn ", "print ", "if ", "else ", "while ", "for ", "in ",
    "class ", "try ", "catch ", "finally ", "throw ", "return ", "break ",
    "continue ", "yield ", "true", "false", "none", "and", "or", "not",
    "x", "y", "result", "0", "1", "2", "12", "3.14", '"', "'", "\\",
    "\n", " ", "\t", ";", "{", "}", "(", ")", "[", "]", "=", "==",
    "+", "-", "*", "/", "%", "<", ">", "!", ",", ":", ".", "#", "//",
    "@", "\x00", "é", "²",
)


def parse_source(source):
    return Parser(Lexer(source).tokenize()).parse()


def engine_outcome(source, vm=False):
    engine = VM() if vm else Interpreter()
    output = []
    try:
        statements = parse_source(source)
        if vm:
            output = engine.run(compile_program(statements), max_steps=MAX_STEPS)
        else:
            output = engine.interpret(statements, max_steps=MAX_STEPS)
        status = "ok"
        error_type = None
        error = None
    except IaError as exception:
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
        for name in ("result", "total", "i")
    }
    return status, list(output), error_type, error, state


def random_source(rng):
    return "".join(rng.choice(FRAGMENTS) for _ in range(rng.randrange(0, 24)))


def random_expression(rng, depth=0):
    if depth >= 3 or rng.random() < 0.35:
        return rng.choice(
            (
                "0", "1", "2", "3", "5", "-1", "1.5", "true", "false",
                "none", '"a"', '"b"', "[1, 2]", "(1, 2)",
            )
        )
    if rng.random() < 0.12:
        return f"not ({random_expression(rng, depth + 1)})"
    operator = rng.choice(("+", "-", "*", "/", "%", "==", "!=", "<", ">", "and", "or"))
    left = random_expression(rng, depth + 1)
    right = random_expression(rng, depth + 1)
    return f"({left} {operator} {right})"


def random_program(rng):
    kind = rng.randrange(6)
    if kind == 0:
        return f"let result = {random_expression(rng)}; print result;"
    if kind == 1:
        limit = rng.randrange(0, 9)
        return (
            f"let total = 0; for (let i = 0; i < {limit}; i = i + 1) "
            "{ total = total + i; } let result = total; print result;"
        )
    if kind == 2:
        limit = rng.randrange(0, 9)
        return (
            f"let i = 0; let total = 0; while (i < {limit}) "
            "{ total = total + i; i = i + 1; } let result = total; print result;"
        )
    if kind == 3:
        left = rng.randrange(-5, 6)
        right = rng.randrange(-5, 6)
        return (
            f"fn add(a, b) {{ return a + b; }} let result = add({left}, {right}); "
            "print result;"
        )
    if kind == 4:
        values = ", ".join(str(rng.randrange(-5, 6)) for _ in range(rng.randrange(0, 6)))
        return f"let values = [{values}]; let result = sum(values); print result;"
    return (
        'let result = "ok"; try { throw "fuzz"; } catch (error) '
        "{ result = error; } print result;"
    )


def random_native_code(rng, valid_programs):
    if rng.random() < 0.5:
        return bytes(rng.randrange(256) for _ in range(rng.randrange(0, 128)))
    code = bytearray(rng.choice(valid_programs))
    for _ in range(rng.randrange(1, 5)):
        action = rng.randrange(4)
        if action == 0 and code:
            code[rng.randrange(len(code))] = rng.randrange(256)
        elif action == 1 and code:
            del code[rng.randrange(len(code)):]
        elif action == 2:
            code.extend(rng.randrange(256) for _ in range(rng.randrange(1, 8)))
        elif code:
            code[rng.randrange(len(code))] ^= 0xFF
    return bytes(code)


class FuzzLexerParserTests(unittest.TestCase):
    def test_random_sources_only_raise_syntax_errors(self):
        rng = random.Random(0x1A2026)
        sources = [random_source(rng) for _ in range(200 * SCALE)]
        sources.extend(("9" * 5000, "²", '"unterminated', "(" * 250 + "1" + ")" * 250))
        for index, source in enumerate(sources):
            with self.subTest(index=index, source=source):
                try:
                    tokens = Lexer(source).tokenize()
                    self.assertEqual(tokens[-1].type, "EOF")
                    Parser(tokens).parse()
                except IaSyntaxError:
                    pass


class FuzzEngineTests(unittest.TestCase):
    def test_generated_programs_match_between_engines(self):
        rng = random.Random(0x2A2026)
        for index in range(40 * SCALE):
            source = random_program(rng)
            with self.subTest(index=index, source=source):
                self.assertEqual(engine_outcome(source), engine_outcome(source, vm=True))

    def test_execution_budget_matches_between_engines(self):
        source = "while (true) { }"
        self.assertEqual(engine_outcome(source), engine_outcome(source, vm=True))


class FuzzNativeValidatorTests(unittest.TestCase):
    def test_random_and_mutated_programs_are_safe(self):
        rng = random.Random(0x3A2026)
        valid_programs = [
            generate_program([]),
            generate_program(["hello"], exit_code=7),
            generate_program(["un", "deux"], exit_code=255),
        ]
        for index in range(300 * SCALE):
            code = random_native_code(rng, valid_programs)
            with self.subTest(index=index, code=code.hex()):
                try:
                    validated = validate_program(code)
                except ProgramValidationError:
                    continue
                self.assertEqual(validate_program(validated.code), validated)

    def test_generated_messages_round_trip(self):
        rng = random.Random(0x4A2026)
        alphabet = "abc XYZ09_-é\n\t"
        for index in range(40 * SCALE):
            messages = [
                "".join(rng.choice(alphabet) for _ in range(rng.randrange(1, 12)))
                for _ in range(rng.randrange(1, 4))
            ]
            with self.subTest(index=index, messages=messages):
                validated = validate_program(
                    generate_program(messages, exit_code=rng.randrange(256))
                )
                self.assertEqual([write.message for write in validated.writes], messages)


if __name__ == "__main__":
    unittest.main()
