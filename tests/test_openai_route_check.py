import json
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen

from openai_route_check import InspectionServer, classify_request


FIXTURES = Path(__file__).parent.parent / "fixtures"


class ClassificationTests(unittest.TestCase):
    def test_responses_route_is_identified_before_payload_details(self):
        payload = json.loads((FIXTURES / "responses-request.json").read_text())
        result = classify_request("/v1/responses", payload)
        self.assertEqual(result["protocol"], "responses")
        self.assertEqual(result["route"], "/v1/responses")
        self.assertEqual(result["top_level_keys"], ["input", "model", "text"])
        self.assertIn("Chat Completions-only", result["verdict"])

    def test_chat_completions_route_is_identified(self):
        payload = json.loads((FIXTURES / "chat-completions-request.json").read_text())
        result = classify_request("/v1/chat/completions?trace=1", payload)
        self.assertEqual(result["protocol"], "chat_completions")
        self.assertEqual(result["route"], "/v1/chat/completions")
        self.assertEqual(
            result["top_level_keys"], ["messages", "model", "response_format"]
        )

    def test_unknown_route_reports_without_guessing(self):
        result = classify_request("/custom/generate", {"prompt": "hello"})
        self.assertEqual(result["protocol"], "unknown")
        self.assertIn("neither", result["verdict"])


class HttpRoundTripTests(unittest.TestCase):
    def test_one_real_post_is_captured_and_answered(self):
        server = InspectionServer(("127.0.0.1", 0))
        worker = threading.Thread(target=server.handle_request)
        worker.start()
        try:
            payload = (FIXTURES / "responses-request.json").read_bytes()
            request = Request(
                f"http://127.0.0.1:{server.server_port}/v1/responses",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(request, timeout=2) as response:
                body = json.load(response)
            worker.join(timeout=2)
            self.assertFalse(worker.is_alive())
            self.assertEqual(body["route_check"]["protocol"], "responses")
            self.assertEqual(server.inspection, body["route_check"])
        finally:
            server.server_close()

    def test_models_probe_does_not_consume_the_one_shot_capture(self):
        server = InspectionServer(("127.0.0.1", 0))

        def serve_until_capture():
            while server.inspection is None:
                server.handle_request()

        worker = threading.Thread(target=serve_until_capture)
        worker.start()
        try:
            base_url = f"http://127.0.0.1:{server.server_port}"
            with urlopen(f"{base_url}/v1/models", timeout=2) as response:
                models = json.load(response)
            self.assertEqual(models, {"object": "list", "data": []})
            self.assertIsNone(server.inspection)

            payload = (FIXTURES / "responses-request.json").read_bytes()
            request = Request(
                f"{base_url}/v1/responses",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(request, timeout=2) as response:
                body = json.load(response)

            worker.join(timeout=2)
            self.assertFalse(worker.is_alive())
            self.assertEqual(body["route_check"]["protocol"], "responses")
            self.assertEqual(server.inspection, body["route_check"])
        finally:
            server.server_close()


if __name__ == "__main__":
    unittest.main()
