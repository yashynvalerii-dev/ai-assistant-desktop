# T-008A.2 — hosted Calculator в существующем Scanner

2026-12-05. Основание: [решение Issue13](https://github.com/yashynvalerii-dev/ai-assistant-desktop/issues/13#issuecomment-7437350788)
и [реальный metadata-only REPORT PR27](https://github.com/yashynvalerii-dev/ai-assistant-desktop/pull/27#issuecomment-7437338139).
Отдельная ветка `codex/t-008a-calculator-hosted` поверх PR27/head60c4fa20.
**OFFLINE ONLY: реальные UIA/Windows API/Calculator/GUI сейчас не запускались.**

## Реализация и границы

Подтверждённый профиль: hosted ApplicationFrameWindow → System32/ApplicationFrameHost
→ Microsoft.WindowsCalculator; file/package версии **11.2607.0.0**. Используется
полный сохранённый локальный metadata.private.json, не только публичный REPORT.
Строгий валидатор проверен на этом сохранённом JSON офлайн, без native вызовов;
HWND/PID/пути никуда не печатались. Новые идентификаторы целей не придумывались.

- `contexts.calculator_session` — offline CLI pinning reviewed file/hash. Исходный
  proof связывается каноническим SHA с той же сессией; expectedExe — **приложение**,
  root PID/create-time — **host**, app PID/create-time/exe — отдельные поля proof.
  Исходный файл не изменяется. TTL1h отсчитывается от mtime сохранённого metadata,
  а не от создания очередной session. Calculator session допускает максимум2 visits.
- `HostedCalculatorBinding` расширяет существующий ContextBinding для main, только
  точной политики `examples/calculator_structural_policy.json`, nameRules=[];
  popup/dialog/другой HWND/дополнительные контексты или labels отклоняются до UIA.
- До загрузки UIA и после collect переиспользуется metadata preflight PR27:
  live foreground/root/owner/class, canonical host/app exe/create-time, OS package
  family/full name, app file+package version и bounded child membership должны точно
  совпасть с reviewed proof. Даже другой PID того же package не принимается.
  Переиспользованный preflight получил optional expected_root: при потере фокуса
  проверка не следует за новым foreground и не читает metadata постороннего окна.
- Во время обхода существующий guard проверяет foreground, root/owner/class, обе
  process identities/create-times/exe и неизменную геометрию текущего visit.
  Версии/package/child membership дополнительно сверяются до и после всего обхода.
  По изменению — STOP, без нового pinning/fallback/автоматического повтора.
- Existing Provider направляет owner check в hosted binding **только для его точного
  типа**; обычный strict same-PID путь Notepad/Paint сохраняется. UIA PID допустимы
  только два из конкретного proof. Для nonzero native HWND проверяются GA_ROOT и
  соответствие native PID UIA PID. Для каждого объекта, включая virtual HWND0,
  GetParentControl должен привести к точному root HWND/host PID: ≤12 переходов,
  дополнительный локальный budget200ms. Другой root при том же app PID отвергается.
- Сам collector, ≤512 nodes/depth12/2s, supervisor12s/Stop/own-worker cleanup,
  semantic exporter и общий Passport Builder не заменялись. Формат visit и OR0.3
  сохранён; расширена только приватная session с явным Calculator proof.
  Никаких новых Scanner/платформ/произвольных списков PID.

SHA и review-флаг — привязка локального артефакта, **не подпись/аутентификация Windows**.
Сам JSON, даже с верным hash, не авторизует чужой процесс: реальное доказательство
повторно проверяется штатным native API до UIA и после обхода. Угроза произвольного
изменения кода/доверенных файлов недоверенным локальным процессом здесь не решается.

Известные ограничения: этот exact profile, два процесса и прежнее множество child
HWND; изменившийся child HWND тоже даёт отказ. Реальная совместимость UIA ancestry
ещё неизвестна: если root/provider PID не соответствует доказанной native связи,
проверка остановится. Дополнительные ancestry/identity запросы могут исчерпать 2s:
лимит не увеличен. Между visits нельзя закрывать/переоткрывать Calculator, менять
layout/режим/размер или открывать панели. Геометрия pin-ится в каждом visit и проверяется
внутри него; global session не выдаёт разрешения на перенос окна между visits.

## Что не читается

Name/Value/Text/WindowText, Culture, содержимое дисплея/Header/Expression/истории,
clipboard, screenshot, координаты для действий. Никаких Invoke/кликов/клавиш/активации.
Чтение булевой **доступности** существующих patterns Text/Value в collect остаётся
метаданными, а не получением Text/Value. nameRules=[] принудительно проверяется.
OR app metadata берётся из доказанного **app**, не из версии host; locale остаётся
`und/unknown`. Такая локаль допустима схемой OR0.3 и не объявляется языком интерфейса.
Native lesson/результат14/снятие synthetic gate в этот PR не входят.

## Процедура будущих двух структурных снимков — пока не запускать

Нужно отдельное согласие владельца на **два** main visits одного вручную активированного
пустого Calculator и чтение структурных соседей в пределах512 nodes, а также на
native before/after revalidation profile PR27 (child HWND/PID≤32). Это не повторное
общее исследование, а owner guard конкретного capture. Без permission не выполнять.

1. Review этого PR. Проверить, что сохранённый metadata proof ещё в TTL1h и Calculator
   не закрывался. Если expired/изменился — STOP. Новый metadata-only preflight требует
   нового отдельного разрешения; существующий отчёт не перезаписывать, mtime не менять.
2. Офлайн проверить hash/содержимое identity/proof, policy; создать новую приватную
   session из source proof. Команды из корня этой ветки, существующим Python3.14.10:

```powershell
$Py = (Resolve-Path ../T-004/.venv/Scripts/python.exe).Path
$Meta = (Resolve-Path ../T-006-METADATA/.local/calculator-metadata-01/metadata.private.json).Path
$Sha = (Get-FileHash -LiteralPath $Meta -Algorithm SHA256).Hash.ToLowerInvariant()
$Run = '.local/calculator-structural-01'
$Policy = 'examples/calculator_structural_policy.json'
& $Py -m object_repository.context_cli policy-check $Policy
& $Py -m object_repository.context_cli calculator-session --metadata $Meta --reviewed-sha256 $Sha --reviewed-calculator-metadata --out "$Run/session.json"
```

Просмотр proof/его SHA должен быть выполнен локально до review-флага, сам флаг не
заменяет проверку. При expired/ошибке session не создаётся; не идти к capture.

3. Владелец вручную держит обычный Calculator с0, пустой историей/памятью и закрытыми
   панелями. Сам Scanner режим/0 не читает и это ручное подтверждение.
   Отдельный сигнал, 10s на переключение, **одна** команда:

```powershell
& $Py -m object_repository.context_cli capture --session "$Run/session.json" --policy $Policy --context main --foreground --confirm-context --approved-static-names --approved-readonly --confirm-empty-document --delay 10 --out "$Run/visit1"
```

Флаг approved-static-names требуется старым CLI, но не разрешает никакого Name:
политика пуста и точный hosted gate отвергает непустую. Проверить exit code/coverage
и безопасный итог; по любой ошибке STOP, не расходовать вторую попытку автоматически.

4. Отдельное подтверждение возвращения в чат, затем второй сигнал и ручной повторный
   визит того же окна. Не relaunch: confirm-reopened означает независимый визит main.

```powershell
& $Py -m object_repository.context_cli capture --session "$Run/session.json" --policy $Policy --context main --foreground --confirm-context --approved-static-names --approved-readonly --confirm-empty-document --confirm-reopened --delay 10 --out "$Run/visit2"
```

5. Только offline review обеих проекций/REVIEW, session/app/version/policy/TTL/полноты,
   отсутствие labels/личных сведений, уникальность и repeatability. Не соединять
   разные session и не обрезать дерево ради мнимой uniqueness. Затем прежний Builder:

```powershell
& $Py -m object_repository.context_cli merge --visits "$Run/visit1/capture.json" "$Run/visit2/capture.json" --policy $Policy --reviewed-labels-and-identifiers --out "$Run/author"
& $Py -m object_repository.context_cli verify "$Run/author"
```

Исходные proof/session/capture/REVIEW остаются локально. Публично только обезличенный
отчёт; перед передачей author files проверить identifiers/classes/версии отдельно.
В будущем из принятого полного контекста выбрать шесть точных sem1 целей C,9,+,5,=,
дисплей. Если смысл/структура неоднозначны, отметить UNKNOWN, не угадывать по порядку
или координатам. Пока не объявлять паспорт полученным или шесть целей доказанными.

## Офлайн-проверка

Переиспользован реальный API `Control.GetParentControl` установленного windows_mcp.uia
0.9.1 (controls.py); исходник прочитан без импорта backend. Новые synthetic tests
проверяют root+app/virtual ancestry, same app PID другого окна, чужой PID, cycle/deadline,
смену foreground/geometry/create-time/exe/package/version/child PID, stale/missing/
подменённый proof и hash, bool PID, names/dialog/other HWND, третью попытку, отказ после
обхода и два fake visits→existing Builder OR0.3 без доступа к Name/Value/Culture.
Итог: Python3.12.4 — **215 тестов,214 pass,1 real process test исключён**;
Python3.14.10 — **74/74** portable subset; 11 новых синтетических методов.
На промежуточном прогоне устранена флуктуация timestamps тестового файла Windows:
reviewed fixture получил фиксированную прошедшую дату, TTL guard не ослаблялся.
Коммит фиксируется в PR; запускатель запрещает реальные
DLL/GUI/process constructors. Старые материалы Notepad/Calculator не изменены.
Контрольная точка: review, затем отдельное разрешение двух live visits.
