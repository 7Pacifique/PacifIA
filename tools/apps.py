"""
Controle des applications sous Windows 11.
Utilise subprocess pour lancer les programmes et pywin32 (win32gui) pour
piloter les fenetres, en remplacement de wmctrl (Linux uniquement).

Prerequis systeme : pip install pywin32

Cas particulier VLC : le lancement passe par tools.music.launch_vlc() au
lieu d'une logique dediee ici, pour garantir que toute instance VLC
ouverte par PacifIA a systematiquement son canal RC actif.
"""

import subprocess

import win32con
import win32gui

from tools.music import launch_vlc
from tools.registry import register_tool

VLC_NAMES = {
    "vlc",
    "lecteur multimedia",
    "lecteur multimédia",
    "lecteur video",
    "lecteur vidéo",
}


def _enum_windows() -> list[tuple[int, str]]:
    """Retourne la liste (handle, titre) des fenetres visibles avec un titre."""
    windows = []

    def _callback(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd)
            if title.strip():
                windows.append((hwnd, title))
        return True

    win32gui.EnumWindows(_callback, None)
    return windows


def open_app(app_name: str) -> str:
    """Lance une application par son nom de commande (ex: 'notepad', 'code', 'vlc')."""
    normalized_name = app_name.strip().casefold()
    if normalized_name in VLC_NAMES:
        return launch_vlc(target=None)

    try:
        subprocess.Popen(
            [app_name],
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return f"Application '{app_name}' lancee."
    except (FileNotFoundError, OSError):
        return f"Impossible de trouver la commande '{app_name}'. Verifie qu'elle est installee."


def close_app(window_title: str) -> str:
    """Ferme la fenetre dont le titre contient window_title."""
    needle = window_title.casefold()
    for hwnd, title in _enum_windows():
        if needle in title.casefold():
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            return f"Fenetre '{title}' fermee."
    return f"Aucune fenetre correspondant a '{window_title}' n'a ete trouvee."


def list_open_windows() -> str:
    """Liste les fenetres actuellement ouvertes."""
    windows = _enum_windows()
    if not windows:
        return "Aucune fenetre ouverte detectee."
    titles = [title for _, title in windows]
    return "Fenetres ouvertes : " + ", ".join(titles)


def minimize_app(window_title: str) -> str:
    """Masque (minimise) la fenetre correspondante."""
    needle = window_title.casefold()
    for hwnd, title in _enum_windows():
        if needle in title.casefold():
            win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
            return f"Fenetre '{title}' minimisee."
    return f"Aucune fenetre correspondant a '{window_title}' n'a ete trouvee."


register_tool(
    name="open_app",
    description=(
        "Ouvre/lance une application sur le PC a partir de son nom de commande "
        "(ex: notepad, code, vlc). Pour une demande d'ouverture du lecteur "
        "multimedia ou de VLC sans contenu a lire, appelle cet outil avec app_name='vlc' "
        "(ou le nom du lecteur multimedia). N'annonce l'ouverture de VLC que si cet "
        "outil confirme que son canal est actif. Pour lire un fichier audio "
        "precis, utilise music_play_file."
    ),
    parameters={
        "type": "object",
        "properties": {
            "app_name": {
                "type": "string",
                "description": "Nom de la commande systeme de l'application a lancer.",
            }
        },
        "required": ["app_name"],
    },
    handler=open_app,
)

register_tool(
    name="close_app",
    description="Ferme une fenetre ouverte dont le titre correspond au texte donne.",
    parameters={
        "type": "object",
        "properties": {
            "window_title": {
                "type": "string",
                "description": "Texte (partiel ou complet) du titre de la fenetre a fermer.",
            }
        },
        "required": ["window_title"],
    },
    handler=close_app,
)

register_tool(
    name="list_open_windows",
    description="Liste toutes les fenetres actuellement ouvertes sur le bureau.",
    parameters={"type": "object", "properties": {}},
    handler=list_open_windows,
)

register_tool(
    name="minimize_app",
    description="Minimise (masque) une fenetre ouverte dont le titre correspond au texte donne.",
    parameters={
        "type": "object",
        "properties": {
            "window_title": {
                "type": "string",
                "description": "Texte (partiel ou complet) du titre de la fenetre a minimiser.",
            }
        },
        "required": ["window_title"],
    },
    handler=minimize_app,
)
