from dataclasses import dataclass

from .errors import ProgramValidationError
from .isa import EXIT_SYSCALL, MAX_OUTPUT_BYTES, MAX_PROGRAM_BYTES, STDOUT_FILENO, WRITE_SYSCALL
from .text import is_safe_text


@dataclass(frozen=True)
class Write:
    message: str
    fd: int


@dataclass(frozen=True)
class ValidatedProgram:
    code: bytes
    writes: tuple[Write, ...]
    exit_code: int
    data_offset: int


@dataclass(frozen=True)
class _MemoryReference:
    target: int


def validate_program(code: bytes) -> ValidatedProgram:
    if not isinstance(code, (bytes, bytearray, memoryview)):
        raise ProgramValidationError("Le programme doit être fourni sous forme d’octets")
    code = bytes(code)
    if not code:
        raise ProgramValidationError("Le programme est vide")
    if len(code) > MAX_PROGRAM_BYTES:
        raise ProgramValidationError("Le programme dépasse la taille maximale")

    rax = None
    rdi = None
    rdx = None
    rsi = None
    writes = []
    offset = 0

    while True:
        if offset >= len(code):
            raise ProgramValidationError("Le programme ne se termine pas par un appel exit")

        if code[offset] == 0xB8:
            _require_bytes(code, offset, 5)
            rax = int.from_bytes(code[offset + 1:offset + 5], "little")
            offset += 5
            continue
        if code[offset] == 0xBF:
            _require_bytes(code, offset, 5)
            rdi = int.from_bytes(code[offset + 1:offset + 5], "little")
            offset += 5
            continue
        if code[offset] == 0xBA:
            _require_bytes(code, offset, 5)
            rdx = int.from_bytes(code[offset + 1:offset + 5], "little")
            offset += 5
            continue
        if code[offset:offset + 3] == b"\x48\x8d\x35":
            _require_bytes(code, offset, 7)
            displacement = int.from_bytes(
                code[offset + 3:offset + 7], "little", signed=True
            )
            rsi = _MemoryReference(offset + 7 + displacement)
            offset += 7
            continue
        if code[offset:offset + 2] == b"\x0f\x05":
            if rax == WRITE_SYSCALL:
                if rdi != STDOUT_FILENO:
                    raise ProgramValidationError(
                        f"Seule la sortie standard est autorisée (offset {offset})"
                    )
                if not isinstance(rsi, _MemoryReference) or not isinstance(rdx, int):
                    raise ProgramValidationError(
                        f"Arguments write incomplets (offset {offset})"
                    )
                if rdx <= 0:
                    raise ProgramValidationError(
                        f"La taille d’un write doit être positive (offset {offset})"
                    )
                writes.append((rsi.target, rdx))
                rax = None
                offset += 2
                continue
            if rax == EXIT_SYSCALL:
                if not isinstance(rdi, int) or not 0 <= rdi <= 255:
                    raise ProgramValidationError(
                        f"Code de sortie invalide (offset {offset})"
                    )
                exit_code = rdi
                terminal_end = offset + 2
                _require_bytes(code, terminal_end, 2)
                if code[terminal_end:terminal_end + 2] != b"\x0f\x0b":
                    raise ProgramValidationError(
                        f"Garde UD2 absente après exit (offset {terminal_end})"
                    )
                data_offset = terminal_end + 2
                break
            raise ProgramValidationError(
                f"Appel système non autorisé {rax} (offset {offset})"
            )

        raise ProgramValidationError(
            f"Instruction non autorisée à l’offset {offset}"
        )

    if sum(length for _, length in writes) > MAX_OUTPUT_BYTES:
        raise ProgramValidationError("La sortie totale dépasse la limite autorisée")
    if not writes:
        if data_offset != len(code):
            raise ProgramValidationError("Des données ne sont référencées par aucun write")
        return ValidatedProgram(code, (), exit_code, data_offset)

    expected_target = data_offset
    validated_writes = []
    for target, length in writes:
        if target != expected_target:
            raise ProgramValidationError("Les messages ne sont pas contigus et ordonnés")
        end = target + length
        if end > len(code):
            raise ProgramValidationError("Un write dépasse les données du programme")
        try:
            message = code[target:end].decode("utf-8")
        except UnicodeDecodeError as error:
            raise ProgramValidationError("Un message n’est pas de l’UTF-8 valide") from error
        if not is_safe_text(message):
            raise ProgramValidationError("Un message contient des caractères de contrôle")
        validated_writes.append(Write(message, STDOUT_FILENO))
        expected_target = end

    if expected_target != len(code):
        raise ProgramValidationError("Des données ne sont référencées par aucun write")
    return ValidatedProgram(code, tuple(validated_writes), exit_code, data_offset)


def _require_bytes(code: bytes, offset: int, size: int) -> None:
    if offset + size > len(code):
        raise ProgramValidationError(f"Instruction tronquée à l’offset {offset}")
