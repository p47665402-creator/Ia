# Ia sur Termux — ARM 32 et 64 bits

## Compatibilité

- **Ia généraliste 0.1.0** : compatible avec Termux ARM 32 et 64 bits si Python 3.10 ou supérieur est disponible. L’interpréteur est écrit en Python et ne dépend pas de l’architecture du processeur.
- **Ia Native 0.1.0** : limité à Linux x86-64. Il ne fonctionne pas sur Termux ARM 32 ou 64 bits.

## Installation

Dans Termux :

```bash
pkg update
pkg install git python
git clone https://github.com/p47665402-creator/Ia.git
cd Ia
export PYTHONPATH="$PWD/src"
```

Ou installez les commandes standard :

```bash
python3 -m pip install .
ia examples/general.ia
```

Pour une exécution bornée, utilisez `--isolated`, `--timeout` et éventuellement `--max-steps`. Sous Linux, `--sandbox` utilise aussi namespaces et Landlock en fail-closed ; si le noyau Termux ne permet pas ces mécanismes, la commande échoue sans exécuter le programme. Consultez [la documentation de sécurité](security.md) pour les limites exactes et les risques résiduels.

Vérifiez l’environnement :

```bash
uname -m
python --version
```

Selon l’installation de Termux, la commande Python peut être `python3` au lieu de `python`. Remplacez alors `python` par `python3` dans les commandes suivantes.

## Exécuter vos programmes

Créez `hello.ia` :

```ia
print "Bonjour";
```

puis exécutez-le avec l’interpréteur généraliste :

```bash
python -m ia hello.ia
```

Essayez également les exemples :

```bash
python -m ia examples/general.ia
python -m ia examples/extended.ia
python -m ia examples/module_demo.ia
python -m ia examples/math_module.ia
python -m ia --vm examples/vm.ia
python -m ia examples/collections.ia
python -m ia examples/iterators.ia
python -m ia examples/for_in.ia
```

## Programme interactif de somme

```bash
python -m ia examples/sum.ia
```

Saisissez deux entiers lorsque le programme les demande. Il affiche ensuite leur somme.

## Tests du langage généraliste

```bash
python -m unittest discover -s tests -p 'test_general.py' -v
python -m unittest discover -s tests -p 'test_extended.py' -v
python -m unittest discover -s tests -p 'test_input.py' -v
python -m unittest discover -s tests -p 'test_modules.py' -v
python -m unittest discover -s tests -p 'test_math.py' -v
python -m unittest discover -s tests -p 'test_collections.py' -v
python -m unittest discover -s tests -p 'test_iterators.py' -v
python -m unittest discover -s tests -p 'test_for_in.py' -v
```

Les tests d’exécution native sont réservés à Linux x86-64.

## Ia Native sur Termux ARM

Ne lancez pas ces commandes sur Termux ARM :

```bash
python -m ia_native run "Bonjour"
python examples/demo.py
```

Le générateur actuel produit du code machine x86-64 et le runner vérifie explicitement cette architecture. Le port vers ARM 32 et AArch64 fait l’objet d’une analyse séparée dans [arm-native-port.md](arm-native-port.md).

## Dépannage

Si Python ne trouve pas le module `ia`, vérifiez que vous êtes à la racine du dépôt et que `PYTHONPATH` contient `$PWD/src`.

Si la commande `python` est introuvable, essayez `python3`.

Le langage généraliste ne nécessite ni root ni installation système de paquets Python supplémentaires.
