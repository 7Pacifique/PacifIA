"""
Creation et modification de fichiers texte ou de code.

Pas de confirmation systematique ici (contrairement a delete_file) :
ecrire ou modifier un fichier est une operation
reversible (le contenu precedent peut etre regenere ou l'utilisateur
peut simplement redemander une modification), alors que la suppression
et l'execution shell ne le sont pas toujours. write_file ecrase
entierement le fichier s'il existe deja ; append_to_file ajoute a la
suite sans toucher au contenu existant.
"""

import re
import subprocess
from pathlib import Path

from tools.registry import register_tool


def write_file(path: str, content: str) -> str:
    """Cree ou ecrase un fichier avec le contenu donne."""
    target = Path(path).expanduser()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"Fichier '{path}' ecrit ({len(content)} caracteres)."
    except OSError as exc:
        return f"Impossible d'ecrire '{path}' : {exc}"


def append_to_file(path: str, content: str) -> str:
    """Ajoute du contenu a la fin d'un fichier existant (le cree s'il n'existe pas)."""
    target = Path(path).expanduser()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(content)
        return f"Contenu ajoute a '{path}' ({len(content)} caracteres)."
    except OSError as exc:
        return f"Impossible d'ecrire dans '{path}' : {exc}"


def create_notepad_file(name: str, content: str) -> str:
    """Cree un nouveau fichier texte non destructif dans Documents et l'ouvre."""
    requested_name = Path(name.replace("\\", "/")).name
    stem = Path(requested_name).stem if Path(requested_name).suffix else requested_name
    stem = re.sub(r'[<>:"/\\|?*]', "_", stem).strip(" .")
    if not stem:
        return "Impossible de créer le fichier : le nom est vide ou invalide."

    documents = Path.home() / "Documents"
    try:
        documents.mkdir(parents=True, exist_ok=True)
        for index in range(1, 10000):
            suffix = "" if index == 1 else f" ({index})"
            target = documents / f"{stem}{suffix}.txt"
            try:
                with target.open("x", encoding="utf-8") as handle:
                    handle.write(content)
                break
            except FileExistsError:
                continue
        else:
            return "Impossible de créer un nouveau fichier : trop de noms similaires existent déjà."
    except OSError as exc:
        return f"Impossible de créer le fichier dans Documents : {exc}"

    try:
        subprocess.Popen(
            ["notepad.exe", str(target)],
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError as exc:
        return (
            f"Le fichier « {target.name} » a été créé dans Documents, "
            f"mais Bloc-notes n'a pas pu être ouvert : {exc}"
        )
    return f"Le fichier « {target.name} » a été créé dans Documents et ouvert dans Bloc-notes."


register_tool(
    name="write_file",
    description=(
        "Cree un nouveau fichier ou ECRASE un fichier existant avec le contenu donne. "
        "A utiliser pour ecrire du code, des notes, des scripts ou tout autre fichier "
        "texte a la demande de l'utilisateur. Pour ajouter a un fichier existant sans "
        "l'ecraser, utilise append_to_file a la place."
    ),
    parameters={
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Chemin du fichier a creer/ecraser."},
            "content": {"type": "string", "description": "Contenu complet a ecrire dans le fichier."},
        },
        "required": ["path", "content"],
    },
    handler=write_file,
)

register_tool(
    name="append_to_file",
    description="Ajoute du contenu a la fin d'un fichier existant, sans ecraser ce qu'il contient deja.",
    parameters={
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Chemin du fichier."},
            "content": {"type": "string", "description": "Contenu a ajouter a la fin du fichier."},
        },
        "required": ["path", "content"],
    },
    handler=append_to_file,
)

register_tool(
    name="create_notepad_file",
    description=(
        "Crée un nouveau fichier texte dans Documents avec le contenu complet fourni, "
        "sans écraser de fichier existant (un numéro est ajouté si nécessaire), puis "
        "l'ouvre dans Bloc-notes. À utiliser quand l'utilisateur demande un nouveau "
        "document Bloc-notes ou de copier le contenu d'un fichier vers un nouveau document."
    ),
    parameters={
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Nom souhaité du nouveau fichier."},
            "content": {"type": "string", "description": "Contenu complet à écrire dans le fichier."},
        },
        "required": ["name", "content"],
    },
    handler=create_notepad_file,
)
