# T-008A.2 — исправление диагностики и предложение Ribbon locator

2026-12-04. Основание: review PR18 `6190665779` и отдельное разрешение владельца на offline code/tests. Ветка `codex/t-008a2-safe-diagnostics` поверх `ab7ac6b` PR18; PR не объединяются.

## Результат исправления

Старый supervisor соединял reason/stage/count в `CAPTURE_FAILED_<reason>_<stage>_<count>`. Затем CLI передавал строку в T-006 safe_error_code, допускающий только буквы/подчёркивания. Счётчик превращал безопасную конкретную ошибку в VALUEERROR. Дополнительно прежняя regex проверяла форму, но не закрытый список причин/стадий и только префикс stderr.

Теперь общий для обоих Scanner workers `object_repository/diagnostics.py` задаёт закрытый literal allowlist причин из существующих fail/ValueError и служебные UNKNOWN_ERROR/WORKER_TIMEOUT. Добавление нового literal кода требует явного review списка; synthetic AST check обнаруживает пропущенные коды. Это статический список, не сбор кодов во время запуска.

- Wire остаётся короткой строкой `CAPTURE_FAILED:<reason>:<stage>:<completed>\n`. Reason выбирается из allowlist; stage — validation/binding/uia/root/metadata/sample_1/sample_2/final_guard/unknown; completed — строго int0..2 (число завершённых образцов, не nodes; bool запрещён).
- Supervisor создаёт CaptureFailure(ValueError) с фиксированной категорией CAPTURE_FAILED и отдельными проверенными reason/stage/completed. str(exception) содержит только категорию. CLI явно форматирует проверенные поля, повторно валидируя их на границе вывода. Пример: `CAPTURE_FAILED:MAIN_CONTEXT_NOT_FOREGROUND:binding:0`.
- Весь stderr должен соответствовать контракту и быть не длиннее256 bytes. Лишние строки/суффиксы/неизвестные коды/стадии/неверные счётчики дают `CAPTURE_FAILED:UNKNOWN_ERROR:unknown:0`. Исключения провайдера не форматируются, их имена классов и произвольные сообщения не публикуются. Traceback, stdout неуспешного worker, пути и названия окон не передаются.
- Timeout остаётся subprocess.TimeoutExpired для совместимости вызывающего кода/cleanup; CLI выдаёт фиксированное WORKER_TIMEOUT без command/output. KeyboardInterrupt сохраняет STOPPED и exit130. Ошибка worker exit2 и отсутствие автоматического retry сохранены.
- Оба workers и обе Scanner CLI используют общий контракт. `calculator_tutor/worker.py` и его safe_error_code/transport не менялись. Совместимость T-006 проверена существующими тестами. Формат Scanner stderr намеренно уточнён; потребители старой соединённой строки должны использовать новый контракт. OR0.3/visit/policy/session schemas не меняются.

Никаких изменений windows.py/scan.py/contexts.py/semantics.py, budgets/TTL/deadline/worker timeout/owner/focus/version guards, правил Name, экспорта и библиотек. Повторно использованы существующие subprocess/psutil cleanup и stdlib; зависимостей нет. Исправление approved expected-version инструкции включено отдельно: fixed10.0.19041.746 вместо display10.0.19041.1; policy не меняется.

## Проверки

Команды только offline, без загрузки UIA backend:

```powershell
python -B -m unittest discover -s tests -q
& '..\T-004\.venv\Scripts\python.exe' -B -m unittest discover -s tests -p 'test_object_repository*.py' -q
```

Python3.12.4: 204 tests, 203pass/1skip (owned-worker integration выполняется только3.14.10). Python3.14.10: 79/79 Scanner tests pass, включая фиктивный собственный процесс ожидания и его очистку, без GUI/UIA. Новые: 9 diagnostic tests с подслучаями +4 Ribbon evidence checks. Первоначальный sandbox запуск не имел доступа к TemporaryDirectory; после предоставленного tool review доступа к тестовым temp файлам обе проверки прошли. Это ограничение среды тестов, не Scanner. Никаких исходных traceback/личных путей из тестов в GitHub не публикуется.

Проверены все стадии и счётчики0/1/2 через worker→supervisor→CLI; оба workers, обе CLI, неизвестные и private-uppercase сообщения/имена классов; malformed/oversize stderr, CRLF, trailing data, invalid fields/bool, timeout, Stop, очистка только своего worker, прежний T006 behavior. Ribbon negative checks подтверждают сохранение нынешнего fail-closed: пустой ID, чужое/устаревшее состояние, неоднозначность, order/coordinates/RuntimeId/Name как неподдержанные поля selector отклоняются до чтения Name. Это не реализация или тестирование нового locator в production.

## Ribbon: что установлено офлайн

Сохранённые визиты main74/home74/view-tab67 подтверждают пустые AutomationId/className у Tab/TabItem/ToolBar/Group. Main/Home не являются двумя независимо reopened финальными посещениями. Локальные оригиналы и session с4/16 preliminary attempts сохранены без изменений; final0/Names0. Их hash inventory остаётся локально.

Текущий Provider.structure непосредственно читает ControlTypeName/AutomationId/ClassName. В установленном Windows-MCP0.9.1 `uia/controls.py` свойства AutomationId (строка733) и ClassName (756) непосредственно возвращают CurrentAutomationId/CurrentClassName COM-элемента. Scanner не обнуляет их сам. Это наблюдение о границе клиента, а не доказанная первопричина ограничений конкретного Paint provider.

По Microsoft [AutomationId не обязателен и уникален лишь среди siblings](https://learn.microsoft.com/en-us/dotnet/api/system.windows.automation.automationelement.automationelementinformation.automationid?view=windowsdesktop-11.0); [ClassName зависит от реализации](https://learn.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentclassname). [UIA может возвращать default для неподдерживаемых свойств](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-propertiesforclients). Поэтому пустота совместима с поведением provider, но без новых разрешённых наблюдений нельзя утверждать, является ли это unsupported/default или именно пустым реализованным свойством. Произвольные bulk GetAllPropertyValues/GetSupportedPropertyNames здесь не подходят: они могут запросить Name/Value/Text и посторонние данные.

В той же готовой библиотеке есть GetRuntimeId (controls.py1492), GetParentControl (1578), GetFirstChildControl (1585), GetPattern (1156) и SelectionItemPattern.IsSelected (patterns.py1005, чтение CurrentIsSelected). Новые библиотеки и scanner не требуются. Код этих функций изучен как текст, backend не импортирован. [RuntimeId — непрозрачный идентификатор для сравнения в пределах desktop](https://learn.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-getruntimeid); это не стабильный selector для паспорта и не имя команды.

## Предложение на review: scoped structural evidence, без новых live разрешений

Предлагается будущий дополнительный вид locator в общем Scanner/Builder, не специальный Paint adapter. В этом PR он НЕ реализован и существующая exact-selector policy НЕ ослаблена.

1. Сохранить exe/version/hash, PID/create-time/HWND, foreground, ownership, geometry, password guards и текущие лимиты. Корень — подтверждённое главное окно; traversal только под ним.
2. Найти стабильную цепочку предков по разрешённым type/class/непустым IDs там, где они имеются (например, фактически наблюдённые UIRibbonCommandBarDock→UIRibbonCommandBar→UIRibbonWorkPane — только кандидаты, требуется проверка повторяемости). Не использовать runtime Afx-адреса как постоянный class selector. Каждый сегмент/цель должен иметь ровно одно соответствие в своём ограниченном scope.
3. Для элемента без ID предложить строгое структурное описание: type + наличие конкретных уже разрешённых patterns + точный, неупорядоченный multiset ограниченных структурных признаков детей/предков. Это не wildcard; для данного утверждённого описания требуется ровно один результат. Enabled/offscreen — проверки доступности, а не постоянный semantic ID. Никаких index/первого совпадения/геометрических координат/пикселей/Name/Text/Value.
4. Проверять то же описание в двух независимых ручных reopened посещениях одной версии и policy; совпадение структуры/уникальности/полноты обязательно. Несколько совпадений, неизвестные свойства, hidden/truncated/password branch или изменившийся fingerprint => unsupported/stop. Не считать однократное совпадение доказанной семантикой.
5. RuntimeId можно предложить только как локальный свежий token сравнения текущего объекта (не persistent key, не перенос между запусками). Между наблюдением и использованием повторно получать разрешённое evidence и проверять binding/freshness; истёкший token отклонять. Доступность чтения и доказательство повторяемости требуют отдельного review/разрешения.
6. Для вручную выбранной вкладки потенциально полезен SelectionItem.IsSelected/SelectionContainer, только read-only boolean/доказанный owner, если pattern доступен; чтение этого состояния сейчас не выполнялось и не разрешено автоматически. Нельзя по нему одному присвоить вкладке имя Home/View. Одинаковые TabItems с одинаковыми structural properties остаются НЕРАЗЛИЧИМЫМИ; универсального безопасного способа дать им смысл без дополнительного независимого evidence нет.
7. Структурный locator сам по себе НЕ даёт разрешения читать Name или выполнять действие. Любое будущее static Name правило требует отдельного доказательства статического контекста и review политики; динамические списки/холст/заголовки/документы исключены. Холст MSPaintView59648 не заменяет Ribbon anchor. При недостатке evidence честно оставить неполный паспорт.

Обязательная матрица будущих synthetic tests locator: одинаковые siblings/перестановка, чужой HWND/PID/ancestor, смена фокуса/версии/геометрии, недоказанная семантика, устаревший/reused runtime token, несовпадение reopened fingerprint, изменение pattern support, неполное дерево, password/dynamic-content branch; ни одного выбора по порядку и ни одного чтения Name. Текущие4 negative tests только подтверждают действующие запреты, не приёмку будущего алгоритма.

## Контрольная точка

Первичная причина старой ошибки menu-select остаётся UNKNOWN: исходные details не сохранены. Исправленный контракт поможет лишь будущему разрешённому запуску; не восстанавливает утраченное evidence.

Новый план на review: принять diagnostic fix; отдельно утвердить допустимый structural locator/evidence schema и synthetic реализацию; только затем согласовать bounded preliminary повтор в новой разрешённой сессии с конкретными контекстами, нулевыми Name и прежними квотами. Не расходовать остаток текущей session автоматически и не объявлять popup/view kind установленным без наблюдений. Финальная policy и финальное исследование требуют нового разрешения владельца. Текущий PR остановлен перед этим gate. Paint/GUI/UIA не вызывались; установки и merge не выполнялись.
