# Ladleap

## Запуск

### Windows (PowerShell)

Установите Python 3 и откройте PowerShell в папке проекта, где находится `requirements.txt`.
При первом запуске создайте виртуальное окружение и установите зависимости.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Если команда `py` недоступна, используйте `python -m venv .venv`.

Для запуска сервера выполните в том же терминале следующие команды.

```powershell
$env:LADLEAP_DB_PATH = "db.sqlite3"
.\.venv\Scripts\python.exe -m uvicorn backend.api.app:create_app --factory
```

Когда Uvicorn сообщит о запуске, откройте [Ladleap](http://127.0.0.1:8000) в браузере.
Оставьте терминал открытым. Для остановки сервера нажмите `Ctrl+C`.
При следующем запуске достаточно повторить команды запуска сервера.

### Linux и macOS

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
LADLEAP_DB_PATH=db.sqlite3 python -m uvicorn backend.api.app:create_app --factory
```

Документация API открывается на [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).
Страница доступна на [127.0.0.1:8000](http://127.0.0.1:8000). Используйте относительные адреса
`/api/...` в клиенте. Для восстановления плана после перезапуска указывайте
тот же файл SQLite. Имя `db.sqlite3` уже исключено из Git. Если сервер
ранее запускался с настройками по умолчанию, его база находится в
`ladleap.sqlite3` в корне проекта.

## Предпросмотр замены

`POST /api/plan/preview` принимает один из двух форматов.

```json
{"day": "вторник", "max_minutes": 10}
```

```json
{"message": "Во вторник у меня только 10 минут"}
```

Оба запроса возвращают предложенный план и `proposal_id`.
Например, для исходного плана из `examples/api-demo.json` ответ содержит
`"total_rub": 475`, а в `meals` на вторник появляется омлет с овощами.
`POST /api/plan/confirm` с этим `proposal_id` сохраняет план.
Код `clarification_needed` (422) предлагает уточнить день и время.
Код `assistant_unavailable` (503) предлагает перейти к ручной форме.

## Настройка ассистента

Перед запуском сервера задайте три переменные окружения.

| Переменная | Значение |
| --- | --- |
| `LADLEAP_ASSISTANT_URL` | Полный URL метода поставщика, совместимого с Chat Completions, включая путь `/chat/completions` |
| `LADLEAP_ASSISTANT_MODEL` | Идентификатор модели у поставщика |
| `LADLEAP_ASSISTANT_API_KEY` | Ключ поставщика для Bearer-аутентификации |

Ключ храните вне Git. Сервер отправляет поставщику фразу и названия дней
текущего плана. Поставщик должен вернуть JSON в `choices[0].message.content`.
При пустой конфигурации работает ручная замена. Для локальной проверки
можно передать подставную функцию в
`create_app(assistant=...)`. Функция принимает фразу и список дней и
возвращает словарь с `day` и `max_minutes` либо пустой словарь,
если нужно уточнение. Для имитации отказа функция поднимает
`backend.api.assistant.AssistantUnavailable`.
