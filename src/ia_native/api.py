from .runner import RunResult, run_validated
from .validator import validate_program


def execute_generated_code(code: bytes, timeout: float = 2.0) -> RunResult:
    validated = validate_program(code)
    return run_validated(validated, timeout)
