from __future__ import annotations

import sys
import threading
from typing import TextIO

from . import nodes
from .errors import IaRuntimeError
from .interpreter import Builtin, Environment, format_value


class DebuggerExit(Exception):
    pass


class Debugger:
    def __init__(
        self,
        input_stream: TextIO | None = None,
        output_stream: TextIO | None = None,
        source: str | None = None,
    ):
        self.input_stream = sys.stdin if input_stream is None else input_stream
        self.output_stream = sys.stderr if output_stream is None else output_stream
        self.source = source
        self.breakpoints: set[int] = set()
        self._mode = "step"
        self._next_depth: int | None = None
        self._lock = threading.RLock()

    def before_statement(
        self,
        statement: nodes.Statement,
        environment: Environment,
        call_stack: list[tuple[str, int]],
    ) -> None:
        with self._lock:
            depth = len(call_stack)
            breakpoint_hit = statement.line in self.breakpoints
            should_stop = breakpoint_hit or self._mode == "step"
            if self._mode == "next" and self._next_depth is not None:
                should_stop = should_stop or depth <= self._next_depth
            if not should_stop:
                return
            if breakpoint_hit:
                self._mode = "step"
                self._next_depth = None
            self._prompt(statement, environment, call_stack)

    def _prompt(
        self,
        statement: nodes.Statement,
        environment: Environment,
        call_stack: list[tuple[str, int]],
    ) -> None:
        while True:
            self._write(f"ia-debug ligne {statement.line}> ")
            command_line = self.input_stream.readline()
            if command_line == "":
                self._write("\nFin des commandes ; continuation.\n")
                self._mode = "continue"
                self._next_depth = None
                return
            parts = command_line.strip().split()
            if not parts:
                continue
            command = parts[0].lower()
            if command in {"continue", "c"}:
                self._mode = "continue"
                self._next_depth = None
                return
            if command in {"step", "s"}:
                self._mode = "step"
                self._next_depth = None
                return
            if command in {"next", "n"}:
                self._mode = "next"
                self._next_depth = len(call_stack)
                return
            if command in {"break", "b"}:
                self._breakpoint(parts)
                continue
            if command in {"clear", "delete"}:
                self._clear_breakpoint(parts)
                continue
            if command in {"info", "i"}:
                self._info(parts, environment, statement.line)
                continue
            if command in {"backtrace", "bt", "where"}:
                self._backtrace(statement, call_stack)
                continue
            if command in {"list", "l"}:
                self._list(statement.line)
                continue
            if command in {"help", "h", "?"}:
                self._help()
                continue
            if command in {"quit", "q"}:
                raise DebuggerExit()
            self._write("Commande inconnue ; tapez help pour la liste.\n")

    def _breakpoint(self, parts: list[str]) -> None:
        if len(parts) == 1:
            if not self.breakpoints:
                self._write("Aucun point d’arrêt.\n")
                return
            for line in sorted(self.breakpoints):
                self._write(f"Point d’arrêt : ligne {line}\n")
            return
        if len(parts) != 2:
            self._write("Usage : break <ligne>\n")
            return
        try:
            line = int(parts[1])
        except ValueError:
            self._write("Le numéro de ligne doit être un entier.\n")
            return
        if line < 1:
            self._write("Le numéro de ligne doit être positif.\n")
            return
        self.breakpoints.add(line)
        self._write(f"Point d’arrêt ajouté ligne {line}.\n")

    def _clear_breakpoint(self, parts: list[str]) -> None:
        if len(parts) != 2:
            self._write("Usage : clear <ligne>\n")
            return
        try:
            line = int(parts[1])
        except ValueError:
            self._write("Le numéro de ligne doit être un entier.\n")
            return
        if line not in self.breakpoints:
            self._write(f"Aucun point d’arrêt ligne {line}.\n")
            return
        self.breakpoints.remove(line)
        self._write(f"Point d’arrêt supprimé ligne {line}.\n")

    def _info(
        self, parts: list[str], environment: Environment, line: int
    ) -> None:
        if len(parts) > 1:
            if len(parts) != 2:
                self._write("Usage : info [nom]\n")
                return
            name = parts[1]
            try:
                value = environment.get(name, line)
            except IaRuntimeError as error:
                self._write(f"{error}\n")
                return
            self._write(f"{name} = {format_value(value)}\n")
            return
        values: dict[str, object] = {}
        chain: list[Environment] = []
        current: Environment | None = environment
        while current is not None:
            chain.append(current)
            current = current.enclosing
        for scope in reversed(chain):
            for name, value in scope.values.items():
                if name == "Exception" or isinstance(value, Builtin):
                    continue
                values[name] = value
        if not values:
            self._write("Aucune variable visible.\n")
            return
        for name in sorted(values):
            self._write(f"{name} = {format_value(values[name])}\n")

    def _backtrace(
        self, statement: nodes.Statement, call_stack: list[tuple[str, int]]
    ) -> None:
        self._write("Backtrace :\n")
        if not call_stack:
            self._write(f"#0 <module> (ligne {statement.line})\n")
            return
        name, _ = call_stack[-1]
        self._write(f"#0 {name} (ligne {statement.line})\n")
        for index, (caller, call_line) in enumerate(
            reversed(call_stack[:-1]), start=1
        ):
            self._write(f"#{index} {caller} (appel ligne {call_line})\n")
        self._write(
            f"#{len(call_stack)} <module> (appel ligne {call_stack[0][1]})\n"
        )

    def _list(self, line: int) -> None:
        if self.source is None:
            self._write("Code source indisponible.\n")
            return
        lines = self.source.splitlines()
        start = max(1, line - 2)
        end = min(len(lines), line + 2)
        for number in range(start, end + 1):
            marker = "=>" if number == line else "  "
            self._write(f"{marker} {number:4d} {lines[number - 1]}\n")

    def _help(self) -> None:
        self._write(
            "Commandes :\n"
            "  break <ligne>  ajoute un point d’arrêt (break sans argument les liste)\n"
            "  clear <ligne>  supprime un point d’arrêt\n"
            "  step           exécute l’instruction suivante\n"
            "  next           exécute l’instruction sans entrer dans un appel\n"
            "  continue       continue jusqu’au prochain point d’arrêt\n"
            "  info [nom]     affiche les variables visibles ou une variable\n"
            "  bt             affiche la pile d’appels\n"
            "  list           affiche le code autour de la ligne courante\n"
            "  quit           arrête le débogage\n"
        )

    def _write(self, text: str) -> None:
        self.output_stream.write(text)
        self.output_stream.flush()
