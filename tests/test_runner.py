import platform
import unittest

from ia_native.api import execute_generated_code
from ia_native.errors import ProgramValidationError
from ia_native.generator import generate_program
from ia_native.runner import run_validated
from ia_native.validator import ValidatedProgram


@unittest.skipUnless(
    platform.system() == "Linux" and platform.machine() == "x86_64",
    "nécessite Linux x86-64",
)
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


if __name__ == "__main__":
    unittest.main()
