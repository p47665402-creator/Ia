import unittest

from ia import Interpreter, Lexer, Parser
from ia.errors import IaRuntimeError


def run(source):
    statements = Parser(Lexer(source).tokenize()).parse()
    return Interpreter().interpret(statements)


class MathModuleTests(unittest.TestCase):
    def test_constants_and_arithmetic_functions(self):
        output = run(
            """
            let math = import "math";
            print math.pi > 3.14;
            print math.e > 2.7;
            print math.tau > 6.28;
            print math.abs(-3);
            print math.sqrt(16);
            print math.pow(2, 10);
            print math.log(8, 2);
            print math.log2(8);
            print math.log10(100);
            print math.exp(0);
            print math.expm1(0);
            print math.log1p(0);
            """
        )
        self.assertEqual(
            output,
            [
                "true",
                "true",
                "true",
                "3",
                "4.0",
                "1024.0",
                "3.0",
                "3.0",
                "2.0",
                "1.0",
                "0.0",
                "0.0",
            ],
        )

    def test_trigonometry_hyperbolic_and_rounding_functions(self):
        output = run(
            """
            let math = import "math";
            print math.sin(0);
            print math.cos(0);
            print math.tan(0);
            print math.asin(0);
            print math.acos(1);
            print math.atan(0);
            print math.atan2(0, 1);
            print math.sinh(0);
            print math.cosh(0);
            print math.tanh(0);
            print math.asinh(0);
            print math.acosh(1);
            print math.atanh(0);
            print math.floor(3.8);
            print math.ceil(3.2);
            print math.trunc(-3.8);
            print math.round(3.6);
            print math.degrees(math.pi) > 179.9;
            print math.radians(180) > 3.14;
            """
        )
        self.assertEqual(
            output,
            [
                "0.0",
                "1.0",
                "0.0",
                "0.0",
                "0.0",
                "0.0",
                "0.0",
                "0.0",
                "1.0",
                "0.0",
                "0.0",
                "0.0",
                "0.0",
                "3",
                "4",
                "-3",
                "4",
                "true",
                "true",
            ],
        )

    def test_integer_predicate_and_distance_functions(self):
        output = run(
            """
            let math = import "math";
            print math.factorial(5);
            print math.gcd(12, 18);
            print math.lcm(4, 6);
            print math.hypot(3, 4);
            print math.hypot(3, 4, 12);
            print math.fmod(5, 2);
            print math.remainder(5, 2);
            print math.copysign(3, -1);
            print math.log(1);
            print math.is_finite(1);
            print math.is_inf(1);
            print math.is_nan(1);
            print math.isfinite(1);
            print math.isinf(1);
            print math.isnan(1);
            """
        )
        self.assertEqual(
            output,
            [
                "120",
                "6",
                "12",
                "5.0",
                "13.0",
                "1.0",
                "1.0",
                "-3.0",
                "0.0",
                "true",
                "false",
                "false",
                "true",
                "false",
                "false",
            ],
        )

    def test_math_errors(self):
        sources = [
            'let math = import "math"; math.sqrt(-1);',
            'let math = import "math"; math.log(0);',
            'let math = import "math"; math.pow(-1, 0.5);',
            'let math = import "math"; math.factorial(-1);',
            'let math = import "math"; math.gcd(1.5, 2);',
            'let math = import "math"; math.sin("x");',
            'let math = import "math"; math.sqrt();',
        ]
        for source in sources:
            with self.subTest(source=source):
                with self.assertRaises(IaRuntimeError):
                    run(source)


if __name__ == "__main__":
    unittest.main()
