from .errors import IaSyntaxError
from .tokens import Token


KEYWORDS = {
    "let": "LET",
    "fn": "FN",
    "import": "IMPORT",
    "export": "EXPORT",
    "if": "IF",
    "else": "ELSE",
    "while": "WHILE",
    "for": "FOR",
    "in": "IN",
    "class": "CLASS",
    "abstract": "ABSTRACT",
    "interface": "INTERFACE",
    "implements": "IMPLEMENTS",
    "extends": "EXTENDS",
    "super": "SUPER",
    "this": "THIS",
    "try": "TRY",
    "catch": "CATCH",
    "finally": "FINALLY",
    "throw": "THROW",
    "yield": "YIELD",
    "return": "RETURN",
    "break": "BREAK",
    "continue": "CONTINUE",
    "print": "PRINT",
    "true": "TRUE",
    "false": "FALSE",
    "none": "NONE",
    "and": "AND",
    "or": "OR",
    "not": "NOT",
}

MAX_SOURCE_CHARACTERS = 1_000_000
MAX_TOKENS = 200_000
MAX_NUMBER_DIGITS = 4_300


SINGLE_CHAR_TOKENS = {
    "+": "PLUS",
    "-": "MINUS",
    "*": "STAR",
    "/": "SLASH",
    "%": "PERCENT",
    "(": "LPAREN",
    ")": "RPAREN",
    "{": "LBRACE",
    "}": "RBRACE",
    "[": "LBRACKET",
    "]": "RBRACKET",
    ",": "COMMA",
    ";": "SEMICOLON",
    ":": "COLON",
    ".": "DOT",
}


COMPOUND_TOKENS = {
    "+": "PLUS_EQUAL",
    "-": "MINUS_EQUAL",
    "*": "STAR_EQUAL",
    "/": "SLASH_EQUAL",
    "%": "PERCENT_EQUAL",
}


class Lexer:
    def __init__(self, source: str):
        self.source = source
        self.position = 0
        self.line = 1
        self.column = 1
        if len(source) > MAX_SOURCE_CHARACTERS:
            raise IaSyntaxError("Source trop volumineuse (ligne 1, colonne 1)")

    def tokenize(self) -> list[Token]:
        tokens = []
        while not self._at_end():
            self._skip_ignored()
            if self._at_end():
                break
            if len(tokens) >= MAX_TOKENS:
                raise IaSyntaxError("Trop de tokens dans la source")
            char = self._peek()
            if char.isdecimal():
                tokens.append(self._number())
            elif char in {'"', "'"}:
                tokens.append(self._string())
            elif self._is_identifier_start(char):
                tokens.append(self._identifier())
            else:
                tokens.append(self._symbol())
        tokens.append(Token("EOF", None, self.line, self.column))
        return tokens

    def _skip_ignored(self) -> None:
        while not self._at_end():
            char = self._peek()
            if char in " \t\r\n":
                self._advance()
                continue
            if char == "#" or (char == "/" and self._peek_next() == "/"):
                while not self._at_end() and self._peek() != "\n":
                    self._advance()
                continue
            if char == "/" and self._peek_next() == "*":
                self._skip_block_comment()
                continue
            break

    def _skip_block_comment(self) -> None:
        line = self.line
        column = self.column
        end = self.source.find("*/", self.position + 2)
        if end == -1:
            raise IaSyntaxError(
                f"Commentaire non terminé (ligne {line}, colonne {column})"
            )
        while self.position < end + 2:
            self._advance()

    def _number(self) -> Token:
        line = self.line
        column = self.column
        start = self.position
        digit_count = 0
        while self._peek().isdecimal():
            self._advance()
            digit_count += 1
        is_float = False
        if self._peek() == "." and self._peek_next().isdecimal():
            is_float = True
            self._advance()
            while self._peek().isdecimal():
                self._advance()
                digit_count += 1
        if digit_count > MAX_NUMBER_DIGITS:
            raise IaSyntaxError(
                f"Nombre trop volumineux (ligne {line}, colonne {column})"
            )
        text = self.source[start:self.position]
        try:
            value = float(text) if is_float else int(text)
        except (ValueError, OverflowError) as error:
            raise IaSyntaxError(
                f"Nombre invalide (ligne {line}, colonne {column})"
            ) from error
        return Token("NUMBER", value, line, column)

    def _string(self) -> Token:
        line = self.line
        column = self.column
        quote = self._advance()
        chars = []
        escapes = {
            "n": "\n",
            "r": "\r",
            "t": "\t",
            "\\": "\\",
            '"': '"',
            "'": "'",
        }
        while not self._at_end() and self._peek() != quote:
            char = self._advance()
            if char == "\n":
                raise IaSyntaxError(
                    f"Chaîne non terminée (ligne {line}, colonne {column})"
                )
            if char == "\\":
                if self._at_end():
                    break
                escaped = self._advance()
                if escaped not in escapes:
                    raise IaSyntaxError(
                        f"Échappement inconnu '{escaped}' (ligne {self.line}, colonne {self.column})"
                    )
                chars.append(escapes[escaped])
            else:
                chars.append(char)
        if self._at_end():
            raise IaSyntaxError(
                f"Chaîne non terminée (ligne {line}, colonne {column})"
            )
        self._advance()
        return Token("STRING", "".join(chars), line, column)

    def _identifier(self) -> Token:
        line = self.line
        column = self.column
        start = self.position
        while not self._at_end() and self._is_identifier_part(self._peek()):
            self._advance()
        text = self.source[start:self.position]
        return Token(KEYWORDS.get(text, "IDENT"), text, line, column)

    def _symbol(self) -> Token:
        line = self.line
        column = self.column
        char = self._advance()
        if char in COMPOUND_TOKENS and self._match("="):
            return Token(COMPOUND_TOKENS[char], char + "=", line, column)
        if char in SINGLE_CHAR_TOKENS:
            return Token(SINGLE_CHAR_TOKENS[char], char, line, column)
        if char == "=":
            if self._match("="):
                return Token("EQUAL_EQUAL", "==", line, column)
            return Token("EQUAL", char, line, column)
        if char == "!":
            if self._match("="):
                return Token("BANG_EQUAL", "!=", line, column)
            return Token("BANG", char, line, column)
        if char == "<":
            if self._match("="):
                return Token("LESS_EQUAL", "<=", line, column)
            return Token("LESS", char, line, column)
        if char == ">":
            if self._match("="):
                return Token("GREATER_EQUAL", ">=", line, column)
            return Token("GREATER", char, line, column)
        raise IaSyntaxError(
            f"Caractère inconnu '{char}' (ligne {line}, colonne {column})"
        )

    def _match(self, expected: str) -> bool:
        if self._at_end() or self._peek() != expected:
            return False
        self._advance()
        return True

    def _advance(self) -> str:
        char = self.source[self.position]
        self.position += 1
        if char == "\n":
            self.line += 1
            self.column = 1
        else:
            self.column += 1
        return char

    def _peek(self) -> str:
        if self._at_end():
            return "\0"
        return self.source[self.position]

    def _peek_next(self) -> str:
        if self.position + 1 >= len(self.source):
            return "\0"
        return self.source[self.position + 1]

    def _at_end(self) -> bool:
        return self.position >= len(self.source)

    @staticmethod
    def _is_identifier_start(char: str) -> bool:
        return char == "_" or char.isalpha()

    @staticmethod
    def _is_identifier_part(char: str) -> bool:
        return char == "_" or char.isalnum()
