"""Minimal MCP stdio server. One process per shift request."""
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(value):
    return json.dumps(value, ensure_ascii=False)


def status(code):
    registry = load(DATA / "equipment_registry.json")["equipment"]
    entry = next((r for r in registry if r["id"].casefold() == code.casefold()), None)
    if entry is None:
        return {"error": "Код не найден в реестре", "query": code}
    db = load(DATA / "equipment_status.json")
    for item in db["equipment"]:
        if entry["id"] == item["id"]:
            return {**entry, **item, "as_of": db["updated_at"]}
    return {"error": "В реестре есть код, но нет статуса"}


def serve(directory):
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    tools = []
    for name, description in [("status", "Сверить код и статус"),
                              ("ticket", "Записать подтверждённую заявку на осмотр")]:
        props = {"code": {"type": "string"}}
        if name == "ticket":
            props["confirmed"] = {"type": "boolean"}
        tools.append(dict(name=name, description=description, inputSchema=dict(
            type="object", properties=props, required=list(props), additionalProperties=False)))
    previous = None
    ready = False
    for line in sys.stdin:
        msg = json.loads(line)
        method = msg["method"]
        if method == "notifications/initialized":
            ready = True
            continue
        reply = {"jsonrpc": "2.0", "id": msg["id"]}
        if method == "initialize":
            result = dict(protocolVersion="2024-11-05", capabilities={"tools": {}},
                          serverInfo=dict(name="promtech", version="1.0"))
        elif ready and method == "tools/list":
            result = {"tools": tools}
        elif ready and method == "tools/call":
            params = msg["params"]
            args = params["arguments"]
            value = status(args["code"])
            if params["name"] == "status":
                previous = value
            elif params["name"] == "ticket":
                if (args.get("confirmed") is not True or previous != value or
                        "error" in value or value.get("conflict_with_docs")):
                    value = {"error": "Запись отклонена. Проверьте статус и согласие."}
                else:
                    value = dict(number="TO-" + uuid.uuid4().hex[:10], code=value["id"],
                                 location=value["location"], task="Диагностический осмотр",
                                 state="создана", created=datetime.now(timezone.utc).isoformat())
                    with (directory / "ticket.json").open("x", encoding="utf-8") as file:
                        file.write(dump(value))
                    previous = None
            else:
                value = {"error": "Инструмент недоступен"}
            result = {"content": [{"type": "text", "text": dump(value)}], "isError": "error" in value}
        else:
            reply["error"] = dict(code=-32601, message="Method unavailable")
            print(dump(reply), flush=True)
            continue
        print(dump({**reply, "result": result}), flush=True)


if __name__ == "__main__":
    serve(Path(sys.argv[1]))
