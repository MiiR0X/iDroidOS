# CP2 — два холодных запуска на ARM64

13 декабря 2026 года оба задания [GitHub Actions](https://github.com/MiiR0X/iDroidOS/actions/runs/49103064176) завершились успешно на ревизии `72a066e`. В каждом эксперименте /sbin/fsck завершился успешно. Последняя общая стадия до остановки — исполнение гостевого кода после передачи управления dyld для **/usr/libexec/tzinit** (Darwin PID 18). Запуск backboardd и SpringBoard за время наблюдения не зафиксирован.

| Холодный запуск | Журнал задания и полный архив | Первый гостевой вызов tzinit (UTC) | Остановка |
|---|---|---|---|
| 1 | [Job 1](https://github.com/MiiR0X/iDroidOS/actions/runs/49103064176/job/151045369316) · [Артефакт 1](https://github.com/MiiR0X/iDroidOS/actions/runs/49103064176/artifacts/16672303237) | 11:22:45.109678035 | time_limit, ExitCode 137, OOMKilled=false |
| 2 | [Job 2](https://github.com/MiiR0X/iDroidOS/actions/runs/49103064176/job/151045369163) · [Артефакт 2](https://github.com/MiiR0X/iDroidOS/actions/runs/49103064176/artifacts/16673021523) | 11:23:25.580929532 | time_limit, ExitCode 137, OOMKilled=false |

Оба ZIP скачаны и проверены по SHA-256 из метаданных Actions. В каждом девять ожидаемых файлов, включая оба потока вывода, events.log, processes.log, state.json и summary.json. Срок хранения в Actions — до 20 декабря 2026 года. Во всех четырёх измерениях (из System volume и из подготовленного корня в каждом запуске) SHA-256 launchd совпал: `0776cff26027264644dbf7a36049e8bc9c10fa296a787d1c62f174ccccaf40d3`.

## Сравнение событий

Последовательности всех 19 событий first_guest_trap по имени образа совпали:

~~~text
launchd → fsck → fsck_apfs → mount → init_data_protection → mobile_obliterator
→ mount → apfs_boot_util → MSUEarlyBootTask → MobileAssetEarlyBootTask
→ cc_fips_test → keybagd → usermanagerd → dirs_cleaner → xpcroleaccountd
→ init_featureflags → auearlyboot → aidearlyboot → tzinit
~~~

Для fsck (гостевой PID 2) в обоих events.log есть wait от PID 1 со статусом 0. PID ребёнка в контейнере — 41 и 42 соответственно. Последняя утилита с подтверждённым штатным завершением — aidearlyboot (PID 17, exit и wait со статусом 0).

Для tzinit в обоих запусках зафиксированы spawn от PID 1, отображение Mach-O, передача в dyld и first_guest_trap с PC 0x10400e150. PID в контейнере — 69 в обоих случаях; в снимках хоста tzinit виден под PID 9587 и 10002 соответственно. В строках exec поле linux_ppid отрицательно и недостоверно; родство подтверждает запись spawn. Событие first_guest_trap доказывает выполнение гостевого кода в контексте образа, но адрес сам по себе не доказывает вход в main.

В stderr обоих запусков последним зарегистрированным BSD-отказом для PID 18 был readlink (58), Darwin errno 2. Затем до остановки эксперимента нет успешного завершения tzinit или следующего spawn. При остановке в обоих events.log родитель получил linux_wait_status=15 для PID 18 (SIGTERM), после чего отмечен exit PID 1 со статусом 5. Итоговый код контейнера 137 относится к остановке по лимиту. Доказательств, что readlink — причина задержки, нет. Для локализации причины нужна трасса ожидающего потока tzinit и его последнего незавершённого вызова до отправки SIGTERM.

## Как повторить

При отсутствии runner на отдельной нативной ARM64 Linux-машине с Docker, Python 3, 8 ГБ RAM и местом для тома (от 40 ГБ плюс место для логов) выполнить из копии той же ревизии:

~~~sh
docker build -t idroid-checkpoint .
IDROID_DIAG_DIR=build/cold-1 bash scripts/check-linux-boot.sh
IDROID_DIAG_DIR=build/cold-2 bash scripts/check-linux-boot.sh
~~~
