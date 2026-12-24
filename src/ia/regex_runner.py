from __future__ import annotations

import multiprocessing
import re
import sys
from typing import Any


MAX_REGEX_PATTERN_LENGTH = 1024
MAX_REGEX_TEXT_LENGTH = 65536
MAX_REGEX_REPLACEMENT_LENGTH = 1024
MAX_REGEX_OUTPUT_LENGTH = 65536
REGEX_TIMEOUT_SECONDS = 1.0


class RegexExecutionError(Exception):
    pass


class RegexTimeoutError(RegexExecutionError):
    pass


def _worker(
    connection: Any,
    operation: str,
    pattern: str,
    text: str,
    replacement: str | None,
) -> None:
    try:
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
                raise ValueError("Regex result too large")
            result = regex.sub(replacement, text)
        elif operation == "split":
            result = regex.split(text)
        else:
            raise ValueError("Unknown regex operation")
        if operation == "replace" and len(result) > MAX_REGEX_OUTPUT_LENGTH:
            raise ValueError("Regex result too large")
        if operation == "split":
            size = len(result) + sum(len(item) for item in result)
            if size > MAX_REGEX_OUTPUT_LENGTH:
                raise ValueError("Regex result too large")
        connection.send(("ok", result))
    except Exception as error:
        try:
            connection.send(("error", str(error)))
        except Exception:
            pass
    finally:
        connection.close()


def _check_result_size(operation: str, result: Any) -> None:
    if operation == "replace" and len(result) > MAX_REGEX_OUTPUT_LENGTH:
        raise RegexExecutionError("Regex result too large")
    if operation == "split":
        size = len(result) + sum(len(item) for item in result)
        if size > MAX_REGEX_OUTPUT_LENGTH:
            raise RegexExecutionError("Regex result too large")


def execute_regex(
    operation: str,
    pattern: str,
    text: str,
    replacement: str | None = None,
    timeout: float = REGEX_TIMEOUT_SECONDS,
) -> Any:
    if timeout <= 0:
        raise ValueError("Regex timeout must be positive")
    methods = multiprocessing.get_all_start_methods()
    main_path = getattr(sys.modules.get("__main__"), "__file__", "")
    use_spawn = "spawn" in methods and (
        (main_path and not main_path.startswith("<")) or "fork" not in methods
    )
    context = multiprocessing.get_context("spawn" if use_spawn else "fork")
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
        except EOFError as error:
            raise RegexExecutionError("Regex worker stopped unexpectedly") from error
        process.join()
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
