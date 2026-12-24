/* Interface binaire d'un moteur C ou C++ local.
 *
 * Exportez exactement cette fonction (64 bits, convention C) :
 *
 *   extern "C" __declspec(dllexport)
 *   int calculer(const double *entrees, int n_entrees,
 *                double *sorties, int n_sorties,
 *                char *message, int taille_message);
 *
 * - entrees : dans l'ordre et les unités de definition.json (oui = 1, non = 0).
 * - sorties : à remplir dans l'ordre et les unités de definition.json. Une valeur laissée à NaN rend le résultat non concluant.
 * - message : texte UTF-8 terminé par zéro, facultatif.
 * - retour  : 0 si le calcul a abouti, autre chose sinon (aucune sortie n'est alors retenue).
 *
 * Une bibliothèque s'exécute dans le logiciel : une erreur mémoire peut le fermer. Pour un code peu éprouvé, préférez un programme séparé.
 */
