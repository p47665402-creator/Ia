from __future__ import annotations

import math
import multiprocessing
import re
import sys
from typing import Any

try:
    import resource
except ImportError:
    resource = None


MAX_REGEX_PATTERN_LENGTH = 1024
MAX_REGEX_TEXT_LENGTH = 65536
MAX_REGEX_REPLACEMENT_LENGTH = 1024
MAX_REGEX_OUTPUT_LENGTH = 65536
MAX_REGEX_SPLIT_ITEMS = 4096
REGEX_TIMEOUT_SECONDS = 1.0
_MAX_WORKER_ADDRESS_SPACE = 256 * 1024 * 1024
_WORKER_CPU_SECONDS = 5


class RegexExecutionError(Exception):
    pass


class RegexTimeoutError(RegexExecutionError):
    pass


class RegexResultTooLargeError(RegexExecutionError):
    pass


def _limit_worker_resources() -> None:
    if resource is None:
        return
    limits = (
        ("RLIMIT_CPU", (_WORKER_CPU_SECONDS, _WORKER_CPU_SECONDS)),
        (
            "RLIMIT_AS",
            (_MAX_WORKER_ADDRESS_SPACE, _MAX_WORKER_ADDRESS_SPACE),
        ),
        ("RLIMIT_CORE", (0, 0)),
    )
    for name, value in limits:
        limit = getattr(resource, name, None)
        if limit is not None:
            resource.setrlimit(limit, value)


def _result_size(operation: str, result: Any) -> int:
    if operation == "replace":
        return len(result)
    if operation == "split":
        if len(result) > MAX_REGEX_SPLIT_ITEMS:
            raise RegexResultTooLargeError("Too many regex split items")
        return len(result) + sum(len(item) for item in result)
    return 0


def _check_result_size(operation: str, result: Any) -> None:
    if _result_size(operation, result) > MAX_REGEX_OUTPUT_LENGTH:
        raise RegexResultTooLargeError("Regex result too large")


def _worker(
    connection: Any,
    operation: str,
    pattern: str,
    text: str,
    replacement: str | None,
) -> None:
    try:
        _limit_worker_resources()
        regex = re.compile(pattern)
        if operation == "match":
            result: Any = regex.match(text) is not None
        elif operation == "search":
            match = regex.search(text)
            result = match.group(0) if match is not None else None
        elif operation == "replace":
            if replacement is None:
                raise ValueError("Replacement missing")
            if len(text) * len(replacement) > MAX_REGEX_OUTPUT_LENGTH:
                raise RegexResultTooLargeError("Regex result too large")
            result = regex.sub(replacement, text)
        elif operation == "split":
            result = regex.split(text)
        else:
            raise ValueError("Unknown regex operation")
        _check_result_size(operation, result)
        connection.send(("ok", result))
    except RegexResultTooLargeError as error:
        try:
            connection.send(("large", str(error)))
        except Exception:
            pass
    except Exception as error:
        try:
            connection.send(("error", str(error)))
        except Exception:
            pass
    finally:
        connection.close()


def execute_regex(
    operation: str,
    pattern: str,
    text: str,
    replacement: str | None = None,
    timeout: float = REGEX_TIMEOUT_SECONDS,
) -> Any:
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Regex timeout must be positive and finite")
    methods = multiprocessing.get_all_start_methods()
    main_path = getattr(sys.modules.get("__main__"), "__file__", "")
    use_spawn = "spawn" in methods and (
        (main_path and not main_path.startswith("<")) or "fork" not in methods
    )
    if use_spawn:
        context = multiprocessing.get_context("spawn")
    else:
        context = multiprocessing.get_context("fork")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=_worker,
        args=(sender, operation, pattern, text, replacement),
    )
    try:
        process.start()
        sender.close()
        if not receiver.poll(timeout):
            if process.is_alive():
                process.kill()
            process.join()
            raise RegexTimeoutError("Regex execution timed out")
        try:
            status, payload = receiver.recv()
        except (EOFError, ValueError) as error:
            raise RegexTimeoutError("Regex worker stopped unexpectedly") from error
        process.join()
        if status == "large":
            raise RegexResultTooLargeError(payload)
        if status == "error":
            raise RegexExecutionError(payload)
        if status != "ok":
            raise RegexExecutionError("Invalid regex worker response")
        _check_result_size(operation, payload)
        return payload
    finally:
        receiver.close()
        sender.close()
        if process.pid is not None and process.is_alive():
            process.kill()
            process.join()
