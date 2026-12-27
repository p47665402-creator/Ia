import argparse
import math
import os
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

from .checker import TypeChecker
from .child_process import python_command
from .compiler import compile_program, disassemble
from .debugger import Debugger, DebuggerExit
from .errors import IaError, IaRuntimeError
from .interpreter import Interpreter
from .isolated import DEFAULT_MAX_OUTPUT_BYTES, run_isolated
from .lexer import Lexer
from .linter import Linter
from .parser import Parser
from .vm import VM


def main(argv: list[str] | None = None) -> int:
    from . import __version__

    parser = argparse.ArgumentParser(
        prog="ia", description="Exécute un programme écrit en langage Ia."
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        action="store_true",
        help="Vérifie les types statiquement sans exécuter le programme",
    )
    mode.add_argument(
        "--lint",
        action="store_true",
        help="Analyse le code sans exécuter le programme",
    )
    mode.add_argument(
        "--trace",
        action="store_true",
        help="Affiche les instructions exécutées sur stderr",
    )
    mode.add_argument(
        "--debug",
        action="store_true",
        help="Ouvre le débogueur interactif sur stderr",
    )
    mode.add_argument(
        "--compile",
        action="store_true",
        help="Compile le programme et affiche son bytecode",
    )
    mode.add_argument(
        "--vm",
        action="store_true",
        help="Compile et exécute le programme avec la VM Ia",
    )
    parser.add_argument(
        "--sandbox",
        action="store_true",
        help="Confine le projet ; namespaces et Landlock fail-closed sous Linux",
    )
    parser.add_argument(
        "--isolated",
        action="store_true",
        help="Exécute le programme dans un processus avec limites de ressources",
    )
    parser.add_argument("--timeout", type=float, default=2.0)
    parser.add_argument(
        "--max-output-bytes",
        type=int,
        default=DEFAULT_MAX_OUTPUT_BYTES,
        help="Borne la sortie standard et les erreurs du processus isolé",
    )
    parser.add_argument("--max-steps", type=int)
    parser.add_argument("--sandbox-child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("source", help="Chemin du fichier .ia à exécuter")
    arguments = list(argv) if argv is not None else sys.argv[1:]
    args = parser.parse_args(argv)
    try:
        if (
            args.sandbox
            and args.sandbox_child
            and sys.platform.startswith("linux")
            and os.environ.get("IA_LINUX_SANDBOX") != "1"
        ):
            raise IaRuntimeError(
                "Le sandbox Linux doit être lancé par le parent"
            )
        if not math.isfinite(args.timeout) or args.timeout <= 0:
            raise IaRuntimeError(
                "Le délai d’exécution doit être strictement positif et fini"
            )
        if args.max_output_bytes <= 0:
            raise IaRuntimeError(
                "La borne de sortie doit être un entier strictement positif"
            )
        if args.max_steps is not None and args.max_steps <= 0:
            raise IaRuntimeError("Le budget d’exécution doit être strictement positif")
        if args.sandbox and (args.compile or args.vm):
            raise IaRuntimeError(
                "--sandbox ne s’applique pas aux modes --compile ou --vm"
            )
        if args.isolated and args.compile:
            raise IaRuntimeError("--isolated ne s’applique pas au mode --compile")
        if (args.sandbox or args.isolated) and not args.sandbox_child:
            command = python_command("ia.cli", *arguments, "--sandbox-child")
            with ExitStack() as stack:
                sandbox_options = {}
                if args.sandbox and sys.platform.startswith("linux"):
                    sandbox_options = {
                        "linux_sandbox": True,
                        "sandbox_root": stack.enter_context(
                            tempfile.TemporaryDirectory()
                        ),
                        "source_path": str(Path(args.source).resolve()),
                    }
                return run_isolated(
                    command,
                    timeout=args.timeout,
                    max_output_bytes=args.max_output_bytes,
                    **sandbox_options,
                )
        source_path = Path(args.source)
        source = source_path.read_text(encoding="utf-8")
        tokens = Lexer(source).tokenize()
        statements = Parser(tokens).parse()
        if args.lint:
            issues = Linter().lint(statements)
            if issues:
                for issue in issues:
                    print(
                        f"{source_path}:{issue.line}: [{issue.code}] {issue.message}",
                        file=sys.stderr,
                    )
                return 1
            print("Aucun problème de lint détecté.")
            return 0
        if args.check:
            issues = TypeChecker().check(statements)
            if issues:
                for issue in issues:
                    print(
                        f"{source_path}:{issue.line}: {issue.message}",
                        file=sys.stderr,
                    )
                return 1
            print("Aucune erreur de type détectée.")
            return 0
        if args.compile:
            for line in disassemble(compile_program(statements)):
                print(line)
            return 0
        if args.vm:
            output = VM(
                base_dir=source_path.resolve().parent,
                root_dir=Path.cwd(),
                on_print=_emit,
            ).run(compile_program(statements), max_steps=args.max_steps)
        else:
            debugger = Debugger(source=source) if args.debug else None
            with ExitStack() as stack:
                base_dir = source_path.resolve().parent
                root_dir = Path.cwd()
                if args.sandbox:
                    sandbox_root = os.environ.get("IA_SANDBOX_ROOT")
                    if sandbox_root is None:
                        root_dir = Path(
                            stack.enter_context(tempfile.TemporaryDirectory())
                        )
                    else:
                        root_dir = Path(sandbox_root)
                    base_dir = root_dir
                output = Interpreter(
                    base_dir=base_dir,
                    root_dir=root_dir,
                    trace_stream=sys.stderr if args.trace else None,
                    debugger=debugger,
                    on_print=_emit,
                ).interpret(statements, max_steps=args.max_steps)
    except DebuggerExit:
        return 0
    except MemoryError:
        print("ia: mémoire insuffisante", file=sys.stderr)
        return 1
    except (OSError, UnicodeError, IaError) as error:
        print(f"ia: {error}", file=sys.stderr)
        return 1
    for line in output:
        print(line)
    return 0


def _emit(line: str) -> None:
    print(line, flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
