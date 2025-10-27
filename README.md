# Telegram-бот для студии 3D-печати FlexForge

Этот бот предназначен для автоматизации приёма заказов на 3D-печать и консультаций.

## Функционал
- Приветствие и выбор между консультацией по своей модели и заказом из каталога.
- Консультация: Предоставляет ссылку на контакт с менеджером.
- Заказ из каталога: Позволяет выбрать модель из Google Sheets, указать количество, материал (если применимо), адрес доставки и контактные данные.
- Подтверждение заказа и оплата через ЮKassa.
- Автоматическая запись всех заказов в Google Sheets.

## Технологический стек
- Python 3.10+
- aiogram (для Telegram бота)
- gspread (для интеграции с Google Sheets)
- yookassa-python (для интеграции с ЮKassa)
- python-dotenv (для управления переменными окружения)

## Установка и запуск

### 1. Клонирование репозитория
```bash
git clone <URL_ВАШЕГО_РЕПОЗИТОРИЯ>
cd bot_flexforge
```

### 2. Создание и активация виртуального окружения
```bash
python -m venv venv
source venv/bin/activate  # Для Linux/macOS
# venv\Scripts\activate  # Для Windows
```

### 3. Установка зависимостей
```bash
pip install -r requirements.txt
```

### 4. Настройка Google Sheets API
1. Создайте новый проект в Google Cloud Console.
2. Включите Google Sheets API и Google Drive API.
3. Создайте учётную запись службы (Service Account) и сгенерируйте JSON-ключ.
4. **Сохраните JSON-ключ в файл** (например, `flexforge-credentials.json`) в корневой директории проекта.
5. Предоставьте этой учётной записи доступ к вашей Google Таблице (поделитесь таблицей с email-адресом учётной записи службы).
6. Укажите **путь к этому JSON-файлу** в переменной окружения `GOOGLE_CREDENTIALS_PATH` в файле `.env`.

### 5. Настройка ЮKassa API
1. Зарегистрируйтесь в ЮKassa и получите `Shop ID` и `Secret Key`.
2. Укажите эти данные в файле `.env`.

### 6. Настройка файла `.env`
Скопируйте файл `.env.example` в `.env` и заполните значения собственными данными:

```
BOT_TOKEN=ВАШ_ТОКЕН_БОТА
GOOGLE_CREDENTIALS_PATH=/path/to/your/flexforge-credentials.json # Путь к файлу JSON-ключа
YOOKASSA_SHOP_ID=ВАШ_SHOP_ID_ЮKASSA
YOOKASSA_SECRET_KEY=ВАШ_SECRET_KEY_ЮKASSA
OWNER_ID=ID_АДМИНИСТРАТОРА_ТЕЛЕГРАМ
```

**Важно**: `GOOGLE_CREDENTIALS_PATH` должен указывать на файл с вашими учётными данными Google Service Account. Не храните сам JSON в репозитории — сохраните его в безопасном месте и обновите путь в `.env`.

### 7. Запуск бота
```bash
python main.py
```

### 8. Настройка Webhook для ЮKassa (для Production)

Для обработки уведомлений об оплате от ЮKassa в production-среде необходимо настроить webhook. Бот в режиме polling не может принимать входящие HTTP-запросы напрямую. Вам потребуется:

1.  **Публичный URL**: Ваш сервер должен иметь публично доступный URL, по которому ЮKassa сможет отправлять уведомления (например, `https://yourdomain.com/webhook/yookassa`).
2.  **Веб-сервер**: Используйте фреймворк, такой как `aiohttp` (как показано в закомментированном коде `main.py` или в отдельном файле), для создания HTTP-сервера, который будет слушать POST-запросы по указанному URL.
3.  **Обработчик**: Этот веб-сервер должен вызывать функцию `yookassa_webhook_handler` из `handlers.py` при получении запроса от ЮKassa.
4.  **Настройка в ЮKassa**: В личном кабинете ЮKassa укажите ваш публичный URL как адрес для уведомлений (Webhook URL).

**Пример (псевдокод для `main.py` или отдельного файла `webhook_server.py`):**

```python
# from aiohttp import web
# from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_webhook
#
# # ... (инициализация бота и диспетчера)
#
# WEB_SERVER_HOST = "0.0.0.0"
# WEB_SERVER_PORT = 8000
# WEBHOOK_PATH = "/webhook/yookassa"
# WEBHOOK_URL = f"https://yourdomain.com{WEBHOOK_PATH}" # Ваш публичный домен
#
# async def start_webhook_server():
#     app = web.Application()
#     webhook_requests_handler = SimpleRequestHandler(dispatcher=dp, bot=bot)
#     webhook_requests_handler.register(app, path=WEBHOOK_PATH)
#     setup_webhook(bot, WEBHOOK_URL)
#
#     runner = web.AppRunner(app)
#     await runner.setup()
#     site = web.TCPSite(runner, WEB_SERVER_HOST, WEB_SERVER_PORT)
#     await site.start()
#
# if __name__ == "__main__":
#     # Запускать либо polling, либо webhook, но не оба одновременно
#     # asyncio.run(main()) # Для polling
#     # asyncio.run(start_webhook_server()) # Для webhook
```

Для локальной разработки и тестирования webhook можно использовать `ngrok` для создания туннеля к вашему локальному серверу.

## Структура Google Таблиц

### Лист "Catalog"
Должен содержать следующие колонки:
- `ID`: Уникальный идентификатор модели (число).
- `Название`: Название модели.
- `Описание`: Описание модели.
- `Изображение`: (Опционально) Ссылка на изображение модели (например, ссылка на изображение в Google Drive с публичным доступом или CDN).
- `Цена (руб)`: Цена модели в рублях (число).
- `Материал`: (Опционально) Список материалов через запятую, если есть выбор (например, "PLA, ABS, PETG").

### Лист "Orders"
Будет автоматически заполняться ботом. Должен содержать следующие колонки:
- `ID_заказа`: Уникальный идентификатор заказа.
- `User_ID`: ID пользователя Telegram.
- `Ссылка на пользователя`: Кликабельная ссылка на профиль пользователя в Telegram.
- `Модель`: Название заказанной модели.
- `Кол-во`: Количество.
- `Цена`: Цена за единицу.
- `Итого`: Общая стоимость заказа.
- `Адрес`: Адрес доставки.
- `Контакты`: Контактный телефон или email пользователя.
- `Статус`: Статус заказа (например, "Новый", "Оплачено", "Отменено").
- `Дата`: Дата и время создания заказа.
# FlexForge-BOT
