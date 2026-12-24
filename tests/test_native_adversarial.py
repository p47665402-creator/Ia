import unittest
from unittest import mock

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

    def test_invalid_runner_timeouts_are_rejected(self):
        for timeout in (0, -1, float("nan"), float("inf")):
            with self.subTest(timeout=timeout):
                with self.assertRaises(RunnerError):
                    run_validated(
                        validate_program(generate_program([])), timeout=timeout
                    )

    def test_validator_enforces_total_output_limit(self):
        with mock.patch("ia_native.generator.MAX_TOTAL_MESSAGE_BYTES", 65536):
            code = generate_program(["x" * 2048] * 5)
        with self.assertRaises(ProgramValidationError):
            validate_program(code)

    def test_validator_accepts_exact_output_limit(self):
        validated = validate_program(generate_program(["x" * 2048] * 4))
        self.assertEqual(
            sum(len(write.message.encode("utf-8")) for write in validated.writes),
            8192,
        )

    def test_generator_enforces_message_limits(self):
        with self.assertRaises(ProgramGenerationError):
            generate_program(["x" * 2049])
        with self.assertRaises(ProgramGenerationError):
            generate_program(["x" * 2048] * 5)


if __name__ == "__main__":
    unittest.main()
