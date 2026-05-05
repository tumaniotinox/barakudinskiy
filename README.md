# Telegram Channel Reposter Bot

Парсер постов из любых публичных Telegram-каналов с пересборкой их в **новый собственный пост** в твоём канале — **без источников, без медиа, без пересылки**, только чистый текст.

## Что умеет

- Читает посты из списка каналов-источников через **Telethon** (юзер-аккаунт).
- Очищает текст: удаляет ссылки, `@упоминания`, типичные футеры вида «Источник:», «Подписаться», «via @channel» и т.п.
- Публикует пост в **твой** канал как новый текст (не пересылка, без указания источника, без картинок/видео).
- Управление через **бот (aiogram 3)**: вкл/выкл, список источников, целевой канал, интервалы публикации и опроса, тихие часы, правила очистки, кастомная подпись.
- **Не забивает память:** содержимое постов нигде не сохраняется. На диск пишутся только `id` уже опубликованных сообщений (короткий буфер на канал) — для дедупликации.
- Полностью автономен: один раз настроил — дальше работает сам.

## Структура

```
.
├── main.py                  # запуск
├── bot/                     # aiogram-бот управления
│   ├── handlers.py
│   ├── keyboards.py
│   └── states.py
├── parser/                  # Telethon + планировщик
│   ├── client.py
│   └── scheduler.py
├── config/
│   └── settings.py          # хранение настроек и id уже виденных сообщений
├── utils/
│   ├── text_cleaner.py      # очистка от источников
│   └── logger.py
├── tests/                   # юнит-тесты
├── requirements.txt
├── .env.example
└── .gitignore
```

## Что нужно для запуска

1. **Python 3.11+** (на Windows можно поставить с [python.org](https://www.python.org/downloads/) — обязательно отметить «Add Python to PATH»).
2. **API_ID и API_HASH** — получи на <https://my.telegram.org/apps>.
3. **Номер телефона** того аккаунта, с которого будут читаться каналы.
4. **BOT_TOKEN** — создай бота у [@BotFather](https://t.me/BotFather).
5. **Канал**, в который будем публиковать. Сделай созданного бота **админом** этого канала с правом «Публиковать сообщения».
6. **Свой Telegram ID** — узнай у [@userinfobot](https://t.me/userinfobot).

> Юзер-аккаунт, чьи `API_ID/API_HASH` и телефон ты использовал, должен быть **подписан** на каналы-источники (или они должны быть публичными), иначе Telethon не получит к ним доступ.

## Установка локально (Windows / PowerShell)

```powershell
# 1. Перейти в папку проекта
cd C:\Users\admin\Desktop\telegrambussssi

# 2. Виртуальное окружение
py -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Зависимости
pip install -r requirements.txt

# 4. Скопировать пример .env и заполнить
Copy-Item .env.example .env
notepad .env

# 5. Запуск (при первом запуске Telethon попросит код подтверждения из Telegram)
python main.py
```

## Установка локально (Linux / macOS)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
nano .env
python main.py
```

## Как пользоваться ботом

После запуска напиши своему боту в Telegram:

- `/start` — главное меню (только для admin-id из `.env`).
- `/menu` — то же самое.
- `/id` — узнать свой Telegram-id.

В меню доступны кнопки:

- **Статус: Включено/Выключено** — глобальный тумблер парсинга.
- **📡 Каналы-источники** — добавить/удалить источники. Принимает `@username`, `t.me/...` и числовой id.
- **🎯 Целевой канал** — куда публиковать.
- **⏱ Интервалы** — раз в сколько минут публиковать пост и как часто опрашивать каналы.
- **🌙 Тихие часы** — часы локального времени, в которые публикация пропускается.
- **✂️ Очистка текста** — переключатели: удалять ссылки, `@упоминания`, пропускать пересылки и посты-«только-медиа», а также мин/макс длина.
- **📝 Подпись** — необязательная подпись, которая добавляется в конец каждого поста.
- **📊 Статистика** — текущее состояние и размер очереди.

## Тесты

```bash
pip install pytest
pytest -q
```

## Деплой на сервер 24/7

Самый простой способ — VPS с Linux (Ubuntu) и `systemd`:

```ini
# /etc/systemd/system/tg-reposter.service
[Unit]
Description=Telegram Channel Reposter
After=network.target

[Service]
WorkingDirectory=/opt/tg-reposter
ExecStart=/opt/tg-reposter/.venv/bin/python main.py
Restart=always
RestartSec=5
EnvironmentFile=/opt/tg-reposter/.env

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now tg-reposter
sudo journalctl -u tg-reposter -f
```

Подойдут также Railway, Render, Fly.io, любой Docker-хост. **GitHub сам бот не запускает** — он только хранит код. Но из репозитория можно деплоить на хостинг автоматически.

## Безопасность

- `.env`, `*.session` и папка `data/` в `.gitignore` — секреты в репозиторий не попадут. Не выкладывай их в публичный репозиторий.
- Доступ к управлению ботом ограничен списком `ADMIN_IDS`.

## Лицензия

MIT.
