# Compilateur et VM progressive d’Ia

La VM est une première implémentation du compilateur Ia. Elle compile l’arbre syntaxique en instructions bytecode puis les exécute avec ses propres frames, scopes et appels de fonctions. L’interpréteur habituel reste disponible pour les fonctionnalités non encore prises en charge.

## Utilisation

Afficher le bytecode :

```bash
PYTHONPATH=src python3 -m ia --compile examples/vm.ia
```

Compiler et exécuter :

```bash
PYTHONPATH=src python3 -m ia --vm examples/vm.ia
```

L’exemple affiche `10`.

API Python :

```python
from ia import Lexer, Parser, VM, compile_program

statements = Parser(Lexer(source).tokenize()).parse()
program = compile_program(statements)
output = VM().run(program)
```

## Sous-ensemble pris en charge

- littéraux, variables, affectations et scopes lexicaux ;
- opérations arithmétiques, comparaisons, `not`, `and` et `or` avec court-circuit ;
- tableaux, tuples, dictionnaires, sets, indexation et affectation indexée ;
- `if`, `else`, `while`, `for`, `break` et `continue` ;
- itération `for...in` sur tableaux, tuples, chaînes, sets et clés de dictionnaires ;
- fonctions nommées et anonymes, récursion, fermetures et `return` ;
- appels de fonctions et builtin `len`, `set`, `add`, `remove`, `contains`, `input`, `str`, `int`, `float`, `bool`, `abs`, `sum`, `min`, `max`, `sqrt`, `range`, `push`, `pop` et `type`.

## Fonctionnalités volontairement refusées pour le moment

La VM signale une erreur au lieu de simuler ces constructions :

- imports et modules ;
- classes, interfaces, héritage, `super` et propriétés ;
- exceptions, `try`, `catch`, `finally` et `throw` ;
- generators et `yield` ;
- compréhensions ;
- annotations de types ;
- autres expressions ou instructions non listées ci-dessus.

Cette limite est temporaire et sera levée progressivement. Le mode `--vm` ne doit pas être présenté comme l’exécution de tous les programmes Ia.

## Bytecode

Le compilateur produit des instructions comme `CONSTANT`, `GET_VAR`, `DEFINE_VAR`, `BUILD_LIST`, `BUILD_SET`, `ITER_BEGIN`, `ITER_NEXT`, `CALL`, `JUMP_IF_FALSE`, `RETURN` et `HALT`. Les sauts sont corrigés après la compilation des branches et des boucles. Chaque frame de fonction possède sa pile d’opérandes et son environnement ; les fermetures conservent leur environnement lexical.

La VM n’ajoute aucune protection de sécurité supplémentaire. Elle ne fournit pas les modules fichiers, réseau ou système du langage généraliste. L’option `--sandbox` est refusée avec `--compile` et `--vm`.
