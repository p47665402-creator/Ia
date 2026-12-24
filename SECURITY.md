# Politique de sécurité et divulgation responsable

## Versions concernées

Seule la dernière version stable indiquée dans `pyproject.toml` reçoit des correctifs de sécurité. Les versions antérieures ne sont plus maintenues. Les rapports doivent préciser la version et le composant concerné : interpréteur, VM, Ia Native, sandbox Linux, packaging ou documentation.

## Signaler une vulnérabilité

Ne publiez pas de preuve de concept, de secret ou de détails exploitables dans une issue publique. Privilégiez [GitHub Private Vulnerability Reporting](https://github.com/p47665402-creator/Ia/security/advisories/new) lorsque cette fonctionnalité est activée par les mainteneurs.

Si ce canal est indisponible, contactez les mainteneurs via le profil GitHub `p47665402-creator` pour demander un canal privé. Une issue publique ne doit contenir qu’une description non sensible permettant de demander ce canal ; ne joignez pas de code d’exploitation.

Un rapport utile comprend :

- la version et le composant affectés ;
- les étapes de reproduction dans un environnement local ou loopback ;
- limpact potentiel et les prérequis ;
- les logs ou traces expurgés de secrets ;
- une proposition de correction, si disponible.

Ne testez pas l’isolation contre un système tiers et ne publiez pas de contournement sans accord écrit des mainteneurs.

## Traitement

Les mainteneurs visent un accusé de réception sous cinq jours ouvrés et une première évaluation sous dix jours ouvrés. Un correctif, une version de maintenance et, si nécessaire, un advisory coordonné sont publiés après validation. Les délais peuvent varier selon la gravité et la disponibilité d’un environnement de test.

## Périmètre

Sont concernés le code de ce dépôt, ses workers, ses mécanismes d’isolation et son installation. Les configurations hôtes non documentées, les dépendances tierces non modifiées et l’utilisation de code non fiable sans isolation externe ne constituent pas à eux seuls une vulnérabilité du projet.

Consultez aussi [la documentation de sécurité](docs/security.md) pour les garanties réellement implémentées et leurs limites.
