# T-008A.2 — подготовка policy без живого исследования

2026-12-04. Выполнена подготовительная часть [решения PR #15](https://github.com/yashynvalerii-dev/ai-assistant-desktop/pull/15#issuecomment-7407874627). Работающий Блокнот не исследовался: UIA, bind, owned-list, Name и скриншоты не использовались. Компоненты не устанавливались; PR не объединялся.

## Локальный комплект для владельца

В отдельной игнорируемой папке подготовлены четыре файла:

- `policy.reviewed.json`: рабочая структурная policy только для main, **без Name rules**. RootClass взят из предыдущего проверенного Object Repository.
- `policy.menubar.PROPOSED_NOT_APPROVED.json`: отдельное предложение для главной строки меню, не разрешение на запуск. Один точный MenuItem selector с родителем MenuBar/AutomationId=MenuBar; popup, SystemMenuBar и тело File не входят в область.
- `REVIEW_POLICY.txt`: инструкция на русском с разрешённым пустым списком Name, отдельно предложенными строками, двенадцатью контекстами и ручными переходами, ограничениями, blockers и командами будущего запуска.
- `EVIDENCE.json`: хеши policy, предыдущего паспорта и ресурсных источников, статус каждого доказательства и результаты тестов. Личных путей и runtime HWND/PID нет.

Комплект остаётся локальным до просмотра владельцем; реальные captures и baseline не публикуются. Полная карта меню, вложенного Zoom и Find/Replace/GoTo/Font/About — proposed/unverified, не рабочая policy.

## Источники и границы доказательства

Использованы предыдущий паспорт v0.2, существующий policy validator и штатные pywin32 resource APIs. `tools/offline_notepad_resources.py` читает MENU/DIALOG bytes из локализованных файлов как данные через LoadLibraryEx с AS_DATAFILE | AS_IMAGE_RESOURCE, не создавая меню/диалоги и не запрашивая работающие окна. Разбор ограничен размером, глубиной, числом узлов и контролов; неподдерживаемые структуры не угадываются.

RU/EN ресурсы подтверждают статические строки файлов, **не фактические UIA Names или текущую локаль**. В baseline locale=und. Ресурсные command/control IDs не объявлены AutomationIds. Для About найден только пункт меню; шаблон диалога не установлен. Ресурсные подписи и варианты без акселераторного `&` находятся только в отдельном предложении, не в active policy. `meaningConfirmed`, `readShortcut` и `noDynamicCommandsConfirmed` в предложенном правиле остаются false.

Статический ресурс не доказывает отсутствия динамических recent-file элементов в живом File. Поэтому Name-чтение в телах всех меню/диалогов пока отключено. При неизвестном owner/class/locale или несовпадении ожидаемых строк сбор прекращается без расширения правил и без desktop fallback.

Официальные описания форматов: [LoadLibraryEx](https://learn.microsoft.com/en-us/windows/win32/api/libloaderapi/nf-libloaderapi-loadlibraryexw), [MENU/DIALOG resources](https://learn.microsoft.com/en-us/windows/win32/menurc/resource-file-formats), [DLGTEMPLATEEX](https://learn.microsoft.com/en-us/windows/win32/dlgbox/dlgtemplateex), [DLGITEMTEMPLATEEX](https://learn.microsoft.com/en-us/windows/win32/dlgbox/dlgitemtemplateex).

## Проверки

Оба файла прошли существующий `object_repository.context_cli policy-check` без GUI. Проверка схемы не подтверждает реальную локаль и не предоставляет разрешения на живой запуск.

Python 3.12: 169 тестов, 168 успешно, один worker-only пропущен. Python 3.14.10: новые 10 policy/resource tests успешно. Проверены бинарные MENU/MENUEX/DIALOG fixtures, отказ на повреждённых/избыточных данных, data-only flags и освобождение handle, отсутствие UIA/GUI вызовов, структурный fallback без Name, запрет чтения popup/recent/Document/SystemMenuBar и отказ при несовпадении формы baseline. Fixtures синтетические.

## Следующее отдельное разрешение

Предложен минимальный этап: один пустой открытый владельцем Блокнот, read-only bind и два независимых main capture после ручного ухода/возврата владельца. Разрешение должно явно охватывать **Name только у MenuItem точного главного MenuBar** согласно предложенной policy; сохраняются только строки её allowlist. Меню во время capture закрыты. Это не разрешение на popup/dialog captures, ввод текста, значения, clipboard, скриншоты, клики, установки или merge.

После подтверждения заголовков потребуется отдельная policy и решение о последующих контекстах. Без согласия остаёмся на офлайн этапе; структурный fallback тоже не запускается автоматически. К T-007/T-008B не переходим.
