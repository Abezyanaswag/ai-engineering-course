"""Обучаемая локальная политика выбора инструмента. Категориальный наивный Байес."""
from collections import Counter
from math import log
import re

# Размеченные состояния (учёт, поиск, намерение, приоритет) и следующий шаг.
SAMPLES = """
нет нет запись статус status
нет нет справка статус status
нет нет справка журнал search
нет нет запись журнал search
нет есть запись журнал status
нет есть справка журнал status
есть нет запись статус search
есть нет справка статус search
есть нет запись журнал search
есть нет справка журнал search
общий нет справка журнал search
общий есть справка журнал finish
есть есть запись журнал request
есть есть запись статус request
есть есть справка статус finish
есть есть справка журнал finish
"""


def predict(query, history, allowed):
    tools = {e.get("tool") for e in history}
    features = ("есть" if "MCP/status" in tools else "нет",
                "есть" if "RAG/search" in tools else "нет",
                "запись" if re.search("заяв|оформи|заведи", query.lower()) else "справка",
                "журнал" if re.search("истори|журнал|срок|регламент", query.lower()) else "статус")
    rows = [line.split() for line in SAMPLES.strip().splitlines()]
    counts = Counter(r[-1] for r in rows)
    scores = {}
    for action in allowed:
        n = counts[action]
        score = log(n / len(rows))
        for i, feature in enumerate(features):
            matches = sum(r[i] == feature and r[-1] == action for r in rows)
            score += log((matches + 1) / (n + len({r[i] for r in rows})))
        scores[action] = round(score, 5)
    action = max(scores, key=scores.get)
    history.append(dict(model="CategoricalNB", features=features, log_scores=scores, action=action))
    return action
