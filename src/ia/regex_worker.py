import json
import sys

from .regex_runner import _response


def main() -> int:
    try:
        request = json.load(sys.stdin)
        status, payload = _response(
            request["operation"],
            request["pattern"],
            request["text"],
            request.get("replacement"),
        )
    except Exception:
        status, payload = "error", "Invalid regex worker request"
    json.dump([status, payload], sys.stdout, ensure_ascii=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
