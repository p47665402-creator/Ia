# Historique des changements

Le format suit les conventions de *Keep a Changelog*. Les versions sont synchronisées avec `pyproject.toml` et les paquets Python.

## [Non publié]

### Ajouté

- Suite de fuzzing déterministe et bornée pour le lexer, le parser, l’interpréteur, la VM et le validateur natif.

### Corrigé

- Erreurs Python du lexer sur les chiffres non décimaux et les littéraux trop longs ; ils sont maintenant signalés comme erreurs de syntaxe Ia.

## [0.2.0] — 2026-12-24

Première version de référence stable et testée du socle généraliste Ia. Ia Native reste expérimental et limité à Linux x86-64 ; cette version ne prétend pas remplacer C ou Python.

### Ajouté

- Comparaison interpréteur/VM des résultats, erreurs, prompts, variables finales, modules et effets de fichiers, y compris avant une exception.
- Benchmarks reproductibles et profilage mémoire avec `benchmarks/benchmark.py`.
- Tests de charge bornés pour les collections, generators et expressions régulières.
- Grammaire EBNF de référence dans `docs/grammar.ebnf`.
- Politique de divulgation responsable dans `SECURITY.md`.
- Backend Linux fail-closed pour `--sandbox` avec namespaces, Landlock, suppression des capabilities et tests de contournement.
- Cache LRU borné et isolé par moteur pour les résultats regex réussis.

### Corrigé

- Évasions filesystem, liens symboliques, chemins `/proc`, accès réseau et exécution après échec de configuration du sandbox.
- Import de `ia_native.__main__` et import natif sans module POSIX `resource`.
- Repli regex lorsqu’aucun fichier principal n’est disponible pour `spawn`.

### Changé

- Métadonnées de packaging, documentation d’installation et job CI de wheel/venv.
- Documentation de sécurité et de portabilité actualisées.

### Limites connues

- Le sandbox Linux ne constitue pas un conteneur sécurisé complet ; du code hostile nécessite une isolation externe.
- Ia Native ne prend pas en charge ARM32/ARM64.
- Le vérificateur de types reste progressif et le langage généraliste reste en construction.

## Processus de version

- Utiliser la version stable courante pour les correctifs de sécurité.
- Avant chaque release : synchroniser `pyproject.toml`, `ia.__version__`, `ia_native.__version__` et ce fichier.
- Exécuter les tests, les benchmarks de fumée, la construction du wheel et la CI avant de publier.
- Documenter toute limite de sécurité dans `docs/security.md` et toute rupture de compatibilité dans cette section.
