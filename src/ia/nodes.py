from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class Expression:
    pass


class Statement:
    pass


@dataclass(frozen=True)
class Literal(Expression):
    value: Any
    line: int


@dataclass(frozen=True)
class Variable(Expression):
    name: str
    line: int


@dataclass(frozen=True)
class SuperExpression(Expression):
    line: int


@dataclass(frozen=True)
class ArrayLiteral(Expression):
    items: tuple[Expression, ...]
    line: int


@dataclass(frozen=True)
class TupleLiteral(Expression):
    items: tuple[Expression, ...]
    line: int


@dataclass(frozen=True)
class SetLiteral(Expression):
    items: tuple[Expression, ...]
    line: int


@dataclass(frozen=True)
class ComprehensionExpression(Expression):
    value: Expression
    name: str
    iterable: Expression
    condition: Expression | None
    line: int


@dataclass(frozen=True)
class DictionaryComprehensionExpression(Expression):
    key: Expression
    value: Expression
    name: str
    iterable: Expression
    condition: Expression | None
    line: int


@dataclass(frozen=True)
class DictionaryLiteral(Expression):
    entries: tuple[tuple[Expression, Expression], ...]
    line: int


@dataclass(frozen=True)
class UnaryExpression(Expression):
    operator: str
    operand: Expression
    line: int


@dataclass(frozen=True)
class BinaryExpression(Expression):
    left: Expression
    operator: str
    right: Expression
    line: int


@dataclass(frozen=True)
class CallExpression(Expression):
    callee: Expression
    arguments: tuple[Expression, ...]
    line: int


@dataclass(frozen=True)
class ImportExpression(Expression):
    path: str
    line: int


@dataclass(frozen=True)
class IndexExpression(Expression):
    object: Expression
    index: Expression
    line: int


@dataclass(frozen=True)
class GetPropertyExpression(Expression):
    object: Expression
    name: str
    line: int


@dataclass(frozen=True)
class LetStatement(Statement):
    name: str
    value: Expression
    line: int
    type_annotation: str | None = None


@dataclass(frozen=True)
class AssignStatement(Statement):
    target: Expression
    value: Expression
    line: int


@dataclass(frozen=True)
class ExpressionStatement(Statement):
    expression: Expression
    line: int


@dataclass(frozen=True)
class PrintStatement(Statement):
    value: Expression
    line: int


@dataclass(frozen=True)
class BlockStatement(Statement):
    statements: tuple[Statement, ...]
    line: int


@dataclass(frozen=True)
class FunctionExpression(Expression):
    parameters: tuple[str, ...]
    body: BlockStatement
    line: int
    parameter_types: tuple[str | None, ...] = ()
    return_type: str | None = None
    defaults: tuple[Expression | None, ...] = ()


@dataclass(frozen=True)
class FunctionDeclaration(Statement):
    name: str
    parameters: tuple[str, ...]
    body: BlockStatement
    line: int
    parameter_types: tuple[str | None, ...] = ()
    return_type: str | None = None
    defaults: tuple[Expression | None, ...] = ()


@dataclass(frozen=True)
class MethodSignature(Statement):
    name: str
    parameters: tuple[str, ...]
    parameter_types: tuple[str | None, ...]
    return_type: str | None
    line: int


@dataclass(frozen=True)
class ClassDeclaration(Statement):
    name: str
    superclass: Expression | None
    methods: tuple[FunctionDeclaration, ...]
    line: int
    interfaces: tuple[Expression, ...] = ()
    is_abstract: bool = False
    signatures: tuple[MethodSignature, ...] = ()


@dataclass(frozen=True)
class InterfaceDeclaration(Statement):
    name: str
    methods: tuple[MethodSignature, ...]
    line: int


@dataclass(frozen=True)
class ExportStatement(Statement):
    declaration: LetStatement | FunctionDeclaration | ClassDeclaration | InterfaceDeclaration
    line: int


@dataclass(frozen=True)
class IfStatement(Statement):
    condition: Expression
    then_branch: Statement
    else_branch: Statement | None
    line: int


@dataclass(frozen=True)
class WhileStatement(Statement):
    condition: Expression
    body: Statement
    line: int


@dataclass(frozen=True)
class ForStatement(Statement):
    initializer: Statement | None
    condition: Expression
    increment: Expression | AssignStatement | None
    body: Statement
    line: int


@dataclass(frozen=True)
class ForInStatement(Statement):
    name: str
    iterable: Expression
    body: Statement
    declare: bool
    line: int


@dataclass(frozen=True)
class TryStatement(Statement):
    body: Statement
    catch_name: str | None
    catch_body: Statement | None
    finally_body: Statement | None
    line: int


@dataclass(frozen=True)
class ThrowStatement(Statement):
    value: Expression
    line: int


@dataclass(frozen=True)
class ReturnStatement(Statement):
    value: Expression | None
    line: int


@dataclass(frozen=True)
class YieldStatement(Statement):
    value: Expression | None
    line: int


@dataclass(frozen=True)
class BreakStatement(Statement):
    line: int


@dataclass(frozen=True)
class ContinueStatement(Statement):
    line: int
