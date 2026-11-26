"""
Notifications systeme natives sous Windows 11 (toasts), via win10toast.
Remplace dbus/notify2 (Linux uniquement).

Prerequis systeme : pip install win10toast
"""

from tools.registry import register_tool

try:
    from win10toast import ToastNotifier

    _toaster = ToastNotifier()
    _AVAILABLE = True
except Exception:
    _AVAILABLE = False


def send_notification(title: str, message: str) -> str:
    """Affiche une notification systeme (toast Windows)."""
    if not _AVAILABLE:
        return "Notifications indisponibles (win10toast non initialise)."
    try:
        # threaded=True : evite que l'appel bloque le thread appelant
        # pendant toute la duree d'affichage du toast.
        _toaster.show_toast(title, message, duration=5, threaded=True)
        return f"Notification envoyee : {title}"
    except Exception as exc:
        return f"Erreur lors de l'envoi de la notification : {exc}"


register_tool(
    name="send_notification",
    description="Affiche une notification systeme sur le bureau avec un titre et un message.",
    parameters={
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Titre de la notification."},
            "message": {"type": "string", "description": "Contenu du message."},
        },
        "required": ["title", "message"],
    },
    handler=send_notification,
)
