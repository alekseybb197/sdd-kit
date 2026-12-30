"""Тесты комплекта: python3 -m unittest discover tests. В проекты не устанавливаются."""
import hashlib, json, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
SPEC = """---
id: AREA
code: [src/**]
---
# Область

## Требования

### AREA-R1

**Ответ.** Когда приходит запрос, система должна вернуть 200.
- Проверка: unit

## Удалённые
"""
CID = "2026-01-02-first"
MARK = "sdd:" + "unit"  # раздельно, чтобы check самого комплекта не принял за свою метку


def change(delta, cid_tier="2", extra="", verdict="нет", rows=""):
    return (f"---\ntier: {cid_tier}\nstatus: draft\n---\n# Т\n\n## Дельта\n\n{delta}\n\n## Открытые вопросы\n\n{extra}\n\n"
            f"## Сверка\n\n| ID | Метод | Доказательство | Вердикт |\n|---|---|---|---|\n{rows}\n\nВердикт: {verdict}\n")


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        subprocess.run(["git", "init", "-q"], cwd=self.dir, check=True)
        out = subprocess.run([sys.executable, KIT / "install.py", self.dir], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.put("src/a.py", "x = 1\n")
        self.put("CHANGELOG.md", "# Changelog\n")

    def put(self, name, text):
        p = self.dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def get(self, name):
        return (self.dir / name).read_text(encoding="utf-8")

    def sub(self, name, old, new):
        text = self.get(name)
        self.assertIn(old, text)
        self.put(name, text.replace(old, new))

    def sdd(self, *args, code=0):
        r = subprocess.run([sys.executable, "specs/sdd.py", *args], cwd=self.dir, capture_output=True, text=True)
        self.assertEqual(r.returncode, code, f"{args}\n{r.stdout}{r.stderr}")
        return r.stdout + r.stderr

    def done(self, cid=CID, tier="2"):
        self.put("specs/area.md", SPEC)
        self.put(f"specs/changes/{cid}.md", change("- ADDED AREA-R1 — ответ", tier))
        self.sdd("approve", cid, "--quote", "одобрено")
        self.put("tests/t.py", f"# {MARK} AREA-R1\n")
        self.verify(cid)
        self.put("CHANGELOG.md", f"[x](specs/changes/{cid}.md)\n")
        self.sdd("close", cid, "--quote", "принимаю")

    def verify(self, cid, one="AREA-R1"):
        self.sub(f"specs/changes/{cid}.md", "|---|---|---|---|\n",
                 f"|---|---|---|---|\n| {one} | unit | t.py; a.py:1 | conforms |\n")
        self.sub(f"specs/changes/{cid}.md", "Вердикт: нет", "Вердикт: accept")


class Cycle(Base):
    def test_empty_project_clean(self):
        self.sdd("check", "--strict")

    def test_full_cycle(self):
        self.done()
        self.sdd("check", "--strict")
        self.assertIn("Открытых изменений нет", self.sdd("status"))

    def test_unapproved_requirement(self):
        self.put("specs/area.md", SPEC)
        self.assertIn("ни разу не одобрено", self.sdd("check", code=1))

    def test_draft_waits_but_strict_fails(self):
        self.put("specs/area.md", SPEC)
        self.put(f"specs/changes/{CID}.md", change("- ADDED AREA-R1 — ответ"))
        self.sdd("check")
        self.sdd("check", "--strict", code=1)

    def test_silent_edit_after_close(self):
        self.done()
        self.sub("specs/area.md", "вернуть 200", "вернуть 204")
        self.assertIn("отличается от одобренного", self.sdd("check", code=1))

    def test_edit_inside_code_block_is_seen(self):
        self.done()
        self.sub("specs/area.md", "- Проверка: unit\n", "- Проверка: unit\n\n```\nкод\n```\n")
        self.sdd("check", code=1)

    def test_reformatting_is_not_an_edit(self):
        self.done()
        self.sub("specs/area.md", "система должна вернуть", "система должна\nвернуть")
        self.sdd("check", "--strict")

    def test_amendment_resets_verdict_and_asks_again(self):
        self.put("specs/area.md", SPEC)
        self.put(f"specs/changes/{CID}.md", change("- ADDED AREA-R1 — ответ"))
        self.sdd("approve", CID, "--quote", "да")
        self.verify(CID)
        self.sub("specs/area.md", "200", "204")
        self.assertIn("повторное одобрение: AREA-R1", self.sdd("status"))
        self.sdd("close", CID, "--quote", "ок", code=1)
        self.sdd("approve", CID, "--quote", "да, 204")
        self.assertIn("Вердикт: нет", self.get(f"specs/changes/{CID}.md"))
        self.assertIn("sdd-build", self.sdd("status"))

    def test_blocking_question(self):
        self.put("specs/area.md", SPEC)
        self.put(f"specs/changes/{CID}.md", change("- ADDED AREA-R1 — ответ", extra="- [ ] [блокирует AREA-R1] что?"))
        self.assertIn("не решено", self.sdd("approve", CID, "--quote", "да", code=1))

    def test_close_needs_everything(self):
        self.put("specs/area.md", SPEC)
        self.put(f"specs/changes/{CID}.md", change("- ADDED AREA-R1 — ответ"))
        self.sdd("approve", CID, "--quote", "да")
        out = self.sdd("close", CID, "--quote", "ок", code=1)
        for part in ("нужен accept", "conforms", "CHANGELOG.md", "нет теста с меткой"):
            self.assertIn(part, out)

    def test_second_change_modifies_and_removes(self):
        self.done()
        two = "2026-01-03-second"
        self.sub("specs/area.md", "вернуть 200", "вернуть 204")
        self.put(f"specs/changes/{two}.md", change("- MODIFIED AREA-R1 — 200 → 204"))
        self.sub_time(CID)
        self.sdd("approve", two, "--quote", "да")
        self.verify(two)
        self.put("CHANGELOG.md", f"{CID} {two}")
        self.sdd("close", two, "--quote", "ок")
        self.sdd("check", "--strict")
        self.sub_time(two, "2020-01-02")
        three = "2026-01-04-third"
        text = self.get("specs/area.md")
        self.put("specs/area.md", text[:text.index("### AREA-R1")] + "## Удалённые\n\n- AREA-R1 — причина\n")
        self.put(f"specs/changes/{three}.md", change("- REMOVED AREA-R1 — не нужно", verdict="нет"))
        self.sdd("approve", three, "--quote", "да")
        self.sub(f"specs/changes/{three}.md", "Вердикт: нет", "Вердикт: accept")
        self.put("CHANGELOG.md", f"{CID} {two} {three}")
        self.assertIn("метка на удалённое", self.sdd("close", three, "--quote", "ок", code=1))
        (self.dir / "tests/t.py").unlink()
        self.sdd("close", three, "--quote", "ок")
        self.sdd("check", "--strict")
        self.put("specs/area.md", SPEC + "\n- AREA-R1 — причина\n")
        self.assertIn("использован повторно", self.sdd("check", code=1))

    def sub_time(self, cid, day="2020-01-01"):
        name = f"specs/changes/{cid}.md"
        self.put(name, re.sub(r"approved: .*", f"approved: {day}T00:00:00+03:00", self.get(name)))

    def test_plan_gate(self):
        self.put("specs/area.md", SPEC)
        self.put(f"specs/changes/{CID}.md", change("- ADDED AREA-R1 — ответ", "3"))
        self.put(f"tmp/sdd/{CID}.md", "- [ ] 1. шаг\n\n## Журнал\n")
        self.sdd("approve", CID, "--plan", "--quote", "да", code=1)
        self.sdd("approve", CID, "--quote", "да")
        self.assertIn("план яруса 3 не одобрен", self.sdd("status"))
        self.sdd("approve", CID, "--plan", "--quote", "да")
        self.put(f"tmp/sdd/{CID}.md", "- [x] 1. шаг\n\n## Журнал\n- отклонение\n")
        self.assertIn("sdd-build", self.sdd("status"))
        self.put(f"tmp/sdd/{CID}.md", "- [x] 1. другой\n\n## Журнал\n")
        self.assertIn("план изменён", self.sdd("status"))

    def test_plan_with_delta(self):
        self.put("specs/area.md", SPEC)
        self.put(f"specs/changes/{CID}.md", change("- ADDED AREA-R1 — ответ", "3"))
        self.put(f"tmp/sdd/{CID}.md", "шаг\n")
        self.sdd("approve", CID, "--plan", "--with-delta", "--quote", "да")
        self.assertIn("sdd-build", self.sdd("status"))

    def test_refactoring_without_delta(self):
        self.put(f"specs/changes/{CID}.md", change("- NONE — поведение сохраняется"))
        self.sdd("approve", CID, "--quote", "да")
        self.assertIn("sdd-build", self.sdd("status"))


class Lint(Base):
    def bad(self, old, new, message):
        self.put("specs/area.md", SPEC.replace(old, new))
        self.assertIn(message, self.sdd("check", code=1))

    def test_rules(self):
        self.bad("- Проверка: unit", "- Проверка: глазами", "«- Проверка:»")
        self.bad("должна", "может", "модальности")
        self.bad("### AREA-R1", "### OTHER-R1", "префикс")
        self.bad("- Проверка: unit", "- Контракт: API\n- Проверка: unit", "контракт без проверки stand")

    def test_modality_in_any_gender(self):
        for word in ("контейнер должен", "сообщение должно", "теги должны"):
            self.put("specs/area.md", SPEC.replace("система должна", word))
            self.assertNotIn("модальности", self.sdd("check", code=1))

    def test_two_open_changes_same_id(self):
        self.put("specs/area.md", SPEC)
        for cid in (CID, "2026-01-03-second"):
            self.put(f"specs/changes/{cid}.md", change("- ADDED AREA-R1 — ответ"))
        self.assertIn("сразу в двух", self.sdd("check", code=1))

    def test_broken_delta_line(self):
        self.put(f"specs/changes/{CID}.md", change("- ADD AREA-R1 ответ"))
        self.assertIn("не разобрана", self.sdd("check", code=1))

    def test_links_and_marks(self):
        self.done()
        self.put("docs/a.md", "[ок](../specs/area.md#area-r1) [нет](../specs/area.md#r1) [х](../specs/zzz.md)\n")
        self.put("tests/b.go", f"// {MARK} AREA-R7\n")
        out = self.sdd("check", code=1)
        self.assertIn("нет якоря ../specs/area.md#r1", out)
        self.assertIn("битая ссылка ../specs/zzz.md", out)
        self.assertIn("несуществующее AREA-R7", out)
        self.assertNotIn("#area-r1", out)
        self.assertIn("docs/a.md:1", self.sdd("refs", "AREA-R1"))

    def test_lost_test_is_noticed(self):
        self.done()
        (self.dir / "tests/t.py").unlink()
        self.assertIn("нет теста с меткой", self.sdd("check", code=1))

    def test_list_by_file(self):
        self.put("specs/area.md", SPEC)
        self.assertIn("AREA-R1", self.sdd("list", "src/a.py"))
        self.assertIn("Спек для этих файлов нет", self.sdd("list", "other.py"))


class Install(unittest.TestCase):
    # sdd:stand INSTALL-R1, INSTALL-R2, INSTALL-R6, INSTALL-R8
    def test_idempotent_and_careful(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            subprocess.run(["git", "init", "-q"], cwd=d, check=True)
            (root / "CLAUDE.md").write_text("# Моё\n", encoding="utf-8")
            (root / "changelog.md").write_text("история\n", encoding="utf-8")
            (root / ".gitignore").write_text(".claude/\n", encoding="utf-8")
            run = lambda *a: subprocess.run([sys.executable, KIT / "install.py", d, *a], capture_output=True, text=True)
            out = run("--python", "venv/bin/python").stdout
            self.assertIn("!.claude/skills/", out)
            for skill in ("spec", "build", "verify"):
                self.assertIn(f"\n  .claude/skills/sdd-{skill}/SKILL.md\n", out)
            first = (root / "CLAUDE.md").read_text(encoding="utf-8")
            self.assertTrue(first.startswith("# Моё\n"))
            self.assertIn("venv/bin/python specs/sdd.py", first)
            self.assertNotIn("python3 specs", first)
            self.assertIn("changelog: changelog.md", (root / "specs/PROJECT.md").read_text(encoding="utf-8"))
            (root / "specs/PROJECT.md").write_text("моё", encoding="utf-8")
            (root / "specs/REVIEW.md").write_text("правка", encoding="utf-8")
            run("--python", "venv/bin/python")
            self.assertEqual(first, (root / "CLAUDE.md").read_text(encoding="utf-8"))
            self.assertEqual("правка", (root / "specs/REVIEW.md").read_text(encoding="utf-8"))
            self.assertIn("правлен локально", run().stdout)
            run("--force")
            self.assertEqual("моё", (root / "specs/PROJECT.md").read_text(encoding="utf-8"))
            self.assertNotEqual("правка", (root / "specs/REVIEW.md").read_text(encoding="utf-8"))
            self.assertEqual("история\n", (root / "changelog.md").read_text(encoding="utf-8"))

    # sdd:stand INSTALL-R2, INSTALL-R3, INSTALL-R4, INSTALL-R5
    def test_upgrade_replaces_untouched_and_remembers_options(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            run = lambda *a: subprocess.run([sys.executable, KIT / "install.py", d, *a], capture_output=True, text=True)
            run("--python", "venv/bin/python", "--skills-dir", ".qwen/skills", "--rules-file", "QWEN.md")
            man = root / "specs/.sdd-kit.json"
            state = json.loads(man.read_text(encoding="utf-8"))
            self.assertEqual(state["version"], (KIT / "VERSION").read_text().strip())
            old = {"specs/REVIEW.md": "прежняя версия\n", "specs/gone.md": "ушло\n", "specs/mine.md": "моё\n"}
            for name, text in old.items():
                (root / name).write_text(text, encoding="utf-8")
                state["files"][name] = hashlib.sha256(text.encode()).hexdigest()
            (root / "specs/mine.md").write_text("моё, правленое\n", encoding="utf-8")
            state["version"] = "3.0.9"
            man.write_text(json.dumps(state), encoding="utf-8")
            out = run().stdout
            self.assertIn("3.0.9 →", out)
            self.assertNotIn("прежняя версия", (root / "specs/REVIEW.md").read_text(encoding="utf-8"))
            self.assertFalse((root / "specs/gone.md").exists())
            self.assertEqual("моё, правленое\n", (root / "specs/mine.md").read_text(encoding="utf-8"))
            self.assertFalse((root / ".claude").exists())
            self.assertIn("venv/bin/python specs", (root / "QWEN.md").read_text(encoding="utf-8"))

    # sdd:stand INSTALL-R7
    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([sys.executable, KIT / "install.py", d, "--dry-run"], check=True, capture_output=True)
            self.assertEqual([], list(Path(d).iterdir()))

    # sdd:stand INSTALL-R9
    def test_warns_about_older_version(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            run = lambda *a: subprocess.run([sys.executable, KIT / "install.py", d, *a], capture_output=True, text=True)
            run()
            man = root / "specs/.sdd-kit.json"
            version = (KIT / "VERSION").read_text().strip()
            state = json.loads(man.read_text(encoding="utf-8"))
            state["version"] = "v9.9.9"
            man.write_text(json.dumps(state), encoding="utf-8")
            out = run()
            self.assertEqual(0, out.returncode, out.stderr)
            warning = next((line for line in out.stdout.splitlines() if "старше" in line), "")
            self.assertIn("v9.9.9", warning)
            self.assertIn(version, warning)
            self.assertEqual(version, json.loads(man.read_text(encoding="utf-8"))["version"])
            # Числа сравниваются, а не строки: строкой «v0.3.2» больше «v0.3.10», а по номеру — моложе.
            state = json.loads(man.read_text(encoding="utf-8"))
            state["version"] = "v0.3.10"
            man.write_text(json.dumps(state), encoding="utf-8")
            out = run()
            self.assertEqual(0, out.returncode, out.stderr)
            warning = next((line for line in out.stdout.splitlines() if "старше" in line), "")
            self.assertIn("v0.3.10", warning)
            self.assertIn(version, warning)
            for same_or_newer in (version, "v0.0.1"):
                state = json.loads(man.read_text(encoding="utf-8"))
                state["version"] = same_or_newer
                man.write_text(json.dumps(state), encoding="utf-8")
                self.assertNotIn("старше", run().stdout)
            state = json.loads(man.read_text(encoding="utf-8"))
            state["version"] = "9.9.9"
            man.write_text(json.dumps(state), encoding="utf-8")
            self.assertIn("v9.9.9", run().stdout.splitlines()[0])


class Release(unittest.TestCase):
    # sdd:unit RELEASE-R1
    def test_version_is_one(self):
        version = (KIT / "VERSION").read_text().strip()
        self.assertRegex(version, r"^v\d+\.\d+\.\d+$")
        self.assertIn(f'VERSION = "{version}"', (KIT / "kit/specs/sdd.py").read_text(encoding="utf-8"))
        out = subprocess.run([sys.executable, KIT / "kit/specs/sdd.py", "--version"],
                             capture_output=True, text=True).stdout
        self.assertIn(version, out)
        log = (KIT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertEqual(version, re.search(r"^## \[(v\d+\.\d+\.\d+)\]", log, re.M).group(1))

    # sdd:unit RELEASE-R3
    def test_own_copy_is_untouched(self):
        state = json.loads((KIT / "specs/.sdd-kit.json").read_text(encoding="utf-8"))
        for name, mark in state["files"].items():
            text = (KIT / name).read_text(encoding="utf-8")
            self.assertEqual(mark, hashlib.sha256(text.encode()).hexdigest(),
                             f"{name}: правьте исходник в kit/, а не установленную копию")

    # sdd:stand RELEASE-R4
    def test_candidate_accepts_own_specs(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "repo"
            shutil.copytree(KIT, root, ignore=shutil.ignore_patterns(".git", "tmp", "__pycache__"))
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run([sys.executable, root / "install.py", root], check=True, capture_output=True)
            r = subprocess.run([sys.executable, "specs/sdd.py", "check"], cwd=root, capture_output=True, text=True)
            self.assertEqual(0, r.returncode, r.stdout + r.stderr)
            self.assertEqual((root / "kit/specs/sdd.py").read_text(encoding="utf-8"),
                             (root / "specs/sdd.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
