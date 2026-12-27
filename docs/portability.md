# Portabilité

| Composant | Linux x86-64 | Linux ARM32/ARM64 | macOS | Windows |
| --- | --- | --- | --- | --- |
| Langage généraliste, interpréteur et VM | Oui | Oui avec Python | Oui avec Python | Oui avec Python |
| Isolation avec limites POSIX | Oui | Oui | Timeout et groupe de processus | Non |
| Ia Native x86-64 | Oui | Non | Non | Non |

Le langage généraliste ne dépend pas d’un compilateur C et nécessite seulement Python 3.10 ou supérieur. Les limites POSIX ne sont pas disponibles sous Windows ; le timeout du processus reste disponible, mais il ne faut pas le présenter comme une isolation équivalente.

Ia Native reste volontairement limité à Linux x86-64. Le port ARM32/ARM64 est documenté dans [arm-native-port.md](arm-native-port.md) et n’est pas implémenté.

Pour détecter la plateforme native depuis Python :

```python
from ia_native import is_native_supported

if is_native_supported():
    print("Exécution native disponible")
else:
    print("Utiliser l’interpréteur ou la VM")
```

La CI exécute les tests généraux sur Ubuntu, macOS et Windows. Les tests natifs d’exécution sont ignorés sur les plateformes non prises en charge ; la génération et la validation du code restent testables partout.
