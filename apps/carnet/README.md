# Carnet de notes Ia

Mini-application console écrite en Ia, organisée en modules :

- `models.ia` : classe `Etudiant`, notes, moyennes et conversion JSON ;
- `storage.ia` : chargement et sauvegarde avec les modules `files` et `json` ;
- `main.ia` : menu interactif pour ajouter des étudiants et des notes.

## Exécuter

Depuis la racine du dépôt :

```bash
export PYTHONPATH="$PWD/src"
python3 -m ia apps/carnet/main.ia
```

Ou avec la VM :

```bash
python3 -m ia --vm apps/carnet/main.ia
```

Le menu permet d’ajouter un étudiant avec sa première note, d’ajouter une note à un étudiant existant et d’afficher les moyennes. Les données sont sauvegardées dans `apps/carnet/data.json` après chaque modification. Supprime ce fichier pour réinitialiser le carnet.

## Tester

```bash
PYTHONPATH=src python3 -m unittest tests.test_carnet_app -v
```
