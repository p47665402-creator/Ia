from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading

try:
    import resource
except ImportError:
    resource = None


DEFAULT_TIMEOUT = 2.0
_MAX_ADDRESS_SPACE = 256 * 1024 * 1024
_MAX_FILE_SIZE = 1024 * 1024
_MAX_OPEN_FILES = 64


def _limit_child_resources() -> None:
    if resource is None:
        return
    resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    resource.setrlimit(resource.RLIMIT_AS, (_MAX_ADDRESS_SPACE, _MAX_ADDRESS_SPACE))
    resource.setrlimit(resource.RLIMIT_FSIZE, (_MAX_FILE_SIZE, _MAX_FILE_SIZE))
    resource.setrlimit(resource.RLIMIT_NOFILE, (_MAX_OPEN_FILES, _MAX_OPEN_FILES))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _forward_stream(stream, target) -> None:
    try:
        for line in stream:
            target.write(line)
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


def run_isolated(command: list[str], timeout: float = DEFAULT_TIMEOUT) -> int:
    if timeout <= 0:
        raise ValueError("Le délai d’exécution doit être strictement positif")
    environment = os.environ.copy()
    environment["PYTHONUNBUFFERED"] = "1"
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
            preexec_fn=_limit_child_resources if os.name == "posix" else None,
            start_new_session=os.name == "posix",
        )
    except OSError as error:
        print(f"ia: impossible de lancer l’isolation : {error}", file=sys.stderr)
        return 1

    stdout_thread = threading.Thread(
        target=_forward_stream, args=(process.stdout, sys.stdout), daemon=True
    )
    stderr_thread = threading.Thread(
        target=_forward_stream, args=(process.stderr, sys.stderr), daemon=True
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
    return return_code if return_code >= 0 else 1
