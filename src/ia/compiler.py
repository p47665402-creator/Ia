from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import nodes
from .errors import IaRuntimeError


@dataclass(frozen=True)
class Instruction:
    opcode: str
    arg: Any = None
    line: int = 0


@dataclass(frozen=True)
class CompiledFunction:
    name: str
    parameters: tuple[str, ...]
    instructions: tuple[Instruction, ...]


@dataclass(frozen=True)
class CompiledProgram:
    instructions: tuple[Instruction, ...]


def disassemble(program: CompiledProgram) -> list[str]:
    lines = []
    for index, instruction in enumerate(program.instructions):
        argument = instruction.arg
        if isinstance(argument, CompiledFunction):
            rendered = f" <fn {argument.name}>"
        elif argument is None:
            rendered = ""
        else:
            rendered = f" {argument!r}"
        lines.append(
            f"{index:04d} ligne {instruction.line}: "
            f"{instruction.opcode}{rendered}"
        )
    return lines


class Compiler:
    def __init__(self, function_depth: int = 0):
        self.function_depth = function_depth
        self.instructions: list[Instruction] = []
        self.scope_depth = 0
        self.loops: list[dict[str, Any]] = []

    def compile(self, statements: list[nodes.Statement]) -> CompiledProgram:
        self.instructions = []
        self.scope_depth = 0
        self.loops = []
        for statement in statements:
            self._statement(statement)
        line = statements[-1].line if statements else 0
        self._emit("HALT", line=line)
        return CompiledProgram(tuple(self.instructions))

    def _emit(self, opcode: str, arg: Any = None, line: int = 0) -> int:
        self.instructions.append(Instruction(opcode, arg, line))
        return len(self.instructions) - 1

    def _patch(self, index: int, target: int) -> None:
        instruction = self.instructions[index]
        self.instructions[index] = Instruction(
            instruction.opcode, target, instruction.line
        )

    def _unsupported(self, feature: str, line: int) -> None:
        raise IaRuntimeError(
            f"Fonctionnalité '{feature}' non prise en charge par la VM (ligne {line})"
        )

    def _statement(self, statement: nodes.Statement) -> None:
        if isinstance(statement, nodes.LetStatement):
            self._let(statement)
            return
        if isinstance(statement, nodes.AssignStatement):
            self._assign(statement)
            return
        if isinstance(statement, nodes.ExpressionStatement):
            self._expression(statement.expression)
            self._emit("POP", line=statement.line)
            return
        if isinstance(statement, nodes.PrintStatement):
            self._expression(statement.value)
            self._emit("PRINT", line=statement.line)
            return
        if isinstance(statement, nodes.BlockStatement):
            self._block(statement)
            return
        if isinstance(statement, nodes.FunctionDeclaration):
            self._function_declaration(statement)
            return
        if isinstance(statement, nodes.IfStatement):
            self._if(statement)
            return
        if isinstance(statement, nodes.WhileStatement):
            self._while(statement)
            return
        if isinstance(statement, nodes.ForStatement):
            self._for(statement)
            return
        if isinstance(statement, nodes.ForInStatement):
            self._for_in(statement)
            return
        if isinstance(statement, nodes.ReturnStatement):
            self._return(statement)
            return
        if isinstance(statement, nodes.BreakStatement):
            self._loop_jump(statement, "breaks")
            return
        if isinstance(statement, nodes.ContinueStatement):
            self._loop_jump(statement, "continues")
            return
        self._unsupported(type(statement).__name__, statement.line)

    def _let(self, statement: nodes.LetStatement) -> None:
        if statement.type_annotation is not None:
            self._unsupported("annotations de types dans la VM", statement.line)
        self._expression(statement.value)
        self._emit("DEFINE_VAR", statement.name, statement.line)

    def _assign(self, statement: nodes.AssignStatement) -> None:
        target = statement.target
        if isinstance(target, nodes.Variable):
            self._expression(statement.value)
            self._emit("SET_VAR", target.name, target.line)
            return
        if isinstance(target, nodes.IndexExpression):
            self._expression(statement.value)
            self._expression(target.object)
            self._expression(target.index)
            self._emit("SET_INDEX", line=statement.line)
            return
        self._unsupported("cette cible d’affectation", statement.line)

    def _block(self, statement: nodes.BlockStatement) -> None:
        self._emit("ENTER_SCOPE", line=statement.line)
        self.scope_depth += 1
        for item in statement.statements:
            self._statement(item)
        self.scope_depth -= 1
        self._emit("LEAVE_SCOPE", line=statement.line)

    def _function_declaration(self, statement: nodes.FunctionDeclaration) -> None:
        self._check_function_annotations(statement)
        function = self._compile_function(statement)
        self._emit("FUNCTION", function, statement.line)
        self._emit("DEFINE_VAR", statement.name, statement.line)

    def _check_function_annotations(self, statement: nodes.FunctionDeclaration) -> None:
        if statement.return_type is not None or any(
            type_name is not None for type_name in statement.parameter_types
        ):
            self._unsupported("annotations de types dans la VM", statement.line)

    def _compile_function(
        self, statement: nodes.FunctionDeclaration | nodes.FunctionExpression
    ) -> CompiledFunction:
        compiler = Compiler(self.function_depth + 1)
        compiler._statement(statement.body)
        name = (
            statement.name
            if isinstance(statement, nodes.FunctionDeclaration)
            else "<anonymous>"
        )
        return CompiledFunction(name, statement.parameters, tuple(compiler.instructions))

    def _if(self, statement: nodes.IfStatement) -> None:
        self._expression(statement.condition)
        else_jump = self._emit("JUMP_IF_FALSE", line=statement.line)
        self._statement(statement.then_branch)
        end_jump = self._emit("JUMP", line=statement.line)
        self._patch(else_jump, len(self.instructions))
        if statement.else_branch is not None:
            self._statement(statement.else_branch)
        self._patch(end_jump, len(self.instructions))

    def _while(self, statement: nodes.WhileStatement) -> None:
        start = len(self.instructions)
        self._expression(statement.condition)
        exit_jump = self._emit("JUMP_IF_FALSE", line=statement.line)
        loop = {"scope_depth": self.scope_depth, "breaks": [], "continues": []}
        self.loops.append(loop)
        self._statement(statement.body)
        self.loops.pop()
        self._emit("JUMP", start, statement.line)
        end = len(self.instructions)
        self._patch(exit_jump, end)
        for jump in loop["continues"]:
            self._patch(jump, start)
        for jump in loop["breaks"]:
            self._patch(jump, end)

    def _for(self, statement: nodes.ForStatement) -> None:
        self._emit("ENTER_SCOPE", line=statement.line)
        self.scope_depth += 1
        if statement.initializer is not None:
            self._statement(statement.initializer)
        start = len(self.instructions)
        self._expression(statement.condition)
        exit_jump = self._emit("JUMP_IF_FALSE", line=statement.line)
        loop = {"scope_depth": self.scope_depth, "breaks": [], "continues": []}
        self.loops.append(loop)
        self._statement(statement.body)
        self.loops.pop()
        increment_start = len(self.instructions)
        if statement.increment is not None:
            if isinstance(statement.increment, nodes.AssignStatement):
                self._statement(statement.increment)
            else:
                self._expression(statement.increment)
                self._emit("POP", line=statement.line)
        self._emit("JUMP", start, statement.line)
        leave_index = len(self.instructions)
        self._emit("LEAVE_SCOPE", line=statement.line)
        self.scope_depth -= 1
        self._patch(exit_jump, leave_index)
        for jump in loop["continues"]:
            self._patch(jump, increment_start)
        for jump in loop["breaks"]:
            self._patch(jump, leave_index)

    def _for_in(self, statement: nodes.ForInStatement) -> None:
        self._expression(statement.iterable)
        self._emit("ITER_BEGIN", line=statement.line)
        self._emit("ENTER_SCOPE", line=statement.line)
        self.scope_depth += 1
        start = len(self.instructions)
        iterator_exit = self._emit("ITER_NEXT", line=statement.line)
        if statement.declare:
            self._emit("DEFINE_VAR", statement.name, statement.line)
        else:
            self._emit("SET_VAR", statement.name, statement.line)
        loop = {
            "scope_depth": self.scope_depth,
            "breaks": [],
            "continues": [],
            "iterator": True,
        }
        self.loops.append(loop)
        self._statement(statement.body)
        self.loops.pop()
        self._emit("JUMP", start, statement.line)
        leave_index = len(self.instructions)
        self._emit("LEAVE_SCOPE", line=statement.line)
        self.scope_depth -= 1
        self._patch(iterator_exit, leave_index)
        for jump in loop["continues"]:
            self._patch(jump, start)
        for jump in loop["breaks"]:
            self._patch(jump, leave_index)

    def _return(self, statement: nodes.ReturnStatement) -> None:
        if self.function_depth == 0:
            raise IaRuntimeError(f"'return' hors d’une fonction (ligne {statement.line})")
        if statement.value is None:
            self._emit("CONSTANT", None, statement.line)
        else:
            self._expression(statement.value)
        self._emit("RETURN", line=statement.line)

    def _loop_jump(self, statement: nodes.Statement, kind: str) -> None:
        if not self.loops:
            label = "break" if kind == "breaks" else "continue"
            raise IaRuntimeError(f"'{label}' hors d’une boucle (ligne {statement.line})")
        loop = self.loops[-1]
        if kind == "breaks" and loop.get("iterator", False):
            self._emit("POP", line=statement.line)
        for _ in range(self.scope_depth - loop["scope_depth"]):
            self._emit("LEAVE_SCOPE", line=statement.line)
        jump = self._emit("JUMP", line=statement.line)
        loop[kind].append(jump)

    def _expression(self, expression: nodes.Expression) -> None:
        if isinstance(expression, nodes.Literal):
            self._emit("CONSTANT", expression.value, expression.line)
            return
        if isinstance(expression, nodes.Variable):
            self._emit("GET_VAR", expression.name, expression.line)
            return
        if isinstance(expression, nodes.ArrayLiteral):
            for item in expression.items:
                self._expression(item)
            self._emit("BUILD_LIST", len(expression.items), expression.line)
            return
        if isinstance(expression, nodes.TupleLiteral):
            for item in expression.items:
                self._expression(item)
            self._emit("BUILD_TUPLE", len(expression.items), expression.line)
            return
        if isinstance(expression, nodes.DictionaryLiteral):
            for key, value in expression.entries:
                self._expression(key)
                self._expression(value)
            self._emit("BUILD_DICT", len(expression.entries), expression.line)
            return
        if isinstance(expression, nodes.SetLiteral):
            for item in expression.items:
                self._expression(item)
            self._emit("BUILD_SET", len(expression.items), expression.line)
            return
        if isinstance(expression, nodes.FunctionExpression):
            if expression.return_type is not None or any(
                type_name is not None for type_name in expression.parameter_types
            ):
                self._unsupported("annotations de types dans la VM", expression.line)
            function = self._compile_function(expression)
            self._emit("FUNCTION", function, expression.line)
            return
        if isinstance(expression, nodes.UnaryExpression):
            self._expression(expression.operand)
            self._emit("UNARY", expression.operator, expression.line)
            return
        if isinstance(expression, nodes.BinaryExpression):
            self._binary(expression)
            return
        if isinstance(expression, nodes.CallExpression):
            self._expression(expression.callee)
            for argument in expression.arguments:
                self._expression(argument)
            self._emit("CALL", len(expression.arguments), expression.line)
            return
        if isinstance(expression, nodes.IndexExpression):
            self._expression(expression.object)
            self._expression(expression.index)
            self._emit("INDEX", line=expression.line)
            return
        self._unsupported(type(expression).__name__, expression.line)

    def _binary(self, expression: nodes.BinaryExpression) -> None:
        if expression.operator == "AND":
            self._expression(expression.left)
            end_jump = self._emit("JUMP_IF_FALSE_KEEP", line=expression.line)
            self._emit("POP", line=expression.line)
            self._expression(expression.right)
            self._patch(end_jump, len(self.instructions))
            return
        if expression.operator == "OR":
            self._expression(expression.left)
            end_jump = self._emit("JUMP_IF_TRUE_KEEP", line=expression.line)
            self._emit("POP", line=expression.line)
            self._expression(expression.right)
            self._patch(end_jump, len(self.instructions))
            return
        self._expression(expression.left)
        self._expression(expression.right)
        self._emit("BINARY", expression.operator, expression.line)


def compile_program(statements: list[nodes.Statement]) -> CompiledProgram:
    return Compiler().compile(statements)
