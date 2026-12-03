# T-004: библиотечная интеграция Windows-MCP

Архитектурное решение: [PR #7](https://github.com/yashynvalerii-dev/ai-assistant-desktop/pull/7#issuecomment-7377526582). Владелец отдельно разрешил параллельную Python 3.14.10 и Windows-MCP 0.9.1 в venv, без GUI и сервера.

## План и манифест до установки

- Обычный x64 CPython 3.14.10, не free-threaded; официальный NuGet `python/3.14.10` по [документации CPython](https://docs.python.org/3.14/using/windows.html#the-nuget-org-packages). Размещение в приватной локальной папке без регистрации. Стандартный EXE регистрирует interpreter и может изменить default старого Launcher, поэтому он не применяется. Python Install Manager не устанавливается.
- Проверка официального источника, SHA-512 архива, версии пакета и Authenticode `python.exe` до запуска. Не скачивать/запускать NuGet CLI. Не менять PATH, Launcher, ассоциации, py.ini, registry defaults или системные настройки.
- Отдельная venv без system-site-packages. `requirements/windows-mcp.in`: только `windows-mcp==0.9.1`, без extras. Точные транзитивные версии определить resolver-отчётом до установки MCP и закрепить lock. Источники: только PyPI/files.pythonhosted.org; никакого `uvx`, автозапуска/serve/install или postinstall pywin32 в системе.
- Проверки импорта заранее блокируют сетевые соединения/DNS, запуск процессов, потоки и создание окон; разрешён только импорт renderer. UIA импорт имеет DPI/COM эффекты и проверяется отдельным процессом с временным приватным comtypes cache, без доступа к Desktop/UIA root.
- Использовать библиотечный renderer через новый модуль, не импортирующий calculator_pilot.native/overlay. В тестах реальный show не вызывается. Сохранить Selection/Rect/foreground/TTL/Stop как независимые контракты. Отмена при потере фокуса/изменении геометрии/ошибке; никаких фиктивных координат и Desktop fallback.

## Откат

Перед началом приватно сохранены пользовательский/машинный PATH, настройки выбора Launcher и hash его файла. Старые Python 3.12.4/site-packages/venv не изменяются. В случае ошибки остановить дочерние проверки, не переключать defaults. Откат установки: удалить только созданные venv и каталог новой unregistered Python после проверки абсолютных путей; старый интерпретатор продолжает работать. Автоматическое удаление не выполняется.

Новый код не содержит CLI/GUI запуска; реальная подсветка пока запрещена. После импортов/автотестов отдельная приёмка Calculator должна подтвердить видимость, ручной click-through, DPI, cancellation и отсутствие native окон/процессов. Даже успешный closed-event upstream не заменяет проверку native cleanup.

## Результаты

2026-12-03, Windows 10 Pro 21H1 x64. Установка завершена без изменения системных defaults.

| Компонент | Фактический результат |
| --- | --- |
| CPython | Официальный NuGet `python/3.14.10`, обычный x64; executable сообщает 3.14.10 |
| Проверка пакета | SHA-512 совпал с [официальным catalog](https://api.nuget.org/v3/catalog0/data/2026.10.26.04.37.43/python.3.14.10.json); Authenticode python.exe: Valid, Python Software Foundation |
| SHA-256 архива | `f54ba67c9951c3d773ea47d2bb095150c037c399f0423a968bcda22809241784` |
| venv | `.venv`, Python 3.14.10, include-system-site-packages=false, pip 26.2.2 |
| Зависимости | windows-mcp 0.9.1 и 82 обязательные транзитивные зависимости; версии и SHA-256 всех 83 wheels в [lock](../requirements/windows-mcp-win-py314.lock) |
| Источники | Только официальный NuGet и PyPI/files.pythonhosted.org; resolver dry-run до установки MCP; установка с require-hashes и only-binary=:all: |
| pip check в venv | No broken requirements found |
| Основная Python | `python` и голый `py`: 3.12.4; глобальный pip 24.0 принадлежит 3.12 |
| Defaults | User/Machine PATH, hash Launcher и пользовательские PY_PYTHON/PY_PYTHON3 совпали с приватным снимком до установки. `py --list-paths` показывает только 3.12 |
| Оставшиеся процессы | После синхронного завершения проверок процессы новой Python/venv отсутствуют |

NuGet не регистрирует interpreter: `py -3.14` намеренно не является способом его запуска. Использовать явно `.venv/Scripts/python.exe` из рабочего каталога проекта; активация venv не нужна. Физические личные пути, pip reports и снимок настроек не публикуются. Каталог runtime размещён отдельно от отслеживаемых файлов; `.venv` исключена из Git.

Не устанавливались extras/dev-пакеты, pytest/uv/NuGet CLI, компилятор, debug/free-threaded binaries, Python Install Manager, Launcher, Tcl/Tk, IDLE и документация в системе. FastMCP, PostHog и DXCam присутствуют как обязательные зависимости пакета Windows-MCP, но не импортировались и не запускались в проверяемом библиотечном пути. Наличие установленного PostHog не означает включение телеметрии.

### Проверки импорта и побочных эффектов

`tools/check_library_imports.py` запускается отдельным процессом для каждого target:

```powershell
.\.venv\Scripts\python.exe -I -B tools/check_library_imports.py flash
.\.venv\Scripts\python.exe -I -B tools/check_library_imports.py uia
.\.venv\Scripts\python.exe -I -B -m pip check
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p test_library_highlight.py
```

`flash`: импорт успешен. Проверены реальные имена/сигнатуры show/cancel, cancel при отсутствии flash, отсутствие активных overlays, containment полос (включая маленький/отрицательный rect) и premultiplied BGRA на созданных в памяти пикселях. Реальный show не вызывался; изображения экрана не создавались. USER/GDI объектов собственного процесса не добавилось; новых Python threads нет.

`uia`: импорт успешен в отдельном **MTA-процессе**. Уточнение предыдущего статического аудита: хотя core имеет singleton с комментарием о lazy creation, `events.py` при определении класса обращается к нему и **создаёт CUIAutomation8 уже при импорте**. Загружается typelib/RawViewWalker и настраиваются UIA timeouts. Также импорт вызывает process DPI awareness и регистрирует имена форматов `HTML Format`, `DataObject`, `Ole Private Data` (HTML повторяется). Последнее — эффект общей таблицы форматов Windows-сеанса, а не изменение настроек или содержимого буфера. Буфер не открывался, не читался и не изменялся.

Начальная строгая проба остановила эти вызовы до их исполнения. После изучения исходников guard допускает только перечисленные регистрации имён, process DPI и COM-создание точного [Microsoft CUIAutomation8](https://learn.microsoft.com/en-us/previous-versions/windows/desktop/legacy/hh448746(v=vs.85)). На инструментируемых путях блокируются другие COM-классы, input/window APIs, socket/DNS, запуск процессов, Python threads и запись registry. Вызовы чтения элементов Desktop/приложений не делаются; COM-методы внутри native библиотек этими Python guards полностью не перехватываются. В итоговых probes запрещённых попыток не было; server/analytics/PostHog/FastMCP/DXCam/control-overlay не загрузились. Переменные отключения telemetry заданы только внутри дочерних процессов.

Дополнительный замер обнаружил рост USER objects при стандартном STA-импорте COM. Проверен MTA (`sys.coinit_flags=0` **до** comtypes): GDI/USER counts собственного процесса до/после — `[0,1] → [0,1]` для flash и UIA, Python threads не прибавилось. Поэтому `load_uia_backend_for_worker` предназначен только для свежего отдельного MTA-процесса и отклоняет уже импортированный comtypes. Это не настройка DPI или COM других приложений.

Генерируемые COM wrappers и lock размещались в собственной временной папке probe и удалялись после проверки. Несколько первых запусков не смогли удалить TemporaryDirectory из-за ACL песочницы; это ошибка диагностической среды. Пустые папки собственной проверки удалены после явной проверки путей, успешные проверки выполнены вне этого ограничения. Полный процесс probe завершён; сторонних фоновых процессов не осталось.

Guards — инструментирование Python/ctypes вызовов, **не OS sandbox**: они не доказывают отсутствие любого внутреннего нативного RPC/потока. USER/GDI counts не доказывают успешный native cleanup будущей реальной подсветки. Не было вызовов ControlFromHandle/GetRootElement, подписок UIA, чтения чужих окон, мыши, ввода, снимков, сетевых MCP-соединений или show_capture_flash. Нельзя объявлять будущий GUI smoke-test пройденным.

### Автоматические тесты и ограничения среды

- Python 3.14.10 venv: **15/15 новых unit-тестов** `test_library_highlight.py` успешно; фактические probes flash/UIA и pip check успешны.
- Основная Python 3.12.4: **48/48** тестов текущей ветки (33 прежних + 15 новых) успешно, без GUI; T-005 в своей ветке — **39/39** успешно.
- Первичный запуск всего старого набора в NuGet 3.14 выявил **четыре ошибки импорта tkinter**, а не регрессии логики адаптера. Reduced NuGet не содержит Tcl/Tk. Полный Tk-набор на 3.14 не прошёл и таким не заявляется. Старые T-002/Tk и самописный pilot остаются на 3.12; установка Tk в worker не нужна и не выполнялась.

### Подготовленный код

`library_highlight.adapter` — отдельный библиотечный слой без CLI/GUI. От прежнего pilot импортируются только неизменяемые Selection/Rect/Snapshot; старые Controller, native.py и overlay.py не используются.

`PulseSession` требует явного snapshot и инъекции foreground query. Он передаёт upstream объект Rect с физическими атрибутами (не tuple и никогда не None); не перезапускает один импульс каждый tick; отменяет предыдущий при смене шага/геометрии, потере фокуса, устаревании, ошибке и Stop. Проверяет TTL повторно после ожидания cancel и после submission. Отказ cancel блокирует дальнейший show и переводит сеанс в ошибку; Stop может повторить отмену. Смена identity/DPI терминальна. Успешный submission не доказывает видимость — upstream создаёт окна асинхронно и не возвращает render ack.

`ScopedButtons` вызывает готовый ControlFromHandle только с явным HWND, проверяет root handle, обходит только его поддерево, требует единственную видимую кнопку по AutomationId и возвращает rect + PID. Есть лимиты количества/глубины и проверка срока между вызовами. Это **не подтверждение владельца приложения**: host ещё должен независимо верифицировать window/process identity, foreground, свежесть и containment, прежде чем передать verified Snapshot. Отдельный native Win32 identity reader и рабочий CLI не реализованы в этом коммите.

Синхронный COM-вызов нельзя оборвать Python deadline между узлами. Для будущего runtime нужны отдельный worker, верхний watchdog и тест provider timeout; cancel ack upstream также не доказывает успех DestroyWindow. Глобальный upstream cancel означает один активный учебный сеанс на процесс. Опрос host должен вызывать update на каждом heartbeat: сам библиотечный класс фонового watchdog не запускает. Реальное скрытие при Alt-Tab, Stop во время зависшего COM, DPI/mixed-DPI, видимость и ручной click-through всё ещё непроверены.

**Статический/импортный этап завершён.** Перед следующим runtime-этапом нужен отдельный разрешённый Calculator smoke-test и review orchestration/identity reader. Полный MCP-сервер и старая самописная подсветка не запускаются; PR #7/#8 не объединяются.
