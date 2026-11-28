# 📬 digest-bot

**Персональный AI-агрегатор новостей, который работает 24/7 и бесплатно.**

Ты подписываешься на источники (RSS, Telegram-каналы, Hacker News). Каждое утро
бот собирает всё новое за сутки, удаляет дубли, отбирает важное через
эмбеддинги и шлёт тебе в Telegram **одно** сообщение — короткий дайджест
на русском, сгруппированный по темам.

- 💸 $0/мес — крутится на Oracle Cloud Free Tier или локально
- 🧠 LLM локально (Ollama), без облака и подписок
- 🔌 Легко сменить LLM на MiniMax M3 API (одна строка в `.env`)
- 🐳 Docker / systemd / одна команда для деплоя
- 🧪 Покрыт тестами

```
📬 Дайджест за 09.07.2026

AI / ML
• [OpenAI выложила дешёвую модель](https://…) — OpenAI выпустила MiniMax
  в 3 раза дешевле с тем же качеством, что GPT-4
• [Anthropic добавили компьютер-юзу](https://…) — теперь Claude может
  кликать в браузере и делать скриншоты

Dev / инфра
• [Rust 1.85 вышел](https://…) — стабилизировали async-closures

_Собрано из 5 источников · 7 тем_
```

---

## ⚙️ Архитектура

```
         Источники                  Обработка                  Ты
  ──────────────────►          ────────────────►          ────────►
  RSS / TG / HN        ┌─────────────────────────┐   каждое утро в 9:00
  ↓                    │   SQLite + SQLAlchemy   │   одно сообщение
  APScheduler          │   Ollama (LLM + embed)  │   в Telegram
  раз в час ────────► │   aiogram 3 (бот)       │
  собирает             │   FastAPI /healthcheck  │
                       └─────────────────────────┘
```

- **collect** — async-парсеры для RSS/HN/Telegram через `httpx` + `feedparser`
- **dedup** — эмбеддинги `nomic-embed-text` → косинусная близость → кластеры
- **rank** — свежесть + размер кластера (популярность) → score
- **summarise** — `qwen2.5:7b` пишет одно предложение на русском
- **deliver** — aiogram шлёт в тг с Markdown-разметкой

---

## 🚀 Быстрый старт (локально, 5 минут)

### 1. Клонируй

```bash
git clone https://github.com/oxso1teee/digest-bot.git
cd digest-bot
cp .env.example .env
```

### 2. Создай Telegram-бота

- Открой [@BotFather](https://t.me/BotFather), `/newbot`, скопируй токен
- Открой [@userinfobot](https://t.me/userinfobot), узнай свой `id`

Впиши оба значения в `.env`:

```env
DIGEST_TELEGRAM_BOT_TOKEN=123456:abcdef...
DIGEST_TELEGRAM_OWNER_ID=123456789
```

### 3. Поставь зависимости и запусти Ollama

```bash
# Ollama уже стоит? Проверь:  ollama --version
# Если нет:  curl -fsSL https://ollama.com/install.sh | sh

make install
ollama pull qwen2.5:7b
ollama pull nomic-embed-text
```

### 4. Добавь источники и проверь

```bash
.venv/bin/python -m digest_bot.main
# в другом терминале / в Telegram у бота:
#   /add rss https://habr.com/ru/rss/all
#   /add hn  lang:en
#   /collect        ← сразу собрать
#   /digest         ← сразу получить дайджест
```

### 5. Тесты

```bash
make test
```

---

## 🌐 Деплой 24/7 бесплатно на Oracle Cloud

> **Почему Oracle:** единственный облачный провайдер с **навсегда**
> бесплатным ARM-инстансом (4 ядра, 24 ГБ RAM). На нём спокойно
> живут Ollama + бот + база.

1. Зарегайся на [cloud.oracle.com](https://cloud.oracle.com/) (есть капча — пройди аккуратно)
2. Создай VM.Standard.A1.Flex (4 OCPU, 24 GB) на Ubuntu 24.04
3. Открой порт `8000` в security list
4. Скопируй bootstrap-скрипт и запусти:

```bash
scp scripts/bootstrap.sh ubuntu@<oracle-ip>:~
ssh ubuntu@<oracle-ip>
./bootstrap.sh
# далее — отредактируй .env по подсказке
sudo systemctl restart digest-bot
```

Готово. Бот сам поднимается после ребута, логи в `/home/ubuntu/digest-bot/logs/app.log`,
healthcheck на `http://<ip>:8000/health`.

---

## 🔄 Смена LLM на MiniMax M3 Plus

В `.env` поменяй 4 строки:

```env
DIGEST_LLM_PROVIDER=minimax
DIGEST_LLM_MODEL=MiniMax-M3-Plus
DIGEST_MINIMAX_API_KEY=sk-...
DIGEST_MINIMAX_BASE_URL=https://api.minimaxi.com/v1
```

Перезапусти: `sudo systemctl restart digest-bot`. Больше ничего не надо —
провайдер подгружается автоматически.

---

## 📁 Структура проекта

```
digest-bot/
├── src/digest_bot/
│   ├── bot/         # aiogram 3 бот + хендлеры
│   ├── collectors/  # RSS / Hacker News / Telegram
│   ├── db/          # SQLAlchemy 2.0 модели + async session
│   ├── llm/         # Ollama / MiniMax / Mock провайдеры
│   ├── scheduler/   # APScheduler
│   ├── config.py    # pydantic-settings
│   ├── pipeline.py  # collect → dedup → rank → summarise
│   ├── main.py      # asyncio entrypoint
│   └── web.py       # FastAPI /healthcheck
├── tests/           # pytest, моки для сети и LLM
├── scripts/
│   └── bootstrap.sh # деплой на Oracle Cloud одной командой
├── deploy/
│   └── digest-bot.service
├── docker-compose.yml
├── Dockerfile
└── pyproject.toml
```

---

## 🛠 Команды бота

| команда | что делает |
|---------|------------|
| `/add rss <url>` | добавить RSS-источник |
| `/add hn [query]` | добавить Hacker News (с фильтром) |
| `/add tg <username>` | добавить Telegram-канал (нужны `TELETHON_API_ID/HASH`) |
| `/sources` | список источников |
| `/cat <name> <id…>` | привязать категорию к источникам |
| `/cats` | категории |
| `/time HH:MM` | время рассылки по умолчанию `09:00` |
| `/collect` | собрать сейчас |
| `/digest` | получить дайджест сейчас |
| `/stats` | счётчики |

---

## 📜 Лицензия

MIT © Sergey Puchkov ([@puchkovs](https://github.com/puchkovs); formerly `oxso1teee`)