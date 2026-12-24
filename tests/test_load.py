import os
import unittest

from ia import Interpreter, Lexer, Parser, VM
from ia.compiler import compile_program


def load_scale() -> int:
    raw = os.environ.get("IA_LOAD_SCALE", "1")
    try:
        value = int(raw)
    except ValueError as error:
        raise ValueError("IA_LOAD_SCALE doit être un entier") from error
    if value <= 0:
        raise ValueError("IA_LOAD_SCALE doit être strictement positif")
    return min(value, 4)


SCALE = load_scale()


def run(source, vm=False):
    statements = Parser(Lexer(source).tokenize()).parse()
    if vm:
        return VM().run(compile_program(statements))
    return Interpreter().interpret(statements)


class LoadTests(unittest.TestCase):
    def assert_both_engines(self, source, expected):
        self.assertEqual(run(source), expected)
        self.assertEqual(run(source, vm=True), expected)

    def test_large_collection_pipeline(self):
        size = 1000 * SCALE
        source = f"""
let values = range({size});
let mapped = map(fn (x) {{ return x * 2; }}, values);
let filtered = filter(fn (x) {{ return x % 4 == 0; }}, mapped);
let total = reduce(fn (a, b) {{ return a + b; }}, filtered, 0);
print len(filtered);
print total;
"""
        expected_values = [value * 2 for value in range(size) if value * 2 % 4 == 0]
        self.assert_both_engines(
            source, [str(len(expected_values)), str(sum(expected_values))]
        )

    def test_generator_load(self):
        size = 500 * SCALE
        source = f"""
fn values() {{
  for (let i in range({size})) {{
    yield i;
  }}
}}
let total = 0;
for (let value in values()) {{
  total = total + value;
}}
print total;
"""
        self.assert_both_engines(source, [str(sum(range(size)))])

    def test_repeated_regex_load(self):
        count = 20 * SCALE
        source = f"""
let regex = import "regex";
let total = 0;
let found = none;
for (let i = 0; i < {count}; i = i + 1) {{
  found = regex.search("[0-9]+", "abc123");
  if (found == "123") {{
    total = total + 1;
  }}
}}
print total;
"""
        self.assert_both_engines(source, [str(count)])


if __name__ == "__main__":
    unittest.main()
