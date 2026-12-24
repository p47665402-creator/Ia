# Analyse du port natif Ia Native vers ARM

## Statut

Le port natif ARM **n’est pas implémenté** dans la version 0.1.0. Ia Native produit et exécute uniquement du code machine x86-64 sur Linux x86-64.

## Dépendances x86-64 actuelles

- encodage des instructions `mov`, `lea`, `syscall` et `UD2` ;
- convention d’appel et numéros d’appels système x86-64 ;
- adresse des messages via des déplacements RIP-relatifs ;
- filtre seccomp avec `AUDIT_ARCH_X86_64` ;
- vérification de `platform.machine()` dans le runner.

## Cibles à prendre en charge

- **AArch64** pour Termux 64 bits ;
- **ARMv7/ARM hard-float** pour Termux 32 bits.

Chaque cible nécessite son propre encodeur d’instructions, sa convention d’appels système et son identification seccomp. Les octets x86-64 ne doivent jamais être réutilisés sur ARM.

## Travaux nécessaires

1. Détecter l’architecture et la largeur des pointeurs avec `platform.machine()` et la taille des pointeurs Python.
2. Ajouter un backend d’encodage pour AArch64 et un backend pour ARMv7.
3. Définir les tables d’appels système et les registres d’arguments pour chaque cible.
4. Adapter l’adressage des messages et la maintenance du cache d’instructions.
5. Adapter le filtre seccomp aux architectures et aux appels système correspondants.
6. Adapter le runner et les tests aux plateformes ARM.
7. Valider les programmes sur du matériel ARM réel ou dans un émulateur approprié.

## Critères de livraison d’un port

- génération et validation de programmes pour chaque architecture ;
- exécution isolée avec les mêmes garanties de sécurité que la version x86-64 ;
- tests de rejet des instructions et appels système invalides ;
- documentation des différences d’ABI et des limitations.

Cette note décrit une feuille de route technique ; elle ne signifie pas que le port est disponible.
