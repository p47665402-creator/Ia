from . import nodes
from .errors import IaSyntaxError
from .tokens import Token


MAX_NESTING = 50
COMPOUND_OPERATORS = {
    "PLUS_EQUAL": "PLUS",
    "MINUS_EQUAL": "MINUS",
    "STAR_EQUAL": "STAR",
    "SLASH_EQUAL": "SLASH",
    "PERCENT_EQUAL": "PERCENT",
}


def _has_no_call(expression: nodes.Expression) -> bool:
    """Indique si une cible peut être évaluée deux fois sans effet de bord."""
    if isinstance(expression, (nodes.Variable, nodes.Literal)):
        return True
    if isinstance(expression, nodes.GetPropertyExpression):
        return _has_no_call(expression.object)
    if isinstance(expression, nodes.IndexExpression):
        return _has_no_call(expression.object) and _has_no_call(expression.index)
    if isinstance(expression, nodes.UnaryExpression):
        return _has_no_call(expression.operand)
    if isinstance(expression, nodes.BinaryExpression):
        return _has_no_call(expression.left) and _has_no_call(expression.right)
    return False


class Parser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.current = 0
        self._expression_depth = 0
        self._block_depth = 0

    def parse(self) -> list[nodes.Statement]:
        statements = []
        while not self._check("EOF"):
            statements.append(self._statement())
        return statements

    def _statement(self) -> nodes.Statement:
        if self._match("LET"):
            return self._let(self._previous())
        if self._match("FN"):
            return self._function(self._previous())
        if self._match("EXPORT"):
            return self._export(self._previous())
        if self._match("ABSTRACT"):
            keyword = self._previous()
            self._consume("CLASS", "'class' attendu après 'abstract'")
            return self._class(keyword, True)
        if self._match("INTERFACE"):
            return self._interface(self._previous())
        if self._match("CLASS"):
            return self._class(self._previous())
        if self._match("IF"):
            return self._if(self._previous())
        if self._match("WHILE"):
            return self._while(self._previous())
        if self._match("FOR"):
            return self._for(self._previous())
        if self._match("TRY"):
            return self._try(self._previous())
        if self._match("THROW"):
            return self._throw(self._previous())
        if self._match("YIELD"):
            return self._yield(self._previous())
        if self._match("RETURN"):
            return self._return(self._previous())
        if self._match("BREAK"):
            keyword = self._previous()
            self._consume("SEMICOLON", "';' attendu après 'break'")
            return nodes.BreakStatement(keyword.line)
        if self._match("CONTINUE"):
            keyword = self._previous()
            self._consume("SEMICOLON", "';' attendu après 'continue'")
            return nodes.ContinueStatement(keyword.line)
        if self._match("PRINT"):
            return self._print(self._previous())
        if self._match("LBRACE"):
            return self._block(self._previous())
        return self._expression_statement()

    def _type_name(self, message: str) -> str:
        if self._match("NONE"):
            return self._previous().value
        return self._consume("IDENT", message).value

    def _let(self, keyword: Token) -> nodes.LetStatement:
        name = self._consume("IDENT", "Nom de variable attendu")
        type_annotation = None
        if self._match("COLON"):
            type_annotation = self._type_name("Type attendu après ':'")
        self._consume("EQUAL", "'=' attendu après le nom")
        value = self._expression()
        self._consume("SEMICOLON", "';' attendu après la déclaration")
        return nodes.LetStatement(name.value, value, keyword.line, type_annotation)

    def _parameters(self) -> tuple[tuple, tuple, tuple]:
        self._consume("LPAREN", "'(' attendu avant les paramètres")
        parameters = []
        parameter_types = []
        defaults = []
        names = set()
        if not self._check("RPAREN"):
            while True:
                parameter = self._consume("IDENT", "Nom de paramètre attendu")
                if parameter.value in names:
                    raise self._error(
                        parameter, f"Paramètre '{parameter.value}' défini plusieurs fois"
                    )
                names.add(parameter.value)
                parameters.append(parameter.value)
                param_type = None
                if self._match("COLON"):
                    param_type = self._type_name("Type attendu après ':'")
                parameter_types.append(param_type)
                default = None
                if self._match("EQUAL"):
                    default = self._expression()
                elif any(item is not None for item in defaults):
                    raise self._error(
                        parameter,
                        "Un paramètre obligatoire ne peut pas suivre un paramètre par défaut",
                    )
                defaults.append(default)
                if not self._match("COMMA"):
                    break
                if self._check("RPAREN"):
                    break
        self._consume("RPAREN", "')' attendu après les paramètres")
        if all(item is None for item in defaults):
            defaults = []
        return tuple(parameters), tuple(parameter_types), tuple(defaults)

    def _function(self, keyword: Token) -> nodes.FunctionDeclaration:
        name = self._consume("IDENT", "Nom de fonction attendu")
        parameters, parameter_types, defaults = self._parameters()
        return_type = None
        if self._match("COLON"):
            return_type = self._type_name("Type de retour attendu après ':'")
        brace = self._consume("LBRACE", "'{' attendu avant le corps de la fonction")
        body = self._block(brace)
        return nodes.FunctionDeclaration(
            name.value, parameters, body, keyword.line, parameter_types, return_type,
            defaults,
        )

    def _export(self, keyword: Token) -> nodes.ExportStatement:
        declaration = self._statement()
        if not isinstance(
            declaration,
            (nodes.LetStatement, nodes.FunctionDeclaration, nodes.ClassDeclaration, nodes.InterfaceDeclaration),
        ):
            raise self._error(keyword, "Seules les déclarations peuvent être exportées")
        return nodes.ExportStatement(declaration, keyword.line)

    def _anonymous_function(self, keyword: Token) -> nodes.FunctionExpression:
        parameters, parameter_types, defaults = self._parameters()
        return_type = None
        if self._match("COLON"):
            return_type = self._type_name("Type de retour attendu après ':'")
        brace = self._consume("LBRACE", "'{' attendu avant le corps de la fonction")
        body = self._block(brace)
        return nodes.FunctionExpression(
            parameters, body, keyword.line, parameter_types, return_type, defaults
        )

    def _class(
        self, keyword: Token, is_abstract: bool = False
    ) -> nodes.ClassDeclaration:
        name = self._consume("IDENT", "Nom de classe attendu")
        superclass = None
        interfaces = []
        while True:
            if self._match("EXTENDS"):
                if superclass is not None:
                    raise self._error(keyword, "Superclasse définie plusieurs fois")
                superclass = self._expression()
                continue
            if self._match("IMPLEMENTS"):
                interfaces.append(self._expression())
                while self._match("COMMA"):
                    interfaces.append(self._expression())
                continue
            break
        self._consume("LBRACE", "'{' attendu avant le corps de la classe")
        methods = []
        signatures = []
        while not self._check("RBRACE"):
            if not self._match("FN"):
                raise self._error(self._peek(), "Méthode de classe attendue")
            declaration = self._class_method(self._previous())
            if isinstance(declaration, nodes.FunctionDeclaration):
                methods.append(declaration)
            else:
                signatures.append(declaration)
        self._consume("RBRACE", "'}' attendu après le corps de la classe")
        if signatures and not is_abstract:
            raise self._error(
                keyword, "Les signatures sont réservées aux classes abstraites"
            )
        return nodes.ClassDeclaration(
            name.value,
            superclass,
            tuple(methods),
            keyword.line,
            tuple(interfaces),
            is_abstract,
            tuple(signatures),
        )

    def _interface(self, keyword: Token) -> nodes.InterfaceDeclaration:
        name = self._consume("IDENT", "Nom d’interface attendu")
        self._consume("LBRACE", "'{' attendu avant le corps de l’interface")
        methods = []
        while not self._check("RBRACE"):
            if not self._match("FN"):
                raise self._error(self._peek(), "Signature d’interface attendue")
            declaration = self._class_method(self._previous())
            if not isinstance(declaration, nodes.MethodSignature):
                raise self._error(keyword, "Une interface ne peut pas contenir de corps")
            methods.append(declaration)
        self._consume("RBRACE", "'}' attendu après le corps de l’interface")
        return nodes.InterfaceDeclaration(name.value, tuple(methods), keyword.line)

    def _class_method(self, keyword: Token) -> nodes.FunctionDeclaration | nodes.MethodSignature:
        name = self._consume("IDENT", "Nom de méthode attendu")
        parameters, parameter_types, defaults = self._parameters()
        return_type = None
        if self._match("COLON"):
            return_type = self._type_name("Type de retour attendu après ':'")
        if self._match("SEMICOLON"):
            if defaults:
                raise self._error(
                    name, "Une signature ne peut pas avoir de valeur par défaut"
                )
            return nodes.MethodSignature(
                name.value, parameters, parameter_types, return_type, keyword.line
            )
        brace = self._consume("LBRACE", "'{' attendu avant le corps de la méthode")
        body = self._block(brace)
        return nodes.FunctionDeclaration(
            name.value, parameters, body, keyword.line, parameter_types, return_type,
            defaults,
        )

    def _if(self, keyword: Token) -> nodes.IfStatement:
        self._consume("LPAREN", "'(' attendu après 'if'")
        condition = self._expression()
        self._consume("RPAREN", "')' attendu après la condition")
        then_branch = self._statement()
        else_branch = None
        if self._match("ELSE"):
            else_branch = self._statement()
        return nodes.IfStatement(condition, then_branch, else_branch, keyword.line)

    def _while(self, keyword: Token) -> nodes.WhileStatement:
        self._consume("LPAREN", "'(' attendu après 'while'")
        condition = self._expression()
        self._consume("RPAREN", "')' attendu après la condition")
        body = self._statement()
        return nodes.WhileStatement(condition, body, keyword.line)

    def _for(self, keyword: Token) -> nodes.ForStatement | nodes.ForInStatement:
        self._consume("LPAREN", "'(' attendu après 'for'")
        if self._check("LET") and self._check_ahead(2, "IN"):
            return self._for_in(keyword, True)
        if self._check("IDENT") and self._check_ahead(1, "IN"):
            return self._for_in(keyword, False)
        if self._match("SEMICOLON"):
            initializer = None
        elif self._match("LET"):
            initializer = self._let(self._previous())
        else:
            line = self._peek().line
            initializer = self._as_statement(
                self._expression_or_assignment(), line
            )
            self._consume("SEMICOLON", "';' attendu après l’initialisation")

        if self._match("SEMICOLON"):
            condition = nodes.Literal(True, keyword.line)
        else:
            condition = self._expression()
            self._consume("SEMICOLON", "';' attendu après la condition")

        if self._check("RPAREN"):
            increment = None
        else:
            increment = self._expression_or_assignment()
        self._consume("RPAREN", "')' attendu après les clauses de 'for'")
        body = self._statement()
        return nodes.ForStatement(
            initializer, condition, increment, body, keyword.line
        )

    def _for_in(self, keyword: Token, declare: bool) -> nodes.ForInStatement:
        if declare:
            self._advance()
        name = self._consume("IDENT", "Nom de variable d’itération attendu")
        self._consume("IN", "'in' attendu dans la boucle")
        iterable = self._expression()
        self._consume("RPAREN", "')' attendu après l’itérable")
        body = self._statement()
        return nodes.ForInStatement(
            name.value, iterable, body, declare, keyword.line
        )

    def _try(self, keyword: Token) -> nodes.TryStatement:
        body = self._statement()
        catch_name = None
        catch_body = None
        finally_body = None
        if self._match("CATCH"):
            catch_name = "error"
            if self._match("LPAREN"):
                name = self._consume("IDENT", "Nom de l’erreur attendu")
                catch_name = name.value
                self._consume("RPAREN", "')' attendu après le nom de l’erreur")
            catch_body = self._statement()
        if self._match("FINALLY"):
            finally_body = self._statement()
        if catch_body is None and finally_body is None:
            raise self._error(keyword, "'catch' ou 'finally' attendu après 'try'")
        return nodes.TryStatement(
            body, catch_name, catch_body, finally_body, keyword.line
        )

    def _throw(self, keyword: Token) -> nodes.ThrowStatement:
        value = self._expression()
        self._consume("SEMICOLON", "';' attendu après 'throw'")
        return nodes.ThrowStatement(value, keyword.line)

    def _yield(self, keyword: Token) -> nodes.YieldStatement:
        if self._match("SEMICOLON"):
            return nodes.YieldStatement(None, keyword.line)
        value = self._expression()
        self._consume("SEMICOLON", "';' attendu après 'yield'")
        return nodes.YieldStatement(value, keyword.line)

    def _return(self, keyword: Token) -> nodes.ReturnStatement:
        if self._match("SEMICOLON"):
            return nodes.ReturnStatement(None, keyword.line)
        value = self._expression()
        self._consume("SEMICOLON", "';' attendu après 'return'")
        return nodes.ReturnStatement(value, keyword.line)

    def _print(self, keyword: Token) -> nodes.PrintStatement:
        value = self._expression()
        self._consume("SEMICOLON", "';' attendu après 'print'")
        return nodes.PrintStatement(value, keyword.line)

    def _block(self, brace: Token) -> nodes.BlockStatement:
        self._block_depth += 1
        if self._block_depth > MAX_NESTING:
            self._block_depth -= 1
            raise self._error(brace, "Imbrication de blocs trop profonde")
        try:
            statements = []
            while not self._check("RBRACE") and not self._check("EOF"):
                statements.append(self._statement())
            self._consume("RBRACE", "'}' attendu après le bloc")
            return nodes.BlockStatement(tuple(statements), brace.line)
        finally:
            self._block_depth -= 1

    def _expression_statement(self) -> nodes.Statement:
        line = self._peek().line
        expression = self._expression_or_assignment()
        self._consume("SEMICOLON", "';' attendu après l’instruction")
        return self._as_statement(expression, line)

    def _expression_or_assignment(self) -> nodes.Expression | nodes.AssignStatement:
        expression = self._expression()
        if self._match("EQUAL", *COMPOUND_OPERATORS):
            operator = self._previous()
            if not isinstance(
                expression,
                (nodes.Variable, nodes.IndexExpression, nodes.GetPropertyExpression),
            ):
                raise self._error(operator, "Cible d’affectation invalide")
            value = self._expression()
            if operator.type in COMPOUND_OPERATORS:
                if not _has_no_call(expression):
                    raise self._error(
                        operator,
                        f"'{operator.value}' n’accepte pas d’appel dans sa cible",
                    )
                value = nodes.BinaryExpression(
                    expression,
                    COMPOUND_OPERATORS[operator.type],
                    value,
                    operator.line,
                )
            return nodes.AssignStatement(expression, value, operator.line)
        return expression

    @staticmethod
    def _as_statement(
        expression: nodes.Expression | nodes.AssignStatement, line: int
    ) -> nodes.Statement:
        if isinstance(expression, nodes.AssignStatement):
            return expression
        return nodes.ExpressionStatement(expression, line)

    def _expression(self) -> nodes.Expression:
        self._expression_depth += 1
        if self._expression_depth > MAX_NESTING:
            self._expression_depth -= 1
            raise self._error(self._peek(), "Imbrication d’expressions trop profonde")
        try:
            return self._or()
        finally:
            self._expression_depth -= 1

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
        while self._match("STAR", "SLASH", "PERCENT"):
            operator = self._previous()
            expression = nodes.BinaryExpression(
                expression, operator.type, self._unary(), operator.line
            )
        return expression

    def _unary(self) -> nodes.Expression:
        if self._match("MINUS", "NOT", "BANG"):
            operator = self._previous()
            return nodes.UnaryExpression(
                operator.type, self._unary(), operator.line
            )
        return self._call()

    def _call(self) -> nodes.Expression:
        expression = self._primary()
        while True:
            if self._match("LPAREN"):
                token = self._previous()
                arguments = []
                if not self._check("RPAREN"):
                    while True:
                        arguments.append(self._expression())
                        if not self._match("COMMA"):
                            break
                        if self._check("RPAREN"):
                            break
                self._consume("RPAREN", "')' attendu après les arguments")
                expression = nodes.CallExpression(
                    expression, tuple(arguments), token.line
                )
                continue
            if self._match("LBRACKET"):
                token = self._previous()
                index = self._expression()
                self._consume("RBRACKET", "']' attendu après l’index")
                expression = nodes.IndexExpression(expression, index, token.line)
                continue
            if self._match("DOT"):
                token = self._previous()
                name = self._consume("IDENT", "Nom de propriété attendu")
                expression = nodes.GetPropertyExpression(
                    expression, name.value, token.line
                )
                continue
            break
        return expression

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
        if self._match("SUPER"):
            token = self._previous()
            return nodes.SuperExpression(token.line)
        if self._match("THIS"):
            token = self._previous()
            return nodes.Variable("this", token.line)
        if self._match("IMPORT"):
            token = self._previous()
            path = self._consume("STRING", "Chemin de module attendu après 'import'")
            return nodes.ImportExpression(path.value, token.line)
        if self._match("IDENT"):
            token = self._previous()
            return nodes.Variable(token.value, token.line)
        if self._match("FN"):
            return self._anonymous_function(self._previous())
        if self._match("LPAREN"):
            token = self._previous()
            if self._check("RPAREN"):
                self._advance()
                return nodes.TupleLiteral((), token.line)
            first = self._expression()
            if self._match("COMMA"):
                items = [first]
                while not self._check("RPAREN"):
                    items.append(self._expression())
                    if not self._match("COMMA"):
                        break
                self._consume("RPAREN", "')' attendu après le tuple")
                return nodes.TupleLiteral(tuple(items), token.line)
            self._consume("RPAREN", "')' attendu")
            return first
        if self._match("LBRACKET"):
            return self._array(self._previous())
        if self._match("LBRACE"):
            return self._brace_literal(self._previous())
        raise self._error(self._peek(), "Expression attendue")

    def _array(self, brace: Token) -> nodes.Expression:
        if self._check("RBRACKET"):
            self._advance()
            return nodes.ArrayLiteral((), brace.line)
        first = self._expression()
        if self._match("FOR"):
            name = self._consume("IDENT", "Nom de variable de comprehension attendu")
            self._consume("IN", "'in' attendu dans la comprehension")
            iterable = self._expression()
            condition = None
            if self._match("IF"):
                condition = self._expression()
            self._consume("RBRACKET", "']' attendu après la comprehension")
            return nodes.ComprehensionExpression(
                first, name.value, iterable, condition, brace.line
            )
        items = [first]
        while self._match("COMMA"):
            if self._check("RBRACKET"):
                break
            items.append(self._expression())
        self._consume("RBRACKET", "']' attendu après les éléments")
        return nodes.ArrayLiteral(tuple(items), brace.line)

    def _brace_literal(self, brace: Token) -> nodes.Expression:
        if self._check("RBRACE"):
            self._advance()
            return nodes.DictionaryLiteral((), brace.line)
        first = self._expression()
        if self._match("COLON"):
            key = first
            value = self._expression()
            if self._match("FOR"):
                name = self._consume("IDENT", "Nom de variable de comprehension attendu")
                self._consume("IN", "'in' attendu dans la comprehension")
                iterable = self._expression()
                condition = None
                if self._match("IF"):
                    condition = self._expression()
                self._consume("RBRACE", "'}' attendu après la comprehension")
                return nodes.DictionaryComprehensionExpression(
                    key, value, name.value, iterable, condition, brace.line
                )
            entries = [(key, value)]
            while self._match("COMMA"):
                if self._check("RBRACE"):
                    break
                key = self._expression()
                self._consume("COLON", "':' attendu après la clé")
                entries.append((key, self._expression()))
            self._consume("RBRACE", "'}' attendu après le dictionnaire")
            return nodes.DictionaryLiteral(tuple(entries), brace.line)
        items = [first]
        while self._match("COMMA"):
            if self._check("RBRACE"):
                break
            items.append(self._expression())
        self._consume("RBRACE", "'}' attendu après le set")
        return nodes.SetLiteral(tuple(items), brace.line)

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

    def _check_ahead(self, offset: int, token_type: str) -> bool:
        index = self.current + offset
        return index < len(self.tokens) and self.tokens[index].type == token_type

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
