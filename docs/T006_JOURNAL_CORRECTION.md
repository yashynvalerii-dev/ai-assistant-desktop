# T006 — Journal/checkpoint: коррекция после PR25

2026-12-05. Отдельная ветка `codex/t-006-journal-passport` поверх PR25/head
`e26ec26f9b0d0b207d5f2e4a545132d85509bbed`. Зависимости PR12/14/15/25 не объединены;
Paint PR18–24 не менялись. Реальная готовность остаётся **BLOCKED_REAL_PASSPORT**.

## Контракт записи

Переиспользован единственный `calculator_tutor.engine.Journal`, новый writer/manager
не создан. Старый семипольный формат legacy событий сохранён. Portable события
теперь содержат `state` — состояние после операции, включая `sequence`; поля самого
события всё ещё описывают выполнявшийся шаг (для next он может отличаться).

1. Создать кандидат следующей последовательности в памяти, не менять подтверждённые
   events/sequence/checkpoint. Сохраняются ≤160 последних событий / ≤64 KiB;
   превышение лимита терминально для writer/Engine, без тихого удаления нового события.
2. Записать JSONL в собственный уникальный временный файл рядом с целевым, проверить
   полную запись, flush/fsync, заменить целевой через os.replace. Это точка commit.
   Старый JSONL не открывается с truncate. При отказе до replace остаётся предыдущая
   авторитетная версия и предыдущие events/sequence в памяти.
3. После commit продвинуть events/sequence; вывести checkpoint из последнего
   committed event.state. Добавить SHA256 точных bytes JSONL и ту же sequence.
   Checkpoint записать отдельно тем же способом, затем обновить self.checkpoint.
   Отдельные записи **не являются атомарной двухфайловой транзакцией**.
4. При ошибке checkpoint авторитетный JSONL уже может быть новее файла/памяти cache.
   Writer помечается failed, Engine останавливается/отменяет исполнение; повторные
   add запрещены. Это не повод повторить действие или записать мнимый VERIFIED.
5. Только при остановленном writer `Journal.rebuild_checkpoint(journal, cache, plan)`
   проверяет ограниченный JSONL и привязку к валидированному plan; производит cache
   заново, игнорируя его прежнее содержимое. Повторный вызов не добавляет событий,
   не создаёт Session и не воспроизводит действия. `auto_resume=false` всегда.

Checkpoint сам по себе не доказательство прогресса: потребитель обязан использовать
проверенный журнал/его hash/sequence, либо эту реконструкцию. В текущем коде нет
импортера, автоматически возобновляющего Session из checkpoint. После отказа
последнее durable state может быть ready/showing, тогда как живая сессия уже
остановлена: это история последней подтверждённой записи, **не разрешение продолжить**.
Если Stop не удалось записать, его отмена всё равно действует в памяти; durable
подтверждение остановки не выдумывается. Действия с неопределённым исходом не повторять.

При crash между JSONL и cache восстановление берёт только JSONL. Torn/partial JSON,
дубликаты/пропуски sequence, bool-as-index/sequence, другая сессия/версия/hashes,
неизвестные поля/статусы и manual→VERIFIED отклоняются, без salvage успешного хвоста.
Legacy журнал без portable state не превращается в portable checkpoint.
Согласованность локальных артефактов не даёт криптографической подлинности: доступ
недоверенного процесса к журналу/plan не считается безопасным.

Уникальные временные файлы удаляются при управляемом отказе. Оставшийся после
жёсткого crash собственный temp не является commit и не подхватывается. Чужой/старый
shared `.next` не читается/не перезаписывается и больше не блокирует запись.
Успешная fsync перед replace и локальная файловая система уменьшают окно потери;
гарантия сохранности при отказе накопителя/питания и directory fsync Windows здесь
не заявляется. Утерянный или повреждённый JSONL означает UNKNOWN/остановку, не доверие cache.

## Проверки результата и Validator

UNKNOWN и manual/self_reported не становятся VERIFIED ни в view.checked, ни в
событиях next, ни в JSON checkpoint, ни после реконструкции. Complete означает
завершённый маршрут, не освоение навыка. Настоящее typed14 сохраняется как историческое
VERIFIED, но тоже без auto-resume. Проверены граница TTL250 мс, future time и scope=1
вместо bool true. Legacy Validator дополнительно отвергает bool вместо числового
count в pages.elements; текущие count/visible guards сохранены. Снятие synthetic
marker/подмена origin/nested boolean evidence не открывают native portable path.

## Автоматические испытания

Команды из корня этой ветки, существующими интерпретаторами:

```powershell
python tests/run_offline_suite.py
../T-004/.venv/Scripts/python.exe tests/run_offline_suite.py --portable-only
```

Запускатель блокирует Tk/Toplevel/Tcl, конструкторы нативных DLL и дочерних процессов;
реальный процессный integration test исключён. Новые tests/test_journal_recovery.py
включены в portable-only. Реальные Windows environment/UIA/GUI проверки не выполнялись.
Python3.12.4: **194 теста,193 pass,1 native integration test исключён**.
Python3.14.10 portable-only: **53/53**; tkinter в этой среде по-прежнему не установлен.

Отказы: short write, fsync, journal replace, cache write, crash после journal replace,
негодный/утерянный cache, torn/invalid journal, duplicate sequence, Stop с отказом
записи, неизвестное/manual завершение, отдельное typed VERIFIED, idempotent reconstruction,
отсутствие повторного ввода. Прежние тесты T006, панели/IPC и OR сохранены.

Процедура реального паспорта, проектные доказательства и открытые scope/host блокеры:
[CALCULATOR_PASSPORT_READONLY_PROCEDURE.md](CALCULATOR_PASSPORT_READONLY_PROCEDURE.md).
Динамический display reader и native panel integration пока не включены.
