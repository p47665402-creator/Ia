# Sécurité de l’exécution Ia

Ce document décrit les mécanismes réellement implémentés. Il ne constitue pas une certification de sécurité. Pour signaler une vulnérabilité, consultez [la politique de divulgation](../SECURITY.md).

## Expressions régulières

Les opérations `regex.match`, `regex.search`, `regex.replace` et `regex.split`, ainsi que la compilation du motif, sont exécutées dans un worker séparé avec un délai maximal d’une seconde. Les limites par défaut sont :

- motif : 1 024 caractères ;
- texte : 65 536 caractères ;
- remplacement : 1 024 caractères ;
- résultat : 65 536 caractères ou taille agrégée équivalente, avec une borne anticipée pour l’expansion des remplacements ;
- `split` : au maximum 4 096 items.

Sur POSIX, lorsque ces limites sont disponibles, le worker impose aussi une limite CPU de cinq secondes, 256 Mio d’espace d’adressage et l’interdiction des core dumps ; le timeout parent reste d’une seconde. Le worker est un sous-processus Python lancé de la même façon sur toutes les plateformes. Une expression coûteuse, un motif invalide ou un résultat excessif produit une erreur Ia. Ces protections s’appliquent à l’interpréteur et à la VM. Elles ne remplacent pas une isolation système complète.

## `--sandbox` et `--isolated`

`--isolated` lance le programme dans un processus enfant avec timeout et limites de ressources, sans activer le backend Linux du sandbox. `--sandbox` conserve le confinement applicatif des fichiers et imports dans un répertoire temporaire.

Sous Linux, `--sandbox` active en plus un backend **fail-closed** :

- des namespaces utilisateur, mount et réseau sont créés, la propagation des montages est rendue privée et les capabilities sont retirées avant l’activation de Landlock ;
- Landlock applique une allowlist filesystem : les chemins runtime sont en lecture/exécution, la source est en lecture et le répertoire temporaire est le seul répertoire de travail en lecture/écriture (`/dev/null` reste accessible en écriture) ; les actions Landlock gérées hors de cette allowlist sont refusées ;
- le nouveau namespace réseau ne fournit pas d’interface externe ; les tests vérifient aussi l’inaccessibilité d’un serveur loopback du parent ;
- si un namespace, Landlock ou une règle ne peut pas être établi, le programme enfant n’est pas exécuté et la commande retourne une erreur au lieu de rétrograder silencieusement.

Le répertoire temporaire est créé par le parent afin que la politique Landlock connaisse son chemin exact. `linux_sandbox.is_available()` fournit une sonde de pré-vérification pour les tests et la CI ; elle ne désactive jamais le mode fail-closed de l’exécution.

Les processus enfants (modes `--sandbox` et `--isolated`, worker regex) retirent le dossier courant de `sys.path` avant tout import : un fichier Python placé dans le projet exécuté n’est pas chargé. Les chaînes et tableaux produits par `+` ou `replace` sont limités à 10 millions d’éléments ; `push` et `join` ne le sont pas, seules les limites de processus les bornent.

Le lanceur utilise :

- un délai maximal de deux secondes par défaut, configurable avec `--timeout`, qui doit être fini et strictement positif ;
- un environnement minimal limité aux variables nécessaires au Python et au projet, sans copie générale des secrets ;
- stdin reconnecté à `DEVNULL` et fermeture des descripteurs hérités ;
- une borne de un Mio par flux de sortie standard ou d’erreur par défaut, configurable avec `--max-output-bytes` ;
- sur POSIX, une limite CPU de cinq secondes, 256 Mio d’espace d’adressage, 1 Mio de taille de fichier, 64 descripteurs ouverts et l’interdiction des core dumps.

Sur Windows et les autres plateformes non Linux, seuls le confinement applicatif et les limites de processus restent disponibles ; ils ne constituent pas une isolation équivalente au backend Linux.

`--max-steps` permet aussi de borner le nombre d’instructions ou d’évaluations dans l’API et la CLI. Landlock ne couvre pas tous les appels système (`stat`, `access`, `chdir`, `chmod` et autres), les descripteurs ouverts avant l’activation ne sont pas rétroactivement confinés, et il n’y a pas de seccomp généraliste, de namespace PID ou de cgroup dans ce backend. Une évasion du noyau ou du namespace reste possible en théorie. **Ce mode n’est pas un conteneur sécurisé et ne certifie pas l’exécution de code hostile.** Pour ce cas, utilisez un conteneur ou une VM externe avec une politique default-deny, des secrets absents et une isolation supplémentaire adaptée.

## Ia Native

Ia Native reste limité à Linux x86-64. Son runner revalide le programme, utilise un processus enfant, installe un filtre seccomp x86-64 et impose des limites CPU, de sortie et de core dump. La sortie totale est bornée à 8 192 octets par le validateur et revérifiée par le runner ; le timeout doit être fini et strictement positif. La allowlist ne doit pas être élargie sans nouvelle analyse de sécurité.

Le port ARM32/ARM64 reste un travail distinct décrit dans `arm-native-port.md`.

## Tests

```bash
PYTHONPATH=src python3 -m unittest tests.test_regex_security tests.test_isolation tests.test_linux_sandbox tests.test_parser_robustness tests.test_native_adversarial -v
```
