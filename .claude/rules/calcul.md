---
paths:
  - "src/charpente/structure/**"
  - "src/charpente/normes/**"
  - "src/charpente/conception/**"
---

# Code de calcul

- Toute formule cite sa norme, son article et son édition. Aucun mélange d'éditions ni d'annexes nationales ; un coefficient absent reste « à définir ».
- Hors du domaine d'une règle : refuser ou répondre « non vérifié », jamais extrapoler. Un calcul qui ne converge pas ne rend aucun résultat.
- Champ nouveau dans `modele.py` : valeur par défaut neutre, retirée par `_sans_neuf`, pour que les anciens projets gardent leur empreinte.
- Un résultat lit une donnée nouvelle : vérifier `structure/dependances.py` et rejouer `tests/test_dependances.py`.
- Une correction arrive avec l'essai qui échouait avant elle.
- Unités internes : kN, m et kN.m pour l'analyse, mm et MPa pour les sections et les normes.
