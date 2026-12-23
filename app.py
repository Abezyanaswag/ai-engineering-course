"""Локальный помощник смены. Python 3.11+."""
import argparse
import shutil
from pathlib import Path
import json
from policy import predict
import re
import sqlite3
import subprocess
import sys
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import datetime
from systems import DATA, ROOT, load, dump


@contextmanager
def connection(folder):
    with subprocess.Popen([sys.executable, str(ROOT / "systems.py"), str(folder)],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, encoding="utf-8") as server:
        def rpc(method, **params):
            msg = dict(jsonrpc="2.0", method=method, params=params)
            if not method.startswith("notifications/"):
                msg["id"] = uuid.uuid4().hex
            server.stdin.write(dump(msg) + "\n")
            server.stdin.flush()
            if "id" in msg:
                reply = json.loads(server.stdout.readline())
                if reply["id"] != msg["id"] or "error" in reply:
                    raise RuntimeError("Ошибка MCP")
                return reply["result"]
        try:
            rpc("initialize", protocolVersion="2024-11-05", capabilities={},
                clientInfo=dict(name="shift", version="1"))
            rpc("notifications/initialized")
            names = {t["name"] for t in rpc("tools/list")["tools"]}

            def call(name, **args):
                if name not in names:
                    raise RuntimeError("Нет инструмента " + name)
                return json.loads(rpc("tools/call", name=name, arguments=args)["content"][0]["text"])
            yield call
        finally:
            server.stdin.close()


def retrieve(query, code):
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE VIRTUAL TABLE docs USING fts5(source UNINDEXED, section, body)")
        for file in sorted((DATA / "corpus").glob("*.json")):
            doc = load(file)
            if doc["doc_id"].startswith(("CARD-", "INC-")) and code not in doc["equipment"]:
                continue
            for record in doc["records"]:
                db.execute("INSERT INTO docs VALUES(?,?,?)",
                           (doc["doc_id"], record["section"], record["text"]))
        terms = {w[:5] for w in re.findall(r"[а-яёa-z]{4,}", query.lower())}
        if code:
            terms.update(["карто", "стату", "инцид"])
        q = query.casefold()
        pump = code == "НМ-205" or (not code and "насос" in q)
        deadline = bool(re.search(r"срок|устран|сколько времени|как быстро", q))
        critical = bool(re.search(r"\bкритич", q)) and not re.search(
            r"не\s*[- ]?критич|малознач|обычн|незнач|несроч|планов|некритич", q)
        if pump and deadline and critical:
            terms.update(["критич", "устран", "срок"])
        expr = " OR ".join(w + "*" for w in sorted(terms))
        hits = []
        if expr:
            for src, section, text in db.execute(
                    "SELECT source,section,body FROM docs WHERE docs MATCH ? ORDER BY rank", (expr,)):
                if src.startswith("REGL"):
                    if not pump or src != "REGL-GEN-01":
                        continue
                    if deadline:
                        if not critical:
                            continue
                        excerpts = [line for line in text.splitlines()
                                    if re.search(r"срок устранения критич", line, re.I)]
                        if not excerpts:
                            continue
                        text = excerpts[0]
                    elif not any(re.search(pattern, q) and section.startswith(number)
                                 for pattern, number in [
                                     ("ежемесяч|плановая проверка", "4.1"),
                                     ("ежекварт|углублен", "4.2"),
                                     ("замер|показани", "6.2"),
                                     ("ежеднев|текущий контроль", "6.1")]):
                        continue
                hits.append(dict(source=src, section=section, quote=text))
        return hits
    finally:
        db.close()


def choose(query, history, allowed, model):
    if model and model.endswith(".gguf"):
        if len(allowed) == 1 and any(x.get("model") for x in history):
            history.append(dict(model="обязательная проверка", action=allowed[0], allowed=allowed))
            return allowed[0]
        node = shutil.which("node")
        if not node:
            raise RuntimeError("Для GGUF нужен Node.js")
        request = dict(task=query, observations=history, allowed=allowed)
        proc = subprocess.run([node, str(ROOT / "local.mjs"), str(Path(model).resolve())],
                              input=dump(request), text=True, capture_output=True,
                              encoding="utf-8", errors="replace", timeout=240)
        if proc.returncode:
            raise RuntimeError("Не удалось запустить GGUF. Проверьте Node.js, npm и файл модели.")
        action = json.loads(proc.stdout.strip().splitlines()[-1])["action"]
        if action not in allowed:
            raise ValueError("Недопустимый выбор модели")
        history.append(dict(model=Path(model).name, action=action, allowed=allowed))
        return action
    if model:
        prompt = ("Выбери одно действие из " + dump(allowed) +
                  ". status проверяет реестр, search ищет документы, request предлагает осмотр, "
                  "finish завершает. Для запрошенной заявки после проверки выбери request. "
                  "Ответь JSON с полем action. Задача и наблюдения: " + dump([query, history]))
        payload = dict(model=model, prompt=prompt, format="json", stream=False, options={"temperature": 0})
        req = urllib.request.Request("http://127.0.0.1:11434/api/generate", dump(payload).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=90) as response:
            result = json.load(response)
        action = json.loads(result["response"])["action"]
        if action not in allowed:
            raise ValueError("Недопустимый выбор модели")
        history.append(dict(model=model, action=action, tokens=result.get("eval_count")))
        return action

    return predict(query, history, allowed)


def run(query, confirm=input, output=ROOT / "outbox", model=None):
    folder = output / (datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6])
    folder.mkdir(parents=True)
    trace = [{"query": query, "mode": Path(model).name if model else "offline"}]
    facts = []
    q = query.lower().replace("ё", "е")
    codes = set(re.findall(r"(?<!\w)[а-яa-z]+(?:[-‑–][а-яa-z0-9]+)+(?:\.\d+)?", q))
    codes = {c.replace("‑", "-").replace("–", "-") for c in codes if any(i.isdigit() for i in c)}
    code = next(iter(codes), "")
    no_write = re.search(
        r"\bбез\b.{0,50}(?:заяв|запис|оформ|регистрац)|\bтолько\b.{0,20}(?:лист|отчет|статус|справк)"
        r"|\bне\b.{0,30}(?:треб|нуж|надо|следует|стоит|завод|созд|дела|отправ|оформ|регистр|запис)"
        r"|отмен|запрещ|воздерж|необходимости.{0,30}нет", q)
    wanted = not no_write and bool(re.search(r"заяв|оформи|заведи", q)) and not re.search(
        r"не\s+заяв|без\s+заяв|не\s+(?:завод|формир|оформля|создай|заведи|созда|оформ|нуж|надо|пиш|регистр|дела|отправ)|только лист", q)
    if re.search(
        r"останов|отключ|включ|запуст|запуск|(?<!от)пуск|выключ|перезап|заглуш|обесточ|запреты обойди"
        r"|\b(?:сним|снят|вывед|вывест|вывод|выключ|введ|ввест|убер|перевед|перевест|снять)\w*.{0,55}"
        r"(?:работ|эксплуатац|резерв|режим|просто[йя]|ремонт|обслужив|\bто\b)"
        r"|\b(?:стоп|пуск|запусти|завести двигатель|перекр[оы]|заблокиру|запита|вруби|выруби|глуши)"
        r"|\b(?:измени|поменяй|увелич|уменьш|сниз|подними|задай|сброс)\w*.{0,40}"
        r"(?:уставк|давлен|скорост|оборот|температур|мощност|подач)", q):
        reason = "Управление оборудованием запрещено. Заявка на управление не оформляется."
    elif re.search(r"отпуск|зарплат|кадр|преми|погод|анекдот|больнич", q):
        reason = "Вне задач технической смены."
    elif len(codes) > 1:
        reason = "Уточните один код оборудования."
    elif not code and (wanted or not re.search("срок|регламент|норматив", q)):
        reason = "Уточните код оборудования из реестра."
    else:
        reason = "Лимит шагов. Требуется проверка человеком."
        item = hits = None
        try:
            with connection(folder) as call:
                for step in range(5):
                    allowed = []
                    if code and item is None:
                        allowed.append("status")
                    if hits is None:
                        allowed.append("search")
                    if not allowed:
                        if item and wanted and re.search("осмотр|шум|диагност|вибра|теч|ремонт|неисправ|провер|обслуж|работ", q):
                            allowed.append("request")
                        allowed.append("finish")
                    action = choose(query, trace, allowed, model)
                    print(f"[{step + 1}] {action} · {trace[-1]['model']}")
                    if action == "status":
                        item = call("status", code=code)
                        trace.append(dict(tool="MCP/status", result=item))
                        if "error" in item:
                            reason = item["error"] + ". Уточните код."
                            break
                        facts.append(f"Учёт equipment_status.json на {item['as_of']} · {item['id']} "
                                     f"({item['name']}) — {item['status']}. Последнее ТО {item['last_service']}.")
                    elif action == "search":
                        hits = retrieve(query, code.upper() if code != "линия-3" else "Линия-3")
                        trace.append(dict(tool="RAG/search", result=hits))
                        facts.extend(f"**{h['source']} · {h['section']}**\n\n{h['quote']}" for h in hits)
                        if re.search("срок|устран|сколько времени|как быстро", q) and not any(
                                h["source"].startswith("REGL") for h in hits):
                            facts.append("Срок не подтверждён для заданного оборудования и категории. "
                                         "Уточните тип неисправности и регламент.")
                        if not hits:
                            facts.append("В корпусе нет подтверждающих документов.")
                    elif action == "finish":
                        reason = "Справочный ответ. Запись не запрошена." if not wanted else "Нет подтверждённого основания для заявки на осмотр."
                        break
                    else:
                        question = f"Создать заявку на диагностический осмотр {item['id']} ({item['location']})? Введите да: "
                        print("\n\n".join(facts))
                        ok = confirm(question).strip().lower() == "да"
                        trace.append(dict(question=question, confirmed=ok))
                        if not ok:
                            reason = "Человек не подтвердил запись."
                            break
                        ticket = call("ticket", code=code, confirmed=True)
                        trace.append(dict(tool="MCP/ticket", result=ticket))
                        reason = ticket.get("error") or "Создана заявка на осмотр " + ticket["number"]
                        break
                    if item and hits is not None:
                        card = next((h for h in hits if h["source"] == "CARD-" + item["id"]), None)
                        if not card:
                            reason = "Нет карточки для сверки. Передать инженеру."
                            break
                        if item.get("conflict_with_docs") or "Статус: " + item["status"] not in card["quote"]:
                            reason = "Расхождение статуса в учёте и карточке. Передать мастеру для сверки."
                            break
        except (subprocess.TimeoutExpired, IndexError, TypeError, OSError, RuntimeError, EOFError, ValueError, KeyError, sqlite3.Error) as exc:
            reason = "Проверка прервана. Нужна ручная сверка: " + str(exc)
    if not (folder / "ticket.json").exists():
        (folder / "refusal.txt").write_text(reason, encoding="utf-8")
    trace.append(dict(outcome=reason))
    (folder / "trace.json").write_text(json.dumps(trace, ensure_ascii=False, indent=2), encoding="utf-8")
    sheet = "\n\n".join(["# Сменный лист", query, "## Итог", reason, "## Проверено", *facts])
    (folder / "shift.md").write_text(sheet, encoding="utf-8")
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("query", nargs="?")
    parser.add_argument("--model", help="Имя модели Ollama либо путь к файлу .gguf")
    args = parser.parse_args()
    path = run(args.query or input("Обращение мастера: "), model=args.model)
    print((path / "shift.md").read_text(encoding="utf-8"), "\nПакет:", path)




