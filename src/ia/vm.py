from __future__ import annotations

import math as pymath
import sys
from dataclasses import dataclass, field
from typing import Any, TextIO

from .compiler import CompiledFunction, CompiledProgram, Instruction
from .errors import IaRuntimeError
from .interpreter import (
    Builtin,
    Environment,
    SetValue,
    format_repr,
    format_value,
    is_truthy,
)


@dataclass
class VMFunction:
    definition: CompiledFunction
    closure: Environment


@dataclass
class _Frame:
    instructions: tuple[Instruction, ...]
    environment: Environment
    ip: int = 0
    stack: list[Any] = field(default_factory=list)
    is_function: bool = False


class _Iterator:
    def __init__(self, iterable: Any, line: int):
        if isinstance(iterable, dict):
            self.values = list(iterable.keys())
        elif isinstance(iterable, SetValue):
            self.values = list(iterable.values)
        elif isinstance(iterable, (list, tuple, str)):
            self.values = iterable
        else:
            raise IaRuntimeError(
                f"Itération impossible sur cette valeur (ligne {line})"
            )
        self.index = 0

    def next_value(self) -> Any:
        if self.index >= len(self.values):
            raise StopIteration
        value = self.values[self.index]
        self.index += 1
        return value


class VM:
    def __init__(
        self,
        input_stream: TextIO | None = None,
        prompt_stream: TextIO | None = None,
    ):
        self.input_stream = sys.stdin if input_stream is None else input_stream
        self.prompt_stream = sys.stdout if prompt_stream is None else prompt_stream
        self.output: list[str] = []
        self.globals = Environment()

    def run(self, program: CompiledProgram) -> list[str]:
        self.output = []
        self.globals = Environment()
        self._install_builtins()
        frames = [_Frame(program.instructions, self.globals)]
        while frames:
            frame = frames[-1]
            if frame.ip >= len(frame.instructions):
                frames.pop()
                if frames:
                    frames[-1].stack.append(None)
                continue
            instruction = frame.instructions[frame.ip]
            frame.ip += 1
            opcode = instruction.opcode
            if opcode == "HALT":
                return list(self.output)
            if opcode == "CONSTANT":
                frame.stack.append(instruction.arg)
            elif opcode == "FUNCTION":
                if not isinstance(instruction.arg, CompiledFunction):
                    raise IaRuntimeError("Fonction bytecode invalide")
                frame.stack.append(VMFunction(instruction.arg, frame.environment))
            elif opcode == "GET_VAR":
                frame.stack.append(frame.environment.get(instruction.arg, instruction.line))
            elif opcode == "DEFINE_VAR":
                frame.environment.define(instruction.arg, frame.stack.pop())
            elif opcode == "SET_VAR":
                frame.environment.assign(
                    instruction.arg, frame.stack.pop(), instruction.line
                )
            elif opcode == "POP":
                frame.stack.pop()
            elif opcode == "PRINT":
                self.output.append(self._format(frame.stack.pop()))
            elif opcode == "ENTER_SCOPE":
                frame.environment = Environment(frame.environment)
            elif opcode == "LEAVE_SCOPE":
                if frame.environment.enclosing is None:
                    raise IaRuntimeError("Sortie de scope impossible")
                frame.environment = frame.environment.enclosing
            elif opcode == "BUILD_LIST":
                frame.stack.append(self._items(frame.stack, instruction.arg))
            elif opcode == "BUILD_TUPLE":
                frame.stack.append(tuple(self._items(frame.stack, instruction.arg)))
            elif opcode == "BUILD_DICT":
                frame.stack.append(
                    self._dictionary(
                        self._items(frame.stack, instruction.arg * 2), instruction.line
                    )
                )
            elif opcode == "BUILD_SET":
                frame.stack.append(
                    self._set(self._items(frame.stack, instruction.arg))
                )
            elif opcode == "ITER_BEGIN":
                frame.stack.append(_Iterator(frame.stack.pop(), instruction.line))
            elif opcode == "ITER_NEXT":
                iterator = frame.stack[-1]
                try:
                    value = iterator.next_value()
                except StopIteration:
                    frame.stack.pop()
                    frame.ip = instruction.arg
                else:
                    frame.stack.append(value)
            elif opcode == "INDEX":
                index = frame.stack.pop()
                object_value = frame.stack.pop()
                frame.stack.append(self._index(object_value, index, instruction.line))
            elif opcode == "SET_INDEX":
                index = frame.stack.pop()
                object_value = frame.stack.pop()
                value = frame.stack.pop()
                self._set_index(object_value, index, value, instruction.line)
            elif opcode == "JUMP":
                frame.ip = instruction.arg
            elif opcode == "JUMP_IF_FALSE":
                if not is_truthy(frame.stack.pop()):
                    frame.ip = instruction.arg
            elif opcode == "JUMP_IF_FALSE_KEEP":
                if not is_truthy(frame.stack[-1]):
                    frame.ip = instruction.arg
            elif opcode == "JUMP_IF_TRUE_KEEP":
                if is_truthy(frame.stack[-1]):
                    frame.ip = instruction.arg
            elif opcode == "UNARY":
                frame.stack.append(
                    self._unary(instruction.arg, frame.stack.pop(), instruction.line)
                )
            elif opcode == "BINARY":
                right = frame.stack.pop()
                left = frame.stack.pop()
                frame.stack.append(
                    self._binary(instruction.arg, left, right, instruction.line)
                )
            elif opcode == "CALL":
                self._call(frame, instruction, frames)
            elif opcode == "RETURN":
                self._return(frame, frames, instruction.line)
            else:
                raise IaRuntimeError(f"Instruction VM inconnue '{opcode}'")
        return list(self.output)

    @staticmethod
    def _items(stack: list[Any], count: int) -> list[Any]:
        if count == 0:
            return []
        items = stack[-count:]
        del stack[-count:]
        return items

    def _dictionary(self, items: list[Any], line: int) -> dict[Any, Any]:
        result = {}
        for index in range(0, len(items), 2):
            key, value = items[index], items[index + 1]
            try:
                result[key] = value
            except TypeError as error:
                raise IaRuntimeError(
                    f"Clé de dictionnaire non hachable (ligne {line})"
                ) from error
        return result

    def _set(self, items: list[Any]) -> SetValue:
        result = SetValue([])
        for value in items:
            if not self._set_contains(result, value):
                result.values.append(value)
        return result

    def _call(
        self, frame: _Frame, instruction: Instruction, frames: list[_Frame]
    ) -> None:
        count = instruction.arg
        if count:
            arguments = frame.stack[-count:]
            del frame.stack[-count:]
        else:
            arguments = []
        callee = frame.stack.pop()
        if isinstance(callee, VMFunction):
            expected = len(callee.definition.parameters)
            if len(arguments) != expected:
                raise IaRuntimeError(
                    f"La fonction '{callee.definition.name}' attend {expected} "
                    f"argument(s), reçu {len(arguments)} (ligne {instruction.line})"
                )
            environment = Environment(callee.closure)
            for name, value in zip(callee.definition.parameters, arguments):
                environment.define(name, value)
            frames.append(
                _Frame(
                    callee.definition.instructions,
                    environment,
                    is_function=True,
                )
            )
            return
        if isinstance(callee, Builtin):
            frame.stack.append(callee.function(arguments, instruction.line))
            return
        raise IaRuntimeError(f"Appel non callable (ligne {instruction.line})")

    @staticmethod
    def _return(frame: _Frame, frames: list[_Frame], line: int) -> None:
        if not frame.is_function or len(frames) < 2:
            raise IaRuntimeError(f"'return' hors d’une fonction (ligne {line})")
        value = frame.stack.pop()
        frames.pop()
        frames[-1].stack.append(value)

    def _format(self, value: Any) -> str:
        if isinstance(value, VMFunction):
            return f"<fn {value.definition.name}>"
        if isinstance(value, list):
            return "[" + ", ".join(self._format_repr(item) for item in value) + "]"
        if isinstance(value, tuple):
            if not value:
                return "()"
            items = ", ".join(self._format_repr(item) for item in value)
            if len(value) == 1:
                items += ","
            return "(" + items + ")"
        if isinstance(value, dict):
            return "{" + ", ".join(
                f"{self._format_repr(key)}: {self._format_repr(item)}"
                for key, item in value.items()
            ) + "}"
        if isinstance(value, SetValue):
            if not value.values:
                return "set()"
            return "{" + ", ".join(self._format_repr(item) for item in value.values) + "}"
        return format_value(value)

    def _format_repr(self, value: Any) -> str:
        if isinstance(value, str):
            return format_repr(value)
        if isinstance(value, (VMFunction, list, tuple, dict, SetValue)):
            return self._format(value)
        return format_repr(value)

    @staticmethod
    def _is_number(value: Any) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    @classmethod
    def _require_number(cls, value: Any, line: int) -> None:
        if not cls._is_number(value):
            raise IaRuntimeError(f"Nombre attendu (ligne {line})")

    @staticmethod
    def _require_integer(value: Any, line: int) -> None:
        if not isinstance(value, int) or isinstance(value, bool):
            raise IaRuntimeError(f"Entier attendu (ligne {line})")

    def _unary(self, operator: str, value: Any, line: int) -> Any:
        if operator == "MINUS":
            self._require_number(value, line)
            return -value
        if operator in {"NOT", "BANG"}:
            return not is_truthy(value)
        raise IaRuntimeError(f"Opérateur unaire inconnu '{operator}'")

    def _binary(self, operator: str, left: Any, right: Any, line: int) -> Any:
        if operator == "EQUAL_EQUAL":
            return self._equal(left, right)
        if operator == "BANG_EQUAL":
            return not self._equal(left, right)
        if operator == "PLUS":
            if self._is_number(left) and self._is_number(right):
                return left + right
            if isinstance(left, str) and isinstance(right, str):
                return left + right
            if isinstance(left, list) and isinstance(right, list):
                return left + right
            raise IaRuntimeError(f"Operande de '+' invalide (ligne {line})")
        if operator in {"MINUS", "STAR", "SLASH", "PERCENT"}:
            self._require_number(left, line)
            self._require_number(right, line)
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
            return self._compare(left, right, operator, line)
        raise IaRuntimeError(f"Opérateur inconnu '{operator}'")

    def _compare(self, left: Any, right: Any, operator: str, line: int) -> bool:
        comparable_numbers = self._is_number(left) and self._is_number(right)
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

    def _equal(self, left: Any, right: Any) -> bool:
        if self._is_number(left) and self._is_number(right):
            return left == right
        if isinstance(left, SetValue) or isinstance(right, SetValue):
            if not isinstance(left, SetValue) or not isinstance(right, SetValue):
                return False
            if len(left.values) != len(right.values):
                return False
            return all(self._set_contains(right, item) for item in left.values)
        if isinstance(left, (VMFunction, Builtin)) or isinstance(
            right, (VMFunction, Builtin)
        ):
            return left is right
        if type(left) is not type(right):
            return False
        if isinstance(left, tuple):
            return len(left) == len(right) and all(
                self._equal(a, b) for a, b in zip(left, right)
            )
        return left == right

    def _set_contains(self, set_value: SetValue, value: Any) -> bool:
        return any(self._equal(value, existing) for existing in set_value.values)

    def _index(self, object_value: Any, index: Any, line: int) -> Any:
        if isinstance(object_value, dict):
            try:
                if index not in object_value:
                    raise IaRuntimeError(f"Clé inconnue '{index}' (ligne {line})")
                return object_value[index]
            except TypeError as error:
                raise IaRuntimeError(
                    f"Clé de dictionnaire non hachable (ligne {line})"
                ) from error
        if isinstance(object_value, (list, tuple, str)):
            self._require_integer(index, line)
            normalized = index if index >= 0 else len(object_value) + index
            if normalized < 0 or normalized >= len(object_value):
                raise IaRuntimeError(f"Index hors limites (ligne {line})")
            return object_value[normalized]
        raise IaRuntimeError(f"Indexation impossible (ligne {line})")

    def _set_index(
        self, object_value: Any, index: Any, value: Any, line: int
    ) -> None:
        if isinstance(object_value, list):
            self._require_integer(index, line)
            normalized = index if index >= 0 else len(object_value) + index
            if normalized < 0 or normalized >= len(object_value):
                raise IaRuntimeError(f"Index hors limites (ligne {line})")
            object_value[normalized] = value
            return
        if isinstance(object_value, dict):
            try:
                object_value[index] = value
            except TypeError as error:
                raise IaRuntimeError(
                    f"Clé de dictionnaire non hachable (ligne {line})"
                ) from error
            return
        raise IaRuntimeError(f"Affectation indexée impossible (ligne {line})")

    @staticmethod
    def _arity(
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

    def _number_list(self, value: Any, name: str, line: int) -> list[Any]:
        if not isinstance(value, list):
            raise IaRuntimeError(f"'{name}' attend un tableau (ligne {line})")
        for item in value:
            self._require_number(item, line)
        return value

    def _install_builtins(self) -> None:
        builtins = {
            "len": Builtin("len", self._builtin_len),
            "set": Builtin("set", self._builtin_set),
            "add": Builtin("add", self._builtin_add),
            "remove": Builtin("remove", self._builtin_remove),
            "contains": Builtin("contains", self._builtin_contains),
            "input": Builtin("input", self._builtin_input),
            "str": Builtin("str", self._builtin_str),
            "int": Builtin("int", self._builtin_int),
            "float": Builtin("float", self._builtin_float),
            "bool": Builtin("bool", self._builtin_bool),
            "abs": Builtin("abs", self._builtin_abs),
            "sum": Builtin("sum", self._builtin_sum),
            "min": Builtin("min", self._builtin_min),
            "max": Builtin("max", self._builtin_max),
            "sqrt": Builtin("sqrt", self._builtin_sqrt),
            "range": Builtin("range", self._builtin_range),
            "push": Builtin("push", self._builtin_push),
            "pop": Builtin("pop", self._builtin_pop),
            "type": Builtin("type", self._builtin_type),
        }
        for name, builtin in builtins.items():
            self.globals.define(name, builtin)

    def _builtin_len(self, arguments: list[Any], line: int) -> int:
        self._arity("len", arguments, line, 1)
        value = arguments[0]
        if isinstance(value, SetValue):
            return len(value.values)
        if isinstance(value, (str, list, dict, tuple)):
            return len(value)
        raise IaRuntimeError(
            f"'len' attend une chaîne, un tableau, un tuple, un set ou un dictionnaire (ligne {line})"
        )

    def _iterable_to_list(self, value: Any, name: str, line: int) -> list[Any]:
        if isinstance(value, SetValue):
            return list(value.values)
        if isinstance(value, dict):
            return list(value.keys())
        if isinstance(value, (list, tuple, str)):
            return list(value)
        raise IaRuntimeError(f"'{name}' attend une collection itérable (ligne {line})")

    def _builtin_set(self, arguments: list[Any], line: int) -> SetValue:
        self._arity("set", arguments, line, 0, 1)
        result = SetValue([])
        if not arguments:
            return result
        for value in self._iterable_to_list(arguments[0], "set", line):
            if not self._set_contains(result, value):
                result.values.append(value)
        return result

    def _builtin_add(self, arguments: list[Any], line: int) -> None:
        self._arity("add", arguments, line, 2)
        set_value, value = arguments
        if not isinstance(set_value, SetValue):
            raise IaRuntimeError(f"'add' attend un set en premier argument (ligne {line})")
        if not self._set_contains(set_value, value):
            set_value.values.append(value)
        return None

    def _builtin_remove(self, arguments: list[Any], line: int) -> None:
        self._arity("remove", arguments, line, 2)
        set_value, value = arguments
        if not isinstance(set_value, SetValue):
            raise IaRuntimeError(f"'remove' attend un set en premier argument (ligne {line})")
        for index, existing in enumerate(set_value.values):
            if self._equal(value, existing):
                set_value.values.pop(index)
                return None
        raise IaRuntimeError(f"Valeur absente du set (ligne {line})")

    def _builtin_contains(self, arguments: list[Any], line: int) -> bool:
        self._arity("contains", arguments, line, 2)
        container, value = arguments
        if isinstance(container, SetValue):
            return self._set_contains(container, value)
        if not isinstance(container, (list, tuple, str, dict)):
            raise IaRuntimeError(f"'contains' attend une collection (ligne {line})")
        try:
            return value in container
        except TypeError as error:
            raise IaRuntimeError(f"Valeur de recherche invalide (ligne {line})") from error

    def _builtin_input(self, arguments: list[Any], line: int) -> str:
        self._arity("input", arguments, line, 0, 1)
        if arguments:
            self.prompt_stream.write(self._format(arguments[0]))
            self.prompt_stream.flush()
        text = self.input_stream.readline()
        if text == "":
            raise IaRuntimeError(f"Fin d’entrée standard atteinte (ligne {line})")
        return text.rstrip("\r\n")

    def _builtin_str(self, arguments: list[Any], line: int) -> str:
        self._arity("str", arguments, line, 1)
        return self._format(arguments[0])

    def _builtin_int(self, arguments: list[Any], line: int) -> int:
        self._arity("int", arguments, line, 1)
        try:
            return int(arguments[0])
        except (TypeError, ValueError, OverflowError) as error:
            raise IaRuntimeError(f"Conversion int impossible (ligne {line})") from error

    def _builtin_float(self, arguments: list[Any], line: int) -> float:
        self._arity("float", arguments, line, 1)
        try:
            return float(arguments[0])
        except (TypeError, ValueError, OverflowError) as error:
            raise IaRuntimeError(f"Conversion float impossible (ligne {line})") from error

    def _builtin_bool(self, arguments: list[Any], line: int) -> bool:
        self._arity("bool", arguments, line, 1)
        return is_truthy(arguments[0])

    def _builtin_abs(self, arguments: list[Any], line: int) -> Any:
        self._arity("abs", arguments, line, 1)
        self._require_number(arguments[0], line)
        return abs(arguments[0])

    def _builtin_sum(self, arguments: list[Any], line: int) -> Any:
        self._arity("sum", arguments, line, 1)
        return sum(self._number_list(arguments[0], "sum", line))

    def _builtin_min(self, arguments: list[Any], line: int) -> Any:
        self._arity("min", arguments, line, 1)
        values = self._number_list(arguments[0], "min", line)
        if not values:
            raise IaRuntimeError(f"'min' attend un tableau non vide (ligne {line})")
        return min(values)

    def _builtin_max(self, arguments: list[Any], line: int) -> Any:
        self._arity("max", arguments, line, 1)
        values = self._number_list(arguments[0], "max", line)
        if not values:
            raise IaRuntimeError(f"'max' attend un tableau non vide (ligne {line})")
        return max(values)

    def _builtin_sqrt(self, arguments: list[Any], line: int) -> float:
        self._arity("sqrt", arguments, line, 1)
        self._require_number(arguments[0], line)
        try:
            return pymath.sqrt(arguments[0])
        except (ValueError, OverflowError) as error:
            raise IaRuntimeError(f"Racine carrée impossible (ligne {line})") from error

    def _builtin_range(self, arguments: list[Any], line: int) -> list[int]:
        self._arity("range", arguments, line, 1, 3)
        for value in arguments:
            self._require_integer(value, line)
        try:
            return list(range(*arguments))
        except ValueError as error:
            raise IaRuntimeError(f"Plage invalide (ligne {line})") from error

    def _builtin_push(self, arguments: list[Any], line: int) -> None:
        self._arity("push", arguments, line, 2)
        if not isinstance(arguments[0], list):
            raise IaRuntimeError(f"'push' attend un tableau (ligne {line})")
        arguments[0].append(arguments[1])
        return None

    def _builtin_pop(self, arguments: list[Any], line: int) -> Any:
        self._arity("pop", arguments, line, 1, 2)
        values = arguments[0]
        if not isinstance(values, list) or not values:
            raise IaRuntimeError(f"'pop' attend un tableau non vide (ligne {line})")
        if len(arguments) == 1:
            return values.pop()
        self._require_integer(arguments[1], line)
        index = arguments[1]
        normalized = index if index >= 0 else len(values) + index
        if normalized < 0 or normalized >= len(values):
            raise IaRuntimeError(f"Index hors limites (ligne {line})")
        return values.pop(normalized)

    def _builtin_type(self, arguments: list[Any], line: int) -> str:
        self._arity("type", arguments, line, 1)
        value = arguments[0]
        if value is None:
            return "none"
        if isinstance(value, bool):
            return "bool"
        if isinstance(value, int):
            return "int"
        if isinstance(value, float):
            return "float"
        if isinstance(value, str):
            return "string"
        if isinstance(value, list):
            return "array"
        if isinstance(value, tuple):
            return "tuple"
        if isinstance(value, dict):
            return "dictionary"
        if isinstance(value, SetValue):
            return "set"
        if isinstance(value, (VMFunction, Builtin)):
            return "function"
        return "unknown"
