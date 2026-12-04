# T-008A.2 — статические имена, меню, диалоги и повторные контексты

2026-12-04. Основание: [решение главного разработчика в Issue #13](https://github.com/yashynvalerii-dev/ai-assistant-desktop/issues/13#issuecomment-7405562659). Это подготовленная реализация и синтетические проверки, **не новый живой Object Repository**. Старый пакет notepad-author-02 и ветка PR #14 не изменены. До оценки качества нового пакета T-007/T-008B не начинаются. Учебник создаёт ChatGPT.

## Переиспользование и source audit

Нового сканера/renderer/движка обучения нет. `scan.collect` получил необязательный annotation callback; без него старый структурный режим не читает Name. Повторно используются `Binding`, `Provider`, MTA loader, process supervisor/Stop/timeout, строгий parser/ZIP и исходная побайтная `Passport Builder.build`. Новые слои — политика статических строк, проверка owned context, объединение визитов и CLI.

Публичный API установленного pinned Windows-MCP 0.9.1: ControlFromHandle, first-child/next-sibling, GetPropertyValue; `Name` только в отдельном SemanticProvider после policy checks. Прочитаны исходные controls/enums. Availability дополнены ExpandCollapse (30028), Toggle (30041), Scroll (30034), Window (30044), RangeValue (30033). Значения/методы действий этих паттернов не вызываются. AcceleratorKey/AccessKey читаются только у уже одобренной статической команды при `readShortcut=true`. Никаких GetText/DocumentRange/Value/HelpText/clipboard/screenshots/Invoke/SetFocus. Готовый MSAA Name не обходит privacy policy; автоматического fallback на desktop/MSAA нет. Установки и live source probes не выполнялись.

## Privacy policy: deny by default

Импорт политики сам ничего не исполняет. `policy-init` создаёт **черновик**: подтверждения false, nameRules пустые. Команда не позволяет автоматически согласовать реальные названия или context class.

Разрешены только MenuItem/MenuBar/Button/CheckBox/RadioButton; Text — только с непустым ID и отдельным staticLabelConfirmed. Window/TitleBar/Document/Edit/StatusBar/ListItem/TreeItem и другие динамические типы никогда не читают Name. Password ветви по-прежнему исключаются до чтения идентификаторов. Offscreen имена не читаются. Не следует разрешать Text в About для полей владельца лицензии/регистрации и подобных динамических сведений.

Правило задаёт точный тип, AutomationId/class при наличии и структурный родитель. Name запрашивается только после совпадения с одним правилом. Для пяти главных меню без AutomationId разрешён ограниченный селектор дочерних MenuItem проверенного MenuBar с конкретным ID. Для других команд без ID нужно отдельное `noDynamicCommandsConfirmed=true` и `directChildrenOnly=true` в menu-контексте. Это утверждение владельца об отсутствии динамических/недавних элементов в этой конкретной области; его нельзя ставить для меню с недавними файлами/личными названиями. При невозможности доказать статичность — `NAME_SCOPE_UNPROVEN`, не расширять правило на весь subtree.

Чтение Name само по себе нельзя проверить по значению до его получения. Поэтому гарантия достигается предварительным ограничением типов/селекторов/подтверждённого статического контекста и exact allowlist: неожиданная строка не сохраняется даже в capture. Path/URL/email/control/bidi-подобные значения отбрасываются; неизвестные labels и зависимые локаторы исключаются. Если родитель явно отклонён, имена его потомков не запрашиваются. Это не автоматический классификатор личных данных: scope и все retained строки требуют локального просмотра.

Оригинальный одобренный Name сохраняется для locator; NFC-нормализованный authorName — для автора. `&`/экранированное `&&` разбираются; `_` только при явном underscoreAccelerators. Shortcut после tab/отдельные AccessKey/AcceleratorKey хранятся отдельно, только при безопасном формате. Переводы не генерируются. Разделены observed approved label, human-confirmed meaning (по отдельному флагу, default false) и tested action (всегда false).

Пример **синтетического** правила, который нужно заменить действительными подтверждёнными UIA строками. Это не готовый allowlist Блокнота:

```json
{
  "selector": {"type":"MenuItem","automationId":null,"className":null,"parentType":"MenuBar","parentAutomationId":"MenuBar","directChildrenOnly":false},
  "allowedNames":["&SYNTHETIC_COMMAND"],
  "meaningConfirmed":false,
  "underscoreAccelerators":false,
  "readShortcut":false,
  "staticLabelConfirmed":false,
  "noDynamicCommandsConfirmed":false
}
```

null в селекторе означает «не ограничивать этим свойством», пустая строка — именно наблюдённое отсутствие значения. Перекрывающиеся правила отказывают в Name; Name неизвестного объекта не читается для подбора подходящего правила. Реальные raw captions, включая accelerator/tab если есть, подтверждаются владельцем, не выдумываются по переводу. Если exact Name отличается от разрешённого, он остаётся неизвестным; согласовать более точный allowlist и повторить пару данного контекста отдельным разрешённым проходом.

## Окна и контексты

Привязка новой private session: одно вручную активированное пустое главное окно, executable/PID/create-time/HWND. Main остаётся тем же до окончания session. Session содержит локальные native IDs/путь и **не экспортируется**. Срок начала capture — не более часа после bind, максимум 32 попытки (включая ошибки), lock от параллельных capture. На каждом визите старые guards identity/visibility/foreground/geometry сохраняются.

Popup/dialog должны быть отдельным top-level HWND: тот же pinned процесс/exe/create-time, проверенная GW_OWNER chain до main, конкретный rootClass из политики. Каждый owner link принадлежит тому же процессу. Для dialog foreground строго сам dialog. Для menu допускается только foreground pinned main или выбранного popup, что соответствует native menu mode; начальный foreground и owner chain фиксируются на весь визит, их изменение отменяет сбор. Это явная проверка declared owner, не правило «любое окно того же PID».

`--owned-popup` рассматривает только окна потоков pinned процесса (не desktop tree): максимум 64 потока/256 проверок native окон/2 с/16 candidates. Требуется один доказанный кандидат. `owned-list` выводит native handles только доказанных owned окон локально, без заголовков/Name/UIA; для явно выбранного варианта есть `--hwnd`. Нельзя выбирать «первый подходящий» по индексу. При множественных/устаревших HWND и неизвестной принадлежности — отказ.

**Честный blocker:** некоторые popup providers могут не давать native GW_OWNER связи или separate HWND, либо указывать другой процесс. Эта версия не ослабляет guards и не исследует desktop для обхода: такой контекст unsupported. Native-only ownership proof не подменяется одним совпадением PID. Поддержка конкретных popup/rootClass ещё не подтверждена live; кандидаты #32768/#32770 в draft — не наблюдения.

Базовый список на согласование: main; пять меню File/Edit/Format/View/Help **по фактическим названиям локали**; имеющиеся вложенные меню (отдельный context и parent/trigger/return); Find, Replace, Go To, Font, About — только если доступны в пустом документе. Недоступные команды/диалоги не включать через изменение документа/настроек: записать reason. Open/Save/Save As и списки недавних файлов исключены из первого расширенного исследования. Настройки Font/Format/Word Wrap не менять и не применять; dialog только открыть/осмотреть/закрыть вручную через Cancel/крестик. About dynamic labels не читать.

Parent/trigger/return — человеческое описание навигации, не доказанная OS-owner chain и не команды для выполнения. Draft предлагает logical IDs; владелец подтверждает действительные связи и классы. Не открывать меню или dialog программно. Если rootClass не совпал, остановиться, а не угадывать по Window.Name (который запрещён).

## Два визита и форматы

Каждый вызов capture делает **один** bounded snapshot: прежние 512 nodes/12 levels/2 с между вызовами, отдельный worker максимум 12 с. Два визита контекста — независимые команды: сначала открыть/снять; закрыть и заново открыть вручную; второй capture с `--confirm-reopened`. Для main второй визит — после выхода из другого согласованного контекста, не закрывать/переоткрывать документ. Reopen evidence = human_confirmed, не автоматический мониторинг меню. Два последовательных снимка одного открытия не выдаются за проверку reopen. Capture поддерживает 32 попытки/16 пар; суммарные visits до 8 MB, baseline reader до 8 MB и суммарный экспорт до 8 MB, 16 contexts, 32 visits. Отдельный собственный supervisor/cleanup переиспользован.

Политика `label-policy-1`: contexts с kind/parent/trigger/returnTo/relationConfirmed/staticContextConfirmed/rootClass/nameRules. Подтверждения должны быть bool; циклы родителей/неизвестные контексты/небезопасные rules отвергаются. До 64 KB и 64 rules на context.

Private visit `context-visit-1`: contextId, context policy evidence/hash, application, snapshot/coverage, случайные visitId/sessionId, reopenedConfirmed, scannerVersion. Он не передаётся автору. Два визита должны иметь разные visitId, одну session, одну политику внутри пары и порядок first/reopened. Различающиеся file versions/app IDs запрещают merge; различия UIA locale сохраняются по контексту, общий locale остаётся und/unknown.

Предложение author passport **0.3** для review, semanticLocatorVersion=1. Сохранены исходный catalog/legacy structural keys, добавлены contexts/objects. Семантический key — SHA256 от version/context/type/AutomationId/class/approved Name/ancestor chain. Порядок обхода, индексы и координаты не входят в identity. Оригинальный Name сохранён в locator; normalized label не подменяет его. Duplicate/collision → ambiguous/error. `uniqueAcrossVisits` требует полного обхода и кратности 1 в обоих визитах; при truncation/скрытых ветвях — unknown. Устойчивые счётчики не означают уникальности, action/meaning не повышаются автоматически. Изменения label evidence и отклонённые ancestor исключают locatorCandidate. Поля parent/trigger/return human-confirmed, не executable actions.

Baseline v0.2 читается только через проверенный export/manifest; legacy keys сравниваются для main, editor кандидаты проверяются на сохранение уникальности (в реальном baseline это Document/15). Старые capture-1 не мигрируются в «снимки с именами»: явно отклоняются новой CLI. Старый структурный CLI остаётся отдельным; старые файлы не переписываются.

Экспорт: ровно passport.json, ai_reference.md, manifest.json, REPORT.txt. Карта контекстов содержит реальные одобренные labels/locators/evidence; отчёт — baseline delta, coverage и unique/ambiguous/unknown по context, excluded labels, missing contexts/reasons, blocked command candidates. plannedLabelsNotObserved — только ожидания политики, не наблюдённые команды/переводы. Hashes считаются после privacy filtering по точным байтам. `verify` проверяет integrity, не подлинность/права/исполнение. Новый passport не объявляется форматом учебника.

## Подготовка без GUI — можно выполнить сейчас

Из корня worktree T-008A2:

```powershell
python -B -m object_repository.context_cli policy-init --out '.local\notepad-a2-policy.DRAFT.json'
```

Создать отдельную reviewed policy из draft: подтвердить план/связи и статические области, заполнить nameRules фактическими разрешёнными строками. Не копировать синтетическую подпись в реальный allowlist. Строки с путями/недавними документами не разрешать. Не утверждать meaningConfirmed лишь потому, что строка прочитана. Удалённые из плана контексты явно перечислить в отчёте; недоступные запланированные контексты оставить с reason.

```powershell
python -B -m object_repository.context_cli policy-check '.local\notepad-a2-policy.json'
```

Без заполненной и согласованной policy новая версия не готова к осмысленному чтению Name. Пустые nameRules гарантируют отсутствие Name reads, но не полноценный семантический паспорт. Политика и точный список контекстов должны быть проверены перед новым live-разрешением.

## Команды будущего исследования — только после отдельного разрешения

Используется уже установленная соседняя Python 3.14.10 venv. CLI сам Notepad/меню/диалоги не открывает и не активирует окна. В течение delay владелец сам активирует заявленный контекст.

```powershell
$py = '..\T-004\.venv\Scripts\python.exe'
# Вручную открыть пустой Notepad и активировать его за 10 секунд.
& $py -B -m object_repository.context_cli bind --approved-readonly --confirm-empty-document --expected-exe "$env:WINDIR\System32\notepad.exe" --delay 10 --out '.local\notepad-a2-session.json'
# Main, первый визит.
& $py -B -m object_repository.context_cli capture --session '.local\notepad-a2-session.json' --policy '.local\notepad-a2-policy.json' --context main --foreground --confirm-context --approved-readonly --approved-static-names --confirm-empty-document --delay 10 --out '.local\a2-visits\main-1'
```

Для main-2 вручную вернуться из другого согласованного контекста; та же capture-команда с `--confirm-reopened` и новым out `main-2`. Для каждого menu/dialog владелец открывает его вручную. Пример первого/второго визита **одного** меню:

```powershell
& $py -B -m object_repository.context_cli capture --session '.local\notepad-a2-session.json' --policy '.local\notepad-a2-policy.json' --context menu-file --owned-popup --confirm-context --approved-readonly --approved-static-names --confirm-empty-document --delay 10 --out '.local\a2-visits\menu-file-1'
# Закрыть меню и заново открыть то же вручную, без выбора команды.
& $py -B -m object_repository.context_cli capture --session '.local\notepad-a2-session.json' --policy '.local\notepad-a2-policy.json' --context menu-file --owned-popup --confirm-context --approved-readonly --approved-static-names --confirm-empty-document --confirm-reopened --delay 10 --out '.local\a2-visits\menu-file-2'
```

Идентично по согласованному списку: menu-edit/format/view/help, объявленные submenu, dialog-find/replace/goto/font/about. Для dialog допускается `--foreground` вместо owned-popup, если сам dialog активен; owner proof остаётся обязательным. Вложенное меню — собственный context, не индекс объекта. При неединственном popup только локальная диагностика:

```powershell
& $py -B -m object_repository.context_cli owned-list --session '.local\notepad-a2-session.json' --policy '.local\notepad-a2-policy.json' --context menu-file --approved-readonly --confirm-empty-document --delay 10
```

Это private HWND metadata только pinned приложения, не отправлять в GitHub. Вместо owned-popup можно передать явно выбранный актуальный `--hwnd <число>`; owner/foreground/class guards не меняются. Устаревший handle, неясный parent или нулевая owner chain → unsupported, не повторять вслепую. Если различение/прочтение требует взаимодействия с другими приложениями, дополнительной установки или выхода за согласованный scope — остановиться.

## Локальный просмотр и итоговый merge

```powershell
python -B -m object_repository.context_cli preview '.local\a2-visits\main-1\capture.json'
```

Просмотреть REVIEW.txt **каждого** визита: retained names, shortcuts, identifiers и relations. Не передавать эти private файлы/сессию/политику в публичный GitHub. Unknown strings не сохранены; диагностировать их по reason/ручному интерфейсу в рамках нового scope, не включать произвольные provider messages.

Список unavailable контекстов (например `.local\a2-unsupported.json`) — JSON dict contextId → code из OWNER_CHAIN_UNPROVEN/CONTEXT_NOT_AVAILABLE/NAME_SCOPE_UNPROVEN/NOT_OPENED/OUT_OF_SCOPE/PROVIDER_UNSUPPORTED/TRUNCATED, без личных строк. Выходной author каталог новый, не overwrite:

```powershell
# Порядок first, reopened внутри каждого контекста обязателен.
$visits = Get-ChildItem -LiteralPath '.local\a2-visits' -Directory | Sort-Object Name | ForEach-Object { Join-Path $_.FullName 'capture.json' }
python -B -m object_repository.context_cli merge --visits $visits --policy '.local\notepad-a2-policy.json' --baseline-export '..\T-008A\.local\notepad-author-02' --unsupported '.local\a2-unsupported.json' --reviewed-labels-and-identifiers --out '.local\notepad-author-a2-01'
python -B -m object_repository.context_cli verify '.local\notepad-author-a2-01'
```

Если unsupported-файл не нужен, убрать соответствующий аргумент. Missing плановые контексты всё равно попадут в coverage как NOT_OPENED. Для диалогов/пунктов, недоступных в пустом документе, не вводить текст и не менять настройки ради включения команды. Недостающие пары не смешивать со старыми capture-1.

До передачи автору проверить: main editor baseline остаётся unique; пять фактических main menu names различимы либо указан blocker; у каждого доступного безопасного контекста есть пара reopened snapshots и перечень команд; gaps/unknown/truncation не скрыты. Не требовать нулевой ambiguity любой ценой. Только после нового пакета главный разработчик решает, достаточна ли полнота.

## Тесты и разрешения

Синтетические fixtures: Unicode/accelerators/shortcut, запрет dynamic/private Name, exact static allowlist, чужой popup/dialog/owner cycle/stale focus, повторные names/IDs, пять меню при изменении порядка, reopen, truncation без ложной unique, baseline v0.2/editor, dependent locator exclusion, manifest tamper, old schema reject, session TTL/лимит/lock, отсутствие action/text calls. Старый Collector/Builder/экспорт и T-006 покрыты общей регрессией. Новые live Name/контексты не исследовались.

Нужно новое согласие владельца на фактическую policy, точный список контекстов, условное чтение Name/command keys, native bind/owned-list и пары reopened snapshots. Ранее разрешённые два структурных снимка main **не распространяются** на это исследование. Input, clipboard, screenshots, Open/Save dialogs, изменение документа/настроек, установки, merge и переход к T-007/T-008B этим PR не разрешаются.

Итог автоматических проверок: Python 3.12 — 159 тестов (158 успешно, один worker-only integration пропущен); Python 3.14.10 — 25/25 новых context tests и 19/19 baseline Object Repository tests. Проверены offline CLI preview/merge/verify, source API и help; live bind/capture/owned-list/Name reads не запускались. Policy SHA256 фиксируется до worker, изменение файла после проверки блокирует capture. Новых установок и следующих этапов нет.

## Дополнение Scanner 0.2.1
Универсальный kind=view, строгие статические Ribbon rules и отдельные preliminary/final budgets описаны в [T008A2_EMBEDDED_VIEWS.md](T008A2_EMBEDDED_VIEWS.md). Старые session2/visits0.2.0 сохраняются; live view требует version-pinned session3 и доказанный root. Это отдельный кодовый PR на PR15, без live Paint и без изменения прежних результатов.
