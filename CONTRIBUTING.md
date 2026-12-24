# Contribuer à Ia Native

Ia Native est open source sous licence MIT. Vous pouvez l’utiliser, l’adapter et proposer des améliorations.

## Prérequis

- Python 3.10 ou supérieur
- Linux x86-64 pour les tests d’exécution native
- Aucune dépendance Python externe

## Préparer le projet

Clonez votre fork ou le dépôt, puis placez-vous à sa racine :

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m compileall -q src examples
```

## Proposer une modification

1. Créez une branche depuis `main`.
2. Ajoutez ou adaptez le code et la documentation.
3. Exécutez tous les tests et l’exemple.
4. Ouvrez une pull request en expliquant les changements et les vérifications.

## Sécurité

Ne contournez pas `validate_program` et ne désactivez pas le filtre seccomp. Ne désactivez pas non plus les namespaces, Landlock, la suppression des capabilities ou le mode fail-closed du backend Linux. Toute extension des instructions, des appels système ou des règles d’isolation doit être accompagnée d’une analyse de sécurité et de tests de rejet ou de contournement.
