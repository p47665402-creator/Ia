from __future__ import annotations

import math as pymath
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TextIO

from .compiler import (
    ClassSpec,
    CompiledFunction,
    CompiledProgram,
    Instruction,
    InterfaceSpec,
    JumpSpec,
    TrySpec,
    compile_program,
)
from .errors import IaRuntimeError
from .lexer import Lexer
from .parser import Parser
from .interpreter import (
    BoundMethod,
    Builtin,
    ClassValue,
    Environment,
    Function,
    GeneratorClosed,
    GeneratorValue,
    Instance,
    InterfaceValue,
    Interpreter,
    ReturnSignal,
    SetValue,
    SuperValue,
    ThrowSignal,
    format_repr,
    format_value,
    is_truthy,
)


@dataclass
class VMFunction:
    definition: CompiledFunction
    closure: Environment
    owner: ClassValue | None = None

    @property
    def name(self) -> str:
        return self.definition.name


class _ControlSignal(Exception):
    def __init__(self, kind: str, spec: JumpSpec):
        self.kind = kind
        self.spec = spec


class _Handler:
    def __init__(
        self,
        spec: TrySpec,
        environment: Environment,
        stack_depth: int,
        body_start: int,
    ):
        self.spec = spec
        self.environment = environment
        self.stack_depth = stack_depth
        self.body_start = body_start
        self.state = "body"

    def contains(self, ip: int) -> bool:
        if self.state == "body":
            return self.body_start <= ip <= self.spec.body_end
        if self.spec.catch_start is None or self.spec.catch_end is None:
            return False
        return self.spec.catch_start <= ip <= self.spec.catch_end


@dataclass
class _Frame:
    instructions: tuple[Instruction, ...]
    environment: Environment
    ip: int = 0
    stack: list[Any] = field(default_factory=list)
    is_function: bool = False
    return_type: str | None = None
    handlers: list[_Handler] = field(default_factory=list)
    pending: dict[int, tuple[_Handler, BaseException]] = field(default_factory=dict)
    base_environment: Environment | None = None
    module_path: Path | None = None
    previous_base_dir: Path | None = None
    module_exports: set[str] | None = None
    constructor_instance: Instance | None = None


class VMGenerator:
    def __init__(self, vm: VM, function: VMFunction, frame: _Frame):
        self.vm = vm
        self.function = function
        self.frame = frame
        self.finished = False
        self.started = False

    def next_value(self) -> Any:
        if self.finished:
            raise StopIteration
        self.started = True
        try:
            kind, payload = self.vm._execute_frames([self.frame], generator=self)
        except Exception:
            self.finished = True
            self.frame = None
            raise
        if kind == "yield":
            return payload
        self.finished = True
        self.frame = None
        if kind in {"return", "closed", "halt"}:
            raise StopIteration
        if kind == "error":
            raise payload
        raise IaRuntimeError("Échec du générateur")

    def close(self) -> None:
        if self.finished:
            return
        if not self.started:
            self.finished = True
            self.frame = None
            return
        try:
            self.vm._execute_frames([self.frame], generator=self, close=True)
        except Exception:
            self.finished = True
            self.frame = None
            raise
        self.finished = True
        self.frame = None


class _Iterator:
    def __init__(self, iterable: Any, line: int):
        self.iterator = None
        if isinstance(iterable, dict):
            self.values = list(iterable.keys())
        elif isinstance(iterable, SetValue):
            self.values = list(iterable.values)
        elif isinstance(iterable, VMGenerator):
            self.iterator = iterable
            self.values = None
        elif isinstance(iterable, (list, tuple, str)):
            self.values = iterable
        else:
            raise IaRuntimeError(
                f"Itération impossible sur cette valeur (ligne {line})"
            )
        self.index = 0

    def next_value(self) -> Any:
        if self.iterator is not None:
            return self.iterator.next_value()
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
        base_dir: str | Path | None = None,
        root_dir: str | Path | None = None,
    ):
        self.input_stream = sys.stdin if input_stream is None else input_stream
        self.prompt_stream = sys.stdout if prompt_stream is None else prompt_stream
        self.initial_base_dir = (
            Path(base_dir).resolve() if base_dir is not None else Path.cwd().resolve()
        )
        self.root_dir = (
            Path(root_dir).resolve() if root_dir is not None else self.initial_base_dir
        )
        self.base_dir = self.initial_base_dir
        self.output: list[str] = []
        self.globals = Environment()
        self.module_cache: dict[Path, dict[str, Any]] = {}
        self.standard_module_cache: dict[str, dict[str, Any]] = {}
        self.loading_modules: set[Path] = set()
        self._stdlib_interpreter: Interpreter | None = None
        self._steps_remaining: int | None = None

    def run(self, program: CompiledProgram, max_steps: int | None = None) -> list[str]:
        if max_steps is not None and max_steps <= 0:
            raise ValueError("Le budget d’exécution doit être strictement positif")
        self._steps_remaining = max_steps
        self.output = []
        self.globals = Environment()
        self.base_dir = self.initial_base_dir
        self.module_cache = {}
        self.standard_module_cache = {}
        self.loading_modules = set()
        self._stdlib_interpreter = Interpreter(
            base_dir=self.root_dir, root_dir=self.root_dir
        )
        self.exception_class = self._create_exception_class()
        self._install_builtins()
        frames = [
            _Frame(program.instructions, self.globals, base_environment=self.globals)
        ]
        self._execute_frames(frames)
        return list(self.output)

    def _tick(self) -> None:
        if self._steps_remaining is None:
            return
        if self._steps_remaining <= 0:
            raise IaRuntimeError("Budget d’exécution dépassé")
        self._steps_remaining -= 1

    def _execute_frames(
        self,
        frames: list[_Frame],
        generator: VMGenerator | None = None,
        close: bool = False,
    ) -> tuple[str, Any]:
        while frames:
            if close and generator is not None:
                close = False
                self._handle_exception(GeneratorClosed(), frames, generator)
                if not frames:
                    return ("closed", None)
                continue
            frame = frames[-1]
            if frame.ip >= len(frame.instructions):
                if frame.is_function and frame.return_type not in {None, "none"}:
                    line = frame.instructions[-1].line if frame.instructions else 0
                    self._check_type(None, frame.return_type, line)
                result = frame.constructor_instance
                frames.pop()
                if generator is not None and not frames:
                    return ("return", result)
                if frames:
                    frames[-1].stack.append(result)
                continue
            self._tick()
            instruction = frame.instructions[frame.ip]
            frame.ip += 1
            try:
                opcode = instruction.opcode
                if opcode == "HALT":
                    if frame.module_path is not None:
                        self._finish_module(frame, frames)
                        continue
                    if generator is not None and frame is generator.frame:
                        return ("return", None)
                    return ("halt", None)
                if opcode == "CONSTANT":
                    frame.stack.append(instruction.arg)
                elif opcode == "FUNCTION":
                    if not isinstance(instruction.arg, CompiledFunction):
                        raise IaRuntimeError("Fonction bytecode invalide")
                    frame.stack.append(VMFunction(instruction.arg, frame.environment))
                elif opcode == "CLASS":
                    frame.stack.append(self._create_class(frame, instruction))
                elif opcode == "INTERFACE":
                    spec = instruction.arg
                    frame.stack.append(
                        InterfaceValue(spec.name, dict(spec.methods))
                    )
                elif opcode == "SUPER":
                    frame.stack.append(self._super(frame, instruction.line))
                elif opcode == "GET_VAR":
                    frame.stack.append(frame.environment.get(instruction.arg, instruction.line))
                elif opcode == "IMPORT":
                    self._import_module(frame, instruction, frames)
                elif opcode == "EXPORT":
                    self._export(frame, instruction.arg, instruction.line)
                elif opcode == "DEFINE_VAR":
                    frame.environment.define(instruction.arg, frame.stack.pop())
                elif opcode == "SET_VAR":
                    frame.environment.assign(
                        instruction.arg, frame.stack.pop(), instruction.line
                    )
                elif opcode == "CHECK_TYPE":
                    self._check_type(frame.stack[-1], instruction.arg, instruction.line)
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
                elif opcode == "APPEND":
                    self._append(
                        frame.environment, instruction.arg, frame.stack.pop(), instruction.line
                    )
                elif opcode == "DICT_APPEND":
                    value = frame.stack.pop()
                    key = frame.stack.pop()
                    self._dictionary_append(
                        frame.environment, instruction.arg, key, value, instruction.line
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
                elif opcode == "GET_PROPERTY":
                    object_value = frame.stack.pop()
                    frame.stack.append(
                        self._get_property(object_value, instruction.arg, instruction.line)
                    )
                elif opcode == "SET_PROPERTY":
                    object_value = frame.stack.pop()
                    value = frame.stack.pop()
                    self._set_property(
                        object_value, instruction.arg, value, instruction.line
                    )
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
                elif opcode == "PUSH_HANDLER":
                    frame.handlers.append(
                        _Handler(
                            instruction.arg,
                            frame.environment,
                            len(frame.stack),
                            frame.ip,
                        )
                    )
                elif opcode == "POP_HANDLER":
                    self._pop_handler(frame, instruction.arg)
                elif opcode == "END_FINALLY":
                    self._end_finally(frame, instruction.arg)
                elif opcode == "THROW":
                    raise ThrowSignal(frame.stack.pop())
                elif opcode == "BREAK":
                    raise _ControlSignal("BREAK", instruction.arg)
                elif opcode == "CONTINUE":
                    raise _ControlSignal("CONTINUE", instruction.arg)
                elif opcode == "YIELD":
                    if generator is None or frame is not generator.frame:
                        raise IaRuntimeError(
                            f"'yield' hors d’un générateur (ligne {instruction.line})"
                        )
                    value = frame.stack.pop()
                    return ("yield", value)
                elif opcode == "RETURN":
                    value = frame.stack.pop()
                    if frame.return_type is not None:
                        self._check_type(value, frame.return_type, instruction.line)
                    raise ReturnSignal(value)
                else:
                    raise IaRuntimeError(f"Instruction VM inconnue '{opcode}'")
            except (ThrowSignal, ReturnSignal, _ControlSignal, IaRuntimeError, GeneratorClosed) as error:
                self._handle_exception(error, frames, generator)
                if generator is not None and not frames:
                    if isinstance(error, GeneratorClosed):
                        return ("closed", None)
                    return ("return", getattr(self, "_last_return", None))
        return ("halt", None)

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

    def _append(
        self, environment: Environment, name: str, value: Any, line: int
    ) -> None:
        target = environment.get(name, line)
        if not isinstance(target, list):
            raise IaRuntimeError(f"Cible d’append invalide (ligne {line})")
        target.append(value)

    def _dictionary_append(
        self,
        environment: Environment,
        name: str,
        key: Any,
        value: Any,
        line: int,
    ) -> None:
        target = environment.get(name, line)
        if not isinstance(target, dict):
            raise IaRuntimeError(f"Cible de dictionnaire invalide (ligne {line})")
        try:
            target[key] = value
        except TypeError as error:
            raise IaRuntimeError(
                f"Clé de dictionnaire non hachable (ligne {line})"
            ) from error

    def _check_type(self, value: Any, type_name: str, line: int) -> None:
        if type_name == "int":
            valid = isinstance(value, int) and not isinstance(value, bool)
        elif type_name == "float":
            valid = self._is_number(value)
        elif type_name == "string":
            valid = isinstance(value, str)
        elif type_name == "bool":
            valid = isinstance(value, bool)
        elif type_name == "array":
            valid = isinstance(value, list)
        elif type_name == "tuple":
            valid = isinstance(value, tuple)
        elif type_name == "set":
            valid = isinstance(value, SetValue)
        elif type_name == "generator":
            valid = isinstance(value, (GeneratorValue, VMGenerator))
        elif type_name == "dictionary":
            valid = isinstance(value, dict)
        elif type_name == "none":
            valid = value is None
        elif type_name == "function":
            valid = isinstance(value, (VMFunction, Builtin, Function, BoundMethod))
        elif type_name == "class":
            valid = isinstance(value, ClassValue)
        elif type_name == "interface":
            valid = isinstance(value, InterfaceValue)
        elif type_name == "object":
            valid = isinstance(value, Instance)
        else:
            raise IaRuntimeError(f"Type inconnu '{type_name}' (ligne {line})")
        if not valid:
            raise IaRuntimeError(
                f"Type incompatible: attendu '{type_name}', obtenu "
                f"'{self._type_name(value)}' (ligne {line})"
            )

    def _type_name(self, value: Any) -> str:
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
        if isinstance(value, SetValue):
            return "set"
        if isinstance(value, (GeneratorValue, VMGenerator)):
            return "generator"
        if isinstance(value, dict):
            return "dictionary"
        if isinstance(value, ClassValue):
            return "class"
        if isinstance(value, InterfaceValue):
            return "interface"
        if isinstance(value, SuperValue):
            return "super"
        if isinstance(value, Instance):
            return "object"
        if isinstance(value, (VMFunction, Builtin, Function, BoundMethod)):
            return "function"
        return "unknown"

    def _create_class(self, frame: _Frame, instruction: Instruction) -> ClassValue:
        spec = instruction.arg
        if not isinstance(spec, ClassSpec):
            raise IaRuntimeError("Déclaration de classe invalide")
        interfaces = []
        for _ in range(spec.interface_count):
            value = frame.stack.pop()
            if not isinstance(value, InterfaceValue):
                raise IaRuntimeError(
                    f"L’interface attendue est invalide (ligne {instruction.line})"
                )
            interfaces.append(value)
        interfaces.reverse()
        superclass = frame.stack.pop()
        if superclass is not None and not isinstance(superclass, ClassValue):
            raise IaRuntimeError(
                f"La superclasse doit être une classe (ligne {instruction.line})"
            )
        all_interfaces = list(superclass.interfaces) if superclass is not None else []
        all_interfaces.extend(interfaces)
        klass = ClassValue(
            spec.name,
            superclass,
            {},
            spec.is_abstract,
            tuple(all_interfaces),
        )
        methods = {
            name: VMFunction(definition, frame.environment, owner=klass)
            for name, definition in spec.methods.items()
        }
        klass.methods = methods
        signature_names = set(spec.signatures)
        if signature_names.intersection(methods):
            raise IaRuntimeError(
                f"Méthode définie plusieurs fois (ligne {instruction.line})"
            )
        abstract_names = signature_names
        if superclass is not None:
            abstract_names.update(superclass.abstract_methods)
        abstract_names.difference_update(methods.keys())
        klass.abstract_methods = tuple(sorted(abstract_names))
        if not spec.is_abstract and klass.abstract_methods:
            raise IaRuntimeError(
                f"La classe '{klass.name}' doit implémenter "
                f"{', '.join(klass.abstract_methods)} (ligne {instruction.line})"
            )
        for interface in all_interfaces:
            self._validate_interface(
                klass, interface, instruction.line, spec.is_abstract
            )
        return klass

    def _validate_interface(
        self,
        klass: ClassValue,
        interface: InterfaceValue,
        line: int,
        allow_missing: bool,
    ) -> None:
        for name, signature in interface.methods.items():
            method = self._find_method(klass, name)
            if method is None:
                if allow_missing:
                    continue
                raise IaRuntimeError(
                    f"La classe '{klass.name}' n’implémente pas '{name}' "
                    f"de l’interface '{interface.name}' (ligne {line})"
                )
            if len(method.definition.parameters) != len(signature.parameters):
                raise IaRuntimeError(
                    f"Signature incompatible pour '{name}' dans '{klass.name}' "
                    f"(ligne {line})"
                )

    def _find_method(self, klass: ClassValue, name: str) -> VMFunction | None:
        current: ClassValue | None = klass
        while current is not None:
            method = current.methods.get(name)
            if method is not None:
                return method
            current = current.superclass
        return None

    def _super(self, frame: _Frame, line: int) -> SuperValue:
        try:
            instance = frame.environment.get("this", line)
            owner = frame.environment.get("__owner", line)
        except IaRuntimeError as error:
            raise IaRuntimeError(f"'super' hors d’une méthode (ligne {line})") from error
        if (
            not isinstance(instance, Instance)
            or not isinstance(owner, ClassValue)
            or owner.superclass is None
        ):
            raise IaRuntimeError(f"'super' sans superclasse (ligne {line})")
        return SuperValue(instance, owner)

    def _start_function(
        self,
        function: VMFunction,
        arguments: list[Any],
        line: int,
        frames: list[_Frame],
        instance: Instance | None = None,
        owner: ClassValue | None = None,
        constructor_instance: Instance | None = None,
    ) -> None:
        expected = len(function.definition.parameters)
        if len(arguments) != expected:
            raise IaRuntimeError(
                f"La fonction '{function.name}' attend {expected} "
                f"argument(s), reçu {len(arguments)} (ligne {line})"
            )
        environment = Environment(function.closure)
        if instance is not None:
            environment.define("this", instance)
        if owner is not None:
            environment.define("__owner", owner)
        for index, (name, value) in enumerate(
            zip(function.definition.parameters, arguments)
        ):
            if index < len(function.definition.parameter_types):
                type_name = function.definition.parameter_types[index]
                if type_name is not None:
                    self._check_type(value, type_name, line)
            environment.define(name, value)
        frame = _Frame(
            function.definition.instructions,
            environment,
            is_function=True,
            return_type=function.definition.return_type,
            base_environment=environment,
            constructor_instance=constructor_instance,
        )
        if function.definition.is_generator:
            frames[-1].stack.append(VMGenerator(self, function, frame))
        else:
            frames.append(frame)

    def _construct(
        self,
        klass: ClassValue,
        arguments: list[Any],
        line: int,
        frame: _Frame,
        frames: list[_Frame],
    ) -> None:
        if klass.is_abstract or klass.abstract_methods:
            raise IaRuntimeError(
                f"La classe abstraite '{klass.name}' ne peut pas être instanciée "
                f"(ligne {line})"
            )
        instance = Instance(klass, {})
        initializer = self._find_method(klass, "init")
        if initializer is None:
            if arguments:
                raise IaRuntimeError(
                    f"La classe '{klass.name}' n’a pas de constructeur (ligne {line})"
                )
            frame.stack.append(instance)
            return
        self._start_function(
            initializer,
            arguments,
            line,
            frames,
            instance=instance,
            owner=initializer.owner,
            constructor_instance=instance,
        )

    def _invoke_super(
        self,
        callee: SuperValue,
        arguments: list[Any],
        line: int,
        frame: _Frame,
        frames: list[_Frame],
    ) -> None:
        parent = callee.owner.superclass
        if parent is None:
            raise IaRuntimeError(f"Pas de superclasse à appeler (ligne {line})")
        initializer = self._find_method(parent, "init")
        if initializer is None:
            if arguments:
                raise IaRuntimeError(
                    f"La superclasse '{parent.name}' n’a pas de constructeur "
                    f"(ligne {line})"
                )
            frame.stack.append(None)
            return
        self._start_function(
            initializer,
            arguments,
            line,
            frames,
            instance=callee.instance,
            owner=initializer.owner,
        )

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
        if isinstance(callee, ClassValue):
            self._construct(callee, arguments, instruction.line, frame, frames)
            return
        if isinstance(callee, SuperValue):
            self._invoke_super(callee, arguments, instruction.line, frame, frames)
            return
        if isinstance(callee, BoundMethod):
            self._start_function(
                callee.function,
                arguments,
                instruction.line,
                frames,
                instance=callee.instance,
                owner=callee.function.owner,
            )
            return
        if isinstance(callee, VMFunction):
            self._start_function(callee, arguments, instruction.line, frames)
            return
        if isinstance(callee, Builtin):
            frame.stack.append(callee.function(arguments, instruction.line))
            return
        raise IaRuntimeError(f"Appel non callable (ligne {instruction.line})")

    def _invoke_value(self, callee: Any, arguments: list[Any], line: int) -> Any:
        caller = _Frame(
            (Instruction("HALT", None, line),), Environment(self.globals)
        )
        caller.stack.extend([callee, *arguments])
        frames = [caller]
        try:
            self._call(caller, Instruction("CALL", len(arguments), line), frames)
            kind, payload = self._execute_frames(frames)
        except IaRuntimeError as error:
            if isinstance(error.__cause__, ThrowSignal):
                raise error.__cause__
            raise
        if kind == "error":
            raise payload
        if kind != "halt" or not caller.stack:
            raise IaRuntimeError(f"Échec de l’appel de fonction (ligne {line})")
        return caller.stack.pop()

    def _handle_exception(
        self,
        error: BaseException,
        frames: list[_Frame],
        generator: VMGenerator | None = None,
    ) -> None:
        while frames:
            frame = frames[-1]
            current_ip = max(0, frame.ip - 1)
            handler = next(
                (item for item in reversed(frame.handlers) if item.contains(current_ip)),
                None,
            )
            if handler is not None:
                self._enter_handler(frame, handler, error, frames, generator)
                return
            frame.pending.clear()
            if isinstance(error, ReturnSignal):
                if frame.is_function and (len(frames) > 1 or generator is not None):
                    result = (
                        frame.constructor_instance
                        if frame.constructor_instance is not None
                        else error.value
                    )
                    frames.pop()
                    self._last_return = result
                    if frames:
                        frames[-1].stack.append(result)
                    return
                raise error
            if isinstance(error, _ControlSignal):
                self._perform_control(frame, error)
                return
            if len(frames) > 1:
                if frame.module_path is not None:
                    self._cleanup_module(frame)
                frames.pop()
                continue
            if isinstance(error, GeneratorClosed) and generator is not None:
                frames.clear()
                return
            if isinstance(error, ThrowSignal):
                raise IaRuntimeError(
                    f"Exception non capturée: {format_value(error.value)}"
                ) from error
            raise error

    def _enter_handler(
        self,
        frame: _Frame,
        handler: _Handler,
        error: BaseException,
        frames: list[_Frame],
        generator: VMGenerator | None = None,
    ) -> None:
        spec = handler.spec
        if (
            handler.state == "body"
            and isinstance(error, (ThrowSignal, IaRuntimeError))
            and spec.catch_start is not None
        ):
            handler.state = "catch"
            self._restore_handler(frame, handler)
            frame.ip = spec.catch_start
            frame.stack.append(
                error.value if isinstance(error, ThrowSignal) else str(error)
            )
            return
        if spec.finally_start is not None:
            frame.handlers.remove(handler)
            self._restore_handler(frame, handler)
            frame.pending[id(spec)] = (handler, error)
            frame.ip = spec.finally_start
            return
        frame.handlers.remove(handler)
        self._handle_exception(error, frames, generator)

    @staticmethod
    def _restore_handler(frame: _Frame, handler: _Handler) -> None:
        frame.environment = handler.environment
        if len(frame.stack) > handler.stack_depth:
            del frame.stack[handler.stack_depth:]

    def _pop_handler(self, frame: _Frame, spec: TrySpec) -> None:
        handler = next(
            (item for item in reversed(frame.handlers) if item.spec is spec), None
        )
        if handler is None:
            raise IaRuntimeError("Handler de try introuvable")
        frame.handlers.remove(handler)
        self._restore_handler(frame, handler)
        frame.pending.pop(id(spec), None)
        if spec.finally_start is not None:
            frame.ip = spec.finally_start
        else:
            frame.ip = spec.end_ip

    def _end_finally(self, frame: _Frame, spec: TrySpec) -> None:
        pending = frame.pending.get(id(spec))
        if pending is not None:
            del frame.pending[id(spec)]
            raise pending[1]
        frame.ip = spec.end_ip

    @staticmethod
    def _perform_control(frame: _Frame, error: _ControlSignal) -> None:
        spec = error.spec
        if spec.iterator:
            if not frame.stack:
                raise IaRuntimeError("Itérateur de boucle introuvable")
            frame.stack.pop()
        base = frame.base_environment or frame.environment
        depth = 0
        environment = frame.environment
        while environment is not base:
            if environment.enclosing is None:
                raise IaRuntimeError("Sortie de scope impossible")
            depth += 1
            environment = environment.enclosing
        steps = depth - spec.target_depth
        if steps < 0:
            raise IaRuntimeError("Profondeur de scope invalide")
        for _ in range(steps):
            if frame.environment.enclosing is None:
                raise IaRuntimeError("Sortie de scope impossible")
            frame.environment = frame.environment.enclosing
        frame.ip = spec.target

    def _format(self, value: Any) -> str:
        if isinstance(value, VMGenerator):
            return f"<generator {value.function.name}>"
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
        if isinstance(value, (VMFunction, VMGenerator, list, tuple, dict, SetValue)):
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
        identity_types = (
            Function,
            VMFunction,
            Builtin,
            ClassValue,
            Instance,
            BoundMethod,
            GeneratorValue,
            VMGenerator,
            InterfaceValue,
            SuperValue,
        )
        if isinstance(left, identity_types) or isinstance(right, identity_types):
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

    def _get_property(self, object_value: Any, name: str, line: int) -> Any:
        if isinstance(object_value, SuperValue):
            parent = object_value.owner.superclass
            method = self._find_method(parent, name) if parent is not None else None
            if method is None:
                raise IaRuntimeError(
                    f"Méthode super '{name}' introuvable (ligne {line})"
                )
            return BoundMethod(object_value.instance, method)
        if isinstance(object_value, Instance):
            if name in object_value.fields:
                return object_value.fields[name]
            method = self._find_method(object_value.klass, name)
            if method is not None:
                return BoundMethod(object_value, method)
            raise IaRuntimeError(f"Propriété inconnue '{name}' (ligne {line})")
        if isinstance(object_value, dict):
            if name not in object_value:
                raise IaRuntimeError(f"Clé inconnue '{name}' (ligne {line})")
            return object_value[name]
        raise IaRuntimeError(f"Propriété inaccessible (ligne {line})")

    def _set_property(
        self, object_value: Any, name: str, value: Any, line: int
    ) -> None:
        if isinstance(object_value, Instance):
            object_value.fields[name] = value
            return
        if isinstance(object_value, dict):
            object_value[name] = value
            return
        raise IaRuntimeError(f"Affectation de propriété impossible (ligne {line})")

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

    def _create_exception_class(self) -> ClassValue:
        instructions = (
            Instruction("GET_VAR", "message", 0),
            Instruction("GET_VAR", "this", 0),
            Instruction("SET_PROPERTY", "message", 0),
            Instruction("CONSTANT", None, 0),
            Instruction("RETURN", None, 0),
        )
        definition = CompiledFunction("init", ("message",), instructions)
        klass = ClassValue("Exception", None, {})
        klass.methods["init"] = VMFunction(definition, self.globals, owner=klass)
        return klass

    def _install_builtins(self, environment: Environment | None = None) -> None:
        builtins = {
            "len": Builtin("len", self._builtin_len),
            "set": Builtin("set", self._builtin_set),
            "tuple": Builtin("tuple", self._builtin_tuple),
            "add": Builtin("add", self._builtin_add),
            "remove": Builtin("remove", self._builtin_remove),
            "contains": Builtin("contains", self._builtin_contains),
            "join": Builtin("join", self._builtin_join),
            "map": Builtin("map", self._builtin_map),
            "filter": Builtin("filter", self._builtin_filter),
            "reduce": Builtin("reduce", self._builtin_reduce),
            "unique": Builtin("unique", self._builtin_unique),
            "next": Builtin("next", self._builtin_next),
            "close": Builtin("close", self._builtin_close),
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
        target = self.globals if environment is None else environment
        if self._stdlib_interpreter is not None:
            for name, value in self._stdlib_interpreter.globals.values.items():
                if name not in builtins and isinstance(value, Builtin):
                    target.define(name, value)
        for name, builtin in builtins.items():
            target.define(name, builtin)
        target.define("Exception", self.exception_class)

    def _load_standard_module(self, name: str) -> dict[str, Any]:
        if name in self.standard_module_cache:
            return self.standard_module_cache[name]
        if name not in {"json", "files", "regex", "dates", "math"}:
            raise IaRuntimeError(f"Module standard inconnu '{name}'")
        if self._stdlib_interpreter is None:
            self._stdlib_interpreter = Interpreter(
                base_dir=self.root_dir, root_dir=self.root_dir
            )
        module = self._stdlib_interpreter._load_standard_module(name)
        self.standard_module_cache[name] = module
        return module

    def _import_module(
        self, frame: _Frame, instruction: Instruction, frames: list[_Frame]
    ) -> None:
        name = instruction.arg
        if name in {"json", "files", "regex", "dates", "math"}:
            frame.stack.append(self._load_standard_module(name))
            return
        candidate = (self.base_dir / name).resolve()
        try:
            candidate.relative_to(self.root_dir)
        except ValueError as error:
            raise IaRuntimeError(
                f"Le module '{name}' est hors du projet (ligne {instruction.line})"
            ) from error
        if candidate in self.module_cache:
            frame.stack.append(self.module_cache[candidate])
            return
        if candidate in self.loading_modules:
            raise IaRuntimeError(
                f"Import circulaire détecté pour '{name}' (ligne {instruction.line})"
            )
        try:
            source = candidate.read_text(encoding="utf-8")
        except OSError as error:
            raise IaRuntimeError(
                f"Impossible de lire le module '{name}' (ligne {instruction.line})"
            ) from error
        program = compile_program(Parser(Lexer(source).tokenize()).parse())
        module_environment = Environment()
        self._install_builtins(module_environment)
        previous_base = self.base_dir
        self.loading_modules.add(candidate)
        self.base_dir = candidate.parent
        frames.append(
            _Frame(
                program.instructions,
                module_environment,
                base_environment=module_environment,
                module_path=candidate,
                previous_base_dir=previous_base,
                module_exports=set(),
            )
        )

    @staticmethod
    def _export(frame: _Frame, name: str, line: int) -> None:
        if frame.module_exports is None:
            raise IaRuntimeError(f"'export' hors d’un module (ligne {line})")
        frame.module_exports.add(name)

    def _finish_module(self, frame: _Frame, frames: list[_Frame]) -> None:
        path = frame.module_path
        if path is None:
            raise IaRuntimeError("Module invalide")
        module_environment = frame.base_environment or frame.environment
        try:
            exports = {}
            for name in frame.module_exports or set():
                if name not in module_environment.values:
                    raise IaRuntimeError(f"L’export '{name}' doit être au niveau du module")
                exports[name] = module_environment.values[name]
        except IaRuntimeError:
            self._cleanup_module(frame)
            frames.pop()
            raise
        self._cleanup_module(frame)
        self.module_cache[path] = exports
        frames.pop()
        frames[-1].stack.append(exports)

    def _cleanup_module(self, frame: _Frame) -> None:
        if frame.previous_base_dir is not None:
            self.base_dir = frame.previous_base_dir
        if frame.module_path is not None:
            self.loading_modules.discard(frame.module_path)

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
        if isinstance(value, VMGenerator):
            result = []
            while True:
                try:
                    result.append(value.next_value())
                except StopIteration:
                    return result
        if isinstance(value, GeneratorValue):
            return list(value)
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

    def _builtin_next(self, arguments: list[Any], line: int) -> Any:
        self._arity("next", arguments, line, 1)
        generator = arguments[0]
        if not isinstance(generator, (VMGenerator, GeneratorValue)):
            raise IaRuntimeError(f"'next' attend un générateur (ligne {line})")
        try:
            return generator.next_value()
        except StopIteration as error:
            raise IaRuntimeError(f"Générateur épuisé (ligne {line})") from error

    def _builtin_close(self, arguments: list[Any], line: int) -> None:
        self._arity("close", arguments, line, 1)
        generator = arguments[0]
        if not isinstance(generator, (VMGenerator, GeneratorValue)):
            raise IaRuntimeError(f"'close' attend un générateur (ligne {line})")
        generator.close()
        return None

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
        if len(arguments) == 1:
            start, stop, step = 0, arguments[0], 1
        elif len(arguments) == 2:
            start, stop = arguments
            step = 1
        else:
            start, stop, step = arguments
        if step == 0:
            raise IaRuntimeError(f"Le pas de 'range' ne peut pas être zéro (ligne {line})")
        values = range(start, stop, step)
        try:
            size = len(values)
        except OverflowError as error:
            raise IaRuntimeError(f"'range' est trop grand (ligne {line})") from error
        if size > 100000:
            raise IaRuntimeError(
                f"'range' est limité à 100000 éléments (ligne {line})"
            )
        return list(values)

    def _builtin_push(self, arguments: list[Any], line: int) -> None:
        self._arity("push", arguments, line, 2)
        if not isinstance(arguments[0], list):
            raise IaRuntimeError(f"'push' attend un tableau (ligne {line})")
        arguments[0].append(arguments[1])
        return None

    def _builtin_pop(self, arguments: list[Any], line: int) -> Any:
        self._arity("pop", arguments, line, 1)
        if not isinstance(arguments[0], list):
            raise IaRuntimeError(f"'pop' attend un tableau (ligne {line})")
        if not arguments[0]:
            raise IaRuntimeError(f"'pop' sur un tableau vide (ligne {line})")
        return arguments[0].pop()

    def _builtin_join(self, arguments: list[Any], line: int) -> str:
        self._arity("join", arguments, line, 2)
        values, separator = arguments
        if not isinstance(values, list):
            raise IaRuntimeError(f"'join' attend un tableau (ligne {line})")
        if not isinstance(separator, str):
            raise IaRuntimeError(f"'join' attend une chaîne (ligne {line})")
        return separator.join(self._format(value) for value in values)

    def _require_vm_callable(self, value: Any, line: int) -> None:
        if not isinstance(
            value, (VMFunction, Builtin, ClassValue, BoundMethod, SuperValue)
        ):
            raise IaRuntimeError(f"Fonction attendue (ligne {line})")

    def _builtin_map(self, arguments: list[Any], line: int) -> list[Any]:
        self._arity("map", arguments, line, 2)
        function, values = arguments
        self._require_vm_callable(function, line)
        if not isinstance(values, list):
            raise IaRuntimeError(f"'map' attend un tableau (ligne {line})")
        return [self._invoke_value(function, [value], line) for value in values]

    def _builtin_filter(self, arguments: list[Any], line: int) -> list[Any]:
        self._arity("filter", arguments, line, 2)
        function, values = arguments
        self._require_vm_callable(function, line)
        if not isinstance(values, list):
            raise IaRuntimeError(f"'filter' attend un tableau (ligne {line})")
        result = []
        for value in values:
            if is_truthy(self._invoke_value(function, [value], line)):
                result.append(value)
        return result

    def _builtin_reduce(self, arguments: list[Any], line: int) -> Any:
        self._arity("reduce", arguments, line, 2, 3)
        function, values = arguments[0], arguments[1]
        self._require_vm_callable(function, line)
        if not isinstance(values, list):
            raise IaRuntimeError(f"'reduce' attend un tableau (ligne {line})")
        if len(arguments) == 2:
            if not values:
                raise IaRuntimeError(
                    f"'reduce' sur un tableau vide sans valeur initiale (ligne {line})"
                )
            accumulator = values[0]
            items = values[1:]
        else:
            accumulator = arguments[2]
            items = values
        for value in items:
            accumulator = self._invoke_value(
                function, [accumulator, value], line
            )
        return accumulator

    def _builtin_tuple(self, arguments: list[Any], line: int) -> tuple[Any, ...]:
        self._arity("tuple", arguments, line, 0, 1)
        if not arguments:
            return ()
        return tuple(self._iterable_to_list(arguments[0], "tuple", line))

    def _builtin_unique(self, arguments: list[Any], line: int) -> list[Any]:
        self._arity("unique", arguments, line, 1)
        if not isinstance(arguments[0], list):
            raise IaRuntimeError(f"'unique' attend un tableau (ligne {line})")
        result = []
        for value in arguments[0]:
            if not any(self._equal(value, existing) for existing in result):
                result.append(value)
        return result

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
        if isinstance(value, (GeneratorValue, VMGenerator)):
            return "generator"
        if isinstance(value, ClassValue):
            return "class"
        if isinstance(value, InterfaceValue):
            return "interface"
        if isinstance(value, SuperValue):
            return "super"
        if isinstance(value, Instance):
            return "object"
        if isinstance(value, Builtin):
            return "builtin"
        if isinstance(value, (VMFunction, Function, BoundMethod)):
            return "function"
        return "unknown"
