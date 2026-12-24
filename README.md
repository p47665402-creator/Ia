# Ia

Ia est un prototype de petit langage de programmation pour l’intelligence artificielle. Il permet de définir des variables, d’écrire des expressions et de construire des prompts interpolés avant de les transmettre à un client IA.

## Fonctionnalités du prototype

- variables avec `let` et affichage avec `print` ;
- nombres, chaînes, booléens et `none` ;
- opérations arithmétiques, comparaisons et opérateurs booléens `and`, `or`, `not` ;
- modèles de prompt avec `prompt` ;
- appels `ask ... with { ... }` avec interpolation de `{{ nom }}` ;
- client IA simulé pour exécuter les programmes sans réseau ni credential.

## Exemple

```ia
let consigne = prompt "Réponds en une phrase. Question : {{question}}";
let reponse = ask consigne with {
  question: "Qu'est-ce que l'IA ?"
};
print reponse;
```

Exécutez l’exemple fourni :

```bash
PYTHONPATH=src python3 -m ia examples/bonjour.ia
```

La sortie utilise `[réponse simulée]` et ne contacte aucun modèle.

## Syntaxe

Une instruction se termine par `;`. Les commentaires commencent par `//`.

```text
let nom = expression;
print expression;
```

Un prompt est une expression de type chaîne :

```text
let modele = prompt "Texte avec {{entree}}";
let resultat = ask modele with { entree: "valeur" };
```

`ask` accepte aussi directement une chaîne. Les entrées sont optionnelles dans le sens où le bloc peut être vide : `ask "Bonjour" with {}`.

## Développement

Le projet utilise Python 3.10 ou supérieur et la bibliothèque standard uniquement.

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m compileall -q src
```

Structure :

```text
src/ia/lexer.py        analyse lexicale
src/ia/parser.py       analyse syntaxique
src/ia/interpreter.py  exécution et client IA
src/ia/cli.py          interface en ligne de commande
tests/                 tests unitaires
examples/              programmes Ia
```

## Limitation

Ce prototype ne réalise pas d’appel réseau à un fournisseur de modèle. `SimulatedAIClient` retourne une réponse déterministe ; une implémentation réelle du protocole `AIClient` pourra être ajoutée ultérieurement.
