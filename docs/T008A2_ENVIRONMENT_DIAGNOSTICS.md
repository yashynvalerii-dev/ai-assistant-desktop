# T-008A.2 — безопасные подпричины EnvironmentGuard

2026-12-04. Основание: [review PR21](https://github.com/yashynvalerii-dev/ai-assistant-desktop/pull/21#pullrequestreview-6195221549), отдельное разрешение владельца на offline fix/tests. Ветка codex/t-008a2-environment-diagnostics поверх48e5811 PR21; отдельный stacked PR. Старый live result PAUSE_ENVIRONMENT_UNKNOWN до bind остаётся фактом; его исходная подпричина не сохранена и не восстановлена. Ни Paint, ни native/foreground/UIA проверка в этой работе не запускались.

## Закрытый контракт диагностики

Основной код остаётся **PAUSE_ENVIRONMENT_UNKNOWN**, str(EnvironmentPause) содержит только его. Добавлено отдельное типизированное поле environment_subreason; наружу оно попадает как environmentSubreason. Любое неизвестное/неверное значение заменяется на UNKNOWN. Повторный check того же guard повторно выдаёт сохранённую безопасную паузу без API/retry.

| Подпричина | Место отказа |
|---|---|
| API_RESOLUTION | Импорт/загрузка системных DLL, разрешение функций, настройка ctypes signature |
| WTS_QUERY | False/exception WTSQuerySessionInformationW |
| WTS_SHAPE | Null pointer, неверный размер enum или неизвестный enum state |
| WTS_RELEASE | Exception при освобождении полученного WTS buffer, если ранее не было первичного отказа |
| DESKTOP_HANDLE | Не удалось получить thread/desktop handle |
| DESKTOP_IO_QUERY | False/exception запроса UOI_IO |
| DESKTOP_IO_SHAPE | Длина ответа UOI_IO не равна ожидаемому размеру BOOL |
| CLOCK_QUERY | Ошибка QueryUnbiasedInterruptTime/QueryInterruptTime/monotonic read |
| SAMPLE_SHAPE | Неверные типы/поля sample, нечисловое/нефинитное monotonic значение |
| CLOCK_SAMPLE_WINDOW | Обратный интервал или неопределённость clock sample более250ms |
| UNKNOWN | Непредусмотренный безопасный fallback, не догадка о native причине |

Ошибки API и malformed responses различаются собственным literal code, не GetLastError/message. Нет traceback, exception/class name, desktop/user/domain/path/title, HWND/PID/handle/pointer или произвольного native debug. WTS cleanup выполняется и при malformed response; его вторичный отказ не маскирует первую безопасную причину. Если единственный отказ — cleanup, сообщается WTS_RELEASE. Native ошибки не stringify/serialize; context цепочки не публикуются.

Worker использует прежний bounded IPC: CAPTURE_FAILED:reason:stage:completed с optional :environmentSubreason только при reason=PAUSE_ENVIRONMENT_UNKNOWN. Парсер проверяет всю stderr (≤256bytes), закрытые reason/stage/subreason, completed0..2; suffix для другой причины, unknown/oversize/private/trailing input отклоняются. Старые frames без suffix и остальные коды совместимы. CaptureFailure хранит отдельные поля, str остаётся CAPTURE_FAILED. Старые T006 safe_error_code/transport не менялись.

CLI форматирует environment pause в safe JSON. Прямой CLI отказ содержит code/schemaVersion/environmentSubreason, worker отказ дополнительно stage/completed. Никаких полей исходного exception. Пример НЕ результат живого испытания:

```json
{"schemaVersion":"environment-check-1","code":"PAUSE_ENVIRONMENT_UNKNOWN","environmentSubreason":"DESKTOP_IO_SHAPE"}
```

Существующие PAUSE_SESSION_NOT_ACTIVE/LOCKED_OR_SECURE_DESKTOP/RESUME_DETECTED/CLOCK_DISCONTINUITY, sticky pause,100ms cache, forced phase checks, пороги250ms/2s, foreground/owner/identity/version guards, quotas/TTL и worker timeout12s сохранены. Поведение не ослаблено ради прохождения Native probe; invalid enum данные теперь явно WTS_SHAPE, а не предположительно disconnected. Новых зависимостей/мониторов/GUI компонентов нет.

## Проверка ABI по официальным источникам

Все сигнатуры проверены по Microsoft Learn; тест только mock загружает DLL-функции и проверяет argtypes/restype без вызова настоящих функций.

| API | ctypes контракт и интерпретация |
|---|---|
| WTSQuerySessionInformationW | BOOL(HANDLE,DWORD,int,void**,DWORD*); local server=None, current session=0xFFFFFFFF, info class8=WTSConnectState. Выходной LPWSTR* ABI представлен void** для скалярного enum buffer, без декодирования строк. Enum32bit, ответ ровно4bytes; допустимые WTSActive..WTSInit=0..9, active только0 |
| WTSFreeMemory | VOID(void*), освобождение ровно полученного buffer, включая failed shape; произвольные структуры WTSInfoEx не запрашиваются |
| GetCurrentThreadId/GetThreadDesktop | DWORD()/HANDLE(DWORD); zero => DESKTOP_HANDLE; handle borrowed, CloseDesktop не вызывается |
| GetUserObjectInformationW | BOOL(HANDLE,int,void*,DWORD,DWORD*); index6=UOI_IO, BOOL buffer4bytes. API False отдельно от успешного non-input boolean; latter сохраняет PAUSE_LOCKED_OR_SECURE_DESKTOP. Непредусмотренный размер по-прежнему fail-closed, не игнорируется |
| QueryInterruptTime | VOID(uint64*), None/void return НЕ считается ошибкой BOOL |
| QueryUnbiasedInterruptTime | BOOL(uint64*), zero — CLOCK_QUERY; значения100ns, unsigned64, unbiased исключает sleep/hibernate |

Источники: [WTS query](https://learn.microsoft.com/en-us/windows/win32/api/wtsapi32/nf-wtsapi32-wtsquerysessioninformationw), [WTS info class](https://learn.microsoft.com/en-us/windows/win32/api/wtsapi32/ne-wtsapi32-wts_info_class), [WTS enum](https://learn.microsoft.com/en-us/windows/win32/api/wtsapi32/ne-wtsapi32-wts_connectstate_class); [GetThreadDesktop](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getthreaddesktop), [GetUserObjectInformationW](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getuserobjectinformationw); [QueryInterruptTime](https://learn.microsoft.com/en-us/windows/win32/api/realtimeapiset/nf-realtimeapiset-queryinterrupttime), [QueryUnbiasedInterruptTime](https://learn.microsoft.com/en-us/windows/win32/api/realtimeapiset/nf-realtimeapiset-queryunbiasedinterrupttime).

Типы DWORD/BOOL/enum=4bytes, uint64=8bytes, HANDLE/pointer по разрядности; WinDLL calling convention сохранена. Системные функции не вызывались, реальные return sizes/availability на ПК не измерены. Это проверка соответствия declarations документации, не доказательство конкретной причины прежней ошибки. Отказ загрузки/формы ответа остаётся паузой, а не основанием менять access rights/контракты Windows API.

## Synthetic регрессия

17 новых методов покрывают каждую подпричину и fault site, оба QueryUnbiased вызова, VOID result, malformed enum/pointer/size, cleanup без маскирования, sticky/no retry, private exception/class/fields, неизвестные и недопустимые suffix, сохранение subreason worker→supervisor→formatter, scalar ABI types/args, environment-only worker без Binding/capture, parent timeout/Stop/cleanup и безопасный one-shot CLI без перезаписи. Документированные native interfaces проверены mock; local ctypes test buffers — синтетическая память, не данные Windows.

Mock-only suite: Python3.12.4 **254 tests:253pass/1skip**; Python3.14.10 Scanner **129 tests:128pass/1skip**. Existing real-owned-process/native integration test намеренно исключён из запуска на обоих runtime ввиду текущего запрета, без изменения исходного test. Остальные T006/Scanner/Locator/diagnostic/Builder tests прошли. Новые WinDLL и subprocess probe launch полностью mock; реальные Windows API/Paint/UIA/foreground-check не выполнялись.

Сохранены контрольные хеши3 исходных Paint captures/REVIEW и отчёта последнего PAUSE из PR21; structural-1, blocked View candidate, policy/nameRules и старые PR не менялись. Кодовой цепочке PR21→новый fix не делался merge/rebase/force push.

## Минимальный следующий gate — только после нового разрешения

Для диагностики нужен **только EnvironmentGuard**, не Paint. Пользователь остаётся у разблокированного ПК; не требуется переключаться в другое окно, раскрывать меню или менять sleep/lock настройки. Запросить разрешение на одну NativeEnvironment sample в одном собственном worker: API resolution, current-session WTSConnectState, UOI_IO своего thread desktop и clock reads. Никаких foreground HWND/PID/window queries/привязки/UIA/Name/document/clipboard/screenshots/input.

Подготовлена команда из корня отдельной рабочей копии этой ветки; используется существующая Python3.14.10 venv. Путь вывода новый, файл не должен существовать:

```powershell
$py = '..\T-004\.venv\Scripts\python.exe'
& $py -B -m object_repository.environment_check --approved-native-check --out '.local\environment-native-once-01\report.json'
```

**Эта команда сейчас не выполнялась.** Новый небольшой entry point переиспользует прежний supervisor/run_capture/worker/stop_owned, а не отдельный диспетчер. Worker environment-only не импортирует capture/windows backend и вызывает EnvironmentGuard.check(force=True) ровно один раз; supervisor не делает предварительный второй environment check. Timeout12s/cleanup только собственного worker сохранены. Схема report строго schemaVersion/code/environmentSubreason, без дополнительных native деталей. READY => exit0, pause/error => exit2, Ctrl+C => STOPPED/130; никаких повторов. Один sample не является проверкой sleep/resume detection или proof всех API/состояний ОС.

После команды прочитать только safe report, сообщить code/subreason в PR21/Issue13 и остановиться. Даже READY не разрешает bind/foreground/Locator/Paint, а PAUSE_* не доказывает старый сон/lock. Новое permission на повтор/дальнейшие этапы отдельно. Финальное исследование/установки/merge запрещены. Текущая работа завершена на offline контрольной точке перед разрешением на эту команду.
