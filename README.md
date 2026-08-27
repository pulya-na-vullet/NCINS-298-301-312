# NCINS-298 / 301 / 312 — проверка пути подписания через SignOnline

Единый запуск: **`python app.py`**.

Скрипт прогоняет три связанные задачи (подзадачи NCINS-182), пишет отчёт **с отдельным блоком по каждой задаче** и собирает zip.

| Задача | Метод | Что проверяется |
|---|---|---|
| **NCINS-298** | `POST /v1/sign/retrieve-available-methods` | доступные способы подписания (`ELECTRONIC`) |
| **NCINS-301** | `POST /v1/sign/init` | инициализация, статус `SIGN_PROCESSING` |
| **NCINS-312** | `POST /v1/sign/send-link` | повторная отправка ссылки (нужен `signAppId` из init) |

Тело запросов — как в curl из Jira:

```json
{ "cus": "UEM147", "acus": "XEIGMT" }
```

## Запуск

```bash
python3 -m pip install -r requirements.txt
python3 app.py
```

Опции:

```bash
python3 app.py --open          # открыть HTML-отчёт
python3 app.py --live          # INT-стенд (VPN / alfaintra)
python3 app.py --no-zip        # только тесты и отчёт, без архива
```

После прогона:

- `reports/NCINS-298-301-312-report.html` — сводка + **отдельная секция на каждую задачу**
- `reports/NCINS-298-301-312-report.md`
- `reports/NCINS-298-301-312-report.json`
- `reports/junit.xml`
- `NCINS-298-301-312-tests.zip`

## Что проверяется по задачам

### NCINS-298 · retrieve-available-methods

| Кейс | Ожидание |
|---|---|
| Подготовленный клиент | `200`, в `signTypes` есть `ELECTRONIC` |
| Клиент без методов | `200` и пустой список |
| Нет / пустой / `null` `cus` или `acus` | `400` |
| Неизвестный PIN | `400` + `REDIS_NOT_FOUND` |
| Нет generate-form | `400` + `REDIS_NOT_FOUND` |
| Лишние поля | игнорируются, `200` |
| GET вместо POST | `404` или `405` |

### NCINS-301 · init

| Кейс | Ожидание |
|---|---|
| Init после ПФ | `200`, `status=SIGN_PROCESSING`, есть `operationId` и `signAppId` |
| Нет Redis / нет ПФ | `400` + `REDIS_NOT_FOUND` |
| Нет обязательных полей | `400` |
| Лишние поля | игнорируются, `200` |
| GET вместо POST | `404` или `405` |

### NCINS-312 · send-link

| Кейс | Ожидание |
|---|---|
| После init | `200` и `phoneNumberMask` |
| До init (нет signAppId) | `400` |
| Нет Redis | `400` + `REDIS_NOT_FOUND` |
| Повторная отправка после init | `200` |
| GET вместо POST | `404` или `405` |

### Путь подписания

Сквозной сценарий: **298 → 301 → 312**. Данные в Redis живут час; без шагов 1–2 (мультизаявка и generate-form) на живом стенде будет `REDIS_NOT_FOUND`.

Эндпоинты из комментариев Jira:

```text
POST …/ufr-eos-ul-ncins-core-api/v1/sign/retrieve-available-methods
POST …/ufr-eos-ul-ncins-core-api/v1/sign/init
POST …/ufr-eos-ul-ncins-core-api/v1/sign/send-link
```

Параметры живого стенда — в `.env.example` (скопируйте в `.env`).
