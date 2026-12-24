# Performance, mémoire et charge

## Benchmarks reproductibles

Le script utilise uniquement la bibliothèque standard Python :

```bash
python3 benchmarks/benchmark.py --program arithmetic --repeat 5 --warmup 1 --json
python3 benchmarks/benchmark.py --program collections --repeat 5 --warmup 1
python3 benchmarks/benchmark.py --program generators --repeat 5 --warmup 1 --json
python3 benchmarks/benchmark.py --program regex --repeat 5 --warmup 1 --json
```

Les programmes disponibles sont `arithmetic`, `collections`, `generators` et `regex`. Chaque mesure recharge et compile la source, puis compare l’empreinte SHA-256 de la sortie des deux moteurs. Le JSON contient la version de Python, la plateforme, le nombre de répétitions, les statistiques temporelles et les empreintes de sortie.

Pour des comparaisons utiles, utilisez la même machine, la même version de Python et le même nombre de warmups. Privilégiez la médiane et l’écart-type plutôt qu’un temps isolé. Les tests unitaires ne fixent pas de seuil temporel, car les mesures dépendent de l’ordonnanceur et de la charge du système.

## Profilage mémoire

Ajoutez `--memory` pour activer `tracemalloc` :

```bash
python3 benchmarks/benchmark.py --program collections --repeat 3 --warmup 1 --memory --json
```

Le rapport inclut `peak_python_bytes`, mesuré par `tracemalloc`, et `max_rss_bytes` lorsque le module POSIX `resource` est disponible. `ru_maxrss` est un maximum de processus et non une mesure isolée de chaque itération ; son unité est convertie en octets sous Linux. Le profilage `tracemalloc` ajoute de la surcharge et doit être exécuté séparément des benchmarks temporels.

## Tests de charge

Les tests de charge sont petits par défaut et plafonnés à quatre fois leur taille de base :

```bash
PYTHONPATH=src python3 -m unittest tests.test_load -v
IA_LOAD_SCALE=2 PYTHONPATH=src python3 -m unittest tests.test_load -v
```

`IA_LOAD_SCALE` doit être un entier strictement positif ; les valeurs supérieures à quatre sont plafonnées à quatre. Les tests couvrent une grande collection, un generator consommé et des appels regex répétés sur les deux moteurs.

## Coût des workers regex

Les résultats regex réussis sont conservés dans un cache LRU de 64 entrées, isolé par moteur. Les listes sont copiées pour éviter de partager une mutation entre appels. Les erreurs, les timeouts et les entrées hors limites ne sont pas mis en cache. Les motifs uniques paient toujours le coût de lancement et d’exécution du worker ; aucun worker persistant n’est utilisé, afin de ne pas partager un contexte compromis entre requêtes.

Les benchmarks `regex` avec warmup montrent l’effet du cache sur les appels répétés. Les mesures sans warmup incluent le premier lancement du worker.
