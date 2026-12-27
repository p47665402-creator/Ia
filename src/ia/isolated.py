from __future__ import annotations

import json
import math
import os
import signal
import subprocess
import sys
import threading

try:
    import resource
except ImportError:
    resource = None

if sys.platform.startswith("linux"):
    from . import linux_sandbox as linux_backend
else:
    linux_backend = None


DEFAULT_TIMEOUT = 2.0
DEFAULT_MAX_OUTPUT_BYTES = 1024 * 1024
_MAX_ADDRESS_SPACE = 256 * 1024 * 1024
_MAX_FILE_SIZE = 1024 * 1024
_MAX_OPEN_FILES = 64
_OUTPUT_CHUNK_CHARACTERS = 8192
_ENVIRONMENT_KEYS = {
    "PATH",
    "PYTHONPATH",
    "PYTHONHOME",
    "LANG",
    "LC_ALL",
    "TZ",
    "HOME",
    "USERPROFILE",
    "SYSTEMROOT",
    "COMSPEC",
    "PATHEXT",
    "SYSTEMDRIVE",
    "TMPDIR",
    "TEMP",
    "TMP",
}


def _child_environment() -> dict[str, str]:
    environment = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in _ENVIRONMENT_KEYS
    }
    environment["PYTHONUNBUFFERED"] = "1"
    return environment


def _limit_child_resources() -> None:
    if resource is None:
        return
    resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    resource.setrlimit(resource.RLIMIT_AS, (_MAX_ADDRESS_SPACE, _MAX_ADDRESS_SPACE))
    resource.setrlimit(resource.RLIMIT_FSIZE, (_MAX_FILE_SIZE, _MAX_FILE_SIZE))
    resource.setrlimit(resource.RLIMIT_NOFILE, (_MAX_OPEN_FILES, _MAX_OPEN_FILES))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _forward_stream(stream, target, process, max_bytes: int, exceeded) -> None:
    total = 0
    try:
        while True:
            chunk = stream.read(_OUTPUT_CHUNK_CHARACTERS)
            if not chunk:
                break
            total += len(chunk.encode("utf-8", errors="replace"))
            if total > max_bytes:
                exceeded.set()
                _kill_process_group(process)
                break
            target.write(chunk)
            target.flush()
    finally:
        stream.close()


def _kill_process_group(process: subprocess.Popen) -> None:
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGKILL)
            return
        except (ProcessLookupError, PermissionError):
            pass
    if process.poll() is None:
        process.kill()


def run_isolated(
    command: list[str],
    timeout: float = DEFAULT_TIMEOUT,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    linux_sandbox: bool = False,
    sandbox_root: str | None = None,
    source_path: str | None = None,
) -> int:
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Le délai d’exécution doit être strictement positif et fini")
    if (
        isinstance(max_output_bytes, bool)
        or not isinstance(max_output_bytes, int)
        or max_output_bytes <= 0
    ):
        raise ValueError("La borne de sortie doit être un entier strictement positif")
    environment = _child_environment()
    child_setup = _limit_child_resources if sys.platform.startswith("linux") else None
    if linux_sandbox:
        if (
            linux_backend is None
            or sandbox_root is None
            or source_path is None
        ):
            print("ia: configuration du sandbox Linux incomplète", file=sys.stderr)
            return 1
        try:
            sandbox_environment = linux_backend.environment_for(
                source_path, sandbox_root
            )
        except (linux_backend.SandboxSetupError, OSError) as error:
            print(f"ia: isolation Linux indisponible : {error}", file=sys.stderr)
            return 1
        environment.update(sandbox_environment)
        sandbox_rules = json.loads(
            sandbox_environment["IA_LINUX_SANDBOX_RULES"]
        )
        sandbox_handled = int(
            sandbox_environment["IA_LINUX_SANDBOX_HANDLED"]
        )

        def child_setup() -> None:
            _limit_child_resources()
            linux_backend.apply(sandbox_rules, sandbox_handled)

    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=environment,
            close_fds=True,
            preexec_fn=child_setup if os.name == "posix" else None,
            start_new_session=os.name == "posix",
        )
    except (OSError, subprocess.SubprocessError) as error:
        print(f"ia: impossible de lancer l’isolation : {error}", file=sys.stderr)
        return 1

    output_exceeded = threading.Event()
    stdout_thread = threading.Thread(
        target=_forward_stream,
        args=(process.stdout, sys.stdout, process, max_output_bytes, output_exceeded),
        daemon=True,
    )
    stderr_thread = threading.Thread(
        target=_forward_stream,
        args=(process.stderr, sys.stderr, process, max_output_bytes, output_exceeded),
        daemon=True,
    )
    stdout_thread.start()
    stderr_thread.start()
    try:
        return_code = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_process_group(process)
        process.wait()
        print("ia: délai d’exécution dépassé", file=sys.stderr)
        return_code = 1
    except OSError as error:
        _kill_process_group(process)
        process.wait()
        print(f"ia: erreur d’isolation : {error}", file=sys.stderr)
        return_code = 1
    stdout_thread.join(timeout=1)
    stderr_thread.join(timeout=1)
    if output_exceeded.is_set():
        print("ia: sortie standard ou erreur trop volumineuse", file=sys.stderr)
        return 1
    if stdout_thread.is_alive() or stderr_thread.is_alive():
        _kill_process_group(process)
        print("ia: flux de sortie non fermés", file=sys.stderr)
        return 1
    return return_code if return_code >= 0 else 1
