from . import nodes
from .errors import IaSyntaxError
from .tokens import Token


class Parser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.current = 0

    def parse(self) -> list[nodes.Statement]:
        statements = []
        while not self._check("EOF"):
            statements.append(self._statement())
        return statements

    def _statement(self) -> nodes.Statement:
        if self._match("LET"):
            return self._let(self._previous())
        if self._match("PRINT"):
            return self._print(self._previous())
        raise self._error(self._peek(), "Instruction 'let' ou 'print' attendue")

    def _let(self, keyword: Token) -> nodes.LetStatement:
        name = self._consume("IDENT", "Nom de variable attendu")
        self._consume("EQUAL", "'=' attendu après le nom")
        value = self._expression()
        self._consume("SEMICOLON", "';' attendu après l’instruction")
        return nodes.LetStatement(name.value, value, keyword.line)

    def _print(self, keyword: Token) -> nodes.PrintStatement:
        value = self._expression()
        self._consume("SEMICOLON", "';' attendu après l’instruction")
        return nodes.PrintStatement(value, keyword.line)

    def _expression(self) -> nodes.Expression:
        return self._or()

    def _or(self) -> nodes.Expression:
        expression = self._and()
        while self._match("OR"):
            operator = self._previous()
            expression = nodes.BinaryExpression(
                expression, operator.type, self._and(), operator.line
            )
        return expression

    def _and(self) -> nodes.Expression:
        expression = self._equality()
        while self._match("AND"):
            operator = self._previous()
            expression = nodes.BinaryExpression(
                expression, operator.type, self._equality(), operator.line
            )
        return expression

    def _equality(self) -> nodes.Expression:
        expression = self._comparison()
        while self._match("EQUAL_EQUAL", "BANG_EQUAL"):
            operator = self._previous()
            expression = nodes.BinaryExpression(
                expression, operator.type, self._comparison(), operator.line
            )
        return expression

    def _comparison(self) -> nodes.Expression:
        expression = self._term()
        while self._match("LESS", "LESS_EQUAL", "GREATER", "GREATER_EQUAL"):
            operator = self._previous()
            expression = nodes.BinaryExpression(
                expression, operator.type, self._term(), operator.line
            )
        return expression

    def _term(self) -> nodes.Expression:
        expression = self._factor()
        while self._match("PLUS", "MINUS"):
            operator = self._previous()
            expression = nodes.BinaryExpression(
                expression, operator.type, self._factor(), operator.line
            )
        return expression

    def _factor(self) -> nodes.Expression:
        expression = self._unary()
        while self._match("STAR", "SLASH"):
            operator = self._previous()
            expression = nodes.BinaryExpression(
                expression, operator.type, self._unary(), operator.line
            )
        return expression

    def _unary(self) -> nodes.Expression:
        if self._match("MINUS", "NOT"):
            operator = self._previous()
            return nodes.UnaryExpression(
                operator.type, self._unary(), operator.line
            )
        return self._primary()

    def _primary(self) -> nodes.Expression:
        if self._match("NUMBER", "STRING"):
            token = self._previous()
            return nodes.Literal(token.value, token.line)
        if self._match("TRUE"):
            token = self._previous()
            return nodes.Literal(True, token.line)
        if self._match("FALSE"):
            token = self._previous()
            return nodes.Literal(False, token.line)
        if self._match("NONE"):
            token = self._previous()
            return nodes.Literal(None, token.line)
        if self._match("IDENT"):
            token = self._previous()
            return nodes.Variable(token.value, token.line)
        if self._match("PROMPT"):
            token = self._previous()
            return nodes.PromptExpression(self._primary(), token.line)
        if self._match("ASK"):
            return self._ask(self._previous())
        if self._match("LPAREN"):
            expression = self._expression()
            self._consume("RPAREN", "')' attendu")
            return expression
        raise self._error(self._peek(), "Expression attendue")

    def _ask(self, keyword: Token) -> nodes.AskExpression:
        template = self._expression()
        self._consume("WITH", "'with' attendu après le prompt")
        self._consume("LBRACE", "'{' attendu après 'with'")
        inputs = []
        names = set()
        if not self._check("RBRACE"):
            while True:
                name = self._consume("IDENT", "Nom d’entrée attendu")
                if name.value in names:
                    raise self._error(name, f"Entrée '{name.value}' définie plusieurs fois")
                names.add(name.value)
                self._consume("COLON", "':' attendu après le nom de l’entrée")
                value = self._expression()
                inputs.append((name.value, value))
                if not self._match("COMMA"):
                    break
                if self._check("RBRACE"):
                    break
        self._consume("RBRACE", "'}' attendu après les entrées")
        return nodes.AskExpression(template, tuple(inputs), keyword.line)

    def _match(self, *types: str) -> bool:
        for token_type in types:
            if self._check(token_type):
                self._advance()
                return True
        return False

    def _consume(self, token_type: str, message: str) -> Token:
        if self._check(token_type):
            return self._advance()
        raise self._error(self._peek(), message)

    def _check(self, token_type: str) -> bool:
        if self._at_end():
            return token_type == "EOF"
        return self._peek().type == token_type

    def _advance(self) -> Token:
        if not self._at_end():
            self.current += 1
        return self._previous()

    def _at_end(self) -> bool:
        return self._peek().type == "EOF"

    def _peek(self) -> Token:
        return self.tokens[self.current]

    def _previous(self) -> Token:
        return self.tokens[self.current - 1]

    @staticmethod
    def _error(token: Token, message: str) -> IaSyntaxError:
        return IaSyntaxError(
            f"{message} (ligne {token.line}, colonne {token.column})"
        )
