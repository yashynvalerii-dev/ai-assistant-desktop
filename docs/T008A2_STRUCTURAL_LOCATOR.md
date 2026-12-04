# T-008A.2 — контроль диагностики и offline Structural Locator

2026-12-04. План/критерии до кода: [Issue13 comment7415508852](https://github.com/yashynvalerii-dev/ai-assistant-desktop/issues/13#issuecomment-7415508852). Отдельная ветка `codex/t-008a2-structural-locator` поверх PR19 head511801e. Не объединять PR19/18 и не запускать новый live без разрешения.

## Контроль диагностики PR19

9/9 diagnostic tests, policy-check/dry-run успешны. Fixed version10.0.19041.746 и identity path/hash/size/mtime совпали; исходная Paint policy canonical SHA2564cfa6919359986143d1a09947a18a69ac25dd60df1ad2506335ab240373f1e01, все16 nameRules пустые. Guard исходного Scanner не изменялся.

Старая сессия ещё укладывалась в TTL при preflight, но её menu-select попытка уже израсходована. Отдельно разрешённый повтор проведён в новой pinned session с уменьшенным бюджетом2 (main + один menu-select); старая не продлевалась/не редактировалась. Новый main:74 nodes, truncated=false/excludedPasswordBranches=0, Names0.

Единственная контрольная попытка menu-select: **CAPTURE_FAILED:MAIN_CONTEXT_NOT_FOREGROUND:binding:0**, exit2. При проверке binding foreground HWND не совпадал с pinned main HWND; UIA traversal проблемного контекста не начался. Снимок menu-select не сохранён. Источник foreground не запрашивался; отдельный popup Paint или другое приложение не объявляются доказанными. Это причина текущего отказа на уровне guard, не восстановленная причина прежней VALUEERROR.

После ошибки live немедленно остановлен, повторов нет; новая session2/2, final0, Names0. Новый main/report/raw/session хранятся отдельно, старые3 capture и остальные private материалы неизменны по контрольным хешам; разные сессии не объединялись в паспорт. [Обезличенный отчёт в PR19](https://github.com/yashynvalerii-dev/ai-assistant-desktop/pull/19#issuecomment-7415493551). Ввода, рисования, изменения настроек, чтения холста/clipboard/screenshots, установок и merge нет.

## Реализация

Развивается существующий Scanner, не отдельный Paint scanner. `structural_locator.py` — чистый matcher без импорта backend/native API и без действий. `semantics.py` валидирует новый additive viewRoot; `contexts.collect_context` переиспользует прежний collect и guard/deadline. `context_export` переиспользует прежний Passport Builder (тот же source hash) и формат Object Repository0.3. Никаких новых библиотек: stdlib и прежние Scanner contracts. Прежние windows.py/scan.py, Binding/ContextBinding identity/foreground/owner/version checks, budgets/TTL/depth/node/worker limits, actual Paint policy не менялись.

Новая семантическая версия Scanner0.2.2 принимает прежние visits0.2.0/0.2.1; точные старые viewRoot работают как раньше. Новую alternative viewRoot понимает0.2.2; это не гарантия чтения нового locator старыми программами. Policy schema label-policy-1/visit schema/context session/OR0.3 сохранены; поддержка явно определяется locatorVersion. Старые исходные Notepad/Calculator результаты не меняются.

`viewRoot.locatorVersion="structural-1"`; остальные поля строго ancestorChain, target, children. Никаких дополнительных неизвестных полей. ancestorChain задаёт точную цепочку непосредственных предков от Window с подтверждённым rootClass до родителя цели, максимум12. Каждый сегмент независимо имеет ровно одно совпадение среди непосредственных детей текущего предка (первый — сам корень), enabled и visible. Нельзя пропускать уровни или брать первый из нескольких предков, даже если ниже одного из них есть подходящая цель.

Каждый features содержит ровно type/automationId/className/patterns. Пустая строка означает точное пустое свойство, не wildcard. IDs/classes проходят прежний безопасный IDENTIFIER/SENSITIVE фильтр; runtime Afx classes отвергаются. Pattern keys — только существующие10 PATTERNS, значения policy — bool; неизвестное/None evidence не считается False. Это только availability, без обращения к свойствам Text/Value или выполнения pattern methods.

Цель ограничена Tab/TabItem/Group/ToolBar/Button/SplitButton/CheckBox/RadioButton/MenuItem. Pane/Canvas/Document/Edit/Text/ListItem/Custom целями не принимаются; холст MSPaintView не становится Ribbon anchor. Ancestor Pane допустим как структурный контейнер, без чтения содержимого.

children — точный неупорядоченный multiset features непосредственных детей с count1..32, всего≤32 детей/групп; описание≤8192bytes в рамках прежних policy64KiB. Суммарная форма дерева/scan лимиты остаются512/depth12. Каждый наблюдённый child соответствует ровно одной группе; пересекающиеся описания отвергаются при сопоставлении. Изменение порядка siblings не меняет результат. Цель выбирается только при ровно одном полном совпадении всей совокупности признаков; disabled/offscreen совпадения не используются как запасной вариант. Дополнительные поля/индекс/координаты/RuntimeId/Name не принимаются.

Полнота проверяется для всего собранного дерева: hidden/truncated/password branches приводят к отказу. Текущий session guard и исходный deadline проверяются во время структурного сопоставления; новое разрешение для native чтений не создаётся. Старый runtime token нигде не сохраняется и не используется. По-прежнему нужен свежий сбор в текущей pinned session. Новый locator работает только внутри подтверждённого main window; предполагаемый detached menu не переводится в другой kind и main foreground guard не ослабляется.

Для structural view все nameRules обязаны быть пустыми, view_scope не даёт разрешения читать Name, exported label evidence обязано оставаться not_requested. Нельзя подкладывать approved/unapproved label payload под структурный anchor. Этот вид locator не даёт прав ни на действие, ни на чтение названий. Рабочие команды будущего урока и интерпретация смысла пока не реализованы.

## Повторяемость и Builder

Существующий экспорт принимает ровно два final visits/context, first/reopened=[false,true], единые policy/session/app-version и обязательную пару main. Каждый из двух visits заново проходит uniqueness/chain/fingerprint/completeness checks. Изменившиеся выбранные structural features не выдаются за стабильную пару; preliminary вообще не экспортируется как final. Новая context metadata: presenceEvidence=unique_reopened_structural_description, visits2/samePolicy/sameSession/reopened=true, semanticMeaningConfirmed=false/actionTested=false.

Это повторяемость только заданных признаков, не всей UI и не смысла элемента; ручное reopen подтверждение остаётся человеческим evidence. Неразличимые TabItems/кнопки остаются неоднозначными; нет гарантии, что конкретный Paint provider даст достаточную структуру. Общие legacy object rows и их неоднозначность Builder сохраняются: новый context anchor не превращает одинаковые безымянные команды в разные уверенные locators. Динамические состояния вне выбранного evidence не объявляются изученными.

Реальных structural policy для Paint в этом PR нет: селекторы из одного предварительного визита не выдумывались. Примеры/fixtures в tests используют только SyntheticWindow/SyntheticRibbon. RuntimeId/SelectionItem.IsSelected, предложенные ранее как возможное дополнительное evidence, не добавлены в native сбор на этом этапе.

## Тесты

16 новых synthetic test methods: уникальные ID-less признаки и независимость от порядка; полноценный reopened export0.3; duplicate targets/ancestors; wrong parent/type/class/depth; unknown/changed pattern availability; missing/extra/changed/overlapping child fingerprint; hidden/password/truncated/invisible/disabled; owner/foreground/version/TTL/geometry/deadline guard propagation; private/action/Name/RuntimeId/order/coordinates fields; bounds/type/unknown-pattern/duplicate rules; запрет labels/подложенного evidence; rootClass; changed reopen/mixed session/policy/preliminary/not-reopened; отсутствие native/action imports. Новые безопасные guard codes включены в закрытый diagnostics allowlist и проверяются прежним AST regression test.

Проверки:

```powershell
python -B -m unittest discover -s tests -q
& '..\T-004\.venv\Scripts\python.exe' -B -m unittest discover -s tests -p 'test_object_repository*.py' -q
```

Python3.12.4:220 tests,219pass/1skip; Python3.14.10:95/95 Scanner tests pass. Включены все прежние diagnostics/Stop/timeout/T006/Builder tests; собственный фиктивный worker тестируется без GUI/UIA. Доступ к TemporaryDirectory требовал штатного sandbox tool approval, ограничения Scanner ради тестов не менялись.

## Следующий gate

Review отдельного offline PR и качества контракта архитектором. Перед любым новым live требуется отдельное решение владельца: конкретная reviewed structural policy, exe/version, контексты/бюджет и ручная подготовка. Текущий результат не разрешает финальное сканирование и не доказывает live совместимость Locator. Самопроизвольного переключения окон, повторов menu-select, установки, merge или перехода к Validator/Runner нет.
