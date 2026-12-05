# Calculator: один metadata-only preflight

2026-12-05. Подготовка после PR26 review6198476027. **Реальный запуск ещё не разрешён
и не выполнялся.** Отдельная ветка `codex/t-006-calculator-metadata` поверх PR26.

## Ревизия существующих средств

T006 WindowsTarget умеет различать путь процесса Calculator и ApplicationFrameHost,
но bind ищет заголовки и вызывает UIA scan/Header.Name; native_state читает WindowText.
Существующий flash-smoke также ищет заголовок и загружает UIA/flash. Их запуск как
metadata-only нарушил бы новый scope. Generic Scanner.Binding требует заранее
известный executable, UIA metadata читает Culture, Provider требует один PID:
он не решает metadata discovery host/package до UIA.

Минимальное дополнение: `calculator_metadata` и ленивый facade
`CalculatorMetadataNative` в **существующем calculator_tutor.windows**; отдельная
ветка выполнения имеющихся `object_repository.__main__`, worker и supervisor.
Переиспользованы pywin32/psutil, process-local worker/environment isolation,
timeout12s/Stop/cleanup только собственного worker. Новых Scanner, диспетчеров,
серверов, зависимостей или самостоятельного диагностического проекта нет.
Старый WindowsTarget, его owner/identity/focus/action guards и Scanner.collect не изменены.

## Что читает единственная операция

После 10 секунд ручного переключения выбирается **текущий foreground HWND**, без
перебора desktop и без поиска по заголовку. Он должен быть visible, не minimized,
top-level GA_ROOT, без owner, с одним из уже известных проекту классов Calculator.
Класс сам по себе не доказывает identity; далее обязательны native process/package checks.

Два согласованных metadata readback внутри одной операции (это не UIA-снимки):

- Для выбранного root: HWND, root/owner, класс, PID, creation time, canonical exe.
- Если root принадлежит точному System32/ApplicationFrameHost.exe, разрешена только
  ограниченная `EnumChildWindows(root)` — до32 native HWND, исключительно root/PID
  каждого потомка. NULL/desktop запрещён. Требуется ровно один отличающийся app PID,
  и каждый child обязан иметь тот же GA_ROOT. Несколько PID-кандидатов — отказ.
- Для app PID — ограниченный query process handle, OS GetPackageFullName и
  GetPackageFamilyName. Обязательна family Microsoft.WindowsCalculator_8wekyb3d8bbwe,
  ожидаемая форма full name, CalculatorApp.exe/Calculator.exe в canonical
  ProgramFiles/WindowsApps/<тот же full package name>. Другой package/path — отказ.
- Для **приложения**, не host/launcher: четыре компонента file version из fixed
  version resource через существующий pywin32; отдельно package version из OS full name.
  Источники записываются отдельно. Никакого подставленного 0.0.0/исторической версии.
- До/после проверяются те же root/foreground, process creation/exe, child membership,
  package identity и версии. Любая смена/неоднозначность/неизвестные данные — STOP.

Бюджет проверки2s, callback Stop/deadline и supervisor hard timeout12s. Системный
вызов может ждать до parent deadline; при timeout/прерывании убивается только
собственный worker, Calculator не закрывается. Операция не повторяется.

## Локаль и границы доказательства

**applicationLocale=und, localeSource=unknown_without_UIA.** Это честный результат:
без UIA Culture или другого отдельно проверенного app-specific источника нельзя
приравнивать локаль системы, язык version-resource или настройки текущего Python
к фактическому языку UI Calculator. В этой операции локаль пользователя/ОС не читается.
Unknown locale не скрывает подтверждённую topology/версию; для OR gate она остаётся
незакрытой зависимостью, требующей отдельного review/разрешённого наблюдения.

Запреты: WindowText, любые UIA imports/обходы, Name/Value/Text, display/Header/Expression,
history/memory, clipboard, скриншоты, клики/Invoke/клавиши/focus activation, другие
top-level окна. Никаких EnvironmentGuard/foreground-check/Paint diagnostics.
Операция не проверяет UIA PID/uniqueness шести объектов, обычный режим или число0;
пустой Calculator — ручное подтверждение владельца. Отсутствие других Calculator
окон не доказывается desktop-перебором; исследуется только выбранный root.

OS package identity + executable path являются локальным доказательством scope,
а не новой независимой Authenticode/attestation проверкой. Не поддержанные class,
расположение пакета, классический непакетный Calculator или более сложная topology
отклоняются, без fallback и ослабления owner checks. Это metadata gate, не session
Scanner/OR и не разрешение будущего capture: **captureAuthorized=false** всегда.

## Одна будущая команда

Из корня этой отдельной рабочей копии, установленным Python3.14.10; выполнить
**только после review и отдельного разрешения владельца**:

```powershell
& "../T-004/.venv/Scripts/python.exe" -m object_repository calculator-metadata --approved-native-metadata --confirm-empty-calculator --delay 10 --out .local/calculator-metadata-01
```

Владелец вручную открывает один штатный пустой Calculator. После отдельного сигнала
переключается в него в пределах10s и оставляет активным до завершения. Не менять окно.
На ошибке остановиться; не повторять с другим HWND/exe, не открывать UIA.
Ctrl+C в запускающей консоли отменяет ожидание/проверку через существующий supervisor.
Папка должна быть новой; существующая не перезаписывается. Флаги CLI подтверждают
технический scope, но не заменяют реальное разрешение владельца в чате.

Результаты:

- `metadata.private.json`: полный локальный результат с HWND/PID/creation/exe/package
  identity и child membership. Не публиковать, не читать в публичный stdout.
- `REPORT.json`: закрытые code, rootClass, direct/hosted, версии/источники,
  locale/source и captureAuthorized=false; без raw identities/путей.
- При отказе REPORT содержит только безопасный фиксированный code и false.
  Произвольные Windows exceptions/traceback/пути наружу не передаются. При отказе
  накопителя отчёт не гарантируется, stdout/stderr остаётся безопасным кодом.

`METADATA_READY` подтвердит только стабильное наблюдение native root→app/host,
package/file identity/версии и фактический root class. Передать обезличенный REPORT
архитектору и остановиться. Даже READY не включает live-policy/capture или снятие
synthetic gate; private evidence не импортируется Runner автоматически.

## Источники и офлайн-проверки

Microsoft документирует query limited-information process handle и двухпроходное
чтение package identity через [GetPackageFullName](https://learn.microsoft.com/en-us/windows/win32/api/appmodel/nf-appmodel-getpackagefullname)
и [GetPackageFamilyName](https://learn.microsoft.com/en-us/windows/win32/api/appmodel/nf-appmodel-getpackagefamilyname)
(Kernel32, доступны начиная с Windows8). LONG / HANDLE / UINT32* / PWSTR сигнатуры
ctypes и buffer bounds проверены на fake exports, реальные функции не вызывались.
[EnumChildWindows](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-enumchildwindows)
с NULL превращается в enumeration desktop, поэтому NULL отвергается до вызова.
[Root version block](https://learn.microsoft.com/en-us/windows/win32/api/winver/nf-winver-verqueryvaluew)
содержит fixed file info; используется только числовая версия, не строковые ресурсы.

Синтетические проверки: direct/hosted, чужой package/path/owner/root, неоднозначность,
32-child budget, смена foreground/версии, некорректное creation time, Stop/deadline,
подписи API/buffer ошибки/закрытие handle, запрет desktop enumeration, отсутствие
text/UIA/action calls в metadata path, CLI без разрешения, supervisor timeout/interrupt
без retry, безопасные ошибки. Общий тестовый запуск запрещает реальные DLL/GUI/process
constructors; для metadata exports/native callbacks используются только doubles.
Команды проверки: `python tests/run_offline_suite.py` и существующий3.14.10
`tests/run_offline_suite.py --portable-only`. Числа итогового прогона фиксируются в PR.

Контрольная точка: review кода/команды, затем отдельное разрешение ровно на один
metadata preflight. UIA/capture/display14/урок/установки/merge сейчас не разрешены.
