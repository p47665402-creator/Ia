import argparse
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

from .checker import TypeChecker
from .compiler import compile_program, disassemble
from .debugger import Debugger, DebuggerExit
from .errors import IaError, IaRuntimeError
from .interpreter import Interpreter
from .lexer import Lexer
from .linter import Linter
from .parser import Parser
from .vm import VM


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ia", description="Exécute un programme écrit en langage Ia."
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
        help="Confine les fichiers et les imports dans un répertoire temporaire",
    )
    parser.add_argument("source", help="Chemin du fichier .ia à exécuter")
    args = parser.parse_args(argv)
    try:
        if args.sandbox and (args.compile or args.vm):
            raise IaRuntimeError(
                "--sandbox ne s’applique pas aux modes --compile ou --vm"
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
                base_dir=source_path.resolve().parent, root_dir=Path.cwd()
            ).run(compile_program(statements))
        else:
            debugger = Debugger(source=source) if args.debug else None
            with ExitStack() as stack:
                base_dir = source_path.resolve().parent
                root_dir = Path.cwd()
                if args.sandbox:
                    root_dir = Path(stack.enter_context(tempfile.TemporaryDirectory()))
                    base_dir = root_dir
                output = Interpreter(
                    base_dir=base_dir,
                    root_dir=root_dir,
                    trace_stream=sys.stderr if args.trace else None,
                    debugger=debugger,
                ).interpret(statements)
    except DebuggerExit:
        return 0
    except (OSError, IaError) as error:
        print(f"ia: {error}", file=sys.stderr)
        return 1
    for line in output:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
