from __future__ import annotations

import copy
import json
import math
import re
import subprocess
import threading
from collections import OrderedDict
from typing import Any

from .child_process import python_command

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
REGEX_CACHE_MAX_ENTRIES = 64
_REGEX_CACHE = OrderedDict()
_REGEX_CACHE_LOCK = threading.Lock()
_REGEX_CACHE_MISS = object()
_MAX_WORKER_ADDRESS_SPACE = 256 * 1024 * 1024
_WORKER_CPU_SECONDS = 5


class RegexExecutionError(Exception):
    pass


class RegexTimeoutError(RegexExecutionError):
    pass


class RegexResultTooLargeError(RegexExecutionError):
    pass


def _limit_worker_resources() -> None:
    if resource is None or sys.platform.startswith("darwin"):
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


def _run_operation(
    operation: str,
    pattern: str,
    text: str,
    replacement: str | None,
) -> Any:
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
    return result


def _response(
    operation: str,
    pattern: str,
    text: str,
    replacement: str | None,
) -> tuple[str, Any]:
    try:
        return "ok", _run_operation(operation, pattern, text, replacement)
    except RegexResultTooLargeError as error:
        return "large", str(error)
    except Exception as error:
        return "error", str(error)


def _handle_response(operation: str, status: str, payload: Any) -> Any:
    if status == "large":
        raise RegexResultTooLargeError(payload)
    if status == "error":
        raise RegexExecutionError(payload)
    if status != "ok":
        raise RegexExecutionError("Invalid regex worker response")
    _check_result_size(operation, payload)
    return payload


def _execute_with_subprocess(
    operation: str,
    pattern: str,
    text: str,
    replacement: str | None,
    timeout: float,
) -> Any:
    request = json.dumps(
        {
            "operation": operation,
            "pattern": pattern,
            "text": text,
            "replacement": replacement,
        },
        ensure_ascii=True,
    )
    try:
        process = subprocess.Popen(
            python_command("ia.regex_worker"),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            close_fds=True,
        )
    except OSError as error:
        raise RegexExecutionError(str(error)) from error
    try:
        try:
            stdout, _ = process.communicate(request, timeout=timeout)
        except subprocess.TimeoutExpired as error:
            process.kill()
            process.communicate()
            raise RegexTimeoutError("Regex execution timed out") from error
        except OSError as error:
            raise RegexExecutionError(str(error)) from error
        if process.returncode != 0:
            raise RegexExecutionError("Regex worker stopped unexpectedly")
        try:
            status, payload = json.loads(stdout)
        except (TypeError, ValueError) as error:
            raise RegexExecutionError("Invalid regex worker response") from error
        return _handle_response(operation, status, payload)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()


def _execute_regex_uncached(
    operation: str,
    pattern: str,
    text: str,
    replacement: str | None = None,
    timeout: float = REGEX_TIMEOUT_SECONDS,
) -> Any:
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Regex timeout must be positive and finite")
    return _execute_with_subprocess(
        operation, pattern, text, replacement, timeout
    )


def _cached_result(key: tuple) -> Any:
    with _REGEX_CACHE_LOCK:
        if key not in _REGEX_CACHE:
            return _REGEX_CACHE_MISS
        _REGEX_CACHE.move_to_end(key)
        return copy.deepcopy(_REGEX_CACHE[key])


def _store_cached_result(key: tuple, result: Any) -> None:
    with _REGEX_CACHE_LOCK:
        _REGEX_CACHE[key] = copy.deepcopy(result)
        _REGEX_CACHE.move_to_end(key)
        while len(_REGEX_CACHE) > REGEX_CACHE_MAX_ENTRIES:
            _REGEX_CACHE.popitem(last=False)


def execute_regex(
    operation: str,
    pattern: str,
    text: str,
    replacement: str | None = None,
    timeout: float = REGEX_TIMEOUT_SECONDS,
    cache_namespace: object | None = None,
) -> Any:
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Regex timeout must be positive and finite")
    if (
        not isinstance(operation, str)
        or not isinstance(pattern, str)
        or not isinstance(text, str)
        or (replacement is not None and not isinstance(replacement, str))
        or len(pattern) > MAX_REGEX_PATTERN_LENGTH
        or len(text) > MAX_REGEX_TEXT_LENGTH
        or (replacement is not None and len(replacement) > MAX_REGEX_REPLACEMENT_LENGTH)
    ):
        return _execute_regex_uncached(operation, pattern, text, replacement, timeout)
    try:
        key = (cache_namespace, operation, pattern, text, replacement)
        hash(key)
    except TypeError:
        return _execute_regex_uncached(operation, pattern, text, replacement, timeout)
    cached = _cached_result(key)
    if cached is not _REGEX_CACHE_MISS:
        return cached
    result = _execute_regex_uncached(operation, pattern, text, replacement, timeout)
    _store_cached_result(key, result)
    return result
