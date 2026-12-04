# T006: переносимый урок Calculator — офлайн-срез

Дополнение после review PR25: актуальный контракт записи/восстановления Journal
описан в [T006_JOURNAL_CORRECTION.md](T006_JOURNAL_CORRECTION.md). Прежнее описание
shared `.next` и его коллизии ниже относится к исходному срезу PR25.

Дата: 2026-12-05. Основание: Issue #13, решения
[7424951985](https://github.com/yashynvalerii-dev/ai-assistant-desktop/issues/13#issuecomment-7424951985)
и [7426577452](https://github.com/yashynvalerii-dev/ai-assistant-desktop/issues/13#issuecomment-7426577452).

Статус: **BLOCKED_REAL_PASSPORT / SYNTHETIC_ONLY**. Реальная готовность полного
product DoD не заявляется. Урок проверен на синтетическом адаптере существующего
T006; новых окон и действий с приложениями не было.

## Инвентаризация и зависимости

- Сохранены T006 LessonSession, Engine, Executor, FlashLease и единственный Journal.
  Панель, IPC, worker, WindowsTarget и его проверки не заменялись.
- В существующих локальных результатах проекта обнаружены паспорта Notepad.
  Утверждённый повторно снятый OR Calculator 0.3 с безопасным локатором дисплея
  не найден. Ранее испытанные кнопки Calculator и жёстко заданные STEPS в T006
  не подменяют такой паспорт. Общесистемного поиска личных файлов не выполнялось.
- Источник Validator — существующий Lesson_Validator_Kit, найденный внутри
  установленного Passport_Builder_Kit; SHA256 оригинала:
  `7a97db161dd1612687155258905b7a5d0b27d2c2098c5195d6e290e42aa5d794`.
  Алгоритм сохранён как `_validate_legacy`; происхождение отмечено рядом с копией.
- Для OR0.3 используется существующий `context_export.export_contexts` и общий
  неизменённый Passport Builder. Второго Validator/Runner/Scanner нет.
- База отдельной ветки — PR #15/head `8c649ae747ef57bab76f0efac74f618b495f285d`:
  это зависимость OR0.3 поверх PR #14 и существующего T006/PR #12.
  Поэтому PR направлен в ветку PR #15 для малого изолированного diff.
  Работы Paint PR #18–24 не входят в новую ветку; их ветки и результаты сохранены.
  Перед будущим merge потребуется согласованная интеграция зависимостей архитектором.

## Изменения

`integrations.lesson_validator.lesson_validator.validate` сохраняет старый API
`validate(lesson, passport)`. Добавлены явные `policy=` и `visits=` для OR0.3.
Один schemaVersion не превращает старый паспорт в новый: экспорт повторяется
из двух визитов через существующий Builder, затем весь паспорт сравнивается
с воспроизведённым. Проверяются сессия, повторное открытие, политика, корень
контекста, версия приложения, полнота, уникальность и видимость. Только пригодные
ссылочные объекты проецируются в существующие проверки Kit. Для действия требуется
Button/AutomationId/Invoke; для результата — Text/CalculatorResults. Статическая
согласованность данных не доказывает происхождение, смысл или live-доступность.

`calculator_tutor.portable.compile_lesson` читает ограниченный JSON без дубликатов
ключей, NaN, произвольных команд и исполняемых выражений. После Validator создаётся
неизменяемый LessonPlan с неизменяемыми Step/ResultCheck и SHA256 связанного пакета.
Мутация исходного JSON не меняет сессию. Это доверенный программный API, не изоляция
от произвольного Python-кода. Существующие Session/Engine принимают `plan=`;
Executor проверяет принадлежность каждого Step конкретному plan.

Первый профиль намеренно ограничен пятью переходами C → 9 → + → 5 → =.
Это параметризация существующего T006 данными, а не поддержка произвольных уроков
или приложений. До reviewed паспорта разрешён только `dataOrigin=synthetic` и
явный `Executor(..., simulation=True)`; обычный Executor отвергает такой plan.
У WindowsTarget остаётся прежний guard `step in STEPS`, native portable-запуска нет.

## Фактический JSON-контракт

Пример: `examples/calculator_9_plus_5.synthetic.json`, версия урока **0.2**,
паспорт — **0.3**. Это разные схемы. Верхний уровень:

`schemaVersion, application, applicationVersion, language, title, lessonId,
lessonVersion, adapterId, dataOrigin, passportSha256, contextPolicySha256,
evidenceSha256, steps`.

Шаг: прежние `id, page, target, explanation, demonstration, practice, reset,
verification` плюс `label, before, after, result_check`. `target` — семантический
ключ из OR, `page` — контекст. `before/after` задают ограниченное состояние T006.
Демонстрация — только `highlight_then_click`, 3500 мс, один Invoke после прежних
проверок/остановки подсветки. Неизвестные действия и поля отклоняются.

Первые четыре проверки имеют `result_check={"type":"manual_confirmation"}`.
Последняя — `{"type":"calculator_display_equals","expected":"14","target":
"<семантический ключ дисплея>"}`. Placeholder в этом описании не является локатором;
в проверяемом JSON записан точный синтетический ключ.

Синтетическая версия приложения `0.0.0` не представляет версию установленного
Calculator. Генератор `examples.calculator_synthetic_fixture` создаёт только
фикстуры в памяти, использует общий Builder для OR и явно отмечает паспорт
`dataOrigin=synthetic`. Производственные экспортер и схема OR не изменены.
SHA в уроке считаются по каноническому `object_repository.data.dump`, а не по
оформлению JSON-файла. Для валидации сохраняются policy и оба исходных визита.

## Результат, практика, остановка и журнал

- `VERIFIED`: свежая (≤250 мс), типизированная, scoped синтетическая observation
  того же result target содержит разрешённое значение `14`.
- `NOT_VERIFIED`: разрешённое наблюдаемое значение `0`, `9` или `5` не равно `14`.
- `UNKNOWN`: нет reader, неизвестное значение, просроченные/неподтверждённые данные,
  другой target/источник либо ошибка reader. Произвольные сообщения не журналируются.
- Guard/Stop до и после чтения сохраняют безопасную остановку; они не превращаются
  в успешную проверку. Результат относится к моменту observation, не к вечному состоянию.
- Manual confirmation — отдельное событие `self_reported`, статус всегда UNKNOWN.
  Навигация при UNKNOWN возможна как раньше, но не означает mastery.
  NOT_VERIFIED блокирует переход. Новый чекбокс или дополнительный GUI-шаг не добавлен:
  `Engine.confirm_manual` пока только программный API офлайн-среза.
- Практика, проверка, переход и ручное восстановление не посылают ввод. Повтор показа
  использует тот же демонстрационный путь и явное подтверждение восстановления.
  Сохраняются Stop, отмена FlashLease, ограничения свежести и запрет retry ввода.

Тот же Journal пишет JSONL и опциональный JSON checkpoint: session/lesson/app IDs,
версии и хеши, шаг/этап, expected_state_id, verification_status и confidence.
Сохраняются 160 событий/64 KiB; переполнение или ошибка записи останавливает Engine.
Checkpoint заменяется через временный файл; коллизия не разрешается перезаписью.
`auto_resume=false`: восстановление процесса/урока из файла пока не реализовано.
Сырые UIA-строки, дисплей, HWND/PID, личные документы и ввод пользователя не пишутся.
Ошибки bind/ready/show/check фиксируются закрытым результатом `blocked_or_unknown`.
При отказе носителя последнюю ошибку нельзя гарантированно записать на тот же носитель.

## Воспроизведение офлайн

Из корня ветки, существующим Python с tkinter (окон не будет):

```powershell
python tests/run_offline_suite.py
```

Запускатель принудительно запрещает конструкторы Tk/Toplevel/Tcl, нативных DLL
и дочерних процессов; исключает существующий реальный процессный integration test.
Для существующего Python 3.14.10 без tkinter:

```powershell
<python-3.14.10> tests/run_offline_suite.py --portable-only
```

Здесь `<python-3.14.10>` — путь к уже установленному интерпретатору, не команда установки.
Чтобы сформировать только синтетический пакет и проверить его (новая пустая папка):

```powershell
python -m examples.calculator_synthetic_fixture --out .local/calculator-synthetic
python -m integrations.lesson_validator.lesson_validator .local/calculator-synthetic/lesson.json .local/calculator-synthetic/passport.json --policy .local/calculator-synthetic/policy.json --visits .local/calculator-synthetic/visits.json
```

Ожидается PASS (static only) с предупреждениями о неподтверждённом смысле/отсутствии
live proof. Эти команды не открывают Calculator и не запускают MCP/телеметрию.

## Фактические испытания

- Python 3.12.4: **182 теста, 181 успешен, 1 исключён** (реальный процессный тест),
  `tests/run_offline_suite.py`. Все старые тесты панели/IPC/сессии сохранены.
- Существующий Python 3.14.10: **41/41**, `--portable-only`, включая старый T006.
  Полный запуск в этой среде ранее выявил отсутствие tkinter (5 ошибок старых
  тестов); ничего не устанавливалось. Эти GUI-зависимые модули затем прошли в 3.12.4
  на подставных виджетах под запретами конструкторов. Общая проблема комплектации
  3.14 не выдается за исправленную.
- 13 новых тестовых методов включают многочисленные варианты отказов: JSON/размер/
  дубликаты/действия/версия, подмена паспорта и SHA, отсутствие policy/визитов,
  смешанные сессии, reopen, неполнота/password/privacy/hidden/ambiguous,
  manual≠VERIFIED, stale/foreign observation, Stop до ввода и во время контура,
  guard после чтения, запрет неразрешённого ввода, ошибка Journal/checkpoint.
- Полный synthetic E2E: пять шагов, один повтор, шесть демонстрационных Invoke
  только на fake target; практика не вызывает Invoke. Финал VERIFIED/complete,
  checkpoint без auto-resume, затем Stop. UNKNOWN/NOT_VERIFIED проверены отдельно.

## Контрольная точка

Передать этот код архитектору. Следующая зависимость — reviewed Calculator OR0.3
и отдельная согласованная процедура проверки безопасного result locator.
Затем адаптация существующего native reader и подключения переносимого урока
к существующей панели/IPC по review. Текущий CLI панели по-прежнему запускает
legacy T006, не новый JSON; не заявляется готовым к живому product испытанию.

EnvironmentGuard, foreground-check, Paint, UIA и реальные действия не запускались.
Установок, изменений Windows и слияний не было. Исходные Notepad/Calculator
материалы не изменялись и не публиковались. К следующим исследованиям не переходить.
