# Historique des changements

Le format suit les conventions de *Keep a Changelog*. Les versions sont synchronisées avec `pyproject.toml` et les paquets Python.

## [Non publié]

### Ajouté

- Suite de fuzzing déterministe et bornée pour le lexer, le parser, l’interpréteur, la VM et le validateur natif.
- Méthodes sur les chaînes, tableaux, tuples et sets (`s.upper()`, `a.push(x)`).
- Valeurs par défaut des paramètres.
- Affectations composées `+=`, `-=`, `*=`, `/=`, `%=` et commentaires `/* ... */`.

### Modifié

- Chaque tour de boucle `for` crée une nouvelle variable pour les fonctions qui la capturent (changement de comportement).
- Dans les dictionnaires, `true`/`false` ne sont plus confondus avec `1`/`0` (changement de comportement).

### Sécurité

- Les processus enfants n’importent plus de modules Python depuis le dossier courant.
- Les chemins et fichiers invalides, et les demi-codets JSON, produisent des erreurs Ia au lieu de tracebacks.
- Bornage des chaînes et tableaux produits par `+` et `replace`.

### Corrigé

- Erreurs Python du lexer sur les chiffres non décimaux et les littéraux trop longs ; ils sont maintenant signalés comme erreurs de syntaxe Ia.
- Récursion limitée à environ 150 appels avec l’interpréteur : la limite est désormais de 1000 appels, avec une erreur Ia claire.
- Les sorties de `print` sont affichées immédiatement par la CLI : elles ne sont plus perdues en cas d’erreur ni placées après les invites de `input`.
- Tracebacks Python sur les débordements numériques, les grands entiers et les structures cycliques.
- Une exception lancée dans un générateur conserve sa valeur et reste capturable comme objet.
- `[1] == [true]` vaut désormais `false`, comme `1 == true`.

## [0.2.0] — 2026-12-24

Première version de référence stable et testée du socle généraliste Ia. Ia Native reste expérimental et limité à Linux x86-64 ; cette version ne prétend pas remplacer C ou Python.

### Ajouté

- Comparaison interpréteur/VM des résultats, erreurs, prompts, variables finales, modules et effets de fichiers, y compris avant une exception.
- Benchmarks reproductibles et profilage mémoire avec `benchmarks/benchmark.py`.
- Tests de charge bornés pour les collections, generators et expressions régulières.
- Grammaire EBNF de référence dans `docs/grammar.ebnf`.
- Politique de divulgation responsable dans `SECURITY.md`.
- Backend Linux fail-closed pour `--sandbox` avec namespaces, Landlock, suppression des capabilities et tests de contournement.
- Cache LRU borné et isolé par moteur pour les résultats regex réussis.

### Corrigé

- Évasions filesystem, liens symboliques, chemins `/proc`, accès réseau et exécution après échec de configuration du sandbox.
- Import de `ia_native.__main__` et import natif sans module POSIX `resource`.
- Repli regex lorsqu’aucun fichier principal n’est disponible pour `spawn`.

### Changé

- Métadonnées de packaging, documentation d’installation et job CI de wheel/venv.
- Documentation de sécurité et de portabilité actualisées.

### Limites connues

- Le sandbox Linux ne constitue pas un conteneur sécurisé complet ; du code hostile nécessite une isolation externe.
- Ia Native ne prend pas en charge ARM32/ARM64.
- Le vérificateur de types reste progressif et le langage généraliste reste en construction.

## Processus de version

- Utiliser la version stable courante pour les correctifs de sécurité.
- Avant chaque release : synchroniser `pyproject.toml`, `ia.__version__`, `ia_native.__version__` et ce fichier.
- Exécuter les tests, les benchmarks de fumée, la construction du wheel et la CI avant de publier.
- Documenter toute limite de sécurité dans `docs/security.md` et toute rupture de compatibilité dans cette section.
