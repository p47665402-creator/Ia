# Déboguer un programme Ia

Le mode `--debug` ouvre un débogueur interactif pour l’interpréteur généraliste :

```bash
PYTHONPATH=src python3 -m ia --debug examples/debugger.ia
```

L’exécution s’arrête avant la première instruction. Les commandes et les messages du débogueur sont écrits sur `stderr`, tandis que la sortie du programme reste sur `stdout`.

## Commandes

- `break <ligne>` ou `b <ligne>` ajoute un point d’arrêt ; `break` sans argument les liste.
- `clear <ligne>` supprime un point d’arrêt.
- `step` ou `s` exécute l’instruction suivante et entre dans les appels de fonctions.
- `next` ou `n` exécute l’instruction sans s’arrêter dans les appels de fonctions ; une boucle peut néanmoins afficher une nouvelle étape dans son corps.
- `continue` ou `c` continue jusqu’au prochain point d’arrêt.
- `info` affiche les variables visibles ; `info <nom>` affiche une variable particulière.
- `bt` ou `backtrace` affiche la pile d’appels.
- `list` ou `l` affiche le code source autour de la ligne courante.
- `help` affiche l’aide ; `quit` ou `q` arrête le débogage.

À la fin des commandes standard en entrée, le programme continue automatiquement. Les points d’arrêt utilisent des numéros de ligne ; si plusieurs modules utilisent la même ligne, le point d’arrêt peut concerner chacun d’eux.

## Exemple

Avec `examples/debugger.ia`, vous pouvez saisir :

```text
break 8
continue
info
list
clear 8
continue
```

Le programme s’arrête sur l’addition dans la boucle, permet d’inspecter `values`, `total` et `value`, puis termine avec le résultat `10`.

Le débogueur ne change pas les contrôles de sécurité. Il peut être combiné avec `--sandbox` pour confiner les fichiers et les imports.
