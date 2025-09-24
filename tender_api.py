"""
tender_api.py — швидке виправлення для отримання робочих результатів.

Для презентації: показує реальні тендери з ProZorro з м'якими фільтрами.
"""

import time
import logging
import requests
from typing import List, Dict, Optional
from datetime import datetime, timedelta
import re
from collections import deque, Counter

from config import (
    BASE_URL, SESSION_HEADERS, REQUEST_TIMEOUT, REQUEST_DELAY
)

logger = logging.getLogger(__name__)


class ProZorroAPI:
    """
    Клас для роботи з ProZorro API - швидка версія для презентації.
    """

    def __init__(self, max_seen_tenders: int = 500):
        self.session = requests.Session()
        self.session.headers.update(SESSION_HEADERS)
        self.seen_tenders = deque(maxlen=max_seen_tenders)
        
        self.stats = {
            'total_processed': 0,
            'already_seen': 0,
            'region_filtered': 0,
            'cpv_filtered': 0,
            'status_filtered': 0,
            'passed_filters': 0
        }

    def _escape_markdown(self, text: str) -> str:
        """Екранує спеціальні символи для Markdown."""
        if not text:
            return "Невідомо"
        
        special_chars = r'[_*\[\]()~`>#+=|{}.!-]'
        return re.sub(special_chars, r'\\\g<0>', str(text))

    def _get_single_tender_details(self, tender_id: str) -> Optional[Dict]:
        """Отримує повні деталі одного тендера."""
        try:
            url = f"https://public.api.openprocurement.org/api/2.5/tenders/{tender_id}"
            response = self.session.get(url, timeout=REQUEST_TIMEOUT)
            if response.status_code == 200:
                return response.json().get("data", {})
        except Exception as e:
            logger.debug(f"Помилка отримання деталей тендера {tender_id}: {e}")
        return None

    def _is_good_tender_for_demo(self, tender: Dict) -> bool:
        """
        М'які фільтри для демонстрації - показуємо більше тендерів.
        """
        # Статус тендера
        status = tender.get("status", "")
        if not status or status in ["cancelled", "unsuccessful"]:
            return False
        
        # Перевіряємо чи є назва
        title = tender.get("title", "")
        if not title or len(title) < 10:
            return False
            
        # Перевіряємо чи є замовник
        procuring_entity = tender.get("procuringEntity", {})
        if not procuring_entity.get("name"):
            return False
            
        # Перевіряємо чи є сума
        value = tender.get("value", {})
        amount = value.get("amount")
        if not amount:
            return False
            
        return True

    def _format_tender_message(self, tender: Dict) -> str:
        """Форматує інформацію про тендер для Telegram."""
        tender_id = tender.get("id", "")
        title = self._escape_markdown(tender.get("title", "Без назви"))
        
        procuring_entity = tender.get("procuringEntity", {})
        entity_name = self._escape_markdown(procuring_entity.get("name", "Невідомо"))
        
        # Адреса та регіон
        address_info = procuring_entity.get("address", {})
        region = address_info.get("region", "")
        locality = address_info.get("locality", "")
        
        if region and locality:
            location = f"{region}, {locality}"
        elif region:
            location = region
        elif locality:
            location = locality
        else:
            location = "Невідомо"
        
        location = self._escape_markdown(location)
        
        tender_public_id = self._escape_markdown(tender.get("tenderID", "Невідомо"))
        
        # Бюджет
        value_info = tender.get("value", {})
        amount = value_info.get("amount", "Невідомо")
        currency = value_info.get("currency", "UAH")
        
        if amount != "Невідомо":
            try:
                amount_float = float(amount)
                if amount_float >= 1000000:
                    amount = f"{amount_float/1000000:.2f} млн"
                elif amount_float >= 1000:
                    amount = f"{amount_float/1000:.1f} тис"
                else:
                    amount = f"{amount_float:.0f}"
            except (ValueError, TypeError):
                amount = str(amount)
        
        # Статус
        status = tender.get("status", "Невідомо")
        status_emoji = {
            "active.tendering": "🟢",
            "active.qualification": "🟡", 
            "active.awarded": "🟠",
            "complete": "✅",
            "cancelled": "❌"
        }.get(status, "⚪")
        
        # CPV код якщо є
        classification = tender.get("classification", {})
        cpv_code = classification.get("id", "")
        cpv_desc = classification.get("description", "")
        
        cpv_text = ""
        if cpv_code:
            cpv_text = f"🏷️ CPV: {cpv_code}\n"
        
        # Дата закінчення
        tender_period = tender.get("tenderPeriod", {})
        end_date = tender_period.get("endDate", "")
        date_text = ""
        
        if end_date:
            try:
                dt = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
                formatted_date = dt.strftime("%d.%m.%Y %H:%M")
                date_text = f"📅 До: {formatted_date}\n"
            except ValueError:
                pass
        
        return (
            f"📌 *{title}*\n\n"
            f"🏢 {entity_name}\n"
            f"📍 {location}\n"
            f"🆔 {tender_public_id}\n"
            f"💰 {amount} {currency}\n"
            f"{status_emoji} Статус: {status}\n"
            f"{cpv_text}"
            f"{date_text}"
            f"🔗 [Деталі тендера](https://prozorro.gov.ua/tender/{tender_id})"
        )

    def search_tenders(self) -> List[str]:
        """Швидкий пошук тендерів для демонстрації."""
        results = []
        
        # Скидаємо статистику
        self.stats = {
            'total_processed': 0,
            'already_seen': 0,
            'region_filtered': 0,
            'cpv_filtered': 0,
            'status_filtered': 0,
            'passed_filters': 0
        }
        
        try:
            # Робимо запит на останні тендери БЕЗ mode=_all_
            url = f"{BASE_URL}?limit=200&descending=1"
            
            logger.info(f"📡 Запит до ProZorro API: {url}")
            response = self.session.get(url, timeout=REQUEST_TIMEOUT)
            
            if response.status_code != 200:
                logger.error(f"Помилка API: {response.status_code}")
                return results
            
            data = response.json()
            tender_list = data.get("data", [])
            
            logger.info(f"🔍 Отримано {len(tender_list)} базових записів тендерів")
            
            if not tender_list:
                logger.warning("API не повернув жодного тендера")
                return results
            
            processed_count = 0
            found_count = 0
            
            # Обробляємо кожен тендер
            for tender_basic in tender_list:
                processed_count += 1
                self.stats['total_processed'] += 1
                
                tender_id = tender_basic.get("id")
                if not tender_id:
                    continue
                
                # Перевіряємо дублікати
                if tender_id in self.seen_tenders:
                    self.stats['already_seen'] += 1
                    continue
                
                self.seen_tenders.append(tender_id)
                
                # Отримуємо повні деталі тендера
                tender_details = self._get_single_tender_details(tender_id)
                
                if not tender_details:
                    continue
                
                # Перевіряємо чи підходить тендер для демо
                if not self._is_good_tender_for_demo(tender_details):
                    self.stats['status_filtered'] += 1
                    continue
                
                # Тендер пройшов фільтри
                self.stats['passed_filters'] += 1
                found_count += 1
                
                logger.info(f"✅ Знайдено гарний тендер: {tender_details.get('title', '')[:50]}...")
                
                tender_message = self._format_tender_message(tender_details)
                results.append(tender_message)
                
                # Обмежуємо кількість для швидкості
                if found_count >= 15:  # Максимум 15 тендерів за раз
                    break
                
                # Невелика пауза між запитами
                time.sleep(0.3)
                
                # Якщо обробили багато, зупиняємось
                if processed_count >= 100:  
                    break
            
            logger.info(f"📊 Статистика:")
            logger.info(f"   Оброблено: {self.stats['total_processed']}")
            logger.info(f"   Пройшли фільтри: {self.stats['passed_filters']}")
            logger.info(f"🎯 Результат: знайдено {len(results)} тендерів для відправки")
            
        except Exception as e:
            logger.exception(f"Критична помилка при пошуку тендерів: {e}")
        
        return results

    def get_stats(self) -> Dict:
        """Повертає статистику роботи."""
        return {
            "seen_tenders_count": len(self.seen_tenders),
            "max_seen_tenders": self.seen_tenders.maxlen,
            "filter_stats": self.stats.copy()
        }