---
markers: [internal/**, cmd/**, test/**, .github/workflows/**]
docs: [README*.md, docs/*.md]
changelog: CHANGELOG.md
plans: tmp/sdd
---
# Паспорт проекта для SDD: regpanel

Единственное место, где записаны команды и границы проекта. Frontmatter читает
`specs/sdd.py`, остальное — агент. Команда скрипта: `python3 specs/sdd.py`.

## Проверки

| Метод | Что доказывает | Команда |
|---|---|---|
| unit | логика; реестр эмулирует `registrytest` | `go test -race -run <Имя> ./internal/<пакет>/` |
| stand | настоящий `registry:2`, regpanel сайдкаром, HTTPS, Docker | `make e2e` |
| static | формат, vet, staticcheck, синтаксис UI | `make lint && node --check internal/server/web/app.js` |
| manual | вид и поведение UI в браузере, облачный Container API | шаги — в доказательстве сверки |

Перед сдачей всегда: `make lint && make test && python3 specs/sdd.py check`.
Метка в Go — отдельной строкой комментария над функцией: `// sdd:unit CONFIG-R3`.

## Стенд

- Поднять, прогнать, погасить: `make e2e`; оставить: `make e2e-keep`; без Docker Hub:
  `SKIP_DOCKER_LOAD=1 test/stand/run.sh`.
- Пароли стенда генерирует `run.sh`; в отчёты их не вписывать.
- Не прод: только `localhost`. Реестры из личного конфига и `REGPANEL_URL` в тестах не использовать.

## Всегда ярус 3

- HTTP API панели и коды ошибок; инструменты и схемы MCP; команды и флаги CLI.
- Формат YAML, `${ENV}`, правила слияния и горячего применения.
- Аутентификация, CSRF, CSP, `readOnly`, песочница `mcp.filesDir`.
- Удаление тегов и манифестов; формат экспортируемого архива.
- Новая внешняя Go-зависимость.
- Поставка: имена и теги образа и архивов, права и секреты workflow, состав образа.
- Ядро: `internal/registry`, атомарная подмена `state` в `internal/server`.

## Кто чем владеет

| Факт | Владелец |
|---|---|
| наблюдаемое поведение | `specs/<область>.md` |
| полный перечень параметров YAML | `docs/configuration.md` |
| устройство и причины | `docs/architecture.md`; отдельных ADR нет |

## Changelog

`CHANGELOG.md`, раздел `[Unreleased]`, группы «Добавлено / Изменено / Исправлено».
Запись заканчивается ссылкой на `specs/changes/<id>.md`.
