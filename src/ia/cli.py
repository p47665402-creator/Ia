import argparse
import sys
from pathlib import Path

from .errors import IaError
from .interpreter import Interpreter, SimulatedAIClient
from .lexer import Lexer
from .parser import Parser


def main(argv: list[str] | None = None) -> int:
    argument_parser = argparse.ArgumentParser(
        prog="ia", description="Exécute un programme Ia avec un client IA simulé."
    )
    argument_parser.add_argument("source", help="Chemin du fichier .ia à exécuter")
    args = argument_parser.parse_args(argv)
    try:
        source = Path(args.source).read_text(encoding="utf-8")
        tokens = Lexer(source).tokenize()
        statements = Parser(tokens).parse()
        output = Interpreter(SimulatedAIClient()).run(statements)
    except (OSError, IaError) as error:
        print(f"ia: {error}", file=sys.stderr)
        return 1
    for line in output:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
