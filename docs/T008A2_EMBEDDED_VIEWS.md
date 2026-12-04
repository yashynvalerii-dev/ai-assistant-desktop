# T-008A.2 — встроенные view-контексты

2026-12-04. Основание: [review PR17](https://github.com/yashynvalerii-dev/ai-assistant-desktop/pull/17#pullrequestreview-6189790878) и отдельное разрешение владельца на код/synthetic tests. Ветка на head PR15 `8c649ae`; PR17/14/15 не изменяются и не объединяются. **Живой Paint/UIA не запускался.** Это готовность механизма к review, не подтверждение реальных selectors или полного паспорта Paint.

## Изменения и reuse

- `semantics.py`: additive kind `view` в label-policy-1, обязательный `viewRoot` (точный selector либо null только для предварительной структуры). Новые TabItem/Group/ListItem/SplitButton Names разрешены только внутри view, с staticLabelConfirmed, непустым ID, точным class/parent и exact allowlist. Wildcard/null/private identifier selectors запрещены. Window/TitleBar/Document/Edit/Status/Custom/холст/неодобренные списки по-прежнему без Name.
- `contexts.py`: view использует только pinned main HWND, те же exe/PID/create-time/class/foreground/geometry и ownership guards. Чужой HWND/owned-popup нельзя выдать за встроенную панель. Однократный существующий `scan.collect` сначала собирает структуру и отложенные references (≤512); до Name доказываются complete coverage, один видимый enabled anchor и отсутствие duplicate target selectors. Затем preorder annotation с повторной проверкой owner/password/structure/guards, в том же общем deadline2с. Второго сканера/desktop walk нет.
- Новый local `window-session-3`: expected file version, отдельные счётчики preliminary/final, pin finalPolicySha256. Версия проверяется до UIA/после обхода и перед отложенными Names view. `window-session-2` и старые capture/policy данные сохраняют прежний путь; для live view нужна session3.
- `context_cli.py`, `context_worker.py`, `supervisor.py`: существующие CLI/worker/timeout/cancel/telemetry-off дополнены `--preliminary`, `--preliminary-budget`, `--expected-version`; новые поля не являются разрешением на запуск. Existing Windows-MCP0.9.1 MTA loader, pywin32/psutil и stdlib; никаких новых зависимостей.
- `context_export.py`: Passport Builder и Object Repository **0.3** сохранены. Принимаются scanner0.2.0 и0.2.1 visits, отдельный purpose=preliminary не допускается в final export. Все final пары одной неизменной policy/session; viewRoot/presenceEvidence добавляются как контекстное evidence. Legacy structural keys/ambiguity/actionTested=false сохраняются.

## Ограниченный бюджет

Предложение для согласования одного live-цикла: максимум16 context IDs, до16 preliminary попыток (по одной на context), до32 final попыток (по две на context), всего≤48 в одной сессии TTL1час. Final возможен только для предварительно зарезервированного context. Первая final попытка фиксирует hash всей policy и закрывает preliminary фазу; повторный final требует ручного reopen. Failed попытка тоже тратит бюджет, автоматического retry нет. Budget counters/lock/temp replace используют прежний механизм; локальные файлы не криптографическое разрешение.

Прежние лимиты не увеличиваются: ≤512 nodes/depth12, traversal+view annotation deadline2с, worker12с, input/export8MiB, policy64KiB,16 contexts/32 финальных visits, native owned enumeration ≤64 threads/256 windows/2с/16 candidates. Зависший native вызов может превысить inner deadline до возврата; supervisor ограничивает собственный worker. При expiry/неполноте/неизвестной версии/неопределённом исходе остановиться, не продлевать budget автоматически и не склеивать разные sessions.

## Фиксированное предложение Paint

Файл [examples/paint_research_policy.json](../examples/paint_research_policy.json), canonical SHA256 (существующий policy_hash): `4cfa6919359986143d1a09947a18a69ac25dd60df1ad2506335ab240373f1e01`.

16 контекстов: main; home; view-tab; menu-select/rotate/brushes; gallery-shapes; menu-size/outline/fill; dialog-colors/resize/properties/about; menu-file; submenu-safe. Quick Access и Text Tools, требующие другого/изменяющего состояние scope, в эту фиксированную версию не включены. Владелец вручную открывает/закрывает; automatic Invoke/ExpandCollapse/ввод/рисование запрещены.

Сейчас файл **только структурный, все nameRules=[]**, viewRoot=null. MSPaintApp и #32770 — кандидаты rootClass, не новые live observations. relationConfirmed фиксирует предложенные ручные parent/trigger/return для review, не наблюдённый переход или разрешение на GUI. Прежние RU/EN ресурсные candidates сохранены локально; resource IDs нельзя подставлять вместо UIA AutomationIds. Для повторного preliminary испытания 2026-12-04 архитектор и владелец подтвердили fixed binary version `10.0.19041.746` (VS_FIXEDFILEINFO FileVersionMS/LS). Отображаемая строка VersionInfo.FileVersion остаётся `10.0.19041.1 (WinBuild.160101.0800)` и не используется как version pin. Перед bind повторно проверяются файл и фиксированная версия; mismatch блокирует сбор. Разрешена только предварительная структурная фаза с нулевыми nameRules, до16 попыток; final остаётся запрещённым до отдельного согласования.

На preliminary viewRoot=null позволяет только human-declared structural evidence. На final такой view **отклоняется**, даже без Name: нельзя выдать ещё один main snapshot за исследованную панель. После preliminary локально требуется exact unique visible anchor/parent и точные статические правила; не найденный anchor/динамическая палитра/пустой ID => unsupported/NAME_SCOPE_UNPROVEN, никаких выдуманных selectors. File/recent paths Names всегда выключены. Холст — только структурный объект и availability; пиксели/Value/Text/рисование не читаются/не проверяются. Names кнопок безопасных owned dialog по старому механизму тоже требуют отдельного точного static proof; в предложенном файле они выключены.

Два финальных визита одной policy ещё не доказывают смысл действия/рисование. Unapproved/private caption не сохраняется; ambiguity/truncation не превращаются в unique. Видимость anchor не доказывает все возможные режимы приложения: подтверждается только этот ручной контекст на время bounded снимка.

## Процедура одного согласованного read-only цикла

**Команды ниже сейчас не выполнялись.** До live владелец подтверждает общий список16 контекстов, preliminary/final budget, structural reads и пределы возможных static Name rules. На этом контрольном пункте фактической named final policy ещё нет: точные UIA IDs нельзя узнать офлайн. После предварительных данных пользователь может согласовать просмотренный единый final файл сразу на весь scope; если первоначальное согласие уже явно охватывает такую фиксацию, повторять согласование каждого элемента не требуется. Расширение scope не предполагается автоматически.

1. Владелец вручную открывает один пустой несохранённый Paint без личного изображения, активирует его. Проверить commit/runtime/policy hash офлайн. Никакого автоматического запуска/активации.

```powershell
$py = '..\T-004\.venv\Scripts\python.exe'
$policy = 'examples\paint_research_policy.json'
python -B -m object_repository.context_cli policy-check $policy
& $py -B -m object_repository.context_cli bind --approved-readonly --confirm-empty-document --expected-exe "$env:WINDIR\System32\mspaint.exe" --expected-version 10.0.19041.746 --preliminary-budget 16 --delay 10 --out '.local\paint-session-01.json'
& $py -B -m object_repository.context_cli capture --session '.local\paint-session-01.json' --policy $policy --context main --foreground --confirm-context --approved-readonly --approved-static-names --confirm-empty-document --preliminary --delay 10 --out '.local\paint-prep\main'
```

2. По одной preliminary попытке остальных разрешённых context IDs: вместо main подставить нужный ID. Для view — --foreground, владелец вручную выбирает вкладку/раскрывает панель; для dialog — --owned-popup только после ручного открытия и доказанного owner/class. Не перечислять desktop tree. Не выбирать произвольный HWND. При недоказанном owner/popup root или фактически отдельном popup вместо объявленного embedded view зафиксировать unsupported и не менять kind/guard молча.

Ручные открытия: Главная/Home; Вид/View; только стрелки Select/Rotate/Brushes/Shapes/Size/Outline/Fill, без выбора изменяющих команд; Edit colors/Resize/Properties/About только открыть и закрыть Cancel/крестиком, не OK/Apply/Default. File — открыть/закрыть без чтения recent items. submenu-safe только внутри уже согласованной безопасной панели; неизвестный путь => NOT_OPENED. Не менять рисунок/поля/цвет/настройки ради включения команды, не открывать файлы/Save/Print/камеру/сканер/Paint3D/help links. Все ограничения относятся и к действиям исследователя, и к предлагаемому сценарию.

3. До первой final попытки офлайн подготовить `.local/paint-final.FROZEN.json`: точные подтверждённые structural anchor/ID/parent, только согласованные resource-backed static labels и supported contexts; unknown исключить/оставить missing. Проверить policy-check и просмотреть правила/хеш. Никакого wildcard/noDynamicCommandsConfirmed для recent/dynamic lists. Старый .local/prep не редактировать. Одна immutable policy для всех final pairs; первая попытка pin фиксирует её hash. Если безопасных Named правил не удалось доказать — не читать Name; unsupported отражается в отчёте. Main pair без Name допустима, но не полный Paint паспорт.

```powershell
$final = '.local\paint-final.FROZEN.json' # пока не существует, не выдумывать anchors
python -B -m object_repository.context_cli policy-check $final
& $py -B -m object_repository.context_cli capture --session '.local\paint-session-01.json' --policy $final --context home --foreground --confirm-context --approved-readonly --approved-static-names --confirm-empty-document --delay 10 --out '.local\paint-final\home-1'
# Владелец вручную уходит/возвращается в ту же панель, ничего не рисует:
& $py -B -m object_repository.context_cli capture --session '.local\paint-session-01.json' --policy $final --context home --foreground --confirm-context --approved-readonly --approved-static-names --confirm-empty-document --confirm-reopened --delay 10 --out '.local\paint-final\home-2'
```

Так же main и остальные доказанные contexts. Нельзя запускать эту команду с viewRoot=null или менять final policy между парами; нельзя повторять неудачную попытку автоматически. Исчерпание/ошибка => контрольная точка с safe code и сохранившимися private данными.

4. Проверить локальные REVIEW.txt до экспорта. Явный список `.local/paint-final-visits.json` содержит только final capture.json в порядке first/reopened. `.local/paint-unsupported.json` — разрешённые policy IDs с supported reason codes. Prep purpose не смешивается с final, одиночная final попытка не является парой.

```powershell
$visits = Get-Content -LiteralPath '.local\paint-final-visits.json' -Raw | ConvertFrom-Json
python -B -m object_repository.context_cli merge --visits $visits --policy $final --unsupported '.local\paint-unsupported.json' --reviewed-labels-and-identifiers --out '.local\paint-author-01'
python -B -m object_repository.context_cli verify '.local\paint-author-01'
```

Получить прежние четыре файла: passport.json/ai_reference.md/manifest.json/REPORT.txt. Не передавать Notepad как --baseline-export для Paint; compare собственных финальных structural keys/первичных наблюдений остаётся отдельной оценкой с явным источником. Raw/capture/REVIEW/session/handles/paths не публиковать. Отчёт различает observed label, unknown, human relation и actionTested=false. ChatGPT оценивает качество пакета до Validator/Runner.

## Проверки и контрольная точка

Python3.12: 191 тест,190 успешно/1worker-only skip. Python3.14.10:66/66 Object Repository tests, включая22 новых view/budget cases. Проверены foreign HWND/process, foreground/geometry/version changes, unique anchor/target, offscreen/password/depth/node coverage, отсутствие Name у динамических/приватных/посторонних типов, точные selectors, deadline/fresh structure, preliminary/final exhaustion и failed-attempt accounting, policy pin/reopen/TTL, old0.2.0 visits и общий OR0.3 export. CLI help/policy-check и git diff --check прошли офлайн. Это synthetic acceptance, не GUI-совместимость Paint или испытание native COM hang.

Требуется отдельное разрешение владельца на: ручное открытие Paint/контекстов, native bind/owned selection, два этапа bounded UIA reads, будущую просмотренную final Name policy и передачу обезличенного пакета. Управление вводом/рисунком, screenshots/clipboard/документное содержимое, установки и merge в этот запрос не входят. **После PR остановиться перед live.** Старые Notepad/Calculator ветки и реальные пакеты не изменены; новый Scanner для Paint не создавался.
