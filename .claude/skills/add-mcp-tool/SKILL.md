---
name: add-mcp-tool
description: Ajoute un outil au serveur MCP de bout en bout (route API vérifiée, outil FastMCP, description orientée LLM, tests, catalogue, liste blanche des agents). Utiliser quand un agent a besoin d'une nouvelle capacité métier.
---

# Ajouter un outil MCP

## Étapes
1. **Vérifier la route API** correspondante dans `backend/app/routers/`. Si elle n'existe pas,
   la créer d'abord (skill `add-api-resource` ou sous-agent `backend-dev`).
2. **Sensible ?** Si l'outil agit vers l'extérieur (message, réservation, proposition client),
   la route doit créer une `approval` et renvoyer 202. Vérifier que c'est le cas.
3. **Écrire l'outil** dans `mcp-server/server/tools/<domaine>.py` :
   ```python
   @mcp.tool()
   async def search_candidates(
       skills: Annotated[list[str], Field(description="Compétences recherchées, ex. ['aide-soignant']")],
       city: Annotated[str | None, Field(description="Ville ou arrondissement")] = None,
   ) -> list[dict]:
       """Cherche des candidats disponibles correspondant à des compétences.

       Utiliser pour trouver des profils pour une mission. Ne pas utiliser pour lire
       un dossier complet (utiliser get_candidate). Renvoie au plus 10 candidats
       avec id, nom, compétences, disponibilité.
       """
   ```
   Réponse compacte ; texte de CV entre `<cv_data>…</cv_data>`.
4. **Tests** dans `mcp-server/tests/` avec l'API simulée (respx ou httpx MockTransport).
5. **Essai réel** : lancer l'API et le serveur MCP, appeler l'outil depuis MCP Inspector.
6. **Documenter** : ajouter la ligne au catalogue de `docs/architecture.md` (outil, agents, sensible).
7. **Autoriser** l'outil uniquement pour les agents concernés dans `openclaw/agents/<agent>.md`.
8. Mettre à jour `docs/PROGRESS.md`.
