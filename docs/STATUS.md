# STATUS

Обновлено: 2026-12-06.

**Работает у владельца:** — (первый живой запуск T-009b ожидается).

**В работе:** T-009a/T-009b — ветка `integration/calculator-mvp` (из `codex/t-006-real-passport`, цепочка #7→…→#29) + адаптер pywinauto.
- Запуск: `run_calculator_lesson.bat` (нужна `.venv`, см. `requirements/pywinauto-py312.txt`).
- Старый worker на Windows-MCP/Python 3.14 сохранён как запасной: `--backend windows-mcp` (по умолчанию в `python -m calculator_tutor`).
- Область по решению владельца (Issue #13): кнопки clearButton, num9Button, plusButton, num5Button, equalButton и `CalculatorResults.Name`. Header и CalculatorExpression не читаются.
- Ограничение: проверка идёт только по дисплею, поэтому шаг «+» (дисплей остаётся 9) подтверждается слабо.
- Шаги пока из кода (`calculator_tutor/lesson.py`, совпадают с JSON урока), не из `examples/*.json`.

**Следующее:** живой урок владельцем → merge (по решению владельца) → шаги из JSON → T-010 Блокнот.
