"""Gestion, recherche et ouverture des fichiers et dossiers."""

import logging
import os
import shutil
from pathlib import Path

from tools.registry import register_tool

HOME = Path.home()
_LOGGER = logging.getLogger(__name__)
_WINDOWS_HOME_SYSTEM_DIRECTORIES = {
    "appdata",
    "application data",
    "cookies",
    "local settings",
    "menu démarrer",
    "mes documents",
    "modèles",
    "recent",
    "sendto",
    "voisinage d'impression",
    "voisinage réseau",
}
_WINDOWS_DOCUMENTS_LEGACY_DIRECTORIES = {"ma musique", "mes images", "mes vidéos"}


def _friendly_location(path: Path) -> str:
    folder = path.parent.name
    labels = {
        "desktop": "Bureau",
        "documents": "Documents",
        "downloads": "Téléchargements",
        "music": "Musique",
        "pictures": "Images",
        "videos": "Vidéos",
    }
    return labels.get(folder.casefold(), folder or "dossier personnel")


def _resolve_exact_files(
    name: str, root: Path = HOME, folder: str | None = None
) -> list[Path]:
    candidate = Path(name).expanduser()
    if candidate.is_file():
        matches = [candidate]
    elif candidate.parent != Path("."):
        if not candidate.parent.is_dir():
            return []
        wanted = candidate.name.casefold()
        matches = [
            path
            for path in candidate.parent.iterdir()
            if path.is_file()
            and (path.name.casefold() == wanted or path.stem.casefold() == wanted)
        ]
    elif candidate.name != name:
        return []
    else:
        matches = find_files_by_exact_name(name, root)

    if folder:
        wanted_folder = Path(folder.strip()).name.casefold()
        matches = [
            path
            for path in matches
            if any(part.casefold() == wanted_folder for part in path.parent.parts)
            or _friendly_location(path).casefold() == wanted_folder
        ]
    return matches


def search_files(query: str, root: str = str(HOME)) -> str:
    """Recherche d'abord le nom exact (extension facultative), puis par fragment."""
    matches = []
    root_path = Path(root).expanduser()
    if not root_path.exists():
        return "Le dossier de recherche n'est pas accessible."
    if not query.strip():
        return "Indique le nom du fichier à rechercher."

    exact_matches = find_files_by_exact_name(query.strip(), root_path)
    if exact_matches:
        locations = [
            f"{path.name} (dans le dossier {_friendly_location(path)})"
            for path in exact_matches[:30]
        ]
        return f"{len(exact_matches)} correspondance(s) exacte(s) :\n" + "\n".join(locations)

    for dirpath, dirnames, filenames in os.walk(root_path):
        # on evite de descendre dans des dossiers caches ou volumineux
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames + dirnames:
            if query.lower() in name.lower():
                matches.append(os.path.join(dirpath, name))
        if len(matches) >= 30:
            break

    if not matches:
        return f"Aucun fichier ou dossier correspondant à « {query} » n'a été trouvé."
    locations = []
    for match in matches[:30]:
        path = Path(match)
        locations.append(f"{path.name} (dans le dossier {_friendly_location(path)})")
    return f"{len(matches)} résultat(s) :\n" + "\n".join(locations)


def find_files_by_exact_name(name: str, root: Path = HOME) -> list[Path]:
    """Recherche les fichiers par nom exact ou nom sans extension, sans tenir compte de la casse."""
    if not name or Path(name).name != name:
        return []

    root_path = Path(root).expanduser()
    if not root_path.is_dir():
        raise NotADirectoryError(f"Le dossier de recherche '{root_path}' n'existe pas.")

    wanted = name.casefold()
    matches = []
    permission_denied = []

    def handle_walk_error(error: OSError) -> None:
        if isinstance(error, PermissionError):
            path = error.filename or str(root_path)
            if path not in permission_denied:
                permission_denied.append(path)
            return
        raise error

    for dirpath, dirnames, filenames in os.walk(root_path, onerror=handle_walk_error):
        current_path = Path(dirpath)

        def should_skip(directory: str) -> bool:
            if directory.startswith(".") or directory in {"venv", "node_modules", "__pycache__"}:
                return True
            if os.name != "nt":
                return False
            if current_path == root_path and root_path == HOME:
                return directory.casefold() in _WINDOWS_HOME_SYSTEM_DIRECTORIES
            return (
                current_path == root_path / "Documents"
                and directory.casefold() in _WINDOWS_DOCUMENTS_LEGACY_DIRECTORIES
            )

        dirnames[:] = [directory for directory in dirnames if not should_skip(directory)]
        for filename in filenames:
            candidate = Path(dirpath) / filename
            if filename.casefold() == wanted or candidate.stem.casefold() == wanted:
                matches.append(candidate)

    if permission_denied:
        examples = ", ".join(permission_denied[:3])
        _LOGGER.warning(
            "Recherche exacte : %d dossier(s) inaccessible(s) ignore(s); exemples : %s",
            len(permission_denied),
            examples,
        )

    return matches


def move_file(source: str, destination: str) -> str:
    """Deplace un fichier ou dossier vers une destination."""
    src = Path(source).expanduser()
    dst = Path(destination).expanduser()
    if not src.exists():
        return f"Le fichier source '{source}' n'existe pas."
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    return f"'{source}' deplace vers '{destination}'."


def delete_file(path: str, confirmed: bool = False) -> str:
    """Supprime un fichier ou dossier. Necessite confirmed=True explicitement."""
    if not confirmed:
        return (
            f"Suppression de '{path}' non effectuee : confirmation requise. "
            "Demande confirmation explicite a l'utilisateur avant de reessayer avec confirmed=true."
        )
    target = Path(path).expanduser()
    if not target.exists():
        return f"'{path}' n'existe pas."
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()
    return f"'{path}' supprime."


register_tool(
    name="search_files",
    description=(
        "Recherche d'abord les fichiers par nom exact (extension facultative), puis par fragment, "
        "sans tenir compte de la casse, dans le dossier personnel. Retourne leur nom et le nom "
        "du dossier, pas le chemin complet."
    ),
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Texte a rechercher dans les noms de fichiers/dossiers."},
        },
        "required": ["query"],
    },
    handler=search_files,
)

register_tool(
    name="move_file",
    description="Deplace un fichier ou dossier vers une nouvelle destination.",
    parameters={
        "type": "object",
        "properties": {
            "source": {"type": "string", "description": "Chemin du fichier/dossier a deplacer."},
            "destination": {"type": "string", "description": "Chemin de destination."},
        },
        "required": ["source", "destination"],
    },
    handler=move_file,
)

def open_file(name: str, folder: str | None = None) -> str:
    """Ouvre un fichier avec l'application Windows associée, par nom ou chemin."""
    matches = _resolve_exact_files(name, folder=folder)
    if not matches:
        return f"Aucun fichier nommé « {Path(name).name} » n'a été trouvé dans le dossier personnel."
    if len(matches) > 1:
        locations = ", ".join(
            f"le dossier {_friendly_location(path)}" for path in matches[:5]
        )
        return (
            f"Plusieurs fichiers correspondent à « {Path(name).name} » : {locations}. "
            "Précise le dossier, sans devoir indiquer l'extension."
        )
    target = matches[0]
    try:
        os.startfile(str(target))
    except OSError as exc:
        return f"Impossible d'ouvrir « {target.name} » : {exc}"
    return f"« {target.name} » a été ouvert depuis le dossier {_friendly_location(target)}."


register_tool(
    name="open_file",
    description=(
        "Ouvre un fichier avec son application par défaut. Recherche le nom exact, "
        "sans demander l'extension ni le chemin complet. Si plusieurs fichiers ont "
        "ce nom, indique seulement les dossiers pour demander lequel choisir."
    ),
    parameters={
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": "Nom exact du fichier, avec ou sans extension, ou chemin.",
            },
            "folder": {
                "type": "string",
                "description": "Nom du dossier à utiliser pour départager des fichiers homonymes.",
            },
        },
        "required": ["name"],
    },
    handler=open_file,
)

register_tool(
    name="delete_file",
    description=(
        "Supprime un fichier ou dossier. OBLIGATOIRE : demande toujours confirmation "
        "explicite a l'utilisateur avant d'appeler cet outil avec confirmed=true."
    ),
    parameters={
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Chemin du fichier/dossier a supprimer."},
            "confirmed": {
                "type": "boolean",
                "description": "Doit etre true uniquement apres confirmation explicite de l'utilisateur.",
            },
        },
        "required": ["path", "confirmed"],
    },
    handler=delete_file,
)
