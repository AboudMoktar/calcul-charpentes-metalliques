---
paths:
  - "packaging/**"
  - ".github/**"
  - "src/charpente/__init__.py"
  - "docs/JOURNAL.md"
---

# Livraison

- Passer par `/release-control`. Une version est un commit essayé, pas une branche.
- Changer la version : `src/charpente/__init__.py`, `README.md`, `docs/ETAT.md`, guide, ligne de `docs/JOURNAL.md`.
- SHA-256 : relevé dans le journal de l'essai Windows, jamais recopié d'une version précédente.
- Une base au schéma supérieur ne se rouvre plus dans une version antérieure : le dire.
