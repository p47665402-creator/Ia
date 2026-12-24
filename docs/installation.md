# Installation et vérification

## Prérequis

- Python 3.10 ou supérieur ;
- `pip` ;
- aucune dépendance Python externe.

## Installation depuis le dépôt

```bash
python3 -m pip install .
```

Vérifiez les commandes installées :

```bash
ia --version
ia-native --version
ia examples/general.ia
```

La commande `ia-native` reste disponible pour générer et valider du code, mais son exécution est réservée à Linux x86-64. Sur les autres plateformes, elle renvoie une erreur contrôlée.

Pour désinstaller :

```bash
python3 -m pip uninstall ia-language
```

## Termux ARM

Le langage généraliste fonctionne avec Python 3.10 ou supérieur sur Termux ARM32/ARM64. Consultez [le guide Termux](termux.md) pour l’installation sans packaging et les commandes depuis le dépôt.

## Installation depuis une wheel

```bash
python3 -m pip install dist/ia_language-0.1.0-py3-none-any.whl
```

La wheel ne contient pas de dépendance d’exécution externe. Les exemples et la documentation restent dans le dépôt.
