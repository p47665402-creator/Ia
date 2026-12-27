import ctypes
import math
import multiprocessing
import os
import platform
import tempfile
from dataclasses import dataclass

try:
    import resource
except ImportError:
    resource = None

from .errors import RunnerError
from .isa import EXIT_GROUP_SYSCALL, EXIT_SYSCALL, MAX_OUTPUT_BYTES, WRITE_SYSCALL
from .validator import ValidatedProgram, validate_program


@dataclass(frozen=True)
class RunResult:
    output: str
    exit_code: int | None
    timed_out: bool = False


class _SockFilter(ctypes.Structure):
    _fields_ = [
        ("code", ctypes.c_ushort),
        ("jt", ctypes.c_ubyte),
        ("jf", ctypes.c_ubyte),
        ("k", ctypes.c_uint32),
    ]


class _SockFprog(ctypes.Structure):
    _fields_ = [
        ("len", ctypes.c_ushort),
        ("filter", ctypes.POINTER(_SockFilter)),
    ]


_BPF_LD = 0x00
_BPF_W = 0x00
_BPF_ABS = 0x20
_BPF_JMP = 0x05
_BPF_JEQ = 0x10
_BPF_K = 0x00
_BPF_RET = 0x06
_AUDIT_ARCH_X86_64 = 0xC000003E
_SECCOMP_RET_KILL_PROCESS = 0x80000000
_SECCOMP_RET_ALLOW = 0x7FFF0000
_PR_SET_NO_NEW_PRIVS = 38
_PR_SET_SECCOMP = 22
_SECCOMP_MODE_FILTER = 2
_PROT_READ = 0x1
_PROT_WRITE = 0x2
_PROT_EXEC = 0x4
_MAP_PRIVATE = 0x02
_MAP_ANONYMOUS = 0x20
_MAP_FAILED = ctypes.c_void_p(-1).value
_MAX_OUTPUT_BYTES = MAX_OUTPUT_BYTES


def _child_entry(code: bytes, output_fd: int) -> None:
    try:
        if output_fd != 1:
            os.dup2(output_fd, 1)
        if output_fd != 2:
            os.dup2(output_fd, 2)
        if output_fd > 2:
            os.close(output_fd)
        _limit_resources()
        _execute_code(code)
    except BaseException:
        os._exit(127)
    os._exit(127)


def _limit_resources() -> None:
    if resource is None:
        raise RunnerError("Les limites de ressources natives sont indisponibles")
    resource.setrlimit(resource.RLIMIT_CPU, (1, 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (_MAX_OUTPUT_BYTES, _MAX_OUTPUT_BYTES))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _execute_code(code: bytes) -> None:
    libc = _load_libc()
    size = len(code)
    address = libc.mmap(
        None,
        size,
        _PROT_READ | _PROT_WRITE | _PROT_EXEC,
        _MAP_PRIVATE | _MAP_ANONYMOUS,
        -1,
        0,
    )
    if not address or address == _MAP_FAILED:
        error = ctypes.get_errno()
        raise RunnerError(f"mmap a échoué : {os.strerror(error)}")
    ctypes.memmove(address, code, size)
    if libc.mprotect(address, size, _PROT_READ | _PROT_EXEC) != 0:
        error = ctypes.get_errno()
        raise RunnerError(f"mprotect a échoué : {os.strerror(error)}")
    _install_seccomp(libc)
    ctypes.CFUNCTYPE(None)(address)()


def _load_libc() -> ctypes.CDLL:
    libc = ctypes.CDLL(None, use_errno=True)
    libc.mmap.argtypes = [
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_long,
    ]
    libc.mmap.restype = ctypes.c_void_p
    libc.mprotect.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
    libc.mprotect.restype = ctypes.c_int
    libc.prctl.argtypes = [
        ctypes.c_int,
        ctypes.c_ulong,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
    ]
    libc.prctl.restype = ctypes.c_int
    return libc


def _install_seccomp(libc: ctypes.CDLL) -> None:
    if libc.prctl(_PR_SET_NO_NEW_PRIVS, 1, None, 0, 0) != 0:
        error = ctypes.get_errno()
        raise RunnerError(f"PR_SET_NO_NEW_PRIVS a échoué : {os.strerror(error)}")
    filters = _build_seccomp_filters()
    filter_array = (_SockFilter * len(filters))(*filters)
    program = _SockFprog(len(filter_array), filter_array)
    filter_pointer = ctypes.cast(ctypes.byref(program), ctypes.c_void_p)
    if libc.prctl(
        _PR_SET_SECCOMP, _SECCOMP_MODE_FILTER, filter_pointer, 0, 0
    ) != 0:
        error = ctypes.get_errno()
        raise RunnerError(f"PR_SET_SECCOMP a échoué : {os.strerror(error)}")


def _build_seccomp_filters() -> list[_SockFilter]:
    filters = [
        _statement(_BPF_LD | _BPF_W | _BPF_ABS, 4),
        _jump(_BPF_JMP | _BPF_JEQ | _BPF_K, _AUDIT_ARCH_X86_64, 1, 0),
        _statement(_BPF_RET | _BPF_K, _SECCOMP_RET_KILL_PROCESS),
        _statement(_BPF_LD | _BPF_W | _BPF_ABS, 0),
    ]
    for syscall in (WRITE_SYSCALL, EXIT_SYSCALL, EXIT_GROUP_SYSCALL):
        filters.extend(
            [
                _jump(_BPF_JMP | _BPF_JEQ | _BPF_K, syscall, 0, 1),
                _statement(_BPF_RET | _BPF_K, _SECCOMP_RET_ALLOW),
            ]
        )
    filters.append(_statement(_BPF_RET | _BPF_K, _SECCOMP_RET_KILL_PROCESS))
    return filters


def _statement(code: int, value: int) -> _SockFilter:
    return _SockFilter(code, 0, 0, value)


def _jump(code: int, value: int, jt: int, jf: int) -> _SockFilter:
    return _SockFilter(code, jt, jf, value)


def is_native_supported() -> bool:
    return platform.system() == "Linux" and platform.machine().lower() in {
        "x86_64",
        "amd64",
        "x86-64",
    }


def run_validated(program: ValidatedProgram, timeout: float = 2.0) -> RunResult:
    if not math.isfinite(timeout) or timeout <= 0:
        raise RunnerError("Le délai d’exécution doit être strictement positif et fini")
    if not is_native_supported():
        raise RunnerError("L’exécution native est limitée à Linux x86-64")
    program = validate_program(program.code)

    with tempfile.TemporaryFile() as output_file:
        context = multiprocessing.get_context("fork")
        process = context.Process(
            target=_child_entry,
            args=(program.code, output_file.fileno()),
        )
        try:
            process.start()
            process.join(timeout)
            timed_out = process.is_alive()
            if timed_out:
                process.kill()
                process.join()
            output_file.seek(0)
            raw_output = output_file.read()
        except Exception as error:
            if process.pid is not None and process.is_alive():
                process.kill()
                process.join()
            raise RunnerError(f"Impossible d’exécuter le programme : {error}") from error

        output = raw_output.decode("utf-8", errors="replace")
        if len(raw_output) > _MAX_OUTPUT_BYTES:
            raise RunnerError("La sortie native dépasse la limite autorisée")
        if timed_out:
            return RunResult(output, None, True)
        if process.exitcode != program.exit_code:
            raise RunnerError(
                f"Le processus a retourné le code {process.exitcode}; "
                f"code attendu {program.exit_code}"
            )
        return RunResult(output, process.exitcode)
