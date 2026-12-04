# Синтетические примеры proposal 0.2

Все данные придуманы, data_origin=synthetic. Это не урок, не output действующего Runner, не реальные журналы и не разрешение на GUI. Пример иллюстрирует контракт [HYBRID_LEARNING_PROTOCOL.md](../../HYBRID_LEARNING_PROTOCOL.md).

В events.jsonl семь событий: начало, checkpoint, intent/result подсветки, verified fail, запрос спасателя, подтверждённая quiescence. state.json соответствует последнему событию: input=false, phase=diagnostic_review, epoch=2. События не отправляются в приложение и не воспроизводятся как команды.

Пример пакета состоит только из manifest.json и четырёх перечисленных в нём файлов. README.md и rescuer_report.json не являются вложениями этого исходящего пакета; нельзя автоматически экспортировать весь каталог. SHA256 вычислены по точным сохранённым UTF-8 bytes.

Локальный .gitattributes фиксирует LF только для этого каталога примеров, чтобы checkout на Windows не менял bytes и hashes. Он также не входит в диагностический пакет.

rescuer_report.json — отдельно возвращаемый синтетический отчёт. Намеренно указаны status=resolved, но result=unknown и coverage=partial: такая комбинация не разрешает resume. request_manifest_sha256 связывает его с конкретным manifest. Реальных действий спасателя не было, state после получения отчёта автоматически не изменяется. UUID и example hashes курса/паспорта не относятся к пользователю; manifest hashes соответствуют файлам примера.
