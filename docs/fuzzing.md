# Fuzzing déterministe

La suite `tests/test_fuzz.py` utilise uniquement la bibliothèque standard Python. Les graines sont fixes afin que chaque échec puisse être reproduit sur Linux, macOS et Windows.

## Couverture

- sources aléatoires et cas limites pour le lexer et le parser, avec uniquement `IaSyntaxError` attendue pour une source invalide ;
- programmes générés sans imports, fichiers ou entrées interactives, exécutés dans l’interpréteur et la VM avec un budget de 2 000 pas, puis comparés ;
- octets aléatoires et mutations de programmes natifs valides pour le validateur, sans exécuter le code généré ;
- allers-retours générateur/validateur pour des messages UTF-8 bornés.

Le lexer refuse les chiffres non décimaux et les littéraux de plus de 4 300 chiffres avec une erreur de syntaxe Ia, quel que soit le comportement des conversions Python entre versions.

## Exécution

```bash
PYTHONPATH=src python3 -m unittest tests.test_fuzz -v
IA_FUZZ_SCALE=2 PYTHONPATH=src python3 -m unittest tests.test_fuzz -v
```

`IA_FUZZ_SCALE` doit être un entier strictement positif. Les valeurs supérieures à quatre sont plafonnées à quatre. La suite est incluse dans la découverte standard `unittest` et donc dans la CI.
