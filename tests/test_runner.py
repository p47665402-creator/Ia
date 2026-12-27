import unittest
from unittest import mock

from ia_native.api import execute_generated_code
from ia_native.errors import ProgramValidationError, RunnerError
from ia_native.generator import generate_program
from ia_native.runner import is_native_supported, run_validated
from ia_native.validator import ValidatedProgram, validate_program


@unittest.skipUnless(is_native_supported(), "nécessite Linux x86-64")
class RunnerTests(unittest.TestCase):
    def test_executes_validated_hello_program(self):
        result = execute_generated_code(
            generate_program(["Bonjour depuis x86-64\n"]), timeout=5
        )
        self.assertEqual(result.output, "Bonjour depuis x86-64\n")
        self.assertEqual(result.exit_code, 0)
        self.assertFalse(result.timed_out)

    def test_executes_multiple_writes(self):
        result = execute_generated_code(
            generate_program(["un", "deux"]), timeout=5
        )
        self.assertEqual(result.output, "undeux")
        self.assertEqual(result.exit_code, 0)

    def test_propagates_requested_exit_code(self):
        result = execute_generated_code(generate_program([], exit_code=7), timeout=5)
        self.assertEqual(result.output, "")
        self.assertEqual(result.exit_code, 7)

    def test_invalid_code_is_rejected_before_execution(self):
        code = bytearray(generate_program(["ne doit pas s’afficher"]))
        code[0] = 0x90
        with self.assertRaises(ProgramValidationError):
            execute_generated_code(bytes(code))

    def test_forged_validation_object_is_revalidated(self):
        forged = ValidatedProgram(b"\x90", (), 0, 0)
        with self.assertRaises(ProgramValidationError):
            run_validated(forged)


class NativePortabilityTests(unittest.TestCase):
    def test_native_support_accepts_x86_64_aliases(self):
        with mock.patch("ia_native.runner.platform.system", return_value="Linux"), mock.patch(
            "ia_native.runner.platform.machine", return_value="x86-64"
        ):
            self.assertTrue(is_native_supported())

    def test_unsupported_platform_has_a_controlled_error(self):
        program = validate_program(generate_program([]))
        with mock.patch("ia_native.runner.platform.system", return_value="Darwin"):
            with self.assertRaises(RunnerError):
                run_validated(program)

    def test_nonpositive_timeout_is_checked_before_platform(self):
        program = validate_program(generate_program([]))
        with mock.patch("ia_native.runner.platform.system", return_value="Darwin"):
            with self.assertRaisesRegex(RunnerError, "délai"):
                run_validated(program, timeout=0)


if __name__ == "__main__":
    unittest.main()
