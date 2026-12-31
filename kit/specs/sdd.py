#!/usr/bin/env python3
"""sdd — детерминированные проверки SDD-комплекта. Только stdlib, Python 3.9+.

Это линтер, а не оркестратор: цикл ведёт агент, скрипт проверяет то, что можно
проверить без модели, и ставит отпечатки одобренного текста.

  sdd.py list [путь ...]                 области и их требования (или области для файлов)
  sdd.py status                          открытые изменения и следующий шаг
  sdd.py check [--strict]                проверка; --strict — для CI: открытых изменений нет
  sdd.py refs ID [ID ...]                где упомянуто требование: тесты, docs, спеки
  sdd.py approve ИЗМ --quote "слова"     зафиксировать одобрение дельты человеком
  sdd.py approve ИЗМ --plan --quote "…"  зафиксировать одобрение плана (ярус 3)
  sdd.py close ИЗМ --quote "слова"       зафиксировать приёмку

Коды возврата: 0 — чисто, 1 — есть ошибки, 2 — неверный вызов.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

VERSION = "v0.3.2"  # версия комплекта; сверяется с файлом VERSION тестом

SPECS = Path(__file__).resolve().parent
ROOT = SPECS.parent
CHANGES = SPECS / "changes"
NOT_SPECS = {"PROJECT.md", "REVIEW.md", "README.md"}

METHODS = ("unit", "stand", "static", "manual")
STATUSES = ("draft", "approved", "done", "dropped")
ID = r"[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-[RS]\d+"
ITEM_RE = re.compile(rf"^###\s+({ID})\s*$")
DELTA_RE = re.compile(rf"^- (ADDED|MODIFIED|REMOVED) ({ID})(?: \[([0-9a-f]{{12}}|removed)\])? — \S")
NONE_RE = re.compile(r"^- NONE — \S")
MARK_RE = re.compile(rf"sdd:(\w+)\s+({ID}(?:\s*,\s*{ID})*)")
LINK_RE = re.compile(r"\]\(([^)\s]+)\)")
CHANGE_NAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9]+(?:-[a-z0-9]+)*$")
VAGUE_RE = re.compile(
    r"\b(удобно|оптимально|корректно|нормально|быстро|etc\.|и так далее|и т\. ?д\.|"
    r"по возможности|при необходимости)", re.I)


# ── чтение файлов ───────────────────────────────────────────────────────────

def read(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def rel(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def frontmatter(text: str) -> dict:
    """Плоский frontmatter: `ключ: значение` и `ключ: [a, b]`."""
    m = re.match(r"\A---\n(.*?)\n---\n", text, re.S)
    data: dict = {}
    for line in m.group(1).split("\n") if m else []:
        km = re.match(r"^([a-z_]+):\s*(.*?)\s*$", line)
        if not km:
            continue
        key, val = km.groups()
        val = re.sub(r"\s+#.*$", "", val)
        if val.startswith("[") and val.endswith("]"):
            data[key] = [v.strip().strip("\"'") for v in val[1:-1].split(",") if v.strip()]
        else:
            data[key] = val.strip("\"'")
    return data


def set_front(text: str, **values: str) -> str:
    head, body = re.match(r"\A(---\n.*?\n)(---\n.*)\Z", text, re.S).groups()
    for key, val in values.items():
        line = f"{key}: {val}\n"
        pat = re.compile(rf"^{key}:.*\n", re.M)
        head = pat.sub(lambda _: line, head, count=1) if pat.search(head) else head + line
    return head + body


def visible(text: str) -> list:
    """Строки без блоков ``` и HTML-комментариев; нумерация сохраняется."""
    text = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    out, fence = [], False
    for line in text.split("\n"):
        if re.match(r"^\s*(```|~~~)", line):
            fence = not fence
            out.append("")
        else:
            out.append("" if fence else line)
    return out


def section(text: str, title: str) -> list:
    out, on = [], False
    for line in visible(text):
        if line.startswith("## "):
            on = line[3:].strip() == title
        elif on:
            out.append(line)
    return out


def digest(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:12]


def as_list(value) -> list:
    return value if isinstance(value, list) else [value] if value else []


def glob_re(pattern: str):
    """`**/` — любые каталоги, `*` и `?` — в пределах одного имени."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + r"(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        else:
            c = pattern[i]
            out += "[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c)
            i += 1
    return re.compile(rf"\A{out}\Z")


def repo_files() -> list:
    try:
        res = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=ROOT,
                             capture_output=True, check=True)
        names = {n for n in res.stdout.decode("utf-8", "replace").split("\0") if n}
    except (OSError, subprocess.CalledProcessError):
        skip = {".git", "node_modules", "venv", ".venv", "tmp", "vendor"}
        names = set()
        for base, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in skip]
            names.update((Path(base) / f).relative_to(ROOT).as_posix() for f in files)
    return sorted(n for n in names if (ROOT / n).is_file())


def pick(files: list, patterns: list) -> list:
    regs = [glob_re(p) for p in patterns]
    return [f for f in files if any(r.match(f) for r in regs)]


# ── модель ──────────────────────────────────────────────────────────────────

@dataclass
class Item:
    id: str
    path: Path
    line: int
    body: str

    @property
    def hash(self) -> str:
        return digest(self.body)

    def prop(self, name: str) -> str:
        m = re.search(rf"^- {name}:\s*(.+)$", self.body, re.M)
        return m.group(1).strip() if m else ""

    @property
    def methods(self) -> list:
        return [m.strip() for m in self.prop("Проверка").split(",") if m.strip()]


@dataclass
class Spec:
    path: Path
    meta: dict
    title: str
    items: list
    tombs: set
    anchors: set


@dataclass
class Change:
    path: Path
    text: str
    meta: dict
    delta: dict = field(default_factory=dict)  # ID -> (операция, отпечаток)
    none: bool = False

    @property
    def id(self) -> str:
        return self.path.stem

    @property
    def status(self) -> str:
        return self.meta.get("status", "")

    @property
    def is_open(self) -> bool:
        return self.status in ("draft", "approved")

    @property
    def when(self) -> float:
        try:
            return datetime.fromisoformat(self.meta.get("approved", "")).timestamp()
        except ValueError:
            return 0.0

    def blockers(self) -> list:
        return [q.strip() for q in section(self.text, "Открытые вопросы")
                if re.match(r"^- \[ \] \[блокирует", q)]

    def results(self) -> dict:
        rows = {}
        for line in section(self.text, "Сверка"):
            cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
            if len(cells) == 4 and re.fullmatch(ID, cells[0]):
                rows[cells[0]] = (cells[2], cells[3])
        return rows

    def verdict(self) -> str:
        for line in section(self.text, "Сверка"):
            m = re.match(r"^Вердикт:\s*`?(\w+)", line)
            if m:
                return m.group(1)
        return ""


def slug(heading: str) -> str:
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def load_spec(path: Path) -> Spec:
    text = read(path)
    items, cur, buf, title, anchors = [], None, [], "", set()

    def flush() -> None:
        if cur:
            items.append(Item(cur[0], path, cur[1], "\n".join(buf)))

    raw = text.split("\n")  # в отпечаток идёт всё, включая блоки кода
    for n, line in enumerate(visible(text), 1):
        head = re.match(r"^#{1,6}\s+(.*)$", line)
        if head:
            anchors.add(slug(head.group(1)))
        if line.startswith("# ") and not title:
            title = line[2:].strip()
        m = ITEM_RE.match(line)
        if m or re.match(r"^#{1,3}\s", line):
            flush()
            cur, buf = ((m.group(1), n), []) if m else (None, [])
        elif cur:
            buf.append(raw[n - 1])
    flush()
    tombs = {m.group(1) for m in (re.match(rf"^- ({ID})\b", s) for s in section(text, "Удалённые")) if m}
    return Spec(path, frontmatter(text), title, items, tombs, anchors)


def load_change(path: Path) -> Change:
    text = read(path)
    ch = Change(path, text, frontmatter(text))
    for line in section(text, "Дельта"):
        m = DELTA_RE.match(line)
        if m:
            ch.delta[m.group(2)] = (m.group(1), m.group(3) or "")
        ch.none = ch.none or bool(NONE_RE.match(line))
    return ch


class Project:
    def __init__(self) -> None:
        cfg = SPECS / "PROJECT.md"
        if not cfg.is_file():
            sys.exit(f"sdd: нет {rel(cfg)} — заполните паспорт проекта")
        self.cfg = frontmatter(read(cfg))
        self.files = repo_files()
        self.specs = [load_spec(p) for p in sorted(SPECS.glob("*.md")) if p.name not in NOT_SPECS]
        self.changes = [load_change(p) for p in sorted(CHANGES.glob("*.md"))]
        self.live = {}
        for spec in self.specs:
            for item in spec.items:
                self.live.setdefault(item.id, item)
        self.tombs = {t for s in self.specs for t in s.tombs}
        self.marks = {}  # ID -> [(метод, файл, строка)]
        for name in pick(self.files, as_list(self.cfg.get("markers"))):
            if name.startswith("specs/"):
                continue
            try:
                lines = read(ROOT / name).split("\n")
            except (UnicodeDecodeError, OSError):
                continue
            for n, line in enumerate(lines, 1):
                for m in MARK_RE.finditer(line):
                    for one in re.findall(ID, m.group(2)):
                        self.marks.setdefault(one, []).append((m.group(1), name, n))

    def plan_path(self, ch: Change) -> Path:
        return ROOT / (self.cfg.get("plans") or "tmp/sdd") / f"{ch.id}.md"

    def change(self, ref: str) -> Change:
        ref = Path(ref).stem
        found = [c for c in self.changes if c.id == ref] or [c for c in self.changes if ref in c.id]
        if len(found) != 1:
            names = ", ".join(c.id for c in found) or "ничего"
            print(f"sdd: по «{ref}» найдено: {names}", file=sys.stderr)
            sys.exit(2)
        return found[0]


def plan_digest(path: Path) -> str:
    """Отпечаток плана без журнала и без состояния чекбоксов."""
    body = re.split(r"^## Журнал\b", read(path), maxsplit=1, flags=re.M)[0]
    return digest(re.sub(r"\[[xX]\]", "[ ]", body))


# ── проверки ────────────────────────────────────────────────────────────────

class Report:
    """err — дефект; wait — нормальное промежуточное состояние открытого изменения."""

    def __init__(self) -> None:
        self.errs: list = []
        self.waits: list = []
        self.warns: list = []


def lint_specs(p: Project, r: Report) -> None:
    seen: dict = {}
    for spec in p.specs:
        where, sid = rel(spec.path), spec.meta.get("id", "")
        if not re.fullmatch(r"[A-Z][A-Z0-9]*(-[A-Z0-9]+)*", sid):
            r.errs.append(f"{where}: в frontmatter нужен id вида ROUTING")
        for pat in as_list(spec.meta.get("code")):
            if not pick(p.files, [pat]):
                r.warns.append(f"{where}: шаблон code «{pat}» не совпал ни с одним файлом")
        for it in spec.items:
            at = f"{where}:{it.line} {it.id}"
            if it.id in seen:
                r.errs.append(f"{at}: номер уже занят в {seen[it.id]}")
            seen[it.id] = where
            if it.id.rsplit("-", 1)[0] != sid:
                r.errs.append(f"{at}: префикс не совпадает с id области {sid}")
            if it.id in p.tombs:
                r.errs.append(f"{at}: номер удалённого требования использован повторно")
            bad = [m for m in it.methods if m not in METHODS]
            if not it.methods or bad:
                r.errs.append(f"{at}: «- Проверка:» — один или несколько из {', '.join(METHODS)}")
            if "-S" in it.id[len(sid):]:
                for word in ("Дано", "Когда", "Тогда"):
                    if not it.prop(word):
                        r.errs.append(f"{at}: нет строки «- {word}:»")
                covered = re.findall(ID, it.prop("Покрывает"))
                if not covered:
                    r.errs.append(f"{at}: нет строки «- Покрывает: <номера R>»")
                for one in covered:
                    if one not in p.live:
                        r.errs.append(f"{at}: покрывает несуществующее {one}")
            else:
                if not re.search(r"\b(долж(?:ен|н[аоы])\b|следует|допускается)", it.body):
                    r.errs.append(f"{at}: нет модальности (должна / следует / допускается)")
                if it.prop("Контракт") and "stand" not in it.methods and not any(
                        it.id in re.findall(ID, s.prop("Покрывает")) and "stand" in s.methods
                        for s in p.live.values()):
                    r.errs.append(f"{at}: контракт без проверки stand (своей или сценарием)")
            m = VAGUE_RE.search(it.body)
            if m:
                r.warns.append(f"{at}: расплывчатое слово «{m.group(1)}»")


def lint_changes(p: Project, r: Report) -> None:
    owner: dict = {}
    for ch in p.changes:
        where = rel(ch.path)
        if not CHANGE_NAME_RE.match(ch.id):
            r.errs.append(f"{where}: имя файла — ГГГГ-ММ-ДД-краткое-имя латиницей")
        if ch.status not in STATUSES:
            r.errs.append(f"{where}: status — одно из {', '.join(STATUSES)}")
        if ch.meta.get("tier") not in ("2", "3"):
            r.errs.append(f"{where}: tier — 2 или 3")
        for n, line in enumerate(section(ch.text, "Дельта")):
            if line.startswith("- ") and not (DELTA_RE.match(line) or NONE_RE.match(line)):
                r.errs.append(f"{where}: не разобрана строка дельты: {line}")
        if ch.is_open and not ch.delta and not ch.none:
            r.waits.append(f"{where}: дельта пуста")
        if ch.none and ch.delta:
            r.errs.append(f"{where}: в дельте и NONE, и требования")
        if ch.is_open:
            for one in ch.delta:
                if one in owner:
                    r.errs.append(f"{one}: сразу в двух открытых изменениях — {owner[one]} и {ch.id}")
                owner[one] = ch.id
            r.waits.append(f"{where}: изменение открыто ({ch.status})")


def lint_approvals(p: Project, r: Report) -> None:
    """Текст каждого требования обязан совпадать с последним одобренным."""
    lock: dict = {}
    for ch in sorted(p.changes, key=lambda c: (c.when, c.id)):
        if ch.status in ("approved", "done"):
            for one, (_, mark) in ch.delta.items():
                if mark:
                    lock[one] = (mark, ch.id)
    pending = {one: ch for ch in p.changes if ch.is_open for one in ch.delta}
    for one in sorted(set(p.live) | set(lock)):
        item, (mark, by) = p.live.get(one), lock.get(one, ("", ""))
        if item and mark == item.hash:
            if one in pending and not pending[one].delta[one][1]:
                r.waits.append(f"{one}: в дельте {pending[one].id}, но одобрение не зафиксировано")
            continue
        if not item and mark == "removed":
            if one not in p.tombs:
                r.errs.append(f"{one}: удалено, но нет строки в разделе «Удалённые»")
            continue
        if item and not mark:
            what = "ни разу не одобрено"
        elif item:
            what = f"текст отличается от одобренного в {by}"
        else:
            what = f"исчезло из спеки, хотя одобрено в {by}"
        if one in pending:
            r.waits.append(f"{one}: {what} — ждёт одобрения в {pending[one].id}")
        else:
            r.errs.append(f"{one}: {what}, и ни одно открытое изменение его не заявляет")


def lint_traces(p: Project, r: Report) -> None:
    opened = {one for ch in p.changes if ch.is_open for one in ch.delta}
    for one, item in sorted(p.live.items()):
        have = {m for m, _, _ in p.marks.get(one, [])}
        for method in item.methods:
            if method in METHODS and method != "manual" and method not in have:
                (r.waits if one in opened else r.errs).append(
                    f"{one}: нет теста с меткой «sdd:{method} {one}»")
    for one, places in sorted(p.marks.items()):
        for method, name, n in places:
            if method not in METHODS:
                r.errs.append(f"{name}:{n}: неизвестный метод в метке sdd:{method}")
            if one not in p.live:
                r.errs.append(f"{name}:{n}: метка на {'удалённое' if one in p.tombs else 'несуществующее'} {one}")


def lint_links(p: Project, r: Report) -> None:
    by_path = {s.path: s for s in p.specs}
    log = p.cfg.get("changelog", "")
    names = pick(p.files, as_list(p.cfg.get("docs"))) + [rel(s.path) for s in p.specs] + [log]
    for name in dict.fromkeys(n for n in names if n.endswith(".md") and (ROOT / n).is_file()):
        for n, line in enumerate(visible(read(ROOT / name)), 1):
            for target in LINK_RE.findall(re.sub(r"`[^`]*`", "", line)):
                if re.match(r"^[a-z][a-z0-9+.-]*:", target):
                    continue
                file, _, anchor = target.partition("#")
                path = Path(os.path.normpath(ROOT / Path(name).parent / file)) if file else ROOT / name
                if SPECS not in path.parents:
                    continue
                if not path.exists():
                    r.errs.append(f"{name}:{n}: битая ссылка {target}")
                elif anchor and path in by_path and anchor not in by_path[path].anchors:
                    # История не переписывается: старая запись changelog может вести на удалённое.
                    (r.warns if name == log else r.errs).append(f"{name}:{n}: нет якоря {target}")


def lint_plan(p: Project, ch: Change) -> str:
    if ch.meta.get("tier") != "3":
        return ""
    path = p.plan_path(ch)
    if not ch.meta.get("plan"):
        return "план яруса 3 не одобрен"
    if path.is_file() and plan_digest(path) != ch.meta["plan"]:
        return "план изменён после одобрения"
    return ""


def run_checks(p: Project) -> Report:
    r = Report()
    if "sdd:unfilled" in read(SPECS / "PROJECT.md"):
        r.warns.append("specs/PROJECT.md: паспорт не заполнен (заполнили — удалите строку sdd:unfilled)")
    for lint in (lint_specs, lint_changes, lint_approvals, lint_traces, lint_links):
        lint(p, r)
    for ch in p.changes:
        if ch.status == "approved" and lint_plan(p, ch):
            r.waits.append(f"{rel(ch.path)}: {lint_plan(p, ch)}")
    return r


# ── команды ─────────────────────────────────────────────────────────────────

def cmd_list(p: Project, args) -> int:
    paths = [Path(os.path.normpath(a)).as_posix() for a in args.path]
    shown = 0
    for s in p.specs:
        globs = as_list(s.meta.get("code"))
        if paths and not any(pick([x], globs) for x in paths):
            continue
        shown += 1
        print(f"{rel(s.path)}  {s.title}  [{len(s.items)}]  code: {', '.join(globs) or '—'}")
        if paths:
            for it in s.items:
                first = next((x for x in it.body.split("\n") if x.strip()), "")
                print(f"  {it.id}  {first.strip()[:110]}")
    if not shown:
        print("Спек для этих файлов нет." if paths else "Спек пока нет.")
    return 0


def next_step(p: Project, ch: Change) -> str:
    if ch.status == "draft":
        left = len(ch.blockers())
        return f"решить блокирующие вопросы: {left}" if left else "показать дельту человеку и получить одобрение"
    stale = [o for o, (op, mark) in ch.delta.items()
             if (mark != "removed" if op == "REMOVED" else o not in p.live or mark != p.live[o].hash)]
    if stale:
        return f"повторное одобрение: {', '.join(stale)}"
    if lint_plan(p, ch):
        return lint_plan(p, ch)
    verdict = ch.verdict()
    if verdict == "accept":
        return "приёмка человеком (close)"
    steps = {"rework": "sdd-build — исправить замечания сверки", "amend": "sdd-spec — амендмент",
             "blocked": "восстановить стенд и повторить sdd-verify"}
    return steps.get(verdict, "sdd-build, затем sdd-verify")


def cmd_status(p: Project, args) -> int:
    opened = [c for c in p.changes if c.is_open]
    for ch in opened:
        print(f"{ch.id}  ярус {ch.meta.get('tier', '?')}  {ch.status}  → {next_step(p, ch)}")
        print(f"  база: {ch.meta.get('base') or '—'}  план: {rel(p.plan_path(ch))}"
              f"{'' if p.plan_path(ch).is_file() else ' (файла нет)'}")
    if not opened:
        print("Открытых изменений нет.")
    return 0


def grouped(lines: list) -> list:
    """«ID: причина» с одинаковой причиной — одной строкой: вывод читает агент."""
    out: dict = {}
    for line in lines:
        m = re.match(rf"^({ID}): (.*)$", line)
        out.setdefault(m.group(2) if m else line, []).append(m.group(1) if m else "")
    return [f"{', '.join(ids)}: {why}" if ids[0] else why for why, ids in out.items()]


def cmd_check(p: Project, args) -> int:
    r = run_checks(p)
    errs = r.errs + (r.waits if args.strict else [])
    for line in grouped(errs):
        print(f"ОШИБКА  {line}")
    for line in [] if args.strict else grouped(r.waits):
        print(f"ЖДЁТ    {line}")
    for line in r.warns:
        print(f"ВНИМАНИЕ {line}")
    print(f"sdd: областей {len(p.specs)}, требований и сценариев {len(p.live)}, ошибок {len(errs)}")
    return 1 if errs else 0


def cmd_refs(p: Project, args) -> int:
    code = 0
    for one in args.id:
        print(f"{one}: {'удалено' if one in p.tombs else 'действует' if one in p.live else 'НЕТ ТАКОГО'}")
        code = code if one in p.live or one in p.tombs else 1
        pat = re.compile(rf"(?<![\w-]){re.escape(one)}(?!\w)", re.I)
        for name in p.files:
            if name.startswith("specs/changes/") or name == "specs/sdd.py":
                continue
            try:
                lines = read(ROOT / name).split("\n")
            except (UnicodeDecodeError, OSError):
                continue
            for n, line in enumerate(lines, 1):
                if pat.search(line):
                    print(f"  {name}:{n}: {line.strip()[:120]}")
    return code


def refuse(problems: list) -> int:
    for line in problems:
        print(f"ОТКАЗ   {line}")
    return 1


def quote_of(args) -> str:
    return " ".join(args.quote.split()).replace('"', "'")


def cmd_approve(p: Project, args) -> int:
    ch, now = p.change(args.change), datetime.now().astimezone().isoformat(timespec="seconds")
    if not ch.is_open:
        return refuse([f"{ch.id}: статус {ch.status}, открывайте новое изменение"])
    text = ch.text
    if args.plan:
        if not p.plan_path(ch).is_file():
            return refuse([f"нет файла плана {rel(p.plan_path(ch))}"])
        if ch.status != "approved" and not args.with_delta:
            return refuse(["сначала одобряется дельта (или оба сразу: --with-delta)"])
        text = set_front(text, plan=plan_digest(p.plan_path(ch)), plan_quote=f'"{quote_of(args)}"')
    if not args.plan or args.with_delta:
        problems = [f"не решено: {q}" for q in ch.blockers()]
        if not ch.delta and not ch.none:
            problems.append("дельта пуста")
        r = Report()
        lint_specs(p, r)
        lint_changes(p, r)
        problems += r.errs
        for one, (op, _) in ch.delta.items():
            if op == "REMOVED" and (one in p.live or one not in p.tombs):
                problems.append(f"{one}: уберите из требований и впишите в «Удалённые»")
            if op != "REMOVED" and one not in p.live:
                problems.append(f"{one}: заявлено в дельте, но в спеках такого нет")
        if problems:
            return refuse(problems)
        lines = text.split("\n")
        for i, line in enumerate(lines):
            m = DELTA_RE.match(line)
            if m and m.group(2) in ch.delta:
                op, one = m.group(1), m.group(2)
                mark = "removed" if op == "REMOVED" else p.live[one].hash
                lines[i] = f"- {op} {one} [{mark}]" + line[line.index(" — "):]
            elif re.match(r"^Вердикт:", line):
                lines[i] = "Вердикт: нет"  # новое одобрение отменяет старую сверку
        values = {"status": "approved", "approved": now, "quote": f'"{quote_of(args)}"'}
        if not ch.meta.get("base"):
            res = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=ROOT,
                                 capture_output=True, text=True)
            values["base"] = res.stdout.strip() if res.returncode == 0 else ""
        text = set_front("\n".join(lines), **values)
    write(ch.path, text)
    print(f"{ch.id}: одобрение записано")
    return 0


def cmd_close(p: Project, args) -> int:
    ch = p.change(args.change)
    problems = []
    if ch.status != "approved":
        problems.append(f"статус {ch.status}, закрыть можно только approved")
    if ch.verdict() != "accept":
        problems.append(f"вердикт сверки: {ch.verdict() or 'нет'}, нужен accept")
    if lint_plan(p, ch):
        problems.append(lint_plan(p, ch))
    rows = ch.results()
    for one, (op, _) in ch.delta.items():
        if op == "REMOVED":
            continue
        proof, verdict = rows.get(one, ("", ""))
        if verdict != "conforms" or not proof:
            problems.append(f"{one}: в таблице сверки нет строки с доказательством и вердиктом conforms")
    log = p.cfg.get("changelog", "")
    if log and (not (ROOT / log).is_file() or ch.id not in read(ROOT / log)):
        problems.append(f"в {log} нет ссылки на {ch.id}")
    r = run_checks(p)
    mine = [w for w in r.waits if "изменение открыто" not in w
            and (ch.id in w or w.split(":")[0] in ch.delta)]
    problems += mine + r.errs
    if problems:
        return refuse(list(dict.fromkeys(problems)))
    write(ch.path, set_front(ch.text, status="done", accepted=f'"{quote_of(args)}"'))
    print(f"{ch.id}: закрыто")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="sdd.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"sdd-kit {VERSION}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list").add_argument("path", nargs="*")
    sub.add_parser("status")
    sub.add_parser("check").add_argument("--strict", action="store_true")
    sub.add_parser("refs").add_argument("id", nargs="+")
    for name in ("approve", "close"):
        sp = sub.add_parser(name)
        sp.add_argument("change")
        sp.add_argument("--quote", required=True, help="дословный ответ человека")
        if name == "approve":
            sp.add_argument("--plan", action="store_true")
            sp.add_argument("--with-delta", action="store_true", help="план и дельта одним решением")
    args = ap.parse_args(argv)
    if hasattr(args, "quote") and not args.quote.strip():
        ap.error("--quote пуст: нужны слова человека")
    commands = {"list": cmd_list, "status": cmd_status, "check": cmd_check, "refs": cmd_refs,
                "approve": cmd_approve, "close": cmd_close}
    return commands[args.cmd](Project(), args)


if __name__ == "__main__":
    try:
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:  # вывод обрезали через head: не ошибка
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
