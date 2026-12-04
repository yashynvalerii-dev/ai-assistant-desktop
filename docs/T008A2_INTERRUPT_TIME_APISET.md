# T-008A.2 — QueryInterruptTime через документированный API Set

2026-12-04. Основание: [review PR23](https://github.com/yashynvalerii-dev/ai-assistant-desktop/pull/23#pullrequestreview-6196706761) и offline-only разрешение владельца. Отдельная ветка codex/t-008a2-interrupt-api-set поверх775d95d PR23. Реальные DLL/API/clock/session/Paint/UIA/foreground probes в этой работе не запускались. Старый результат EXPORT_QUERY_INTERRUPT_TIME остаётся фактом lookup/callable failure kernel32, а не доказательством отсутствия самого API в ОС.

## Исследование первичных источников

[Microsoft QueryInterruptTime](https://learn.microsoft.com/en-us/windows/win32/api/realtimeapiset/nf-realtimeapiset-queryinterrupttime) указывает Windows10 и Kernel32.dll. Более подробный [список API для Windows10 и позднее](https://learn.microsoft.com/en-us/uwp/win32-and-com/win32-apis) относит именно QueryInterruptTime к **api-ms-win-core-realtime-l1-1-1.dll**, начиная с10.0.10240. Для delay-load/LoadLibrary Microsoft предписывает module name из этого списка. Это документированный контракт для нужной функции, а не поиск случайного похожего clock API.

[Windows API sets](https://learn.microsoft.com/en-us/windows/win32/apiindex/windows-apisets) объясняет, что contract name — не обязательный файл на диске: его можно передавать LoadLibrary. [API set loader operation](https://learn.microsoft.com/en-us/windows/win32/apiindex/api-set-loader-operation) описывает прямое разрешение через schema ОС и legacy/reverse forwarding. Поэтому жёсткий импорт KERNELBASE не нужен: host выбирает загрузчик. Этот PR не вызывает ntdll/private API, не сканирует модули/экспорты/ordinals, не читает schema/реестр/системные пути и не пытается установить DLL.

По [Microsoft availability guidance](https://learn.microsoft.com/en-us/windows/win32/apiindex/detect-api-set-availability), успешный LoadLibrary/GetProcAddress сам по себе не доказывает наличие работающей реализации: возможны stubs. IsApiSetImplemented документирован для отдельной capability query, но в prepare-only он не вызывается и как новая обязательная зависимость здесь не добавлен. Подготовка и actual sample строго различаются. API-set availability/реальные clock results на конкретном ПК пока НЕ проверены.

Семантика сохранена по [Interrupt Time](https://learn.microsoft.com/en-us/windows/win32/sysinfo/interrupt-time) и [QueryUnbiasedInterruptTime](https://learn.microsoft.com/en-us/windows/win32/api/realtimeapiset/nf-realtimeapiset-queryunbiasedinterrupttime): biased включает sleep/hibernate, unbiased исключает их. Используется тот же QueryInterruptTime, VOID(uint64*), и тот же QueryUnbiasedInterruptTime, BOOL(uint64*), единицы100ns. Ни time.monotonic/GetTickCount/QPC/system wall clock вместо этой пары, ни изменение sleep-bias формулы не вводятся.

## Выбранный ограниченный resolver

1. Прежняя попытка kernel32.QueryInterruptTime с прежней сигнатурой.
2. Только при закрытом step=EXPORT_QUERY_INTERRUPT_TIME (lookup/noncallable failure), один раз загрузить **api-ms-win-core-realtime-l1-1-1.dll** и разрешить ровно **QueryInterruptTime**, назначить/проверить ту же сигнатуру.
3. Signature error primary не запускает alternate; API-set load/export/signature error прекращает подготовку. QueryUnbiasedInterruptTime в kernel32 остаётся обязательным, без поиска других часов/бесконечных aliases.

Allowlist конечный: два пути разрешения одной функции, три прежние DLL + максимум один API-set contract. Load config/use_last_error/calling convention прежние. В успешной подготовке максимум4 loads/8 lookups для7 известных функций; это одна resolver operation с конечным набором кандидатов, не повтор native probe. Для типичного primary success contract вообще не загружается.

Новые closed API steps: DLL_LOAD_REALTIME_APISET, EXPORT_QUERY_INTERRUPT_TIME_APISET, SIGNATURE_QUERY_INTERRUPT_TIME_APISET. Основной PAUSE_ENVIRONMENT_UNKNOWN/API_RESOLUTION и sticky stop сохранены. Выбор пути выводится только для READY с checkScope=API_PREPARATION как **interruptTimeSource=KERNEL32** либо **REALTIME_APISET_L1_1_1**. Host DLL/path/handles/исключения/Win32 errors не передаются. Старые reports без этого optional поля принимаются; непредусмотренный source/неверный scope/code запрещены.

## Защита clock evidence

Успех prepare-only означает только разрешение callable и настройку ABI, не доступность интерактивного сеанса и не доказательство sleep-bias. При будущем отдельно разрешённом sample выходные uint64 изначально имеют sentinel; если функция не записала результат, guard даёт CLOCK_QUERY. Все три нулевых результата не считаются пригодным evidence. Biased<первого unbiased или обратный unbiased interval => CLOCK_SAMPLE_WINDOW. VOID return не интерпретируется как BOOL. Это закрывает типичный незаполняющий/нулевой stub, не обещая универсальное обнаружение любых ошибочных реализаций ОС.

Существующие session flags/desktop checks,100ms cache, forced checks,250ms sample uncertainty,2s sleep-bias threshold,100ns units, native ownership/identity/foreground/version guards, scan/worker quotas и deadlines не ослаблены. Нет READY полноценного EnvironmentGuard при отсутствующем/непригодном clock evidence. Нет автоматического retry/resume/downgrade.

Дополнительный вопрос архитектору: sleep-bias нужен для выявления continuity/resume в рамках активного guard, но не является сам по себе доказательством принадлежности окна. API-preparation вообще не нуждается в чтении часов. Для будущего строго ручного краткого read-only observation можно отдельно рассмотреть capability policy с fresh before/after ownership и отсутствием input/автовозобновления, не блокирующую всё исследование из-за optional continuity evidence. **Такое ослабление здесь не реализовано и не разрешено:** текущий Scanner по-прежнему требует прежний полный набор гарантий; любой restricted capability mode требует отдельного review/согласования.

## Synthetic проверки

11 новых методов: primary success без alternate; отсутствующий primary + documented alternate success с тем же VOID(uint64*) и0 вызовов функций; absent/null contract; missing/noncallable alternate export; primary signature error без обхода; alternate signature failure; обязательность unbiased; unwritten/zero/all-zero stubs; нормальная задержка vs sleep-bias и desktop unavailable для обоих маршрутов; closed source/API-step report/IPC; sticky pause/finite allowlist/no retry. В старом negative fixture для primary Query lookup теперь ожидается отсутствие contract mapping; дополнительно уточнён second-unbiased failure test, чтобы действительно достигался второй вызов.

Mock-only regression: Python3.12.4 **278 tests:277pass/1skip**; Python3.14.10 Scanner **153 tests:152pass/1skip**. Existing real-owned-process/native integration явно пропущен согласно текущему запрету; новый loader, функции и probe launches полностью mock. Все прежние T006/Scanner/Locator/diagnostic/Stop/timeout/Builder tests прошли. Новых зависимостей/установок нет. Старые3 Paint snapshots, контрольные отчёты и EXPORT_QUERY_INTERRUPT_TIME report неизменны; blocked View candidate/structural-1 не тронуты.

## Процедура ровно одной контрольной проверки — после нового разрешения

Сейчас команда НЕ выполнялась. Запросить отдельное разрешение на одну prepare-only resolver operation: прежние3 системные DLL и, только при missing primary Query export, один документированный API-set contract; lookup максимум8 exports для7 функций и точные signatures. Не вызывать ни одну подготовленную функцию, не выполнять WTS/UOI_IO/clock sample, Paint/bind/UIA/foreground/input. Ни IsApiSetImplemented, ни дополнительные module probes/инсталляции в этот scope не входят.

Из корня отдельной рабочей копии этой ветки, существующая Python3.14.10, новый output:

```powershell
$py = '..\T-004\.venv\Scripts\python.exe'
& $py -B -m object_repository.environment_check --approved-native-check --prepare-only --out '.local\api-preparation-contract-once-01\report.json'
```

Сохраняются прежние worker12s timeout/own-worker cleanup/Stop. READY + checkScope=API_PREPARATION + interruptTimeSource подтверждает только выбранный путь подготовки; pause/error выдаёт code/subreason/apiStep и stop. Никакого повторения probe, даже если contract не разрешился. После единственного safe report — публикация в PR23/Issue13 и остановка. Full EnvironmentGuard sample, foreground, Locator/Paint и финальные scans только после новых отдельных решений; install/merge запрещены.
