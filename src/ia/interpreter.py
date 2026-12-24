from __future__ import annotations

import json as pyjson
import math as pymath
import queue
import re as pyre
import sys
import threading
from dataclasses import dataclass, fields, is_dataclass
from datetime import date as pydate
from datetime import datetime as pydatetime
from datetime import timedelta as pytimedelta
from datetime import timezone as pytimezone
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, TextIO

from . import nodes
from .errors import IaRuntimeError
from .lexer import Lexer
from .parser import Parser
from . import regex_runner

if TYPE_CHECKING:
    from .debugger import Debugger


class Environment:
    def __init__(self, enclosing: Environment | None = None):
        self.values: dict[str, Any] = {}
        self.enclosing = enclosing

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


def format_value(value: Any) -> str:
    if value is None:
        return "none"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "[" + ", ".join(format_repr(item) for item in value) + "]"
    if isinstance(value, tuple):
        if not value:
            return "()"
        items = ", ".join(format_repr(item) for item in value)
        if len(value) == 1:
            items += ","
        return "(" + items + ")"
    if isinstance(value, dict):
        return "{" + ", ".join(
            f"{format_repr(key)}: {format_repr(item)}"
            for key, item in value.items()
        ) + "}"
    if isinstance(value, SetValue):
        if not value.values:
            return "set()"
        return "{" + ", ".join(format_repr(item) for item in value.values) + "}"
    if isinstance(value, GeneratorValue):
        return f"<generator {value.function.name}>"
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
                return f"{value.klass.name}: {format_value(message)}"
            return value.klass.name
        return f"<{value.klass.name} instance>"
    if isinstance(value, BoundMethod):
        return f"<method {value.function.name}>"
    return str(value)


def format_repr(value: Any) -> str:
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        escaped = escaped.replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
        return f'"{escaped}"'
    return format_value(value)


class Interpreter:
    def __init__(
        self,
        input_stream: TextIO | None = None,
        prompt_stream: TextIO | None = None,
        base_dir: str | Path | None = None,
        root_dir: str | Path | None = None,
        trace_stream: TextIO | None = None,
        debugger: Debugger | None = None,
    ):
        self.input_stream = sys.stdin if input_stream is None else input_stream
        self.prompt_stream = sys.stdout if prompt_stream is None else prompt_stream
        self.trace_stream = trace_stream
        self.debugger = debugger
        self.initial_base_dir = Path(base_dir).resolve() if base_dir is not None else Path.cwd().resolve()
        self.root_dir = Path(root_dir).resolve() if root_dir is not None else self.initial_base_dir
        self.base_dir = self.initial_base_dir
        self.module_cache: dict[Path, dict[str, Any]] = {}
        self.standard_module_cache: dict[str, dict[str, Any]] = {}
        self.loading_modules: set[Path] = set()
        self.export_stack: list[set[str]] = []
        self.globals = Environment()
        self.exception_class = self._create_exception_class()
        self.output: list[str] = []
        self._trace_lock = threading.Lock()
        self._budget_lock = threading.Lock()
        self._steps_remaining: int | None = None
        self._local = threading.local()
        self.function_depth = 0
        self.loop_depth = 0
        self._install_builtins()

    @property
    def function_depth(self) -> int:
        return getattr(self._local, "function_depth", 0)

    @function_depth.setter
    def function_depth(self, value: int) -> None:
        self._local.function_depth = value

    @property
    def loop_depth(self) -> int:
        return getattr(self._local, "loop_depth", 0)

    @loop_depth.setter
    def loop_depth(self, value: int) -> None:
        self._local.loop_depth = value

    @property
    def call_stack(self) -> list[tuple[str, int]]:
        if not hasattr(self._local, "call_stack"):
            self._local.call_stack = []
        return self._local.call_stack

    def _define_function(
        self, statement: nodes.FunctionDeclaration, environment: Environment
    ) -> None:
        environment.define(
            statement.name,
            Function(
                statement.name,
                statement.parameters,
                statement.body,
                environment,
                statement.parameter_types,
                statement.return_type,
            ),
        )

    def _hoist_functions(
        self, statements: list[nodes.Statement], environment: Environment
    ) -> None:
        for statement in statements:
            declaration = (
                statement.declaration
                if isinstance(statement, nodes.ExportStatement)
                else statement
            )
            if isinstance(declaration, nodes.FunctionDeclaration):
                self._define_function(declaration, environment)

    def interpret(
        self, statements: list[nodes.Statement], max_steps: int | None = None
    ) -> list[str]:
        if max_steps is not None and max_steps <= 0:
            raise ValueError("Le budget d’exécution doit être strictement positif")
        self._steps_remaining = max_steps
        self.globals = Environment()
        self.exception_class = self._create_exception_class()
        self.output = []
        self.function_depth = 0
        self.loop_depth = 0
        self.call_stack.clear()
        self.base_dir = self.initial_base_dir
        self.module_cache = {}
        self.standard_module_cache = {}
        self.loading_modules = set()
        self.export_stack = []
        self._install_builtins()
        try:
            self._hoist_functions(statements, self.globals)
            for statement in statements:
                self._execute(statement, self.globals)
        except ThrowSignal as signal:
            raise IaRuntimeError(
                f"Exception non capturée: {format_value(signal.value)}"
            ) from signal
        return list(self.output)

    def _create_exception_class(self) -> ClassValue:
        assignment = nodes.AssignStatement(
            nodes.GetPropertyExpression(
                nodes.Variable("this", 0), "message", 0
            ),
            nodes.Variable("message", 0),
            0,
        )
        initializer = Function(
            "init",
            ("message",),
            nodes.BlockStatement((assignment,), 0),
            self.globals,
        )
        klass = ClassValue("Exception", None, {"init": initializer})
        initializer.owner = klass
        return klass

    def _install_builtins(self, environment: Environment | None = None) -> None:
        builtins = {
            "len": Builtin("len", self._builtin_len),
            "input": Builtin("input", self._builtin_input),
            "abs": Builtin("abs", self._builtin_abs),
            "sum": Builtin("sum", self._builtin_sum),
            "min": Builtin("min", self._builtin_min),
            "max": Builtin("max", self._builtin_max),
            "sqrt": Builtin("sqrt", self._builtin_sqrt),
            "map": Builtin("map", self._builtin_map),
            "filter": Builtin("filter", self._builtin_filter),
            "reduce": Builtin("reduce", self._builtin_reduce),
            "sort": Builtin("sort", self._builtin_sort),
            "contains": Builtin("contains", self._builtin_contains),
            "split": Builtin("split", self._builtin_split),
            "join": Builtin("join", self._builtin_join),
            "replace": Builtin("replace", self._builtin_replace),
            "trim": Builtin("trim", self._builtin_trim),
            "lower": Builtin("lower", self._builtin_lower),
            "upper": Builtin("upper", self._builtin_upper),
            "zip": Builtin("zip", self._builtin_zip),
            "enumerate": Builtin("enumerate", self._builtin_enumerate),
            "reverse": Builtin("reverse", self._builtin_reverse),
            "unique": Builtin("unique", self._builtin_unique),
            "starts_with": Builtin("starts_with", self._builtin_starts_with),
            "ends_with": Builtin("ends_with", self._builtin_ends_with),
            "push": Builtin("push", self._builtin_push),
            "pop": Builtin("pop", self._builtin_pop),
            "range": Builtin("range", self._builtin_range),
            "set": Builtin("set", self._builtin_set),
            "tuple": Builtin("tuple", self._builtin_tuple),
            "add": Builtin("add", self._builtin_add),
            "remove": Builtin("remove", self._builtin_remove),
            "next": Builtin("next", self._builtin_next),
            "close": Builtin("close", self._builtin_close),
            "str": Builtin("str", self._builtin_str),
            "int": Builtin("int", self._builtin_int),
            "float": Builtin("float", self._builtin_float),
            "bool": Builtin("bool", self._builtin_bool),
            "keys": Builtin("keys", self._builtin_keys),
            "values": Builtin("values", self._builtin_values),
            "type": Builtin("type", self._builtin_type),
        }
        target = self.globals if environment is None else environment
        for name, builtin in builtins.items():
            target.define(name, builtin)
        target.define("Exception", self.exception_class)

    def _trace(self, statement: nodes.Statement) -> None:
        if self.trace_stream is None:
            return
        with self._trace_lock:
            self.trace_stream.write(
                f"--> ligne {statement.line} ({type(statement).__name__})\n"
            )
            self.trace_stream.flush()

    def _tick(self) -> None:
        if self._steps_remaining is None:
            return
        with self._budget_lock:
            if self._steps_remaining <= 0:
                raise IaRuntimeError("Budget d’exécution dépassé")
            self._steps_remaining -= 1

    def _execute(self, statement: nodes.Statement, environment: Environment) -> None:
        self._tick()
        self._trace(statement)
        if self.debugger is not None:
            self.debugger.before_statement(statement, environment, self.call_stack)
        if isinstance(statement, nodes.LetStatement):
            value = self._evaluate(statement.value, environment)
            if statement.type_annotation is not None:
                self._check_type(value, statement.type_annotation, statement.line)
            environment.define(statement.name, value)
            return
        if isinstance(statement, nodes.AssignStatement):
            value = self._evaluate(statement.value, environment)
            self._assign(statement.target, value, environment)
            return
        if isinstance(statement, nodes.ExpressionStatement):
            self._evaluate(statement.expression, environment)
            return
        if isinstance(statement, nodes.PrintStatement):
            value = self._evaluate(statement.value, environment)
            self.output.append(format_value(value))
            return
        if isinstance(statement, nodes.BlockStatement):
            self._execute_block(statement, environment)
            return
        if isinstance(statement, nodes.FunctionDeclaration):
            self._define_function(statement, environment)
            return
        if isinstance(statement, nodes.InterfaceDeclaration):
            environment.define(
                statement.name,
                InterfaceValue(
                    statement.name,
                    {method.name: method for method in statement.methods},
                ),
            )
            return
        if isinstance(statement, nodes.ClassDeclaration):
            superclass = None
            if statement.superclass is not None:
                superclass = self._evaluate(statement.superclass, environment)
                if not isinstance(superclass, ClassValue):
                    raise IaRuntimeError(
                        f"La superclasse doit être une classe (ligne {statement.line})"
                    )
            interfaces = list(superclass.interfaces) if superclass is not None else []
            for expression in statement.interfaces:
                interface = self._evaluate(expression, environment)
                if not isinstance(interface, InterfaceValue):
                    raise IaRuntimeError(
                        f"L’interface attendue est invalide (ligne {statement.line})"
                    )
                interfaces.append(interface)
            methods = {
                method.name: Function(
                    method.name,
                    method.parameters,
                    method.body,
                    environment,
                    method.parameter_types,
                    method.return_type,
                )
                for method in statement.methods
            }
            signature_names = {signature.name for signature in statement.signatures}
            if signature_names.intersection(methods):
                raise IaRuntimeError(
                    f"Méthode définie plusieurs fois (ligne {statement.line})"
                )
            klass = ClassValue(
                statement.name,
                superclass,
                methods,
                statement.is_abstract,
                tuple(interfaces),
            )
            for method in methods.values():
                method.owner = klass
            abstract_names = signature_names
            if superclass is not None:
                abstract_names.update(superclass.abstract_methods)
            abstract_names.difference_update(methods.keys())
            klass.abstract_methods = tuple(sorted(abstract_names))
            if not statement.is_abstract and klass.abstract_methods:
                raise IaRuntimeError(
                    f"La classe '{klass.name}' doit implémenter "
                    f"{', '.join(klass.abstract_methods)} (ligne {statement.line})"
                )
            for interface in interfaces:
                self._validate_interface(
                    klass, interface, statement.line, statement.is_abstract
                )
            environment.define(statement.name, klass)
            return
        if isinstance(statement, nodes.ExportStatement):
            if not self.export_stack:
                raise IaRuntimeError(
                    f"'export' hors d’un module (ligne {statement.line})"
                )
            self._execute(statement.declaration, environment)
            self.export_stack[-1].add(statement.declaration.name)
            return
        if isinstance(statement, nodes.IfStatement):
            condition = self._evaluate(statement.condition, environment)
            if is_truthy(condition):
                self._execute(statement.then_branch, environment)
            elif statement.else_branch is not None:
                self._execute(statement.else_branch, environment)
            return
        if isinstance(statement, nodes.WhileStatement):
            self._execute_while(statement, environment)
            return
        if isinstance(statement, nodes.ForStatement):
            self._execute_for(statement, environment)
            return
        if isinstance(statement, nodes.ForInStatement):
            self._execute_for_in(statement, environment)
            return
        if isinstance(statement, nodes.TryStatement):
            self._execute_try(statement, environment)
            return
        if isinstance(statement, nodes.ThrowStatement):
            raise ThrowSignal(self._evaluate(statement.value, environment))
        if isinstance(statement, nodes.YieldStatement):
            value = (
                self._evaluate(statement.value, environment)
                if statement.value is not None
                else None
            )
            self._yield(value, statement.line)
            return
        if isinstance(statement, nodes.ReturnStatement):
            if self.function_depth == 0:
                raise IaRuntimeError(
                    f"'return' hors d’une fonction (ligne {statement.line})"
                )
            value = (
                self._evaluate(statement.value, environment)
                if statement.value is not None
                else None
            )
            raise ReturnSignal(value)
        if isinstance(statement, nodes.BreakStatement):
            if self.loop_depth == 0:
                raise IaRuntimeError(
                    f"'break' hors d’une boucle (ligne {statement.line})"
                )
            raise BreakSignal()
        if isinstance(statement, nodes.ContinueStatement):
            if self.loop_depth == 0:
                raise IaRuntimeError(
                    f"'continue' hors d’une boucle (ligne {statement.line})"
                )
            raise ContinueSignal()
        raise IaRuntimeError("Instruction inconnue")

    def _execute_block(
        self, block: nodes.BlockStatement, environment: Environment
    ) -> None:
        block_environment = Environment(environment)
        self._hoist_functions(list(block.statements), block_environment)
        for statement in block.statements:
            self._execute(statement, block_environment)

    def _yield(self, value: Any, line: int) -> None:
        generator = getattr(self._local, "generator", None)
        if generator is None:
            raise IaRuntimeError(f"'yield' hors d’un générateur (ligne {line})")
        generator.yield_value(value)

    def _check_type(self, value: Any, type_name: str, line: int) -> None:
        if type_name == "int":
            if not isinstance(value, int) or isinstance(value, bool):
                raise IaRuntimeError(
                    f"Type incompatible: attendu 'int', obtenu '{self._type_name(value)}' (ligne {line})"
                )
        elif type_name == "float":
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise IaRuntimeError(
                    f"Type incompatible: attendu 'float', obtenu '{self._type_name(value)}' (ligne {line})"
                )
        elif type_name == "string":
            if not isinstance(value, str):
                raise IaRuntimeError(
                    f"Type incompatible: attendu 'string', obtenu '{self._type_name(value)}' (ligne {line})"
                )
        elif type_name == "bool":
            if not isinstance(value, bool):
                raise IaRuntimeError(
                    f"Type incompatible: attendu 'bool', obtenu '{self._type_name(value)}' (ligne {line})"
                )
        elif type_name == "array":
            if not isinstance(value, list):
                raise IaRuntimeError(
                    f"Type incompatible: attendu 'array', obtenu '{self._type_name(value)}' (ligne {line})"
                )
        elif type_name == "tuple":
            if not isinstance(value, tuple):
                raise IaRuntimeError(
                    f"Type incompatible: attendu 'tuple', obtenu '{self._type_name(value)}' (ligne {line})"
                )
        elif type_name == "set":
            if not isinstance(value, SetValue):
                raise IaRuntimeError(
                    f"Type incompatible: attendu 'set', obtenu '{self._type_name(value)}' (ligne {line})"
                )
        elif type_name == "generator":
            if not isinstance(value, GeneratorValue):
                raise IaRuntimeError(
                    f"Type incompatible: attendu 'generator', obtenu '{self._type_name(value)}' (ligne {line})"
                )
        elif type_name == "dictionary":
            if not isinstance(value, dict):
                raise IaRuntimeError(
                    f"Type incompatible: attendu 'dictionary', obtenu '{self._type_name(value)}' (ligne {line})"
                )
        elif type_name == "none":
            if value is not None:
                raise IaRuntimeError(
                    f"Type incompatible: attendu 'none', obtenu '{self._type_name(value)}' (ligne {line})"
                )
        elif type_name == "function":
            if not isinstance(value, (Function, Builtin, BoundMethod)):
                raise IaRuntimeError(
                    f"Type incompatible: attendu 'function', obtenu '{self._type_name(value)}' (ligne {line})"
                )
        elif type_name == "class":
            if not isinstance(value, ClassValue):
                raise IaRuntimeError(
                    f"Type incompatible: attendu 'class', obtenu '{self._type_name(value)}' (ligne {line})"
                )
        elif type_name == "interface":
            if not isinstance(value, InterfaceValue):
                raise IaRuntimeError(
                    f"Type incompatible: attendu 'interface', obtenu '{self._type_name(value)}' (ligne {line})"
                )
        elif type_name == "object":
            if not isinstance(value, Instance):
                raise IaRuntimeError(
                    f"Type incompatible: attendu 'object', obtenu '{self._type_name(value)}' (ligne {line})"
                )
        else:
            raise IaRuntimeError(
                f"Type inconnu '{type_name}' (ligne {line})"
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
        if isinstance(value, GeneratorValue):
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
        if isinstance(value, (Function, Builtin, BoundMethod)):
            return "function"
        return "unknown"

    def _execute_while(
        self, statement: nodes.WhileStatement, environment: Environment
    ) -> None:
        self.loop_depth += 1
        try:
            while is_truthy(self._evaluate(statement.condition, environment)):
                try:
                    self._execute(statement.body, environment)
                except ContinueSignal:
                    continue
                except BreakSignal:
                    break
        finally:
            self.loop_depth -= 1

    def _execute_for(
        self, statement: nodes.ForStatement, environment: Environment
    ) -> None:
        loop_environment = Environment(environment)
        if statement.initializer is not None:
            self._execute(statement.initializer, loop_environment)
        self.loop_depth += 1
        try:
            while is_truthy(
                self._evaluate(statement.condition, loop_environment)
            ):
                try:
                    self._execute(statement.body, loop_environment)
                except ContinueSignal:
                    pass
                except BreakSignal:
                    break
                if statement.increment is not None:
                    if isinstance(statement.increment, nodes.AssignStatement):
                        self._execute(statement.increment, loop_environment)
                    else:
                        self._evaluate(statement.increment, loop_environment)
        finally:
            self.loop_depth -= 1

    def _execute_for_in(
        self, statement: nodes.ForInStatement, environment: Environment
    ) -> None:
        iterable = self._evaluate(statement.iterable, environment)
        if isinstance(iterable, dict):
            values = list(iterable.keys())
        elif isinstance(iterable, SetValue):
            values = list(iterable.values)
        elif isinstance(iterable, GeneratorValue):
            values = iterable
        elif isinstance(iterable, (list, tuple, str)):
            values = iterable
        else:
            raise IaRuntimeError(
                f"Itération impossible sur cette valeur (ligne {statement.line})"
            )
        loop_environment = Environment(environment)
        self.loop_depth += 1
        try:
            for value in values:
                if statement.declare:
                    loop_environment.define(statement.name, value)
                else:
                    loop_environment.assign(statement.name, value, statement.line)
                try:
                    self._execute(statement.body, loop_environment)
                except ContinueSignal:
                    continue
                except BreakSignal:
                    break
        finally:
            self.loop_depth -= 1

    def _execute_try(
        self, statement: nodes.TryStatement, environment: Environment
    ) -> None:
        try:
            try:
                self._execute(statement.body, environment)
            except ThrowSignal as signal:
                if statement.catch_body is None:
                    raise
                catch_environment = Environment(environment)
                catch_environment.define(
                    statement.catch_name or "error", signal.value
                )
                self._execute(statement.catch_body, catch_environment)
            except IaRuntimeError as error:
                if statement.catch_body is None:
                    raise
                catch_environment = Environment(environment)
                catch_environment.define(
                    statement.catch_name or "error", str(error)
                )
                self._execute(statement.catch_body, catch_environment)
        finally:
            if statement.finally_body is not None:
                self._execute(statement.finally_body, environment)

    def _evaluate(self, expression: nodes.Expression, environment: Environment) -> Any:
        self._tick()
        if isinstance(expression, nodes.Literal):
            return expression.value
        if isinstance(expression, nodes.Variable):
            return environment.get(expression.name, expression.line)
        if isinstance(expression, nodes.SuperExpression):
            return self._super(expression, environment)
        if isinstance(expression, nodes.ImportExpression):
            return self._load_module(expression.path, expression.line)
        if isinstance(expression, nodes.ArrayLiteral):
            return [self._evaluate(item, environment) for item in expression.items]
        if isinstance(expression, nodes.TupleLiteral):
            return tuple(
                self._evaluate(item, environment) for item in expression.items
            )
        if isinstance(expression, nodes.SetLiteral):
            result = SetValue([])
            for item_expression in expression.items:
                item = self._evaluate(item_expression, environment)
                if not self._set_contains(result, item):
                    result.values.append(item)
            return result
        if isinstance(expression, nodes.ComprehensionExpression):
            return self._comprehension(expression, environment)
        if isinstance(expression, nodes.DictionaryComprehensionExpression):
            return self._dictionary_comprehension(expression, environment)
        if isinstance(expression, nodes.DictionaryLiteral):
            result = {}
            for key_expression, value_expression in expression.entries:
                key = self._evaluate(key_expression, environment)
                value = self._evaluate(value_expression, environment)
                try:
                    result[key] = value
                except TypeError as error:
                    raise IaRuntimeError(
                        f"Clé de dictionnaire non hachable (ligne {expression.line})"
                    ) from error
            return result
        if isinstance(expression, nodes.FunctionExpression):
            return Function(
                "<anonymous>",
                expression.parameters,
                expression.body,
                environment,
                expression.parameter_types,
                expression.return_type,
            )
        if isinstance(expression, nodes.UnaryExpression):
            return self._unary(expression, environment)
        if isinstance(expression, nodes.BinaryExpression):
            return self._binary(expression, environment)
        if isinstance(expression, nodes.CallExpression):
            return self._call(expression, environment)
        if isinstance(expression, nodes.IndexExpression):
            return self._index(
                self._evaluate(expression.object, environment),
                self._evaluate(expression.index, environment),
                expression.line,
            )
        if isinstance(expression, nodes.GetPropertyExpression):
            return self._get_property(
                self._evaluate(expression.object, environment),
                expression.name,
                expression.line,
            )
        raise IaRuntimeError("Expression inconnue")

    def _load_module(self, import_path: str, line: int) -> dict[str, Any]:
        if import_path in {"json", "files", "regex", "dates", "math"}:
            return self._load_standard_module(import_path)
        candidate = (self.base_dir / import_path).resolve()
        try:
            candidate.relative_to(self.root_dir)
        except ValueError as error:
            raise IaRuntimeError(
                f"Le module '{import_path}' est hors du projet (ligne {line})"
            ) from error
        if candidate in self.module_cache:
            return self.module_cache[candidate]
        if candidate in self.loading_modules:
            raise IaRuntimeError(
                f"Import circulaire détecté pour '{import_path}' (ligne {line})"
            )
        try:
            source = candidate.read_text(encoding="utf-8")
        except OSError as error:
            raise IaRuntimeError(
                f"Impossible de lire le module '{import_path}' (ligne {line})"
            ) from error
        statements = Parser(Lexer(source).tokenize()).parse()
        module_environment = Environment()
        self._install_builtins(module_environment)
        previous_base = self.base_dir
        self.base_dir = candidate.parent
        self.loading_modules.add(candidate)
        self.export_stack.append(set())
        try:
            self._hoist_functions(statements, module_environment)
            for statement in statements:
                self._execute(statement, module_environment)
        finally:
            self.base_dir = previous_base
            exported_names = self.export_stack.pop()
            self.loading_modules.remove(candidate)
        exports = {}
        for name in exported_names:
            if name not in module_environment.values:
                raise IaRuntimeError(
                    f"L’export '{name}' doit être au niveau du module (ligne {line})"
                )
            exports[name] = module_environment.values[name]
        self.module_cache[candidate] = exports
        return exports

    def _load_standard_module(self, name: str) -> dict[str, Any]:
        if name in self.standard_module_cache:
            return self.standard_module_cache[name]
        if name == "json":
            module = {
                "parse": Builtin("json.parse", self._builtin_json_parse),
                "stringify": Builtin("json.stringify", self._builtin_json_stringify),
            }
        elif name == "files":
            module = {
                "read": Builtin("files.read", self._builtin_files_read),
                "write": Builtin("files.write", self._builtin_files_write),
                "exists": Builtin("files.exists", self._builtin_files_exists),
            }
        elif name == "regex":
            module = {
                "match": Builtin("regex.match", self._builtin_regex_match),
                "search": Builtin("regex.search", self._builtin_regex_search),
                "replace": Builtin("regex.replace", self._builtin_regex_replace),
                "split": Builtin("regex.split", self._builtin_regex_split),
            }
        elif name == "dates":
            module = {
                "now": Builtin("dates.now", self._builtin_dates_now),
                "today": Builtin("dates.today", self._builtin_dates_today),
                "parse": Builtin("dates.parse", self._builtin_dates_parse),
                "add_days": Builtin("dates.add_days", self._builtin_dates_add_days),
            }
        elif name == "math":
            module: dict[str, Any] = {
                "pi": pymath.pi,
                "e": pymath.e,
                "tau": pymath.tau,
            }
            unary_functions = {
                "abs": abs,
                "sqrt": pymath.sqrt,
                "ceil": pymath.ceil,
                "floor": pymath.floor,
                "trunc": pymath.trunc,
                "round": round,
                "sin": pymath.sin,
                "cos": pymath.cos,
                "tan": pymath.tan,
                "asin": pymath.asin,
                "acos": pymath.acos,
                "atan": pymath.atan,
                "sinh": pymath.sinh,
                "cosh": pymath.cosh,
                "tanh": pymath.tanh,
                "asinh": pymath.asinh,
                "acosh": pymath.acosh,
                "atanh": pymath.atanh,
                "exp": pymath.exp,
                "expm1": pymath.expm1,
                "log1p": pymath.log1p,
                "log2": pymath.log2,
                "log10": pymath.log10,
                "degrees": pymath.degrees,
                "radians": pymath.radians,
                "isfinite": pymath.isfinite,
                "isinf": pymath.isinf,
                "isnan": pymath.isnan,
                "is_finite": pymath.isfinite,
                "is_inf": pymath.isinf,
                "is_nan": pymath.isnan,
            }
            for function_name, function in unary_functions.items():
                module[function_name] = Builtin(
                    f"math.{function_name}",
                    partial(self._math_unary, function_name, function),
                )
            binary_functions = {
                "atan2": pymath.atan2,
                "pow": pymath.pow,
                "fmod": pymath.fmod,
                "remainder": pymath.remainder,
                "copysign": pymath.copysign,
            }
            for function_name, function in binary_functions.items():
                module[function_name] = Builtin(
                    f"math.{function_name}",
                    partial(self._math_binary, function_name, function),
                )
            module["log"] = Builtin("math.log", self._math_log)
            module["hypot"] = Builtin("math.hypot", self._math_hypot)
            module["factorial"] = Builtin("math.factorial", self._math_factorial)
            module["gcd"] = Builtin(
                "math.gcd", partial(self._math_integer_binary, "gcd", pymath.gcd)
            )
            module["lcm"] = Builtin(
                "math.lcm", partial(self._math_integer_binary, "lcm", pymath.lcm)
            )
        else:
            raise IaRuntimeError(f"Module standard inconnu '{name}'")
        self.standard_module_cache[name] = module
        return module

    def _comprehension(
        self, expression: nodes.ComprehensionExpression, environment: Environment
    ) -> list[Any]:
        iterable = self._evaluate(expression.iterable, environment)
        if isinstance(iterable, dict):
            values = list(iterable.keys())
        elif isinstance(iterable, SetValue):
            values = list(iterable.values)
        elif isinstance(iterable, GeneratorValue):
            values = iterable
        elif isinstance(iterable, (list, tuple, str)):
            values = iterable
        else:
            raise IaRuntimeError(
                f"Comprehension sur une valeur non itérable (ligne {expression.line})"
            )
        result = []
        for value in values:
            iteration_environment = Environment(environment)
            iteration_environment.define(expression.name, value)
            if expression.condition is not None and not is_truthy(
                self._evaluate(expression.condition, iteration_environment)
            ):
                continue
            result.append(self._evaluate(expression.value, iteration_environment))
        return result

    def _dictionary_comprehension(
        self,
        expression: nodes.DictionaryComprehensionExpression,
        environment: Environment,
    ) -> dict[Any, Any]:
        iterable = self._evaluate(expression.iterable, environment)
        if isinstance(iterable, dict):
            values = list(iterable.keys())
        elif isinstance(iterable, SetValue):
            values = list(iterable.values)
        elif isinstance(iterable, GeneratorValue):
            values = iterable
        elif isinstance(iterable, (list, tuple, str)):
            values = iterable
        else:
            raise IaRuntimeError(
                f"Comprehension sur une valeur non itérable (ligne {expression.line})"
            )
        result = {}
        for value in values:
            iteration_environment = Environment(environment)
            iteration_environment.define(expression.name, value)
            if expression.condition is not None and not is_truthy(
                self._evaluate(expression.condition, iteration_environment)
            ):
                continue
            key = self._evaluate(expression.key, iteration_environment)
            item = self._evaluate(expression.value, iteration_environment)
            try:
                result[key] = item
            except TypeError as error:
                raise IaRuntimeError(
                    f"Clé de dictionnaire non hachable (ligne {expression.line})"
                ) from error
        return result

    def _super(
        self, expression: nodes.SuperExpression, environment: Environment
    ) -> SuperValue:
        try:
            owner = environment.get("__owner", expression.line)
            instance = environment.get("this", expression.line)
        except IaRuntimeError as error:
            raise IaRuntimeError(
                f"'super' hors d’une méthode (ligne {expression.line})"
            ) from error
        if (
            not isinstance(owner, ClassValue)
            or not isinstance(instance, Instance)
            or owner.superclass is None
        ):
            raise IaRuntimeError(
                f"'super' sans superclasse (ligne {expression.line})"
            )
        return SuperValue(instance, owner)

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
            raise IaRuntimeError(
                f"Propriété inconnue '{name}' (ligne {line})"
            )
        if isinstance(object_value, dict):
            if name not in object_value:
                raise IaRuntimeError(
                    f"Clé inconnue '{name}' (ligne {line})"
                )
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

    def _find_method(
        self, klass: ClassValue, name: str
    ) -> Function | None:
        current: ClassValue | None = klass
        while current is not None:
            if name in current.methods:
                return current.methods[name]
            current = current.superclass
        return None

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
            if len(method.parameters) != len(signature.parameters):
                raise IaRuntimeError(
                    f"Signature incompatible pour '{name}' dans '{klass.name}' "
                    f"(ligne {line})"
                )

    def _construct(
        self, klass: ClassValue, arguments: list[Any], line: int
    ) -> Instance:
        if klass.is_abstract or klass.abstract_methods:
            raise IaRuntimeError(
                f"La classe abstraite '{klass.name}' ne peut pas être instanciée (ligne {line})"
            )
        instance = Instance(klass, {})
        initializer = self._find_method(klass, "init")
        if initializer is None:
            if arguments:
                raise IaRuntimeError(
                    f"La classe '{klass.name}' n’a pas de constructeur (ligne {line})"
                )
            return instance
        self._invoke_function(
            initializer, arguments, line, instance, initializer.owner
        )
        return instance

    def _contains_yield(self, node: Any) -> bool:
        if isinstance(node, nodes.YieldStatement):
            return True
        if isinstance(node, (nodes.FunctionExpression, nodes.FunctionDeclaration)):
            return False
        if isinstance(node, (tuple, list)):
            return any(self._contains_yield(item) for item in node)
        if is_dataclass(node):
            for field in fields(node):
                if self._contains_yield(getattr(node, field.name)):
                    return True
        return False

    def _invoke_function(
        self,
        function: Function,
        arguments: list[Any],
        line: int,
        instance: Instance | None = None,
        owner: ClassValue | None = None,
    ) -> Any:
        if len(arguments) != len(function.parameters):
            raise IaRuntimeError(
                f"La fonction '{function.name}' attend {len(function.parameters)} "
                f"argument(s), reçu {len(arguments)} (ligne {line})"
            )
        for i, value in enumerate(arguments):
            if i < len(function.parameter_types) and function.parameter_types[i] is not None:
                self._check_type(value, function.parameter_types[i], line)
        if self._contains_yield(function.body):
            return GeneratorValue(self, function, arguments, instance, line)
        local = Environment(function.closure)
        if instance is not None:
            local.define("this", instance)
        if owner is not None:
            local.define("__owner", owner)
        for name, value in zip(function.parameters, arguments):
            local.define(name, value)
        self.call_stack.append((function.name, line))
        previous_loop_depth = self.loop_depth
        self.loop_depth = 0
        self.function_depth += 1
        try:
            try:
                self._execute_block(function.body, local)
            except ReturnSignal as signal:
                if function.return_type is not None:
                    self._check_type(signal.value, function.return_type, line)
                return signal.value
            if function.return_type is not None and function.return_type != "none":
                self._check_type(None, function.return_type, line)
            return None
        finally:
            self.call_stack.pop()
            self.function_depth -= 1
            self.loop_depth = previous_loop_depth

    def _unary(
        self, expression: nodes.UnaryExpression, environment: Environment
    ) -> Any:
        value = self._evaluate(expression.operand, environment)
        if expression.operator == "MINUS":
            self._require_number(value, expression.line)
            return -value
        if expression.operator in {"NOT", "BANG"}:
            return not is_truthy(value)
        raise IaRuntimeError(f"Opérateur unaire inconnu '{expression.operator}'")

    def _binary(
        self, expression: nodes.BinaryExpression, environment: Environment
    ) -> Any:
        operator = expression.operator
        if operator == "AND":
            left = self._evaluate(expression.left, environment)
            if not is_truthy(left):
                return left
            return self._evaluate(expression.right, environment)
        if operator == "OR":
            left = self._evaluate(expression.left, environment)
            if is_truthy(left):
                return left
            return self._evaluate(expression.right, environment)

        left = self._evaluate(expression.left, environment)
        right = self._evaluate(expression.right, environment)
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
            raise IaRuntimeError(f"Operande de '+' invalide (ligne {expression.line})")
        if operator in {"MINUS", "STAR", "SLASH", "PERCENT"}:
            self._require_number(left, expression.line)
            self._require_number(right, expression.line)
            if operator == "MINUS":
                return left - right
            if operator == "STAR":
                return left * right
            if right == 0:
                raise IaRuntimeError(
                    f"Division par zéro (ligne {expression.line})"
                )
            if operator == "SLASH":
                return left / right
            return left % right
        if operator in {"LESS", "LESS_EQUAL", "GREATER", "GREATER_EQUAL"}:
            return self._compare(left, right, operator, expression.line)
        raise IaRuntimeError(f"Opérateur inconnu '{operator}'")

    def _invoke_callable(self, callee: Any, arguments: list[Any], line: int) -> Any:
        if isinstance(callee, Builtin):
            return callee.function(arguments, line)
        if isinstance(callee, ClassValue):
            return self._construct(callee, arguments, line)
        if isinstance(callee, SuperValue):
            return self._invoke_super_constructor(callee, arguments, line)
        if isinstance(callee, BoundMethod):
            return self._invoke_function(
                callee.function,
                arguments,
                line,
                callee.instance,
                callee.function.owner,
            )
        if isinstance(callee, Function):
            return self._invoke_function(callee, arguments, line)
        raise IaRuntimeError(f"Appel non callable (ligne {line})")

    def _invoke_super_constructor(
        self, callee: SuperValue, arguments: list[Any], line: int
    ) -> Any:
        parent = callee.owner.superclass
        if parent is None:
            raise IaRuntimeError(f"Pas de superclasse à appeler (ligne {line})")
        initializer = self._find_method(parent, "init")
        if initializer is None:
            if arguments:
                raise IaRuntimeError(
                    f"La superclasse '{parent.name}' n’a pas de constructeur (ligne {line})"
                )
            return None
        return self._invoke_function(
            initializer, arguments, line, callee.instance, initializer.owner
        )

    def _call(
        self, expression: nodes.CallExpression, environment: Environment
    ) -> Any:
        callee = self._evaluate(expression.callee, environment)
        arguments = [
            self._evaluate(argument, environment)
            for argument in expression.arguments
        ]
        return self._invoke_callable(callee, arguments, expression.line)

    def _index(self, object_value: Any, index: Any, line: int) -> Any:
        if isinstance(object_value, dict):
            try:
                if index not in object_value:
                    raise IaRuntimeError(
                        f"Clé inconnue '{index}' (ligne {line})"
                    )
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

    def _assign(
        self, target: nodes.Expression, value: Any, environment: Environment
    ) -> None:
        if isinstance(target, nodes.Variable):
            environment.assign(target.name, value, target.line)
            return
        if isinstance(target, nodes.GetPropertyExpression):
            object_value = self._evaluate(target.object, environment)
            self._set_property(object_value, target.name, value, target.line)
            return
        if not isinstance(target, nodes.IndexExpression):
            raise IaRuntimeError("Cible d’affectation invalide")
        object_value = self._evaluate(target.object, environment)
        index = self._evaluate(target.index, environment)
        if isinstance(object_value, list):
            self._require_integer(index, target.line)
            normalized = index if index >= 0 else len(object_value) + index
            if normalized < 0 or normalized >= len(object_value):
                raise IaRuntimeError(
                    f"Index hors limites (ligne {target.line})"
                )
            object_value[normalized] = value
            return
        if isinstance(object_value, dict):
            try:
                object_value[index] = value
            except TypeError as error:
                raise IaRuntimeError(
                    f"Clé de dictionnaire non hachable (ligne {target.line})"
                ) from error
            return
        raise IaRuntimeError(f"Affectation indexée impossible (ligne {target.line})")

    @staticmethod
    def _compare(left: Any, right: Any, operator: str, line: int) -> bool:
        comparable_numbers = Interpreter._is_number(left) and Interpreter._is_number(right)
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

    def _set_contains(self, set_value: SetValue, value: Any) -> bool:
        return any(self._equal(value, existing) for existing in set_value.values)

    def _equal(self, left: Any, right: Any) -> bool:
        if self._is_number(left) and self._is_number(right):
            return left == right
        identity_types = (
            Function,
            Builtin,
            ClassValue,
            Instance,
            BoundMethod,
            GeneratorValue,
            InterfaceValue,
            SuperValue,
        )
        if isinstance(left, identity_types) or isinstance(right, identity_types):
            return left is right
        if isinstance(left, SetValue) or isinstance(right, SetValue):
            if not isinstance(left, SetValue) or not isinstance(right, SetValue):
                return False
            if len(left.values) != len(right.values):
                return False
            return all(self._set_contains(right, item) for item in left.values)
        if type(left) is not type(right):
            return False
        if isinstance(left, tuple):
            return len(left) == len(right) and all(
                self._equal(a, b) for a, b in zip(left, right)
            )
        return left == right

    @staticmethod
    def _is_number(value: Any) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    @staticmethod
    def _require_number(value: Any, line: int) -> None:
        if not Interpreter._is_number(value):
            raise IaRuntimeError(f"Nombre attendu (ligne {line})")

    @staticmethod
    def _require_integer(value: Any, line: int) -> None:
        if not isinstance(value, int) or isinstance(value, bool):
            raise IaRuntimeError(f"Entier attendu pour un index (ligne {line})")

    @staticmethod
    def _require_math_integer(value: Any, line: int) -> None:
        if not isinstance(value, int) or isinstance(value, bool):
            raise IaRuntimeError(f"Entier attendu (ligne {line})")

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
        if not valid:
            if maximum is None or minimum == maximum:
                expected = str(minimum)
            else:
                expected = f"{minimum} à {maximum}"
            raise IaRuntimeError(
                f"'{name}' attend {expected} argument(s), reçu {len(arguments)} "
                f"(ligne {line})"
            )

    def _number_list(
        self, value: Any, name: str, line: int, allow_empty: bool = True
    ) -> list[Any]:
        if not isinstance(value, list):
            raise IaRuntimeError(f"'{name}' attend un tableau (ligne {line})")
        if not allow_empty and not value:
            raise IaRuntimeError(f"'{name}' attend un tableau non vide (ligne {line})")
        for item in value:
            self._require_number(item, line)
        return value

    def _builtin_abs(self, arguments: list[Any], line: int) -> Any:
        self._arity("abs", arguments, line, 1)
        self._require_number(arguments[0], line)
        return abs(arguments[0])

    def _builtin_sum(self, arguments: list[Any], line: int) -> Any:
        self._arity("sum", arguments, line, 1)
        values = self._number_list(arguments[0], "sum", line)
        return sum(values)

    def _builtin_min(self, arguments: list[Any], line: int) -> Any:
        self._arity("min", arguments, line, 1)
        values = self._number_list(arguments[0], "min", line, False)
        return min(values)

    def _builtin_max(self, arguments: list[Any], line: int) -> Any:
        self._arity("max", arguments, line, 1)
        values = self._number_list(arguments[0], "max", line, False)
        return max(values)

    def _builtin_sqrt(self, arguments: list[Any], line: int) -> float:
        self._arity("sqrt", arguments, line, 1)
        self._require_number(arguments[0], line)
        try:
            return pymath.sqrt(arguments[0])
        except (ValueError, OverflowError) as error:
            raise IaRuntimeError(
                f"Racine carrée impossible (ligne {line})"
            ) from error

    def _math_unary(
        self,
        name: str,
        function: Callable[[Any], Any],
        arguments: list[Any],
        line: int,
    ) -> Any:
        self._arity(f"math.{name}", arguments, line, 1)
        value = arguments[0]
        self._require_number(value, line)
        try:
            return function(value)
        except (ValueError, OverflowError, ZeroDivisionError) as error:
            raise IaRuntimeError(
                f"Opération mathématique '{name}' impossible (ligne {line})"
            ) from error

    def _math_binary(
        self,
        name: str,
        function: Callable[..., Any],
        arguments: list[Any],
        line: int,
    ) -> Any:
        self._arity(f"math.{name}", arguments, line, 2)
        for value in arguments:
            self._require_number(value, line)
        try:
            return function(*arguments)
        except (ValueError, OverflowError, ZeroDivisionError) as error:
            raise IaRuntimeError(
                f"Opération mathématique '{name}' impossible (ligne {line})"
            ) from error

    def _math_log(self, arguments: list[Any], line: int) -> float:
        self._arity("math.log", arguments, line, 1, 2)
        value = arguments[0]
        self._require_number(value, line)
        try:
            if len(arguments) == 1:
                return pymath.log(value)
            base = arguments[1]
            self._require_number(base, line)
            return pymath.log(value, base)
        except (ValueError, OverflowError, ZeroDivisionError) as error:
            raise IaRuntimeError(
                f"Opération mathématique 'log' impossible (ligne {line})"
            ) from error

    def _math_hypot(self, arguments: list[Any], line: int) -> float:
        self._arity("math.hypot", arguments, line, 1)
        for value in arguments:
            self._require_number(value, line)
        try:
            return pymath.hypot(*arguments)
        except (ValueError, OverflowError) as error:
            raise IaRuntimeError(
                f"Opération mathématique 'hypot' impossible (ligne {line})"
            ) from error

    def _math_factorial(self, arguments: list[Any], line: int) -> int:
        self._arity("math.factorial", arguments, line, 1)
        value = arguments[0]
        self._require_math_integer(value, line)
        try:
            return pymath.factorial(value)
        except (ValueError, OverflowError) as error:
            raise IaRuntimeError(
                f"Opération mathématique 'factorial' impossible (ligne {line})"
            ) from error

    def _math_integer_binary(
        self,
        name: str,
        function: Callable[..., int],
        arguments: list[Any],
        line: int,
    ) -> int:
        self._arity(f"math.{name}", arguments, line, 2)
        for value in arguments:
            self._require_math_integer(value, line)
        try:
            return function(*arguments)
        except (ValueError, OverflowError) as error:
            raise IaRuntimeError(
                f"Opération mathématique '{name}' impossible (ligne {line})"
            ) from error

    def _require_callable(self, value: Any, line: int) -> None:
        if not isinstance(value, (Builtin, ClassValue, BoundMethod, Function)):
            raise IaRuntimeError(f"Fonction attendue (ligne {line})")

    def _require_string(self, value: Any, name: str, line: int) -> None:
        if not isinstance(value, str):
            raise IaRuntimeError(f"'{name}' attend une chaîne (ligne {line})")

    def _builtin_map(self, arguments: list[Any], line: int) -> list[Any]:
        self._arity("map", arguments, line, 2)
        function, values = arguments
        self._require_callable(function, line)
        if not isinstance(values, list):
            raise IaRuntimeError(f"'map' attend un tableau (ligne {line})")
        return [self._invoke_callable(function, [value], line) for value in values]

    def _builtin_filter(self, arguments: list[Any], line: int) -> list[Any]:
        self._arity("filter", arguments, line, 2)
        function, values = arguments
        self._require_callable(function, line)
        if not isinstance(values, list):
            raise IaRuntimeError(f"'filter' attend un tableau (ligne {line})")
        result = []
        for value in values:
            if is_truthy(self._invoke_callable(function, [value], line)):
                result.append(value)
        return result

    def _builtin_reduce(self, arguments: list[Any], line: int) -> Any:
        self._arity("reduce", arguments, line, 2, 3)
        function, values = arguments[0], arguments[1]
        self._require_callable(function, line)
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
            accumulator = self._invoke_callable(
                function, [accumulator, value], line
            )
        return accumulator

    def _builtin_sort(self, arguments: list[Any], line: int) -> list[Any]:
        self._arity("sort", arguments, line, 1)
        if not isinstance(arguments[0], list):
            raise IaRuntimeError(f"'sort' attend un tableau (ligne {line})")
        values = list(arguments[0])
        if not values:
            return values
        if all(self._is_number(value) for value in values):
            return sorted(values)
        if all(isinstance(value, str) for value in values):
            return sorted(values)
        raise IaRuntimeError(
            f"'sort' attend des nombres ou des chaînes homogènes (ligne {line})"
        )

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

    def _builtin_split(self, arguments: list[Any], line: int) -> list[str]:
        self._arity("split", arguments, line, 2)
        text, separator = arguments
        self._require_string(text, "split", line)
        self._require_string(separator, "split", line)
        if separator == "":
            raise IaRuntimeError(f"Le séparateur ne peut pas être vide (ligne {line})")
        return text.split(separator)

    def _builtin_join(self, arguments: list[Any], line: int) -> str:
        self._arity("join", arguments, line, 2)
        values, separator = arguments
        if not isinstance(values, list):
            raise IaRuntimeError(f"'join' attend un tableau (ligne {line})")
        self._require_string(separator, "join", line)
        return separator.join(format_value(value) for value in values)

    def _builtin_replace(self, arguments: list[Any], line: int) -> str:
        self._arity("replace", arguments, line, 3)
        text, old, new = arguments
        self._require_string(text, "replace", line)
        self._require_string(old, "replace", line)
        self._require_string(new, "replace", line)
        if old == "":
            raise IaRuntimeError(f"La chaîne recherchée ne peut pas être vide (ligne {line})")
        return text.replace(old, new)

    def _builtin_trim(self, arguments: list[Any], line: int) -> str:
        self._arity("trim", arguments, line, 1)
        self._require_string(arguments[0], "trim", line)
        return arguments[0].strip()

    def _builtin_lower(self, arguments: list[Any], line: int) -> str:
        self._arity("lower", arguments, line, 1)
        self._require_string(arguments[0], "lower", line)
        return arguments[0].lower()

    def _builtin_upper(self, arguments: list[Any], line: int) -> str:
        self._arity("upper", arguments, line, 1)
        self._require_string(arguments[0], "upper", line)
        return arguments[0].upper()

    def _builtin_zip(self, arguments: list[Any], line: int) -> list[list[Any]]:
        self._arity("zip", arguments, line, 2)
        first, second = arguments
        if not isinstance(first, list) or not isinstance(second, list):
            raise IaRuntimeError(f"'zip' attend deux tableaux (ligne {line})")
        return [[left, right] for left, right in zip(first, second)]

    def _builtin_enumerate(self, arguments: list[Any], line: int) -> list[list[Any]]:
        self._arity("enumerate", arguments, line, 1)
        if not isinstance(arguments[0], list):
            raise IaRuntimeError(f"'enumerate' attend un tableau (ligne {line})")
        return [[index, value] for index, value in enumerate(arguments[0])]

    def _builtin_reverse(self, arguments: list[Any], line: int) -> Any:
        self._arity("reverse", arguments, line, 1)
        value = arguments[0]
        if isinstance(value, list):
            return list(reversed(value))
        if isinstance(value, str):
            return value[::-1]
        raise IaRuntimeError(f"'reverse' attend un tableau ou une chaîne (ligne {line})")

    def _builtin_unique(self, arguments: list[Any], line: int) -> list[Any]:
        self._arity("unique", arguments, line, 1)
        if not isinstance(arguments[0], list):
            raise IaRuntimeError(f"'unique' attend un tableau (ligne {line})")
        result = []
        for value in arguments[0]:
            if not any(self._equal(value, existing) for existing in result):
                result.append(value)
        return result

    def _builtin_starts_with(self, arguments: list[Any], line: int) -> bool:
        self._arity("starts_with", arguments, line, 2)
        text, prefix = arguments
        self._require_string(text, "starts_with", line)
        self._require_string(prefix, "starts_with", line)
        return text.startswith(prefix)

    def _builtin_ends_with(self, arguments: list[Any], line: int) -> bool:
        self._arity("ends_with", arguments, line, 2)
        text, suffix = arguments
        self._require_string(text, "ends_with", line)
        self._require_string(suffix, "ends_with", line)
        return text.endswith(suffix)

    def _builtin_len(self, arguments: list[Any], line: int) -> int:
        self._arity("len", arguments, line, 1)
        value = arguments[0]
        if isinstance(value, SetValue):
            return len(value.values)
        if isinstance(value, (str, list, dict, tuple)):
            return len(value)
        raise IaRuntimeError(f"'len' attend une chaîne, un tableau, un tuple, un set ou un dictionnaire (ligne {line})")

    def _builtin_input(self, arguments: list[Any], line: int) -> str:
        self._arity("input", arguments, line, 0, 1)
        if arguments:
            self.prompt_stream.write(format_value(arguments[0]))
            self.prompt_stream.flush()
        value = self.input_stream.readline()
        if value == "":
            raise IaRuntimeError(
                f"Fin d’entrée standard atteinte (ligne {line})"
            )
        return value.rstrip("\r\n")

    def _builtin_push(self, arguments: list[Any], line: int) -> None:
        self._arity("push", arguments, line, 2)
        if not isinstance(arguments[0], list):
            raise IaRuntimeError(f"'push' attend un tableau en premier argument (ligne {line})")
        arguments[0].append(arguments[1])
        return None

    def _builtin_pop(self, arguments: list[Any], line: int) -> Any:
        self._arity("pop", arguments, line, 1)
        if not isinstance(arguments[0], list):
            raise IaRuntimeError(f"'pop' attend un tableau (ligne {line})")
        if not arguments[0]:
            raise IaRuntimeError(f"'pop' sur un tableau vide (ligne {line})")
        return arguments[0].pop()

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
            raise IaRuntimeError(f"'range' est limité à 100000 éléments (ligne {line})")
        return list(values)

    def _iterable_to_list(self, value: Any, name: str, line: int) -> list[Any]:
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

    def _builtin_tuple(self, arguments: list[Any], line: int) -> tuple[Any, ...]:
        self._arity("tuple", arguments, line, 0, 1)
        if not arguments:
            return ()
        return tuple(self._iterable_to_list(arguments[0], "tuple", line))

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

    def _builtin_next(self, arguments: list[Any], line: int) -> Any:
        self._arity("next", arguments, line, 1)
        generator = arguments[0]
        if not isinstance(generator, GeneratorValue):
            raise IaRuntimeError(f"'next' attend un générateur (ligne {line})")
        try:
            return generator.next_value()
        except StopIteration as error:
            raise IaRuntimeError(f"Générateur épuisé (ligne {line})") from error

    def _builtin_close(self, arguments: list[Any], line: int) -> None:
        self._arity("close", arguments, line, 1)
        generator = arguments[0]
        if not isinstance(generator, GeneratorValue):
            raise IaRuntimeError(f"'close' attend un générateur (ligne {line})")
        generator.close()
        return None

    def _json_compatible(self, value: Any, line: int) -> Any:
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, (list, tuple)):
            return [self._json_compatible(item, line) for item in value]
        if isinstance(value, SetValue):
            return [self._json_compatible(item, line) for item in value.values]
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                if not isinstance(key, str):
                    raise IaRuntimeError(
                        f"Les clés JSON doivent être des chaînes (ligne {line})"
                    )
                result[key] = self._json_compatible(item, line)
            return result
        raise IaRuntimeError(f"Valeur non convertible en JSON (ligne {line})")

    def _builtin_json_parse(self, arguments: list[Any], line: int) -> Any:
        self._arity("json.parse", arguments, line, 1)
        text = arguments[0]
        self._require_string(text, "json.parse", line)
        try:
            return pyjson.loads(text)
        except (TypeError, ValueError) as error:
            raise IaRuntimeError(f"JSON invalide (ligne {line})") from error

    def _builtin_json_stringify(self, arguments: list[Any], line: int) -> str:
        self._arity("json.stringify", arguments, line, 1)
        value = self._json_compatible(arguments[0], line)
        try:
            return pyjson.dumps(
                value,
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError) as error:
            raise IaRuntimeError(f"Conversion JSON impossible (ligne {line})") from error

    def _project_path(self, value: Any, name: str, line: int) -> Path:
        self._require_string(value, name, line)
        candidate = (self.root_dir / value).resolve()
        try:
            candidate.relative_to(self.root_dir)
        except ValueError as error:
            raise IaRuntimeError(
                f"Le chemin '{value}' est hors du projet (ligne {line})"
            ) from error
        return candidate

    def _builtin_files_read(self, arguments: list[Any], line: int) -> str:
        self._arity("files.read", arguments, line, 1)
        path = self._project_path(arguments[0], "files.read", line)
        try:
            return path.read_text(encoding="utf-8")
        except OSError as error:
            raise IaRuntimeError(
                f"Impossible de lire le fichier (ligne {line})"
            ) from error

    def _builtin_files_write(self, arguments: list[Any], line: int) -> None:
        self._arity("files.write", arguments, line, 2)
        path = self._project_path(arguments[0], "files.write", line)
        content = arguments[1]
        self._require_string(content, "files.write", line)
        try:
            path.write_text(content, encoding="utf-8")
        except OSError as error:
            raise IaRuntimeError(
                f"Impossible d’écrire le fichier (ligne {line})"
            ) from error
        return None

    def _builtin_files_exists(self, arguments: list[Any], line: int) -> bool:
        self._arity("files.exists", arguments, line, 1)
        path = self._project_path(arguments[0], "files.exists", line)
        try:
            return path.exists()
        except OSError as error:
            raise IaRuntimeError(
                f"Impossible de vérifier le fichier (ligne {line})"
            ) from error

    def _compile_regex(self, value: Any, name: str, line: int) -> pyre.Pattern:
        self._require_string(value, name, line)
        if len(value) > regex_runner.MAX_REGEX_PATTERN_LENGTH:
            raise IaRuntimeError(f"Expression régulière trop longue (ligne {line})")
        try:
            return pyre.compile(value)
        except pyre.error as error:
            raise IaRuntimeError(
                f"Expression régulière invalide (ligne {line})"
            ) from error

    def _regex_execute(
        self,
        operation: str,
        pattern: pyre.Pattern,
        text: Any,
        replacement: Any,
        line: int,
    ) -> Any:
        self._require_string(text, f"regex.{operation}", line)
        if len(text) > regex_runner.MAX_REGEX_TEXT_LENGTH:
            raise IaRuntimeError(f"Texte regex trop long (ligne {line})")
        if replacement is not None:
            self._require_string(replacement, f"regex.{operation}", line)
            if len(replacement) > regex_runner.MAX_REGEX_REPLACEMENT_LENGTH:
                raise IaRuntimeError(f"Remplacement regex trop long (ligne {line})")
            if len(text) * len(replacement) > regex_runner.MAX_REGEX_OUTPUT_LENGTH:
                raise IaRuntimeError(f"Résultat regex trop volumineux (ligne {line})")
        try:
            return regex_runner.execute_regex(
                operation, pattern.pattern, text, replacement
            )
        except regex_runner.RegexTimeoutError as error:
            raise IaRuntimeError(
                f"Expression régulière trop coûteuse (ligne {line})"
            ) from error
        except regex_runner.RegexExecutionError as error:
            raise IaRuntimeError(
                f"Expression régulière invalide (ligne {line})"
            ) from error

    def _builtin_regex_match(self, arguments: list[Any], line: int) -> bool:
        self._arity("regex.match", arguments, line, 2)
        pattern = self._compile_regex(arguments[0], "regex.match", line)
        return self._regex_execute("match", pattern, arguments[1], None, line)

    def _builtin_regex_search(self, arguments: list[Any], line: int) -> str | None:
        self._arity("regex.search", arguments, line, 2)
        pattern = self._compile_regex(arguments[0], "regex.search", line)
        return self._regex_execute("search", pattern, arguments[1], None, line)

    def _builtin_regex_replace(self, arguments: list[Any], line: int) -> str:
        self._arity("regex.replace", arguments, line, 3)
        pattern = self._compile_regex(arguments[0], "regex.replace", line)
        return self._regex_execute(
            "replace", pattern, arguments[1], arguments[2], line
        )

    def _builtin_regex_split(self, arguments: list[Any], line: int) -> list[str]:
        self._arity("regex.split", arguments, line, 2)
        pattern = self._compile_regex(arguments[0], "regex.split", line)
        return self._regex_execute("split", pattern, arguments[1], None, line)

    def _builtin_dates_now(self, arguments: list[Any], line: int) -> str:
        self._arity("dates.now", arguments, line, 0)
        return pydatetime.now(pytimezone.utc).isoformat(timespec="seconds")

    def _builtin_dates_today(self, arguments: list[Any], line: int) -> str:
        self._arity("dates.today", arguments, line, 0)
        return pydatetime.now(pytimezone.utc).date().isoformat()

    def _builtin_dates_parse(self, arguments: list[Any], line: int) -> dict[str, int]:
        self._arity("dates.parse", arguments, line, 1)
        text = arguments[0]
        self._require_string(text, "dates.parse", line)
        try:
            value = pydatetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as error:
            raise IaRuntimeError(f"Date invalide (ligne {line})") from error
        return {
            "year": value.year,
            "month": value.month,
            "day": value.day,
            "hour": value.hour,
            "minute": value.minute,
            "second": value.second,
        }

    def _builtin_dates_add_days(self, arguments: list[Any], line: int) -> str:
        self._arity("dates.add_days", arguments, line, 2)
        text = arguments[0]
        days = arguments[1]
        self._require_string(text, "dates.add_days", line)
        self._require_integer(days, line)
        try:
            value = pydate.fromisoformat(text)
            return (value + pytimedelta(days=days)).isoformat()
        except (ValueError, OverflowError) as error:
            raise IaRuntimeError(f"Date invalide (ligne {line})") from error

    def _builtin_str(self, arguments: list[Any], line: int) -> str:
        self._arity("str", arguments, line, 1)
        return format_value(arguments[0])

    def _builtin_int(self, arguments: list[Any], line: int) -> int:
        self._arity("int", arguments, line, 1)
        value = arguments[0]
        try:
            if isinstance(value, bool):
                return 1 if value else 0
            if isinstance(value, (int, float)):
                return int(value)
            if isinstance(value, str):
                return int(value.strip())
        except (ValueError, OverflowError) as error:
            raise IaRuntimeError(f"Conversion int impossible (ligne {line})") from error
        raise IaRuntimeError(f"Conversion int impossible (ligne {line})")

    def _builtin_float(self, arguments: list[Any], line: int) -> float:
        self._arity("float", arguments, line, 1)
        value = arguments[0]
        try:
            if isinstance(value, bool):
                return 1.0 if value else 0.0
            if isinstance(value, (int, float, str)):
                return float(value)
        except (ValueError, OverflowError) as error:
            raise IaRuntimeError(f"Conversion float impossible (ligne {line})") from error
        raise IaRuntimeError(f"Conversion float impossible (ligne {line})")

    def _builtin_bool(self, arguments: list[Any], line: int) -> bool:
        self._arity("bool", arguments, line, 1)
        return is_truthy(arguments[0])

    def _builtin_keys(self, arguments: list[Any], line: int) -> list[Any]:
        self._arity("keys", arguments, line, 1)
        if not isinstance(arguments[0], dict):
            raise IaRuntimeError(f"'keys' attend un dictionnaire (ligne {line})")
        return list(arguments[0].keys())

    def _builtin_values(self, arguments: list[Any], line: int) -> list[Any]:
        self._arity("values", arguments, line, 1)
        if not isinstance(arguments[0], dict):
            raise IaRuntimeError(f"'values' attend un dictionnaire (ligne {line})")
        return list(arguments[0].values())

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
        if isinstance(value, SetValue):
            return "set"
        if isinstance(value, GeneratorValue):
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
        if isinstance(value, BoundMethod):
            return "function"
        if isinstance(value, Function):
            return "function"
        if isinstance(value, Builtin):
            return "builtin"
        return "unknown"


class GeneratorValue:
    def __init__(
        self,
        interpreter: Interpreter,
        function: Function,
        arguments: list[Any],
        instance: Instance | None,
        line: int,
    ):
        self.interpreter = interpreter
        self.function = function
        self.arguments = arguments
        self.instance = instance
        self.line = line
        self.commands: queue.Queue | None = None
        self.events: queue.Queue | None = None
        self.thread: threading.Thread | None = None
        self.finished = False

    def __iter__(self) -> GeneratorValue:
        return self

    def __next__(self) -> Any:
        return self.next_value()

    def next_value(self) -> Any:
        if self.finished:
            raise StopIteration
        if threading.current_thread() is self.thread:
            raise IaRuntimeError("Itération recursive d’un générateur")
        if self.thread is None:
            self.commands = queue.Queue()
            self.events = queue.Queue()
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()
        else:
            self.commands.put("next")
        kind, payload = self.events.get()
        if kind == "yield":
            return payload
        self.finished = True
        self.thread.join()
        if kind in {"return", "closed"}:
            raise StopIteration
        if kind == "error":
            if isinstance(payload, BaseException):
                raise payload
            raise IaRuntimeError(str(payload))
        raise IaRuntimeError(f"Échec du générateur (ligne {self.line})")

    def yield_value(self, value: Any) -> None:
        self.events.put(("yield", value))
        command = self.commands.get()
        if command == "close":
            raise GeneratorClosed()
        if command != "next":
            raise IaRuntimeError("Commande de générateur inconnue")

    def close(self) -> None:
        if self.finished:
            return
        if threading.current_thread() is self.thread:
            raise IaRuntimeError("Impossible de fermer un générateur en cours")
        if self.thread is None:
            self.finished = True
            return
        self.commands.put("close")
        self.events.get()
        self.finished = True
        self.thread.join()

    def _run(self) -> None:
        self.interpreter._local.generator = self
        try:
            local = Environment(self.function.closure)
            if self.instance is not None:
                local.define("this", self.instance)
            if self.function.owner is not None:
                local.define("__owner", self.function.owner)
            for name, value in zip(self.function.parameters, self.arguments):
                local.define(name, value)
            self.interpreter.call_stack.append((self.function.name, self.line))
            self.interpreter.function_depth += 1
            try:
                try:
                    self.interpreter._execute_block(self.function.body, local)
                except ReturnSignal as signal:
                    if self.function.return_type is not None:
                        self.interpreter._check_type(
                            signal.value, self.function.return_type, self.line
                        )
                    self.events.put(("return", signal.value))
                    return
                if (
                    self.function.return_type is not None
                    and self.function.return_type != "none"
                ):
                    self.interpreter._check_type(
                        None, self.function.return_type, self.line
                    )
                self.events.put(("return", None))
            finally:
                self.interpreter.call_stack.pop()
                self.interpreter.function_depth -= 1
        except GeneratorClosed:
            self.events.put(("closed", None))
        except ThrowSignal as signal:
            self.events.put(
                (
                    "error",
                    IaRuntimeError(
                        f"Exception non capturée: {format_value(signal.value)}"
                    ),
                )
            )
        except Exception as error:
            self.events.put(("error", error))
        finally:
            self.interpreter._local.generator = None
