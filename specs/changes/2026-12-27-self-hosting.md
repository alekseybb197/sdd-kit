---
tier: 2
status: done
issue:
approved: 2026-12-31T00:22:32+03:00
quote: "одобрено"
base: 00ef82f7796e
accepted: "Принимаю"
---
# sdd-kit развивается по собственным правилам

## Зачем

Комплект стал самостоятельным проектом с версиями в git. Он должен вестись так же, как проекты, в которые
ставится, и первым испытывать каждое обновление на себе.

## Не входит

- Спеки линтера, одобрения и скилов: появятся, когда туда придёт задача
- CI самого комплекта
- Изменение публичного контракта

## Дельта

- ADDED INSTALL-R1 [9ad357372d91] — файлы проекта не меняются (источник: код)
- ADDED INSTALL-R2 [c38bfa225a48] — локальные правки не затираются (источник: код)
- ADDED INSTALL-R3 [c95326845e15] — нетронутое обновляется (источник: код)
- ADDED INSTALL-R4 [56071e1b3826] — лишнее удаляется (источник: код)
- ADDED INSTALL-R5 [eacbf5313610] — параметры помнятся (источник: код)
- ADDED INSTALL-R6 [faed16fa188e] — меняется только блок правил (источник: код)
- ADDED INSTALL-R7 [8bc0fe6ab454] — пробный запуск ничего не пишет (источник: код)
- ADDED INSTALL-R8 [1de7cb5162c1] — предупреждение о .gitignore (источник: код)
- ADDED RELEASE-R1 [94006aa698df] — один номер (источник: код)
- ADDED RELEASE-R2 [194419a54041] — SemVer (источник: промпт)
- ADDED RELEASE-R3 [92cabf6a3aa0] — установленная копия не правится руками (источник: агент)
- ADDED RELEASE-R4 [cf57c0eac11d] — кандидат проверяется на собственных спеках (источник: агент)

## Влияние

- Рядом: нет, это первые области
- Документы: README.md (развитие комплекта), GUIDE.md раздел 2.3
- ADR: не нужен

## Открытые вопросы

- [ ] [не блокирует] Предупреждать ли при установке версии старше уже стоящей? Сейчас установщик ставит молча.

## Сверка

| ID | Метод | Доказательство | Вердикт |
|---|---|---|---|
| INSTALL-R1 | stand | `tests/test_sdd.py:238` (`Install.test_idempotent_and_careful`): `specs/PROJECT.md` и `changelog.md` не тронуты, `PROJECT.md` сохранён и при `--force`; `install.py:58-74` | conforms |
| INSTALL-R2 | stand | `tests/test_sdd.py:238`, `tests/test_sdd.py:267`: правка `specs/REVIEW.md` пропущена с «правлен локально» и не затёрта, `--force` заменяет; `install.py:65-69` | conforms |
| INSTALL-R3 | stand | `tests/test_sdd.py:267` (`Install.test_upgrade_replaces_untouched_and_remembers_options`): нетронутый `specs/REVIEW.md` старой версии заменён без `--force`; `install.py:65-72` | conforms |
| INSTALL-R4 | stand | `tests/test_sdd.py:267`: нетронутый `specs/gone.md` удалён из проекта; `install.py:99-109` | conforms |
| INSTALL-R5 | stand | `tests/test_sdd.py:267`: повторный запуск без параметров применил `--skills-dir .qwen/skills`, `--rules-file QWEN.md`, `--python venv/bin/python`; `install.py:48-51,111-113` | conforms |
| INSTALL-R6 | stand | `tests/test_sdd.py:238`: `CLAUDE.md` с «# Моё» получил блок один раз, повторный запуск файл не изменил; `install.py:115-123` | conforms |
| INSTALL-R7 | stand | `tests/test_sdd.py:291` (`Install.test_dry_run_writes_nothing`): `--dry-run` не создал файлов; `install.py:70,106,122` (запись только под `not a.dry_run`) | conforms |
| INSTALL-R8 | stand | `tests/test_sdd.py:238`: при `.gitignore` со строкой `.claude/` в выводе есть `!.claude/skills/`; `install.py:125-135` (`git check-ignore` и печать каждого скрытого имени) | conforms |
| RELEASE-R1 | unit | `tests/test_sdd.py:299` (`Release.test_version_is_one`): `VERSION`, `kit/specs/sdd.py` и последняя запись `CHANGELOG.md` дают `0.3.1` | conforms |
| RELEASE-R2 | manual | `CHANGELOG.md:5-26`: таблица совместимости по SemVer 2.0.0; `README.md:107`: шаг выпуска «Номер по таблице в CHANGELOG.md»; выпуск в этом изменении не выполнялся | conforms |
| RELEASE-R3 | unit | `tests/test_sdd.py:306` (`Release.test_own_copy_is_untouched`): sha256 всех файлов установленной копии совпадают с `specs/.sdd-kit.json` | conforms |
| RELEASE-R4 | stand | `tests/test_sdd.py:314` (`Release.test_candidate_accepts_own_specs`): кандидат `kit/` + `install.py` поставлен поверх копии, `specs/sdd.py check` вернул 0, `kit/specs/sdd.py` совпадает с `specs/sdd.py` | conforms |

Замечания:

- `README.md`, `GUIDE.md`: разделы «Развитие самого комплекта» и 2.3 есть, но ссылок на `specs/install.md` и `specs/release.md` нет — в требованиях дельты ссылок нет; принять, потому что разделы описывают процесс и не противоречат требованиям.
- `tests/test_sdd.py:238` (INSTALL-R8): тест проверяет срабатывание предупреждения и строку совета `!.claude/skills/`, но не перечисление имён; имена печатает `install.py:130-133` — принять, потому что проверка `stand` идёт через настоящий `git check-ignore`.
- `tests/test_sdd.py:291` (INSTALL-R7): пробный запуск проверен на пустом каталоге; сохранность существующих файлов тест не покрывает, её обеспечивает `install.py:70,106,122` — принять, потому что запись в коде закрыта условием `not a.dry_run`.
- Сверка не независимая: среда не дала запустить отдельную сессию, спека и дифф перечитаны с нуля в этой же сессии — принять, потому что код не менялся, доказательства получены повторным запуском проверок.

Вердикт: accept
