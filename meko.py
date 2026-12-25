"""One MCP tool call to Meko Cloud. The key comes from the MEKO_API_KEY environment variable."""
import json
import os
import urllib.request

URL = "https://mcp.mekodata.ai/mcp"


def call(name, /, **args):  # positional-only: datapack_create has an argument called name
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {
        "Authorization": "Bearer " + os.environ["MEKO_API_KEY"],
        "User-Agent": "meko-mcp-installer/1.0",  # the docs ask for a User-Agent; this is the one they show
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    })
    raw = urllib.request.urlopen(req, timeout=60).read().decode()
    data = next(line[6:] for line in raw.splitlines() if line.startswith("data: "))
    result = json.loads(data)["result"]
    text = result["content"][0]["text"]
    if result.get("isError"):  # a missing argument comes back as plain text: it must not pass for an answer
        raise RuntimeError(f"{name}: {text}")
    out = json.loads(text) if text.lstrip()[:1] in "{[" else text
    if isinstance(out, dict) and "error" in out:  # e.g. conversation_id_required: an error object, flag not set
        raise RuntimeError(f"{name}: {text}")
    return out
