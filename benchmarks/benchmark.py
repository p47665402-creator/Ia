from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ia import Interpreter, Lexer, Parser, VM
from ia.compiler import compile_program

try:
    import resource
except ImportError:
    resource = None

import tracemalloc


PROGRAMS = {
    "arithmetic": """
let total = 0;
for (let i = 0; i < 200; i = i + 1) {
  total = total + i;
}
print total;
""",
    "collections": """
let values = range(100);
let doubled = map(fn (x) { return x * 2; }, values);
let filtered = filter(fn (x) { return x > 20; }, doubled);
print sum(filtered);
""",
    "generators": """
fn values() {
  for (let i in range(50)) {
    yield i;
  }
}
let total = 0;
for (let value in values()) {
  total = total + value;
}
print total;
""",
    "regex": """
let regex = import "regex";
let result = none;
for (let i = 0; i < 3; i = i + 1) {
  result = regex.search("[0-9]+", "abc123");
}
print result;
""",
}


def execute(source: str, vm: bool) -> list[str]:
    statements = Parser(Lexer(source).tokenize()).parse()
    if vm:
        return VM().run(compile_program(statements))
    return Interpreter().interpret(statements)


def output_digest(output: list[str]) -> str:
    payload = json.dumps(output, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def memory_usage() -> dict[str, int] | None:
    if resource is None:
        return None
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    multiplier = 1024 if sys.platform.startswith("linux") else 1
    return {"max_rss_bytes": rss * multiplier}


def measure(source: str, vm: bool, repeat: int, memory: bool) -> dict:
    durations = []
    peaks = []
    output = None
    for _ in range(repeat):
        if memory:
            tracemalloc.start()
            tracemalloc.reset_peak()
        started = time.perf_counter()
        current_output = execute(source, vm)
        durations.append(time.perf_counter() - started)
        if memory:
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            peaks.append(peak)
        if output is None:
            output = current_output
        elif current_output != output:
            raise RuntimeError("Résultat non reproductible entre les répétitions")
    result = {
        "seconds": {
            "min": min(durations),
            "median": statistics.median(durations),
            "mean": statistics.fmean(durations),
            "stdev": statistics.stdev(durations) if len(durations) > 1 else 0.0,
        },
        "output_sha256": output_digest(output or []),
    }
    if memory:
        result["peak_python_bytes"] = max(peaks)
        rss = memory_usage()
        if rss is not None:
            result.update(rss)
    return result


def run(program: str, repeat: int, warmup: int, memory: bool) -> dict:
    source = PROGRAMS[program]
    engines = {}
    for name, vm in (("interpreter", False), ("vm", True)):
        for _ in range(warmup):
            execute(source, vm)
        engines[name] = measure(source, vm, repeat, memory)
    if engines["interpreter"]["output_sha256"] != engines["vm"]["output_sha256"]:
        raise RuntimeError("Les moteurs produisent des sorties différentes")
    return {
        "program": program,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "repeat": repeat,
        "warmup": warmup,
        "memory_profile": memory,
        "engines": engines,
    }


def positive_integer(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("valeur strictement positive")
    return number


def nonnegative_integer(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("valeur positive ou nulle")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark reproductible des moteurs Ia")
    parser.add_argument("--program", choices=sorted(PROGRAMS), default="arithmetic")
    parser.add_argument("--repeat", type=positive_integer, default=5)
    parser.add_argument("--warmup", type=nonnegative_integer, default=1)
    parser.add_argument("--memory", action="store_true")
    parser.add_argument("--json", action="store_true")
    arguments = parser.parse_args(argv)
    result = run(arguments.program, arguments.repeat, arguments.warmup, arguments.memory)
    if arguments.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        for name, engine in result["engines"].items():
            seconds = engine["seconds"]
            print(
                f"{arguments.program} {name}: médiane={seconds['median']:.6f}s "
                f"min={seconds['min']:.6f}s"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
