# CP3-A. Как наблюдать tzinit существующими средствами

База — f8ecb59, Linux ARM64, локальный Docker. CP2 зафиксировал возврат readlink(58) с Darwin errno 2. Незавершённый вызов по этому событию определить нельзя. Цель CP3-A — получить кандидата по конкретному потоку и отличить ожидание в Linux от продолжающейся работы. Это план эксперимента; новых данных iOS пока нет.

## Возможности проверенной ревизии

| Вопрос | Источник и предел наблюдения |
|---|---|
| BSD | kernel/main.cpp разбирает список через запятую, повторные --log объединяет через OR. В kernel/trap.cpp после декодирования косвенного вызова kEnter пишет TID, имя и первые четыре аргумента, kTrap после bsd() — результат или errno. Это разные события. sigreturn обрабатывается отдельно; exit и успешный exec могут не вернуться. |
| Mach | kEnter и kTrap охватывают обычный вызов mach(). Быстрые time traps и platform calls возвращаются раньше. У записей нет идентификатора попытки и монотонного времени входа/выхода. |
| Поток | Число в квадратных скобках — ThreadHost::host_tid (0 при отсутствии контекста). Это TID внутри PID namespace контейнера. B_thread_selfid в kernel/bsd.cpp также возвращает gettid(). Linux TGID из boot exec/bsd_error — ID процесса. |
| Фильтр | --only tzinit сравнивает basename при exec, чувствителен к регистру. В kernel/log.cpp он ограничивает enter,trap,vm,path,caller, оставляет boot,missing,load для всей системы. kernel/proc.cpp использует этот же фильтр для явно заданных probes и guest-env; в данном эксперименте оба отсутствуют. |
| Регистры | Обычная пара enter/trap не пишет PC/LR/x16 на каждом входе. trap совместно с caller выводит PC/LR и кадры на охваченных ветвях; номер декодированного вызова не является полным снимком x16. first_guest_trap пишет PC один раз. В signals.cpp dump_guest_threads умеет вывести также x16 и стек, но рассылает сигналы; здесь его не вызываем. |
| Состояние | ThreadHost::in_call и call_state в signals.h нужны внутренней синхронизации, в CP2 наружу не экспортируются. /proc даёт Linux State, NSpid, wchan и utime/stime по потоку. wchan может быть скрыт; это имя ожидания ядра Linux, а не Darwin-вызов. |

Точный аргумент будущего запуска: `--log boot,missing,load,enter,trap --only tzinit /sbin/launchd`. Равнозначны отдельные `--log enter --log trap` в дополнение к маске CP2. scripts/check-linux-boot.sh жёстко задаёт argv и воспринимает первый параметр как образ Docker. Передать дополнительные флаги этому скрипту нельзя. Ниже тот же entrypoint и новая анонимная /data на прогон. IDROID_WEB_PORT и IDROID_BOOT_DIAGNOSTICS — прежние параметры хоста CP2.

## Команды будущего запуска

Каждому из двух независимых runner назначается один номер. Передать проверенному Bash-блоку один аргумент: 1 на первой машине или 2 на второй. Запуск без номера завершается до обращения к Docker. Для обоих заданий использовать одинаковую базу и одну версию сценария. После завершения hosted job локальные тома и журналы исчезнут, поэтому сохранить диагностику до завершения каждого задания.

Выполнять из корня репозитория в Bash на нативном ARM64 Linux **после разрешения**. Нужны Docker с локальным демоном, GNU date, Python 3 и доступ к host /proc. Блок Python ниже извлекается прямо из отчёта во временный файл командой в Bash-блоке.

```python
import json, os, re, subprocess, sys, time
from pathlib import Path

def read(path):
    try:
        return path.read_text().strip()
    except OSError as e:
        return {"unavailable": e.errno}

def snapshot_task(path):
    # stat before/after prevents assigning intervening data to a recycled TID.
    def stat():
        s = read(path / "stat")
        if not isinstance(s, str):
            return s
        fields = s.rsplit(")", 1)[1].split()
        return dict(state=fields[0], utime=int(fields[11]), stime=int(fields[12]),
                    starttime=int(fields[19]))
    a = stat()
    status, wchan = read(path / "status"), read(path / "wchan")
    b = stat()
    return dict(host_tid=int(path.name), stat=a, status=status,
                wchan={"unresolved": wchan} if wchan in ("", "0") else wchan,
                identity_ok="starttime" in a and a.get("starttime") == b.get("starttime"))

def snapshot(cid, out, label):
    rows = subprocess.check_output(["docker", "top", cid, "-eo", "pid,comm"], text=True)
    init = subprocess.check_output(["docker", "inspect", "-f", "{{.State.Pid}}", cid],
                                   text=True).strip()
    mappings = {}
    for line in (out / "exec.map").read_text().splitlines():
        m = re.search(r" boot exec pid=(\d+) ppid=\d+ linux=(\d+) .* path=(/sbin/launchd|/usr/libexec/tzinit)$", line)
        if m:
            mappings[m[3]] = (int(m[1]), int(m[2]))
    result = dict(label=label, utc_ns=time.time_ns(), mono_ns=time.monotonic_ns(),
                  clk_tck=os.sysconf("SC_CLK_TCK"), processes={})
    for image in ("/sbin/launchd", "/usr/libexec/tzinit"):
        proc = result["processes"][image] = {"exec": mappings.get(image), "samples": []}
        if image not in mappings:
            continue
        for row in rows.splitlines()[1:]:
            pid, _, comm = row.strip().partition(" ")
            if comm.strip() != Path(image).name or not pid.isdecimal():
                continue
            base = Path("/proc") / pid
            try:
                if not os.path.samefile(base/"ns/pid", Path("/proc")/init/"ns/pid"):
                    continue
                status = (base/"status").read_text()
                ns = re.search(r"^NSpid:\s*(.+)$", status, re.M)
                if not ns or int(ns[1].split()[-1]) != mappings[image][1]:
                    continue
                tasks = [snapshot_task(t) for t in (base/"task").iterdir()]
                proc["samples"].append(dict(host_pid=int(pid), tasks=tasks))
            except OSError as e:
                proc["samples"].append(dict(host_pid=int(pid), unavailable=e.errno))
        if not proc["samples"]:
            proc["unavailable"] = "no live verified namespace/PID match"
    result["end_mono_ns"] = time.monotonic_ns()
    print(json.dumps(result))

if __name__ == "__main__":
    snapshot(sys.argv[1], Path(sys.argv[2]), sys.argv[3])
```

```bash
set -euo pipefail
umask 077
[[ $# == 1 && ( $1 == 1 || $1 == 2 ) ]] || { echo 'Specify one cold run: 1 or 2' >&2; exit 2; }
[[ $(uname -sm) == 'Linux aarch64' ]]
case $(docker info --format '{{.Architecture}}') in arm64|aarch64) ;; *) exit 1;; esac
tool=$(mktemp -d)
awk '/^\x60\x60\x60python$/{p=1;next} /^\x60\x60\x60$/{p=0} p' docs/CHECKPOINT_3A_READONLY_DIAGNOSTICS.md > "$tool/threads.py"
docker build -t idroid-cp3a .
[[ $(docker image inspect -f '{{.Os}}/{{.Architecture}}' idroid-cp3a) == linux/arm64 ]]
mkdir -p build/cp3a
cold() (
  set -euo pipefail
  out=$(mktemp -d "build/cp3a/cold-$1.XXXXXXXX")
  cid=$(docker create --security-opt seccomp=unconfined --log-driver=json-file \
    -e IDROID_WEB_PORT=0 -e IDROID_BOOT_DIAGNOSTICS=1 idroid-cp3a \
    --panel-port 0 --log boot,missing,load,enter,trap --only tzinit /sbin/launchd)
  printf '%s\n' "$cid" > "$out/container.id"
  # On collection failure stop only this container and retain it for recovery.
  trap 'docker stop -t 10 "$cid" >/dev/null || :' EXIT
  since=$(date +%s)
  docker start "$cid" >/dev/null
  : > "$out/exec.map"
  docker logs -f --timestamps "$cid" 2>&1 | grep --line-buffered -E ' boot exec pid=.* path=(/sbin/launchd|/usr/libexec/tzinit)$' > "$out/exec.map" &
  watcher=$!
  deadline=$((SECONDS+1800))
  reason=container_exit
  while [[ $(docker inspect -f '{{.State.Running}}' "$cid") == true ]]; do
    python3 "$tool/threads.py" "$cid" "$out" periodic >> "$out/threads.jsonl"
    if (( SECONDS >= deadline )); then
      reason=time_limit
      python3 "$tool/threads.py" "$cid" "$out" final_pre_stop >> "$out/threads.jsonl"
      date -u +%FT%T.%NZ > "$out/stop-request.utc"
      docker stop -t 10 "$cid" >/dev/null
      break
    fi
    sleep 10
  done
  wait "$watcher" || echo 'exec.map follower ended with error' >> "$out/collector-errors"
  echo "$reason" > "$out/stop-reason"
  docker inspect -f '{{json .State}}' "$cid" > "$out/state.json"
  docker logs --timestamps "$cid" > "$out/stdout.log" 2> "$out/stderr.log"
  docker events --since "$since" --until "$(date +%s.%N)" --filter "container=$cid" \
    --format '{{json .}}' > "$out/docker-events.jsonl"
  python3 scripts/summarize-linux-boot.py "$out"
  trap - EXIT
  # Stopped container and anonymous volume retained locally.
)
cold "$1"
```

Для временного интервала остановки использовать stop-request.utc как **начало запроса**, а событие Docker kill с signal=15 и timeNano как метку отправки, если оно доступно. Сопоставлять с timestamp строк stdout/stderr, помечая более поздние строки как наблюдения во время остановки. Если записи сигнала нет, точная граница неизвестна; весь интервал начиная с запроса исключить из поиска первичного ожидания. При самостоятельном выходе контейнера принудительной границы и гарантированного финального снимка нет.

## Чтение результатов и контроль качества

Локальная проверка команд выполнена в WSL x86_64. Bash-блок прошёл bash -n. Обе функции Python запущены на реальном Linux-процессе с двумя потоками и динамически полученными PID/TID. Вместо ответов Docker использованы тестовые строки top/inspect и exec.map. Два сохранённых JSON-снимка содержали оба TID с подтверждённым starttime; UTC и монотонные метки возросли. После выхода второго потока чтение вернуло identity_ok=false. Отказ EACCES для wchan отдельно воспроизведён подстановкой ошибки чтения: поле содержит unavailable=13. Сопоставление на настоящем Docker с вложенным PID namespace, доставка SIGTERM и вывод trap реального tzinit в этом тесте не проверялись.

Для каждого cold-* проверить наличие двух различных по времени замеров tzinit и launchd и финального final_pre_stop; пустая запись exec или samples означает отсутствие подтверждённой корреляции. Из status взять State, NSpid и Tgid, из stat — starttime и приращение utime/stime в тиках CLK_TCK. Отбросить identity_ok=false. Для связи со строками trap использовать последний TID из NSpid, гостевой PID из exec.map, идентичность процесса и интервал его жизни; ошибочный linux_ppid строки exec исключён. Снимок не атомарен, краткоживущие потоки могут исчезнуть между обходами.

summary.json и events.log от штатного анализатора содержат события CP2. Пары enter/возврат искать **в исходном stderr.log**, отдельно для каждого TID; строки общего boot-журнала могут перемежаться. Docker timestamps показывают время записи лога. Разность двух меток — приближение, не точная длительность вызова. Последний вход без пары является кандидатом: kernel/log.cpp:vlogf ограничивает длину строки и отбрасывает результат write, без повтора или счётчика ошибок. Отсутствие строки нельзя отличить от короткой/потерянной записи с полной достоверностью; проверять обрывы, ошибки сборщика, естественные невозвраты и обе независимые трассы.

Детальная запись увеличивает объём I/O и меняет планирование; kTrap также выводит части коротких write/writev (kernel/bsd.cpp). Хранить сырые журналы локально, контролировать место. Чтение /proc и docker top создаёт нагрузку; одинаковый интервал в двух запусках и сравнение с CP2 помогают оценить эффект. Ни один снимок не требует сигнала, ptrace или остановки потока.

**Решение о CP3-B.** Сначала выполнить CP3-A после разрешения. Если в двух запусках совпадает кандидат BSD/Mach у проверенного TID и несколько снимков показывают согласованное ожидание до SIGTERM, этого достаточно, чтобы выбрать конкретный обработчик для следующей проверки. Если пары неоднозначны, поток работает вне охваченных trap, теряются записи либо нет надёжного соответствия TID — переходить к CP3-B с номерами попыток, монотонными метками и контролем потерь. По одному readlink переход к исправлению BSD не обоснован.
