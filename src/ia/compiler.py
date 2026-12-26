from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass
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
    parameter_types: tuple[str | None, ...] = ()
    return_type: str | None = None
    is_generator: bool = False
    required: int = 0


@dataclass(frozen=True)
class CompiledProgram:
    instructions: tuple[Instruction, ...]


@dataclass
class TrySpec:
    body_end: int = 0
    catch_start: int | None = None
    catch_end: int | None = None
    finally_start: int | None = None
    end_ip: int = 0


@dataclass
class JumpSpec:
    target: int = 0
    target_depth: int = 0
    iterator: bool = False


@dataclass
class ClassSpec:
    name: str
    methods: dict[str, CompiledFunction]
    is_abstract: bool
    signatures: dict[str, nodes.MethodSignature]
    interface_count: int


@dataclass
class InterfaceSpec:
    name: str
    methods: dict[str, nodes.MethodSignature]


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
        self.temporary_counter = 0

    def compile(self, statements: list[nodes.Statement]) -> CompiledProgram:
        self.instructions = []
        self.scope_depth = 0
        self.loops = []
        self.temporary_counter = 0
        self._hoist_functions(statements)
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

    def _temporary_name(self) -> str:
        self.temporary_counter += 1
        return f"<comp:{self.temporary_counter}>"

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
        if isinstance(statement, nodes.ClassDeclaration):
            self._class_declaration(statement)
            return
        if isinstance(statement, nodes.InterfaceDeclaration):
            self._interface_declaration(statement)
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
        if isinstance(statement, nodes.ExportStatement):
            self._statement(statement.declaration)
            self._emit("EXPORT", statement.declaration.name, statement.line)
            return
        if isinstance(statement, nodes.TryStatement):
            self._try(statement)
            return
        if isinstance(statement, nodes.ThrowStatement):
            self._expression(statement.value)
            self._emit("THROW", line=statement.line)
            return
        if isinstance(statement, nodes.YieldStatement):
            if statement.value is None:
                self._emit("CONSTANT", None, statement.line)
            else:
                self._expression(statement.value)
            self._emit("YIELD", line=statement.line)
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
        self._expression(statement.value)
        if statement.type_annotation is not None:
            self._emit("CHECK_TYPE", statement.type_annotation, statement.line)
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
        if isinstance(target, nodes.GetPropertyExpression):
            self._expression(statement.value)
            self._expression(target.object)
            self._emit("SET_PROPERTY", target.name, statement.line)
            return
        self._unsupported("cette cible d’affectation", statement.line)

    def _block(self, statement: nodes.BlockStatement) -> None:
        self._emit("ENTER_SCOPE", line=statement.line)
        self.scope_depth += 1
        self._hoist_functions(list(statement.statements))
        for item in statement.statements:
            self._statement(item)
        self.scope_depth -= 1
        self._emit("LEAVE_SCOPE", line=statement.line)

    def _class_declaration(self, statement: nodes.ClassDeclaration) -> None:
        if statement.superclass is None:
            self._emit("CONSTANT", None, statement.line)
        else:
            self._expression(statement.superclass)
        for interface in statement.interfaces:
            self._expression(interface)
        methods = {
            method.name: self._compile_function(method)
            for method in statement.methods
        }
        spec = ClassSpec(
            statement.name,
            methods,
            statement.is_abstract,
            {signature.name: signature for signature in statement.signatures},
            len(statement.interfaces),
        )
        self._emit("CLASS", spec, statement.line)
        self._emit("DEFINE_VAR", statement.name, statement.line)

    def _interface_declaration(self, statement: nodes.InterfaceDeclaration) -> None:
        spec = InterfaceSpec(
            statement.name,
            {method.name: method for method in statement.methods},
        )
        self._emit("INTERFACE", spec, statement.line)
        self._emit("DEFINE_VAR", statement.name, statement.line)

    def _hoist_functions(self, statements: list[nodes.Statement]) -> None:
        for statement in statements:
            declaration = (
                statement.declaration
                if isinstance(statement, nodes.ExportStatement)
                else statement
            )
            if isinstance(declaration, nodes.FunctionDeclaration):
                self._function_declaration(declaration)

    def _function_declaration(self, statement: nodes.FunctionDeclaration) -> None:
        function = self._compile_function(statement)
        self._emit("FUNCTION", function, statement.line)
        self._emit("DEFINE_VAR", statement.name, statement.line)

    def _compile_function(
        self, statement: nodes.FunctionDeclaration | nodes.FunctionExpression
    ) -> CompiledFunction:
        compiler = Compiler(self.function_depth + 1)
        for index, default in enumerate(statement.defaults):
            if default is None:
                continue
            parameter = statement.parameters[index]
            skip = JumpSpec()
            compiler._emit("JUMP_IF_DEFINED", (parameter, skip), default.line)
            compiler._expression(default)
            type_name = statement.parameter_types[index]
            if type_name is not None:
                compiler._emit("CHECK_TYPE", type_name, default.line)
            compiler._emit("DEFINE_VAR", parameter, default.line)
            skip.target = len(compiler.instructions)
        compiler._statement(statement.body)
        name = (
            statement.name
            if isinstance(statement, nodes.FunctionDeclaration)
            else "<anonymous>"
        )
        return CompiledFunction(
            name,
            statement.parameters,
            tuple(compiler.instructions),
            statement.parameter_types,
            statement.return_type,
            self._contains_yield(statement.body),
            len(statement.parameters)
            - sum(1 for default in statement.defaults if default is not None),
        )

    def _contains_yield(self, node: Any) -> bool:
        if isinstance(node, nodes.YieldStatement):
            return True
        if isinstance(node, (nodes.FunctionExpression, nodes.FunctionDeclaration)):
            return False
        if isinstance(node, (tuple, list)):
            return any(self._contains_yield(item) for item in node)
        if is_dataclass(node):
            return any(
                self._contains_yield(getattr(node, field.name))
                for field in fields(node)
            )
        return False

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
        for spec in loop["continues"]:
            spec.target = start
        for spec in loop["breaks"]:
            spec.target = end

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
        self._emit("COPY_SCOPE", line=statement.line)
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
        for spec in loop["continues"]:
            spec.target = increment_start
        for spec in loop["breaks"]:
            spec.target = leave_index

    def _for_in(self, statement: nodes.ForInStatement) -> None:
        self._expression(statement.iterable)
        self._emit("ITER_BEGIN", line=statement.line)
        self._emit("ENTER_SCOPE", line=statement.line)
        self.scope_depth += 1
        start = len(self.instructions)
        iterator_exit = self._emit("ITER_NEXT", line=statement.line)
        if statement.declare:
            self._emit("COPY_SCOPE", line=statement.line)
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
        for spec in loop["continues"]:
            spec.target = start
        for spec in loop["breaks"]:
            spec.target = leave_index

    def _try(self, statement: nodes.TryStatement) -> None:
        spec = TrySpec()
        self._emit("PUSH_HANDLER", spec, statement.line)
        self._statement(statement.body)
        spec.body_end = len(self.instructions)
        self._emit("POP_HANDLER", spec, statement.line)
        if statement.catch_body is not None:
            spec.catch_start = len(self.instructions)
            self._emit("ENTER_SCOPE", line=statement.line)
            self.scope_depth += 1
            self._emit("DEFINE_VAR", statement.catch_name or "error", statement.line)
            self._statement(statement.catch_body)
            spec.catch_end = len(self.instructions)
            self._emit("LEAVE_SCOPE", line=statement.line)
            self.scope_depth -= 1
            self._emit("POP_HANDLER", spec, statement.line)
        if statement.finally_body is not None:
            spec.finally_start = len(self.instructions)
            self._statement(statement.finally_body)
            self._emit("END_FINALLY", spec, statement.line)
        spec.end_ip = len(self.instructions)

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
        spec = JumpSpec(
            target_depth=loop["scope_depth"],
            iterator=kind == "breaks" and loop.get("iterator", False),
        )
        opcode = "BREAK" if kind == "breaks" else "CONTINUE"
        self._emit(opcode, spec, statement.line)
        loop[kind].append(spec)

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
        if isinstance(expression, nodes.ComprehensionExpression):
            self._comprehension(expression)
            return
        if isinstance(expression, nodes.DictionaryComprehensionExpression):
            self._dictionary_comprehension(expression)
            return
        if isinstance(expression, nodes.ImportExpression):
            self._emit("IMPORT", expression.path, expression.line)
            return
        if isinstance(expression, nodes.FunctionExpression):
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
        if isinstance(expression, nodes.SuperExpression):
            self._emit("SUPER", line=expression.line)
            return
        if isinstance(expression, nodes.GetPropertyExpression):
            self._expression(expression.object)
            self._emit("GET_PROPERTY", expression.name, expression.line)
            return
        if isinstance(expression, nodes.IndexExpression):
            self._expression(expression.object)
            self._expression(expression.index)
            self._emit("INDEX", line=expression.line)
            return
        self._unsupported(type(expression).__name__, expression.line)

    def _comprehension(self, expression: nodes.ComprehensionExpression) -> None:
        self._compile_comprehension(expression, False)

    def _dictionary_comprehension(
        self, expression: nodes.DictionaryComprehensionExpression
    ) -> None:
        self._compile_comprehension(expression, True)

    def _compile_comprehension(self, expression: Any, dictionary: bool) -> None:
        result_name = self._temporary_name()
        line = expression.line
        self._expression(expression.iterable)
        self._emit("ITER_BEGIN", line=line)
        self._emit("ENTER_SCOPE", line=line)
        self.scope_depth += 1
        if dictionary:
            self._emit("BUILD_DICT", 0, line)
        else:
            self._emit("BUILD_LIST", 0, line)
        self._emit("DEFINE_VAR", result_name, line)
        start = len(self.instructions)
        iterator_exit = self._emit("ITER_NEXT", line=line)
        self._emit("ENTER_SCOPE", line=line)
        self.scope_depth += 1
        self._emit("DEFINE_VAR", expression.name, line)
        condition_exit = None
        if expression.condition is not None:
            self._expression(expression.condition)
            condition_exit = self._emit("JUMP_IF_FALSE", line=line)
        if dictionary:
            self._expression(expression.key)
            self._expression(expression.value)
            self._emit("DICT_APPEND", result_name, line)
        else:
            self._expression(expression.value)
            self._emit("APPEND", result_name, line)
        leave_index = len(self.instructions)
        self._emit("LEAVE_SCOPE", line=line)
        self.scope_depth -= 1
        if condition_exit is not None:
            self._patch(condition_exit, leave_index)
        self._emit("JUMP", start, line)
        result_index = len(self.instructions)
        self._emit("GET_VAR", result_name, line)
        self._emit("LEAVE_SCOPE", line=line)
        self.scope_depth -= 1
        self._patch(iterator_exit, result_index)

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
