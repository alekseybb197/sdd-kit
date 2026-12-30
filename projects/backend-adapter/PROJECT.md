---
markers: [tests/**, .github/workflows/**]
docs: [README.md, docs/*.md]
changelog: changelog.md
plans: tmp/sdd
---
# Паспорт проекта для SDD: backend-adapter

Единственное место, где записаны команды и границы проекта. Frontmatter читает
`specs/sdd.py`, остальное — агент. Команда скрипта: `python3 specs/sdd.py`.

## Проверки

| Метод | Что доказывает | Команда |
|---|---|---|
| unit | логика; бэкенд и сеть подменены | `pytest tests/<файл> -k <имя>` |
| stand | настоящий процесс `backend-adapter.py` с поддельным бэкендом | `pytest -m manual` |
| static | типы и стиль | `mypy --strict --ignore-missing-imports backend_adapter/ backend-adapter.py` |
| manual | launchd/systemd, вид WEBUI, живой бэкенд | шаги — в доказательстве сверки |

Перед сдачей всегда, в `venv/`, в этом порядке:

```bash
ruff check backend_adapter/ backend-adapter.py
ruff format --check backend_adapter/ backend-adapter.py
mypy --strict --ignore-missing-imports backend_adapter/ backend-adapter.py
pytest
python specs/sdd.py check
```

## Стенд

- Поднимает и гасит сам тест: временный дом, поддельный бэкенд, свободный порт.
- Не прод: рабочий адаптер — порт 9999 и дом `~/.ba`. Тесты их не трогают; токены из
  `adapter.env` в тесты и отчёты не попадают.

## Всегда ярус 3

- Входы `/v1/messages`, `/v1/chat/completions`, `/v1/responses`, `/v1/models`: формат, коды, SSE.
- Маршрутизация TARGET и выбор модели; значения по умолчанию.
- Переменные `ADAPTER_*`, `adapter.yaml`, `tariffs.yaml`, флаги CLI.
- Файлы `state.yaml`, `model-usage.yaml`, JSONL trace, `*.parts`.
- HTTP API и изменяющие действия WEBUI; маскирование секретов.
- Новая зависимость или новый модуль.
- Поставка: имена бинарников, поддерживаемые платформы, `install.sh`, права workflow.
- Ядро: `server.py`, `convert.py`, `streaming.py`, `routing.py`, `config.py`.

## Кто чем владеет

| Факт | Владелец |
|---|---|
| наблюдаемое поведение | `specs/<область>.md` |
| полный перечень `ADAPTER_*` и умолчаний | `docs/environment.md` |
| модули, DAG, поток данных | `docs/architecture.md` |
| почему устроено именно так | `docs/adr/` |

## ADR

ADR — запись «почему так», а не постановка задачи и не отдельное согласование. Поведение задаёт
спека; если ADR с ней расходится, верна спека.

- Пишется, только когда выбор дорого отменить: зависимость, модель хранения, модель процесса или
  потоков, отказ от действующего ADR. Новое поведение и новый контракт сами по себе ADR не требуют.
- Рождается внутри изменения яруса 3, вместе с планом, со статусом `Предложено`. Одобрение плана
  переводит его в `Принято`, закрытие изменения — в `Действует (<версия>, specs/changes/<id>.md)`.
- Полстраницы: контекст, выбор, отвергнутые варианты, следствия. Вместо поведения — номера требований,
  вместо списка правок — ссылка на изменение.
- Уже существующие `Предложено` и `Принято` — запас задач: `/sdd-spec ADR-NNN`.
- Действующие ADR не переписываются и в спеки заранее не переносятся.

## Changelog

`changelog.md`, текущая WIP-версия, строки «Цель / Решение / Следствия».
В «Решение» — ссылка на `specs/changes/<id>.md`.
