import argparse
import sys
from pathlib import Path

from .errors import IaError
from .interpreter import Interpreter
from .lexer import Lexer
from .parser import Parser


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ia", description="Exécute un programme écrit en langage Ia."
    )
    parser.add_argument("source", help="Chemin du fichier .ia à exécuter")
    args = parser.parse_args(argv)
    try:
        source = Path(args.source).read_text(encoding="utf-8")
        tokens = Lexer(source).tokenize()
        statements = Parser(tokens).parse()
        output = Interpreter().interpret(statements)
    except (OSError, IaError) as error:
        print(f"ia: {error}", file=sys.stderr)
        return 1
    for line in output:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
