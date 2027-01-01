---
paths:
  - "tests/**"
  - "outils/validation/**"
---

# Essais

- La valeur attendue vient d'ailleurs que du logiciel : calcul à la main écrit dans l'essai, exemple publié et cité, ou autre logiciel. Un essai qui recopie la formule du code ne prouve rien.
- Les références d'un autre logiciel (`tests/reference_*.json`, `tests/opensees/`) se régénèrent par leur script, jamais à la main.
- Une tolérance ne s'élargit pas pour faire passer un essai.
- Dire ce qui est comparé : le solveur, la modélisation, les charges ou les combinaisons. OpenSees et PyNite ne contrôlent que le solveur.
