# Keyman VP Sniper

Автоматический мониторинг канала **Кейман** (`@K3ymaN`), быстрый поиск подарочных Valorant VP-кодов (`RA-...`) из видео и мгновенная доставка:
- копирование в буфер обмена Windows + звуковой сигнал;
- опциональная авто-вставка в браузер (`redeem.riotgames.com`) или открытый клиент Valorant;
- отправка кода в **Telegram / Discord** на телефон (если скрипт крутится 24/7 в облаке, пока ПК выключен).

## Как устроена экономия бесплатного лимита Gemini API
1. **Мониторинг канала (`0` токенов):** каждые N секунд проверяется `/videos` страница канала (или RSS). Gemini API не вызывается вообще.
2. **Этап 1 (`0` токенов, ~3–4 сек):** выгружается раскадровка `sb0` и через `RapidOCR` ищутся чёрные кадры со вставкой `RA-...`.
3. **Этап 2 (Gemini API):**
   - Если `sb0` нашёл код на таймкоде `T`, в `gemini-3.5-flash-lite` (с резервом на `gemini-4-hydrogen`) передаётся только узкий отрезок `[T-15s, T+15s]` для точной проверки символов (`8`/`B`, `0`/`O`).
   - Если `sb0` вставку не зацепил, ролик целиком отправляется в `agentic`-режиме без скачивания видео на ПК.

## 1. Настройка на Windows (когда ПК включён)

1. Скопируй `.env.example` в `.env` и впиши свой ключ `GEMINI_API_KEY` (с [Google AI Studio](https://aistudio.google.com/apikey)):
   ```powershell
   copy .env.example .env
   ```
2. Быстрый тест на готовом ролике (безопасный режим — только буфер и лог, без отправки):
   ```powershell
   python -m keyman_sniper.cli check https://youtu.be/EBSolu9Q0Xo
   ```
3. Запуск мониторинга новых роликов:
   ```powershell
   python -m keyman_sniper.cli watch
   ```
   При первом запуске скрипт запоминает текущий последний ролик в `state.json` и ждёт именно **следующий новый** выход видео.

### Выбор режима ввода (`TARGET_MODE` в `.env`)
- `clipboard_only` — только копирует в буфер обмена + звуковой сигнал + Telegram/Discord.
- `browser` — подключается к Chrome/Edge, запущенному с `--remote-debugging-port=9222`, и вставляет код на `redeem.riotgames.com` (если появится капча или потребуется вход, скрипт остановится и оставит код в буфере).
  Пример запуска Chrome:
  ```powershell
  "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222
  ```
- `client` — вставляет в открытое окно Valorant по координатам поля ввода. Перед использованием откалибруй координаты (наведи мышь на поле ввода кода в Valorant):
  ```powershell
  python -m keyman_sniper.cli calibrate
  ```
  *Примечание:* Riot Vanguard может блокировать программный ввод в клиенте игры — в этом случае код всё равно уже будет в буфере обмена, достаточно нажать `Ctrl+V` и `Enter`.

### Автозапуск на Windows
В «Планировщике заданий» (Task Scheduler) можно создать задачу «При входе в систему»:
- Программа: `python`
- Аргументы: `-m keyman_sniper.cli watch`
- Рабочая папка: `C:\Users\Admin\.gemini\antigravity\scratch\keyman-vp-sniper`

## 2. Работа 24/7, когда ПК выключен

Когда компьютер выключен, ввод прямо в клиент Valorant физически невозможен, но можно ловить код **24/7 в облаке** и сразу получать его **в Telegram/Discord на телефон** (откуда за пару секунд активировать на `shop.riotgames.com/en-us/redeem/`):

- **Вариант А — Бесплатный GitHub Actions (проверка раз в 5 минут):**
  1. Залей этот репозиторий на свой **приватный** GitHub-репозиторий.
  2. В `Settings → Secrets and variables → Actions` добавь секреты:
     - `GEMINI_API_KEY`
     - `TELEGRAM_BOT_TOKEN` (токен бота от `@BotFather`)
     - `TELEGRAM_CHAT_ID` (твой ID от `@userinfobot`)
  3. Готовый воркфлоу уже лежит в `.github/workflows/watch.yml`.
  *Ограничение GitHub Actions:* минимальный интервал cron — раз в ~5–15 минут.

- **Вариант Б — 24/7 Docker-контейнер (Railway / VPS, проверка каждые 10–15 секунд):**
  В репозитории есть готовый `Dockerfile` (запускает `watch` в непрерывном цикле с интервалом `POLL_INTERVAL_SEC`). Достаточно задать переменные окружения `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.
