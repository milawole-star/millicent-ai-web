import os
import unittest
import base64
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from main import (
    ChatMessage,
    ConversationEngine,
    ConversationRequest,
    LocalFallbackAdapter,
    MILLICENT_PERSONA,
    MillicentAgent,
    OpenAIConfiguration,
    OpenAIConversationAdapter,
    VisualInput,
    run,
)


class RecordingAdapter:
    def __init__(self):
        self.requests = []
        self.personas = []

    def respond(self, request: ConversationRequest, persona: str) -> str:
        self.requests.append(request)
        self.personas.append(persona)
        return f"Local test response: {request.prompt}"


class FakeOpenAIResponses:
    def __init__(self, output_text="Mocked OpenAI response.", error=None):
        self.output_text = output_text
        self.error = error
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(output_text=self.output_text)


class FakeOpenAIClient:
    def __init__(self, output_text="Mocked OpenAI response.", error=None):
        self.responses = FakeOpenAIResponses(output_text, error)


def make_local_agent():
    engine = ConversationEngine(adapter=LocalFallbackAdapter())
    return MillicentAgent(conversation_engine=engine)


class MillicentAgentTests(unittest.TestCase):
    def test_status_contract_and_session_scope(self):
        agent = make_local_agent()
        self.assertEqual(
            agent.status(),
            {"platform": "Millicent Ai", "status": "ready"},
        )
        self.assertIn("in-memory text history", agent.session_scope())
        self.assertIn("not kept in local history", agent.session_scope())

        agent.close_session()
        self.assertEqual(
            agent.session_scope(),
            "The session is closed; no local history is active.",
        )

    def test_persona_covers_requested_style_vision_and_boundaries(self):
        for phrase in (
            "short",
            "camera frames",
            "clothing",
            "accessories",
            "furniture",
            "without defensiveness",
            "closing the session clears it",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, MILLICENT_PERSONA.lower())

    def test_local_fallback_handles_text_and_does_not_claim_to_see_images(self):
        agent = make_local_agent()
        self.assertEqual(
            agent.handle_message("Hi there"),
            "Got it — Hi there",
        )
        response = agent.handle_message(
            "What is this?", [VisualInput(data=b"image", source="camera_frame")]
        )
        self.assertIn("can’t analyze images", response)
        self.assertIn("won’t guess", response)
        self.assertEqual(agent.history(), ["Hi there", "What is this?"])

    def test_adapter_receives_persona_history_and_current_visuals(self):
        adapter = RecordingAdapter()
        engine = ConversationEngine(adapter=adapter)
        agent = MillicentAgent(conversation_engine=engine)
        frame = VisualInput(
            data=b"frame-bytes",
            mime_type="image/png",
            source="camera_frame",
            captured_at="2026-12-04T12:00:00Z",
        )

        agent.handle_message("First turn")
        response = agent.handle_message("Describe this frame.", [frame])

        self.assertEqual(response, "Local test response: Describe this frame.")
        second_request = adapter.requests[1]
        self.assertEqual(
            second_request.history,
            (
                ChatMessage(role="user", content="First turn"),
                ChatMessage(role="assistant", content="Local test response: First turn"),
            ),
        )
        self.assertEqual(second_request.visual_inputs, (frame,))
        self.assertEqual(adapter.personas[1], MILLICENT_PERSONA)
        self.assertEqual(agent.history(), ["First turn", "Describe this frame."])

    def test_session_close_clears_history_and_requires_restart(self):
        agent = make_local_agent()
        agent.handle_message("Remember this only for now.")

        self.assertEqual(
            agent.close_session(),
            "Millicent Ai session closed. Local history cleared.",
        )
        self.assertFalse(agent.session_active)
        self.assertEqual(agent.history(), [])
        self.assertEqual(
            agent.handle_message("After close"),
            "This session has ended. Start a new session to continue.",
        )

        agent.start_session()
        self.assertTrue(agent.session_active)
        self.assertEqual(agent.history(), [])
        self.assertEqual(agent.handle_message("New session"), "Got it — New session")

    def test_reset_clears_turns_but_keeps_session_active(self):
        agent = make_local_agent()
        agent.handle_message("Clear this.")

        self.assertEqual(agent.reset(), "Millicent Ai session reset. ")
        self.assertTrue(agent.session_active)
        self.assertEqual(agent.history(), [])
        self.assertEqual(agent.turn_history(), [])

    def test_missing_key_uses_clear_local_fallback(self):
        with patch.dict(os.environ, {}, clear=True):
            agent = MillicentAgent()
            text_result = agent.handle_message("still local")
            image_result = agent.handle_message(
                "What is in this frame?",
                [VisualInput(data=b"frame", source="camera_frame")],
            )

        self.assertIn("OPENAI_API_KEY is missing", text_result)
        self.assertIn("local fallback", text_result.lower())
        self.assertIn("can’t analyze images", image_result)

    def test_openai_adapter_sends_text_image_persona_and_stateless_request(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "dummy-test-value"}, clear=True):
            client = FakeOpenAIClient("A blue jacket and a silver watch.")
            engine = ConversationEngine(
                openai_config=OpenAIConfiguration(),
                openai_client=client,
            )
            agent = MillicentAgent(conversation_engine=engine)
            image_bytes = b"temporary-frame-data"
            frame = VisualInput(
                data=image_bytes,
                mime_type="image/png",
                source="camera_frame",
                captured_at="2026-12-04T12:00:00Z",
            )
            result = agent.handle_message("Describe this briefly.", [frame])

        self.assertEqual(result, "A blue jacket and a silver watch.")
        self.assertEqual(agent.history(), ["Describe this briefly."])
        self.assertTrue(all(isinstance(item, ChatMessage) for item in agent.turn_history()))
        request = client.responses.calls[0]
        self.assertEqual(request["instructions"], MILLICENT_PERSONA)
        self.assertEqual(request["model"], OpenAIConfiguration.DEFAULT_MODEL)
        self.assertFalse(request["store"])
        current_content = request["input"][-1]["content"]
        image_item = next(item for item in current_content if item["type"] == "input_image")
        encoded = image_item["image_url"].split(",", 1)[1]
        self.assertEqual(base64.b64decode(encoded), image_bytes)
        self.assertNotIn(image_bytes, repr(agent.turn_history()).encode())

    def test_openai_sdk_client_initializes_without_sending_a_request(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "dummy-test-value"}, clear=True):
            adapter = OpenAIConversationAdapter(OpenAIConfiguration())
            self.assertIsNone(adapter._client)
            client = adapter._get_client()

        self.assertIsNotNone(client.responses)

    def test_openai_failure_uses_fallback_without_leaking_error_details(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "dummy-test-value"}, clear=True):
            client = FakeOpenAIClient(error=RuntimeError("private transport detail"))
            engine = ConversationEngine(
                openai_config=OpenAIConfiguration(),
                openai_client=client,
            )
            agent = MillicentAgent(conversation_engine=engine)
            result = agent.handle_message("Hello")

        self.assertIn("OpenAI request failed", result)
        self.assertIn("Local fallback", result)
        self.assertNotIn("private transport detail", result)
        self.assertEqual(len(client.responses.calls), 1)

    def test_empty_openai_response_uses_fallback(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "dummy-test-value"}, clear=True):
            client = FakeOpenAIClient(output_text="  ")
            engine = ConversationEngine(
                openai_config=OpenAIConfiguration(),
                openai_client=client,
            )
            agent = MillicentAgent(conversation_engine=engine)
            result = agent.handle_message("Hello")

        self.assertIn("OpenAI returned an empty response", result)
        self.assertIn("Local fallback", result)

    def test_run_starts_agent_and_can_process_one_turn(self):
        agent = make_local_agent()
        with redirect_stdout(StringIO()):
            result = run(prompt="Test turn", agent=agent)
        self.assertIs(result, agent)
        self.assertEqual(agent.history(), ["Test turn"])
        self.assertTrue(agent.session_active)

    def test_visual_input_validation(self):
        with self.assertRaises(ValueError):
            VisualInput(data=b"")
        with self.assertRaises(ValueError):
            VisualInput(data=b"not-image", mime_type="text/plain")


if __name__ == "__main__":
    unittest.main()
