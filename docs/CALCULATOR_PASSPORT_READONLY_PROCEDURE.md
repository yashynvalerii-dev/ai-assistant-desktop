# Calculator: протокол read-only паспорта шести целей

2026-12-05. Подготовка по PR25 review6198306682 и Issue13 comment7427084164.
**OFFLINE ONLY / BLOCKED_REAL_PASSPORT. Этот документ не разрешает живой запуск.**

Подготовленный следующий узкий gate: [CALCULATOR_METADATA_PREFLIGHT.md](CALCULATOR_METADATA_PREFLIGHT.md).
Metadata-only команда прошла отдельное испытание PR27 и не разрешает capture автоматически.

Последующее развитие: [CALCULATOR_HOSTED_SCANNER.md](CALCULATOR_HOSTED_SCANNER.md).
PR27 metadata-only gate уже дал METADATA_READY; hosted UIA принадлежность пока не
испытана. Новый документ содержит актуальный ограниченный порядок после review.

## Что найдено в проекте

Поиск ограничен рабочими копиями проекта: имена файлов passport/visit, проектные
документы и исходники, полное дерево GitHub main (ответ не truncated).
В сохранённых результатах есть три паспорта Notepad; утверждённого Calculator
OR0.3 с двумя визитами, reviewed provenance и безопасным result locator не найдено.
Приватные снимки Notepad не читались и не менялись. За пределами проекта поиска нет.

`docs/WINDOWS_MCP_FLASH_SMOKE_TEST.md:63` содержит реальное историческое наблюдение
кнопки 9 / `num9Button`. Там же версия пакета 11.2607.0.0 — историческая,
не сегодняшняя и не file-version executable. `calculator_tutor.lesson.STEPS`
содержит пять действовавших в T006 IDs; `docs/CALCULATOR_TUTOR.md` ссылается на
CalculatorResults/CalculatorExpression по исходникам Microsoft. Это полезные
кандидаты, но не reviewed OR и не разрешение переносить их в новый реальный паспорт.
Синтетический пример PR25, версия 0.0.0 и его sem1-ключи не используются.

## Разрешённые цели предлагаемого исследования

| Цель | Необходимое структурное доказательство |
|---|---|
| C | одна видимая enabled Button, уникальный путь, доступность Invoke без вызова |
| 9 | то же; исторический ID перепроверяется, не считается актуальным автоматически |
| + | одна видимая enabled Button, уникальный путь, доступность Invoke без вызова |
| 5 | то же |
| = | то же |
| Дисплей результата | один структурный объект и уникальный путь; значение не читается |

Два независимых визита одного главного окна и одной сессии, один набор из шести
ссылок для будущего урока. Для каждой цели: действительные type/AutomationId/className,
подтверждённая цепочка предков, уникальность/повторяемость, visibility/enabled,
pattern availability, точная app/file/package version и locale с источниками.
Наличие pattern не означает допустимость Invoke. Пустой/неоднозначный ID, неизвестная
версия/locale, усечение или исключённые password-ветви — основание остановиться.
Если смысл кнопки нельзя доказать без Name, запросить отдельный review: не угадывать
по порядку, координатам или синтетическим именам.

Name/Value/Text/заголовки/история/память/clipboard/скриншоты запрещены.
`nameRules=[]`; никаких static Text exceptions для динамического дисплея.

## Предварительные блокеры, выявленные по коду

1. `scan.collect` исследует ограниченную структуру всего выбранного root:
   до 512 узлов, depth12, 2 секунды, в supervisor с прежними timeout/Stop/cleanup.
   У CLI нет режима «читать структуру только шести неизвестных заранее объектов».
   Нельзя обещать такой scope флагом или обрезать дерево до проверки уникальности.
   Практический вариант с существующим Scanner: **отдельно разрешить структурные
   метаданные одного пустого окна и его предков/соседей**, без каких-либо Name/Value;
   шесть целей выбираются из доказанного полного локального контекста после review.
   Остальные записи OR не являются целями урока. Если владелец требует ровно шесть
   UIA-объектов и никаких соседей, текущие capture-команды запускать нельзя — сначала
   отдельный offline review универсального scope существующего Scanner.
2. `Binding` подтверждает один top-level HWND и exact executable; `Provider.check_owner`
   требует того же PID у UIA-объектов. Существующий T006 WindowsTarget учитывает
   ApplicationFrameHost отдельно от процесса пакета Calculator. Это подтверждает
   потенциальную несовместимость, а не фактическую сегодняшнюю топологию.
   Если окно принадлежит host, нельзя подставить host как Calculator, записать его
   версию вместо app version или отключить owner-проверку. Требуется отдельная
   малая адаптация существующего binding с доказательством root→package identity;
   новые Scanner/обходы/ослабление проверок не предлагаются.
3. Root class и фактический путь/версии/locale пока не подтверждены новым наблюдением.
   Поэтому **reviewed live-policy сейчас не создана**: выдуманный rootClass был бы
   ложным разрешением. Подготовка identity/root metadata требует отдельного согласия.

Эти условия должны быть решены архитектором до согласования capture, а не выясняться
серией автоматически повторяемых попыток. Политика применяется только к main:
kind=main, parent/trigger/returnTo=null, relationConfirmed=true после проверки,
staticContextConfirmed=false, rootClass из доказанных метаданных, nameRules=[].
Она проверяется существующим `policy-check`; валидность схемы не равна live approval.

## Точная процедура после разрешения и закрытия блокеров

1. Владелец вручную открывает один штатный Calculator, обычный режим, 0, пустая
   история/память, закрытые панели. Это ручное подтверждение, историю не читаем.
   Не запускаем приложение сами и не нажимаем C или другие кнопки за владельца.
2. Однократно подтверждаем ограниченные метаданные выбранного HWND и исполняемого
   файла/пакета: canonical exe, PID/create-time, root class, точную file/package
   version, locale. Без чтения WindowText/Name. Сравнение версии выполняется до
   bind по file metadata; повторяемость app metadata проверяется после каждого
   визита. Историческая версия или версия launcher calc.exe вместо приложения
   не подходят. Если топология не поддержана — STOP, capture не запускается.
3. Локально фиксируем проверенные identity и policy, их SHA и разрешённый scope;
   никаких личных путей/дескрипторов в GitHub. Шаблоны команд ниже используют эти
   реальные файлы. Нынешняя ветка не обходит отсутствующую identity/policy.
4. Одна bind и максимум **две** попытки capture.main, по одной после отдельного
   сигнала и 10 секунд на ручное переключение. Между визитами вернуться в чат и
   заново вручную активировать то же окно, без закрытия/relaunch/изменения размера.
   `confirm-reopened` означает этот независимый повторный визит main, не создание
   второго Calculator. Оба визита должны укладываться в срок одной сессии (1 час).
   Её внутренний общий лимит32 не является разрешением на дополнительные попытки.
5. При любом отказе/потере foreground/identity/Stop — остановиться, сохранить
   безопасный отказ, никаких повторов без согласия. Не запускать отдельные
   EnvironmentGuard/foreground-check/Paint diagnostics.

Команды подготовлены для существующих CLI, **не исполнены**. `$Py` — существующий
Python3.14.10; `$Exe` — уже подтверждённый executable выбранного приложения,
не launcher/host. `$Run` — новая приватная папка. Файлы identity/policy должны быть
созданы только после разрешённого metadata preflight и review, не из фикстуры.

```powershell
$Py = (Resolve-Path ../T-004/.venv/Scripts/python.exe).Path
$Identity = Get-Content .local/calculator-review/identity.reviewed.json -Raw | ConvertFrom-Json
$Exe = $Identity.expectedExe
$Policy = '.local/calculator-review/policy.reviewed.json'
$Run = '.local/calculator-native-01'
& $Py -m object_repository.context_cli policy-check $Policy
# Отдельный сигнал владельцу перед каждой следующей live-командой.
& $Py -m object_repository.context_cli bind --expected-exe $Exe --out "$Run/session.json" --approved-readonly --confirm-empty-document --delay 10
& $Py -m object_repository.context_cli capture --session "$Run/session.json" --policy $Policy --context main --foreground --confirm-context --approved-static-names --approved-readonly --confirm-empty-document --delay 10 --out "$Run/visit1"
& $Py -m object_repository.context_cli capture --session "$Run/session.json" --policy $Policy --context main --foreground --confirm-context --approved-static-names --confirm-reopened --approved-readonly --confirm-empty-document --delay 10 --out "$Run/visit2"
```

CLI требует `--approved-static-names` даже при нулевых rules; этот технический флаг
не разрешает Name. После каждого вызова проверить exit code, не выполнять весь блок
пакетом. Текущий CLI bind не pin-ит ожидаемую версию: внешний metadata preflight и
последующее сравнение обязательны; при отказе чтения версии не продолжать.

Затем только offline: проверить оба capture/REVIEW, coverage, matching session/app/
version/locale/policy/root class, ровно один кандидат каждой цели в каждом визите,
две повторяемые цепочки, отсутствующие/неизвестные labels и отсутствие личных данных.
Экспортировать исходный полный согласованный контекст через общий Builder, не
подчищать его ради мнимой уникальности. Сохранить исходные визиты/identity локально.

```powershell
& $Py -m object_repository.context_cli merge --visits "$Run/visit1/capture.json" "$Run/visit2/capture.json" --policy $Policy --reviewed-labels-and-identifiers --out "$Run/author"
& $Py -m object_repository.context_cli verify "$Run/author"
```

Builder создаст passport.json/ai_reference.md/manifest.json/REPORT.txt. При доказанном
обезличивании передать их архитектору с шестью точными sem1 ссылками и review-записью.
Не публиковать raw capture, private session или личные пути. `reviewed=True`/SHA
означают согласованность артефактов, не подлинность Windows UI. Будущий native plan
должен дополнительно требовать явно проверенную локальную provenance-запись с
хешами, identity/version и шестью allowlisted целями; её формат/проверка — отдельный
review, отсутствующий в PR25 synthetic API. Снятие synthetic marker не авторизует native.

## Отдельная безопасная проверка `14` — предложение, не реализованный live reader

После принятого реального OR — отдельное разрешение на **одно свойство одного
подтверждённого дисплея**, без чтения Header/Expression/истории/памяти.
По существующим проектным ссылкам Calculator использует accessibility Name для
result; ValuePattern не обещан. Ни Name, ни Value динамических объектов в policy
Scanner не разрешаются. Runtime result reader рассматривается отдельно:

- Разрешённый target — только reviewed semantic locator дисплея, подтверждённый
  app/package/file-version, exact HWND/process/owner-chain, уникальность и foreground.
  Повторить guard до и после чтения, deadline/Stop и TTL≤250 мс.
- Только выбранное свойство этого объекта; запрет fallback на GetText, Value,
  родительские элементы, другие окна или соседние labels. Никакого Invoke на display:
  в Calculator он выделяет текст. Никаких clipboard/клавиш.
- Не более160 символов в принятом ответе, только проверенные для pinned locale
  accessibility prefixes и строгий закрытый числовой результат. Сырые строки
  не записывать. Неизвестный формат/большой ответ/ошибка/другой target/версия/срок —
  UNKNOWN либо безопасная остановка при guard/Stop, без повторного чтения.
- `14`→VERIFIED, известное другое разрешённое значение→NOT_VERIFIED;
  нет безопасного наблюдения→UNKNOWN. Это подтверждает значение дисплея в момент
  чтения, не доказывает весь навык или факт самостоятельного нажатия ученика.

Существующий `WindowsTarget.read_state/state_from` читает ещё CalculatorExpression,
а scan — Name Header. Его **нельзя** выдать за такой шестицелевой reader.
После паспорта потребуется отдельный небольшой review его параметризации и
state-preconditions без ослабления safety; дополнительные чтения требуют разрешения.
Новый Runner не нужен: тот же Engine/result_check/Journal, затем существующие panel/IPC.

## Что требуется разрешить далее

Сначала архитектурный review блокеров scope/host и этого протокола. Затем отдельно:
ограниченный metadata preflight одного вручную открытого окна, две структурные
main-capture попытки с нулевыми nameRules (если разрешены структурные соседи),
локальный export/review и передача обезличенных файлов. Targeted dynamic Name `14`,
подсветка, демонстрация/нажатия и весь живой урок в это разрешение не входят.
До этого контрольная точка: никаких Calculator/UIA/GUI/установок/merge.
