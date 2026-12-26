from __future__ import annotations

import sys
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Callable

from . import nodes
from .errors import IaRuntimeError


MAX_CALL_DEPTH = 1000
MAX_INTEGER_BITS = 1_000_000
MAX_SEQUENCE_LENGTH = 10_000_000
_PYTHON_RECURSION_LIMIT = 20_000


@contextmanager
def recursion_guard():
    """Permet MAX_CALL_DEPTH appels Ia et évite les tracebacks Python."""
    previous = sys.getrecursionlimit()
    sys.setrecursionlimit(max(previous, _PYTHON_RECURSION_LIMIT))
    try:
        yield
    except RecursionError as error:
        raise IaRuntimeError(
            "Récursion ou imbrication de données trop profonde"
        ) from error
    finally:
        sys.setrecursionlimit(previous)


def call_depth_error(line: int) -> IaRuntimeError:
    return IaRuntimeError(
        f"Profondeur d’appel maximale dépassée ({MAX_CALL_DEPTH}) (ligne {line})"
    )


class _BoolKey:
    """Représente true/false comme clé, distinct de 1/0."""

    def __init__(self, value: bool):
        self.value = value


_BOOL_KEYS = {True: _BoolKey(True), False: _BoolKey(False)}


def to_key(value: Any) -> Any:
    if isinstance(value, bool):
        return _BOOL_KEYS[value]
    if isinstance(value, tuple):
        return tuple(to_key(item) for item in value)
    return value


def from_key(key: Any) -> Any:
    if isinstance(key, _BoolKey):
        return key.value
    if isinstance(key, tuple):
        return tuple(from_key(item) for item in key)
    return key


def dictionary_keys(value: dict) -> list[Any]:
    return [from_key(key) for key in value]


class Environment:
    def __init__(self, enclosing: Environment | None = None):
        self.values: dict[str, Any] = {}
        self.enclosing = enclosing

    def copy(self) -> Environment:
        """Nouvelle portée avec les mêmes valeurs, pour un tour de boucle."""
        environment = Environment(self.enclosing)
        environment.values = dict(self.values)
        return environment

    def define(self, name: str, value: Any) -> None:
        self.values[name] = value

    def get(self, name: str, line: int) -> Any:
        if name in self.values:
            return self.values[name]
        if self.enclosing is not None:
            return self.enclosing.get(name, line)
        raise IaRuntimeError(f"Variable inconnue '{name}' (ligne {line})")

    def assign(self, name: str, value: Any, line: int) -> None:
        if name in self.values:
            self.values[name] = value
            return
        if self.enclosing is not None:
            self.enclosing.assign(name, value, line)
            return
        raise IaRuntimeError(
            f"Impossible d’affecter la variable inconnue '{name}' (ligne {line})"
        )


@dataclass
class Function:
    name: str
    parameters: tuple[str, ...]
    body: nodes.BlockStatement
    closure: Environment
    parameter_types: tuple[str | None, ...] = ()
    return_type: str | None = None
    owner: ClassValue | None = None
    defaults: tuple[nodes.Expression | None, ...] = ()


@dataclass
class Builtin:
    name: str
    function: Callable[[list[Any], int], Any]


@dataclass
class ClassValue:
    name: str
    superclass: ClassValue | None
    methods: dict[str, Function]
    is_abstract: bool = False
    interfaces: tuple[InterfaceValue, ...] = ()
    abstract_methods: tuple[str, ...] = ()


@dataclass
class InterfaceValue:
    name: str
    methods: dict[str, nodes.MethodSignature]


def is_exception_class(klass: ClassValue) -> bool:
    current: ClassValue | None = klass
    while current is not None:
        if current.name == "Exception":
            return True
        current = current.superclass
    return False


@dataclass
class Instance:
    klass: ClassValue
    fields: dict[str, Any]


@dataclass
class SuperValue:
    instance: Instance
    owner: ClassValue


@dataclass
class SetValue:
    values: list[Any]


@dataclass
class BoundMethod:
    instance: Instance
    function: Function


class ThrowSignal(Exception):
    def __init__(self, value: Any):
        self.value = value


class ReturnSignal(Exception):
    def __init__(self, value: Any):
        self.value = value


class BreakSignal(Exception):
    pass


class ContinueSignal(Exception):
    pass


class GeneratorClosed(Exception):
    pass


def is_truthy(value: Any) -> bool:
    if value is None or value is False:
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value == 0:
        return False
    if isinstance(value, (str, list, dict, tuple)) and len(value) == 0:
        return False
    if isinstance(value, SetValue) and not value.values:
        return False
    return True


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def require_number(value: Any, line: int) -> None:
    if not is_number(value):
        raise IaRuntimeError(f"Nombre attendu (ligne {line})")


FormatCustom = Callable[[Any], str | None]


def format_value(
    value: Any,
    custom: FormatCustom | None = None,
    seen: frozenset[int] = frozenset(),
) -> str:
    if isinstance(value, (list, dict)):
        if id(value) in seen:
            return "[...]" if isinstance(value, list) else "{...}"
        seen = seen | {id(value)}
    if custom is not None:
        formatted = custom(value)
        if formatted is not None:
            return formatted
    if value is None:
        return "none"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "[" + ", ".join(format_repr(item, custom, seen) for item in value) + "]"
    if isinstance(value, tuple):
        if not value:
            return "()"
        items = ", ".join(format_repr(item, custom, seen) for item in value)
        if len(value) == 1:
            items += ","
        return "(" + items + ")"
    if isinstance(value, dict):
        return "{" + ", ".join(
            f"{format_repr(from_key(key), custom, seen)}: {format_repr(item, custom, seen)}"
            for key, item in value.items()
        ) + "}"
    if isinstance(value, SetValue):
        if not value.values:
            return "set()"
        return "{" + ", ".join(format_repr(item, custom, seen) for item in value.values) + "}"
    if isinstance(value, Function):
        return f"<fn {value.name}>"
    if isinstance(value, Builtin):
        return f"<builtin {value.name}>"
    if isinstance(value, ClassValue):
        return f"<class {value.name}>"
    if isinstance(value, InterfaceValue):
        return f"<interface {value.name}>"
    if isinstance(value, SuperValue):
        return f"<super {value.owner.name}>"
    if isinstance(value, Instance):
        if is_exception_class(value.klass):
            message = value.fields.get("message")
            if message is not None:
                return f"{value.klass.name}: {format_value(message, custom, seen)}"
            return value.klass.name
        return f"<{value.klass.name} instance>"
    if isinstance(value, BoundMethod):
        return f"<method {value.function.name}>"
    try:
        return str(value)
    except ValueError as error:
        raise IaRuntimeError("Nombre trop grand pour être affiché") from error


def format_repr(
    value: Any,
    custom: FormatCustom | None = None,
    seen: frozenset[int] = frozenset(),
) -> str:
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        escaped = escaped.replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
        return f'"{escaped}"'
    return format_value(value, custom, seen)


def set_contains(
    set_value: SetValue, value: Any, identity_types: tuple[type, ...]
) -> bool:
    return any(
        equal_values(value, existing, identity_types)
        for existing in set_value.values
    )


def equal_values(
    left: Any, right: Any, identity_types: tuple[type, ...]
) -> bool:
    if is_number(left) and is_number(right):
        return left == right
    if isinstance(left, identity_types) or isinstance(right, identity_types):
        return left is right
    if isinstance(left, SetValue) or isinstance(right, SetValue):
        if not isinstance(left, SetValue) or not isinstance(right, SetValue):
            return False
        if len(left.values) != len(right.values):
            return False
        return all(
            set_contains(right, item, identity_types) for item in left.values
        )
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            equal_values(item, right[key], identity_types)
            for key, item in left.items()
        )
    if isinstance(left, (list, tuple)):
        return len(left) == len(right) and all(
            equal_values(a, b, identity_types) for a, b in zip(left, right)
        )
    return left == right


def compare_values(left: Any, right: Any, operator: str, line: int) -> bool:
    comparable_numbers = is_number(left) and is_number(right)
    comparable_strings = isinstance(left, str) and isinstance(right, str)
    if not comparable_numbers and not comparable_strings:
        raise IaRuntimeError(f"Comparaison invalide (ligne {line})")
    if operator == "LESS":
        return left < right
    if operator == "LESS_EQUAL":
        return left <= right
    if operator == "GREATER":
        return left > right
    return left >= right


def unary_operation(operator: str, value: Any, line: int) -> Any:
    if operator == "MINUS":
        require_number(value, line)
        return -value
    if operator in {"NOT", "BANG"}:
        return not is_truthy(value)
    raise IaRuntimeError(f"Opérateur unaire inconnu '{operator}'")


def check_length(length: int, line: int) -> None:
    if length > MAX_SEQUENCE_LENGTH:
        raise IaRuntimeError(f"Chaîne ou tableau trop grand (ligne {line})")


def binary_operation(
    operator: str,
    left: Any,
    right: Any,
    line: int,
    equal: Callable[[Any, Any], bool],
) -> Any:
    if (
        operator == "STAR"
        and isinstance(left, int)
        and isinstance(right, int)
        and left.bit_length() + right.bit_length() > MAX_INTEGER_BITS
    ):
        raise IaRuntimeError(f"Entier trop grand (ligne {line})")
    if (
        operator == "PLUS"
        and isinstance(left, (str, list))
        and isinstance(right, (str, list))
    ):
        check_length(len(left) + len(right), line)
    try:
        return _binary_operation(operator, left, right, line, equal)
    except OverflowError as error:
        raise IaRuntimeError(f"Dépassement numérique (ligne {line})") from error


def _binary_operation(
    operator: str,
    left: Any,
    right: Any,
    line: int,
    equal: Callable[[Any, Any], bool],
) -> Any:
    if operator == "EQUAL_EQUAL":
        return equal(left, right)
    if operator == "BANG_EQUAL":
        return not equal(left, right)
    if operator == "PLUS":
        if is_number(left) and is_number(right):
            return left + right
        if isinstance(left, str) and isinstance(right, str):
            return left + right
        if isinstance(left, list) and isinstance(right, list):
            return left + right
        raise IaRuntimeError(f"Operande de '+' invalide (ligne {line})")
    if operator in {"MINUS", "STAR", "SLASH", "PERCENT"}:
        require_number(left, line)
        require_number(right, line)
        if operator == "MINUS":
            return left - right
        if operator == "STAR":
            return left * right
        if right == 0:
            raise IaRuntimeError(f"Division par zéro (ligne {line})")
        if operator == "SLASH":
            return left / right
        return left % right
    if operator in {"LESS", "LESS_EQUAL", "GREATER", "GREATER_EQUAL"}:
        return compare_values(left, right, operator, line)
    raise IaRuntimeError(f"Opérateur inconnu '{operator}'")


def check_arity(
    name: str,
    arguments: list[Any],
    line: int,
    minimum: int,
    maximum: int | None = None,
) -> None:
    valid = len(arguments) >= minimum and (
        maximum is None or len(arguments) <= maximum
    )
    if valid:
        return
    if maximum is None or minimum == maximum:
        expected = str(minimum)
    else:
        expected = f"{minimum} à {maximum}"
    raise IaRuntimeError(
        f"'{name}' attend {expected} argument(s), reçu {len(arguments)} "
        f"(ligne {line})"
    )


def check_parameters(
    name: str,
    parameters: tuple[str, ...],
    required: int,
    count: int,
    line: int,
) -> None:
    if required <= count <= len(parameters):
        return
    expected = str(required)
    if required != len(parameters):
        expected = f"{required} à {len(parameters)}"
    raise IaRuntimeError(
        f"La fonction '{name}' attend {expected} argument(s), reçu {count} "
        f"(ligne {line})"
    )


def required_parameters(parameters: tuple, defaults: tuple) -> int:
    if not defaults:
        return len(parameters)
    return sum(1 for default in defaults if default is None)


def require_integer(value: Any, line: int, message: str = "Entier attendu") -> None:
    if not isinstance(value, int) or isinstance(value, bool):
        raise IaRuntimeError(f"{message} (ligne {line})")


def get_index(
    object_value: Any,
    index: Any,
    line: int,
    integer_message: str = "Entier attendu",
) -> Any:
    if isinstance(object_value, dict):
        try:
            key = to_key(index)
            if key not in object_value:
                raise IaRuntimeError(
                    f"Clé inconnue '{format_value(index)}' (ligne {line})"
                )
            return object_value[key]
        except TypeError as error:
            raise IaRuntimeError(
                f"Clé de dictionnaire non hachable (ligne {line})"
            ) from error
    if isinstance(object_value, (list, tuple, str)):
        require_integer(index, line, integer_message)
        normalized = index if index >= 0 else len(object_value) + index
        if normalized < 0 or normalized >= len(object_value):
            raise IaRuntimeError(f"Index hors limites (ligne {line})")
        return object_value[normalized]
    raise IaRuntimeError(f"Indexation impossible (ligne {line})")


def set_index(
    object_value: Any,
    index: Any,
    value: Any,
    line: int,
    integer_message: str = "Entier attendu",
) -> None:
    if isinstance(object_value, list):
        require_integer(index, line, integer_message)
        normalized = index if index >= 0 else len(object_value) + index
        if normalized < 0 or normalized >= len(object_value):
            raise IaRuntimeError(f"Index hors limites (ligne {line})")
        object_value[normalized] = value
        return
    if isinstance(object_value, dict):
        try:
            object_value[to_key(index)] = value
        except TypeError as error:
            raise IaRuntimeError(
                f"Clé de dictionnaire non hachable (ligne {line})"
            ) from error
        return
    raise IaRuntimeError(f"Affectation indexée impossible (ligne {line})")


def number_list(
    value: Any,
    name: str,
    line: int,
    allow_empty: bool | None = None,
) -> list[Any]:
    if not isinstance(value, list):
        raise IaRuntimeError(f"'{name}' attend un tableau (ligne {line})")
    if allow_empty is False and not value:
        raise IaRuntimeError(f"'{name}' attend un tableau non vide (ligne {line})")
    for item in value:
        require_number(item, line)
    return value


_SEQUENCE_METHODS = frozenset(
    "len contains reverse map filter reduce sort unique join enumerate zip "
    "sum min max".split()
)
STRING_METHODS = frozenset(
    "len upper lower trim split replace starts_with ends_with contains reverse".split()
)
ARRAY_METHODS = _SEQUENCE_METHODS | {"push", "pop"}
SET_METHODS = frozenset("len contains add remove map filter".split())
_FUNCTION_FIRST = frozenset({"map", "filter", "reduce"})


def bind_method(
    receiver: Any, name: str, builtins: dict[str, Builtin]
) -> Builtin | None:
    """Traduit valeur.methode(a) en appel de la fonction intégrée."""
    if isinstance(receiver, str):
        names = STRING_METHODS
    elif isinstance(receiver, list):
        names = ARRAY_METHODS
    elif isinstance(receiver, tuple):
        names = _SEQUENCE_METHODS
    elif isinstance(receiver, SetValue):
        names = SET_METHODS
    else:
        return None
    if name not in names:
        return None
    function = builtins[name].function
    position = 1 if name in _FUNCTION_FIRST else 0

    def call(arguments: list[Any], line: int) -> Any:
        full = list(arguments)
        full.insert(position, receiver)
        return function(full, line)

    return Builtin(name, call)


def iterable_to_list(
    value: Any,
    name: str,
    line: int,
    generator_types: tuple[type, ...] = (),
) -> list[Any]:
    if isinstance(value, generator_types):
        result = []
        while True:
            try:
                result.append(value.next_value())
            except StopIteration:
                return result
    if isinstance(value, SetValue):
        return list(value.values)
    if isinstance(value, dict):
        return dictionary_keys(value)
    if isinstance(value, (list, tuple, str)):
        return list(value)
    raise IaRuntimeError(f"'{name}' attend une collection itérable (ligne {line})")
