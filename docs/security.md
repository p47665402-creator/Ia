# Sécurité de l’exécution Ia

Ce document décrit les mécanismes réellement implémentés. Il ne constitue pas une certification de sécurité.

## Expressions régulières

Les opérations `regex.match`, `regex.search`, `regex.replace` et `regex.split` sont exécutées dans un worker séparé avec un délai maximal d’une seconde. Les limites par défaut sont :

- motif : 1 024 caractères ;
- texte : 65 536 caractères ;
- remplacement : 1 024 caractères ;
- résultat : 65 536 caractères, avec une borne anticipée pour l’expansion des remplacements.

Une expression coûteuse ou un résultat excessif produit une erreur Ia. Ces protections s’appliquent à l’interpréteur et à la VM. Elles ne remplacent pas une isolation système complète.

## `--sandbox` et `--isolated`

`--sandbox` conserve le confinement des fichiers et imports dans un répertoire temporaire et lance maintenant l’interpréteur dans un processus enfant. `--isolated` permet d’appliquer une isolation similaire à la VM.

Le lanceur utilise, sur POSIX :

- un délai maximal de deux secondes par défaut, configurable avec `--timeout` ;
- une limite CPU de cinq secondes ;
- 256 Mio d’espace d’adressage ;
- 1 Mio de taille de fichier ;
- 64 descripteurs ouverts ;
- l’interdiction des core dumps ;
- stdin reconnecté à `DEVNULL` et fermeture des descripteurs hérités lorsque le système le permet.

Sur Windows, les limites POSIX ne sont pas appliquées ; le timeout du processus reste disponible mais ne constitue pas une isolation équivalente.

`--max-steps` permet aussi de borner le nombre d’instructions ou d’évaluations dans l’API et la CLI. Ces mécanismes ne fournissent pas les namespaces, le contrôle d’accès complet au système de fichiers ou un seccomp généraliste. Le code non fiable ne doit pas être exécuté sans une isolation système supplémentaire adaptée.

## Ia Native

Ia Native reste limité à Linux x86-64. Son runner revalide le programme, utilise un processus enfant, installe un filtre seccomp x86-64 et impose des limites CPU, de sortie et de core dump. La allowlist ne doit pas être élargie sans nouvelle analyse de sécurité.

Le port ARM32/ARM64 reste un travail distinct décrit dans `arm-native-port.md`.

## Tests

```bash
PYTHONPATH=src python3 -m unittest tests.test_regex_security tests.test_isolation tests.test_parser_robustness tests.test_native_adversarial -v
```
