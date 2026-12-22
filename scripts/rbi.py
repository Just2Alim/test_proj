#!/usr/bin/env python3
"""Хранилище агента Regional Banking Intelligence KZ v2.2.

Скрипт запускает агент (плановая задача Claude Code). Менеджеру его открывать не нужно.
Он отвечает за то, что нельзя доверять памяти модели:
  блокировку от одновременной записи, резервную копию, проверку данных,
  удаление дублей, добавление строк без удаления старых, проверку сохранения,
  журнал запусков, сборку дашборда и откат при ошибке.

Команды:
  start  --task weekly|monitoring      начать запуск (блокировка, резервная копия)
  commit --run RUN_ID                  проверить и сохранить результаты из data/inbox/RUN_ID
  fail   --run RUN_ID --reason "..."   зафиксировать ошибку, вернуть последнюю корректную версию
  warn   --run RUN_ID --message "..."  данные сохранены, но публикация дашборда не удалась
  build-dashboard                      собрать dashboard/build/index.html из последних данных
  set-url URL                          запомнить ссылку на опубликованный дашборд
  status                               показать состояние хранилища
Флаг --no-git отключает команды git (для проверки на компьютере).
Только стандартная библиотека Python; Excel-выгрузка создаётся, если доступен openpyxl.
"""
import argparse, csv, datetime as dt, hashlib, io, json, os, re, shutil, subprocess, sys
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
HIST = P("data", "history")
STATE = P("data", "state")
LOCK = P("data", "state", "lock.json")
STATUS = P("data", "state", "status.json")
LOG = P("data", "state", "run_log.csv")
LATEST = P("data", "latest.json")
PREVIOUS = P("data", "previous.json")
LOCK_TTL_HOURS = 3
TZ = dt.timezone(dt.timedelta(hours=5))  # Казахстан, UTC+5

# Таблицы истории: имя файла -> (колонки, ключ дубля, обязательные колонки, колонка ссылки)
TABLES = {
    "pokazateli": (["Дата исследования", "Показатель", "Значение", "Единица", "Отчётный период", "Уровень (регион/РК)",
                    "Источник", "Ссылка", "Дата публикации", "Пометка (новый период / пересмотр)"],
                   ["Показатель", "Отчётный период", "Уровень (регион/РК)", "Значение"],
                   ["Показатель", "Значение", "Отчётный период", "Ссылка"], "Ссылка"),
    "early_warning": (["Дата исследования", "Индикатор", "Значение", "Отчётный период", "Статус", "Ссылка"],
                      ["Индикатор", "Отчётный период", "Значение", "Статус"],
                      ["Индикатор", "Статус", "Ссылка"], "Ссылка"),
    "radar": (["Дата исследования", "Возможность", "Сигнал", "Статус проекта", "A", "B", "C", "Итог", "Уверенность", "Ссылки"],
              ["Дата исследования", "Возможность"],
              ["Возможность", "A", "B", "C", "Ссылки"], "Ссылки"),
    "konkurenty": (["Дата проверки", "Банк", "Продукт", "Номинальная ставка", "ГЭСВ", "Комиссии", "Срок", "Сумма", "Залог",
                    "Ограничения", "Требования к клиенту", "Ссылка"],
                   ["Банк", "Продукт", "Номинальная ставка", "ГЭСВ", "Комиссии", "Срок", "Сумма", "Залог", "Ограничения",
                    "Требования к клиенту"],
                   ["Дата проверки", "Банк", "Продукт", "Ссылка"], "Ссылка"),
    "sobytiya": (["Ключ события (дата | объект | тип)", "Дата первой публикации", "Объект", "Тип события", "Рубрика", "Описание",
                  "Тип (возможность/риск/нейтрально)", "Значимость", "Источники (все ссылки)"],
                 ["Ключ события (дата | объект | тип)"],
                 ["Дата первой публикации", "Объект", "Тип события", "Источники (все ссылки)"], "Источники (все ссылки)"),
    "issledovaniya": (["Дата", "Период анализа", "Модули", "Включено фактов (все ✅)", "Вынесено в ограничения",
                       "Главные выводы (кратко)", "Файл отчёта"],
                      ["Дата", "Модули"], ["Дата", "Модули"], None),
}
SHEET_NAMES = {"pokazateli": "Показатели", "early_warning": "Early Warning", "radar": "Radar", "konkurenty": "Конкуренты",
               "sobytiya": "События", "issledovaniya": "Исследования"}
URL_RE = re.compile(r"https?://\S+")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def now():
    return dt.datetime.now(TZ).replace(microsecond=0)


def iso(t):
    return t.isoformat()


def die(msg, code=1):
    print("ОШИБКА: " + msg, file=sys.stderr)
    sys.exit(code)


def rjson(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def wjson(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def sha(path):
    if not os.path.exists(path):
        return ""
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:16]


# ---------- git ----------
class Git:
    def __init__(self, enabled):
        self.on = enabled

    def run(self, *args, check=True):
        if not self.on:
            return ""
        r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
        if check and r.returncode != 0:
            raise RuntimeError("git " + " ".join(args) + ": " + (r.stderr or r.stdout).strip())
        return r.stdout.strip()

    def branch(self):
        return self.run("rev-parse", "--abbrev-ref", "HEAD") or "main"

    def pull(self):
        if self.on:
            self.run("pull", "--rebase", "origin", self.branch())

    def commit_push(self, message, paths):
        if not self.on:
            return True
        self.run("add", "-A", *paths)
        if self.run("status", "--porcelain", *paths):
            self.run("-c", "user.name=RBI-KZ agent", "-c", "user.email=agent@localhost", "commit", "-m", message)
        for attempt in range(2):
            try:
                self.run("push", "origin", "HEAD:" + self.branch())
                break
            except RuntimeError:
                if attempt == 1:
                    raise
                self.run("pull", "--rebase", "origin", self.branch())
        # проверка сохранения: локальная и удалённая версии совпадают
        self.run("fetch", "origin", self.branch())
        if self.run("rev-parse", "HEAD") != self.run("rev-parse", "origin/" + self.branch()):
            raise RuntimeError("после push удалённая ветка не совпадает с локальной")
        return True


# ---------- CSV ----------
def read_table(name):
    cols = TABLES[name][0] + ["run_id"]
    path = os.path.join(HIST, name + ".csv")
    if not os.path.exists(path):
        return cols, []
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    return cols, rows


def ensure_tables():
    os.makedirs(HIST, exist_ok=True)
    for name, spec in TABLES.items():
        path = os.path.join(HIST, name + ".csv")
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                csv.writer(f).writerow(spec[0] + ["run_id"])


def append_rows(name, rows):
    cols = TABLES[name][0] + ["run_id"]
    path = os.path.join(HIST, name + ".csv")
    with open(path, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})


def norm(v):
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip().lower()


def key_of(name, row):
    return tuple(norm(row.get(k)) for k in TABLES[name][1])


def event_parts(row):
    return norm(row.get("Объект")), norm(row.get("Тип события")), str(row.get("Дата первой публикации", "")).strip()


def is_dup_event(row, existing):
    """Одно событие = тот же объект, тот же тип, даты первой публикации в пределах 7 дней."""
    o, t, d = event_parts(row)
    try:
        d0 = dt.date.fromisoformat(d)
    except ValueError:
        return False
    for e in existing:
        eo, et, ed = event_parts(e)
        if eo == o and et == t:
            try:
                if abs((dt.date.fromisoformat(ed) - d0).days) <= 7:
                    return True
            except ValueError:
                continue
    return False


# ---------- журнал и состояние ----------
LOG_COLS = ["run_id", "задача", "начало", "окончание", "результат", "добавлено строк", "дублей пропущено",
            "отклонено строк", "контрольная сумма", "сообщение"]


def log(entry):
    os.makedirs(STATE, exist_ok=True)
    new = not os.path.exists(LOG)
    with open(LOG, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LOG_COLS, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow({c: entry.get(c, "") for c in LOG_COLS})


def status():
    return rjson(STATUS, {"last_success": "", "last_attempt": "", "last_result": "", "last_error": "",
                          "consecutive_failures": 0, "runs_total": 0, "dashboard_url": ""})


def region():
    path = P("config", "region.md")
    if not os.path.exists(path):
        return ""
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*РЕГИОН\s*:\s*(.+)", line)
        if m:
            r = m.group(1).strip()
            return "" if (not r or "[" in r) else r
    return ""


# ---------- команды ----------
def cmd_start(a, g):
    g.pull()
    reg = region()
    if not reg:
        msg = "регион не задан в config/region.md"
        st = status()
        st.update({"last_attempt": iso(now()), "last_result": "ошибка", "last_error": msg,
                   "consecutive_failures": int(st.get("consecutive_failures", 0)) + 1})
        wjson(STATUS, st)
        log({"run_id": "—", "задача": a.task, "начало": iso(now()), "окончание": iso(now()), "результат": "ошибка",
             "сообщение": msg})
        build_dashboard()
        g.commit_push("Журнал: регион не задан", ["data/state", "dashboard"])
        die("регион не задан: откройте config/region.md и впишите строку «РЕГИОН: <название области>»", 2)
    ensure_tables()
    t = now()
    lock = rjson(LOCK)
    note = []
    if lock:
        started = dt.datetime.fromisoformat(lock["started"])
        age_h = (t - started).total_seconds() / 3600
        if age_h < LOCK_TTL_HOURS:
            log({"run_id": "—", "задача": a.task, "начало": iso(t), "окончание": iso(t), "результат": "пропуск: занято",
                 "сообщение": f"идёт запуск {lock['run_id']} ({lock['task']}), начат {lock['started']}"})
            g.commit_push(f"Журнал: пропуск {a.task}, хранилище занято", ["data/state"])
            print(f"ЗАНЯТО: идёт запуск {lock['run_id']}. Этот запуск ничего не меняет и завершается.")
            sys.exit(3)
        note.append(f"снята устаревшая блокировка {lock['run_id']} (прерванный запуск, возможно лимит или сбой)")
    run_id = t.strftime("%Y%m%d-%H%M%S") + "-" + a.task
    st = status()
    since = ""
    if st.get("last_success"):
        last = dt.datetime.fromisoformat(st["last_success"])
        since = last.date().isoformat()
        gap = (t - last).days
        if gap > 8:
            note.append(f"с последнего успешного запуска прошло {gap} дн.: собрать данные с {since}")
    if st.get("last_result", "").startswith("ошибка"):
        note.append("предыдущий запуск завершился ошибкой: это повторная попытка")
    # резервная копия до любых изменений
    bdir = P("data", "backups", run_id)
    os.makedirs(bdir, exist_ok=True)
    for fn in os.listdir(HIST):
        shutil.copy2(os.path.join(HIST, fn), bdir)
    for f in (LATEST, PREVIOUS, STATUS):
        if os.path.exists(f):
            shutil.copy2(f, bdir)
    os.makedirs(P("data", "inbox", run_id), exist_ok=True)
    wjson(LOCK, {"run_id": run_id, "task": a.task, "started": iso(t)})
    st["last_attempt"] = iso(t)
    wjson(STATUS, st)
    log({"run_id": run_id, "задача": a.task, "начало": iso(t), "результат": "начат", "сообщение": "; ".join(note)})
    try:
        g.commit_push(f"Начат запуск {run_id}", ["data/state", "data/backups/" + run_id])
    except RuntimeError as e:
        # кто-то записал раньше нас: перечитать и проверить блокировку
        g.run("reset", "--hard", "origin/" + g.branch(), check=False)
        die("не удалось занять хранилище (одновременный запуск?): " + str(e), 3)
    print(json.dumps({"run_id": run_id, "region": reg, "collect_since": since, "notes": note,
                      "inbox": f"data/inbox/{run_id}/", "backup": f"data/backups/{run_id}/"}, ensure_ascii=False, indent=1))


def validate_row(name, row):
    cols, _, required, url_col = TABLES[name]
    probs = []
    if row.get("verified") is not True and name != "issledovaniya":
        probs.append("нет отметки verified: true (только ✅)")
    for c in required:
        if str(row.get(c, "")).strip() == "":
            probs.append(f"пустое поле «{c}»")
    if url_col and not URL_RE.search(str(row.get(url_col, ""))):
        probs.append(f"в «{url_col}» нет ссылки http(s)")
    for c in cols:
        if c.startswith("Дата") and str(row.get(c, "")).strip() and not DATE_RE.match(str(row[c]).strip()):
            probs.append(f"«{c}» не в формате ГГГГ-ММ-ДД")
    if name == "radar":
        for c in "ABC":
            try:
                v = int(row.get(c))
                if not 1 <= v <= 5:
                    raise ValueError
            except (TypeError, ValueError):
                probs.append(f"оценка {c} должна быть целым 1–5")
    return probs


def validate_snapshot(s):
    probs = []
    for k in ("indicators", "warnings", "opportunities", "competitors", "actions", "gaps"):
        if not isinstance(s.get(k), list):
            probs.append(f"в snapshot нет списка «{k}»")
    for i in s.get("indicators", []):
        if i.get("status") != "verified":
            probs.append(f"показатель «{i.get('name')}» не подтверждён — место ему в gaps")
        if not URL_RE.search(str(i.get("url", ""))):
            probs.append(f"у показателя «{i.get('name')}» нет ссылки")
        if not isinstance(i.get("value"), (int, float)):
            probs.append(f"значение «{i.get('name')}» не число")
    for w in s.get("warnings", []):
        if w.get("level") not in ("green", "yellow", "red", "na"):
            probs.append(f"неверный статус светофора у «{w.get('indicator')}»")
        if w.get("level") != "na" and not URL_RE.search(str(w.get("url", ""))):
            probs.append(f"у сигнала «{w.get('indicator')}» нет ссылки")
    for e in s.get("events", []) or []:
        if not URL_RE.search(str(e.get("url", ""))):
            probs.append(f"у события «{e.get('title')}» нет ссылки")
    for o in s.get("opportunities", []):
        for c in "abc":
            if not (isinstance(o.get(c), int) and 1 <= o[c] <= 5):
                probs.append(f"оценка {c.upper()} у «{o.get('title')}» должна быть целым 1–5")
    return probs


def changes(prev, cur):
    out = []
    if not prev:
        return ["Первое наблюдение: сравнивать пока не с чем."]
    pi = {i["name"]: i for i in prev.get("indicators", [])}
    for i in cur.get("indicators", []):
        p = pi.get(i["name"])
        if p is None:
            out.append(f"Новый показатель: {i['name']} = {i['value']} {i.get('unit','')} ({i.get('period','')})")
        elif p.get("period") == i.get("period") and p.get("value") != i.get("value"):
            out.append(f"Пересмотр: {i['name']} за {i.get('period')}: {p.get('value')} → {i['value']}")
        elif p.get("period") != i.get("period"):
            out.append(f"Новый период: {i['name']}: {p.get('value')} ({p.get('period')}) → {i['value']} ({i.get('period')})")
    pw = {w["indicator"]: w.get("level") for w in prev.get("warnings", [])}
    names = {"green": "🟢", "yellow": "🟡", "red": "🔴", "na": "⚪"}
    for w in cur.get("warnings", []):
        if w["indicator"] in pw and pw[w["indicator"]] != w.get("level"):
            out.append(f"Early Warning: {w['indicator']}: {names.get(pw[w['indicator']])} → {names.get(w.get('level'))}")
    po = {o["title"]: o for o in prev.get("opportunities", [])}
    for o in cur.get("opportunities", []):
        p = po.get(o["title"])
        tot = o["a"] + o["b"] + o["c"]
        if p is None:
            out.append(f"Radar: новая возможность «{o['title']}» (итог {tot})")
        elif p["a"] + p["b"] + p["c"] != tot:
            out.append(f"Radar: «{o['title']}»: {p['a']+p['b']+p['c']} → {tot}")
    pc = {(c.get("bank"), c.get("category")): c.get("condition") for c in prev.get("competitors", [])}
    for c in cur.get("competitors", []):
        k = (c.get("bank"), c.get("category"))
        if k in pc and pc[k] != c.get("condition"):
            out.append(f"Конкуренты: {c.get('bank')}, {c.get('category')}: условия изменились")
    return out or ["Существенных изменений к прошлому периоду нет."]


def cmd_commit(a, g):
    lock = rjson(LOCK)
    if not lock or lock["run_id"] != a.run:
        die("блокировка принадлежит другому запуску или снята; сохранение отменено", 3)
    inbox = P("data", "inbox", a.run)
    rows_in = rjson(os.path.join(inbox, "rows.json"), {})
    snap = rjson(os.path.join(inbox, "snapshot.json"))
    if snap is not None and snap.get("region") != region():
        die("Снимок относится к другому региону")
    t = now()
    added, dups, rejected, rej_msgs = {}, 0, 0, []
    before = {n: (sha(os.path.join(HIST, n + ".csv")), len(read_table(n)[1])) for n in TABLES}
    old_bytes = {n: open(os.path.join(HIST, n + ".csv"), "rb").read() for n in TABLES}
    for name in TABLES:
        _, existing = read_table(name)
        keys = {key_of(name, r) for r in existing}
        fresh = []
        for row in rows_in.get(name, []):
            probs = validate_row(name, row)
            if probs:
                rejected += 1
                rej_msgs.append(f"{SHEET_NAMES[name]}: {row.get(TABLES[name][2][0], '?')}: " + "; ".join(probs))
                continue
            k = key_of(name, row)
            if k in keys or (name == "sobytiya" and is_dup_event(row, existing + fresh)):
                dups += 1
                continue
            keys.add(k)
            row = dict(row)
            row["run_id"] = a.run
            fresh.append(row)
        if fresh:
            append_rows(name, fresh)
        added[name] = len(fresh)
    # проверка сохранения: старые данные не тронуты, новые строки на месте
    for name in TABLES:
        path = os.path.join(HIST, name + ".csv")
        if not open(path, "rb").read().startswith(old_bytes[name]):
            restore(a.run)
            die(f"проверка не пройдена: изменились старые строки в {name}.csv; восстановлена резервная копия")
        if len(read_table(name)[1]) != before[name][1] + added[name]:
            restore(a.run)
            die(f"проверка не пройдена: число строк в {name}.csv не сходится; восстановлена резервная копия")
    no_new = sum(added.values()) == 0
    st = status()
    if snap is not None:
        probs = validate_snapshot(snap)
        if probs:
            restore(a.run)
            die("данные для дашборда не прошли проверку: " + " | ".join(probs[:10]))
        prev = rjson(LATEST)
        if prev and prev.get("region") != region():
            prev = None
        if lock["task"] == "monitoring" and prev:
            # мониторинг меняет только события и конкурентов; базой сравнения остаётся прошлое исследование
            ev = [f"Событие: {e.get('date','')} · {e.get('title','')}" for e in snap.get("events", [])
                  if e.get("title") not in {x.get("title") for x in prev.get("events", [])}]
            snap["changes"] = [c for c in prev.get("changes", []) if not c.startswith("Событие:")] + ev
        else:
            # если агент не указал изменение, считаем его к прошлому исследованию (только при новом периоде)
            pi = {i["name"]: i for i in (prev or {}).get("indicators", [])}
            for i in snap.get("indicators", []):
                p = pi.get(i["name"])
                if i.get("change_pct") is None and p and p.get("period") != i.get("period") \
                        and isinstance(p.get("value"), (int, float)) and p["value"] != 0:
                    i["prev_value"], i["prev_period"] = p["value"], p.get("period", "")
                    i["change_pct"] = round((i["value"] - p["value"]) / abs(p["value"]) * 100, 2)
            snap["changes"] = changes(prev, snap)
            if prev:
                wjson(PREVIOUS, prev)
        snap["weekly_updated"] = ((prev.get("weekly_updated") or prev.get("updated"))
                                  if lock["task"] == "monitoring" and prev else iso(t))
        snap["updated"] = iso(t)
        snap["run_id"] = a.run
        wjson(LATEST, snap)
        if rjson(LATEST) != snap:
            restore(a.run)
            die("проверка не пройдена: latest.json прочитан не так, как записан")
    elif rjson(LATEST):
        latest = rjson(LATEST)
        latest["checked"] = iso(t)
        wjson(LATEST, latest)
    result = "успех" if not no_new or snap is not None else "успех: новых данных нет"
    st.update({"last_success": iso(t), "last_result": result, "last_error": "", "consecutive_failures": 0,
               "runs_total": int(st.get("runs_total", 0)) + 1, "last_rejected": rej_msgs[:20]})
    wjson(STATUS, st)
    export_xlsx()
    os.makedirs(P("data", "runs"), exist_ok=True)
    if os.path.isdir(inbox):
        dst = P("data", "runs", a.run)
        if os.path.exists(dst):
            shutil.rmtree(dst)
        shutil.move(inbox, dst)
    build_dashboard()
    if os.path.exists(LOCK):
        os.remove(LOCK)
    csum = ",".join(f"{n}:{sha(os.path.join(HIST, n + '.csv'))}" for n in TABLES)
    log({"run_id": a.run, "задача": lock["task"], "начало": lock["started"], "окончание": iso(now()), "результат": result,
         "добавлено строк": json.dumps(added, ensure_ascii=False), "дублей пропущено": dups, "отклонено строк": rejected,
         "контрольная сумма": csum, "сообщение": " | ".join(rej_msgs[:5])})
    g.commit_push(f"Запуск {a.run}: {result}, добавлено {sum(added.values())}, дублей {dups}, отклонено {rejected}",
                  ["data", "dashboard", "exports"])
    print(json.dumps({"result": result, "added": added, "duplicates_skipped": dups, "rejected": rejected,
                      "rejected_reasons": rej_msgs, "dashboard": "dashboard/build/index.html"}, ensure_ascii=False, indent=1))


def restore(run_id):
    bdir = P("data", "backups", run_id)
    if not os.path.isdir(bdir):
        return
    for fn in os.listdir(bdir):
        src = os.path.join(bdir, fn)
        if fn.endswith(".csv"):
            shutil.copy2(src, os.path.join(HIST, fn))
        elif fn in ("latest.json", "previous.json"):
            shutil.copy2(src, P("data", fn))


def cmd_fail(a, g):
    t = now()
    restore(a.run)
    lock = rjson(LOCK) or {}
    if lock.get("run_id") == a.run and os.path.exists(LOCK):
        os.remove(LOCK)
    st = status()
    st.update({"last_attempt": iso(t), "last_result": "ошибка", "last_error": a.reason,
               "consecutive_failures": int(st.get("consecutive_failures", 0)) + 1})
    wjson(STATUS, st)
    build_dashboard()
    log({"run_id": a.run, "задача": lock.get("task", ""), "начало": lock.get("started", ""), "окончание": iso(t),
         "результат": "ошибка", "сообщение": a.reason})
    g.commit_push(f"Запуск {a.run}: ошибка — {a.reason[:80]}", ["data", "dashboard"])
    print("Ошибка записана. Последняя корректная версия данных сохранена. Следующий плановый запуск повторит попытку.")


def cmd_warn(a, g):
    """Данные уже сохранены, но следующий шаг (например, публикация дашборда) не удался. Данные не откатываются."""
    t = now()
    st = status()
    st.update({"last_attempt": iso(t), "last_result": "успех с предупреждением", "last_error": a.message})
    wjson(STATUS, st)
    build_dashboard()
    log({"run_id": a.run, "окончание": iso(t), "результат": "предупреждение", "сообщение": a.message})
    g.commit_push(f"Запуск {a.run}: предупреждение — {a.message[:80]}", ["data/state", "dashboard"])
    print("Предупреждение записано, данные не изменены.")


def build_dashboard():
    tpl = Path(P("dashboard", "template.html")).read_text(encoding="utf-8")
    data = rjson(LATEST) or {"region": region() or "[РЕГИОН]", "period": "", "updated": "",
                             "verification": {"verified": 0, "mismatch": 0, "not_found": 0, "outdated": 0},
                             "indicators": [], "warnings": [], "opportunities": [], "competitors": [], "actions": [],
                             "gaps": [], "changes": [], "events": []}
    if data["region"] != region() or validate_snapshot(data):
        die("Нужен корректный снимок для выбранного региона")
    daily = rjson(P("data", "daily", "observations.json")) or {}
    data["daily"] = daily if daily.get("region") == data["region"] else {}
    if data["daily"]:
        sys.path.insert(0, ROOT)
        from collectors.banks import PRODUCTS
        archived = {}
        for bank in daily.get("errors", {}):
            if bank not in PRODUCTS or bank in daily.get("sources", {}):
                continue
            matches = [c for c in data["competitors"] if c.get("url") == PRODUCTS[bank]
                       and c.get("checked") and c.get("condition")]
            if matches:
                archived[bank] = max(matches, key=lambda c: c["checked"])
        data["daily"]["archive"] = archived
    data["market"] = rjson(P("data", "daily", "market.json"), {})
    data["reports"] = []
    for report in sorted(Path(P("data", "runs")).glob("*-weekly/report.md"), reverse=True):
        snapshot = report.with_name("snapshot.json")
        if snapshot.exists() and rjson(str(snapshot)).get("region") == data["region"]:
            data["reports"].append({"id": report.parent.name, "body": report.read_text(encoding="utf-8")})
        if len(data["reports"]) >= 12:
            break
    st = status()
    data["status"] = {k: st.get(k, "") for k in ("last_success", "last_attempt", "last_result", "last_error",
                                                  "consecutive_failures")}
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    start, end = "/*DATA-START*/", "/*DATA-END*/"
    i, j = tpl.index(start), tpl.index(end)
    html = tpl[:i + len(start)] + "\nconst DATA = " + blob + ";\n" + tpl[j:]
    os.makedirs(P("dashboard", "build"), exist_ok=True)
    target = Path(P("dashboard", "build", "index.html"))
    tmp = target.with_suffix(".tmp")
    tmp.write_text(html, encoding="utf-8")
    tmp.replace(target)


def export_xlsx():
    try:
        import openpyxl
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "openpyxl"], capture_output=True)
        try:
            import openpyxl
        except ImportError:
            print("openpyxl недоступен: Excel-выгрузка пропущена (CSV-история сохранена)")
            return
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name in TABLES:
        cols, rows = read_table(name)
        ws = wb.create_sheet(SHEET_NAMES[name])
        ws.append(cols)
        for r in rows:
            ws.append([r.get(c, "") for c in cols])
        ws.freeze_panes = "A2"
    os.makedirs(P("exports"), exist_ok=True)
    wb.save(P("exports", "regional_history.xlsx"))


def cmd_build(a, g):
    build_dashboard()
    print("dashboard/build/index.html собран")


def cmd_set_url(a, g):
    st = status()
    st["dashboard_url"] = a.url
    wjson(STATUS, st)
    with open(P("dashboard", "artifact_url.txt"), "w", encoding="utf-8") as f:
        f.write(a.url.strip() + "\n")
    g.commit_push("Ссылка на дашборд", ["data/state", "dashboard/artifact_url.txt"])
    print("ссылка сохранена")


def cmd_status(a, g):
    st = status()
    st["lock"] = rjson(LOCK)
    st["region"] = region()
    st["rows"] = {n: len(read_table(n)[1]) for n in TABLES}
    st["dashboard_url_file"] = open(P("dashboard", "artifact_url.txt"), encoding="utf-8").read().strip() \
        if os.path.exists(P("dashboard", "artifact_url.txt")) else ""
    print(json.dumps(st, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-git", action="store_true")
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("daily", help="Собрать предварительные открытые данные без Claude и Git")
    sp.add_parser("market", help="Сверить реестр и публичные страницы банков")
    s = sp.add_parser("start"); s.add_argument("--task", required=True, choices=["weekly", "monitoring", "manual"])
    s = sp.add_parser("commit"); s.add_argument("--run", required=True)
    s = sp.add_parser("fail"); s.add_argument("--run", required=True); s.add_argument("--reason", required=True)
    s = sp.add_parser("warn"); s.add_argument("--run", required=True); s.add_argument("--message", required=True)
    sp.add_parser("build-dashboard")
    s = sp.add_parser("set-url"); s.add_argument("url")
    sp.add_parser("status")
    a = ap.parse_args()
    if a.cmd == "market":
        sys.path.insert(0, ROOT)
        from collectors.market import run
        run(ROOT, now().date().isoformat())
        return
    if a.cmd == "daily":
        sys.path.insert(0, ROOT)
        from collectors.daily import run
        sys.exit(run(ROOT, region(), now().date().isoformat()))
    g = Git(not a.no_git)
    {"start": cmd_start, "commit": cmd_commit, "fail": cmd_fail, "warn": cmd_warn, "build-dashboard": cmd_build,
     "set-url": cmd_set_url, "status": cmd_status}[a.cmd](a, g)


if __name__ == "__main__":
    main()
