# T006 — реальный паспорт и существующий учебный движок

2026-12-05. Основание: [review PR28](https://github.com/yashynvalerii-dev/ai-assistant-desktop/pull/28#pullrequestreview-6202919299)
и [Issue13](https://github.com/yashynvalerii-dev/ai-assistant-desktop/issues/13#issuecomment-7437784948).
Отдельная ветка `codex/t-006-real-passport` поверх PR28/head621852a8. **OFFLINE ONLY**:
новых UIA/Name/value чтений, GUI/input, native API испытаний и установок не было.

## Фактически проверенный пакет

Локально прочитаны все четыре author-файла, оба исходных visits и archival session
с metadata proof. Existing `verify_context_export` проверил manifest/files; existing
`export_contexts` повторно построил пакет из исходных visits в temp. Все четыре
полученных файла совпали байт-в-байт с оригиналами, ничего в source не менялось.

- passport SHA256: `7cc33412a410151e66705939374052319d569c5cfe6b04efa7c24f6d8e026bdd`;
- manifest SHA256: `ee7af68332bff9f6655af8c2b13ffc8c1ef60d0826ad998d30f773b42a9beb7c`;
- ai_reference SHA256: `2969f7a93792f5016c6127ac864c16195fe82d6b46e295c326bb35490f491c3f`;
- REPORT SHA256: `53a2e405816a44c99bf7e79213bf563115c3b85c2d8670d996f9417a2f47efc0`.

89 objects, app CalculatorApp11.2607.0.0/file_version, locale und/unknown.
Все шесть точных sem1-ссылок из принятого отчёта включены в закрытый allowlist
`real_passport.TARGETS` и сверены с реальным OR: AID/type, context, counts1+1,
uniqueAcrossVisits/repeatStable/locatorCandidate, enabled/visible. Контекст/политика,
две независимые visits/reopen, общая session identity и metadata proof SHA проверены.
MeaningConfirmed/actionTested остаются false; источники не менялись ради прохождения.
Raw snapshots/session/metadata/author files не публикуются.

## Что подключено

Новый узкий **адаптер артефактов** `calculator_tutor.real_passport` переиспользует
Verifier/Builder и прежний Lesson_Validator_Kit, не создаёт второго Validator/Runner.
Immutable ReviewedEvidence содержит snapshot bytes и hashes после explicit local
review. Native JSON не принимается существующим Validator/compile_lesson без этого
проверенного объекта и совпадения полного пакета; одного dataOrigin/reviewed=True/
скопированного passport hash недостаточно. Seal — соглашение доверенного процесса,
не изоляция от произвольного Python и не криптографический signer.

`examples/calculator_9_plus_5.real.json` — тот же пятишаговый curriculum C→9→+→5→=,
JSON0.2, реальный app/version, реальные sem1 targets и source hashes. Оригинальный
паспорт не получает synthetic/native marker и не переписывается. Compile создаёт
тот же frozen LessonPlan/Step/ResultCheck с provenance SHA.

Existing Session/Engine/Executor принимают такой plan для **offline-rehearsal**,
только simulation=true/allow_input=false. Реальные действия и production native
execution отвергаются NATIVE_EXECUTION_GATE_CLOSED. Native result check пока UNKNOWN
без чтения и после guard/Stop; существующий synthetic typed14 путь не менялся.
Manual/UNKNOWN не становятся VERIFIED. Тот же Journal пишет реальный artifact origin,
provenance hash и отдельный execution_scope=offline-rehearsal, а не hard-coded synthetic.
Checkpoint/recovery остаются derived, без auto-resume, не повышают native UNKNOWN.

**Полный native урок ещё не включён.** Panel/IPC/legacy WindowsTarget сохранены;
они не запускают новый real JSON автоматически. Старый WindowsTarget.scan/read_state
читает Header/Expression и не используется для нового result probe. Before/after
выражения в JSON — существующие учебные данные, не разрешение читать выражение UI.
После независимого display evidence нужен отдельный review минимальной параметризации
existing native target/state preconditions и подключения этой же панели; второй
движок не нужен. Real structural passport blocker закрыт, live semantics/action gates открытыми не объявляются.

## Чтение только CalculatorResults

Подготовлен **одиночный исследовательский read**, не запуск урока и не проверка навыка.
Тот же owned worker/supervisor, Python3.14.10, timeout12s, Ctrl+C/Stop и cleanup своего
процесса; flash backend и MCP сервер не стартуют. UIA backend загружается только после
отдельного approved-one-result-read и fresh HostedCalculatorBinding.

Используются готовые public `CreatePropertyCondition/CreateAndCondition/Control.FindAll`
из установленного Windows-MCP0.9.1: запрос только внутри pinned root по
AutomationId=CalculatorResults AND ControlType=Text. Никакой выборки соседних контролов,
Header/Expression/history/memory и fallback на них. Только один результат; затем
ограниченная проверка metadata предков по точному locator OR и прежним owner guards.
API и TreeScope_Descendants изучены в исходниках установленной библиотеки без импорта UIA.

После ownership/visibility/focus проверки — **ровно один `control.Name` getter**.
Никаких Value/GetText/Invoke/клавиш. Locator query/ancestry budget2s, read freshness
≤250ms, guard до/после и native metadata revalidation после чтения. Missing/ambiguous/
offscreen/stale/foreign/version/Stop — отказ без повторов и без результата VERIFIED.
Сырой ответ принимается только как строка ≤160 символов и сохраняется только в
DISPLAY.private.json локально; REPORT исключает privateName, Journal его не получает.

Первый probe всегда **UNKNOWN**, reason=DISPLAY_SEMANTICS_AND_LOCALE_NOT_REVIEWED,
даже если в raw видна14. Locale und не превращается автоматически в ru-RU по виду
префикса. Закрытый pure parser для будущих reviewed en-US/ru-RU tested14/5/unknown,
но сейчас он не разблокирует native mastery. После review raw semantics будет
отдельное решение, достаточно ли evidence для bounded typed check/locale scope.

## Команды офлайн-подготовки

Из корня этой ветки, source остаётся в прежней локальной рабочей копии:

```powershell
& ../T-004/.venv/Scripts/python.exe -m calculator_tutor.real_passport --source ../T-008A-CALCULATOR/.local/calculator-structural-01 --reviewed-capture --out .local/calculator-real-bound-01
```

Эта offline-команда выполнена успешно: REAL_LESSON_BOUND_OFFLINE; создан validated
lesson.json и ATTESTATION.local.json. Attestation — локальная фиксация reviewed
пакета/manifest/provenance, не bearer-token разрешения Windows. Старый archival
session может быть expired: он доказывает согласованность исторических visits,
**не** используется как автоматическое разрешение runtime. Для runtime TTL не ослаблен.

## Следующее реальное испытание — только после review и отдельного согласия

1. Разрешение только на один scoped result Name read и metadata корня/предков для
   revalidation/точного поиска. Ни кнопки урока, ни демонстрация/панель не запускаются.
2. Офлайн проверить fresh runtime session. Если прежний proof/session TTL1h истёк
   либо окно менялось, STOP: запросить отдельное разрешение одного metadata-only
   renewal PR27, без повторных OR captures. Не менять mtime и не продлевать session.
   После разрешённого renewal создать fresh session прежним calculator-session CLI;
   archived source с двумя visits остаётся прежним.
3. Владелец вручную готовит14 (C→9→+→5→=) в одном штатном Calculator. Это действие
   владельца, не автоматизация. Отдельный сигнал,10s на ручное переключение. Команда
   ниже предполагает ещё действующую прежнюю session; если она expired — не запускать:

```powershell
& ../T-004/.venv/Scripts/python.exe -m calculator_tutor.real_passport --source ../T-008A-CALCULATOR/.local/calculator-structural-01 --reviewed-capture --approved-one-result-read --runtime-session ../T-008A-CALCULATOR/.local/calculator-structural-01/session.json --out .local/calculator-result-probe-01
```

При fresh replacement session заменить только runtime-session на согласованный
локальный путь. Папка out новая; code при отказе закрытый, raw exceptions не выводятся.
Эта live-команда **не исполнялась**. Worker readback содержит raw только в локальном
IPC; публичный REPORT не содержит Name. После одного read — STOP, локальный review
формата и передача только обезличенного результата архитектору, без auto-enable урока.

## Тесты и ограничения

Python3.12.4: **225 тестов,224 pass,1 real process skipped**. Python3.14.10: **84/84**
portable subset. 10 новых synthetic tests: allowlist/provenance/manifest/four files/
session/version/sem1 substitution, origin flip, immutable plan, existing Engine+
Journal/Stop with UNKNOWN/no input, private IPC, missing/ambiguous/offscreen/wrong path,
stale/focus/deadline/Stop, exact one Name getter и no neighbor data. Test trust anchors
заменены только для синтетической CI-фикстуры; реальные raw файлы не внесены в tests.
Production anchors отдельно проверены фактической offline-командой выше.

Результат не выдаётся за работающий live native урок: нужна независимая семантика
display и отдельное согласование действий/интеграции панели. Ничего не установлено,
новых реальных UIA/native calls не было, PR не merged. Контрольная точка — review.
