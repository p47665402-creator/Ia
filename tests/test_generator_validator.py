import unittest

from ia_native.errors import ProgramGenerationError, ProgramValidationError
from ia_native.generator import generate_program
from ia_native.validator import validate_program


class GeneratorValidatorTests(unittest.TestCase):
    def test_single_message_round_trip(self):
        code = generate_program(["Bonjour\n"])
        validated = validate_program(code)
        self.assertEqual([write.message for write in validated.writes], ["Bonjour\n"])
        self.assertEqual(validated.exit_code, 0)
        self.assertEqual(validated.data_offset, len(code) - len("Bonjour\n".encode()))

    def test_multiple_messages_and_exit_code(self):
        code = generate_program(["un", "deux", "trois"], exit_code=7)
        validated = validate_program(code)
        self.assertEqual(
            [write.message for write in validated.writes], ["un", "deux", "trois"]
        )
        self.assertEqual(validated.exit_code, 7)

    def test_empty_program_is_valid(self):
        validated = validate_program(generate_program([]))
        self.assertEqual(validated.writes, ())
        self.assertEqual(validated.exit_code, 0)

    def test_unknown_instruction_is_rejected(self):
        code = bytearray(generate_program(["x"]))
        code[0] = 0x90
        with self.assertRaises(ProgramValidationError):
            validate_program(bytes(code))

    def test_unsupported_syscall_is_rejected(self):
        code = bytearray(generate_program(["x"]))
        code[1:5] = (39).to_bytes(4, "little")
        with self.assertRaises(ProgramValidationError):
            validate_program(bytes(code))

    def test_stderr_write_is_rejected(self):
        code = bytearray(generate_program(["x"]))
        code[6:10] = (2).to_bytes(4, "little")
        with self.assertRaises(ProgramValidationError):
            validate_program(bytes(code))

    def test_missing_guard_is_rejected(self):
        code = bytearray(generate_program(["x"]))
        guard = code.index(b"\x0f\x0b")
        code[guard:guard + 2] = b"\x90\x90"
        with self.assertRaises(ProgramValidationError):
            validate_program(bytes(code))

    def test_unreferenced_data_is_rejected(self):
        with self.assertRaises(ProgramValidationError):
            validate_program(generate_program(["x"]) + b"extra")

    def test_invalid_utf8_is_rejected(self):
        code = bytearray(generate_program(["x"]))
        code[-1] = 0xFF
        with self.assertRaises(ProgramValidationError):
            validate_program(bytes(code))

    def test_control_character_is_rejected(self):
        code = bytearray(generate_program(["x"]))
        code[-1] = 0x1B
        with self.assertRaises(ProgramValidationError):
            validate_program(bytes(code))

    def test_missing_exit_is_rejected(self):
        with self.assertRaises(ProgramValidationError):
            validate_program(generate_program([])[:10])

    def test_generator_rejects_empty_message(self):
        with self.assertRaises(ProgramGenerationError):
            generate_program([""])

    def test_generator_rejects_control_characters(self):
        with self.assertRaises(ProgramGenerationError):
            generate_program(["\x1b"])

    def test_generator_rejects_invalid_exit_code(self):
        with self.assertRaises(ProgramGenerationError):
            generate_program([], exit_code=256)


if __name__ == "__main__":
    unittest.main()
