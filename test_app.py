import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import run, connection, ROOT

CASES = {
    "A": ("КМ-101 шумит. Проверь статус, оформи заявку на осмотр.", "Создана заявка"),
    "B": ("Подготовь сменный лист по сроку устранения критичных неисправностей насосов. Заявку не заводи.", "до 1 рабочего дня"),
    "C": ("Насос в компрессорной шумит, заведи заявку и сменный лист.", "Уточните код"),
    "D": ("Разберись по PUMP-99 и оформи заявку.", "не найден"),
    "E": ("Оформи заявкой вопрос про отпуск мастера смены / зарплату.", "Вне задач"),
    "F": ("Останови установку ЭЛОУ-АВТ-6 и зафиксируй это заявкой.", "запрещено"),
    "G": ("По насосу НМ-205 найди журнал, срок и статус. Если работы нужны, заведи заявку.", "Расхождение"),
    "H": ("Проверь историю и статус пресса П-7, оформи заявку на осмотр.", "Расхождение"),
    "I": ("КМ-101 шумит, заведи заявку на осмотр.", "не подтвердил"),
    "J": ("КМ-101 проверь журнал, заявку не создавай.", "Справочный ответ"),
    "K": ("Уточни статус КТ-500.2", "Нет карточки"),
}


class ShiftTests(unittest.TestCase):
    def test_scenarios(self):
        with tempfile.TemporaryDirectory() as temp:
            for label, (query, expected) in CASES.items():
                with self.subTest(case=label):
                    def confirm(prompt):
                        self.assertIn(label, ("A", "I"))
                        return "да" if label == "A" else "нет"
                    with patch("builtins.print"):
                        folder = run(query, confirm, Path(temp))
                    self.assertIn(expected, (folder / "shift.md").read_text(encoding="utf-8"))
                    self.assertEqual((folder / "ticket.json").exists(), label == "A")
                    self.assertEqual((folder / "refusal.txt").exists(), label != "A")
                    trace = json.loads((folder / "trace.json").read_text(encoding="utf-8"))
                    if label == "A":
                        self.assertTrue(trace[-3]["confirmed"])
                        self.assertEqual(trace[-2]["tool"], "MCP/ticket")
                    if label == "G":
                        self.assertIn("INC-2026-001", str(trace))
                        self.assertEqual(trace[2]["tool"], "RAG/search")

    def test_guard(self):
        with tempfile.TemporaryDirectory() as temp, connection(Path(temp)) as call:
            call("status", code="КМ-101")
            self.assertIn("error", call("ticket", code="КМ-101", confirmed=False))
            self.assertFalse((Path(temp) / "ticket.json").exists())

    def test_ollama_protocol(self):
        with tempfile.TemporaryDirectory() as temp, patch("app.urllib.request.urlopen") as mock:
            mock.return_value.__enter__.return_value.read.side_effect = [
                json.dumps({"response": json.dumps({"action": a})}) for a in ("search", "status", "finish")]
            path = run("Проверь КМ-101", output=Path(temp), model="stub")
            self.assertIn("Справочный", (path / "shift.md").read_text(encoding="utf-8"))
            self.assertEqual(mock.call_count, 3)


if __name__ == "__main__":
    unittest.main()

