import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from groq import BadRequestError, RateLimitError
from openai import (
    APIStatusError as OpenAIAPIStatusError,
    RateLimitError as OpenAIRateLimitError,
)

import core.brain as brain_module
from tools.registry import get_schemas, load_all_tools


class MemoryStub:
    def __init__(self):
        self.messages = []

    def add_message(self, role, content):
        self.messages.append((role, content))

    def recent_history(self, limit):
        return []


class ToolCallValidationTests(unittest.TestCase):
    def test_search_files_schema_omits_optional_root(self):
        load_all_tools()
        search_schema = next(
            schema["function"]
            for schema in get_schemas()
            if schema["function"]["name"] == "search_files"
        )

        self.assertEqual(
            set(search_schema["parameters"]["properties"]),
            {"query"},
        )

    def test_groq_bad_request_does_not_crash_brain(self):
        brain = brain_module.Brain.__new__(brain_module.Brain)
        brain.model = "test-model"
        brain.memory = MemoryStub()
        request = httpx.Request(
            "POST",
            "https://api.groq.com",
        )
        error = BadRequestError(
            "tool call validation failed",
            response=httpx.Response(400, request=request),
            body={"error": {"message": "root was null"}},
        )
        create = Mock(side_effect=error)
        brain.client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=create))
        )

        with patch.object(brain_module, "get_schemas", return_value=[]):
            result = brain.respond("oui je souhaite lire à chacun")

        self.assertIn("Groq a refusé la demande", result)
        self.assertEqual(brain.memory.messages[-1], ("assistant", result))
        create.assert_called_once()

    def test_rate_limit_returns_provider_wait_time_without_crashing(self):
        brain = brain_module.Brain.__new__(brain_module.Brain)
        brain.model = "test-model"
        brain.memory = MemoryStub()
        request = httpx.Request("POST", "https://api.groq.com")
        error = RateLimitError(
            "quota exceeded",
            response=httpx.Response(
                429,
                request=request,
                headers={"retry-after": "60"},
            ),
            body={
                "error": {
                    "message": "Please try again in 17m26.736s."
                }
            },
        )
        create = Mock(side_effect=error)
        brain.client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=create))
        )

        with patch.object(brain_module, "get_schemas", return_value=[]):
            result = brain.respond("Bonjour")

        self.assertIn("17 minutes et 27 secondes", result)
        self.assertEqual(brain.memory.messages[-1], ("assistant", result))
        create.assert_called_once()

    def test_rate_limit_after_tool_reports_tool_was_already_run(self):
        brain = brain_module.Brain.__new__(brain_module.Brain)
        brain.model = "test-model"
        brain.memory = MemoryStub()
        tool_call = SimpleNamespace(
            id="call-1",
            function=SimpleNamespace(name="test_tool", arguments="{}"),
        )
        tool_response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(tool_calls=[tool_call], content=None)
                )
            ]
        )
        request = httpx.Request("POST", "https://api.groq.com")
        rate_limit = RateLimitError(
            "quota exceeded",
            response=httpx.Response(429, request=request),
            body={"error": {"message": "Please try again in 30s."}},
        )
        create = Mock(side_effect=[tool_response, rate_limit])
        brain.client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=create))
        )

        with patch.object(brain_module, "get_schemas", return_value=[]), patch.object(
            brain_module, "execute", return_value="outil exécuté"
        ) as execute:
            result = brain.respond("Fais cette action")

        self.assertIn("Attends environ 30 secondes", result)
        self.assertIn("Un outil a déjà été exécuté", result)
        self.assertEqual(brain.memory.messages[-1], ("assistant", result))
        execute.assert_called_once_with("test_tool", {})
        self.assertEqual(create.call_count, 2)

    def test_groq_rate_limit_falls_back_to_gemini(self):
        brain = brain_module.Brain.__new__(brain_module.Brain)
        brain.model = "groq-test-model"
        brain.gemini_model = "gemini-test-model"
        brain.memory = MemoryStub()
        groq_request = httpx.Request("POST", "https://api.groq.com")
        groq_error = RateLimitError(
            "quota exceeded",
            response=httpx.Response(429, request=groq_request),
            body={"error": {"message": "Please try again in 1m."}},
        )
        groq_create = Mock(side_effect=groq_error)
        gemini_response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(tool_calls=None, content="Réponse de secours.")
                )
            ]
        )
        gemini_create = Mock(return_value=gemini_response)
        brain.client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=groq_create))
        )
        brain.gemini_client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=gemini_create))
        )

        with patch.object(brain_module, "get_schemas", return_value=[]):
            result = brain.respond("Bonjour")

        self.assertEqual(result, "Réponse de secours.")
        groq_create.assert_called_once()
        gemini_create.assert_called_once()
        self.assertEqual(gemini_create.call_args.kwargs["model"], "gemini-test-model")
        self.assertIn("tools", gemini_create.call_args.kwargs)
        self.assertEqual(brain.memory.messages[-1], ("assistant", result))

    def test_fallback_after_tool_does_not_execute_tool_twice(self):
        brain = brain_module.Brain.__new__(brain_module.Brain)
        brain.model = "groq-test-model"
        brain.gemini_model = "gemini-test-model"
        brain.memory = MemoryStub()
        tool_call = SimpleNamespace(
            id="call-1",
            function=SimpleNamespace(name="test_tool", arguments='{"value":"ok"}'),
        )
        tool_response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(tool_calls=[tool_call], content=None)
                )
            ]
        )
        groq_request = httpx.Request("POST", "https://api.groq.com")
        groq_error = RateLimitError(
            "quota exceeded",
            response=httpx.Response(429, request=groq_request),
            body={"error": {"message": "Please try again in 1m."}},
        )
        groq_create = Mock(side_effect=[tool_response, groq_error])
        gemini_request = httpx.Request(
            "POST",
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        )
        gemini_error = OpenAIAPIStatusError(
            "bad request",
            response=httpx.Response(400, request=gemini_request),
            body={"error": {"message": "invalid request"}},
        )
        gemini_create = Mock(side_effect=gemini_error)
        brain.client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=groq_create))
        )
        brain.gemini_client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=gemini_create))
        )

        with patch.object(brain_module, "get_schemas", return_value=[]), patch.object(
            brain_module, "execute", return_value="outil exécuté"
        ) as execute:
            result = brain.respond("Fais cette action")

        self.assertEqual(result, "outil exécuté")
        self.assertNotIn("Je n'ai pas pu", result)
        execute.assert_called_once_with("test_tool", {"value": "ok"})
        self.assertEqual(groq_create.call_count, 2)
        gemini_create.assert_called_once()
        fallback_messages = gemini_create.call_args.kwargs["messages"]
        self.assertFalse(any(message["role"] == "tool" for message in fallback_messages))
        self.assertFalse(any(message.get("tool_calls") for message in fallback_messages))
        self.assertEqual(fallback_messages[-1]["role"], "user")
        self.assertIn("test_tool: outil exécuté", fallback_messages[-1]["content"])
        self.assertIn("tools", gemini_create.call_args.kwargs)
        self.assertEqual(execute.call_count, 1)

    def test_gemini_continues_remaining_file_actions_after_groq_limit(self):
        brain = brain_module.Brain.__new__(brain_module.Brain)
        brain.model = "groq-test-model"
        brain.gemini_model = "gemini-test-model"
        brain.memory = MemoryStub()

        def make_tool_call(call_id, name, arguments):
            return SimpleNamespace(
                id=call_id,
                function=SimpleNamespace(name=name, arguments=arguments),
            )

        groq_read = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        tool_calls=[
                            make_tool_call(
                                "read-1",
                                "read_text_file",
                                '{"path":"Pacifique.txt"}',
                            )
                        ],
                        content=None,
                    )
                )
            ]
        )
        gemini_duplicate_read = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        tool_calls=[
                            make_tool_call(
                                "read-2",
                                "read_text_file",
                                '{"path": "Pacifique.txt"}',
                            )
                        ],
                        content=None,
                    )
                )
            ]
        )
        copied_content = "Texte avec des accents : intelligence artificielle."
        gemini_create_file = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        tool_calls=[
                            make_tool_call(
                                "create-1",
                                "create_notepad_file",
                                '{"name":"Copie de Pacifique","content":'
                                + json.dumps(copied_content, ensure_ascii=False)
                                + "}",
                            )
                        ],
                        content=None,
                    )
                )
            ]
        )
        gemini_final = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        tool_calls=None,
                        content="Le document est prêt.",
                    )
                )
            ]
        )
        groq_request = httpx.Request("POST", "https://api.groq.com")
        groq_limit = RateLimitError(
            "quota exceeded",
            response=httpx.Response(429, request=groq_request),
            body={"error": {"message": "Please try again in 1m."}},
        )
        groq_create = Mock(side_effect=[groq_read, groq_limit])
        gemini_create = Mock(
            side_effect=[gemini_duplicate_read, gemini_create_file, gemini_final]
        )
        brain.client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=groq_create))
        )
        brain.gemini_client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=gemini_create))
        )
        schemas = [
            {"type": "function", "function": {"name": "read_text_file"}},
            {"type": "function", "function": {"name": "create_notepad_file"}},
        ]

        with patch.object(brain_module, "get_schemas", return_value=schemas), patch.object(
            brain_module,
            "execute",
            side_effect=["Contenu de Pacifique.txt : " + copied_content, "fichier créé"],
        ) as execute:
            result = brain.respond(
                "Copie le contenu de Pacifique.txt dans un nouveau fichier Bloc-notes."
            )

        self.assertEqual(result, "Le document est prêt.")
        self.assertEqual(execute.call_count, 2)
        execute.assert_any_call("read_text_file", {"path": "Pacifique.txt"})
        execute.assert_any_call(
            "create_notepad_file",
            {"name": "Copie de Pacifique", "content": copied_content},
        )
        first_gemini_call = gemini_create.call_args_list[0].kwargs
        self.assertIn("tools", first_gemini_call)
        self.assertFalse(any(
            message["role"] == "tool"
            for message in first_gemini_call["messages"]
        ))
        self.assertFalse(any(
            message.get("tool_calls")
            for message in first_gemini_call["messages"]
        ))

    def test_fallback_quota_failure_reports_both_providers_without_crashing(self):
        brain = brain_module.Brain.__new__(brain_module.Brain)
        brain.model = "groq-test-model"
        brain.gemini_model = "gemini-test-model"
        brain.memory = MemoryStub()
        groq_request = httpx.Request("POST", "https://api.groq.com")
        groq_error = RateLimitError(
            "quota exceeded",
            response=httpx.Response(429, request=groq_request),
            body={"error": {"message": "Please try again in 1m."}},
        )
        gemini_request = httpx.Request(
            "POST",
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        )
        gemini_error = OpenAIRateLimitError(
            "quota exceeded",
            response=httpx.Response(429, request=gemini_request),
            body={"error": {"message": "Gemini quota exceeded"}},
        )
        brain.client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=Mock(side_effect=groq_error))
            )
        )
        brain.gemini_client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=Mock(side_effect=gemini_error))
            )
        )

        with patch.object(brain_module, "get_schemas", return_value=[]):
            result = brain.respond("Bonjour")

        self.assertIn("Attends environ 1 minute", result)
        self.assertIn("service de secours est indisponible", result)
        self.assertNotIn("Gemini a refusé", result)
        self.assertEqual(brain.memory.messages[-1], ("assistant", result))

    def test_brain_configures_gemini_only_when_key_is_present(self):
        with patch.dict(
            "os.environ",
            {
                "GROQ_API_KEY": "groq-test-key",
                "GEMINI_API_KEY": "gemini-test-key",
            },
            clear=True,
        ), patch.object(brain_module, "Groq") as groq_client, patch.object(
            brain_module, "OpenAI"
        ) as openai_client, patch.object(brain_module, "load_all_tools"):
            brain = brain_module.Brain(memory=MemoryStub())

        groq_client.assert_called_once_with(api_key="groq-test-key")
        openai_client.assert_called_once_with(
            api_key="gemini-test-key",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        )
        self.assertEqual(brain.gemini_model, "gemini-3.5-flash-lite")


if __name__ == "__main__":
    unittest.main()
