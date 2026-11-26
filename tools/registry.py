"""
Registre des outils (tools) exposes au LLM pour le function calling.

Chaque outil est declare avec :
  - un schema JSON (format attendu par l'API Groq, compatible OpenAI)
  - une fonction Python reellement executee

Pour ajouter un nouvel outil : l'implementer dans tools/<module>.py,
puis l'enregistrer ici avec register_tool().
"""

from typing import Callable, Any

_TOOLS: dict[str, dict[str, Any]] = {}


def register_tool(name: str, description: str, parameters: dict, handler: Callable) -> None:
    """Enregistre un outil utilisable par le LLM."""
    _TOOLS[name] = {
        "schema": {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": parameters,
            },
        },
        "handler": handler,
    }


def get_schemas() -> list[dict]:
    """Retourne la liste des schemas a passer a l'API Groq (parametre tools=)."""
    return [t["schema"] for t in _TOOLS.values()]


def execute(name: str, arguments: dict) -> str:
    """Execute l'outil demande et retourne un resultat texte pour le LLM."""
    if name not in _TOOLS:
        return f"Erreur : outil '{name}' inconnu."
    try:
        result = _TOOLS[name]["handler"](**arguments)
        return str(result)
    except Exception as exc:
        return f"Erreur lors de l'execution de '{name}' : {exc}"


def load_all_tools() -> None:
    """Importe tous les modules d'outils pour declencher leur enregistrement."""
    from tools import apps, execution, files, music, notifications, reading, web, writing  # noqa: F401
