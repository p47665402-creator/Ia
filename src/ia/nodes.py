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
class PromptExpression(Expression):
    value: Expression
    line: int


@dataclass(frozen=True)
class AskExpression(Expression):
    template: Expression
    inputs: tuple[tuple[str, Expression], ...]
    line: int


@dataclass(frozen=True)
class LetStatement(Statement):
    name: str
    value: Expression
    line: int


@dataclass(frozen=True)
class PrintStatement(Statement):
    value: Expression
    line: int
