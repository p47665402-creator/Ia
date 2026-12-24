from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass
from typing import Any

from . import nodes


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
        self.loop_depth = 0
        self.generator_depth = 0

    def check(self, statements: list[nodes.Statement]) -> list[TypeIssue]:
        self.issues = []
        self.scopes = [Scope()]
        self.return_types = []
        self.class_names = {"Exception"}
        self.loop_depth = 0
        self.generator_depth = 0
        self._install_builtins()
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
            "range": FunctionSignature((None, None, None), "array", 1, 3),
            "set": FunctionSignature((None,), "set", 0, 1),
            "tuple": FunctionSignature((None,), "tuple", 0, 1),
            "add": FunctionSignature((None, None), "none"),
            "remove": FunctionSignature((None, None), "none"),
            "push": FunctionSignature((None, None), "none"),
            "pop": FunctionSignature((None,), None),
            "next": FunctionSignature((None,), None),
            "close": FunctionSignature((None,), "none"),
            "contains": FunctionSignature((None, None), "bool"),
            "split": FunctionSignature((None, None), "array"),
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
        if type_name not in KNOWN_TYPES:
            self._issue(line, f"Type inconnu '{type_name}'")
            return None
        return type_name

    def _compatible(self, expected: str | None, actual: str | None) -> bool:
        if expected is None or actual is None:
            return True
        if expected == actual:
            return True
        return expected == "float" and actual == "int"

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
            self.class_names.add(statement.name)
            self._define(statement.name, "class")
            if statement.superclass is not None:
                self._infer(statement.superclass)
            for interface in statement.interfaces:
                self._infer(interface)
            for signature in statement.signatures:
                for parameter_type in signature.parameter_types:
                    self._annotation(parameter_type, signature.line)
                self._annotation(signature.return_type, signature.line)
            for method in statement.methods:
                self._check_function(method, method=True)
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
                self._define(
                    statement.name,
                    "string" if iterable_type == "string" else None,
                )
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
            for item in statement.statements:
                self._check_statement(item)
            self._pop_scope()
            return

    def _check_function(
        self,
        declaration: nodes.FunctionDeclaration | nodes.FunctionExpression,
        name: str | None = None,
        method: bool = False,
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
        signature = FunctionSignature(tuple(parameter_types), return_type)
        if name is not None:
            self._define_function(name, signature)
        previous_loop_depth = self.loop_depth
        previous_generator_depth = self.generator_depth
        self.loop_depth = 0
        self.generator_depth = 1 if self._contains_yield(declaration.body) else 0
        self._push_scope()
        for parameter, parameter_type in zip(
            declaration.parameters, parameter_types
        ):
            self._define(parameter, parameter_type)
        if method:
            self._define("this", "object")
        self.return_types.append(return_type)
        for statement in declaration.body.statements:
            self._check_statement(statement)
        self.return_types.pop()
        self.loop_depth = previous_loop_depth
        self.generator_depth = previous_generator_depth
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
            if expression.name in self.class_names:
                return "class"
            return self._get(expression.name)
        if isinstance(expression, nodes.SuperExpression):
            return "object"
        if isinstance(expression, nodes.ArrayLiteral):
            for item in expression.items:
                self._infer(item)
            return "array"
        if isinstance(expression, nodes.TupleLiteral):
            for item in expression.items:
                self._infer(item)
            return "tuple"
        if isinstance(expression, nodes.SetLiteral):
            for item in expression.items:
                self._infer(item)
            return "set"
        if isinstance(expression, nodes.ComprehensionExpression):
            return self._infer_comprehension(expression)
        if isinstance(expression, nodes.DictionaryComprehensionExpression):
            return self._infer_comprehension(expression, dictionary=True)
        if isinstance(expression, nodes.DictionaryLiteral):
            for key, value in expression.entries:
                self._infer(key)
                self._infer(value)
            return "dictionary"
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
            if (
                object_type in {"array", "tuple", "string"}
                and index_type is not None
                and index_type != "int"
            ):
                self._issue(expression.line, "Index entier attendu")
            if object_type == "string":
                return "string"
            return None
        if isinstance(expression, nodes.GetPropertyExpression):
            self._infer(expression.object)
            return None
        return None

    def _check_iterable(self, type_name: str | None, line: int) -> None:
        if type_name is not None and type_name not in {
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
        self._define(
            expression.name, "string" if iterable_type == "string" else None
        )
        if expression.condition is not None:
            self._infer(expression.condition)
        if dictionary:
            self._infer(expression.key)
            self._infer(expression.value)
        else:
            self._infer(expression.value)
        self._pop_scope()
        return "dictionary" if dictionary else "array"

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
            if left == right and left in {"string", "array"}:
                return left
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
        self._infer(expression.callee)
        if isinstance(expression.callee, nodes.Variable):
            name = expression.callee.name
            signature = self._get_function(name)
            if signature is not None:
                self._check_call(name, signature, argument_types, expression.line)
                return signature.return_type
            if name in self.class_names:
                return "object"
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

    @staticmethod
    def _is_number(type_name: str | None) -> bool:
        return type_name in {"int", "float"}

    @staticmethod
    def _numeric_result(left: str, right: str) -> str:
        return "float" if "float" in {left, right} else "int"
