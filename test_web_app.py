import json
import threading
import unittest
from urllib.request import Request, urlopen

from main import ConversationEngine, LocalFallbackAdapter, MillicentAgent
from web_app import SessionStore, create_server


def make_local_agent() -> MillicentAgent:
    engine = ConversationEngine(adapter=LocalFallbackAdapter())
    return MillicentAgent(conversation_engine=engine)


class WebPreviewTests(unittest.TestCase):
    def setUp(self):
        self.store = SessionStore(agent_factory=make_local_agent)
        self.server = create_server("127.0.0.1", 0, self.store)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.cookie = None

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(self, path, method="GET", payload=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = Request(self.base_url + path, data=data, method=method)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        if self.cookie:
            request.add_header("Cookie", self.cookie)
        with urlopen(request, timeout=3) as response:
            body = response.read()
            cookie = response.headers.get("Set-Cookie")
            if cookie:
                self.cookie = cookie.split(";", 1)[0]
            return response.status, response.headers, body

    def test_preview_page_and_status_are_served_without_cache(self):
        status, headers, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["Content-Type"])
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn(b"Millicent AI", body)
        self.assertIn(b"imageDataUrl", body)
        self.assertIsNotNone(self.cookie)

        status, _, body = self.request("/api/status")
        self.assertEqual(status, 200)
        response = json.loads(body)
        self.assertIsInstance(response["openai_configured"], bool)
        self.assertIn("in-memory text history", response["session_scope"])

    def test_image_is_processed_for_one_turn_and_not_added_to_history(self):
        status, _, _ = self.request("/")
        self.assertEqual(status, 200)
        status, _, body = self.request(
            "/api/chat",
            method="POST",
            payload={
                "prompt": "What is in this frame?",
                "imageDataUrl": "data:image/png;base64,aGVsbG8=",
            },
        )
        self.assertEqual(status, 200)
        response = json.loads(body)
        self.assertIn("can’t analyze images", response["reply"])

        stored = next(iter(self.store._sessions.values()))
        self.assertEqual(stored.agent.history(), ["What is in this frame?"])
        self.assertTrue(
            all(isinstance(message.content, str) for message in stored.agent.turn_history())
        )
        self.assertNotIn("aGVsbG8=", repr(stored.agent.turn_history()))

    def test_reset_and_close_clear_server_session(self):
        self.request("/")
        self.request(
            "/api/chat",
            method="POST",
            payload={"prompt": "Temporary message.", "imageDataUrl": None},
        )
        self.assertEqual(len(self.store._sessions), 1)

        _, _, body = self.request("/api/reset", method="POST", payload={})
        self.assertIn("reset", json.loads(body)["message"].lower())
        stored = next(iter(self.store._sessions.values()))
        self.assertEqual(stored.agent.history(), [])

        _, headers, body = self.request("/api/close", method="POST", payload={})
        self.assertEqual(json.loads(body)["message"], "Millicent Ai session closed.")
        self.assertEqual(len(self.store._sessions), 0)
        self.assertIn("Max-Age=0", headers["Set-Cookie"])


if __name__ == "__main__":
    unittest.main()
