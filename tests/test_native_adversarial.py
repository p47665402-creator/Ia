import unittest

from ia_native.errors import ProgramGenerationError, ProgramValidationError, RunnerError
from ia_native.generator import generate_program
from ia_native.runner import run_validated
from ia_native.validator import validate_program


class NativeAdversarialTests(unittest.TestCase):
    def test_truncated_programs_are_rejected(self):
        code = generate_program(["abc"])
        for end in (0, 1, 4, 5, 6, 10, len(code) - 1):
            with self.subTest(end=end):
                with self.assertRaises(ProgramValidationError):
                    validate_program(code[:end])

    def test_invalid_exit_code_is_rejected(self):
        code = bytearray(generate_program([]))
        code[6:10] = (256).to_bytes(4, "little")
        with self.assertRaises(ProgramValidationError):
            validate_program(bytes(code))

    def test_unordered_write_target_is_rejected(self):
        code = bytearray(generate_program(["a", "b"]))
        lea_positions = []
        start = 0
        while True:
            position = code.find(b"\x48\x8d\x35", start)
            if position < 0:
                break
            lea_positions.append(position)
            start = position + 1
        self.assertEqual(len(lea_positions), 2)
        second = lea_positions[1]
        code[second + 3:second + 7] = (0).to_bytes(4, "little", signed=True)
        with self.assertRaises(ProgramValidationError):
            validate_program(bytes(code))

    def test_nonpositive_runner_timeout_is_rejected(self):
        with self.assertRaises(RunnerError):
            run_validated(validate_program(generate_program([])), timeout=0)

    def test_generator_enforces_message_limits(self):
        with self.assertRaises(ProgramGenerationError):
            generate_program(["x" * 2049])
        with self.assertRaises(ProgramGenerationError):
            generate_program(["x" * 2048] * 5)


if __name__ == "__main__":
    unittest.main()
