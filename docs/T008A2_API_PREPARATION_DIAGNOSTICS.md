# T-008A.2 — точная диагностика подготовки Windows API

2026-12-04. Основание: [review PR22](https://github.com/yashynvalerii-dev/ai-assistant-desktop/pull/22#pullrequestreview-6196497784) и отдельное разрешение владельца на offline code/tests. Ветка codex/t-008a2-api-preparation поверх1762653 PR22; отдельный stacked fix. Прежний live result API_RESOLUTION сохранён, его конкретный symbol не известен. В этой работе ни WinDLL/Windows API на настоящей системе, ни Paint/UIA/foreground-check не выполнялись.

## Изменение

NativeEnvironment.__init__ теперь разделён на import ctypes/types, load каждой из3 DLL, lookup каждого из7 exports и signature setup/readback. Общий код **PAUSE_ENVIRONMENT_UNKNOWN**, coarse environmentSubreason=API_RESOLUTION и sticky stop сохранены. Новое отдельное поле **environmentApiStep** имеет закрытый literal enum, а не содержимое exception или динамическое loader сообщение.

| Подготовка | Безопасные API step |
|---|---|
| ctypes/types import | CTYPES_IMPORT |
| user32/kernel32/wtsapi32 load | DLL_LOAD_USER32 / DLL_LOAD_KERNEL32 / DLL_LOAD_WTSAPI32 |
| GetCurrentThreadId | EXPORT_GET_CURRENT_THREAD_ID / SIGNATURE_GET_CURRENT_THREAD_ID |
| GetThreadDesktop | EXPORT_GET_THREAD_DESKTOP / SIGNATURE_GET_THREAD_DESKTOP |
| GetUserObjectInformationW | EXPORT_GET_USER_OBJECT_INFORMATION_W / SIGNATURE_GET_USER_OBJECT_INFORMATION_W |
| WTSQuerySessionInformationW | EXPORT_WTS_QUERY_SESSION_INFORMATION_W / SIGNATURE_WTS_QUERY_SESSION_INFORMATION_W |
| WTSFreeMemory | EXPORT_WTS_FREE_MEMORY / SIGNATURE_WTS_FREE_MEMORY |
| QueryInterruptTime | EXPORT_QUERY_INTERRUPT_TIME / SIGNATURE_QUERY_INTERRUPT_TIME |
| QueryUnbiasedInterruptTime | EXPORT_QUERY_UNBIASED_INTERRUPT_TIME / SIGNATURE_QUERY_UNBIASED_INTERRUPT_TIME |
| Непредусмотренное/невалидное значение | UNKNOWN |

load/prepare не повторяют попытки и не переходят к следующей функции после отказа. Null loader result и отсутствующий/noncallable export отклоняются. Signature factory, присваивание argtypes/restype и чтение их обратно выполняются в одном конкретном SIGNATURE шаге; silently-not-applied signature тоже вызывает паузу. Вызова полученных функций в конструкторе нет. Список DLL/символов/сигнатур и порядок подготовки прежние, альтернативные DLL/clock fallback не добавлялись.

EnvironmentGuard сохраняет api step при повторной sticky паузе. Worker→supervisor→CLI передают его отдельным проверяемым полем. IPC suffix допускается только для PAUSE_ENVIRONMENT_UNKNOWN/API_RESOLUTION; enum включает цифры только в фиксированных DLL_LOAD_*32 значениях, не произвольные числовые сообщения. Full stderr≤256bytes, old stage/count и закрытые allowlists сохранены. Старые frames/reports без API step принимаются. Unknown/malformed/private/trailing/wrong-context fields отклоняются или санитизируются в UNKNOWN; GetLastError, exception strings/classes, system paths, handles/user/window data не выводятся. Основной str(EnvironmentPause) всё ещё PAUSE_ENVIRONMENT_UNKNOWN.

Пример гипотетического отказа, **не новый live результат**:

```json
{"schemaVersion":"environment-check-1","code":"PAUSE_ENVIRONMENT_UNKNOWN","environmentSubreason":"API_RESOLUTION","environmentApiStep":"EXPORT_QUERY_INTERRUPT_TIME","checkScope":"API_PREPARATION"}
```

Поля environmentApiStep допустимы только при API_RESOLUTION; checkScope может быть только API_PREPARATION. Они не дают разрешения на действие. Старые foreground/owner/identity/version/geometry checks, quotas/TTL/scan deadlines, sticky pause/Stop, environment sampling/cache thresholds, WTS/UOI_IO/clock interpretation не ослаблены. Structural-1 и blocked View candidate не менялись. Новых dependencies/системных настроек/компонентов нет.

## Офлайн-сверка Windows10 и ABI

| Экспорт / DLL | Объявление, проверенное по Microsoft |
|---|---|
| GetCurrentThreadId / Kernel32 | DWORD(void); поддержка с WindowsXP — [документация](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getcurrentthreadid) |
| GetThreadDesktop / User32 | HANDLE(DWORD), borrowed handle; Windows2000 — [документация](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getthreaddesktop) |
| GetUserObjectInformationW / User32 | BOOL(HANDLE,int,void*,DWORD,DWORD*); Windows2000, UOI_IO поддерживается на целевой Windows10 — [документация](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getuserobjectinformationw) |
| WTSQuerySessionInformationW / Wtsapi32 | BOOL(HANDLE,DWORD,int,void**,DWORD*); local scalar buffer, не чтение строк; WindowsVista — [документация](https://learn.microsoft.com/en-us/windows/win32/api/wtsapi32/nf-wtsapi32-wtsquerysessioninformationw) |
| WTSFreeMemory / Wtsapi32 | VOID(void*); WindowsVista — [документация](https://learn.microsoft.com/en-us/windows/win32/api/wtsapi32/nf-wtsapi32-wtsfreememory) |
| QueryInterruptTime / Kernel32 | VOID(uint64*),100ns; минимальный client Windows10 — [документация](https://learn.microsoft.com/en-us/windows/win32/api/realtimeapiset/nf-realtimeapiset-queryinterrupttime) |
| QueryUnbiasedInterruptTime / Kernel32 | BOOL(uint64*),100ns, без sleep/hibernate; Windows7 — [документация](https://learn.microsoft.com/en-us/windows/win32/api/realtimeapiset/nf-realtimeapiset-queryunbiasedinterrupttime) |

На уровне документированных minimum requirements все функции применимы к целевой Windows10. Для clocks указана DLL Kernel32.dll; Mincore.lib в Requirements — библиотека линковки, не причина устанавливать Python component/SDK ради ctypes probe. BOOL/DWORD/enum32 и uint64/pointer widths проверяются mock ABI тестом; WinDLL calling convention/существующая loader настройка сохранены. VOID clock return не трактуется как BOOL.

[GetProcAddress](https://learn.microsoft.com/en-us/windows/win32/api/libloaderapi/nf-libloaderapi-getprocaddress) требует точного spelling/case export name; используются документированные имена, включая W suffix. Это проверка declarations/expected availability по первичным источникам, **не проверка реального экспорта на ПК**. Офлайн нет доказательства, что в системе отсутствует какая-либо из этих функций; fallback/игнорирование проверки были бы необоснованны. Следующий разрешённый probe должен установить точный шаг, если прежний отказ повторится. Ретроспективно конкретная DLL/функция не приписывается прошлому API_RESOLUTION.

## Synthetic тесты

13 новых методов с подслучаями: каждая missing/null DLL; все7 missing/noncallable exports; argtypes/restype failure каждой функции; silently ignored signature; signature type factory error; ctypes import error; успешные3 loads/7 preparations без вызова функции; roundtrip всех19 API step по IPC/JSON, включая DLL32 digits; malformed/private step/scope/extra fields; old frames; sticky/no retry; prepare-only worker без EnvironmentGuard.sample/Binding/Windows.capture; approval/mode validation;12s timeout/Stop/own-worker cleanup; CLI safe report/scope/single attempt. Все WinDLL, exports, signature setters и worker launches mock.

Mock-only regression: Python3.12.4 **267 tests:266pass/1skip**; Python3.14.10 Scanner **142 tests:141pass/1skip**. Existing real-owned-process/native integration явно пропущен на обоих runtime ввиду текущего запрета, без изменения исходного test. Остальные T006/Scanner/Builder/Locator/diagnostic tests проходят. Никаких реальных native probes в этой фазе. Старый native report и3 Paint snapshots/REVIEW/контрольные материалы неизменны по контрольным хешам.

## Ровно одна следующая проверка подготовки — только с новым разрешением

Подготовлен режим **--prepare-only** существующего environment_check, через прежний worker/supervisor. После разрешения он создаёт NativeEnvironment один раз: загружает только3 известные системные DLL, ищет7 exports и настраивает/проверяет ctypes signatures. **Ни одна подготовленная функция не вызывается:** WTSConnectState, GetCurrentThreadId/GetThreadDesktop/UOI_IO и Query* samples не читаются. EnvironmentGuard.check/foreground/bind/UIA не запускаются. Нужны разрешение на именно DLL load/export lookup/signature setup и сохранение safe report, не разрешение на Paint.

Команда из корня отдельной рабочей копии этой ветки, существующая Python3.14.10; output должен быть новым:

```powershell
$py = '..\T-004\.venv\Scripts\python.exe'
& $py -B -m object_repository.environment_check --approved-native-check --prepare-only --out '.local\api-preparation-once-01\report.json'
```

**Сейчас команда не выполнялась.** Сохранены прежний12s timeout, очистка только своего worker и отсутствие retry. READY с checkScope=API_PREPARATION означает только удачную подготовку функций, не READY интерактивного сеанса/валидность UOI_IO/работоспособность Paint. Ошибка => PAUSE_ENVIRONMENT_UNKNOWN/API_RESOLUTION/environmentApiStep, либо безопасный timeout/Stop; никаких автоматических исправлений или повторов. После единственного результата — отчёт в PR22/Issue13 и стоп. Любое дальнейшее чтение Windows state/новый probe/Paint требует отдельного решения. Install/merge/GUI/input запрещены.
