"""
Lecture de fichiers texte/documents pour que PacifIA les resume ou les
analyse a voix haute.

Contrairement aux autres outils (qui retournent un resultat court), ici
on retourne le CONTENU du fichier : c'est le LLM (brain.py), pas cet
outil, qui produit le resume ou l'analyse a partir de ce contenu -- cet
outil se contente de lire et de tronquer si necessaire pour rester dans
une taille raisonnable pour le modele.
"""

from pathlib import Path

from tools.files import _friendly_location, _resolve_exact_files
from tools.registry import register_tool

MAX_CHARS = 8000  # evite de saturer le contexte envoye au LLM
TEXT_EXTENSIONS = {
    ".txt", ".md", ".csv", ".json", ".yaml", ".yml", ".py", ".js", ".html",
    ".css", ".sh", ".conf", ".cfg", ".ini", ".log",
}


def _read_docx(path: Path) -> str:
    from docx import Document
    from docx.opc.exceptions import PackageNotFoundError

    try:
        document = Document(str(path))
    except PackageNotFoundError as exc:
        raise ValueError("le document Word est invalide ou endommagé") from exc

    sections = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                sections.append(" | ".join(cells))
    return "\n".join(sections)


def read_text_file(path: str, folder: str | None = None) -> str:
    """
    Lit un fichier texte et retourne son contenu (tronque si trop long).
    Pour les formats non geres ici (pdf, docx...), retourne un message
    l'indiquant plutot que d'echouer silencieusement.
    """
    matches = _resolve_exact_files(path, folder=folder)
    if not matches:
        return f"Aucun fichier nommé « {Path(path).name} » n'a été trouvé dans le dossier personnel."
    if len(matches) > 1:
        locations = ", ".join(
            f"le dossier {_friendly_location(match)}" for match in matches[:5]
        )
        return (
            f"Plusieurs fichiers correspondent à « {Path(path).name} » : {locations}. "
            "Précise le dossier, sans devoir indiquer l'extension."
        )
    target = matches[0]
    if target.is_dir():
        return f"« {target.name} » est un dossier, pas un fichier."

    suffix = target.suffix.lower()
    if suffix == ".docx":
        try:
            content = _read_docx(target)
        except (OSError, ValueError) as exc:
            return f"Impossible de lire le document Word « {target.name} » : {exc}"
    elif suffix not in TEXT_EXTENSIONS and suffix:
        return (
            f"Le format {suffix} de « {target.name} » n'est pas pris en charge."
        )
    else:
        try:
            raw_content = target.read_bytes()
        except OSError as exc:
            return f"Impossible de lire « {target.name} » : {exc}"
        try:
            content = raw_content.decode("utf-8-sig")
        except UnicodeDecodeError:
            content = raw_content.decode("cp1252")

    if len(content) > MAX_CHARS:
        content = content[:MAX_CHARS] + f"\n\n[... tronque, fichier de {len(content)} caracteres au total]"

    return f"Contenu de « {target.name} » (dans le dossier {_friendly_location(target)}) :\n\n{content}"


register_tool(
    name="read_text_file",
    description=(
        "Lit le contenu d'un fichier texte ou Word .docx (code, notes, logs, configuration, etc.) "
        "pour permettre de le resumer, l'analyser ou en discuter. Retourne le contenu "
        "brut (tronque si tres long) : c'est a toi d'en faire un resume ou une analyse "
        "en reponse, pas a cet outil. Recherche le nom exact avec ou sans extension, "
        "sans exiger le chemin complet. PDF n'est pas encore pris en charge."
    ),
    parameters={
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description":                 "Nom exact du fichier, avec ou sans extension, ou chemin s'il est déjà connu.",
            },
            "folder": {
                "type": "string",
                "description": "Nom du dossier à utiliser pour départager des fichiers homonymes.",
            },
        },
        "required": ["path"],
    },
    handler=read_text_file,
)
