import argparse
import json
import sys

from .api import execute_generated_code
from .errors import IaNativeError
from .generator import generate_program
from .validator import validate_program


def main(argv: list[str] | None = None) -> int:
    from . import __version__

    parser = argparse.ArgumentParser(
        prog="ia-native",
        description="Génère, valide et exécute du code machine x86-64 très restreint.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    generate_parser = commands.add_parser("generate", help="Génère du code machine en hexadécimal")
    generate_parser.add_argument("message")
    generate_parser.add_argument("--exit-code", type=int, default=0)

    validate_parser = commands.add_parser("validate", help="Valide du code machine en hexadécimal")
    validate_parser.add_argument("hex_code")

    run_parser = commands.add_parser("run", help="Génère, valide et exécute un message")
    run_parser.add_argument("message")
    run_parser.add_argument("--exit-code", type=int, default=0)
    run_parser.add_argument("--timeout", type=float, default=2.0)

    args = parser.parse_args(argv)
    try:
        if args.command == "generate":
            code = generate_program([args.message], args.exit_code)
            print(code.hex())
            return 0
        if args.command == "validate":
            code = bytes.fromhex(args.hex_code)
            validated = validate_program(code)
            print(
                json.dumps(
                    {
                        "bytes": len(code),
                        "exit_code": validated.exit_code,
                        "writes": [write.message for write in validated.writes],
                    },
                    ensure_ascii=False,
                )
            )
            return 0
        if args.command == "run":
            code = generate_program([args.message], args.exit_code)
            result = execute_generated_code(code, args.timeout)
            if result.timed_out:
                print("ia-native: délai d’exécution dépassé", file=sys.stderr)
                return 1
            sys.stdout.write(result.output)
            return result.exit_code if result.exit_code is not None else 1
    except (IaNativeError, ValueError) as error:
        print(f"ia-native: {error}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
