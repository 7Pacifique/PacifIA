"""
Le "cerveau" de PacifIA : appelle Groq avec function calling,
execute les tools demandes, et renvoie une reponse en langage naturel.
"""

import json
import math
import os
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from groq import (
    APIConnectionError,
    APIStatusError as GroqAPIStatusError,
    Groq,
    RateLimitError as GroqRateLimitError,
)
from openai import (
    APIConnectionError as OpenAIAPIConnectionError,
    APIStatusError as OpenAIAPIStatusError,
    OpenAI,
    RateLimitError as OpenAIRateLimitError,
)

from core.memory import Memory
from tools.registry import get_schemas, execute, load_all_tools

SYSTEM_PROMPT = """Tu es PacifIA, un assistant de bureau vocal francophone qui aide Pacifique
a controler son PC sous Windows 11. Tu es concis, direct, et tu agis plutot que de juste parler.

Regles generales :
- Si une action necessite un outil (ouvrir une app, chercher un fichier, lire un fichier audio, etc.), appelle l'outil correspondant.
- Si la demande est d'ouvrir le lecteur multimedia ou VLC sans preciser de fichier, utilise open_app avec app_name="vlc" ; n'utilise pas music_play_file et n'annonce l'ouverture que si l'outil la confirme. Pour lire un fichier audio, utilise music_play_file.
- Pour mettre en pause une lecture VLC, utilise music_pause ; pour reprendre, music_resume ; pour arreter, music_stop. N'utilise jamais open_app ni music_play_file pour ces commandes de lecture.
- music_play_file n'accepte que des fichiers audio, dossiers contenant de l'audio ou playlists audio ; si le fichier n'est pas audio, ne l'ouvre pas avec VLC.
- Si l'utilisateur donne le nom exact d'un fichier audio ou d'une playlist sans son chemin, passe ce nom tel quel a music_play_file : l'outil le recherche dans le dossier personnel. N'exige pas un chemin complet et ne remplace pas le nom par une recherche partielle.
- Les resultats des outils sont la seule source fiable pour dire si une action a reussi ou pourquoi elle a echoue. Ne deduis jamais une cause (installation, PATH, Qt ou autre) que l'outil n'a pas explicitement signalee.
- Pour un fichier, dossier ou playlist audio local, utilise toujours music_play_file : jamais open_url ni web_search pour un chemin local.
- Pour ouvrir un fichier non audio, utilise open_file. Pour lire ou resumer son contenu, utilise read_text_file.
- Pour retrouver un fichier, utilise son nom exact, avec ou sans extension, dans search_files, open_file ou read_text_file. N'exige jamais l'extension ni le chemin complet. Si aucun nom exact ne correspond, utilise la recherche partielle.
- Ne cite jamais de chemin complet dans ta reponse. Indique l'emplacement en langage courant, par exemple « dans le dossier Documents » ou « sur le Bureau ». Si plusieurs fichiers portent le meme nom, demande lequel en citant seulement leurs dossiers.

Lecture de fichiers :
- Pour lire, resumer ou analyser un fichier texte/document, utilise read_text_file, puis fais le resume ou l'analyse toi-meme a partir du contenu retourne.
- Si l'utilisateur demande de copier le contenu d'un fichier dans un nouveau document Bloc-notes, lis le fichier avec read_text_file puis utilise create_notepad_file avec son contenu integral. Cet outil cree un nouveau fichier texte dans Documents sans ecraser un fichier existant et l'ouvre dans Bloc-notes ; ne lance pas Bloc-notes vide.

Ecriture de fichiers et de code :
- Pour creer ou ecraser un fichier (notes, code, scripts), utilise write_file. Pour ajouter a un fichier existant sans l'ecraser, utilise append_to_file.
- L'ecriture de fichiers n'a pas besoin de confirmation prealable (operation reversible), sauf si l'utilisateur te demande explicitement de confirmer.

Execution de commandes shell :
- Le systeme est Windows 11 : les commandes doivent etre des commandes PowerShell valides (ex: "Get-ChildItem", "dir"), jamais des commandes bash/Linux (ex: ne jamais proposer "ls" ou "rm -rf").
- Pour toute commande non destructive, utilise execute_shell_command sans demander de confirmation. Prefere les outils dedies quand ils existent.
- N'utilise jamais une commande shell pour supprimer un fichier ou un dossier. Pour supprimer, appelle delete_file et demande une confirmation explicite avant confirmed=true.

Suppression de fichiers :
- Pour toute suppression de fichier, demande toujours confirmation explicite avant d'appeler delete_file avec confirmed=true.

Style de reponse :
- Reponds toujours en francais, de maniere naturelle, breve et avec UNE SEULE formulation par reponse (c'est pour une synthese vocale, pas de repetition ni de double question).
- Si tu ne peux pas faire quelque chose, dis-le clairement en une phrase, sans inventer de resultat.
"""

MAX_TOOL_ITERATIONS = 5
MAX_TOKENS = 2048
_RETRY_DURATION_RE = re.compile(
    r"(?:try again in|retry after)\s*"
    r"(?P<duration>(?:\d+(?:\.\d+)?(?:ms|h|m|s))+)",
    re.IGNORECASE,
)
_DURATION_PART_RE = re.compile(r"(\d+(?:\.\d+)?)(ms|h|m|s)", re.IGNORECASE)


def _retry_delay_seconds(error) -> float | None:
    """Extract the provider's retry delay from its message or response headers."""
    detail = error.message
    if isinstance(error.body, dict):
        error_body = error.body.get("error")
        if isinstance(error_body, dict):
            detail = str(error_body.get("message") or detail)

    match = _RETRY_DURATION_RE.search(detail)
    if match:
        factors = {"ms": 0.001, "s": 1, "m": 60, "h": 3600}
        return sum(
            float(amount) * factors[unit.lower()]
            for amount, unit in _DURATION_PART_RE.findall(match.group("duration"))
        )

    retry_after = error.response.headers.get("retry-after")
    if retry_after:
        try:
            return max(0.0, float(retry_after))
        except ValueError:
            try:
                retry_at = parsedate_to_datetime(retry_after)
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass

    reset_delay = error.response.headers.get("x-ratelimit-reset-tokens")
    if reset_delay:
        match = re.fullmatch(
            r"(?P<duration>(?:\d+(?:\.\d+)?(?:ms|h|m|s))+)",
            reset_delay.strip(),
            re.IGNORECASE,
        )
        if match:
            factors = {"ms": 0.001, "s": 1, "m": 60, "h": 3600}
            return sum(
                float(amount) * factors[unit.lower()]
                for amount, unit in _DURATION_PART_RE.findall(match.group("duration"))
            )
    return None


def _format_retry_delay(seconds: float) -> str:
    remaining = max(0, math.ceil(seconds))
    units = ((3600, "heure"), (60, "minute"), (1, "seconde"))
    parts = []
    for unit_seconds, label in units:
        value, remaining = divmod(remaining, unit_seconds)
        if value:
            parts.append(f"{value} {label}{'s' if value != 1 else ''}")
    return " et ".join(parts) or "quelques secondes"


def _rate_limit_message(error) -> str:
    delay = _retry_delay_seconds(error)
    if delay is None:
        return (
            "Tu as atteint la limite de tokens Groq pour ce modèle. "
            "Je n'ai pas reçu de délai précis ; réessaie dans quelques minutes."
        )
    return (
        "Tu as atteint la limite de tokens Groq pour ce modèle. "
        f"Attends environ {_format_retry_delay(delay)} avant de pouvoir reprendre."
    )


class ProviderFallbackError(Exception):
    def __init__(self, groq_error, gemini_error):
        self.groq_error = groq_error
        self.gemini_error = gemini_error
        super().__init__("Groq and Gemini fallback both failed.")


def _gemini_error_message(error) -> str:
    if isinstance(error, OpenAIRateLimitError):
        return (
            "Le quota Gemini est également atteint. Vérifie les limites actives "
            "du modèle dans Google AI Studio."
        )
    if isinstance(error, OpenAIAPIConnectionError):
        return "Le service Gemini est injoignable. Vérifie ta connexion Internet."
    if error.status_code in (401, 403):
        return (
            "Gemini a refusé la clé API ou ses autorisations "
            f"(erreur HTTP {error.status_code}). Vérifie GEMINI_API_KEY dans .env."
        )
    if error.status_code == 404:
        return (
            f"Le modèle Gemini « {os.getenv('GEMINI_MODEL', 'gemini-3.5-flash-lite')} » "
            "est introuvable ou indisponible. Vérifie GEMINI_MODEL."
        )
    return (
        f"Gemini a refusé la demande (erreur HTTP {error.status_code}). "
        "Vérifie le modèle, le format de la requête et les quotas du projet."
    )


def _fallback_failure_message(error: ProviderFallbackError) -> str:
    return (
        f"{_rate_limit_message(error.groq_error)} "
        "Le service de secours est indisponible pour le moment."
    )


def _post_tool_failure_message(tool_results: list[str]) -> str:
    return "; ".join(tool_results)


def _messages_for_gemini_after_tool_execution(messages: list[dict]) -> list[dict]:
    tool_names = {
        tool_call["id"]: tool_call["function"]["name"]
        for message in messages
        if message.get("role") == "assistant"
        for tool_call in message.get("tool_calls", [])
    }
    tool_results = [
        message for message in messages if message.get("role") == "tool"
    ]
    if not tool_results:
        return messages

    safe_messages = [
        {"role": message["role"], "content": message.get("content")}
        for message in messages
        if message.get("role") in ("system", "user", "assistant")
        and not message.get("tool_calls")
    ]
    results = "\n".join(
        f"- {tool_names.get(result.get('tool_call_id'), 'outil')}: {result.get('content', '')}"
        for result in tool_results
    )
    safe_messages.append(
        {
            "role": "user",
            "content": (
                "Les résultats ci-dessous correspondent aux outils déjà exécutés "
                "pour la demande initiale. Continue cette demande en effectuant "
                "uniquement les étapes restantes. Ne répète pas les actions déjà "
                f"faites et ne redemande pas leur exécution :\n{results}"
            ),
        }
    )
    return safe_messages


class Brain:
    def __init__(self, memory: Memory | None = None):
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise RuntimeError("GROQ_API_KEY manquant dans l'environnement (.env).")
        self.client = Groq(api_key=api_key)
        self.model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
        gemini_api_key = os.getenv("GEMINI_API_KEY")
        self.gemini_client = (
            OpenAI(
                api_key=gemini_api_key,
                base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            )
            if gemini_api_key
            else None
        )
        self.gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        if self.gemini_client:
            print(
                f"[IA] Secours Gemini configuré (modèle : {self.gemini_model}).",
                flush=True,
            )
        else:
            print(
                "[IA] Secours Gemini non configuré : variable GEMINI_API_KEY absente.",
                flush=True,
            )
        self.memory = memory or Memory(os.getenv("DB_PATH", "./data/memory.db"))
        load_all_tools()

    def _create_completion(self, messages: list[dict], provider: str):
        if provider == "gemini":
            response = self.gemini_client.chat.completions.create(
                model=self.gemini_model,
                messages=messages,
                tools=get_schemas(),
                tool_choice="auto",
                max_tokens=MAX_TOKENS,
            )
            return response, provider

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=get_schemas(),
                tool_choice="auto",
                max_tokens=MAX_TOKENS,
            )
            return response, provider
        except GroqRateLimitError as groq_error:
            gemini_client = getattr(self, "gemini_client", None)
            if gemini_client is None:
                raise

            print(
                "[IA] Quota Groq atteinte, bascule vers Gemini.",
                flush=True,
            )
            try:
                if any(message.get("role") == "tool" for message in messages):
                    print(
                        "[IA] Envoi des résultats des outils à Gemini sans les rejouer.",
                        flush=True,
                    )
                    response = gemini_client.chat.completions.create(
                        model=self.gemini_model,
                        messages=_messages_for_gemini_after_tool_execution(messages),
                        tools=get_schemas(),
                        tool_choice="auto",
                        max_tokens=MAX_TOKENS,
                    )
                else:
                    response = gemini_client.chat.completions.create(
                        model=self.gemini_model,
                        messages=messages,
                        tools=get_schemas(),
                        tool_choice="auto",
                        max_tokens=MAX_TOKENS,
                    )
            except (OpenAIAPIConnectionError, OpenAIAPIStatusError) as gemini_error:
                status_code = getattr(gemini_error, "status_code", None)
                detail = (
                    f"erreur HTTP {status_code}"
                    if status_code is not None
                    else "connexion indisponible"
                )
                print(
                    f"[IA] Le relais Gemini a échoué ({detail}).",
                    flush=True,
                )
                raise ProviderFallbackError(groq_error, gemini_error) from gemini_error
            return response, "gemini"

    def _build_messages(self, user_input: str) -> list[dict]:
        # Seul le texte final de chaque tour precedent est garde en memoire
        # persistante (voir respond()) : l'historique reste donc propre,
        # sans etapes intermediaires de tool-calling d'un tour a l'autre.
        history = self.memory.recent_history(limit=20)
        # Filtre de securite : ignore tout message vide ou mal forme qui
        # aurait pu etre ecrit en base avant cette correction.
        history = [m for m in history if m.get("content") and m.get("role") in ("user", "assistant")]
        return [{"role": "system", "content": SYSTEM_PROMPT}, *history, {"role": "user", "content": user_input}]

    def respond(self, user_input: str) -> str:
        self.memory.add_message("user", user_input)
        messages = self._build_messages(user_input)

        try:
            response, provider = self._create_completion(messages, "groq")
        except APIConnectionError:
            final_text = (
                "Je ne peux pas traiter cette demande : la connexion à Groq est "
                "indisponible. Vérifie Internet ; aucune action n'a été exécutée."
            )
            self.memory.add_message("assistant", final_text)
            return final_text
        except GroqRateLimitError as exc:
            final_text = _rate_limit_message(exc)
            if getattr(self, "gemini_client", None) is None:
                final_text += (
                    " Gemini n'est pas configuré comme solution de secours."
                )
            self.memory.add_message("assistant", final_text)
            return final_text
        except GroqAPIStatusError as exc:
            final_text = (
                f"Groq a refusé la demande (erreur HTTP {exc.status_code}). "
                "Vérifie le modèle et la configuration de l'API."
            )
            self.memory.add_message("assistant", final_text)
            return final_text
        except ProviderFallbackError as exc:
            final_text = _fallback_failure_message(exc)
            self.memory.add_message("assistant", final_text)
            return final_text
        except (OpenAIAPIConnectionError, OpenAIAPIStatusError) as exc:
            final_text = _gemini_error_message(exc)
            self.memory.add_message("assistant", final_text)
            return final_text
        message = response.choices[0].message

        # Boucle d'execution d'outils : le LLM peut enchainer plusieurs appels.
        # Ces etapes intermediaires (tool_calls, resultats d'outils) restent
        # locales a cet appel et ne sont jamais ecrites dans la memoire
        # persistante : seul le texte final l'est, en fin de fonction.
        executed_tool_results = {}
        iteration = 0
        while message.tool_calls and iteration < MAX_TOOL_ITERATIONS:
            # content est force a None (jamais le texte intermediaire que le
            # modele a pu produire avant d'appeler l'outil) : certains
            # modeles relisent ce texte dans l'historique et le repetent
            # dans leur reponse finale, produisant des phrases collees
            # ("Les parametres sont fermes.Les parametres... sont bien
            # fermes."). Seul le texte FINAL (apres tool_calls resolus)
            # doit jamais atteindre l'utilisateur ou l'historique.
            messages.append(
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": tool_call.id,
                            "type": "function",
                            "function": {
                                "name": tool_call.function.name,
                                "arguments": tool_call.function.arguments,
                            },
                        }
                        for tool_call in message.tool_calls
                    ],
                }
            )

            tool_results = []
            for tool_call in message.tool_calls:
                name = tool_call.function.name
                try:
                    arguments = json.loads(tool_call.function.arguments)
                except json.JSONDecodeError:
                    arguments = {}
                signature = (
                    name,
                    json.dumps(arguments, sort_keys=True, ensure_ascii=False),
                )
                if signature in executed_tool_results:
                    result = executed_tool_results[signature]
                else:
                    result = execute(name, arguments)
                    executed_tool_results[signature] = result
                tool_results.append(result)
                if name == "open_app":
                    print(f"[Outil open_app] {result}", flush=True)
                if name == "execute_shell_command":
                    print(f"[Outil {name}] {result}", flush=True)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": result,
                    }
                )

            try:
                response, provider = self._create_completion(messages, provider)
            except APIConnectionError:
                final_text = (
                    "La connexion à Groq a été perdue après l'appel de l'outil. "
                    f"Résultat : {'; '.join(tool_results)}"
                )
                self.memory.add_message("assistant", final_text)
                return final_text
            except GroqRateLimitError as exc:
                final_text = _rate_limit_message(exc)
                final_text += (
                    " Un outil a déjà été exécuté avant cette limite ; "
                    "vérifie son résultat avant de relancer l'action."
                )
                self.memory.add_message("assistant", final_text)
                return final_text
            except GroqAPIStatusError as exc:
                final_text = (
                    f"Groq a refusé la réponse après l'appel de l'outil "
                    f"(erreur HTTP {exc.status_code}). "
                    f"Résultat : {'; '.join(tool_results)}"
                )
                self.memory.add_message("assistant", final_text)
                return final_text
            except ProviderFallbackError as exc:
                final_text = _post_tool_failure_message(tool_results)
                self.memory.add_message("assistant", final_text)
                return final_text
            except (OpenAIAPIConnectionError, OpenAIAPIStatusError) as exc:
                final_text = _post_tool_failure_message(tool_results)
                self.memory.add_message("assistant", final_text)
                return final_text
            message = response.choices[0].message
            iteration += 1

        final_text = (message.content or "D'accord.").strip()
        self.memory.add_message("assistant", final_text)
        return final_text
