# CP3-K. Проверка служб Spotlight

**Результат отрицательный.** Оба холодных запуска дошли до исполнения SpringBoard, но клиент не распознал стабильный рабочий стол. Тест фоновой индексации «Настроек» не состоялся. Оставляем обычную конфигурацию проекта без изменений.

## Условия

[Запуск GitHub Actions](https://github.com/MiiR0X/iDroidOS/actions/runs/49830077337) на [19b0e33](https://github.com/MiiR0X/iDroidOS/commit/19b0e33f9615976856850cbb0f83ffaba4f662bd) использовал две независимые машины ubuntu-24.04-arm с Docker и отдельными чистыми томами. [Workflow](../.github/workflows/cp3k-spotlight.yml) перед сборкой только на runner убрал из списка отключённых заданий com.apple.searchd, com.apple.corespotlightservice и com.apple.spotlight.IndexAgent. Оба spotlight.diff проверены. Это разрешает запуск по запросу, но не гарантирует активацию каждой службы. Код подготовки в репозитории и ikernel не изменены. SHA-256 ikernel совпал с [CP3-J](CHECKPOINT_3J_REPORT.md).

| Наблюдение | [Машина 1](https://github.com/MiiR0X/iDroidOS/actions/runs/49830077337/job/153535400908) | [Машина 2](https://github.com/MiiR0X/iDroidOS/actions/runs/49830077337/job/153535401593) |
|---|---:|---:|
| Архив | [17016323603](https://github.com/MiiR0X/iDroidOS/actions/runs/49830077337/artifacts/17016323603) | [17015089372](https://github.com/MiiR0X/iDroidOS/actions/runs/49830077337/artifacts/17015089372) |
| SpringBoard, Darwin PID | 27 | 26 |
| searchd, Darwin PID / PID контейнера | 149 / 1661 | 192 / 2145 |
| Первый fileindexerd, Darwin PID / PID контейнера | 175 / 1977 | 212 / 2318 |
| Первые вызовы fileindexerd / ловушки BRK | 13 / 13 | 12 / 12 |
| Получено кадров / отправлено пакетов касаний | 1 / 0 | 1 / 0 |
| От первого trap launchd до отказа клиента, с | 235,929 | 234,857 |
| До запроса остановки, с | 696,401 | 686,605 |

## Где остановился тест

В обоих panel.jsonl после подключения и одного кадра записано `no stable Home Screen`. [Клиент CP3-J](../scripts/cp3j-panel.py#L80) ждёт готовность 230 секунд. После отказа клиента сбор логов продолжался до guest_window. Новые гостевые процессы появлялись даже позднее. После выхода клиента состояние экрана неизвестно. В обоих случаях проверка sequence_complete не прошла, поэтому Actions показал failure. Код 137 относится к последующей остановке контейнера. OOMKilled=false, счётчики OOM нулевые.

В stderr.log повторяется BRK в fileindexerd по PC `0x181eaa328`. Аннотация Swift указывает на FileIndexerDaemon.swift, строку 638, сбой инициализации после подготовки зависимостей и NSPOSIXErrorDomain 19. Первые сообщения в 15:19:21.212 и 15:20:11.704 UTC соответственно. Записей boot bsd_error с errno 19 нет. Конкретный вызов и источник ошибки не установлены. Подробный фильтр трассировки сохранён из CP3-J и не включает fileindexerd.

В events.log обеих машин CP3-J отсутствуют first_guest_trap для searchd и fileindexerd, а Preferences достигает первого вызова два и один раз. В CP3-K searchd достигает его по одному разу, Preferences ни разу. Отдельное исполнение IndexAgent и corespotlightservice по этим именам не подтверждено. Отсутствие тайм-аута Preferences здесь не говорит об исправлении. Цикл падений fileindexerd сопровождает регрессию, но причинную связь с отсутствием рабочего стола эти два запуска не устанавливают.

## Повторная проверка

Сверены размеры, SHA-256 и CRC архивов. Для повторного подсчёта использовать events.log из каждого ZIP и отфильтровать first_guest_trap по конечному имени исполняемого файла. В расшифрованном cp3k.cms сопоставить stderr.log, host.jsonl, panel.jsonl и panel-errors.txt с границей stop-request.utc. Сырые журналы не включены в Git.

- ZIP 1 — `fa588c7a2bd3de975178ca093631390c6d2a2a94b86d845f4c4b50c4f19289ed`
- ZIP 2 — `b7fa4051ca43578430e83bf8a67a2f8c1e99605d17da7c48ab05fddf26ad52fc`

Следующий опыт — оставить searchd и corespotlightservice в исходном списке отключённых заданий и разрешить только IndexAgent. Проверить достижимость службы и рабочего стола. При повторном запуске fileindexerd включить для него трассировку входов, возвратов и путей. Не подменять код ошибки и не увеличивать срок фоновой задачи.
