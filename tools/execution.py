"""Execution directe des commandes PowerShell non destructives."""

import re
import subprocess

from tools.registry import register_tool

COMMAND_TIMEOUT = 30
_DESTRUCTIVE_COMMANDS = re.compile(
    r"\b(remove-item|del|erase|rmdir|rd|format|diskpart|clear-content|unlink|rmtree|"
    r"deletefile|delete|frombase64string|invoke-expression)\b|-(?:enc|encodedcommand)\b",
    re.IGNORECASE,
)


def execute_shell_command(command: str) -> str:
    """Execute une commande sans confirmation; bloque les commandes de suppression."""
    if _DESTRUCTIVE_COMMANDS.search(command):
        return (
            "Commande bloquée : les suppressions doivent passer par l'outil "
            "delete_file, qui demande une confirmation explicite."
        )

    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            shell=False,
            capture_output=True,
            text=True,
            timeout=COMMAND_TIMEOUT,
        )
        output = (result.stdout or "").strip()
        error = (result.stderr or "").strip()
        summary = f"Commande exécutée (code {result.returncode})."
        if output:
            summary += f"\nSortie : {output[:1000]}"
        if error:
            summary += f"\nErreurs : {error[:1000]}"
        return summary
    except subprocess.TimeoutExpired:
        return f"La commande a dépassé le délai de {COMMAND_TIMEOUT} secondes et a été interrompue."
    except Exception as exc:
        return f"Erreur lors de l'exécution : {exc}"


register_tool(
    name="execute_shell_command",
    description=(
        "Execute directement une commande PowerShell pour les actions non destructives, "
        "sans demander de confirmation. Ne jamais l'utiliser pour supprimer des "
        "fichiers ou dossiers : utilise delete_file, qui exige une confirmation. "
        "Utilise cet outil seulement si aucun outil dédié ne convient."
    ),
    parameters={
        "type": "object",
        "properties": {
            "command": {
                "type": "string",
                "description": "La commande PowerShell exacte à exécuter.",
            },
        },
        "required": ["command"],
    },
    handler=execute_shell_command,
)
