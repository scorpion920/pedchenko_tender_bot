"""
config.py — конфігурація для моніторингу тендерів по харчовим продуктам
у Київській та Черкаській областях.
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

# CPV коди для харчових продуктів
CPV_CODES = [
    # Фрукти, овочі та рослинні продукти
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
    "15850000",  # Дитяче харчування
    "15870000",  # Приправи та добавки
    "15880000",  # Спеціальні дієтичні продукти
    "15890000",  # Різні харчові продукти
    "15980000",  # Інші харчові продукти та напої
    
    # Напої
    "15860000",  # Кава, чай, какао та спеції
    "15980000",  # Безалкогольні напої
]

# Регіони - Київська та Черкаська області
ALLOWED_REGIONS = [
    # Київська область та Київ
    "Київська",
    "Київська область", 
    "Київська обл.",
    "м. Київ",
    "Київ",
    "місто Київ",
    
    # Черкаська область
    "Черкаська",
    "Черкаська область",
    "Черкаська обл.",
    "м. Черкаси",
    "Черкаси",
    "місто Черкаси",
]

# Ключові слова для пошуку в адресах та назвах організацій
ALLOWED_REGION_KEYWORDS = [
    # Київ та околиці
    "Київ", "Киев", "Kiev", "Kyiv",
    "Бориспіль", "Бровари", "Буча", "Васильків", "Вишневе", "Вишгород",
    "Ірпінь", "Обухів", "Переяслав", "Фастів", "Біла Церква",
    
    # Черкаси та околиці  
    "Черка", "Cherkasy", "Cherkassy",
    "Канів", "Золотоноша", "Смела", "Умань", "Чигирин", "Корсунь",
    "Христинівка", "Жашків", "Городище", "Кам'янка",
]

# HTTP налаштування
SESSION_HEADERS = {
    "User-Agent": "pedchenko-food-tender-bot/1.0 (Kyiv-Cherkasy regions food monitoring)",
    "Accept": "application/json",
    "Accept-Language": "uk-UA,uk;q=0.9,en;q=0.8"
}

# Налаштування роботи
REQUEST_TIMEOUT = 8
REQUEST_DELAY = 0.5
CHECK_INTERVAL = get_env_variable("CHECK_INTERVAL", int, required=False, default=600)  # 10 хвилин

# Обмеження для оптимізації
MAX_TENDERS_PER_CHECK = 20  # Максимум тендерів за одну перевірку
MAX_API_REQUESTS = 50       # Максимум запитів до API за раз

# Логування
logger.info("🍎 Конфігурацію для харчових тендерів завантажено!")
logger.info(f"📋 CPV кодів харчових продуктів: {len(CPV_CODES)}")
logger.info(f"🌍 Регіонів (Київська + Черкаська): {len(ALLOWED_REGIONS)}")
logger.info(f"🔍 Ключових слів для пошуку: {len(ALLOWED_REGION_KEYWORDS)}")
logger.info(f"💬 Chat ID: {CHAT_ID}")
logger.info(f"⏰ Інтервал перевірки: {CHECK_INTERVAL // 60} хвилин")

# Валідація
if CHECK_INTERVAL < 300:
    logger.warning("⚠️ Інтервал менше 5 хвилин може призвести до блокування API")

print("✅ Бот налаштовано на:")
print("🍎 Харчові продукти (хліб, крупи, макарони, соки, олія і тд)")
print("📍 Київська та Черкаська області")
print("🤖 Готовий до роботи!")