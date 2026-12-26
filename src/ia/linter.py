from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass
from typing import Any, Iterator

from . import nodes
from .runtime import to_key


@dataclass(frozen=True)
class LintIssue:
    line: int
    code: str
    message: str


class Linter:
    def __init__(self):
        self.issues: list[LintIssue] = []

    def lint(self, statements: list[nodes.Statement]) -> list[LintIssue]:
        self.issues = []
        for node, _ in _walk_with_parent(statements):
            if isinstance(node, nodes.BlockStatement):
                self._check_block(node)
            elif isinstance(node, nodes.DictionaryLiteral):
                self._check_dictionary(node)
            elif isinstance(node, (nodes.IfStatement, nodes.WhileStatement)):
                self._check_constant_condition(node)
        for node, _ in _walk_with_parent(statements):
            if isinstance(
                node, (nodes.FunctionDeclaration, nodes.FunctionExpression)
            ):
                self._analyze_function(node)
        self._analyze_module(statements)
        return sorted(
            self.issues, key=lambda issue: (issue.line, issue.code, issue.message)
        )

    def _issue(self, line: int, code: str, message: str) -> None:
        self.issues.append(LintIssue(line, code, message))

    def _check_block(self, block: nodes.BlockStatement) -> None:
        terminal = None
        for statement in block.statements:
            if terminal is not None:
                self._issue(
                    statement.line,
                    "UNREACHABLE_CODE",
                    f"Code inaccessible après '{terminal}'",
                )
                return
            if isinstance(statement, nodes.ReturnStatement):
                terminal = "return"
            elif isinstance(statement, nodes.ThrowStatement):
                terminal = "throw"
            elif isinstance(statement, nodes.BreakStatement):
                terminal = "break"
            elif isinstance(statement, nodes.ContinueStatement):
                terminal = "continue"

    def _check_constant_condition(
        self, statement: nodes.IfStatement | nodes.WhileStatement
    ) -> None:
        condition = statement.condition
        if not isinstance(condition, nodes.Literal):
            return
        if not isinstance(condition.value, bool):
            return
        keyword = "if" if isinstance(statement, nodes.IfStatement) else "while"
        value = "true" if condition.value else "false"
        self._issue(
            condition.line,
            "CONSTANT_CONDITION",
            f"Condition constante '{value}' dans '{keyword}'",
        )

    def _check_dictionary(self, dictionary: nodes.DictionaryLiteral) -> None:
        seen = set()
        for key_expression, _ in dictionary.entries:
            key = _literal_key(key_expression)
            if key is _NO_LITERAL_KEY:
                continue
            if key in seen:
                self._issue(
                    key_expression.line,
                    "DUPLICATE_KEY",
                    f"Clé de dictionnaire dupliquée {key!r}",
                )
            else:
                seen.add(key)

    def _analyze_module(self, statements: list[nodes.Statement]) -> None:
        reads = _read_names(statements)
        imports: dict[str, int] = {}
        exported: set[str] = set()
        for node in _walk_current_function(statements):
            if (
                isinstance(node, nodes.LetStatement)
                and isinstance(node.value, nodes.ImportExpression)
                and node.name not in imports
            ):
                imports[node.name] = node.line
            elif isinstance(node, nodes.ExportStatement):
                exported.add(node.declaration.name)
        for name, line in imports.items():
            if name not in reads and name not in exported:
                self._issue(
                    line,
                    "UNUSED_IMPORT",
                    f"Import '{name}' déclaré mais jamais utilisé",
                )
        self._analyze_unused_functions(statements, exported)

    def _analyze_unused_functions(
        self, statements: list[nodes.Statement], exported: set[str]
    ) -> None:
        for function in _module_functions(statements):
            if function.name in exported:
                continue
            excluded = {
                id(node) for node, _ in _walk_with_parent(function.body)
            }
            if function.name not in _read_names(statements, excluded):
                self._issue(
                    function.line,
                    "UNUSED_FUNCTION",
                    f"Fonction '{function.name}' déclarée mais jamais utilisée",
                )

    def _analyze_function(
        self,
        function: nodes.FunctionDeclaration | nodes.FunctionExpression,
    ) -> None:
        reads = _read_names((function.body, function.defaults))

        function_name = getattr(function, "name", "<anonymous>")
        for parameter in function.parameters:
            if parameter not in reads:
                self._issue(
                    function.line,
                    "UNUSED_PARAMETER",
                    f"Paramètre '{parameter}' de la fonction '{function_name}' inutilisé",
                )

        local_variables: dict[str, int] = {}
        exported: set[str] = set()
        for node in _walk_current_function(function.body):
            if isinstance(node, nodes.LetStatement) and node.name not in local_variables:
                local_variables[node.name] = node.line
            elif isinstance(node, nodes.ExportStatement):
                exported.add(node.declaration.name)

        for name, line in local_variables.items():
            if name not in reads and name not in exported:
                self._issue(
                    line,
                    "UNUSED_VARIABLE",
                    f"Variable locale '{name}' déclarée mais jamais lue",
                )


_NO_LITERAL_KEY = object()


def _read_names(node: Any, excluded: set[int] | None = None) -> set[str]:
    reads: set[str] = set()
    for child, parent in _walk_with_parent(node):
        if excluded is not None and id(child) in excluded:
            continue
        if not isinstance(child, nodes.Variable):
            continue
        if isinstance(parent, nodes.AssignStatement) and parent.target is child:
            continue
        reads.add(child.name)
    return reads


def _literal_key(node: nodes.Expression) -> Any:
    if isinstance(node, nodes.Literal):
        value = node.value
    elif (
        isinstance(node, nodes.UnaryExpression)
        and node.operator == "MINUS"
        and isinstance(node.operand, nodes.Literal)
        and isinstance(node.operand.value, (int, float))
        and not isinstance(node.operand.value, bool)
    ):
        value = -node.operand.value
    else:
        return _NO_LITERAL_KEY
    try:
        hash(value)
    except TypeError:
        return _NO_LITERAL_KEY
    return to_key(value)


def _module_functions(node: Any) -> Iterator[nodes.FunctionDeclaration]:
    if isinstance(node, (tuple, list)):
        for item in node:
            yield from _module_functions(item)
        return
    if not is_dataclass(node):
        return
    if isinstance(node, nodes.FunctionDeclaration):
        yield node
        return
    if isinstance(node, (nodes.FunctionExpression, nodes.ClassDeclaration)):
        return
    for field in fields(node):
        child = getattr(node, field.name)
        if isinstance(child, (tuple, list)):
            for item in child:
                yield from _module_functions(item)
        elif is_dataclass(child):
            yield from _module_functions(child)


def _walk_with_parent(
    node: Any, parent: nodes.Expression | nodes.Statement | None = None
) -> Iterator[tuple[Any, Any]]:
    if isinstance(node, (tuple, list)):
        for item in node:
            yield from _walk_with_parent(item, parent)
        return
    if not is_dataclass(node):
        return
    yield node, parent
    for field in fields(node):
        child = getattr(node, field.name)
        if isinstance(child, (tuple, list)):
            for item in child:
                yield from _walk_with_parent(item, node)
        elif is_dataclass(child):
            yield from _walk_with_parent(child, node)


def _walk_current_function(node: Any) -> Iterator[Any]:
    if isinstance(node, (tuple, list)):
        for item in node:
            yield from _walk_current_function(item)
        return
    if not is_dataclass(node):
        return
    if isinstance(node, (nodes.FunctionDeclaration, nodes.FunctionExpression)):
        return
    yield node
    for field in fields(node):
        child = getattr(node, field.name)
        if isinstance(child, (tuple, list)):
            for item in child:
                yield from _walk_current_function(item)
        elif is_dataclass(child):
            yield from _walk_current_function(child)
