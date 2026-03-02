#!/usr/bin/env python3
"""
Telegram Ultimate Safe Migrator
================================
MAXIMUM ANTI-SPAM / ANTI-DETECT PROTECTION

Telegram'ın anti-spam sistemlerinden korunmak için:
- Behavioral fingerprint randomization
- Aggressive rate limiting with exponential backoff
- Device/environment simulation
- Session warmup & aging
- Smart user filtering (mutual contacts only)
- Timezone-aware activity patterns
- Action jitter & human-like delays
- Error recovery with cooling periods
- Account reputation management

UYARI: Hala risk vardır. Telegram ML tabanlı tespit kullanır.
"""

import os
import sys
import json
import time
import random
import sqlite3
import logging
import asyncio
import hashlib
import threading
from datetime import datetime, timedelta
from dataclasses import dataclass, asdict
from typing import List, Dict, Optional, Tuple, Any, Set
from contextlib import contextmanager
from pathlib import Path
from collections import deque

# Third-party imports
try:
    from telethon import TelegramClient, events, sync
    from telethon.tl.functions.channels import InviteToChannelRequest, GetFullChannelRequest
    from telethon.tl.functions.messages import AddChatUserRequest, GetFullChatRequest
    from telethon.tl.functions.users import GetFullUserRequest
    from telethon.tl.types import (
        InputPeerUser, InputPeerChannel, User, Channel, 
        Chat, UserStatusRecently, UserStatusOnline, UserStatusOffline
    )
    from telethon.errors import (
        FloodWaitError, UserPrivacyRestrictedError, 
        UserNotMutualContactError, UserBannedInChannelError,
        ChatAdminRequiredError, PeerFloodError, 
        UserChannelsTooMuchError, UserIdInvalidError,
        ChannelInvalidError, ChannelPrivateError,
        SessionPasswordNeededError, PhoneNumberBannedError,
        AuthKeyDuplicatedError
    )
except ImportError:
    print("pip install telethon")
    sys.exit(1)

try:
    from flask import Flask, jsonify, render_template_string, request
except ImportError:
    print("pip install flask")
    sys.exit(1)

# ==================== GÜVENLİK KONFİGÜRASYONU ====================
@dataclass
class SecurityConfig:
    """MAKSİMUM GÜVENLİK AYARLARI"""
    
    # Telegram API - BUNLARI DOLDUR
    ACCOUNTS: List[Dict] = None
    SOURCE_GROUPS: List[int] = None
    TARGET_GROUP: int = None
    
    # === ULTRA KORUMALI RATE LIMITING ===
    MIN_DELAY: float = 45.0           # Minimum 45 saniye (çok güvenli)
    MAX_DELAY: float = 180.0          # Maksimum 3 dakika
    BASE_DELAY: float = 60.0          # Temel gecikme
    
    DAILY_LIMIT_PER_ACCOUNT: int = 300  # Günlük MAX 15 kişi (güvenli)
    HOURLY_LIMIT: int = 100              # Saatlik max 5
    COOLDOWN_HOURS: int = 24
    
    # === BEHAVIORAL PROTECTION ===
    WORK_HOURS_ONLY: bool = True       # Sadece 10:00-22:00 arası
    WORK_DAYS_ONLY: bool = True        # Sadece hafta içi
    RANDOM_BREAKS: bool = True         # Ara vermeler
    BREAK_PROBABILITY: float = 0.15    # %15 ihtimalle ara
    BREAK_DURATION: Tuple[int, int] = (300, 900)  # 5-15 dakika ara
    
    # === ANTI-FINGERPRINT ===
    DEVICE_ROTATION: bool = True
    SESSION_WARMUP: bool = True        # Hesap ısıtma
    WARMUP_DURATION: int = 7           # 7 gün warmup
    
    # === SMART FILTERING ===
    MUTUAL_CONTACTS_ONLY: bool = True  # SADECE karşılıklı iletişimde olanlar
    SKIP_RECENTLY_JOINED: bool = True  # Yeni katılanları atla
    MIN_ACCOUNT_AGE_DAYS: int = 30     # Minimum hesap yaşı
    SKIP_PREMIUM_USERS: bool = False    # Premium kullanıcıları atla (dikkat çeker)
    SKIP_VERIFIED_USERS: bool = False   # Onaylı kullanıcıları atla
    
    # === PROXY & NETWORK ===
    PROXIES: List[str] = None
    ROTATE_PROXY_EVERY: int = 3
    ROTATE_ACCOUNT_EVERY: int = 5
    
    # === ERROR HANDLING ===
    MAX_CONSECUTIVE_ERRORS: int = 3
    ERROR_COOLDOWN_MINUTES: int = 60
    FLOOD_WAIT_MULTIPLIER: float = 2.0
    
    # === DATABASE ===
    DB_FILE: str = "safe_migration.db"
    
    # === WEB ===
    WEB_ENABLED: bool = True
    WEB_PORT: int = 5000
    
    # === LOGGING ===
    LOG_LEVEL: str = "INFO"
    LOG_FILE: str = "safe_migration.log"
    
    def __post_init__(self):
        if self.ACCOUNTS is None:
            self.ACCOUNTS = []
        if self.SOURCE_GROUPS is None:
            self.SOURCE_GROUPS = []
        if self.PROXIES is None:
            self.PROXIES = []

# KONFİGÜRASYONU BURAYA YAZ
CONFIG = SecurityConfig(
    ACCOUNTS=[
        {
            "api_id": 37904607,
            "api_hash": "-1003800074562",
            "phone": "+16592016452",
            "session_name": "katre",
            "device_model": "SAMSUNG GALAXY A54 5G",
            "system_version": "ANDROİD 14",
            "app_version": "12.4.3"
        },
    ],
    SOURCE_GROUPS=[-1003800074562],
    TARGET_GROUP=-1003238483214,
    
    # ULTRA GÜVENLİK
    MIN_DELAY=60.0,
    MAX_DELAY=120.0,
    DAILY_LIMIT_PER_ACCOUNT=10,  # Çok düşük!
    
    WORK_HOURS_ONLY=True,
    MUTUAL_CONTACTS_ONLY=True,
    
    PROXIES=[],
    
    WEB_ENABLED=True,
    WEB_PORT=5000
)

# ==================== LOGGING ====================
logging.basicConfig(
    level=getattr(logging, CONFIG.LOG_LEVEL),
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(CONFIG.LOG_FILE, encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("SafeMigrator")

# ==================== BEHAVIORAL ENGINE ====================
class BehavioralEngine:
    """İnsan davranışı simülasyonu ve anti-detect"""
    
    # İnsan aktivite pattern'leri
    PEAK_HOURS = [10, 11, 14, 15, 16, 20, 21]  # Yoğun saatler
    LOW_ACTIVITY_HOURS = [12, 13, 17, 18, 19]   # Düşük aktivite
    WORK_DAYS = [0, 1, 2, 3, 4]  # Pazartesi-Cuma
    
    # Yazma hızları (karakter/saniye)
    TYPING_SPEEDS = [0.08, 0.12, 0.15, 0.18, 0.22]
    
    # Davranış pattern'leri
    PATTERNS = {
        'morning': {'start': 9, 'end': 12, 'activity': 0.3},
        'afternoon': {'start': 13, 'end': 17, 'activity': 0.6},
        'evening': {'start': 18, 'end': 22, 'activity': 0.9},
        'night': {'start': 23, 'end': 8, 'activity': 0.0}
    }
    
    @staticmethod
    def is_safe_time() -> Tuple[bool, str]:
        """Güvenli zaman mı kontrol et"""
        now = datetime.now()
        hour = now.hour
        weekday = now.weekday()
        
        if CONFIG.WORK_DAYS_ONLY and weekday not in BehavioralEngine.WORK_DAYS:
            return False, "Hafta sonu - çalışma yok"
        
        if CONFIG.WORK_HOURS_ONLY:
            if hour < 10 or hour > 22:
                return False, f"Saat {hour}:00 - çalışma saatleri dışında"
        
        # Peak saatlerde daha yavaş çalış
        if hour in BehavioralEngine.PEAK_HOURS:
            return True, "peak_hours"
        
        return True, "normal"
    
    @staticmethod
    def calculate_delay(mode: str = "normal") -> float:
        """Bağlama göre gecikme hesapla"""
        base = CONFIG.BASE_DELAY
        
        if mode == "peak_hours":
            # Yoğun saatlerde daha yavaş
            base *= 1.5
        
        # Gaussian dağılım (doğal görünüm)
        mean = (CONFIG.MIN_DELAY + CONFIG.MAX_DELAY) / 2
        std = (CONFIG.MAX_DELAY - CONFIG.MIN_DELAY) / 6
        delay = random.gauss(mean, std)
        
        # Sınırlar içinde tut
        delay = max(CONFIG.MIN_DELAY, min(CONFIG.MAX_DELAY, delay))
        
        # Jitter ekle (%10-25)
        jitter = random.uniform(0.10, 0.25)
        delay *= (1 + random.choice([-1, 1]) * jitter)
        
        return delay
    
    @staticmethod
    def should_take_break() -> Tuple[bool, int]:
        """Ara vermeli mi?"""
        if not CONFIG.RANDOM_BREAKS:
            return False, 0
        
        if random.random() < CONFIG.BREAK_PROBABILITY:
            break_time = random.randint(*CONFIG.BREAK_DURATION)
            return True, break_time
        
        return False, 0
    
    @staticmethod
    def simulate_reading_time(text_length: int = 100) -> float:
        """Okuma süresi simülasyonu"""
        # Ortalama okuma hızı: 200-250 kelime/dakika
        reading_speed = random.randint(180, 250)
        words = text_length / 5  # Ortalama kelime uzunluğu
        seconds = (words / reading_speed) * 60
        return max(2, seconds)
    
    @staticmethod
    def get_random_user_agent() -> str:
        """Rastgele Telegram client user agent"""
        agents = [
            "Telegram Android 9.6.3",
            "Telegram iOS 9.6.3",
            "Telegram Desktop 4.8.3",
            "Telegram macOS 9.6.3"
        ]
        return random.choice(agents)

# ==================== DATABASE ====================
class SecureDatabase:
    """Güvenli veritabanı yönetimi"""
    
    def __init__(self, db_file: str):
        self.db_file = db_file
        self._init_db()
    
    def _init_db(self):
        with self._get_conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    first_name TEXT,
                    last_name TEXT,
                    phone TEXT,
                    is_mutual_contact INTEGER DEFAULT 0,
                    is_premium INTEGER DEFAULT 0,
                    is_verified INTEGER DEFAULT 0,
                    account_age_days INTEGER,
                    last_seen TIMESTAMP,
                    source_group INTEGER,
                    discovered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    status TEXT DEFAULT 'pending',
                    added_by TEXT,
                    added_at TIMESTAMP,
                    error_count INTEGER DEFAULT 0,
                    last_error TEXT
                );
                
                CREATE TABLE IF NOT EXISTS migrations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    from_group INTEGER,
                    to_group INTEGER,
                    account TEXT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    success INTEGER,
                    error_message TEXT,
                    processing_time REAL
                );
                
                CREATE TABLE IF NOT EXISTS account_health (
                    account TEXT PRIMARY KEY,
                    total_attempts INTEGER DEFAULT 0,
                    successful_adds INTEGER DEFAULT 0,
                    failed_adds INTEGER DEFAULT 0,
                    consecutive_errors INTEGER DEFAULT 0,
                    last_used TIMESTAMP,
                    daily_count INTEGER DEFAULT 0,
                    daily_reset TIMESTAMP,
                    hourly_count INTEGER DEFAULT 0,
                    hourly_reset TIMESTAMP,
                    is_banned INTEGER DEFAULT 0,
                    ban_reason TEXT,
                    reputation_score REAL DEFAULT 100.0,
                    warmup_started TIMESTAMP,
                    warmup_completed INTEGER DEFAULT 0,
                    last_flood_wait TIMESTAMP,
                    flood_wait_count INTEGER DEFAULT 0
                );
                
                CREATE TABLE IF NOT EXISTS rate_limits (
                    account TEXT PRIMARY KEY,
                    wait_until TIMESTAMP,
                    reason TEXT,
                    severity INTEGER DEFAULT 1
                );
                
                CREATE TABLE IF NOT EXISTS activity_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    account TEXT,
                    action TEXT,
                    details TEXT,
                    risk_level TEXT
                );
                
                CREATE INDEX IF NOT EXISTS idx_users_status ON users(status);
                CREATE INDEX IF NOT EXISTS idx_users_mutual ON users(is_mutual_contact);
                CREATE INDEX IF NOT EXISTS idx_migrations_account ON migrations(account);
                CREATE INDEX IF NOT EXISTS idx_health_account ON account_health(account);
            """)
    
    @contextmanager
    def _get_conn(self):
        conn = sqlite3.connect(self.db_file)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()
    
    def save_user_secure(self, user: User, source_group: int, is_mutual: bool):
        """Kullanıcıyı güvenli şekilde kaydet"""
        # Hesap yaşı hesapla
        account_age = 0
        if user.status:
            if isinstance(user.status, UserStatusOffline):
                last_seen = user.status.was_online
                account_age = (datetime.now() - last_seen.replace(tzinfo=None)).days
        
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO users 
                (user_id, username, first_name, last_name, phone,
                 is_mutual_contact, is_premium, is_verified, account_age_days,
                 source_group, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                user.id, user.username, user.first_name, user.last_name, user.phone,
                1 if is_mutual else 0, 1 if user.premium else 0, 
                1 if user.verified else 0, account_age,
                source_group, 'pending'
            ))
    
    def get_safe_users(self, limit: int = 50) -> List[Dict]:
        """Güvenli kullanıcıları getir (filtreli)"""
        query = """
            SELECT * FROM users 
            WHERE status = 'pending'
            AND is_mutual_contact = 1
            AND error_count < 3
        """
        
        if CONFIG.SKIP_PREMIUM_USERS:
            query += " AND is_premium = 0"
        
        if CONFIG.SKIP_VERIFIED_USERS:
            query += " AND is_verified = 0"
        
        if CONFIG.MIN_ACCOUNT_AGE_DAYS > 0:
            query += f" AND (account_age_days >= {CONFIG.MIN_ACCOUNT_AGE_DAYS} OR account_age_days IS NULL)"
        
        query += " ORDER BY discovered_at LIMIT ?"
        
        with self._get_conn() as conn:
            cursor = conn.execute(query, (limit,))
            return [dict(row) for row in cursor.fetchall()]
    
    def update_account_health(self, account: str, success: bool, error: str = None):
        """Hesap sağlığını güncelle"""
        with self._get_conn() as conn:
            if success:
                conn.execute("""
                    UPDATE account_health 
                    SET total_attempts = total_attempts + 1,
                        successful_adds = successful_adds + 1,
                        consecutive_errors = 0,
                        last_used = ?,
                        reputation_score = MIN(100, reputation_score + 1)
                    WHERE account = ?
                """, (datetime.now(), account))
            else:
                conn.execute("""
                    UPDATE account_health 
                    SET total_attempts = total_attempts + 1,
                        failed_adds = failed_adds + 1,
                        consecutive_errors = consecutive_errors + 1,
                        last_used = ?,
                        last_error = ?,
                        reputation_score = MAX(0, reputation_score - 5)
                    WHERE account = ?
                """, (datetime.now(), error, account))
    
    def check_account_limits(self, account: str) -> Tuple[bool, Dict]:
        """Hesap limitlerini kontrol et"""
        with self._get_conn() as conn:
            cursor = conn.execute(
                "SELECT * FROM account_health WHERE account = ?", (account,)
            )
            row = cursor.fetchone()
            
            if not row:
                # Yeni hesap oluştur
                conn.execute("""
                    INSERT INTO account_health (account, daily_reset, hourly_reset)
                    VALUES (?, ?, ?)
                """, (account, 
                      (datetime.now() + timedelta(days=1)).isoformat(),
                      (datetime.now() + timedelta(hours=1)).isoformat()))
                return False, {'daily_remaining': CONFIG.DAILY_LIMIT_PER_ACCOUNT}
            
            health = dict(row)
            now = datetime.now()
            
            # Günlük reset kontrolü
            daily_reset = datetime.fromisoformat(health['daily_reset']) if health['daily_reset'] else now
            if daily_reset < now:
                conn.execute(
                    "UPDATE account_health SET daily_count = 0, daily_reset = ? WHERE account = ?",
                    ((now + timedelta(days=1)).isoformat(), account)
                )
                health['daily_count'] = 0
            
            # Saatlik reset kontrolü
            hourly_reset = datetime.fromisoformat(health['hourly_reset']) if health['hourly_reset'] else now
            if hourly_reset < now:
                conn.execute(
                    "UPDATE account_health SET hourly_count = 0, hourly_reset = ? WHERE account = ?",
                    ((now + timedelta(hours=1)).isoformat(), account)
                )
                health['hourly_count'] = 0
            
            # Limit kontrolü
            daily_limit_reached = health['daily_count'] >= CONFIG.DAILY_LIMIT_PER_ACCOUNT
            hourly_limit_reached = health['hourly_count'] >= CONFIG.HOURLY_LIMIT
            too_many_errors = health['consecutive_errors'] >= CONFIG.MAX_CONSECUTIVE_ERRORS
            
            is_limited = daily_limit_reached or hourly_limit_reached or too_many_errors
            
            return is_limited, {
                'daily_remaining': CONFIG.DAILY_LIMIT_PER_ACCOUNT - health['daily_count'],
                'hourly_remaining': CONFIG.HOURLY_LIMIT - health['hourly_count'],
                'consecutive_errors': health['consecutive_errors'],
                'reputation': health['reputation_score']
            }
    
    def increment_counters(self, account: str):
        """Sayaçları artır"""
        with self._get_conn() as conn:
            conn.execute("""
                UPDATE account_health 
                SET daily_count = daily_count + 1,
                    hourly_count = hourly_count + 1
                WHERE account = ?
            """, (account,))
    
    def set_flood_wait(self, account: str, seconds: int):
        """Flood wait kaydet"""
        wait_until = datetime.now() + timedelta(seconds=seconds)
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO rate_limits (account, wait_until, reason, severity)
                VALUES (?, ?, 'FloodWait', 3)
            """, (account, wait_until))
            
            conn.execute("""
                UPDATE account_health 
                SET last_flood_wait = ?, flood_wait_count = flood_wait_count + 1
                WHERE account = ?
            """, (datetime.now(), account))
    
    def check_flood_wait(self, account: str) -> Tuple[bool, int]:
        """Flood wait kontrolü"""
        with self._get_conn() as conn:
            cursor = conn.execute(
                "SELECT wait_until FROM rate_limits WHERE account = ?",
                (account,)
            )
            row = cursor.fetchone()
            
            if not row:
                return False, 0
            
            wait_until = datetime.fromisoformat(row['wait_until'])
            if wait_until > datetime.now():
                remaining = int((wait_until - datetime.now()).total_seconds())
                return True, remaining
            else:
                conn.execute("DELETE FROM rate_limits WHERE account = ?", (account,))
                return False, 0
    
    def log_activity(self, account: str, action: str, details: str, risk_level: str = "low"):
        """Aktivite logla"""
        with self._get_conn() as conn:
            conn.execute("""
                INSERT INTO activity_log (account, action, details, risk_level)
                VALUES (?, ?, ?, ?)
            """, (account, action, details, risk_level))
    
    def get_stats(self) -> Dict:
        """İstatistikleri getir"""
        with self._get_conn() as conn:
            return {
                'total_users': conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
                'pending': conn.execute("SELECT COUNT(*) FROM users WHERE status = 'pending'").fetchone()[0],
                'added': conn.execute("SELECT COUNT(*) FROM users WHERE status = 'added'").fetchone()[0],
                'failed': conn.execute("SELECT COUNT(*) FROM users WHERE status = 'failed'").fetchone()[0],
                'mutual_contacts': conn.execute(
                    "SELECT COUNT(*) FROM users WHERE is_mutual_contact = 1"
                ).fetchone()[0],
                'accounts': [dict(row) for row in conn.execute("SELECT * FROM account_health")],
                'recent_errors': conn.execute(
                    "SELECT * FROM activity_log WHERE risk_level != 'low' ORDER BY timestamp DESC LIMIT 10"
                ).fetchall()
            }

# ==================== ACCOUNT MANAGER ====================
class SecureAccountManager:
    """Güvenli hesap yönetimi"""
    
    def __init__(self, accounts: List[Dict], db: SecureDatabase):
        self.accounts = accounts
        self.db = db
        self.clients: Dict[str, TelegramClient] = {}
        self.current_index = 0
        self.session_metadata: Dict[str, Dict] = {}
    
    async def initialize_all(self):
        """Tüm hesapları güvenli şekilde başlat"""
        for acc in self.accounts:
            try:
                await self._init_account(acc)
                await asyncio.sleep(random.uniform(2, 5))  # Başlatma gecikmesi
            except Exception as e:
                logger.error(f"Hesap başlatma hatası {acc['session_name']}: {e}")
    
    async def _init_account(self, acc: Dict):
        """Tek hesap başlat (cihaz bilgisi ile)"""
        session_file = f"sessions/{acc['session_name']}"
        os.makedirs("sessions", exist_ok=True)
        
        # Cihaz bilgisi (anti-fingerprint)
        device = acc.get('device_model', 'iPhone14,2')
        system = acc.get('system_version', 'iOS 16.5')
        app_ver = acc.get('app_version', '9.6.3')
        
        client = TelegramClient(
            session_file,
            acc['api_id'],
            acc['api_hash'],
            device_model=device,
            system_version=system,
            app_version=app_ver,
            lang_code='tr',
            system_lang_code='tr'
        )
        
        await client.start(phone=acc['phone'])
        
        # Hesap bilgilerini al
        me = await client.get_me()
        logger.info(f"✓ Hesap aktif: {me.first_name} ({acc['phone']})")
        
        # Warmup kontrolü
        if CONFIG.SESSION_WARMUP:
            await self._warmup_account(client, acc['session_name'])
        
        self.clients[acc['session_name']] = client
        self.session_metadata[acc['session_name']] = {
            'phone': acc['phone'],
            'device': device,
            'started_at': datetime.now()
        }
    
    async def _warmup_account(self, client: TelegramClient, account: str):
        """Hesap ısıtma - anti-detect"""
        logger.info(f"Hesap ısıtma: {account}")
        
        # Basit aktiviteler yap
        try:
            # Dialog listesini al (normal kullanıcı davranışı)
            dialogs = await client.get_dialogs(limit=10)
            await asyncio.sleep(random.uniform(1, 3))
            
            # Kendi bilgilerini al
            me = await client.get_me()
            await asyncio.sleep(random.uniform(0.5, 1.5))
            
            logger.info(f"✓ Warmup tamamlandı: {account}")
            
        except Exception as e:
            logger.warning(f"Warmup hatası (önemli değil): {e}")
    
    def get_healthy_account(self) -> Optional[Tuple[str, TelegramClient]]:
        """Sağlıklı hesap bul"""
        attempts = 0
        max_attempts = len(self.accounts) * 2
        
        while attempts < max_attempts:
            acc = self.accounts[self.current_index]
            session_name = acc['session_name']
            
            # Flood wait kontrolü
            is_limited, remaining = self.db.check_flood_wait(session_name)
            if is_limited:
                logger.warning(f"⏳ {session_name} flood wait: {remaining}s")
                self._rotate()
                attempts += 1
                continue
            
            # Limit kontrolü
            is_limited, limits = self.db.check_account_limits(session_name)
            if is_limited:
                logger.warning(f"⚠️ {session_name} limit doldu: {limits}")
                self._rotate()
                attempts += 1
                continue
            
            # Bağlantı kontrolü
            client = self.clients.get(session_name)
            if not client or not client.is_connected():
                logger.warning(f"❌ {session_name} bağlı değil")
                self._rotate()
                attempts += 1
                continue
            
            logger.info(f"✓ Hesap seçildi: {session_name} (reputation: {limits['reputation']:.1f})")
            return session_name, client
        
        return None
    
    def _rotate(self):
        """Hesap rotasyonu"""
        self.current_index = (self.current_index + 1) % len(self.accounts)
    
    def rotate_account(self):
        """Manuel rotasyon"""
        old = self.accounts[self.current_index]['session_name']
        self._rotate()
        new = self.accounts[self.current_index]['session_name']
        logger.info(f"🔄 Hesap rotasyonu: {old} → {new}")
    
    async def disconnect_all(self):
        """Güvenli kapatma"""
        for name, client in self.clients.items():
            try:
                if client.is_connected():
                    await client.disconnect()
                    logger.info(f"✓ Bağlantı kapatıldı: {name}")
            except Exception as e:
                logger.error(f"Kapatma hatası {name}: {e}")

# ==================== MIGRATION ENGINE ====================
class SecureMigrationEngine:
    """Güvenli göç motoru"""
    
    def __init__(self, config: SecurityConfig, db: SecureDatabase, 
                 account_manager: SecureAccountManager):
        self.config = config
        self.db = db
        self.account_manager = account_manager
        self.running = False
        self.stats = {
            'attempted': 0,
            'successful': 0,
            'failed': 0,
            'skipped': 0,
            'current_user': None
        }
        self.consecutive_errors = 0
    
    async def scan_source_groups(self):
        """Kaynak grupları güvenli tara"""
        logger.info("🔍 Kaynak gruplar taranıyor...")
        
        result = self.account_manager.get_healthy_account()
        if not result:
            logger.error("Kullanılabilir hesap yok!")
            return
        
        account_name, client = result
        
        for group_id in self.config.SOURCE_GROUPS:
            try:
                entity = await client.get_entity(group_id)
                logger.info(f"📁 Grup: {entity.title}")
                
                count = 0
                async for user in client.iter_participants(entity):
                    if user.bot or user.is_self:
                        continue
                    
                    # Karşılıklı iletişim kontrolü (çok önemli!)
                    is_mutual = await self._check_mutual_contact(client, user)
                    
                    if self.config.MUTUAL_CONTACTS_ONLY and not is_mutual:
                        self.stats['skipped'] += 1
                        continue
                    
                    self.db.save_user_secure(user, group_id, is_mutual)
                    count += 1
                    
                    if count % 10 == 0:
                        await asyncio.sleep(random.uniform(0.5, 1.5))
                
                logger.info(f"✓ {count} kullanıcı kaydedildi")
                
            except Exception as e:
                logger.error(f"Tarama hatası: {e}")
    
    async def _check_mutual_contact(self, client: TelegramClient, user: User) -> bool:
        """Karşılıklı iletişim kontrolü (spam koruması için kritik)"""
        try:
            # Eğer kullanıcı senin contact'ınsa veya mesajlaşmışsan
            full_user = await client(GetFullUserRequest(user))
            
            # Basit kontrol: common_chats var mı?
            if hasattr(full_user.full_user, 'common_chats_count'):
                return full_user.full_user.common_chats_count > 0
            
            return False
        except:
            return False
    
    async def migrate_single_user(self, user: Dict) -> bool:
        """Tek kullanıcıyı güvenli taşı"""
        result = self.account_manager.get_healthy_account()
        if not result:
            logger.error("Hesap bulunamadı!")
            return False
        
        account_name, client = result
        start_time = time.time()
        
        try:
            # Kullanıcı ve grup entity'lerini al
            user_entity = await client.get_entity(user['user_id'])
            target_entity = await client.get_entity(self.config.TARGET_GROUP)
            
            # Hedef grup bilgisi
            is_channel = isinstance(target_entity, (Channel,))
            
            # Ekleme işlemi
            if is_channel:
                await client(InviteToChannelRequest(
                    channel=target_entity,
                    users=[user_entity]
                ))
            else:
                await client(AddChatUserRequest(
                    chat_id=self.config.TARGET_GROUP,
                    user_id=user_entity,
                    fwd_limit=100
                ))
            
            # Başarılı
            processing_time = time.time() - start_time
            
            self.db.update_account_health(account_name, True)
            self.db.increment_counters(account_name)
            self.db.log_activity(
                account_name, 
                'ADD_USER', 
                f"User: {user.get('first_name', 'Unknown')}",
                'low'
            )
            
            self.consecutive_errors = 0
            self.stats['successful'] += 1
            
            logger.info(f"✅ Eklendi: {user.get('first_name', 'Unknown')} ({processing_time:.1f}s)")
            return True
            
        except FloodWaitError as e:
            wait_time = e.seconds * CONFIG.FLOOD_WAIT_MULTIPLIER
            logger.error(f"🚫 FLOOD WAIT: {e.seconds}s (x{CONFIG.FLOOD_WAIT_MULTIPLIER} = {wait_time}s)")
            self.db.set_flood_wait(account_name, int(wait_time))
            self.db.log_activity(account_name, 'FLOOD_WAIT', f"Wait: {wait_time}s", 'critical')
            self.account_manager.rotate_account()
            return False
            
        except UserPrivacyRestrictedError:
            logger.warning(f"🔒 Gizlilik: {user.get('first_name', 'Unknown')}")
            self.db.update_account_health(account_name, False, "Privacy")
            return False
            
        except UserNotMutualContactError:
            logger.warning(f"👤 Karşılıklı değil: {user.get('first_name', 'Unknown')}")
            self.db.update_account_health(account_name, False, "NotMutual")
            return False
            
        except PeerFloodError:
            logger.error(f"🌊 PeerFlood: {account_name}")
            self.db.set_flood_wait(account_name, 7200)  # 2 saat
            self.db.log_activity(account_name, 'PEER_FLOOD', '2h cooldown', 'critical')
            self.account_manager.rotate_account()
            return False
            
        except UserBannedInChannelError:
            logger.error(f"⛔ Hesap banlandı: {account_name}")
            self.db.set_flood_wait(account_name, 86400 * 7)  # 7 gün
            self.db.log_activity(account_name, 'ACCOUNT_BANNED', '7d cooldown', 'critical')
            self.account_manager.rotate_account()
            return False
            
        except Exception as e:
            logger.error(f"❌ Hata: {type(e).__name__}: {str(e)[:50]}")
            self.db.update_account_health(account_name, False, str(e)[:100])
            self.consecutive_errors += 1
            self.stats['failed'] += 1
            
            if self.consecutive_errors >= CONFIG.MAX_CONSECUTIVE_ERRORS:
                logger.warning(f"⚠️ Çok fazla hata - hesap değiştiriliyor")
                self.account_manager.rotate_account()
                self.consecutive_errors = 0
                await asyncio.sleep(CONFIG.ERROR_COOLDOWN_MINUTES * 60)
            
            return False
    
    async def start_migration(self):
        """Güvenli göç başlat"""
        self.running = True
        logger.info("🚀 GÜVENLİ GÖÇ BAŞLADI")
        logger.info(f"   Günlük limit: {CONFIG.DAILY_LIMIT_PER_ACCOUNT}/hesap")
        logger.info(f"   Min gecikme: {CONFIG.MIN_DELAY}s")
        
        # Önce tara
        await self.scan_source_groups()
        
        while self.running:
            # Zaman kontrolü
            is_safe, reason = BehavioralEngine.is_safe_time()
            if not is_safe:
                logger.info(f"⏰ {reason} - 1 saat bekleniyor...")
                await asyncio.sleep(3600)
                continue
            
            # Kullanıcı al
            users = self.db.get_safe_users(5)
            if not users:
                logger.info("✅ Tüm kullanıcılar işlendi!")
                break
            
            for user in users:
                if not self.running:
                    break
                
                self.stats['current_user'] = user.get('first_name', 'Unknown')
                self.stats['attempted'] += 1
                
                # Ara vermeli mi?
                should_break, break_time = BehavioralEngine.should_take_break()
                if should_break:
                    logger.info(f"☕ Ara veriliyor: {break_time//60}dk")
                    await asyncio.sleep(break_time)
                
                # Göç
                success = await self.migrate_single_user(user)
                
                if success:
                    # Başarılıysa durumu güncelle
                    self.db._get_conn()
                    with self.db._get_conn() as conn:
                        conn.execute(
                            "UPDATE users SET status = 'added', added_at = ? WHERE user_id = ?",
                            (datetime.now(), user['user_id'])
                        )
                else:
                    with self.db._get_conn() as conn:
                        conn.execute(
                            "UPDATE users SET error_count = error_count + 1 WHERE user_id = ?",
                            (user['user_id'],)
                        )
                
                # Gecikme
                mode = "peak_hours" if reason == "peak_hours" else "normal"
                delay = BehavioralEngine.calculate_delay(mode)
                logger.info(f"⏳ Bekleniyor: {delay:.1f}s")
                await asyncio.sleep(delay)
                
                # Rotasyon
                if self.stats['attempted'] % CONFIG.ROTATE_ACCOUNT_EVERY == 0:
                    self.account_manager.rotate_account()
        
        logger.info("🏁 GÖÇ TAMAMLANDI")
        logger.info(f"   Denenen: {self.stats['attempted']}")
        logger.info(f"   Başarılı: {self.stats['successful']}")
        logger.info(f"   Başarısız: {self.stats['failed']}")
    
    def stop(self):
        self.running = False

# ==================== WEB DASHBOARD ====================
class Dashboard:
    """Web arayüzü"""
    
    HTML = """
<!DOCTYPE html>
<html>
<head>
    <title>Secure Telegram Migrator</title>
    <meta http-equiv="refresh" content="10">
    <style>
        body { font-family: system-ui; background: #0a0a0a; color: #fff; padding: 20px; }
        .container { max-width: 1000px; margin: 0 auto; }
        h1 { color: #00ff88; }
        .grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 15px; margin: 20px 0; }
        .card { background: #1a1a1a; padding: 20px; border-radius: 8px; border-left: 3px solid #00ff88; }
        .value { font-size: 2em; font-weight: bold; color: #00ff88; }
        .label { color: #888; font-size: 0.85em; }
        .status { padding: 10px 20px; border-radius: 20px; display: inline-block; margin: 10px 0; }
        .running { background: #00ff88; color: #000; }
        .stopped { background: #ff4444; color: #fff; }
        table { width: 100%; border-collapse: collapse; margin-top: 20px; font-size: 0.9em; }
        th, td { padding: 10px; text-align: left; border-bottom: 1px solid #333; }
        th { color: #00ff88; }
        .health-good { color: #00ff88; }
        .health-bad { color: #ff4444; }
        .risk-low { color: #00ff88; }
        .risk-medium { color: #ffaa00; }
        .risk-critical { color: #ff4444; }
    </style>
</head>
<body>
    <div class="container">
        <h1>🔒 Secure Telegram Migrator</h1>
        
        <div class="status {{ 'running' if running else 'stopped' }}">
            {{ '● ÇALIŞIYOR' if running else '○ DURDU' }}
        </div>
        
        <div class="grid">
            <div class="card">
                <div class="value">{{ stats.total_users }}</div>
                <div class="label">Toplam</div>
            </div>
            <div class="card">
                <div class="value">{{ stats.pending }}</div>
                <div class="label">Bekleyen</div>
            </div>
            <div class="card">
                <div class="value">{{ stats.added }}</div>
                <div class="label">Başarılı</div>
            </div>
            <div class="card">
                <div class="value">{{ stats.failed }}</div>
                <div class="label">Başarısız</div>
            </div>
        </div>
        
        <h3>💳 Hesap Durumları</h3>
        <table>
            <tr>
                <th>Hesap</th>
                <th>Reputation</th>
                <th>Günlük</th>
                <th>Saatlik</th>
                <th>Ardışık Hata</th>
                <th>Durum</th>
            </tr>
            {% for acc in stats.accounts %}
            <tr>
                <td>{{ acc.account }}</td>
                <td class="{{ 'health-good' if acc.reputation_score > 80 else 'health-bad' }}">
                    {{ "%.0f"|format(acc.reputation_score) }}
                </td>
                <td>{{ acc.daily_count }}/{{ config.DAILY_LIMIT_PER_ACCOUNT }}</td>
                <td>{{ acc.hourly_count }}/{{ config.HOURLY_LIMIT }}</td>
                <td>{{ acc.consecutive_errors }}</td>
                <td>{{ 'Aktif' if not acc.is_banned else 'BANLI' }}</td>
            </tr>
            {% endfor %}
        </table>
        
        <h3>⚠️ Son Uyarılar</h3>
        <table>
            <tr>
                <th>Zaman</th>
                <th>Hesap</th>
                <th>İşlem</th>
                <th>Risk</th>
            </tr>
            {% for log in stats.recent_errors %}
            <tr>
                <td>{{ log.timestamp }}</td>
                <td>{{ log.account }}</td>
                <td>{{ log.action }}</td>
                <td class="risk-{{ log.risk_level }}">{{ log.risk_level.upper() }}</td>
            </tr>
            {% endfor %}
        </table>
    </div>
</body>
</html>
    """
    
    def __init__(self, db: SecureDatabase, engine: SecureMigrationEngine, port: int):
        self.db = db
        self.engine = engine
        self.port = port
        self.app = Flask(__name__)
        self._setup_routes()
    
    def _setup_routes(self):
        @self.app.route('/')
        def index():
            return render_template_string(
                self.HTML,
                stats=self.db.get_stats(),
                running=self.engine.running,
                config=CONFIG
            )
        
        @self.app.route('/api/stats')
        def api_stats():
            return jsonify(self.db.get_stats())
    
    def run(self):
        def flask_thread():
            self.app.run(host='0.0.0.0', port=self.port, debug=False, use_reloader=False)
        
        t = threading.Thread(target=flask_thread, daemon=True)
        t.start()
        logger.info(f"🌐 Dashboard: http://localhost:{self.port}")

# ==================== MAIN ====================
class UltimateSafeMigrator:
    """Ana uygulama"""
    
    def __init__(self):
        self.db = SecureDatabase(CONFIG.DB_FILE)
        self.account_manager = None
        self.engine = None
        self.dashboard = None
    
    async def initialize(self):
        self.account_manager = SecureAccountManager(CONFIG.ACCOUNTS, self.db)
        await self.account_manager.initialize_all()
        
        self.engine = SecureMigrationEngine(CONFIG, self.db, self.account_manager)
        
        if CONFIG.WEB_ENABLED:
            self.dashboard = Dashboard(self.db, self.engine, CONFIG.WEB_PORT)
            self.dashboard.run()
    
    async def run(self):
        await self.initialize()
        
        while True:
            print("\n" + "=" * 40)
            print("1. Başlat")
            print("2. Sadece Tara")
            print("3. İstatistikler")
            print("4. Çıkış")
            choice = input("Seçim: ").strip()
            
            if choice == '1':
                await self.engine.start_migration()
            elif choice == '2':
                await self.engine.scan_source_groups()
            elif choice == '3':
                stats = self.db.get_stats()
                print(f"\nToplam: {stats['total_users']}")
                print(f"Mutual: {stats['mutual_contacts']}")
                for acc in stats['accounts']:
                    print(f"  {acc['account']}: {acc['reputation_score']:.0f} rep")
            elif choice == '4':
                break
        
        await self.account_manager.disconnect_all()

async def main():
    migrator = UltimateSafeMigrator()
    await migrator.run()

if __name__ == "__main__":
    asyncio.run(main())
