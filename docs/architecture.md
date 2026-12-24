# Architecture d’Ia

Ia sépare le front-end, l’analyse statique, l’exécution générale et le moteur natif.

## Front-end et analyse

```text
source .ia → lexer.py → tokens.py → parser.py → nodes.py (AST)
```

- `lexer.py` reconnaît les tokens et borne la taille du source.
- `parser.py` construit l’AST définie dans `nodes.py`.
- `checker.py` effectue une vérification progressive des types.
- `linter.py` signale les problèmes de code sans modifier le programme.

## Exécution générale

```text
AST → interpreter.py                 Exécution directe
AST → compiler.py → bytecode → vm.py Exécution bytecode
```

L’interpréteur est le mode par défaut. La VM possède ses frames, ses scopes et ses appels ; les constructions du langage ne sont pas simulées par un repli général vers l’interpréteur. Les modules standard peuvent réutiliser leurs implémentations Python.

`cli.py` expose les modes `--check`, `--lint`, `--compile`, `--vm`, `--debug`, `--sandbox` et `--isolated`. `debugger.py` et `isolated.py` restent des couches d’outillage distinctes.

## Runtime commune

`src/ia/runtime.py` contient les primitives partagées par l’interpréteur et la VM :

- `Environment` et les valeurs de runtime (`Function`, `ClassValue`, `Instance`, `SetValue`, etc.) ;
- les signaux de contrôle et de générateur ;
- la vérité, le formatage, l’égalité et les sets ;
- les opérateurs unaires et binaires ;
- les accès indexés, la conversion des itérables, les listes numériques et les contraintes d’arité.

Les classes `Interpreter` et `VM` conservent leurs wrappers pour préserver leur API. Les opérations communes utilisent les mêmes messages d’erreur, tandis que les particularités de chaque moteur restent explicites. Le formatage spécifique aux generators et fonctions VM est fourni par un callback, sans rendre la runtime dépendante de l’un des deux moteurs.

Cette séparation évite de dupliquer la sémantique des valeurs et rend les différences de comportement entre les deux modes plus faciles à détecter avec `tests/test_vm_compatibility.py` et `tests/test_runtime.py`.

## Ia Native

```text
generator.py → validator.py → runner.py
```

Ia Native est une chaîne distincte qui produit et exécute du code machine x86-64. Il conserve sa validation, son processus enfant et son filtre seccomp. Il ne fait pas partie de la VM générale et ne prend pas encore en charge ARM.

## Limites actuelles

- Le vérificateur de types est progressif, pas complet.
- `--sandbox` utilise namespaces et Landlock en fail-closed sous Linux, mais ne remplace pas un conteneur complet ; `--isolated` ne fournit pas ce backend.
- Le langage généraliste reste un socle en construction, pas un remplacement complet de C ou Python.
- Le port natif ARM32/ARM64 reste à concevoir.
