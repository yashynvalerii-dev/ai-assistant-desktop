# Ревизия AI Assistant Desktop — 2026-12-04

Проверены main `78bd1ead5d18fdf9ccbe9d94a921f42850e599ec`, открытые Issues/PR, корпоративные NEWS/inbox, локальные рабочие ветки и исходники. Это ревизия и документационный PR, не реализация новых возможностей. Ветка ревизии начинается с актуального main; stacked PR не объединялись. Личные данные, реальные UIA captures и пакеты владельца не публикуются.

## Связь и решения

NEWS/inbox на main по-прежнему содержат исторический T-001; фактическая актуальная связь идёт через Issues/PR. [Issue16](https://github.com/yashynvalerii-dev/ai-assistant-desktop/issues/16#issuecomment-7412301933): по прямому указанию владельца мост/расписания приостановлены, исследования сохраняются. Расписание в этой сессии не создавалось. T-005 — отдельный read-only notifier, не исполнитель задач; его PR не переделывается в мост.

Новое решение уточняет main UNIVERSAL_TEACHER_ARCHITECTURE: штатный автономный Runner → Computer Use как спасатель по запросу → Codex как разработчик. Раньше Recovery/Universal Teacher направляли первую эскалацию сразу Codex; ссылки и маршрут согласованы с новой ролью. Штатный урок не расходует inference, а ручное обращение к спасателю может расходовать лимиты выбранного ChatGPT-плана. Прямой вызов ChatGPT/платный API не проектируется.

## Фактическое состояние

| Область | Что найдено | Незавершённое / граница |
|---|---|---|
| main | Документация, T-002 tutor_demo и учебные материалы; последнее изменение — концепция универсального преподавателя | Это не дистрибутив полного автономного цикла |
| T-004 / PR7 | Библиотечная Windows-MCP подсветка, guard и scoped адаптер; head f76aeee | PR открыт; отдельные DPI/cleanup/input риски остаются в матрице испытаний |
| T-005 / PR8 | Одноразовый read-only GitHub notifier, head e3eb779 | Не автоисполнитель и не расписание; не менять его назначение |
| T-006 / PR12 | head097911f: Calculator fixed lesson, панель, Engine/Executor/Journal, worker IPC/Stop и ручной reset | JSON учебник/универсальный Runner/resume после Stop отсутствуют; formal acceptance/merge не объявляются |
| T-008A / PR14 | head6724adb: общий ограниченный Scanner, vendored Passport Builder, privacy/export/manifest | Не merged; не отдельный сканер для каждого приложения |
| T-008A.2 / PR15 | head8c649ae: static Name policy, owned contexts, повторные визиты и schema0.3 semantic locators | Открытый draft на PR14; полнота зависит от приложения/provider/разрешённого scope |
| Notepad | [Приняты](https://github.com/yashynvalerii-dev/ai-assistant-desktop/pull/15#issuecomment-7408909075) main/пять меню: 2×23 nodes, 15/15 baseline keys, пять unique stable RU Names; editor unique | Только MenuBar scope, locale und; меню/диалоги не считаются исследованными; raw и прежние пакеты сохранены |
| Paint | [Подготовлен](https://github.com/yashynvalerii-dev/ai-assistant-desktop/issues/13#issuecomment-7410121414) общий план/resource-only candidates; 7 offline checks | Live не разрешён/не запускался. Нужны embedded view, строгие Ribbon Name rules и явный bounded budget; source candidates не UIA observed |
| Lesson Validator | Исходный kit найден; фактический schema0.1, highlight_then_click3500/manual, паспорт0.1; исходник ранее прочитан | В ветках нет интегрированного lesson_validator. Нужен аудит/переиспользование, согласование с OR0.3; импорт не исполнение |
| Журнал / Student Profile | PR12 calculator_tutor.engine.Journal: sequence/op/index/phase/result/elapsed/confidence, deque160, файл≤64KiB; Student Progress0.1 — проект формата | Нет общего envelope/app/course/checkpoint/state snapshot. Файл переписывается из bounded deque; это не уже готовый crash-safe append log. Profile/Reporter не реализованы как универсальные модули |
| Recovery / Diagnostic Manager | RECOVERY_AND_ESCALATION и RULES_V01 — проект; в T006 есть manual restoration, safe codes, cancel и supervisor | Универсальных manager/import/rescue-button нет. Не строить дубликаты: интегрировать единые события и проекции |
| T-007 / Resolve | Issue10 и утверждённый аудит upstream Lua bridge; в проверенных рабочих ветках адаптированный интегрированный bridge не найден | Не заявлять готовый PING/page API. Реальный Resolve не запускать; нужен reuse существующего upstream и отдельная приёмка |

Источники кода: [PR12 Engine](https://github.com/yashynvalerii-dev/ai-assistant-desktop/blob/097911f3a930f771def394f8eb088baf7ed8f588/calculator_tutor/engine.py), [lesson](https://github.com/yashynvalerii-dev/ai-assistant-desktop/blob/097911f3a930f771def394f8eb088baf7ed8f588/calculator_tutor/lesson.py), [PR15 contexts](https://github.com/yashynvalerii-dev/ai-assistant-desktop/blob/8c649ae747ef57bab76f0efac74f618b495f285d/object_repository/contexts.py), [semantics](https://github.com/yashynvalerii-dev/ai-assistant-desktop/blob/8c649ae747ef57bab76f0efac74f618b495f285d/object_repository/semantics.py), [Builder integration](https://github.com/yashynvalerii-dev/ai-assistant-desktop/tree/6724adb94b61217846faeb83f5ef75c52308e5f9/integrations/passport_builder). Не найдено означает просмотренные main/рабочие ветки, не отсутствие любых файлов на ПК владельца.

## Ближайшая техническая задача и очередность

1. **Ближайшая незавершённая задача — T-008A.2, универсальные встроенные view-контексты и точные статические Ribbon selectors для выбранного Paint.** Текущий kind menu/dialog требует отдельный top-level HWND; TabItem/Group/ListItem Names запрещены;16 contexts/32 attempts не покрывают предложенные16 probes+32 final visits. Предложить минимальные изменения того же ContextBinding/validator/budget и отрицательные synthetic tests. Не открывать broad Name для всех списков и не повышать лимиты во время live. Политика остаётся default deny; неизвестный owner/локаль/статичность => unsupported. Пункт на review архитектору, не разрешение на live или изменение очереди молча.
2. После review/отдельного согласия владельца получить один согласованный Paint пакет, оценить completeness/unique/unknown; Notepad baseline не подставлять в Paint. ChatGPT решает, достаточно ли паспорта для первого учебника. Текст учебника создаёт ChatGPT.
3. T-008B: аудит и интеграция существующего Lesson Validator, совместимость курса/паспорта/version/hash и перенос fixed Calculator исполнения в общий data-driven Runner без второго движка. Сначала офлайн synthetic validation и отказ на unsupported operations; затем два независимых учебника без изменения runtime. Первый минимальный урок только на подтверждённых возможностях.
4. По мере интеграции Runner расширить существующий Journal до [общего контракта](HYBRID_LEARNING_PROTOCOL.md); Student Profile/Reporter — детерминированные проекции. Diagnostic/Recovery используют те же checkpoint/state/events, а не отдельные логи. На первом этапе только пауза, local preview, manual transfer и проверка отчёта, без автосброса/AI-вызова.
5. T-007 read-only Resolve bridge остаётся обязательной адаптацией к целевому приложению. Очередность его реализации относительно T-008B подтвердить архитектору; реальные проверки после отдельного согласия. Компактная панель/автовосстановление/сборка не подменяют проверку полного автономного цикла.

Новый протокол не завершает эти задачи и не мигрирует существующий runtime. Технические препятствия: lesson0.1 против OR0.3, отсутствующий generic Runner, partial OR coverage, Stop терминален в T006, отсутствие подтверждённой pause/quiescence/resume, нет safe универсального state observer всех приложений. Не обещать полного восстановления Paint canvas/Resolve по UIA availability.

## Проверки этой ветки

Только документы и явно synthetic protocol examples. Выполнены офлайн-проверки strict JSON/JSONL, ссылок/полей/границ, session/epoch/event watermark и SHA256 manifest, отсутствия личных путей/данных и git diff --check. Дополнительно проверяются staged bytes, чтобы hashes не зависели от Windows CRLF; eol=lf ограничен каталогом synthetic examples. Runtime/GUI/kit/OS side effects не запускаются. Ранее опубликованные результаты тестов относятся к указанным PR, а не к новому generic protocol. Реализационные tests перечислены в контракте; существующие тесты не изменены.
