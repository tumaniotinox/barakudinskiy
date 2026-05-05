# Telegram Channel Reposter Bot

Парсер постов из любых публичных Telegram-каналов с пересборкой их в **новый собственный пост** в твоём канале — **без источников и без пересылки**, текст очищается от футеров; **медиа** (фото, видео, альбомы) можно включать или отключать в настройках бота.

## Что умеет

- Читает посты из списка каналов-источников через **Telethon** (юзер-аккаунт).
- Очищает текст: удаляет ссылки, `@упоминания`, типичные футеры вида «Источник:», «Подпишись на канал», «via @channel» и т.п.
- Публикует в **твой** канал как новый пост (не пересылка, без указания источника); при включённой опции — **с медиа**, видео идёт как видео, а не как файл.
- Управление через **бот (aiogram 3)**: вкл/выкл, real-time, дедуп по тексту, каналы, интервалы, тихие часы и др.
- **Не забивает память:** контент постов на диск не пишется; хранятся только id и хеши для дедупа.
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

## Деплой 24/7

**Главное про GitHub:** GitHub — это хранилище кода и CI. **Сам он 24/7 ботов не запускает** (Actions имеют лимиты по времени и не предназначены для долгоживущих процессов). Поэтому типичная схема: **код на GitHub** → при push **Actions** собирает образ и **деплоит на Fly.io**, где контейнер крутится бесконечно.

### «Запуск на Git» = деплой из репозитория на Fly.io

1. Один раз создай приложение на Fly.io и секреты (см. «Вариант 1» ниже — шаги `flyctl launch`, volume, `flyctl secrets set`, `authorize.py`).
2. Создай токен для деплоя: `flyctl auth token` (или в [Fly.io dashboard](https://fly.io/dashboard/personal/tokens)).
3. В GitHub репозитории: **Settings → Secrets and variables → Actions → New repository secret** — имя `FLY_API_TOKEN`, значение токен.
4. Скопируйте файл **[`deploy/fly-github-actions.yml`](deploy/fly-github-actions.yml)** в репозитории на GitHub в путь **`.github/workflows/deploy-fly.yml`** (удобнее всего через веб: *Add file → Create new file* — так не нужен PAT с правом `workflow` для git-push).
5. Любой push в ветку `main` запустит workflow и выкатит новую версию на Fly (если настроен секрет `FLY_API_TOKEN`).

> Чтобы **запушить** workflow-файлы из `git` с компьютера, у Personal Access Token должны быть права **`repo`** и **`workflow`**.

### Вариант 1. Fly.io (рекомендую — бесплатно, есть persistent storage)

В репозитории уже лежит `Dockerfile` и `fly.toml`. На любой машине:

```bash
# одноразовая установка flyctl: https://fly.io/docs/hands-on/install-flyctl/
flyctl auth signup            # зарегистрироваться или войти
flyctl launch --no-deploy     # подцепит fly.toml; имя приложения сделай уникальным
flyctl volumes create tg_data --size 1 --region fra

flyctl secrets set \
  API_ID=... API_HASH=... PHONE=+7... \
  SESSION_NAME=Tumaniotinix \
  BOT_TOKEN=... TARGET_CHANNEL=@... ADMIN_IDS=...

flyctl deploy

# одноразовая авторизация Telethon — нужно ввести SMS-код
flyctl ssh console -C "python authorize.py request"
# дождись код и подставь его сюда:
flyctl ssh console -C "python authorize.py code 12345"

# дальше бот работает сам, перезапускается автоматически
flyctl logs
```

### Вариант 2. Render.com (бесплатно, без своего диска)

В репозитории есть `render.yaml`. Зайди на <https://render.com>, свяжи репозиторий — Render предложит создать `Background Worker` по конфигу.

> ⚠️ На бесплатном плане Render нет персистентного диска. Сессия Telethon и `seen.json` сбросятся при каждом редеплое — придётся заново авторизоваться. Подойдёт для тестов; для постоянной работы лучше Fly.io.

### Вариант 3. Свой VPS (Ubuntu) + systemd

```bash
sudo apt install -y python3.12 python3.12-venv git
sudo useradd --system --create-home --shell /bin/bash tgbot
sudo -iu tgbot
git clone <твой-репо> tg-reposter && cd tg-reposter
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env && nano .env
.venv/bin/python authorize.py request
# смотри на свой телефон — код придёт в Telegram
.venv/bin/python authorize.py code 12345
exit
```

```ini
# /etc/systemd/system/tg-reposter.service
[Unit]
Description=Telegram Channel Reposter
After=network.target

[Service]
User=tgbot
WorkingDirectory=/home/tgbot/tg-reposter
ExecStart=/home/tgbot/tg-reposter/.venv/bin/python main.py
Restart=always
RestartSec=5
EnvironmentFile=/home/tgbot/tg-reposter/.env

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now tg-reposter
sudo journalctl -u tg-reposter -f
```

### Вариант 4. Docker (любой хост, в т.ч. локально)

```bash
docker build -t tg-reposter .
# для авторизации:
docker run --rm -it --env-file .env -v $PWD/sessions:/app/sessions -v $PWD/data:/app/data tg-reposter python authorize.py request
docker run --rm -it --env-file .env -v $PWD/sessions:/app/sessions -v $PWD/data:/app/data tg-reposter python authorize.py code 12345
# постоянный запуск:
docker run -d --name tg-reposter --restart=always --env-file .env \
  -v $PWD/sessions:/app/sessions -v $PWD/data:/app/data tg-reposter
```

### Вариант 5. Свой компьютер 24/7 (Windows)

Самое простое: `pythonw.exe main.py`, либо «Планировщик задач» / `nssm` для запуска как Windows-сервис. Но твой ПК должен быть всегда включён и онлайн.

## CI на GitHub

- Шаблон деплоя лежит в **[`deploy/fly-github-actions.yml`](deploy/fly-github-actions.yml)** — его нужно один раз положить в `.github/workflows/deploy-fly.yml` в интерфейсе GitHub (см. раздел выше).
- После этого при push в `main` срабатывает деплой на Fly.io (секрет **`FLY_API_TOKEN`**).

## Безопасность

- `.env`, `*.session` и папка `data/` в `.gitignore` — секреты в репозиторий не попадут. Не выкладывай их в публичный репозиторий.
- Доступ к управлению ботом ограничен списком `ADMIN_IDS`.

## Лицензия

MIT.
