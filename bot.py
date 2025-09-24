"""
bot.py — повний Telegram бот для моніторингу тендерів ProZorro з діагностикою.
"""

import logging
import asyncio
import signal
from typing import List
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
)
from telegram.error import TelegramError, NetworkError, RetryAfter

from tender_api import ProZorroAPI
from config import TELEGRAM_TOKEN, CHAT_ID, CHECK_INTERVAL, CPV_CODES, ALLOWED_REGIONS, BASE_URL

# Налаштування логування
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('bot.log', encoding='utf-8')
    ]
)
logger = logging.getLogger(__name__)

# Глобальні змінні
api = ProZorroAPI()
application = None


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробник команди /start."""
    welcome_message = (
        "👋 Привіт! Це бот моніторингу тендерів ProZorro.\n\n"
        "🤖 Я автоматично перевіряю нові тендери кожні 10 хвилин\n"
        "🎯 Фільтрую за регіонами: Київ, Черкаси\n"
        "📋 CPV коди: харчування та супутні товари\n\n"
        "Використовуйте /help для перегляду всіх команд."
    )
    await update.message.reply_text(welcome_message, parse_mode="Markdown")


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробник команди /help."""
    help_text = (
        "📖 *Доступні команди:*\n\n"
        "/start \\- початок роботи\n"
        "/help \\- ця довідка\n"
        "/tenders \\- отримати нові тендери зараз\n"
        "/stats \\- статистика роботи бота\n"
        "/status \\- перевірити статус бота\n"
        "/debug \\- діагностика фільтрації\n"
        "/filters \\- показати поточні фільтри\n"
        "/test\\_api \\- тестувати ProZorro API\n"
        "/reset\\_cache \\- очистити кеш тендерів\n\n"
        "🤖 Бот працює автоматично і надсилає нові тендери кожні 10 хвилин\\."
    )
    await update.message.reply_text(help_text, parse_mode="MarkdownV2")


async def debug(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Команда для діагностики проблем з фільтрацією."""
    try:
        await update.message.reply_text("🔍 Запускаю діагностику фільтрації...")
        
        # Тимчасово змінюємо рівень логування
        old_level = logging.getLogger('tender_api').level
        logging.getLogger('tender_api').setLevel(logging.DEBUG)
        
        results = api.search_tenders()
        stats = api.get_stats()
        
        # Відновлюємо рівень логування
        logging.getLogger('tender_api').setLevel(old_level)
        
        # Формуємо звіт
        filter_stats = stats.get('filter_stats', {})
        report = (
            f"🔬 *Діагностичний звіт:*\n\n"
            f"📊 *Статистика обробки:*\n"
            f"• Всього оброблено: {filter_stats.get('total_processed', 0)}\n"
            f"• Вже бачені: {filter_stats.get('already_seen', 0)}\n"
            f"• Відхилено за статусом: {filter_stats.get('status_filtered', 0)}\n"
            f"• Відхилено за регіоном: {filter_stats.get('region_filtered', 0)}\n"
            f"• Відхилено за CPV: {filter_stats.get('cpv_filtered', 0)}\n"
            f"• Пройшли фільтри: {filter_stats.get('passed_filters', 0)}\n\n"
            f"📝 Детальні логи дивіться в консолі або файлі bot.log"
        )
        
        await update.message.reply_text(report, parse_mode="Markdown")
        
        if results:
            await update.message.reply_text(f"✅ Знайдено {len(results)} тендерів!")
        else:
            await update.message.reply_text(
                "❌ Тендерів не знайдено. Перевірте логи для деталей.\n"
                "Можливо, потрібно розширити фільтри."
            )
            
    except Exception as e:
        logger.error(f"Помилка діагностики: {e}")
        await update.message.reply_text(f"⚠️ Помилка діагностики: {str(e)}")


async def filters(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Показує поточні фільтри."""
    try:
        cpv_text = "\n".join([f"• {code}" for code in CPV_CODES[:10]])  # Перші 10
        if len(CPV_CODES) > 10:
            cpv_text += f"\n• ... та ще {len(CPV_CODES) - 10}"
        
        regions_text = "\n".join([f"• {region}" for region in ALLOWED_REGIONS[:10]])
        if len(ALLOWED_REGIONS) > 10:
            regions_text += f"\n• ... та ще {len(ALLOWED_REGIONS) - 10}"
        
        filters_text = (
            f"🎯 *Поточні фільтри:*\n\n"
            f"📋 *CPV коди* ({len(CPV_CODES)} шт.):\n{cpv_text}\n\n"
            f"🌍 *Дозволені регіони* ({len(ALLOWED_REGIONS)} шт.):\n{regions_text}\n\n"
            f"⚙️ *Інші умови:*\n"
            f"• Статус: active.tendering\n"
            f"• Максимум сторінок: 15\n"
            f"• Тендерів на сторінку: 100"
        )
        
        await update.message.reply_text(filters_text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"Помилка показу фільтрів: {e}")
        await update.message.reply_text("⚠️ Помилка отримання фільтрів.")


async def test_api(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Команда для швидкого тестування API без фільтрів."""
    try:
        await update.message.reply_text("🧪 Тестую ProZorro API...")
        
        # Робимо один запит до API без фільтрації
        url = f"{BASE_URL}?limit=10&descending=1&mode=_all_"
        response = api.session.get(url, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            tenders = data.get("data", [])
            
            test_report = (
                f"🔬 *Тест API результат:*\n\n"
                f"📡 URL: {url[:50]}...\n"
                f"📊 Статус відповіді: {response.status_code}\n"
                f"📝 Отримано тендерів: {len(tenders)}\n\n"
            )
            
            if tenders:
                # Показуємо інформацію про перші 3 тендери
                test_report += "📋 *Приклади тендерів:*\n"
                for i, tender in enumerate(tenders[:3]):
                    title = tender.get("title", "Без назви")[:30]
                    status = tender.get("status", "Невідомо")
                    cpv = tender.get("classification", {}).get("id", "Невідомо")
                    
                    procuring_entity = tender.get("procuringEntity", {})
                    region = procuring_entity.get("address", {}).get("region", "Невідомо")
                    
                    test_report += f"{i+1}. {title}...\n"
                    test_report += f"   Статус: {status}\n"
                    test_report += f"   CPV: {cpv}\n"
                    test_report += f"   Регіон: {region}\n\n"
            
            await update.message.reply_text(test_report, parse_mode="Markdown")
        else:
            await update.message.reply_text(f"❌ API помилка: {response.status_code}")
            
    except Exception as e:
        logger.error(f"Помилка тестування API: {e}")
        await update.message.reply_text(f"⚠️ Помилка тестування: {str(e)}")


async def reset_cache(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Команда для скидання кешу оброблених тендерів."""
    try:
        old_count = len(api.seen_tenders)
        api.seen_tenders.clear()
        
        await update.message.reply_text(
            f"🧹 Кеш очищено!\n"
            f"Було в пам'яті: {old_count} тендерів\n"
            f"Тепер: {len(api.seen_tenders)} тендерів\n\n"
            f"Наступна перевірка покаже всі тендери як \"нові\"."
        )
        
        logger.info(f"Кеш оброблених тендерів очищено користувачем. Було: {old_count}")
        
    except Exception as e:
        logger.error(f"Помилка очищення кешу: {e}")
        await update.message.reply_text(f"⚠️ Помилка очищення кешу: {str(e)}")


async def tenders(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробник команди /tenders."""
    try:
        await update.message.reply_text("🔍 Шукаю нові тендери...")
        
        results = api.search_tenders()

        if not results:
            stats = api.get_stats()
            filter_stats = stats.get('filter_stats', {})
            await update.message.reply_text(
                f"📭 Немає нових тендерів, що відповідають критеріям.\n\n"
                f"📊 Статистика:\n"
                f"• Оброблено: {filter_stats.get('total_processed', 0)}\n"
                f"• Відхилено за регіоном: {filter_stats.get('region_filtered', 0)}\n"
                f"• Відхилено за CPV: {filter_stats.get('cpv_filtered', 0)}\n\n"
                f"Використовуйте /debug для детального аналізу."
            )
            return

        max_manual_tenders = 5
        tenders_to_show = results[:max_manual_tenders]
        
        await update.message.reply_text(
            f"📋 Знайдено {len(results)} тендерів. Показую перші {len(tenders_to_show)}:"
        )

        for tender in tenders_to_show:
            try:
                await update.message.reply_text(tender, parse_mode="Markdown")
                await asyncio.sleep(0.5)
            except TelegramError as e:
                logger.warning(f"Помилка відправки тендера: {e}")
                await update.message.reply_text(
                    "⚠️ Помилка форматування тендера."
                )

        if len(results) > max_manual_tenders:
            await update.message.reply_text(
                f"📌 Залишилось ще {len(results) - max_manual_tenders} тендерів."
            )

    except Exception as e:
        logger.error(f"Помилка у команді /tenders: {e}")
        await update.message.reply_text(
            "⚠️ Сталася помилка при отриманні тендерів. Спробуйте пізніше."
        )


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробник команди /stats."""
    try:
        stats_data = api.get_stats()
        
        filter_stats = stats_data.get('filter_stats', {})
        
        stats_message = (
            f"📊 *Статистика бота:*\n\n"
            f"🔍 Оброблено тендерів: {stats_data['seen_tenders_count']}\n"
            f"📝 Максимум в пам'яті: {stats_data['max_seen_tenders']}\n"
            f"⏰ Інтервал перевірки: {CHECK_INTERVAL // 60} хвилин\n\n"
            f"📈 *Остання фільтрація:*\n"
            f"• Всього: {filter_stats.get('total_processed', 0)}\n"
            f"• За статусом: {filter_stats.get('status_filtered', 0)}\n"
            f"• За регіоном: {filter_stats.get('region_filtered', 0)}\n"
            f"• За CPV: {filter_stats.get('cpv_filtered', 0)}\n"
            f"• Пройшли: {filter_stats.get('passed_filters', 0)}\n\n"
            f"🤖 Статус: Активний"
        )
        
        await update.message.reply_text(stats_message, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"Помилка у команді /stats: {e}")
        await update.message.reply_text("⚠️ Помилка отримання статистики.")


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обробник команди /status."""
    await update.message.reply_text(
        "✅ Бот працює нормально!\n"
        f"🔄 Автоперевірка кожні {CHECK_INTERVAL // 60} хвилин\n"
        f"Використовуйте /debug для діагностики фільтрів."
    )


async def send_tenders_safely(context: ContextTypes.DEFAULT_TYPE, tenders: List[str]) -> None:
    """Безпечно надсилає список тендерів."""
    sent_count = 0
    failed_count = 0
    
    for tender in tenders:
        try:
            await context.bot.send_message(
                chat_id=CHAT_ID,
                text=tender,
                parse_mode="Markdown"
            )
            sent_count += 1
            await asyncio.sleep(1)
            
        except RetryAfter as e:
            logger.warning(f"Rate limit: чекаємо {e.retry_after} секунд")
            await asyncio.sleep(e.retry_after)
            try:
                await context.bot.send_message(
                    chat_id=CHAT_ID,
                    text=tender,
                    parse_mode="Markdown"
                )
                sent_count += 1
            except Exception as retry_error:
                logger.error(f"Помилка при повторній спробі: {retry_error}")
                failed_count += 1
                
        except TelegramError as e:
            logger.warning(f"Помилка відправки тендера: {e}")
            try:
                clean_text = tender.replace('*', '').replace('_', '').replace('[', '').replace(']', '')
                await context.bot.send_message(
                    chat_id=CHAT_ID,
                    text=f"⚠️ {clean_text}"
                )
                sent_count += 1
            except Exception:
                failed_count += 1
                
        except Exception as e:
            logger.error(f"Несподівана помилка при відправці: {e}")
            failed_count += 1
    
    if failed_count > 0:
        logger.warning(f"Надіслано: {sent_count}, помилок: {failed_count}")
    else:
        logger.info(f"Успішно надіслано {sent_count} тендерів")


async def auto_check(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Функція для автоматичної перевірки нових тендерів."""
    try:
        logger.info("🔄 Виконую автоматичну перевірку тендерів...")
        
        results = api.search_tenders()
        
        if not results:
            logger.info("📭 Нових тендерів не знайдено")
            return
        
        logger.info(f"📬 Знайдено {len(results)} нових тендерів для відправки")
        
        # Обмежуємо кількість тендерів за одну автоперевірку
        max_auto_tenders = 10
        if len(results) > max_auto_tenders:
            logger.info(f"Обмежую до {max_auto_tenders} тендерів для автовідправки")
            results = results[:max_auto_tenders]
        
        await send_tenders_safely(context, results)
        
    except Exception as e:
        logger.error(f"Критична помилка автоперевірки: {e}")
        # Надсилаємо повідомлення про помилку адміністратору
        try:
            await context.bot.send_message(
                chat_id=CHAT_ID,
                text=f"🚨 Помилка автоперевірки: {str(e)[:200]}..."
            )
        except Exception:
            logger.error("Не вдалося надіслати повідомлення про помилку")


def signal_handler(signum, frame):
    """Обробник сигналів для graceful shutdown."""
    logger.info(f"Отримано сигнал {signum}. Завершую роботу...")
    if application:
        application.stop_running()


def main() -> None:
    """Головна функція запуску Telegram-бота."""
    global application
    
    try:
        # Налаштовуємо обробники сигналів
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
        
        # Створюємо додаток
        application = Application.builder().token(TELEGRAM_TOKEN).build()

        # Реєструємо команди
        application.add_handler(CommandHandler("start", start))
        application.add_handler(CommandHandler("help", help_command))
        application.add_handler(CommandHandler("tenders", tenders))
        application.add_handler(CommandHandler("stats", stats))
        application.add_handler(CommandHandler("status", status))
        application.add_handler(CommandHandler("debug", debug))
        application.add_handler(CommandHandler("filters", filters))
        application.add_handler(CommandHandler("test_api", test_api))
        application.add_handler(CommandHandler("reset_cache", reset_cache))

        # Запускаємо автоматичну перевірку
        application.job_queue.run_repeating(
            auto_check, 
            interval=CHECK_INTERVAL, 
            first=30  # Перша перевірка через 30 секунд після запуску
        )

        logger.info("🚀 Бот успішно запущено!")
        logger.info(f"📋 Інтервал автоперевірки: {CHECK_INTERVAL} секунд ({CHECK_INTERVAL // 60} хвилин)")
        logger.info(f"💬 Chat ID: {CHAT_ID}")
        logger.info("🔧 Доступні команди діагностики: /debug, /test_api, /reset_cache, /filters")
        
        # Запускаємо бота
        application.run_polling(
            allowed_updates=['message', 'callback_query'],
            drop_pending_updates=True
        )
        
    except KeyboardInterrupt:
        logger.info("Завершення роботи за сигналом користувача")
    except Exception as e:
        logger.error(f"Критична помилка запуску: {e}")
    finally:
        logger.info("👋 Бот завершив роботу")


if __name__ == "__main__":
    main()