from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any

from . import nodes
from .runtime import required_parameters


KNOWN_TYPES = {
    "int",
    "float",
    "string",
    "bool",
    "array",
    "dictionary",
    "tuple",
    "set",
    "none",
    "function",
    "class",
    "object",
    "interface",
    "generator",
}


@dataclass(frozen=True)
class TypeIssue:
    line: int
    message: str


@dataclass(frozen=True)
class FunctionSignature:
    parameters: tuple[str | None, ...]
    return_type: str | None
    min_arity: int | None = None
    max_arity: int | None = None


@dataclass
class ClassInfo:
    name: str
    superclass: str | None = None
    methods: dict[str, FunctionSignature] = field(default_factory=dict)


class Scope:
    def __init__(self, parent: Scope | None = None):
        self.parent = parent
        self.variables: dict[str, str | None] = {}
        self.functions: dict[str, FunctionSignature] = {}


class TypeChecker:
    def __init__(self):
        self.issues: list[TypeIssue] = []
        self.scopes: list[Scope] = []
        self.return_types: list[str | None] = []
        self.class_names: set[str] = set()
        self.classes: dict[str, ClassInfo] = {}
        self.current_class: str | None = None
        self.loop_depth = 0
        self.generator_depth = 0

    def check(self, statements: list[nodes.Statement]) -> list[TypeIssue]:
        self.issues = []
        self.scopes = [Scope()]
        self.return_types = []
        self.class_names = {"Exception"}
        self.classes = {
            "Exception": ClassInfo(
                "Exception",
                methods={"init": FunctionSignature((None,), "none")},
            )
        }
        self.current_class = None
        self.loop_depth = 0
        self.generator_depth = 0
        self._install_builtins()
        self._predeclare_statements(statements)
        for statement in statements:
            self._check_statement(statement)
        return list(self.issues)

    def _install_builtins(self) -> None:
        signatures = {
            "len": FunctionSignature((None,), "int"),
            "input": FunctionSignature((None,), "string", 0, 1),
            "abs": FunctionSignature((None,), None),
            "sum": FunctionSignature((None,), None),
            "min": FunctionSignature((None,), None),
            "max": FunctionSignature((None,), None),
            "sqrt": FunctionSignature((None,), "float"),
            "str": FunctionSignature((None,), "string"),
            "int": FunctionSignature((None,), "int"),
            "float": FunctionSignature((None,), "float"),
            "bool": FunctionSignature((None,), "bool"),
            "type": FunctionSignature((None,), "string"),
            "keys": FunctionSignature((None,), "array"),
            "values": FunctionSignature((None,), "array"),
            "range": FunctionSignature((None, None, None), "array<int>", 1, 3),
            "set": FunctionSignature((None,), "set", 0, 1),
            "tuple": FunctionSignature((None,), "tuple", 0, 1),
            "add": FunctionSignature((None, None), "none"),
            "remove": FunctionSignature((None, None), "none"),
            "push": FunctionSignature((None, None), "none"),
            "pop": FunctionSignature((None,), None),
            "next": FunctionSignature((None,), None),
            "close": FunctionSignature((None,), "none"),
            "contains": FunctionSignature((None, None), "bool"),
            "split": FunctionSignature((None, None), "array<string>"),
            "join": FunctionSignature((None, None), "string"),
            "replace": FunctionSignature((None, None, None), "string"),
            "trim": FunctionSignature((None,), "string"),
            "lower": FunctionSignature((None,), "string"),
            "upper": FunctionSignature((None,), "string"),
            "starts_with": FunctionSignature((None, None), "bool"),
            "ends_with": FunctionSignature((None, None), "bool"),
            "reverse": FunctionSignature((None,), None),
            "unique": FunctionSignature((None,), "array"),
            "zip": FunctionSignature((None, None), "array"),
            "enumerate": FunctionSignature((None,), "array"),
            "sort": FunctionSignature((None,), "array"),
            "map": FunctionSignature((None, None), "array"),
            "filter": FunctionSignature((None, None), "array"),
            "reduce": FunctionSignature((None, None, None), None, 2, 3),
        }
        self.scopes[0].functions.update(signatures)

    def _raw_type(self, type_name: str | None) -> str | None:
        if type_name is None:
            return None
        if type_name in KNOWN_TYPES:
            return type_name
        if type_name in self.class_names:
            return f"object<{type_name}>"
        return None

    def _raw_signature(
        self, declaration: nodes.FunctionDeclaration | nodes.FunctionExpression
    ) -> FunctionSignature:
        parameter_types = list(declaration.parameter_types)
        if len(parameter_types) < len(declaration.parameters):
            parameter_types.extend(
                [None] * (len(declaration.parameters) - len(parameter_types))
            )
        return FunctionSignature(
            tuple(self._raw_type(type_name) for type_name in parameter_types),
            self._raw_type(declaration.return_type),
            required_parameters(declaration.parameters, declaration.defaults),
        )

    def _register_class(self, statement: nodes.ClassDeclaration) -> None:
        superclass = (
            statement.superclass.name
            if isinstance(statement.superclass, nodes.Variable)
            else None
        )
        self.class_names.add(statement.name)
        self._define(statement.name, "class")
        self.classes[statement.name] = ClassInfo(
            statement.name,
            superclass,
            {method.name: self._raw_signature(method) for method in statement.methods},
        )

    def _predeclare_statements(self, statements: list[nodes.Statement]) -> None:
        declarations = [
            statement.declaration
            if isinstance(statement, nodes.ExportStatement)
            else statement
            for statement in statements
        ]
        for declaration in declarations:
            if isinstance(declaration, nodes.ClassDeclaration):
                self.class_names.add(declaration.name)
                self._define(declaration.name, "class")
        for declaration in declarations:
            if isinstance(declaration, nodes.ClassDeclaration):
                self._register_class(declaration)
            elif isinstance(declaration, nodes.FunctionDeclaration):
                self._define_function(
                    declaration.name, self._raw_signature(declaration)
                )

    def _push_scope(self) -> None:
        self.scopes.append(Scope(self.scopes[-1]))

    def _pop_scope(self) -> None:
        self.scopes.pop()

    def _define(self, name: str, type_name: str | None) -> None:
        self.scopes[-1].variables[name] = type_name

    def _get(self, name: str) -> str | None:
        for scope in reversed(self.scopes):
            if name in scope.variables:
                return scope.variables[name]
        return None

    def _is_defined(self, name: str) -> bool:
        return any(name in scope.variables for scope in self.scopes)

    def _assign(self, name: str, type_name: str | None) -> None:
        for scope in reversed(self.scopes):
            if name in scope.variables:
                scope.variables[name] = type_name
                return
        self._define(name, type_name)

    def _define_function(self, name: str, signature: FunctionSignature) -> None:
        self.scopes[-1].functions[name] = signature

    def _get_function(self, name: str) -> FunctionSignature | None:
        for scope in reversed(self.scopes):
            if name in scope.functions:
                return scope.functions[name]
        return None

    def _issue(self, line: int, message: str) -> None:
        self.issues.append(TypeIssue(line, message))

    def _annotation(self, type_name: str | None, line: int) -> str | None:
        if type_name is None:
            return None
        if type_name in KNOWN_TYPES:
            return type_name
        if type_name in self.class_names:
            return f"object<{type_name}>"
        self._issue(line, f"Type inconnu '{type_name}'")
        return None

    def _compatible(self, expected: str | None, actual: str | None) -> bool:
        if expected is None or actual is None:
            return True
        expected_base = self._base_type(expected)
        actual_base = self._base_type(actual)
        if expected_base != actual_base:
            return expected == "float" and actual == "int"
        if expected_base in {"array", "tuple", "set", "dictionary"}:
            if expected == expected_base or actual == actual_base:
                return True
            expected_arguments = self._type_arguments(expected)
            actual_arguments = self._type_arguments(actual)
            if expected_arguments is None or actual_arguments is None:
                return True
            if len(expected_arguments) != len(actual_arguments):
                return False
            return all(
                self._compatible(expected_item, actual_item)
                for expected_item, actual_item in zip(
                    expected_arguments, actual_arguments
                )
            )
        if expected_base == "object":
            if expected == "object" or actual == "object":
                return True
            expected_class = self._class_from_type(expected)
            actual_class = self._class_from_type(actual)
            if expected_class is None or actual_class is None:
                return expected == actual
            return self._is_subclass(actual_class, expected_class)
        return expected == actual or (expected == "float" and actual == "int")

    @staticmethod
    def _base_type(type_name: str | None) -> str | None:
        if type_name is None:
            return None
        for base in ("array", "tuple", "set", "dictionary", "object"):
            if type_name.startswith(base + "<") and type_name.endswith(">"):
                return base
        return type_name

    @staticmethod
    def _type_arguments(type_name: str | None) -> tuple[str, ...] | None:
        if type_name is None or "<" not in type_name or not type_name.endswith(">"):
            return None
        content = type_name[type_name.index("<") + 1 : -1]
        if not content:
            return ()
        arguments = []
        depth = 0
        start = 0
        for index, character in enumerate(content):
            if character == "<":
                depth += 1
            elif character == ">":
                depth -= 1
            elif character == "," and depth == 0:
                arguments.append(content[start:index].strip())
                start = index + 1
        arguments.append(content[start:].strip())
        return tuple(arguments)

    def _common_type(self, types: list[str | None]) -> str | None:
        if not types or any(type_name is None for type_name in types):
            return None
        first = types[0]
        if all(type_name == first for type_name in types):
            return first
        if all(self._is_number(type_name) for type_name in types):
            return "float" if "float" in types else "int"
        return None

    def _collection_type(self, base: str, types: list[str | None]) -> str:
        if not types:
            return base
        element_type = self._common_type(types)
        return f"{base}<{element_type}>" if element_type is not None else base

    def _tuple_type(self, types: list[str | None]) -> str:
        if not types or any(type_name is None for type_name in types):
            return "tuple"
        return "tuple<" + ",".join(types) + ">"

    def _dictionary_type(
        self, keys: list[str | None], values: list[str | None]
    ) -> str:
        if not keys or not values:
            return "dictionary"
        key_type = self._common_type(keys)
        value_type = self._common_type(values)
        if key_type is None or value_type is None:
            return "dictionary"
        return f"dictionary<{key_type},{value_type}>"

    def _element_type(self, type_name: str | None) -> str | None:
        base = self._base_type(type_name)
        if base == "string":
            return "string"
        arguments = self._type_arguments(type_name)
        if base in {"array", "set", "dictionary"} and arguments:
            return arguments[0]
        if base == "tuple" and arguments:
            return self._common_type(list(arguments))
        return None

    def _class_from_type(self, type_name: str | None) -> str | None:
        if self._base_type(type_name) != "object":
            return None
        arguments = self._type_arguments(type_name)
        return arguments[0] if arguments else None

    def _is_subclass(self, class_name: str, parent_name: str) -> bool:
        current: str | None = class_name
        visited: set[str] = set()
        while current is not None and current not in visited:
            if current == parent_name:
                return True
            visited.add(current)
            info = self.classes.get(current)
            current = info.superclass if info is not None else None
        return False

    def _find_method(self, class_name: str, name: str) -> FunctionSignature | None:
        current: str | None = class_name
        visited: set[str] = set()
        while current is not None and current not in visited:
            visited.add(current)
            info = self.classes.get(current)
            if info is None:
                return None
            if name in info.methods:
                return info.methods[name]
            current = info.superclass
        return None

    def _check_compatible(
        self,
        expected: str | None,
        actual: str | None,
        line: int,
        context: str,
    ) -> None:
        if not self._compatible(expected, actual):
            self._issue(
                line, f"{context}: attendu '{expected}', obtenu '{actual}'"
            )

    def _check_statement(self, statement: nodes.Statement) -> None:
        if isinstance(statement, nodes.LetStatement):
            expected = self._annotation(statement.type_annotation, statement.line)
            actual = self._infer(statement.value)
            self._check_compatible(
                expected, actual, statement.line, f"Variable '{statement.name}'"
            )
            self._define(statement.name, expected or actual)
            return
        if isinstance(statement, nodes.AssignStatement):
            actual = self._infer(statement.value)
            if isinstance(statement.target, nodes.Variable):
                expected = self._get(statement.target.name)
                self._check_compatible(
                    expected,
                    actual,
                    statement.line,
                    f"Affectation à '{statement.target.name}'",
                )
                if expected is None:
                    self._assign(statement.target.name, actual)
            else:
                self._infer(statement.target)
            return
        if isinstance(statement, nodes.FunctionDeclaration):
            self._check_function(statement, statement.name)
            return
        if isinstance(statement, nodes.ClassDeclaration):
            self._register_class(statement)
            if statement.superclass is not None:
                self._infer(statement.superclass)
            for interface in statement.interfaces:
                self._infer(interface)
            for signature in statement.signatures:
                for parameter_type in signature.parameter_types:
                    self._annotation(parameter_type, signature.line)
                self._annotation(signature.return_type, signature.line)
            for method in statement.methods:
                self._check_function(method, method=True, class_name=statement.name)
            return
        if isinstance(statement, nodes.InterfaceDeclaration):
            self._define(statement.name, "interface")
            for signature in statement.methods:
                for parameter_type in signature.parameter_types:
                    self._annotation(parameter_type, signature.line)
                self._annotation(signature.return_type, signature.line)
            return
        if isinstance(statement, nodes.ExportStatement):
            self._check_statement(statement.declaration)
            return
        if isinstance(statement, nodes.IfStatement):
            self._infer(statement.condition)
            self._check_statement(statement.then_branch)
            if statement.else_branch is not None:
                self._check_statement(statement.else_branch)
            return
        if isinstance(statement, nodes.WhileStatement):
            self._infer(statement.condition)
            self.loop_depth += 1
            self._check_statement(statement.body)
            self.loop_depth -= 1
            return
        if isinstance(statement, nodes.ForStatement):
            self._push_scope()
            if statement.initializer is not None:
                self._check_statement(statement.initializer)
            self._infer(statement.condition)
            if statement.increment is not None:
                if isinstance(statement.increment, nodes.AssignStatement):
                    self._check_statement(statement.increment)
                else:
                    self._infer(statement.increment)
            self.loop_depth += 1
            self._check_statement(statement.body)
            self.loop_depth -= 1
            self._pop_scope()
            return
        if isinstance(statement, nodes.ForInStatement):
            iterable_type = self._infer(statement.iterable)
            self._check_iterable(iterable_type, statement.line)
            self._push_scope()
            if statement.declare:
                self._define(statement.name, self._element_type(iterable_type))
            self.loop_depth += 1
            self._check_statement(statement.body)
            self.loop_depth -= 1
            self._pop_scope()
            return
        if isinstance(statement, nodes.TryStatement):
            self._check_statement(statement.body)
            if statement.catch_body is not None:
                self._push_scope()
                self._define(statement.catch_name or "error", None)
                self._check_statement(statement.catch_body)
                self._pop_scope()
            if statement.finally_body is not None:
                self._check_statement(statement.finally_body)
            return
        if isinstance(statement, nodes.ThrowStatement):
            self._infer(statement.value)
            return
        if isinstance(statement, nodes.BreakStatement):
            if self.loop_depth == 0:
                self._issue(statement.line, "'break' hors d’une boucle")
            return
        if isinstance(statement, nodes.ContinueStatement):
            if self.loop_depth == 0:
                self._issue(statement.line, "'continue' hors d’une boucle")
            return
        if isinstance(statement, nodes.YieldStatement):
            if self.generator_depth == 0:
                self._issue(statement.line, "'yield' hors d’un générateur")
            if statement.value is not None:
                self._infer(statement.value)
            return
        if isinstance(statement, nodes.ReturnStatement):
            actual = (
                self._infer(statement.value)
                if statement.value is not None
                else "none"
            )
            if not self.return_types:
                self._issue(statement.line, "'return' hors d’une fonction")
            else:
                self._check_compatible(
                    self.return_types[-1], actual, statement.line, "Type de retour"
                )
            return
        if isinstance(statement, nodes.PrintStatement):
            self._infer(statement.value)
            return
        if isinstance(statement, nodes.ExpressionStatement):
            self._infer(statement.expression)
            return
        if isinstance(statement, nodes.BlockStatement):
            self._push_scope()
            self._predeclare_statements(list(statement.statements))
            for item in statement.statements:
                self._check_statement(item)
            self._pop_scope()
            return

    def _check_function(
        self,
        declaration: nodes.FunctionDeclaration | nodes.FunctionExpression,
        name: str | None = None,
        method: bool = False,
        class_name: str | None = None,
    ) -> None:
        parameter_types = list(declaration.parameter_types)
        if len(parameter_types) < len(declaration.parameters):
            parameter_types.extend(
                [None] * (len(declaration.parameters) - len(parameter_types))
            )
        parameter_types = [
            self._annotation(parameter_type, declaration.line)
            for parameter_type in parameter_types
        ]
        return_type = self._annotation(declaration.return_type, declaration.line)
        signature = FunctionSignature(
            tuple(parameter_types),
            return_type,
            required_parameters(declaration.parameters, declaration.defaults),
        )
        if return_type not in {None, "none"} and not self._contains_return(
            declaration.body
        ):
            label = name or class_name or "anonyme"
            self._issue(
                declaration.line,
                f"La fonction '{label}' doit retourner '{return_type}'",
            )
        if name is not None:
            self._define_function(name, signature)
        previous_loop_depth = self.loop_depth
        previous_generator_depth = self.generator_depth
        previous_class = self.current_class
        self.loop_depth = 0
        self.generator_depth = 1 if self._contains_yield(declaration.body) else 0
        self.current_class = class_name
        self._push_scope()
        if method:
            self._define(
                "this", f"object<{class_name}>" if class_name else "object"
            )
        defaults = declaration.defaults or (None,) * len(declaration.parameters)
        for parameter, parameter_type, default in zip(
            declaration.parameters, parameter_types, defaults
        ):
            if default is not None:
                self._check_compatible(
                    parameter_type,
                    self._infer(default),
                    default.line,
                    f"Valeur par défaut de '{parameter}'",
                )
            self._define(parameter, parameter_type)
        self._predeclare_statements(list(declaration.body.statements))
        self.return_types.append(return_type)
        for statement in declaration.body.statements:
            self._check_statement(statement)
        self.return_types.pop()
        self.loop_depth = previous_loop_depth
        self.generator_depth = previous_generator_depth
        self.current_class = previous_class
        self._pop_scope()

    def _infer(self, expression: nodes.Expression) -> str | None:
        if isinstance(expression, nodes.Literal):
            value = expression.value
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
            return None
        if isinstance(expression, nodes.Variable):
            if self._is_defined(expression.name):
                return self._get(expression.name)
            if expression.name in self.class_names:
                return "class"
            return None
        if isinstance(expression, nodes.SuperExpression):
            if self.current_class is not None:
                info = self.classes.get(self.current_class)
                if info is not None and info.superclass is not None:
                    return f"object<{info.superclass}>"
            return "object"
        if isinstance(expression, nodes.ArrayLiteral):
            return self._collection_type(
                "array", [self._infer(item) for item in expression.items]
            )
        if isinstance(expression, nodes.TupleLiteral):
            return self._tuple_type([self._infer(item) for item in expression.items])
        if isinstance(expression, nodes.SetLiteral):
            return self._collection_type(
                "set", [self._infer(item) for item in expression.items]
            )
        if isinstance(expression, nodes.ComprehensionExpression):
            return self._infer_comprehension(expression)
        if isinstance(expression, nodes.DictionaryComprehensionExpression):
            return self._infer_comprehension(expression, dictionary=True)
        if isinstance(expression, nodes.DictionaryLiteral):
            keys = []
            values = []
            for key, value in expression.entries:
                keys.append(self._infer(key))
                values.append(self._infer(value))
            return self._dictionary_type(keys, values)
        if isinstance(expression, nodes.FunctionExpression):
            self._check_function(expression)
            if self._contains_yield(expression.body):
                return "generator"
            return "function"
        if isinstance(expression, nodes.UnaryExpression):
            operand = self._infer(expression.operand)
            if expression.operator in {"NOT", "BANG"}:
                return "bool"
            if operand is not None and not self._is_number(operand):
                self._issue(
                    expression.line, "Operande numérique attendu pour 'minus'"
                )
                return None
            return operand if self._is_number(operand) else None
        if isinstance(expression, nodes.BinaryExpression):
            return self._infer_binary(expression)
        if isinstance(expression, nodes.CallExpression):
            return self._infer_call(expression)
        if isinstance(expression, nodes.ImportExpression):
            return "dictionary"
        if isinstance(expression, nodes.IndexExpression):
            object_type = self._infer(expression.object)
            index_type = self._infer(expression.index)
            base = self._base_type(object_type)
            if (
                base in {"array", "tuple", "string"}
                and index_type is not None
                and index_type != "int"
            ):
                self._issue(expression.line, "Index entier attendu")
            if base == "string":
                return "string"
            arguments = self._type_arguments(object_type)
            if base == "array" and arguments:
                return arguments[0]
            if base == "tuple" and arguments:
                if isinstance(expression.index, nodes.Literal) and isinstance(
                    expression.index.value, int
                ) and not isinstance(expression.index.value, bool):
                    index = expression.index.value
                    normalized = index if index >= 0 else len(arguments) + index
                    if normalized < 0 or normalized >= len(arguments):
                        self._issue(expression.line, "Index hors limites")
                        return None
                    return arguments[normalized]
                return self._common_type(list(arguments))
            if base == "dictionary" and arguments:
                key_type, value_type = arguments
                if index_type is not None and not self._compatible(
                    key_type, index_type
                ):
                    self._issue(expression.line, "Clé de dictionnaire incompatible")
                    return None
                return value_type
            if base == "set":
                self._issue(expression.line, "Indexation impossible sur 'set'")
            return None
        if isinstance(expression, nodes.GetPropertyExpression):
            object_type = self._infer(expression.object)
            class_name = self._class_from_type(object_type)
            if class_name is not None and self._find_method(
                class_name, expression.name
            ) is not None:
                return "function"
            return None
        return None

    def _check_iterable(self, type_name: str | None, line: int) -> None:
        if type_name is not None and self._base_type(type_name) not in {
            "array",
            "tuple",
            "string",
            "set",
            "dictionary",
            "generator",
        }:
            self._issue(line, f"Itération impossible sur '{type_name}'")

    def _infer_comprehension(
        self,
        expression: nodes.ComprehensionExpression
        | nodes.DictionaryComprehensionExpression,
        dictionary: bool = False,
    ) -> str:
        iterable_type = self._infer(expression.iterable)
        self._check_iterable(iterable_type, expression.line)
        self._push_scope()
        self._define(expression.name, self._element_type(iterable_type))
        if expression.condition is not None:
            self._infer(expression.condition)
        if dictionary:
            key_type = self._infer(expression.key)
            value_type = self._infer(expression.value)
            result = (
                f"dictionary<{key_type},{value_type}>"
                if key_type is not None and value_type is not None
                else "dictionary"
            )
        else:
            value_type = self._infer(expression.value)
            result = f"array<{value_type}>" if value_type is not None else "array"
        self._pop_scope()
        return result

    def _infer_binary(self, expression: nodes.BinaryExpression) -> str | None:
        left = self._infer(expression.left)
        right = self._infer(expression.right)
        operator = expression.operator
        if operator in {"EQUAL_EQUAL", "BANG_EQUAL"}:
            return "bool"
        if operator in {"LESS", "LESS_EQUAL", "GREATER", "GREATER_EQUAL"}:
            numeric = self._is_number(left) and self._is_number(right)
            strings = left == "string" and right == "string"
            if left is not None and right is not None and not numeric and not strings:
                self._issue(expression.line, "Operandes de comparaison incompatibles")
            return "bool"
        if operator in {"AND", "OR"}:
            return left if left == right else None
        if operator == "PLUS":
            if self._is_number(left) and self._is_number(right):
                return self._numeric_result(left, right)
            if left == "string" and right == "string":
                return "string"
            if self._base_type(left) == "array" and self._base_type(right) == "array":
                return left if left == right else "array"
            if left is not None and right is not None:
                self._issue(expression.line, "Operandes de '+' incompatibles")
            return None
        if operator in {"MINUS", "STAR", "SLASH", "PERCENT"}:
            if self._is_number(left) and self._is_number(right):
                if operator == "SLASH":
                    return "float"
                return self._numeric_result(left, right)
            if left is not None and right is not None:
                self._issue(
                    expression.line, f"Operande numérique attendu pour '{operator}'"
                )
            return None
        return None

    def _infer_call(self, expression: nodes.CallExpression) -> str | None:
        argument_types = [self._infer(argument) for argument in expression.arguments]
        callee = expression.callee
        if isinstance(callee, nodes.Variable):
            name = callee.name
            self._infer(callee)
            signature = self._get_function(name)
            if signature is not None:
                self._check_call(name, signature, argument_types, expression.line)
                return signature.return_type
            if name in self.class_names:
                initializer = self._find_method(name, "init")
                if initializer is not None:
                    self._check_call(
                        name, initializer, argument_types, expression.line
                    )
                elif argument_types:
                    self._issue(
                        expression.line,
                        f"La classe '{name}' n’a pas de constructeur",
                    )
                return f"object<{name}>"
            return None
        if isinstance(callee, nodes.GetPropertyExpression):
            object_type = self._infer(callee.object)
            class_name = self._class_from_type(object_type)
            if class_name is not None:
                signature = self._find_method(class_name, callee.name)
                if signature is not None:
                    self._check_call(
                        f"{class_name}.{callee.name}",
                        signature,
                        argument_types,
                        expression.line,
                    )
                    return signature.return_type
            return None
        self._infer(callee)
        return None

    def _check_call(
        self,
        name: str,
        signature: FunctionSignature,
        argument_types: list[str | None],
        line: int,
    ) -> None:
        minimum = (
            len(signature.parameters)
            if signature.min_arity is None
            else signature.min_arity
        )
        maximum = (
            len(signature.parameters)
            if signature.max_arity is None
            else signature.max_arity
        )
        count = len(argument_types)
        if count < minimum or count > maximum:
            expected = (
                str(minimum) if minimum == maximum else f"{minimum} à {maximum}"
            )
            self._issue(
                line,
                f"'{name}' attend {expected} argument(s), reçu {count}",
            )
            return
        for index, (expected, actual) in enumerate(
            zip(signature.parameters, argument_types)
        ):
            self._check_compatible(
                expected,
                actual,
                line,
                f"Argument {index + 1} de '{name}'",
            )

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

    def _contains_return(self, node: Any) -> bool:
        if isinstance(node, nodes.ReturnStatement):
            return True
        if isinstance(node, (nodes.FunctionExpression, nodes.FunctionDeclaration)):
            return False
        if isinstance(node, (tuple, list)):
            return any(self._contains_return(item) for item in node)
        if is_dataclass(node):
            for field in fields(node):
                if self._contains_return(getattr(node, field.name)):
                    return True
        return False

    @staticmethod
    def _is_number(type_name: str | None) -> bool:
        return type_name in {"int", "float"}

    @staticmethod
    def _numeric_result(left: str, right: str) -> str:
        return "float" if "float" in {left, right} else "int"
