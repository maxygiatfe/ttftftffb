# LoggySave

Telegram-бот на aiogram 3: сохраняет переписки из «Автоматизации чатов» (Business API), показывает удалённые
и изменённые сообщения, мини-апп «Мои чаты», Premium за Stars и крипту (CryptoBot).

## Запуск

```bash
cd loggysave
pip install -r requirements.txt
cp ../.env.example ../.env   # заполнить BOT_TOKEN, ADMIN_IDS и т.д.
python -m bot.main
```

## Деплой на Railway

1. В настройках сервиса задайте **Root Directory = `loggysave`** (там лежат `Procfile` и `requirements.txt`).
2. Добавьте PostgreSQL: без него SQLite стирается при каждом деплое.
3. Задайте переменные из `.env.example`. **`ENCRYPT_KEY` сохраните отдельно**: если потерять, данные не расшифровать.
4. Укажите `WEBAPP_URL` (домен сервиса) и свои `PRIVACY_URL` / `TERMS_URL`.

## Переменные окружения

См. `.env.example`: там у каждой переменной есть комментарий.

## Тесты

```bash
pip install pytest
pytest
```

## Что где

- `bot/handlers/messages.py`: сохранение сообщений и уведомления об удалении/правке
- `bot/shop.py`, `bot/handlers/payments.py`: оплата, промокоды, активация Premium
- `bot/web.py`, `webapp/`: мини-апп и его API (авторизация по подписи Telegram, файлы по подписанным ссылкам)
- `bot/maintenance.py`: срок хранения данных, очистка кэша, оповещения админов о сбоях фоновых задач
- Миграции: лёгкая самописная в `db.init_db()` (новые колонки, индексы, расширение колонок под шифрование)
