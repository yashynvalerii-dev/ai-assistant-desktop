# T-004: аудит готовой подсветки по исходному коду

Дата: 2026-12-03. Для решения главного разработчика до продолжения реализации PR #7. Самописный Win32/UIA renderer приостановлен. PR #7 и #8 не объединяются.

## Рекомендация

Предпочтительный кандидат — готовый `flash_overlay` из Windows-MCP 0.9.1 в отдельной среде Python 3.14.10: брать пакет закреплённой версии и вызывать его библиотечные функции через небольшой адаптер, без запуска MCP-сервера. Для выбранного HWND использовать готовый UIA reader, передавать renderer только проверенный прямоугольник цифровой кнопки. Это короткий световой импульс, а не готовый постоянный учебный курсор с текстом. Текст и «Стоп» оставить в панели T-002.

Переход основной Python на 3.15.2 не является предварительным условием этой интеграции и сейчас имеет препятствия; см. [проверку Python](PYTHON_UPGRADE_ASSESSMENT.md). Ничего из рассмотренного не устанавливалось и не запускалось. Аудит доказывает наличие функций в коде; работоспособность на данном ПК, click-through и разные DPI ещё предстоит проверить после решения и отдельного разрешения.

## Почему текущая подсветка отсутствовала

После первоначального инструментированного smoke-test с ошибкой `Overlay geometry does not match selected window` проведён ограниченный диагностический замер собственного **скрытого** слоя при разрешённом повторном испытании. Контекст — только ранее выбранный Calculator; без мыши, снимков и действий в других приложениях.

Вызов Win32 `SetWindowPos` устанавливает правильный размер и нулевое смещение относительно выбранного окна. После `canvas.configure` положение ещё правильное. Последующий `Tk.update_idletasks()` сохраняет размер, но возвращает слой к прежнему положению Tk; собственное `geometry` Tk остаётся старым. HWND слоя при этом не меняется. Следовательно, непосредственный источник отказа — конкуренция Tk geometry manager и нативного позиционирования. Это не доказанная ошибка DPI или UIA.

Проверка RECT правильно прекращает показ. Обходить её нельзя. Диагностическое окно не показывалось, helper уничтожил свой root и завершился; процесс прототипа ранее остановлен. Штатные Stop/закрытие после успешного показа и реальный click-through этим не подтверждены. Исправление самописного renderer не внесено вследствие нового архитектурного приоритета.

## Сравнение

| Решение и проверенная версия | Реальный готовый механизм | Существенное ограничение |
| --- | --- | --- |
| Guide Cursor, `291a349008fbfb1b6b941943230dd440e4bcbe26`, MIT | Tk Canvas, box/ring/text; transparent color, ctypes extended styles | Полноэкранный слой основного монитора, нет привязки HWND, TTL/ack и надёжного общего Stop |
| pywinauto 0.6.9, `f6219c000d6d1bd676aec0486517afbac3ba9043`, BSD-3-Clause | Готовый UIA reader и `BaseWrapper.draw_outline` | Рисование прямо в DISPLAY DC, без управляемого постоянного слоя/hide/Stop |
| Windows-MCP 0.9.1, `56c1a83e436abb7dd5c017d8b013c20dc8a6f3d3`, MIT + Apache notices UIA | `show_capture_flash`, `cancel_active_flash`, layered edge windows, Pillow bitmap, готовый UIA | Импульс около 3.5 с; внутренний API; Python >=3.14; полный сервер имеет лишние побочные эффекты |
| Локальный @oai/sky 0.8.0 | Готовое получение состояния выбранного окна и действия | Публичного метода подсветки нет; лицензия на перенос кода не установлена, native helper закрыт для этого аудита |
| FlowGuide, `fbcf77ce241a93d3c3031a97609ec16f874c4864`, C#/.NET 8 WPF | Spotlight, текст шагов, UIA selectors | Нет LICENSE в проверенном дереве; admin, mouse hook, desktop fallback, автоматические действия |
| FlaUI 5.0.0, `c5e7eb7af081e68534cb6b6890a38aa791ce4168`, MIT | `IOverlayManager.Show/ShowBlocking`, четыре WinForms-полосы | Нет немедленной отмены: Sleep(duration), Dispose менеджера пуст; отдельный .NET стек |
| Python-UIAutomation-for-Windows, `05cab1972d6e08216eae5c5183f9b3d47e26266d`, Apache-2.0 | `ControlFromHandle`, поиск в поддереве и BoundingRectangle | Готовой функции renderer в изученном модуле нет |

## Windows-MCP: конкретная интеграция

Проверены [manifest](https://github.com/CursorTouch/Windows-MCP/blob/56c1a83e436abb7dd5c017d8b013c20dc8a6f3d3/pyproject.toml), lock, CI, [flash_overlay.py](https://github.com/CursorTouch/Windows-MCP/blob/56c1a83e436abb7dd5c017d8b013c20dc8a6f3d3/src/windows_mcp/desktop/flash_overlay.py), [overlay_bitmap.py](https://github.com/CursorTouch/Windows-MCP/blob/56c1a83e436abb7dd5c017d8b013c20dc8a6f3d3/src/windows_mcp/desktop/overlay_bitmap.py), UIA core/controls, control_overlay, server main, analytics и тесты.

- `show_capture_flash(capture_rect)` принимает явный `(left, top, right, bottom)`. Несмотря на название, эта функция сама не снимает экран. При `None` запрашивает прямоугольник всех мониторов; адаптер обязан запрещать такой вызов.
- `_edge_strip_rects` и `_glow_strips` создают полосы внутри переданного прямоугольника. Pillow и premultiplied BGRA используются с `UpdateLayeredWindow`; четыре окна имеют `WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE`. Нет смешивания Tk и нативной геометрии. Сам модуль описывает ранее неудачные попытки с Tk.
- `cancel_active_flash(timeout=0.25)` выставляет stop events, ждёт closed events и возвращает успех ожидания. Новый flash отменяет предыдущий. В finally вызываются DestroyWindow/UnregisterClass, но их return codes не проверяются: ack потока не доказывает успешное уничтожение всех native объектов.
- [Тесты upstream](https://github.com/CursorTouch/Windows-MCP/blob/56c1a83e436abb7dd5c017d8b013c20dc8a6f3d3/tests/test_flash_overlay.py) проверяют сигнатуры x64, явный region, отмену, узкие прямоугольники и ошибки создания. Они изучены, локально не выполнялись. CI upstream использует Python 3.14; это не подтверждение испытания на Windows 10 21H1 владельца.
- `windows_mcp.uia.ControlFromHandle(hwnd)` получает UIA элемент конкретного окна; `ButtonControl(AutomationId=...)` можно ограничить `searchFromControl`. Нужны ограниченная глубина/время и проверка единственности: стандартный first match не доказывает уникальность. Свойства AutomationId и BoundingRectangle уже реализованы.
- При импорте UIA выполняется настройка process DPI awareness; модуль COM имеет собственный жизненный цикл. Их надо изолировать и проверить, а не накладывать на существующие ручные DPI-вызовы. AST двух renderer-модулей разбирается Python 3.12, но это не поддерживаемая установка всего пакета на 3.12.

Не запускать полный `windows_mcp.__main__` ради рамки: сервер поднимает Desktop/watchdog/input hooks и по умолчанию использует PostHog при `ANONYMIZED_TELEMETRY=true`. Allowlist tools сам по себе не устраняет startup side effects. В изученном import graph прямой путь flash/UIA не требует server main, однако отсутствие фоновых эффектов надо подтвердить изолированным runtime-тестом. `Snapshot(use_annotation)` рисует в изображении, а не на рабочем экране, и задачу не решает. `control_overlay` обслуживает AI control lease/мониторы и не является минимальным API учебной подсветки.

Корневая лицензия MIT; файлы `uia` сохраняют Apache-2.0 notices исходной реализации. При копировании потребуются соответствующие уведомления обеих лицензий. Предпочтительна зависимость с pin версии и контрактными тестами внутреннего API, а не новая копия низкоуровневого кода. Выделение двух renderer-модулей с сохранением лицензии возможно как запасной вариант, но создаст собственную поддержку fork и потому не является первым выбором.

## pywinauto: UIA подходит, draw_outline ограничен

Изучена стабильная 0.6.9, а не новый HEAD 0.7. [BaseWrapper.draw_outline](https://github.com/pywinauto/pywinauto/blob/f6219c000d6d1bd676aec0486517afbac3ba9043/pywinauto/base_wrapper.py) проверяет видимость, получает rectangle, создаёт pen/brush и `CreateDC("DISPLAY", ...)`, вызывает GDI Rectangle, удаляет GDI объекты/DC. Отдельного окна нет; эффект зависит от перерисовки приложения. Нет duration, hide, текста и общего Stop. Это удобная диагностика найденного элемента, но недостаточный renderer учебного стенда. Отсутствие input window не превращает рисование в проверенный постоянный overlay.

[UIAElementInfo(handle)](https://github.com/pywinauto/pywinauto/blob/f6219c000d6d1bd676aec0486517afbac3ba9043/pywinauto/uia_element_info.py) использует ElementFromHandle. Доступны automation_id, process_id, rectangle и scoped descendants. `Application(backend="uia").connect(handle=...)` связывает PID корня: для UWP Calculator внешний ApplicationFrameHost и кнопка могут принадлежать разным PID, поэтому предпочтителен явно выбранный UIA root с проверкой реального владельца. `None` корнем использовать нельзя: это весь Desktop.

Зависимости Windows: six, comtypes, pywin32. Старые Python classifiers не удостоверяют 3.14/3.15; отсутствие верхней границы также не удостоверяет. Импорт win32functions настраивает DPI awareness, а __init__ выбирает COM apartment. Совместимость с ОС заявлена upstream, но новые Python и mixed-DPI требуют отдельных проверок. BSD-3-Clause требует сохранения лицензии/уведомлений.

## Guide Cursor и @oai/sky

[Guide Cursor](https://github.com/BenjaminTia/guide-cursor/tree/291a349008fbfb1b6b941943230dd440e4bcbe26): изучены overlay.py, guide.py, requirements и MIT LICENSE; дополнительные выводы в [предыдущем аудите](GUIDE_CURSOR_AUDIT.md). Box/ring/text реализованы, настоящую мышь renderer не двигает. Но слой занимает основной экран, команды передаются через JSON-файл с polling, нет привязки к выбранному окну, подтверждения/срока годности команды и общей отмены overlay/ffplay/TTS. DPI вызов не проверяет HRESULT, ctypes сигнатуры недостаточно определены. `--dry` отправляет визуальные команды, пропуская ожидания, и не является безопасным no-op. edge-tts использует сеть, нужны ffplay/ffprobe; слой без TTS возможен, но требуемые safety-контракты придётся писать. Нет основания считать его более проверенным на этом ПК, чем текущий прототип.

Локальный **@oai/sky 0.8.0**: прочитаны package metadata, Window2 API, Windows client JS и forwarding client. API работает с непрозрачным window id, не с нашим HWND. `get_window_state` по умолчанию включает screenshot; запрет снимков требует `include_screenshot:false`. Методов show/highlight/hide rectangle в изученном публичном Window2 API нет. Native helper не исследован как открытый исходник; package metadata не содержит license и корневой LICENSE не обнаружен. Использовать имеющийся инструмент для разрешённых действий можно в рамках его API, но переносить его private protocol или выдавать за готовую библиотеку подсветки нельзя. Никаких запросов к приложениям через него при аудите не делалось.

## Другие готовые варианты

[FlowGuide](https://github.com/Almanex/FlowGuide/tree/fbcf77ce241a93d3c3031a97609ec16f874c4864): PlaybackOverlay.UpdateSpotlight создаёт WPF hole и InstructionBubble; ShowStep ищет UIA элемент, вызывает ScrollIntoView, затем преобразует координаты. Есть ручная поправка 8 px и fallback по нормализованным координатам виртуального рабочего стола при неудаче поиска. UIAutomationService по умолчанию начинает поиск с Desktop; manifest требует administrator и PerMonitorV2; Loaded устанавливает mouse hook, есть AutoExecute с keybd_event. IsHitTestVisible=false у фигур не доказывает пропуск кликов всем окном. README заявляет MIT, но LICENSE отсутствует в проверенном дереве. До выяснения лицензии код переносить нельзя. .NET 8/WPF и OpenCvSharp добавят отдельный стек; Python обновлением это не решается.

[FlaUI 5.0.0](https://github.com/FlaUI/FlaUI/tree/c5e7eb7af081e68534cb6b6890a38aa791ce4168/src/FlaUI.Core/Overlay): IOverlayManager предоставляет Show/ShowBlocking. WinFormsOverlayManager создаёт четыре тонких OverlayRectangleForm со стилями transparent/toolwindow/topmost и ShowWithoutActivation, ждёт Sleep(duration), затем Hide/Close/Dispose. Show запускает Task.Run без возвращаемого handle отмены, Dispose менеджера пуст; мгновенный Stop из коробки не обеспечен. NETSTANDARD вариант использует NullOverlayManager, поэтому наличие DrawHighlight ещё не гарантирует показ. Поддерживаемые targets включают net48/net6/net8 Windows; требуется отдельный .NET процесс/мост. MIT, хороший диагностический API, но больше интеграции и меньше готовой отмены, чем выбранный flash.

[Python-UIAutomation-for-Windows](https://github.com/yinkaisheng/Python-UIAutomation-for-Windows/tree/05cab1972d6e08216eae5c5183f9b3d47e26266d): Apache-2.0, comtypes >=1.2.1, Windows 10 и Python 3.12 отражены upstream. `ControlFromHandle` и BoundingRectangle пригодны как готовый UIA reader. В полном изученном uiautomation.py готовая функция визуальной подсветки не найдена. Calculator demo нажимает кнопки и вводит данные — его не запускать как диагностический тест в текущем разрешении.

## Что оставить от T-004 и что проверить после решения

Сохранить спецификацию разрешений, Selection/Rect и тесты инвариантов: явный HWND, реальное владение, единственная кнопка, свежесть snapshot, нахождение rect внутри разрешённого окна, foreground и немедленное прекращение при ошибке. Проверки должны работать вокруг готовой библиотеки. Ручной UIA vtable и Tk/native renderer после принятия нового пути заменить готовыми функциями, а не продолжать расширять.

Текущий Controller скрывает слой каждый tick. Его нельзя подключить к flash без изменения жизненного цикла: это будет постоянно отменять импульс. Адаптер должен управлять show/cancel при смене шага, окна, геометрии, устаревании snapshot и Stop; невозможность подтвердить отмену означает остановку с ошибкой. Это ещё проектное предложение, реализация не начата.

Первый будущий этап — закреплённая среда и автоматические контрактные тесты, без запуска сервера/GUI. Затем отдельно согласованный Calculator smoke-test: явная кнопка, видимый импульс, прозрачность, ручной click-through владельцем, смена фокуса, перенос/resize, Stop и отсутствие оставшихся native окон/процессов. Проверить 100/125/150/200% DPI и mixed-DPI отдельно. Стилевые флаги, upstream тесты и исходники не заменяют эти испытания.

**Решение запрашивается у главного разработчика:** утвердить библиотечный Windows-MCP flash в изолированной 3.14 как следующий минимальный прототип с кратким импульсом и текстом в панели. До решения — только данный отчёт, без нового renderer и без объединения PR.
