# Ia

## Langage généraliste

Ia est un prototype de langage généraliste avec une syntaxe proche du C. Il permet d’écrire des programmes avec des variables, des fonctions, des classes et leur héritage, des exceptions, des compréhensions, des fonctions anonymes, des conditions, des boucles, des tableaux et des dictionnaires. Un compilateur et une VM couvrent les constructions du langage généraliste, tandis que l’interpréteur reste le mode par défaut.

Consultez [l’architecture du langage](docs/architecture.md) pour le détail des couches, de la runtime commune et des deux moteurs d’exécution. La grammaire EBNF de référence est disponible dans [docs/grammar.ebnf](docs/grammar.ebnf).

```ia
fn add(a, b) {
  return a + b;
}

let values = [1, 2, 3];
let total = 0;
for (let i = 0; i < len(values); i = i + 1) {
  total = total + values[i];
}
print add(total, 4);
```

Les affectations composées `+=`, `-=`, `*=`, `/=` et `%=` sont disponibles (leur cible ne peut pas contenir d’appel), ainsi que les commentaires `#`, `//` et `/* ... */`.

Les paramètres peuvent avoir une valeur par défaut, évaluée à chaque appel : `fn saluer(nom = "Poi") { ... }`.

Les chaînes, tableaux, tuples et sets ont des méthodes : `"ab".upper()`, `valeurs.push(1)`, `valeurs.map(f)`. Les dictionnaires n’en ont pas : `d.nom` désigne toujours la clé `"nom"`.

Chaque tour de boucle a sa propre variable : une fonction créée dans la boucle garde la valeur de son tour. Dans un dictionnaire, `true` et `1` sont deux clés différentes.

La profondeur d’appel est limitée à 1000 et les multiplications d’entiers à environ un million de bits : au-delà, le programme s’arrête avec une erreur Ia.

Exécutez les exemples complets :

```bash
PYTHONPATH=src python3 -m ia examples/general.ia
PYTHONPATH=src python3 -m ia examples/extended.ia
PYTHONPATH=src python3 -m ia examples/sum.ia
PYTHONPATH=src python3 -m ia examples/module_demo.ia
PYTHONPATH=src python3 -m ia examples/collections.ia
PYTHONPATH=src python3 -m ia examples/iterators.ia
PYTHONPATH=src python3 -m ia examples/for_in.ia
PYTHONPATH=src python3 -m ia examples/type_annotations.ia
PYTHONPATH=src python3 -m ia examples/sets_tuples.ia
PYTHONPATH=src python3 -m ia examples/generators.ia
PYTHONPATH=src python3 -m ia examples/stdlib.ia
PYTHONPATH=src python3 -m ia examples/math_module.ia
PYTHONPATH=src python3 -m ia examples/advanced_classes.ia
PYTHONPATH=src python3 -m ia examples/custom_exceptions.ia
PYTHONPATH=src python3 -m ia examples/dict_comprehension.ia
PYTHONPATH=src python3 -m ia --sandbox examples/sandbox.ia
PYTHONPATH=src python3 -m ia --debug examples/debugger.ia
PYTHONPATH=src python3 -m ia --compile examples/vm.ia
PYTHONPATH=src python3 -m ia --vm examples/vm.ia
```

L’exemple `sum.ia` demande deux entiers au clavier et affiche leur somme. L’exemple `module_demo.ia` illustre les imports, les exports et les fonctions mathématiques. Les exemples `collections.ia`, `iterators.ia` et `for_in.ia` illustrent les collections, les chaînes et l’itération. L’exemple `type_annotations.ia` illustre les annotations de types. L’exemple `sets_tuples.ia` illustre les tuples et les sets. L’exemple `generators.ia` illustre les generators paresseux avec `yield`. L’exemple `stdlib.ia` illustre les modules standard. L’exemple `math_module.ia` illustre les constantes et les fonctions du module `math`. L’exemple `advanced_classes.ia` illustre `super`, les interfaces et les classes abstraites. L’exemple `custom_exceptions.ia` illustre les exceptions personnalisées. L’exemple `dict_comprehension.ia` illustre les comprehensions de dictionnaires. L’exemple `sandbox.ia` illustre le mode restreint avec le module fichiers. L’exemple `debugger.ia` illustre l’exécution pas à pas avec le débogueur. L’exemple `vm.ia` illustre la compilation et l’exécution bytecode.

Une mini-application console complète est disponible dans [apps/carnet](apps/carnet/README.md) : menu interactif, classes, modules et sauvegarde JSON.

### Vérification statique des types

```bash
PYTHONPATH=src python3 -m ia --check examples/type_annotations.ia
```

Le mode `--check` analyse les annotations, les arguments et retours de fonctions, les opérations simples, les comparaisons, les itérables et le contexte de `break`, `continue` et `yield`. Il infère aussi les types des éléments des collections, vérifie les index et clés, contrôle les constructeurs et méthodes héritées, et prend en charge les déclarations anticipées de fonctions. Il accepte les instances de sous-classes là où une superclasse est attendue et signale les fonctions avec un retour non `none` qui ne contiennent aucun `return` (analyse conservatrice). Les valeurs dynamiques inconnues et les collections hétérogènes restent acceptées : il s’agit d’une vérification progressive, pas encore d’un type checker complet.

### Lint

```bash
PYTHONPATH=src python3 -m ia --lint examples/type_annotations.ia
```

Le linter signale progressivement les paramètres, variables locales, imports et fonctions non exportées inutilisés, les clés de dictionnaire littérales dupliquées, les conditions booléennes constantes et le code inaccessible après `return`, `throw`, `break` ou `continue`. Les variables globales, les conditions non littérales et les clés dynamiques ne sont pas analysées pour limiter les faux positifs.

### Trace d’exécution

```bash
PYTHONPATH=src python3 -m ia --trace examples/general.ia
```

Le mode `--trace` écrit sur `stderr` la ligne et le type de chaque instruction exécutée, y compris dans les generators. La sortie standard du programme reste inchangée.

### Débogueur interactif

```bash
PYTHONPATH=src python3 -m ia --debug examples/debugger.ia
```

Le mode `--debug` s’arrête avant la première instruction. Les commandes `break`, `clear`, `step`, `next`, `continue`, `info`, `bt`, `list` et `quit` permettent de poser des points d’arrêt, d’avancer dans le code, d’inspecter les variables et d’afficher la pile d’appels. Les messages du débogueur sont écrits sur `stderr`. Consultez le [guide du débogueur](docs/debugger.md) pour le détail des commandes.

### Compilateur et VM

```bash
PYTHONPATH=src python3 -m ia --compile examples/vm.ia
PYTHONPATH=src python3 -m ia --vm examples/vm.ia
PYTHONPATH=src python3 -m ia --vm examples/module_demo.ia
PYTHONPATH=src python3 -m ia --vm examples/advanced_classes.ia
PYTHONPATH=src python3 -m ia --vm examples/generators.ia
```

`--compile` affiche le bytecode ; `--vm` compile puis exécute le programme avec la VM Ia. La VM couvre les variables, expressions, collections, conditions, boucles, fonctions et fermetures, classes et héritage, modules, exceptions, generators, compréhensions, annotations de types runtime et builtin. Les constructions du langage ne sont pas simulées par un repli vers l’interpréteur. Consultez le [guide de la VM](docs/vm.md) pour la liste précise et les limites des modes.

### Mode restreint `--sandbox`

```bash
PYTHONPATH=src python3 -m ia --sandbox examples/sandbox.ia
```

Le mode `--sandbox` crée un répertoire temporaire, confine les opérations du module `files` et les imports, puis lance l’interpréteur dans un processus enfant avec timeout et limites POSIX. Sous Linux, il active aussi des namespaces utilisateur, mount et réseau avec Landlock en mode fail-closed : si l’isolation ne peut pas être établie, le programme n’est pas exécuté. Le mode `--isolated` propose une isolation de processus similaire pour la VM, sans ce backend Linux. Les options `--timeout`, `--max-steps` et `--max-output-bytes` permettent de borner l’exécution et les flux de sortie ; l’environnement hérité est réduit au nécessaire. Sur les plateformes non Linux, seul le confinement applicatif reste disponible. **Le sandbox n’est pas un conteneur sécurisé** : pour du code hostile, utilisez une isolation externe adaptée. Consultez [la documentation de sécurité](docs/security.md).

### Fonctionnalités disponibles

- variables, affectations, nombres, chaînes, booléens et `none` ;
- annotations de types optionnelles pour les variables, paramètres et types de retour (`let x: int = 5;`, `fn foo(a: int): string`) ;
- fonctions, paramètres, retour, récursion, closures, fonctions anonymes et hoisting des déclarations ;
- classes, constructeurs `init`, méthodes, propriétés, `this` et héritage avec `extends` ;
- `super`, interfaces avec `implements` et classes abstraites avec signatures de méthodes ;
- modules avec `import` et `export`, imports relatifs limités à la racine du projet, cache et détection des cycles ;
- exceptions avec `try`, `catch`, `finally` et `throw` ;
- exceptions personnalisées avec `class MonError extends Exception` et la propriété `message` ;
- compréhensions de tableaux et dictionnaires avec filtre optionnel (`[x for x in ...]`, `{cle: valeur for x in ...}`) ;
- `if`, `else`, `while`, `for`, `for...in`, `break` et `continue` ;
- tableaux, dictionnaires, indexation et affectation indexée ;
- tuples immuables avec syntaxe `(a, b)` et sets sans doublons avec `{a, b}` ou `set(...)` ;
- generators paresseux avec `yield`, `next` et `close`, utilisables dans `for...in` ;
- opérateurs arithmétiques, comparaisons, `and`, `or`, `not` et `!` ;
- collections : `map`, `filter`, `reduce`, `sort` et `contains` ;
- itération : `zip`, `enumerate`, `reverse` et `unique` ;
- chaînes : `split`, `join`, `replace`, `trim`, `lower` et `upper` ;
- préfixes et suffixes : `starts_with` et `ends_with` ;
- fonctions standard : `input`, `len`, `push`, `pop`, `range`, `set`, `tuple`, `add`, `remove`, `next`, `close`, `str`, `int`, `float`, `bool`, `keys`, `values`, `type`, `abs`, `sum`, `min`, `max` et `sqrt`.

`map`, `filter`, `reduce`, `sort`, `join`, `unique`, `zip`, `enumerate` et `reverse` acceptent les tableaux, tuples, sets, dictionnaires, chaînes et generators. Les generators sont consommés pendant l’opération. `reverse` retourne une liste pour les itérables non textuels et une chaîne inversée pour une chaîne.

Le langage généraliste nécessite Python 3.10 ou supérieur et aucune dépendance externe. Il s’agit d’un socle généraliste en construction, pas encore d’un remplacement complet de C ou Python.

### Modules standard

- `import "json"` : `parse(text)` et `stringify(value)` ;
- `import "files"` : `read(path)`, `write(path, content)` et `exists(path)` ;
- `import "regex"` : `match`, `search`, `replace` et `split` ;
- `import "dates"` : `now()` et `today()` en UTC, `parse(text)` et `add_days(date, days)`.
- `import "math"` : constantes `pi`, `e` et `tau`, avec :
  - arrondissement et valeur absolue : `abs`, `sqrt`, `ceil`, `floor`, `trunc`, `round` ;
  - trigonométrie : `sin`, `cos`, `tan`, `asin`, `acos`, `atan`, `atan2`, `degrees`, `radians` ;
  - fonctions hyperboliques : `sinh`, `cosh`, `tanh`, `asinh`, `acosh`, `atanh` ;
  - exponentielles et logarithmes : `exp`, `expm1`, `log`, `log1p`, `log2`, `log10`, `pow` ;
  - entiers, distances et signes : `factorial`, `gcd`, `lcm`, `hypot`, `fmod`, `remainder`, `copysign` ;
  - prédicats : `isfinite`, `isinf`, `isnan`, aussi accessibles sous les alias `is_finite`, `is_inf`, `is_nan`.

`math.log` accepte une valeur seule ou une valeur et une base. Les opérations avec des arguments invalides ou hors de leur domaine produisent une erreur Ia.

Les chemins de `files` sont résolus depuis la racine du projet et ne peuvent pas en sortir. Les clés des dictionnaires convertis en JSON doivent être des chaînes.

### Exceptions personnalisées

Une exception personnalisée hérite de `Exception` avec `class MonError extends Exception`. Le constructeur hérité définit la propriété `message`; un constructeur propre peut appeler `super(message)`. Les erreurs non capturées affichent le nom de la classe et son message.

### Termux ARM 32 et 64 bits

Le langage généraliste peut être utilisé sur Termux ARM avec Python 3.10 ou supérieur. Consultez le [guide Termux](docs/termux.md) pour l’installation et les commandes.

Ia Native reste limité à Linux x86-64. L’analyse du port natif vers ARM 32 et AArch64 est disponible dans [arm-native-port.md](docs/arm-native-port.md).

## Ia Native

Ia Native est un prototype complet d’exécution de code machine x86-64 produit directement par une IA, sans interpréteur ni compilateur. Le projet est limité à Linux x86-64 et à un sous-ensemble volontairement très restreint d’instructions et d’appels système.

## Chaîne de sécurité

1. Un adaptateur IA, ou le générateur de référence inclus, fournit des octets machine.
2. `validate_program` vérifie chaque instruction, chaque registre utilisé, chaque adresse et chaque appel système.
3. `run_validated` revérifie le programme, le charge dans un processus enfant et installe un filtre seccomp.
4. Le code machine validé ne peut effectuer que `write` sur la sortie standard et `exit`; le filtre autorise aussi `exit_group` pour la terminaison du processus enfant, avec des limites CPU, sortie et core dump.

Le validateur décode les instructions uniquement pour les vérifier. Il ne les traduit pas et ne les exécute pas. Le garde `UD2` placé après `exit` empêche l’exécution des données si l’appel système devait retourner.

## Installation Python

```bash
python3 -m pip install .
ia --help
ia-native --help
ia --version
ia-native --version
ia examples/general.ia
ia-native generate "Bonjour"
```

Pour construire une wheel sans dépendance runtime :

```bash
python3 -m pip wheel --no-deps . --wheel-dir dist
```

L’installation ne nécessite aucune dépendance Python externe. Le mode `PYTHONPATH=src` reste disponible pour une utilisation directement depuis le dépôt. La CI vérifie également l’installation de la wheel et les deux commandes dans un environnement virtuel isolé. Consultez [le guide d’installation](docs/installation.md) et [la portabilité](docs/portability.md).

## Prérequis

- Linux x86-64 pour Ia Native
- Python 3.10 ou supérieur
- Aucune dépendance Python externe

## Utilisation en ligne de commande

Générer du code machine en hexadécimal :

```bash
PYTHONPATH=src python3 -m ia_native generate "Bonjour"
```

Valider du code machine :

```bash
PYTHONPATH=src python3 -m ia_native validate <code_hexadécimal>
```

Générer, valider et exécuter un programme :

```bash
PYTHONPATH=src python3 -m ia_native run $'Bonjour depuis x86-64\n'
```

Exécuter l’exemple Python :

```bash
PYTHONPATH=src python3 examples/demo.py
```

## API Python

```python
from ia_native import execute_generated_code, generate_program

code = generate_program(["Bonjour\n"])
result = execute_generated_code(code, timeout=5)
print(result.output, end="")
```

Pour brancher un modèle IA, celui-ci doit retourner des octets machine à `execute_generated_code`. Le générateur inclus est un encodeur de référence déterministe, pas un modèle IA.

## Format accepté

Le validateur accepte uniquement :

- `mov eax, imm32`, `mov edi, imm32` et `mov edx, imm32` ;
- `lea rsi, [rip + disp32]` ;
- `syscall` pour `write(1, message, longueur)` ou `exit(code)` ;
- un `UD2` obligatoire après le `exit` final ;
- des messages UTF-8 contigus, sans caractères de contrôle dangereux.

Toutes les autres instructions, les sauts, les accès mémoire libres, les appels système autres que `write` et `exit`, et les données non référencées sont refusés.

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m compileall -q src
```

Les tests d’exécution sont ignorés sur les plateformes autres que Linux x86-64. Ils vérifient aussi le rejet des instructions inconnues, des appels système interdits, des adresses invalides et des messages invalides. Consultez [la documentation performance et charge](docs/performance.md) pour les benchmarks, le profilage mémoire et les tests de charge, et [le guide de fuzzing](docs/fuzzing.md) pour les tests bornés et déterministes.

## Open source

Le projet est publié sous **licence MIT**. Consultez [LICENSE](LICENSE) pour les conditions d’utilisation, de modification et de redistribution, [SECURITY.md](SECURITY.md) pour la divulgation responsable des vulnérabilités et [CHANGELOG.md](CHANGELOG.md) pour l’historique des versions.

## Contribuer

Vous pouvez utiliser le projet comme base de vos propres expériences et proposer des améliorations. Consultez [CONTRIBUTING.md](CONTRIBUTING.md) pour les prérequis, les tests et les règles de contribution.

## Limites

Ia Native reste une démonstration de chaîne native sûre : il ne fournit ni réseau, ni système de fichiers, ni exécution arbitraire. Le langage généraliste Ia est un socle en construction et ne couvre pas encore toutes les fonctionnalités de C ou Python. Ne contournez jamais la validation native et n’élargissez sa liste seccomp sans une nouvelle analyse de sécurité.
