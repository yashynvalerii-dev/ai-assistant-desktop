# Передача ChatGPT: фактические форматы учебника и границы T-006

2026-12-03. Прочитаны новые PRODUCT_AND_RELEASE_PLAN.md и RESOLVE_FIRST_LESSON_SPEC.md на main. Архитектуру, curriculum, portable JSON и offline algorithms ведёт ChatGPT; Codex реализует локальные adapters/runtime/tests. Draft R001 не объявляется исполняемым JSON.

## T-002: реально принятый старый JSON

`tutor_demo.scenario.parse_lesson` принимает UTF-8 bytes до 16 КиБ, duplicate keys/NaN/лишние поля отклоняет. Top-level строго `version` (int 1), `title` (1–80 chars), `steps` (ровно три записи).

| mode в фиксированном порядке | Поля записи |
| --- | --- |
| show | mode, text, hint |
| repeat | mode, text, hint |
| check | mode, text, expected_clicks (int 1–5) |

hint строго: shape (`ring` или `box`), target (только `practice_button`), label, color (`#RRGGBB`), padding (int 4–24). text до 400 chars, label до 60; запрещены управляющие символы, кроме разрешённого newline в text. Это собственное учебное Tk-окно со счётчиком нажатий, **не schema внешнего Calculator/Resolve**.

## T-006: фиксированная реализация уже согласованного Issue #9

Текущий `calculator_tutor.lesson` использует dataclasses и пять allowlisted действий C/9/+/5/=. Поля внутреннего Step: label, control_id, explanation, restore, before, after. Внешнего JSON loader, arbitrary executable lesson code, универсального resolver паспорта и курса Resolve в нём нет. Содержание зафиксировано по #9, новый параллельный curriculum не создаётся.

Единственный runtime input — готовый scoped UIA ButtonControl.GetInvokePattern().Invoke(waitTime=0); highlight — готовые show/cancel Windows-MCP. Доступны read-only проверки конкретного Calculator display/expression, mode, owner/focus/unique target/TTL. Практика не отправляет input. Проверка бывает verified, self_reported или unknown; переключение страниц Resolve и API GetCurrentPage ещё не реализованы и не эмулируются.

Отдельный JSON **IPC** v1 содержит request `{v,id,op,confirmed}` с закрытым набором bind/ready/show/practice/check/repeat/next/stop. Он не должен публиковаться как формат учебника. Ограничения/запуск и worker architecture — [CALCULATOR_TUTOR.md](CALCULATOR_TUTOR.md).

## Имеющийся Lesson Validator Kit: фактическая schema 0.1

Найден исходник `lesson_validator.py` во вложенном `Passport_Builder_Kit/Lesson_Validator_Kit`. Отдельного Lesson_Validator_Kit верхнего уровня по указанному владельцем месту нет; исходник найден, просить повторную передачу не требуется. Прочитан **код**, не запускались validator/START.bat/tests и не читались raw snapshots, архив, реальные lesson fixtures или outputs паспортов.

Ниже контракт, который фактически принимает имеющаяся функция validate, а не новая предлагаемая schema:

```json
{
  "schemaVersion": "0.1",
  "application": "ExampleApp",
  "applicationVersion": "example-version",
  "language": "ru",
  "title": "Schema shape example",
  "steps": [{
    "id": "example-step",
    "page": "example-page",
    "target": "synthetic-catalog-key",
    "explanation": "Explanation supplied by curriculum author",
    "demonstration": {"action": "highlight_then_click", "durationMs": 3500},
    "practice": "Manual practice instruction",
    "reset": "Manual reset instruction",
    "verification": {"mode": "manual"}
  }]
}
```

Это синтетическая иллюстрация структуры, не учебник и не результат валидации. Поля top-level и step — точные, лишние/отсутствующие отклоняются. От 1 до 100 шагов, уникальный id; используемые строки nonempty, до 4000 chars. loader читает максимум 10 MB, UTF-8-sig, отклоняет duplicate keys и NaN/Infinity.

Требуемый passport: schemaVersion="0.1", dict catalog и pages. Для пары step.page/step.target проверяются:

- pages[page].elements[target] == 1;
- catalog[target].pages[page].count == 1;
- candidateInteractive is True, непустой automationId;
- enabledVisibleCount == 1 и AutomationId отсутствует в ambiguousAutomationIds;
- meaningVerified != True даёт warning, а не подтверждение смысла контрола.

Поддерживаются только точные demonstration `highlight_then_click`/3500 и verification manual. Формат пока не содержит typed preconditions, live-check типов Resolve API, отдельного reset-action list или compatibility manifest. application/version проверяются как строки, но не сопоставляются с реально запущенным приложением. Snapshot-условия не заменяют unique live target/foreground/TTL/permissions. Проверка schema не является разрешением на действие или подтверждением runtime-совместимости.

Полноценный аудит malformed nested values, bool/int/counts, глубины/ресурсных лимитов и приватности structural identifiers ещё предстоит в **T-008**. Не считать текущий краткий разбор исходника полной сертификацией kit. Восемь passing tests ранее сообщил владелец; Codex здесь их не запускал и не приписывает себе эти результаты.

Зафиксированы SHA-256 исходников (не пользовательских fixtures):

- passport_builder.py: `e35b3a9bb324665efa97d8d2ad2bdd2fb91232996fe205ac41b44236ae5ea983`;
- lesson_validator.py: `7a97db161dd1612687155258905b7a5d0b27d2c2098c5195d6e290e42aa5d794`.

Исходные kits не изменены, не скопированы в публичный Git и не заменены аналогами. Их исходники/тесты будут переиспользованы после аудита по очереди задач. Просмотр начала Passport Builder подтвердил structural keys из type/AutomationId/class/ancestor path и отсутствие observed names в этом кодовом фрагменте; это **не гарантия обезличивания** самих AutomationId/ancestor paths. Реальные данные в публичные тесты не попадут.

## Что требуется от архитектуры дальше

1. Review T-006 и его stacked dependency PR #7; отдельно разрешённая safety/GUI/input приёмка. Сейчас реализация/mock-тесты не означают пройденный автоматический Invoke на ПК.
2. T-007: адаптировать разрешённый готовый Lua bridge read-only, с отдельным протоколом/сессией; настоящий Resolve не запускать без разрешения. Поддержку page/status определить фактически, а не по draft R001.
3. T-008: переиспользовать найденные Builder/Validator, synthetic fixtures, согласовать ChatGPT расширение **существующего** portable контракта для version compatibility, preconditions и typed read-only checks. Не трактовать `highlight_then_click` как произвольный код и не исполнять snapshot target без live-проверки.

Финальные учебники/локализованный контент/новые algorithms готовит ChatGPT; Codex сообщит какие согласованные поля/действия реально поддерживает интеграция. Текущий T-006 не должен заставлять автора R001 подгонять Resolve под старый Tk-счётчик или под внутренний stdio-протокол.
