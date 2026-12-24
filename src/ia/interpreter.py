import re
from dataclasses import dataclass
from typing import Protocol

from . import nodes
from .errors import IaRuntimeError


@dataclass(frozen=True)
class Prompt:
    template: str


class AIClient(Protocol):
    def ask(self, prompt: str) -> str:
        pass


class SimulatedAIClient:
    def ask(self, prompt: str) -> str:
        return f"[réponse simulée] {prompt}"


Value = int | float | str | bool | None | Prompt

_PLACEHOLDER = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")


def format_value(value: Value) -> str:
    if value is None:
        return "none"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, Prompt):
        return value.template
    return str(value)


class Interpreter:
    def __init__(self, client: AIClient):
        self.client = client
        self.globals: dict[str, Value] = {}
        self.output: list[str] = []

    def run(self, statements: list[nodes.Statement]) -> list[str]:
        self.globals = {}
        self.output = []
        for statement in statements:
            self._execute(statement)
        return list(self.output)

    def _execute(self, statement: nodes.Statement) -> None:
        if isinstance(statement, nodes.LetStatement):
            self.globals[statement.name] = self._evaluate(statement.value)
            return
        if isinstance(statement, nodes.PrintStatement):
            value = self._evaluate(statement.value)
            self.output.append(format_value(value))
            return
        raise IaRuntimeError("Instruction inconnue")

    def _evaluate(self, expression: nodes.Expression) -> Value:
        if isinstance(expression, nodes.Literal):
            return expression.value
        if isinstance(expression, nodes.Variable):
            if expression.name not in self.globals:
                raise IaRuntimeError(
                    f"Variable inconnue '{expression.name}' (ligne {expression.line})"
                )
            return self.globals[expression.name]
        if isinstance(expression, nodes.UnaryExpression):
            return self._unary(expression)
        if isinstance(expression, nodes.BinaryExpression):
            return self._binary(expression)
        if isinstance(expression, nodes.PromptExpression):
            value = self._evaluate(expression.value)
            if not isinstance(value, str):
                raise IaRuntimeError(
                    f"'prompt' attend une chaîne (ligne {expression.line})"
                )
            return Prompt(value)
        if isinstance(expression, nodes.AskExpression):
            return self._ask(expression)
        raise IaRuntimeError("Expression inconnue")

    def _unary(self, expression: nodes.UnaryExpression) -> Value:
        value = self._evaluate(expression.operand)
        if expression.operator == "MINUS":
            self._require_number(value, expression.line)
            return -value
        if expression.operator == "NOT":
            self._require_boolean(value, expression.line)
            return not value
        raise IaRuntimeError(f"Opérateur unaire inconnu '{expression.operator}'")

    def _binary(self, expression: nodes.BinaryExpression) -> Value:
        operator = expression.operator
        if operator == "AND":
            left = self._evaluate(expression.left)
            self._require_boolean(left, expression.line)
            if not left:
                return False
            right = self._evaluate(expression.right)
            self._require_boolean(right, expression.line)
            return right
        if operator == "OR":
            left = self._evaluate(expression.left)
            self._require_boolean(left, expression.line)
            if left:
                return True
            right = self._evaluate(expression.right)
            self._require_boolean(right, expression.line)
            return right

        left = self._evaluate(expression.left)
        right = self._evaluate(expression.right)
        if operator == "EQUAL_EQUAL":
            return self._equal(left, right)
        if operator == "BANG_EQUAL":
            return not self._equal(left, right)
        if operator == "PLUS":
            if self._is_number(left) and self._is_number(right):
                return left + right
            if isinstance(left, str) and isinstance(right, str):
                return left + right
            raise IaRuntimeError(
                f"Operande de '+' invalide (ligne {expression.line})"
            )
        if operator in {"MINUS", "STAR", "SLASH"}:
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
            return left / right
        if operator in {"LESS", "LESS_EQUAL", "GREATER", "GREATER_EQUAL"}:
            return self._compare(left, right, operator, expression.line)
        raise IaRuntimeError(f"Opérateur inconnu '{operator}'")

    def _ask(self, expression: nodes.AskExpression) -> str:
        template_value = self._evaluate(expression.template)
        if isinstance(template_value, Prompt):
            template = template_value.template
        elif isinstance(template_value, str):
            template = template_value
        else:
            raise IaRuntimeError(
                f"'ask' attend un prompt ou une chaîne (ligne {expression.line})"
            )
        inputs = {
            name: self._evaluate(value) for name, value in expression.inputs
        }
        rendered = self._interpolate(template, inputs, expression.line)
        result = self.client.ask(rendered)
        if not isinstance(result, str):
            raise IaRuntimeError("Le client IA doit retourner une chaîne")
        return result

    def _interpolate(
        self, template: str, inputs: dict[str, Value], line: int
    ) -> str:
        if template.count("{{") != template.count("}}"):
            raise IaRuntimeError(
                f"Placeholder de prompt non terminé (ligne {line})"
            )

        def replace(match: re.Match[str]) -> str:
            name = match.group(1).strip()
            if name not in inputs:
                raise IaRuntimeError(
                    f"Entrée IA inconnue '{name}' (ligne {line})"
                )
            return format_value(inputs[name])

        return _PLACEHOLDER.sub(replace, template)

    @staticmethod
    def _compare(left: Value, right: Value, operator: str, line: int) -> bool:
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

    @staticmethod
    def _equal(left: Value, right: Value) -> bool:
        if Interpreter._is_number(left) and Interpreter._is_number(right):
            return left == right
        if type(left) is not type(right):
            return False
        return left == right

    @staticmethod
    def _is_number(value: Value) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    @staticmethod
    def _require_number(value: Value, line: int) -> None:
        if not Interpreter._is_number(value):
            raise IaRuntimeError(f"Nombre attendu (ligne {line})")

    @staticmethod
    def _require_boolean(value: Value, line: int) -> None:
        if not isinstance(value, bool):
            raise IaRuntimeError(f"Booléen attendu (ligne {line})")
