# Compilateur et VM d’Ia

Ia possède un compilateur bytecode et une VM progressive. L’interpréteur habituel reste le mode d’exécution par défaut. Le mode `--vm` compile le programme puis exécute ses instructions avec les frames, les scopes et les appels de la VM, sans déléguer les constructions du langage à l’interpréteur.

## Utilisation

Afficher le bytecode :

```bash
PYTHONPATH=src python3 -m ia --compile examples/vm.ia
```

Compiler et exécuter :

```bash
PYTHONPATH=src python3 -m ia --vm examples/vm.ia
```

L’exemple affiche `10`. Les modules relatifs sont résolus depuis le répertoire du fichier source et restent confinés à la racine du projet.

API Python :

```python
from ia import Lexer, Parser, VM, compile_program

statements = Parser(Lexer(source).tokenize()).parse()
program = compile_program(statements)
output = VM(base_dir=".", root_dir=".").run(program)
```

## Fonctionnalités prises en charge

- littéraux, variables, affectations, propriétés et scopes lexicaux ;
- opérations arithmétiques, comparaisons, `not`, `and` et `or` avec court-circuit ;
- tableaux, tuples, dictionnaires, sets, indexation et affectation indexée ;
- `if`, `else`, `while`, `for`, `for...in`, `break` et `continue` ;
- fonctions nommées et anonymes, récursion, fermetures, hoisting des déclarations et `return` ;
- classes, constructeurs `init`, méthodes, propriétés, `this`, héritage et `super` ;
- interfaces, classes abstraites et exceptions personnalisées ;
- modules avec `import` et `export`, imports imbriqués, cache et détection des cycles ;
- exceptions avec `try`, `catch`, `finally` et `throw` ;
- generators paresseux avec `yield`, `next`, `close` et itération `for...in` ;
- compréhensions de tableaux et de dictionnaires, avec filtre optionnel ;
- annotations de types runtime pour les variables, les paramètres et les retours de fonctions.

Les builtin sont disponibles dans la VM, notamment `len`, `set`, `tuple`, `add`, `remove`, `contains`, `map`, `filter`, `reduce`, `sort`, `join`, `zip`, `enumerate`, `reverse`, `unique`, `next`, `close`, `input`, `str`, `int`, `float`, `bool`, `keys`, `values`, `range`, `push`, `pop`, `type`, `abs`, `sum`, `min`, `max` et `sqrt`. Les fonctions d’ordre supérieur appellent les fonctions VM, y compris les fermetures, les méthodes et les constructeurs.

`map`, `filter`, `reduce`, `sort`, `join`, `unique`, `zip`, `enumerate` et `reverse` acceptent les tableaux, tuples, sets, dictionnaires, chaînes et generators. Les generators sont consommés pendant l’opération.

Les modules standard `json`, `files`, `regex`, `dates` et `math` sont également disponibles. Leur implémentation Python standard peut être réutilisée ; les modules et fonctions du projet restent exécutés par la VM. Les opérations regex sont bornées par un worker séparé avec timeout et limites de taille, détaillées dans [la documentation de sécurité](security.md).

## Bytecode

Le compilateur produit notamment les instructions `CONSTANT`, `GET_VAR`, `DEFINE_VAR`, `BUILD_LIST`, `BUILD_TUPLE`, `BUILD_DICT`, `BUILD_SET`, `ITER_BEGIN`, `ITER_NEXT`, `CALL`, `JUMP_IF_FALSE`, `PUSH_HANDLER`, `THROW`, `YIELD`, `CLASS`, `IMPORT`, `EXPORT`, `RETURN` et `HALT`. Les sauts sont corrigés après la compilation des branches et des boucles. Chaque frame de fonction possède sa pile d’opérandes et son environnement ; les fermetures et les generators conservent leur environnement lexical.

## Limites

- La VM n’ajoute pas de protection de sécurité supplémentaire par elle-même. L’option `--sandbox` est refusée avec `--compile` et `--vm` ; `--isolated` permet d’exécuter la VM dans un processus avec timeout et limites POSIX. Consultez [la documentation de sécurité](security.md).
- Les modes `--trace` et `--debug` restent des modes de l’interpréteur et ne se combinent pas avec `--vm`.
- Le module natif Ia Native est une chaîne de compilation distincte et ne fait pas partie de cette VM.
- Le langage reste un socle généraliste en construction ; la VM ne fournit pas de réseau ni d’exécution système arbitraire.
