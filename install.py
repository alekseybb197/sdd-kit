#!/usr/bin/env python3
"""Установка и обновление sdd-kit в репозитории. Только stdlib, Python 3.9+.

  python3 install.py /путь/к/репозиторию [--passport projects/regpanel/PROJECT.md]
                     [--python venv/bin/python] [--dry-run] [--force]
  Другой агент: --skills-dir .qwen/skills --rules-file QWEN.md

Файлы проекта (паспорт, changelog, .gitignore, ваши спеки) не перезаписываются никогда.
Файлы комплекта обновляются, если вы их не правили; изменённые вами — только с --force.
Что и какой версии стоит, записано в specs/.sdd-kit.json; повторный запуск берёт параметры оттуда.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE / "kit"
VERSION = (HERE / "VERSION").read_text(encoding="utf-8").strip()
MANIFEST = "specs/.sdd-kit.json"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def version_key(text: str):
    """Числовые части версии vX.Y.Z; None, если номер нераспознан."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", text.strip())
    return tuple(int(x) for x in m.groups()) if m else None


def version_label(text: str) -> str:
    """Номер в каноническом виде vX.Y.Z, даже если в файле записан без префикса."""
    key = version_key(text)
    return "v" + ".".join(map(str, key)) if key else text


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", type=Path)
    ap.add_argument("--passport", type=Path, help="готовый PROJECT.md вместо заготовки")
    ap.add_argument("--python", help="интерпретатор, который впишется в скилы")
    ap.add_argument("--skills-dir")
    ap.add_argument("--rules-file")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    root = a.target.resolve()
    if not root.is_dir():
        ap.error(f"нет каталога {root}")
    if a.passport and not a.passport.is_file():
        ap.error(f"нет файла {a.passport}")

    past = json.loads((root / MANIFEST).read_text(encoding="utf-8")) if (root / MANIFEST).is_file() else {}
    a.python = a.python or past.get("python", "python3")
    a.skills_dir = (a.skills_dir or past.get("skills_dir", ".claude/skills")).rstrip("/")
    a.rules_file = a.rules_file or past.get("rules_file", "CLAUDE.md")
    before = past.get("files", {})
    installed = version_label(past.get("version", "—"))
    print(f"sdd-kit {installed} → {version_label(VERSION)}{'  (пробный запуск)' if a.dry_run else ''}")
    old, new = version_key(installed), version_key(VERSION)
    if old and new and new < old:
        print(f"ВНИМАНИЕ: устанавливаемая версия {version_label(VERSION)} старше установленной {installed}")

    def adapt(text: str) -> str:
        return text.replace("python3 specs/sdd.py", f"{a.python} specs/sdd.py")

    def put(dst: str, text: str, owned: bool) -> bool:
        path = root / dst
        if path.exists():
            now = path.read_text(encoding="utf-8")
            if now == text:
                print(f"  без изменений  {dst}")
                return True
            untouched = before.get(dst) == digest(now)
            if not owned or not (a.force or untouched):
                why = "файл проекта" if not owned else "правлен локально; --force заменит"
                print(f"  ПРОПУЩЕН       {dst} ({why})")
                return False
        if not a.dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        print(f"  записан        {dst}")
        return True

    installed, files = [], {}
    for src in sorted(p for p in KIT.rglob("*") if p.is_file()):
        name = src.relative_to(KIT).as_posix()
        if name == "CLAUDE.md.fragment" or "__pycache__" in name:
            continue
        text, owned = src.read_text(encoding="utf-8"), True
        if name.startswith("skills/"):
            name = a.skills_dir + name[len("skills"):]
            text = adapt(text)
        elif name == "specs/PROJECT.md":
            owned = False
            if a.passport:
                text = a.passport.read_text(encoding="utf-8")
            else:
                logs = [p.name for p in root.iterdir() if p.name.lower() == "changelog.md"]
                if logs:
                    text = text.replace("changelog: CHANGELOG.md", f"changelog: {logs[0]}")
            text = adapt(text)
        done = put(name, text, owned)
        installed.append(name)
        if owned and (done or name in before):
            files[name] = digest(text) if done else before[name]

    # Файлы прежней версии, которых в новой нет: убираем нетронутые.
    for name in sorted(set(before) - set(files)):
        path = root / name
        if name in installed or not path.is_file() or root not in path.resolve().parents:
            continue
        if digest(path.read_text(encoding="utf-8")) == before[name]:
            print(f"  удалён         {name}")
            if not a.dry_run:
                path.unlink()
        else:
            print(f"  ОСТАВЛЕН       {name} (больше не нужен, но правлен локально)")
    if not a.dry_run:
        state = {"version": VERSION, "python": a.python, "skills_dir": a.skills_dir,
                 "rules_file": a.rules_file, "files": files}
        (root / MANIFEST).write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Правила: блок между метками, повторная установка его обновляет.
    block = adapt((KIT / "CLAUDE.md.fragment").read_text(encoding="utf-8")).strip()
    rules = root / a.rules_file
    old = rules.read_text(encoding="utf-8") if rules.exists() else ""
    pat = re.compile(r"<!-- sdd:begin -->.*?<!-- sdd:end -->", re.S)
    new = pat.sub(lambda _: block, old) if pat.search(old) else (old.rstrip() + "\n\n" if old else "") + block + "\n"
    print(f"  {'без изменений ' if new == old else 'блок правил   '} {a.rules_file}")
    if new != old and not a.dry_run:
        rules.write_text(new, encoding="utf-8")

    ignored = []
    for name in installed + [MANIFEST, a.rules_file]:
        res = subprocess.run(["git", "check-ignore", "-q", name], cwd=root, capture_output=True)
        if res.returncode == 0:
            ignored.append(name)
    if ignored:
        print("\nВНИМАНИЕ: .gitignore скрывает установленное, в репозиторий оно не попадёт:")
        for name in ignored:
            print(f"  {name}")
        if any(n.startswith(".claude/") for n in ignored):
            print("Замените строку «.claude/» в .gitignore на:\n  .claude/*\n  !.claude/skills/\n  !.claude/rules/")
    card = root / "specs/PROJECT.md"
    todo = "заполните specs/PROJECT.md и " if card.is_file() and "sdd:unfilled" in card.read_text(encoding="utf-8") else ""
    print(f"\nДальше: {todo}запустите {a.python} specs/sdd.py check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
