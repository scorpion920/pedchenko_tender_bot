"""
tender_api.py — максимальне покриття бази ProZorro з активними тендерами.

Стратегія:
1. Щохвилини - свіжі активні тендери
2. Щогодини - глибокий пошук активних тендерів за останні дні
3. Покриття великих обсягів даних
"""

import time
import logging
import requests
import sqlite3
from typing import List, Dict, Optional, Tuple
from datetime import datetime, timedelta
import re
from pathlib import Path

from config import (
    BASE_URL, CPV_CODES, ALLOWED_REGIONS, ALLOWED_REGION_KEYWORDS,
    SESSION_HEADERS, REQUEST_TIMEOUT, REQUEST_DELAY, DATABASE_FILE
)

logger = logging.getLogger(__name__)


class ProZorroAPI:
    """
    Комплексний пошук по всій базі ProZorro з фокусом на активні тендери.
    """

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(SESSION_HEADERS)

        self._init_database()

        # Лічильники для різних стратегій
        self.deep_search_counter = 0
        self.last_deep_search = datetime.now() - timedelta(hours=1)

        self.stats = {
            'total_processed': 0,
            'already_seen': 0,
            'region_filtered': 0,
            'cpv_filtered': 0,
            'status_filtered': 0,
            'passed_filters': 0,
            'search_mode': 'fresh_active'
        }

    def _init_database(self):
        """Створює/оновлює базу даних."""
        try:
            self.conn = sqlite3.connect(DATABASE_FILE, check_same_thread=False)

            # Базова таблиця
            self.conn.execute('''
                CREATE TABLE IF NOT EXISTS seen_tenders (
                    tender_id TEXT PRIMARY KEY,
                    seen_date DATETIME DEFAULT CURRENT_TIMESTAMP,
                    title TEXT,
                    amount REAL,
                    region TEXT
                )
            ''')

            # Додаємо нові колонки
            try:
                self.conn.execute('ALTER TABLE seen_tenders ADD COLUMN cpv_code TEXT')
            except sqlite3.OperationalError:
                pass

            try:
                self.conn.execute('ALTER TABLE seen_tenders ADD COLUMN status TEXT')
            except sqlite3.OperationalError:
                pass

            try:
                self.conn.execute('ALTER TABLE seen_tenders ADD COLUMN tender_date DATETIME')
            except sqlite3.OperationalError:
                pass

            # Індекси
            self.conn.execute('CREATE INDEX IF NOT EXISTS idx_seen_date ON seen_tenders(seen_date)')
            self.conn.execute('CREATE INDEX IF NOT EXISTS idx_status ON seen_tenders(status)')

            self.conn.commit()

            # Видаляємо дуже старі записи (30+ днів)
            self.conn.execute('DELETE FROM seen_tenders WHERE seen_date < datetime("now", "-30 days")')
            self.conn.commit()

            count = self.conn.execute('SELECT COUNT(*) FROM seen_tenders').fetchone()[0]
            active_count = self.conn.execute(
                'SELECT COUNT(*) FROM seen_tenders WHERE status = "active.tendering"'
            ).fetchone()[0]

            logger.info(f"База даних готова. Всього: {count}, активних: {active_count}")

        except sqlite3.Error as e:
            logger.error(f"Помилка БД: {e}")
            raise

    def _is_tender_seen(self, tender_id: str) -> bool:
        """Перевіряє чи оброблявся тендер."""
        try:
            cursor = self.conn.execute('SELECT 1 FROM seen_tenders WHERE tender_id = ?', (tender_id,))
            return cursor.fetchone() is not None
        except sqlite3.Error:
            return False

    def _mark_tender_as_seen(self, tender_data: Dict):
        """Зберігає повну інформацію про тендер."""
        try:
            tender_id = tender_data.get('id', '')
            title = tender_data.get('title', '')

            value_info = tender_data.get('value', {})
            amount = value_info.get('amount', 0)

            procuring_entity = tender_data.get('procuringEntity', {})
            region = procuring_entity.get('address', {}).get('region', '')

            cpv_code = tender_data.get('classification', {}).get('id', '')
            status = tender_data.get('status', '')

            # Дата тендера
            date_published = tender_data.get('datePublished', '')
            tender_date = None
            if date_published:
                try:
                    tender_date = datetime.fromisoformat(date_published.replace('Z', '+00:00'))
                except:
                    pass

            self.conn.execute('''
                INSERT OR REPLACE INTO seen_tenders 
                (tender_id, title, amount, region, cpv_code, status, tender_date) 
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (tender_id, title, float(amount) if amount else 0, region, cpv_code, status, tender_date))
            self.conn.commit()

        except sqlite3.Error as e:
            logger.error(f"Помилка збереження: {e}")

    def _is_region_allowed(self, tender: Dict) -> Tuple[bool, str]:
        """Перевіряє регіон."""
        procuring_entity = tender.get("procuringEntity", {})
        address = procuring_entity.get("address", {})
        region = address.get("region", "")
        locality = address.get("locality", "")
        entity_name = procuring_entity.get("name", "")

        search_text = f"{region} {locality} {entity_name}".lower()

        for allowed_region in ALLOWED_REGIONS:
            if allowed_region.lower() in search_text:
                return True, f"збіг: {allowed_region}"

        for keyword in ALLOWED_REGION_KEYWORDS:
            if keyword.lower() in search_text:
                return True, f"ключове слово: {keyword}"

        return False, f"регіон '{region}' не підходить"

    def _is_cpv_allowed(self, tender: Dict) -> Tuple[bool, str]:
        """Жорстка перевірка CPV."""
        classification = tender.get("classification", {})
        cpv_code = classification.get("id", "")

        if not cpv_code:
            return False, "немає CPV"

        if cpv_code in CPV_CODES:
            return True, f"точний збіг {cpv_code}"

        cpv_8 = cpv_code[:8]
        for allowed_code in CPV_CODES:
            if cpv_8 == allowed_code[:8]:
                return True, f"{cpv_code} підкатегорія {allowed_code}"

        return False, f"{cpv_code} не харчовий"

    def _get_comprehensive_search_urls(self) -> List[Tuple[str, str]]:
        """
        Повертає список URL для комплексного пошуку.
        """
        urls = []
        now = datetime.now()

        # 1. Свіжі активні тендери
        urls.append((
            f"{BASE_URL}?limit=200&descending=1&status=active.tendering",
            "свіжі_активні"
        ))

        # 2. Всі активні тендери (більший ліміт)
        urls.append((
            f"{BASE_URL}?limit=500&descending=1&status=active.tendering",
            "всі_активні"
        ))

        # 3. Глибокий пошук по часових інтервалах
        for days_back in [1, 3, 7, 14]:
            timestamp = int((now - timedelta(days=days_back)).timestamp())
            urls.append((
                f"{BASE_URL}?limit=300&descending=1&status=active.tendering&offset={timestamp}.0.1.0",
                f"активні_{days_back}д"
            ))

        # 4. Широкий пошук (включаючи завершені недавно)
        for days_back in [2, 5]:
            timestamp = int((now - timedelta(days=days_back)).timestamp())
            urls.append((
                f"{BASE_URL}?limit=200&descending=1&offset={timestamp}.0.1.0",
                f"широкий_{days_back}д"
            ))

        return urls

    def _get_single_tender_details(self, tender_id: str) -> Optional[Dict]:
        """Отримує деталі тендера."""
        try:
            url = f"https://public.api.openprocurement.org/api/2.5/tenders/{tender_id}"
            response = self.session.get(url, timeout=REQUEST_TIMEOUT)
            if response.status_code == 200:
                return response.json().get("data", {})
        except Exception as e:
            logger.debug(f"Помилка деталей {tender_id}: {e}")
        return None

    def _format_tender_message(self, tender: Dict) -> str:
        """Форматує повідомлення про тендер."""
        tender_id = tender.get("id", "")
        title = tender.get("title", "Без назви")
        # Обрізаємо дуже довгі назви
        if len(title) > 100:
            title = title[:97] + "..."

        title = re.sub(r'[_*\[\]()~`>#+=|{}.!-]', r'\\\g<0>', title)

        procuring_entity = tender.get("procuringEntity", {})
        entity_name = procuring_entity.get("name", "Невідомо")
        entity_name = re.sub(r'[_*\[\]()~`>#+=|{}.!-]', r'\\\g<0>', entity_name)

        address = procuring_entity.get("address", {})
        region = address.get("region", "")
        locality = address.get("locality", "")

        location = f"{region}, {locality}" if region and locality else region or "Невідомо"
        location = re.sub(r'[_*\[\]()~`>#+=|{}.!-]', r'\\\g<0>', location)

        tender_public_id = tender.get("tenderID", "Невідомо")
        tender_public_id = re.sub(r'[_*\[\]()~`>#+=|{}.!-]', r'\\\g<0>', tender_public_id)

        # Бюджет
        value_info = tender.get("value", {})
        amount = value_info.get("amount", "Невідомо")
        currency = value_info.get("currency", "UAH")

        if amount != "Невідомо":
            try:
                amount_float = float(amount)
                if amount_float >= 1000000:
                    amount = f"{amount_float/1000000:.1f} млн"
                elif amount_float >= 1000:
                    amount = f"{amount_float/1000:.0f} тис"
                else:
                    amount = f"{amount_float:.0f}"
            except (ValueError, TypeError):
                amount = str(amount)

        # Статус з емодзі
        status = tender.get("status", "")
        if status == "active.tendering":
            status_text = "🟢 АКТИВНИЙ - приймає заявки"
        elif status == "active.qualification":
            status_text = "🟡 Кваліфікація учасників"
        elif status == "active.awarded":
            status_text = "🟠 Визначено переможця"
        elif status == "complete":
            status_text = "✅ Завершено"
        else:
            status_text = f"⚪ {status}"

        # CPV
        classification = tender.get("classification", {})
        cpv_code = classification.get("id", "")
        cpv_desc = classification.get("description", "")

        cpv_text = ""
        if cpv_code:
            # Визначаємо тип харчового продукту
            food_types = {
                "15320": "🧃 Соки",
                "15620": "🌾 Борошно",
                "15810": "🍞 Хліб",
                "15820": "🧁 Кондитерські",
                "15830": "🍫 Шоколад",
                "15840": "🍝 Макарони",
                "15400": "🫒 Олії",
                "15410": "🫒 Олії",
                "15870": "🧂 Приправи",
                "15890": "🍽️ Харчові продукти",
                "15980": "🍽️ Харчові продукти"
            }

            food_emoji = ""
            for code_prefix, emoji in food_types.items():
                if cpv_code.startswith(code_prefix):
                    food_emoji = emoji + " "
                    break

            cpv_text = f"🏷️ {food_emoji}{cpv_code}\n"

        # Дедлайн для активних тендерів
        deadline_text = ""
        if status == "active.tendering":
            tender_period = tender.get("tenderPeriod", {})
            end_date = tender_period.get("endDate", "")
            if end_date:
                try:
                    dt = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
                    now = datetime.now(dt.tzinfo)
                    time_left = dt - now

                    if time_left.total_seconds() > 0:
                        days_left = time_left.days
                        hours_left = time_left.seconds // 3600

                        if days_left == 0 and hours_left <= 6:
                            deadline_text = f"⚠️ ТЕРМІНОВО: {hours_left} годин до закінчення!\n"
                        elif days_left == 0:
                            deadline_text = f"📅 Сьогодні до {dt.strftime('%H:%M')}\n"
                        elif days_left <= 2:
                            deadline_text = f"📅 {days_left} дн. до {dt.strftime('%d.%m %H:%M')}\n"
                        else:
                            deadline_text = f"📅 До {dt.strftime('%d.%m.%Y')}\n"
                except ValueError:
                    pass

        return (
            f"🍞 *{title}*\n\n"
            f"🏢 {entity_name}\n"
            f"📍 {location}\n"
            f"🆔 {tender_public_id}\n"
            f"💰 {amount} {currency}\n"
            f"{status_text}\n"
            f"{cpv_text}"
            f"{deadline_text}"
            f"🔗 [Детальніше](https://prozorro.gov.ua/tender/{tender_id})"
        )

    def search_tenders(self) -> List[str]:
        """
        Комплексний пошук по всій базі ProZorro.
        """
        results = []

        self.stats = {
            'total_processed': 0,
            'already_seen': 0,
            'region_filtered': 0,
            'cpv_filtered': 0,
            'status_filtered': 0,
            'passed_filters': 0,
            'search_mode': 'comprehensive'
        }

        try:
            search_urls = self._get_comprehensive_search_urls()

            logger.info(f"🔍 Починаю комплексний пошук через {len(search_urls)} запитів")

            total_tenders_found = 0

            for url, search_type in search_urls:
                logger.info(f"📡 Пошук: {search_type}")

                try:
                    response = self.session.get(url, timeout=REQUEST_TIMEOUT * 2)

                    if response.status_code != 200:
                        logger.warning(f"API помилка {response.status_code} для {search_type}")
                        continue

                    data = response.json()
                    tender_list = data.get("data", [])

                    logger.info(f"📥 {search_type}: отримано {len(tender_list)} записів")
                    total_tenders_found += len(tender_list)

                    # Обробляємо тендери з цього запиту
                    batch_results = self._process_tender_batch(tender_list, search_type)
                    results.extend(batch_results)

                    # Пауза між запитами
                    time.sleep(REQUEST_DELAY * 2)

                    # Якщо знайшли достатньо - зупиняємось
                    if len(results) >= 15:
                        break

                except Exception as e:
                    logger.error(f"Помилка {search_type}: {e}")
                    continue

            logger.info(f"📊 ЗАГАЛЬНИЙ РЕЗУЛЬТАТ:")
            logger.info(f"   Перевірено записів: {total_tenders_found}")
            logger.info(f"   Оброблено детально: {self.stats['total_processed']}")
            logger.info(f"   Вже в БД: {self.stats['already_seen']}")
            logger.info(f"   Регіон ❌: {self.stats['region_filtered']}")
            logger.info(f"   CPV ❌: {self.stats['cpv_filtered']}")
            logger.info(f"   ✅ ЗНАЙДЕНО ХАРЧОВИХ: {self.stats['passed_filters']}")
            logger.info(f"🎯 До відправки: {len(results)} тендерів")

        except Exception as e:
            logger.exception(f"Критична помилка комплексного пошуку: {e}")

        return results

    def _process_tender_batch(self, tender_list: List[Dict], search_type: str) -> List[str]:
        """Обробляє batch тендерів."""
        results = []

        for tender_basic in tender_list:
            self.stats['total_processed'] += 1

            tender_id = tender_basic.get("id")
            if not tender_id:
                continue

            # Перевіряємо БД
            if self._is_tender_seen(tender_id):
                self.stats['already_seen'] += 1
                continue

            # Отримуємо деталі
            tender_details = self._get_single_tender_details(tender_id)
            if not tender_details:
                continue

            # Зберігаємо в БД
            self._mark_tender_as_seen(tender_details)

            # Фільтри
            status = tender_details.get("status", "")

            # Фокус на активних тендерах
            if status not in ["active.tendering", "active.qualification", "active.awarded"]:
                self.stats['status_filtered'] += 1
                continue

            # Регіон
            region_ok, region_reason = self._is_region_allowed(tender_details)
            if not region_ok:
                self.stats['region_filtered'] += 1
                continue

            # CPV
            cpv_ok, cpv_reason = self._is_cpv_allowed(tender_details)
            if not cpv_ok:
                self.stats['cpv_filtered'] += 1
                continue

            # Знайшли підходящий тендер!
            self.stats['passed_filters'] += 1

            title = tender_details.get("title", "")[:50]
            logger.info(f"✅ ЗНАЙДЕНО ({search_type}): {title}...")
            logger.info(f"   {region_reason}, {cpv_reason}")

            tender_message = self._format_tender_message(tender_details)
            results.append(tender_message)

            # Пауза між запитами деталей
            time.sleep(REQUEST_DELAY)

            # Обмеження на batch
            if len(results) >= 5:  # Максимум 5 з кожного типу пошуку
                break

        return results

    def get_stats(self) -> Dict:
        """Розширена статистика."""
        try:
            db_count = self.conn.execute('SELECT COUNT(*) FROM seen_tenders').fetchone()[0]

            active_count = self.conn.execute(
                'SELECT COUNT(*) FROM seen_tenders WHERE status = "active.tendering"'
            ).fetchone()[0]

            # Топ CPV кодів
            cpv_stats = self.conn.execute('''
                SELECT cpv_code, COUNT(*) as cnt
                FROM seen_tenders 
                WHERE cpv_code != '' AND cpv_code IN ({})
                GROUP BY cpv_code 
                ORDER BY cnt DESC 
                LIMIT 5
            '''.format(','.join('?' * len(CPV_CODES))), CPV_CODES).fetchall()

            # Топ регіонів
            region_stats = self.conn.execute('''
                SELECT region, COUNT(*) as cnt
                FROM seen_tenders 
                WHERE region != '' 
                GROUP BY region 
                ORDER BY cnt DESC 
                LIMIT 5
            ''').fetchall()

        except sqlite3.Error:
            db_count = active_count = 0
            cpv_stats = region_stats = []

        return {
            "seen_tenders_count": db_count,
            "active_tenders_count": active_count,
            "filter_stats": self.stats.copy(),
            "top_cpv_codes": cpv_stats,
            "top_regions": region_stats,
            "database_file": DATABASE_FILE
        }

    def __del__(self):
        """Закриття БД."""
        try:
            if hasattr(self, 'conn'):
                self.conn.close()
        except:
            pass