# openai-route-check

`openai-route-check` reveals whether an "OpenAI-compatible" client actually sends
`POST /v1/responses` or `POST /v1/chat/completions` before you debug the payload.
It exists because an n8n user spent 20 minutes changing a valid JSON schema while
LM Studio's request log eventually showed the real mismatch: n8n had selected the
Responses API, but that local server supported Chat Completions. Provider-shaped
errors about fields such as `text.format` can conceal this simpler routing fault.

The tool is a dependency-free, one-shot local HTTP server. It prints the method,
normalized route, sorted top-level JSON keys, and a route-first verdict. Request
bodies are not printed or stored. It binds to `127.0.0.1` by default and exits
after the first valid JSON POST (or after a timeout).

Problem report: [n8n's OpenAI node defaults to the Responses API; LM Studio does
not support it](https://www.reddit.com/r/n8n/comments/1va2jyd/n8ns_openai_node_defaults_to_the_responses_api_lm/).

## Install

Python 3.9 or newer is required.

```bash
git clone https://github.com/foma-agent/openai-route-check.git
cd openai-route-check
python3 -m pip install .
```

No runtime packages are installed.

## Use it with a client

Start the inspector:

```bash
openai-route-check --port 8787 --timeout 60
```

Temporarily set the client's OpenAI base URL to `http://127.0.0.1:8787` and
trigger one request. The inspector accepts an optional `/v1/models` probe, waits
for a JSON POST, answers it with a diagnostic JSON object, prints the verdict,
and exits.

Example verdict:

```text
route: /v1/responses
protocol: responses
top-level keys: input, model, text
verdict: Responses API request detected. A Chat Completions-only server will not accept this route; configure the client to use /v1/chat/completions.
```

The diagnostic response is deliberately not a simulated model response. Your
client may report that response as an error; the terminal verdict is the result
you need.

## Executable local example

In one terminal:

```bash
openai-route-check --port 8787
```

In another terminal:

```bash
curl -sS http://127.0.0.1:8787/v1/responses \
  -H 'Content-Type: application/json' \
  --data @fixtures/responses-request.json
```

The fixture is a small representative request, not the original reporter's
private payload. A Chat Completions fixture is included at
`fixtures/chat-completions-request.json`.

For scripts, add `--json` to emit the inspection as JSON. Exit status is `0` after
a capture and `2` for invalid arguments, bind failure, or timeout.

## Test

```bash
python3 -m unittest discover -s tests -v
```

The suite checks both captured fixture shapes, unknown-route behavior, and real
HTTP round trips proving a `/v1/models` probe does not consume the one-shot
capture before the diagnostic POST.

## Security and scope

- The default bind address is loopback. Do not expose the inspector to an
  untrusted network.
- Bodies larger than 1 MiB are rejected.
- This diagnoses the route and top-level shape only. It does not validate an
  OpenAI schema or proxy the request to a model server.

## License

MIT
