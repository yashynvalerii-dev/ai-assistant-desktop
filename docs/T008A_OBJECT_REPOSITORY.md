# T-008A — Object Repository: сбор, Builder и экспорт

2026-12-03. Реализация для review по решению [Issue #13](https://github.com/yashynvalerii-dev/ai-assistant-desktop/issues/13#issuecomment-7393868109). После отдельного разрешения выполнен первый ограниченный сбор Notepad; фактические результаты и ограничения — [T008A_WINDOWS_ACCEPTANCE.md](T008A_WINDOWS_ACCEPTANCE.md). Учебник создаёт ChatGPT после получения реального паспорта; import/Validator/Runner относятся к T-008B.

## Что переиспользовано

- Существующий Passport Builder `build(sources)` — побайтная копия kit с SHA256/provenance в [UPSTREAM.md](../integrations/passport_builder/UPSTREAM.md). Оригинальный kit не изменён. Структурные keys и ambiguity/counts строит kit; обёртка связывает annotations с его каталогом, не создаёт второй алгоритм ID.
- Существующий MTA loader Windows-MCP 0.9.1 из PR #7/T-006, готовые `ControlFromHandle`, `GetFirstChildControl`, `GetNextSiblingControl`, `GetPropertyValue`. Source audit pinned installed library: availability properties 30031/30040/30043/30037/30036 для Invoke/Text/Value/Selection/SelectionItem. Не используются действие паттерна, чтение DocumentRange/Value/Name, Desktop tree или renderer.
- Уже установленная Python 3.14.10 venv для capture; Python 3.12 достаточно для offline prepare/preview/export/verify. Новых зависимостей, MCP-сервера, телеметрии и новых GUI нет. Portable winapp в проверенных PATH/каталогах не найден; его отсутствие на всём ПК не утверждается. Для MVP выбран уже имеющийся scoped UIA backend, установки не требуются.

## Границы и безопасность

Выбор только одного явного HWND либо foreground после ограниченного отсчёта; обязательный expected-exe. Проверяются root/видимость/не-minimized/foreground, реальный exe, PID/create-time, geometry, принадлежность UIA процесса и native child окна. Смена/закрытие/перемещение окна или фокуса блокирует сбор. Нет перечисления других приложений, запуска Notepad, активации окон, input, clipboard, файловых диалогов или screenshots. Меню/отдельные окна не открываются автоматически; отдельные top-level диалоги не обходятся вместе с главным окном.

Ровно два последовательных snapshot одного контекста: не более 512 узлов/12 уровней/2 с между вызовами на snapshot, интервал 0.25 с. Навигация использует последовательные first-child/next-sibling вместо eager GetChildren. Один COM вызов может зависнуть дольше Python deadline; собственный supervisor ограничивает весь worker 12 с, Ctrl+C/timeout завершает только его process tree. Реальный provider hang не испытывался; отдельный тест собственного спящего процесса подтвердил cleanup в существующей 3.14 среде. Это не жёсткая realtime-гарантия Windows. Не закрывать CLI принудительно через Task Manager во время исследования; использовать Ctrl+C.

Собираются только type/AutomationId/class, enabled/offscreen, структура, признаки усечения и availability пяти паттернов. Password branch пропускается до чтения её идентификаторов. Pattern evidence = observed/unknown, `actionTested=false` всегда. Обнаруженный TextPattern не доказывает возможности безопасного ввода/выделения. Неизвестная версия/локаль помечаются unknown/und, источник метаданных сохранён.

Capture создаёт **новый** локальный каталог с `capture.json` и `REVIEW.txt`. Последний показывает все structural identifiers и application/context labels для проверки человеком: эти поля всё ещё могут быть приватными. Ни один из этих двух файлов не передаётся автору или в GitHub. Экспорт требует явного `--reviewed-identifiers`; автоматическая фильтрация не заменяет просмотр. Подозрительные/неподдержанные идентификаторы удаляются вместе с зависимой ветвью, без тихого переименования локатора; потери покрытия отмечаются. Консервативный ASCII фильтр может исключить легитимный контрол — это ограничение, не повод угадывать locator.

## Реальные форматы

Локальный capture v`capture-1`: строго `schemaVersion,application,context,samples,coverage,tools`. Один snapshot: `windows:[{elements:[root]}]`; node строго type/automationId/className/isEnabled/isOffscreen/children и необязательные childrenHidden/patterns. Нет names/values/titles/HWND/PID/exe paths/coordinates. Это структурная проекция, а не произвольный raw WinApp JSON.

Application: `id,version,locale,versionSource,localeSource`; источники file_version/UIA.Culture либо явные user_supplied/unknown. Tools: scannerVersion/backend/backendVersion, offline-projection никогда не объявляется реальным UIA сбором. CLI prepare принимает каталог/ZIP с двумя–16 `*-full.json` в таком структурном формате; старые dumps с дополнительными полями намеренно отклоняются. Приватные старые fixtures не конвертируются автоматически.

Author passport schemaVersion=`0.2` расширяет catalog/pages/структурные keys Builder v0.1: application/context/coverage; у catalog row — repeatStable и patterns `{available:bool|null,evidence:observed|unknown,actionTested:false}`. `repeatStable` означает одинаковую кратность структурной группы в повторных снимках, не уникальность или доказанную постоянную identity. Проверяйте отдельно count/ambiguousAutomationIds/coverage/meaningVerified. Отсутствие AutomationId сохраняется как отсутствие данных, не как разрешение на действие.

Экспорт: `passport.json`, `ai_reference.md`, `manifest.json`, `REPORT.txt`. Manifest содержит хеш точных байтов passport.json, ai_reference.md и REPORT.txt, coverage, версии/источники инструментов, SHA256 kit, признак ручного просмотра. Хеши считаются после privacy filtering и окончательной сериализации. Checksum обеспечивает целостность, не подпись/аутентичность локального capture и не доказательство допустимости действия. `verify` не является Lesson Validator и не исполняет импорт.

Строгий loader отклоняет duplicate keys/NaN/Infinity, неверные nested types, лишние поля, bool вместо int, превышение глубины/узлов/размеров. До 2 MB на snapshot, 8 MB суммарно, 16 samples; ZIP до 64 записей, без extraction, traversal/absolute paths/encryption, с лимитом compression ratio 100. Не используется старый kit load/main/START.bat. Выходные каталоги не перезаписываются.

Новый passport v0.2 **не совместим** с существующим Lesson Validator v0.1 без согласованного расширения в T-008B. Course schema/операции здесь не изобретены. Первый минимальный урок выбирается ChatGPT только по фактически подтверждённым возможностям; input/selection/Undo/clipboard сейчас не реализованы этим инструментом.

## Команды будущего ограниченного исследования

Выполнять из корня worktree T-008A. Соседний `T-004/.venv` — уже установленная среда; путь не является требованием для будущей поставки. Capture ниже требует отдельного разрешения владельца на конкретное окно/проход; уже выполненный ограниченный запуск описан отдельно. Не повторять его автоматически.

1. Владелец вручную открывает штатный Notepad с новым пустым несохранённым документом. Не использовать окно с личным документом. Проверить, что это обычный `System32/notepad.exe`; при executable mismatch остановиться и диагностировать, не ослаблять проверку.
2. Запустить команду и в течение пяти секунд вручную активировать это окно. Не менять окно/фокус до завершения двух снимков. Не требуется писать текст, открывать меню или читать буфер обмена.

```powershell
& '..\T-004\.venv\Scripts\python.exe' -B -m object_repository capture --approved-readonly --confirm-empty-document --foreground --delay 5 --expected-exe "$env:WINDIR\System32\notepad.exe" --context main --out '.local\notepad-capture-01'
```

3. Предпросмотр локально (без GUI и без передачи данных):

```powershell
python -B -m object_repository preview '.local\notepad-capture-01\capture.json'
```

4. После проверки **всех** identifiers/labels человеком:

```powershell
python -B -m object_repository export '.local\notepad-capture-01\capture.json' --reviewed-identifiers --out '.local\notepad-author-01'
python -B -m object_repository verify '.local\notepad-author-01'
```

При повторном исследовании выбрать новые выходные каталоги, не удалять предыдущие. Отсутствие полной структуры/паттернов и ошибки записать как ограничения; не выдавать синтетический fixture за паспорт реального Notepad. Владелец вручную передаёт четыре файла author package ChatGPT после просмотра. В публичный GitHub — только обезличенный отчёт о покрытии/ошибках, без raw/capture/личных данных. Дополнительные контексты/диалоги и обучение согласуются отдельно.

## Автоматические проверки

```powershell
python -B -m unittest discover -s tests -q
& '..\T-004\.venv\Scripts\python.exe' -B -m unittest discover -s tests -p test_object_repository.py -v
python -B -m object_repository --help
```

Тесты только синтетические и собственный спящий process: parser/ZIP limits, private-branch filtering, exact upstream keys/provenance, repeated keys/ambiguity/coverage, hash tampering, scope/identity/focus/deadline, no action/text methods, refusal without approval, CLI pipeline и own-worker timeout. Первый реальный структурный паспорт Notepad получен; это не проверка действий/обучения. Результаты — в отдельном отчёте приёмки.

Итог: Python 3.12 — 134 теста, 133 успешно, один worker-only integration пропущен; существующая Python 3.14.10 — 19/19 тестов T-008A успешно, включая реальное завершение собственного спящего процесса без UIA/GUI. Регрессия 115 тестов T-006 сохранена. `--help` обоих CLI проверен без backend import/живого сканирования.

## Разрешение следующего этапа

Нужно отдельное согласие на приведённую capture-команду: два read-only снимка одного вручную выбранного пустого штатного Notepad, ограниченная UIA структура/availability, локальные файлы и ручной предпросмотр. Это не разрешение на ввод, clipboard, screenshots, связанные диалоги/файлы, запуск Resolve, установки или merge. Скрипт сам Notepad не запускает. Условия owner approval не заменяются CLI flags.

Ошибки worker передаются только как safe code/stage/completed-count. Нативные сообщения/заголовки/пути не выводятся. Отказ свёрнутому или неактивному окну — ожидаемый guard, не повод автоматически активировать приложение.
