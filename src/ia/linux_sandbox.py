from __future__ import annotations

import ctypes
import json
import os
import platform
import subprocess
import sys
import sysconfig
from pathlib import Path


class SandboxSetupError(RuntimeError):
    pass


_CLONE_NEWNS = 0x00020000
_CLONE_NEWUSER = 0x10000000
_CLONE_NEWNET = 0x40000000
_MS_REC = 0x4000
_MS_PRIVATE = 0x40000
_PR_SET_NO_NEW_PRIVS = 38
_LINUX_CAPABILITY_VERSION_3 = 0x20080522
_LANDLOCK_CREATE_RULESET_VERSION = 1
_LANDLOCK_RULE_PATH_BENEATH = 1

_FS_EXECUTE = 1 << 0
_FS_WRITE_FILE = 1 << 1
_FS_READ_FILE = 1 << 2
_FS_READ_DIR = 1 << 3
_FS_REMOVE_DIR = 1 << 4
_FS_REMOVE_FILE = 1 << 5
_FS_MAKE_CHAR = 1 << 6
_FS_MAKE_DIR = 1 << 7
_FS_MAKE_REG = 1 << 8
_FS_MAKE_SOCK = 1 << 9
_FS_MAKE_FIFO = 1 << 10
_FS_MAKE_BLOCK = 1 << 11
_FS_MAKE_SYM = 1 << 12
_FS_REFER = 1 << 13
_FS_TRUNCATE = 1 << 14
_FS_IOCTL_DEV = 1 << 15
_FS_BASE = (
    _FS_EXECUTE
    | _FS_WRITE_FILE
    | _FS_READ_FILE
    | _FS_READ_DIR
    | _FS_REMOVE_DIR
    | _FS_REMOVE_FILE
    | _FS_MAKE_CHAR
    | _FS_MAKE_DIR
    | _FS_MAKE_REG
    | _FS_MAKE_SOCK
    | _FS_MAKE_FIFO
    | _FS_MAKE_BLOCK
    | _FS_MAKE_SYM
)
_FS_READ = _FS_READ_FILE | _FS_READ_DIR
_FS_READ_EXEC = _FS_READ | _FS_EXECUTE

_SYSCALL_NUMBERS = {
    "x86_64": (444, 445, 446),
    "amd64": (444, 445, 446),
    "aarch64": (444, 445, 446),
    "arm64": (444, 445, 446),
    "armv7l": (444, 445, 446),
    "armhf": (444, 445, 446),
}

_libc = None


class _RulesetAttr(ctypes.Structure):
    _fields_ = [("handled_access_fs", ctypes.c_uint64)]


class _PathAttr(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("allowed_access", ctypes.c_uint64),
        ("parent_fd", ctypes.c_int32),
    ]


class _CapHeader(ctypes.Structure):
    _fields_ = [
        ("version", ctypes.c_uint32),
        ("pid", ctypes.c_int),
    ]


class _CapData(ctypes.Structure):
    _fields_ = [
        ("effective", ctypes.c_uint32),
        ("permitted", ctypes.c_uint32),
        ("inheritable", ctypes.c_uint32),
    ]


def _load_libc():
    global _libc
    if _libc is not None:
        return _libc
    if not sys.platform.startswith("linux"):
        raise SandboxSetupError("Le backend Linux sandbox n’est pas disponible")
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        libc.syscall.restype = ctypes.c_long
        libc.unshare.argtypes = [ctypes.c_int]
        libc.unshare.restype = ctypes.c_int
        libc.mount.argtypes = [
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_ulong,
            ctypes.c_void_p,
        ]
        libc.mount.restype = ctypes.c_int
        libc.prctl.argtypes = [
            ctypes.c_int,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_ulong,
        ]
        libc.prctl.restype = ctypes.c_int
        libc.capset.argtypes = [
            ctypes.POINTER(_CapHeader),
            ctypes.POINTER(_CapData),
        ]
        libc.capset.restype = ctypes.c_int
    except (AttributeError, OSError) as error:
        raise SandboxSetupError(
            f"Fonctions Linux indisponibles : {error}"
        ) from error
    _libc = libc
    return libc


def _syscall_numbers() -> tuple[int, int, int]:
    architecture = platform.machine().lower()
    try:
        return _SYSCALL_NUMBERS[architecture]
    except KeyError as error:
        raise SandboxSetupError(
            f"Architecture Linux non prise en charge : {architecture}"
        ) from error


def _check(result: int, operation: str) -> int:
    if result < 0:
        error = ctypes.get_errno()
        raise SandboxSetupError(f"{operation}: {os.strerror(error)}")
    return result


def _landlock_abi() -> int:
    create_ruleset, _, _ = _syscall_numbers()
    result = _load_libc().syscall(
        create_ruleset, None, 0, _LANDLOCK_CREATE_RULESET_VERSION
    )
    if result < 0:
        error = ctypes.get_errno()
        raise SandboxSetupError(
            f"Landlock indisponible : {os.strerror(error)}"
        )
    return int(result)


def _handled_access(abi: int) -> int:
    handled = _FS_BASE
    if abi >= 2:
        handled |= _FS_REFER
    if abi >= 3:
        handled |= _FS_TRUNCATE
    if abi >= 5:
        handled |= _FS_IOCTL_DEV
    return handled


def _build_rules(source: str, sandbox_root: str, handled: int) -> list[list[object]]:
    rules: dict[str, int] = {}

    def add(path, access: int, required: bool = False) -> None:
        if path is None:
            return
        resolved = str(Path(path).resolve())
        if not required and not Path(resolved).exists():
            return
        rules[resolved] = rules.get(resolved, 0) | access

    add(sys.executable, _FS_READ_FILE | _FS_EXECUTE, required=True)
    add(Path(sys.prefix) / "pyvenv.cfg", _FS_READ_FILE)
    add(Path(sys.base_prefix) / "pyvenv.cfg", _FS_READ_FILE)
    for key in ("stdlib", "platstdlib", "purelib", "platlib"):
        add(sysconfig.get_path(key), _FS_READ_EXEC)
    add(sysconfig.get_config_var("LIBDIR"), _FS_READ_EXEC)
    for key in ("LIBPL", "INCLUDEPY", "CONFINCLUDEPY"):
        add(sysconfig.get_config_var(key), _FS_READ)
    for directory in ("/lib", "/lib64", "/usr/lib", "/usr/lib64"):
        add(directory, _FS_READ_EXEC)
    multiarch = sysconfig.get_config_var("MULTIARCH")
    if multiarch:
        add(f"/lib/{multiarch}", _FS_READ_EXEC)
        add(f"/usr/lib/{multiarch}", _FS_READ_EXEC)
    for filename in (
        "/etc/ld.so.cache",
        "/etc/ld.so.conf",
        "/etc/localtime",
        "/etc/timezone",
        "/dev/urandom",
    ):
        add(filename, _FS_READ_FILE)
    add("/etc/ld.so.conf.d", _FS_READ)
    add("/dev/null", _FS_READ_FILE | _FS_WRITE_FILE)
    for entry in os.environ.get("PYTHONPATH", "").split(os.pathsep):
        if entry:
            add(entry, _FS_READ)
    add(Path(__file__).resolve().parent.parent, _FS_READ)
    source_path = Path(source).resolve()
    add(source_path, _FS_READ_FILE, required=True)
    add(source_path.parent, _FS_READ_DIR)
    add(sandbox_root, handled, required=True)
    return [[path, access] for path, access in sorted(rules.items())]


def is_available() -> bool:
    if not sys.platform.startswith("linux"):
        return False
    try:
        _syscall_numbers()
        _load_libc()
        _landlock_abi()
    except SandboxSetupError:
        return False
    probe = (
        "import sys\n"
        "if sys.path and sys.path[0] == '': del sys.path[0]\n"
        "import json, os, tempfile\n"
        "from pathlib import Path\n"
        "from ia import linux_sandbox\n"
        "with tempfile.TemporaryDirectory() as root:\n"
        "    source = Path(root, 'source.ia')\n"
        "    source.write_text('print \\\"ok\\\";')\n"
        "    environment = linux_sandbox.environment_for(str(source), root)\n"
        "    rules = json.loads(environment['IA_LINUX_SANDBOX_RULES'])\n"
        "    handled = int(environment['IA_LINUX_SANDBOX_HANDLED'])\n"
        "    linux_sandbox.apply(rules, handled)\n"
        "    os._exit(0)\n"
    )
    environment = os.environ.copy()
    package_root = str(Path(__file__).resolve().parent.parent)
    existing_path = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = package_root + (
        os.pathsep + existing_path if existing_path else ""
    )
    try:
        result = subprocess.run(
            [sys.executable, "-c", probe],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            env=environment,
            timeout=5,
            check=False,
        )
    except OSError:
        return False
    except subprocess.TimeoutExpired as error:
        raise SandboxSetupError("La sonde du backend Linux a expiré") from error
    if result.returncode == 0:
        return True
    details = result.stderr.strip()
    unavailable_messages = (
        "Operation not permitted",
        "Permission denied",
        "Landlock indisponible",
        "Architecture Linux non prise en charge",
        "Fonctions Linux indisponibles",
    )
    if any(message in details for message in unavailable_messages):
        return False
    raise SandboxSetupError(f"Échec de la sonde du backend Linux : {details}")


def environment_for(source_path: str, sandbox_root: str) -> dict[str, str]:
    if not sys.platform.startswith("linux"):
        raise SandboxSetupError("Le backend Linux sandbox n’est pas disponible")
    _syscall_numbers()
    _load_libc()
    abi = _landlock_abi()
    handled = _handled_access(abi)
    source = str(Path(source_path).resolve())
    root = str(Path(sandbox_root).resolve())
    return {
        "IA_LINUX_SANDBOX": "1",
        "IA_LINUX_SANDBOX_RULES": json.dumps(
            _build_rules(source, root, handled)
        ),
        "IA_LINUX_SANDBOX_HANDLED": str(handled),
        "IA_SANDBOX_ROOT": root,
        "IA_SANDBOX_SOURCE": source,
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def _drop_capabilities(libc) -> None:
    header = _CapHeader(_LINUX_CAPABILITY_VERSION_3, 0)
    data = (_CapData * 2)()
    _check(
        libc.capset(ctypes.byref(header), data),
        "drop capabilities",
    )


def apply(
    rules: list[list[object]] | None = None,
    handled: int | None = None,
) -> None:
    if rules is None or handled is None:
        if os.environ.get("IA_LINUX_SANDBOX") != "1":
            return
        rules = json.loads(os.environ["IA_LINUX_SANDBOX_RULES"])
        handled = int(os.environ["IA_LINUX_SANDBOX_HANDLED"])
    libc = _load_libc()
    create_ruleset, add_rule, restrict_self = _syscall_numbers()
    _check(
        libc.unshare(_CLONE_NEWUSER | _CLONE_NEWNS | _CLONE_NEWNET),
        "unshare user/mount/net",
    )
    _check(
        libc.mount(None, b"/", None, _MS_REC | _MS_PRIVATE, None),
        "mount private",
    )
    _drop_capabilities(libc)
    _check(
        libc.prctl(_PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0),
        "no_new_privs",
    )
    attributes = _RulesetAttr(handled)
    ruleset_fd = _check(
        libc.syscall(
            create_ruleset,
            ctypes.byref(attributes),
            ctypes.sizeof(attributes),
            0,
        ),
        "landlock create_ruleset",
    )
    try:
        for path, access in rules:
            path = os.path.realpath(path)
            try:
                path_fd = os.open(path, os.O_PATH)
            except OSError as error:
                raise SandboxSetupError(
                    f"Chemin sandbox inaccessible : {path}: {error}"
                ) from error
            try:
                rule = _PathAttr(access, path_fd)
                _check(
                    libc.syscall(
                        add_rule,
                        ruleset_fd,
                        _LANDLOCK_RULE_PATH_BENEATH,
                        ctypes.byref(rule),
                        0,
                    ),
                    f"landlock add_rule {path}",
                )
            finally:
                os.close(path_fd)
        _check(libc.syscall(restrict_self, ruleset_fd, 0), "landlock restrict_self")
    finally:
        os.close(ruleset_fd)
