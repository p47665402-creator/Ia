import struct
from collections.abc import Sequence

from .errors import ProgramGenerationError
from .isa import EXIT_SYSCALL, MAX_OUTPUT_BYTES, STDOUT_FILENO, WRITE_SYSCALL
from .text import is_safe_text

MAX_MESSAGES = 8
MAX_MESSAGE_BYTES = 2048
MAX_TOTAL_MESSAGE_BYTES = MAX_OUTPUT_BYTES

WRITE_BLOCK_BYTES = 24
EXIT_AND_GUARD_BYTES = 14


def generate_program(messages: Sequence[str] | str, exit_code: int = 0) -> bytes:
    if isinstance(messages, str):
        messages = [messages]
    try:
        messages = list(messages)
    except TypeError as error:
        raise ProgramGenerationError("Les messages doivent être une séquence") from error
    if not isinstance(exit_code, int) or isinstance(exit_code, bool):
        raise ProgramGenerationError("Le code de sortie doit être un entier")
    if not 0 <= exit_code <= 255:
        raise ProgramGenerationError("Le code de sortie doit être compris entre 0 et 255")
    if len(messages) > MAX_MESSAGES:
        raise ProgramGenerationError(f"Au maximum {MAX_MESSAGES} messages sont autorisés")

    encoded_messages = []
    for message in messages:
        if not isinstance(message, str):
            raise ProgramGenerationError("Chaque message doit être une chaîne")
        if not message:
            raise ProgramGenerationError("Les messages ne peuvent pas être vides")
        if not is_safe_text(message):
            raise ProgramGenerationError("Le message contient des caractères de contrôle")
        encoded = message.encode("utf-8")
        if len(encoded) > MAX_MESSAGE_BYTES:
            raise ProgramGenerationError(
                f"Un message ne peut pas dépasser {MAX_MESSAGE_BYTES} octets UTF-8"
            )
        encoded_messages.append(encoded)

    total_message_bytes = sum(len(message) for message in encoded_messages)
    if total_message_bytes > MAX_TOTAL_MESSAGE_BYTES:
        raise ProgramGenerationError("La taille totale des messages est trop grande")

    data_offset = len(encoded_messages) * WRITE_BLOCK_BYTES + EXIT_AND_GUARD_BYTES
    code = bytearray()
    message_offset = data_offset

    for message in encoded_messages:
        code.extend(_mov_eax(WRITE_SYSCALL))
        code.extend(_mov_edi(STDOUT_FILENO))
        lea_offset = len(code)
        code.extend(b"\x48\x8d\x35\x00\x00\x00\x00")
        code.extend(_mov_edx(len(message)))
        code.extend(b"\x0f\x05")
        displacement = message_offset - (lea_offset + 7)
        code[lea_offset + 3:lea_offset + 7] = struct.pack("<i", displacement)
        message_offset += len(message)

    code.extend(_mov_eax(EXIT_SYSCALL))
    code.extend(_mov_edi(exit_code))
    code.extend(b"\x0f\x05")
    code.extend(b"\x0f\x0b")
    code.extend(b"".join(encoded_messages))
    return bytes(code)


def _mov_eax(value: int) -> bytes:
    return b"\xb8" + struct.pack("<I", value)


def _mov_edi(value: int) -> bytes:
    return b"\xbf" + struct.pack("<I", value)


def _mov_edx(value: int) -> bytes:
    return b"\xba" + struct.pack("<I", value)
