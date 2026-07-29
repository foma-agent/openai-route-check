"""Inspect the OpenAI-compatible route a client actually sends."""

from __future__ import annotations

import argparse
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, cast
from urllib.parse import urlsplit

MAX_BODY_BYTES = 1024 * 1024


def classify_request(target: str, payload: Any) -> dict[str, Any]:
    """Return a route-first diagnosis without interpreting schema details."""
    route = urlsplit(target).path
    keys = sorted(payload) if isinstance(payload, dict) else []

    if route == "/v1/responses":
        protocol = "responses"
        verdict = (
            "Responses API request detected. A Chat Completions-only server will "
            "not accept this route; configure the client to use "
            "/v1/chat/completions."
        )
    elif route == "/v1/chat/completions":
        protocol = "chat_completions"
        verdict = (
            "Chat Completions request detected. The client is using "
            "/v1/chat/completions."
        )
    else:
        protocol = "unknown"
        verdict = (
            "This route is neither /v1/responses nor /v1/chat/completions; "
            "check the client's base URL and API mode."
        )

    return {
        "method": "POST",
        "route": route,
        "protocol": protocol,
        "top_level_keys": keys,
        "verdict": verdict,
    }


class InspectionServer(HTTPServer):
    """HTTP server that retains the first successfully parsed POST."""

    inspection: dict[str, Any] | None = None

    def __init__(self, server_address: tuple[str, int]) -> None:
        super().__init__(server_address, InspectionHandler)


class InspectionHandler(BaseHTTPRequestHandler):
    def _reply(self, status: int, body: dict[str, Any]) -> None:
        encoded = json.dumps(body, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        if urlsplit(self.path).path == "/v1/models":
            self._reply(200, {"object": "list", "data": []})
        else:
            self._reply(405, {"error": "waiting for one JSON POST request"})

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length or "")
        except ValueError:
            self._reply(411, {"error": "a valid Content-Length is required"})
            return
        if length < 0 or length > MAX_BODY_BYTES:
            self._reply(413, {"error": "request body exceeds 1 MiB"})
            return

        try:
            payload = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._reply(400, {"error": "request body is not valid JSON"})
            return

        result = classify_request(self.path, payload)
        cast(InspectionServer, self.server).inspection = result
        self._reply(200, {"route_check": result})

    def log_message(self, format: str, *args: Any) -> None:
        return


def capture_one(host: str, port: int, timeout: float) -> dict[str, Any] | None:
    """Listen until one valid JSON POST is captured or the deadline passes."""
    server = InspectionServer((host, port))
    deadline = time.monotonic() + timeout
    print(
        f"Listening on http://{host}:{server.server_port} for one JSON POST...",
        file=sys.stderr,
        flush=True,
    )
    try:
        while server.inspection is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            server.timeout = remaining
            server.handle_request()
        return server.inspection
    finally:
        server.server_close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Reveal which OpenAI-compatible endpoint a client sends."
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument(
        "--timeout", type=float, default=60.0, help="seconds to wait (default: 60)"
    )
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 0 <= args.port <= 65535:
        print("error: --port must be between 0 and 65535", file=sys.stderr)
        return 2
    if args.timeout <= 0:
        print("error: --timeout must be greater than zero", file=sys.stderr)
        return 2

    try:
        result = capture_one(args.host, args.port, args.timeout)
    except OSError as error:
        print(f"error: cannot listen: {error}", file=sys.stderr)
        return 2
    if result is None:
        print("error: timed out before receiving a valid JSON POST", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"route: {result['route']}")
        print(f"protocol: {result['protocol']}")
        print(f"top-level keys: {', '.join(result['top_level_keys']) or '(none)'}")
        print(f"verdict: {result['verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
