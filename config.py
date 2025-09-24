"""
config.py — точна конфігурація тільки для вказаних CPV кодів харчування.
"""

import os
import logging
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

def get_env_variable(name: str, cast_type=str, required: bool = True, default=None):
    """Отримати змінну середовища."""
    value = os.getenv(name)
    if value is None:
        if required:
            raise ValueError(f"⚠️ Змінна '{name}' відсутня у .env файлі")
        return default

    if cast_type == bool:
        return value.lower() in ('true', '1', 'yes', 'on')

    try:
        return cast_type(value)
    except (ValueError, TypeError):
        if required:
            raise ValueError(f"⚠️ Змінна '{name}' має неправильний формат")
        return default

# Основні змінні
TELEGRAM_TOKEN = get_env_variable("TELEGRAM_TOKEN", str, required=True)
CHAT_ID = get_env_variable("CHAT_ID", int, required=True)

# ProZorro API
BASE_URL = "https://public.api.openprocurement.org/api/2.5/tenders"

# ТІЛЬКИ ваші CPV коди харчування
CPV_CODES = [
    "15320000",  # Фруктові та овочеві соки

    # Зернові та хлібобулочні вироби
    "15620000",  # Борошно та зернові продукти
    "15810000",  # Хліб та хлібобулочні вироби
    "15820000",  # Кондитерські вироби та торти
    "15830000",  # Шоколад та шоколадні вироби
    "15840000",  # Макаронні вироби

    # Олія та жири
    "15400000",  # Тваринні та рослинні олії та жири
    "15410000",  # Сира олія та жири

    # Консерви та готові страви
    "15870000",  # Приправи та добавки
    "15890000",  # Різні харчові продукти
    "15980000",  # Інші харчові продукти та напої
]

# Регіони - тільки Київська та Черкаська області
ALLOWED_REGIONS = [
    # Київська область
    "Київська", "Київська область", "Київська обл.",
    "м. Київ", "Київ", "місто Київ",

    # Черкаська область
    "Черкаська", "Черкаська область", "Черкаська обл.",
    "м. Черкаси", "Черкаси", "місто Черкаси",
]

# Ключові слова для пошуку
ALLOWED_REGION_KEYWORDS = [
    "Київ", "Kyiv", "Kiev",
    "Черка", "Cherkasy",
]

# HTTP налаштування
SESSION_HEADERS = {
    "User-Agent": "pedchenko-food-tender-bot/1.0",
    "Accept": "application/json"
}

# Налаштування роботи
REQUEST_TIMEOUT = 8
REQUEST_DELAY = 0.5
CHECK_INTERVAL = get_env_variable("CHECK_INTERVAL", int, required=False, default=600)

# База даних для збереження ID тендерів
DATABASE_FILE = "seen_tenders.db"

logger.info("🎯 Конфігурацію для конкретних харчових CPV завантажено!")
logger.info(f"📋 CPV кодів: {len(CPV_CODES)} (тільки ваші харчові)")
logger.info(f"🌍 Регіони: Київська + Черкаська області")
logger.info(f"💾 База даних: {DATABASE_FILE}")
logger.info(f"💬 Chat ID: {CHAT_ID}")

print("✅ Налаштовано ЖОРСТКІ фільтри:")
print(f"🍞 Тільки {len(CPV_CODES)} харчових CPV кодів")
print("📍 Тільки Київська та Черкаська області")
print("💾 З постійним збереженням переглянутих тендерів")