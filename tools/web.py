"""
Actions navigateur : ouverture d'URL et recherche web.
Utilise le navigateur par defaut du systeme (xdg-open), pas de dependance lourde.
"""

import webbrowser
from urllib.parse import quote_plus

from tools.registry import register_tool


def open_url(url: str) -> str:
    """Ouvre une URL dans le navigateur par defaut."""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    webbrowser.open(url)
    return f"Ouverture de {url} dans le navigateur."


def web_search(query: str) -> str:
    """Lance une recherche web (Google) pour la requete donnee."""
    url = f"https://www.google.com/search?q={quote_plus(query)}"
    webbrowser.open(url)
    return f"Recherche lancee pour : {query}"


register_tool(
    name="open_url",
    description="Ouvre une adresse web (URL) dans le navigateur par defaut.",
    parameters={
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "Adresse web a ouvrir."}
        },
        "required": ["url"],
    },
    handler=open_url,
)

register_tool(
    name="web_search",
    description="Effectue une recherche web pour une requete donnee et ouvre les resultats dans le navigateur.",
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Termes de recherche."}
        },
        "required": ["query"],
    },
    handler=web_search,
)
