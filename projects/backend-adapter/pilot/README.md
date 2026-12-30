# Пилот: failover в backend-adapter

Черновик спеки по ADR-042 и коду v1.0.4. Одобрение не проставлено: оно ваше.

После установки комплекта скопируйте отсюда `specs/` в репозиторий, поставьте метки над существующими тестами:

| Метка | Файл | Тест |
|---|---|---|
| `# sdd:unit FAILOVER-R1, FAILOVER-R8, FAILOVER-R9` | `tests/test_config.py` | `test_backend_base_list_probe` |
| `# sdd:unit FAILOVER-R2` | `tests/test_config.py` | `test_backend_base_list_rejects_entire_entry` |
| `# sdd:unit FAILOVER-R3, FAILOVER-R4, FAILOVER-R5, FAILOVER-R6` | `tests/test_server.py` | `test_base_failover` |
| `# sdd:unit FAILOVER-R10` | `tests/test_webui_status.py` | `test_backend_base_list_and_last_address` |

Затем `python specs/sdd.py check`. Он покажет два пробела:

- **R7** — среди тестов со списком адресов нет случая, когда недоступны все;
- **R1, stand** — в `test_manual_check.py` настоящий процесс запускается только с одиночным `base`.

Оба требуют новых тестов, это и есть работа `sdd-build` для baseline.
