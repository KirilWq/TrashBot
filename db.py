import psycopg
import os
import json
import time
import logging
import random

logger = logging.getLogger(__name__)

# Отримуємо connection string зі змінних середовища
DATABASE_URL = os.environ.get('DATABASE_URL')

import threading as _threading

# Пул підключень: замість нового підключення до Supabase на кожен запит (TLS + вхід,
# сотні мілісекунд) беремо вже відкрите. Код далі працює як раніше: conn.close()
# повертає підключення в пул, а не закриває його. DB_POOL=0 вимикає пул.
POOL_ENABLED = os.environ.get('DB_POOL', '1') != '0'
POOL_MAX_IDLE = int(os.environ.get('DB_POOL_SIZE', '4'))
POOL_MAX_AGE = 30 * 60      # старші підключення закриваємо і відкриваємо нові
POOL_CHECK_AFTER = 20       # якщо підключення простояло довше — перевіряємо SELECT 1
_pool = []                   # [(conn, created_at, last_used_at)]
_pool_lock = _threading.Lock()


def _new_connection():
    # prepare_threshold=None: без підготовлених запитів, бо пулер Supabase їх не тримає
    return psycopg.connect(DATABASE_URL, prepare_threshold=None)


class _PooledConnection:
    """Обгортка над psycopg-підключенням: close() і вихід з `with` повертають його в пул."""
    __slots__ = ('_conn', '_created')

    def __init__(self, conn, created):
        self._conn = conn
        self._created = created

    def __getattr__(self, name):
        if name in _PooledConnection.__slots__:
            raise AttributeError(name)
        conn = self._conn
        if conn is None:
            raise psycopg.InterfaceError('connection already returned to pool')
        return getattr(conn, name)

    @property
    def closed(self):
        return self._conn is None or self._conn.closed

    def close(self):
        conn = getattr(self, '_conn', None)
        self._conn = None
        if conn is not None:
            _release(conn, self._created)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        conn = self._conn
        if conn is not None and not conn.closed:
            try:
                if exc_type is None:
                    conn.commit()
                else:
                    conn.rollback()
            except Exception:
                pass
        self.close()
        return False

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


def _release(conn, created):
    try:
        if conn.closed or conn.broken or time.time() - created > POOL_MAX_AGE:
            conn.close()
            return
        if conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
            conn.rollback()  # як і звичайний close(): незбережене відкидається
        with _pool_lock:
            if len(_pool) < POOL_MAX_IDLE:
                _pool.append((conn, created, time.time()))
                return
        conn.close()
    except Exception:
        try:
            conn.close()
        except Exception:
            pass


def _take_pooled():
    while True:
        with _pool_lock:
            if not _pool:
                return None
            conn, created, used = _pool.pop()
        try:
            if conn.closed or conn.broken or time.time() - created > POOL_MAX_AGE:
                conn.close()
                continue
            if time.time() - used > POOL_CHECK_AFTER:
                conn.execute('SELECT 1')
                conn.rollback()
            return _PooledConnection(conn, created)
        except Exception:
            try:
                conn.close()
            except Exception:
                pass


def get_connection():
    """Отримує з'єднання з базою (з пулу, якщо є вільне)"""
    if not DATABASE_URL:
        logger.error("❌ DATABASE_URL не знайдено!")
        return None

    try:
        if POOL_ENABLED:
            conn = _take_pooled()
            if conn is not None:
                return conn
            return _PooledConnection(_new_connection(), time.time())
        return psycopg.connect(DATABASE_URL)
    except Exception as e:
        logger.error(f"❌ Помилка підключення до БД: {e}")
        return None

def init_db():
    """Ініціалізація таблиць"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()

    try:
        # НЕ видаляємо таблиці - зберігаємо дані між деплоями!
        # Видаляємо тільки якщо потрібно змінити структуру
        # cursor.execute("DROP TABLE IF EXISTS user_inventory CASCADE")
        # cursor.execute("DROP TABLE IF EXISTS shop_items CASCADE")
        # ... (інші DROP закомічені)
        logger.info("📊 Перевірка структури таблиць...")

        # Таблиця хряків
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS hryaky (
                key TEXT PRIMARY KEY,
                user_id BIGINT,
                chat_id BIGINT,
                username TEXT,
                name TEXT,
                weight BIGINT,
                last_feed BIGINT,
                feed_count BIGINT,
                max_weight BIGINT,
                created_at BIGINT,
                has_lost_weight BOOLEAN DEFAULT FALSE,
                max_gain BIGINT DEFAULT 0,
                max_gains_20 BIGINT DEFAULT 0,
                fed_on_1st BOOLEAN DEFAULT FALSE
            )
        ''')
        logger.info("✅ Таблиця hryaky створена")

        # Історія ваги хряка по днях (для графіка на картці /my)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS pig_weight_log (
                key TEXT,
                day TEXT,
                weight BIGINT,
                PRIMARY KEY (key, day)
            )
        ''')

        # Таблиця статистики
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS stats (
                key TEXT PRIMARY KEY,
                user_id BIGINT,
                chat_id BIGINT,
                username TEXT,
                count BIGINT DEFAULT 0,
                first_message BIGINT,
                last_message BIGINT
            )
        ''')
        logger.info("✅ Таблиця stats створена")

        # Таблиця попереджень
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS warns (
                key TEXT PRIMARY KEY,
                user_id BIGINT,
                chat_id BIGINT,
                username TEXT,
                warns_json TEXT,
                banned BOOLEAN DEFAULT FALSE
            )
        ''')
        logger.info("✅ Таблиця warns створена")

        # Таблиця спаму
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS spam (
                key TEXT PRIMARY KEY,
                messages_json TEXT,
                muted BOOLEAN DEFAULT FALSE,
                mute_until BIGINT
            )
        ''')
        logger.info("✅ Таблиця spam створена")

        # Таблиця ручних юзернеймів
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS manual_users (
                key TEXT PRIMARY KEY,
                chat_id BIGINT,
                users_json TEXT
            )
        ''')
        logger.info("✅ Таблиця manual_users створена")

        # Таблиця валют (монети/XP)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_currencies (
                user_id BIGINT,
                chat_id BIGINT,
                coins BIGINT DEFAULT 0,
                xp BIGINT DEFAULT 0,
                level BIGINT DEFAULT 1,
                crypto_coins BIGINT DEFAULT 0,
                pending_withdrawal BIGINT DEFAULT 0,
                last_withdrawal BIGINT DEFAULT 0,
                total_converted BIGINT DEFAULT 0,
                PRIMARY KEY (user_id, chat_id)
            )
        ''')
        logger.info("✅ Таблиця user_currencies створена")

        # Таблиця крипто-транзакцій
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS crypto_transactions (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                chat_id BIGINT,
                transaction_type TEXT,
                amount BIGINT,
                wallet_address TEXT,
                status TEXT DEFAULT 'pending',
                tx_hash TEXT,
                created_at BIGINT,
                completed_at BIGINT
            )
        ''')
        logger.info("✅ Таблиця crypto_transactions створена")

        # Таблиця трейдів
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS trades (
                id SERIAL PRIMARY KEY,
                sender_id BIGINT,
                receiver_id BIGINT,
                chat_id BIGINT,
                coins_offered BIGINT DEFAULT 0,
                status TEXT DEFAULT 'pending',
                created_at BIGINT,
                completed_at BIGINT
            )
        ''')
        logger.info("✅ Таблиця trades створена")

        # Таблиця квіз-прогресу
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS quiz_progress (
                user_id BIGINT,
                chat_id BIGINT,
                question_id INTEGER,
                answered_at BIGINT,
                correct BOOLEAN,
                PRIMARY KEY (user_id, chat_id, question_id)
            )
        ''')
        logger.info("✅ Таблиця quiz_progress створена")

        # Таблиця щоденних квестів
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS daily_quests (
                user_id BIGINT,
                chat_id BIGINT,
                quest_id TEXT,
                progress BIGINT DEFAULT 0,
                target BIGINT,
                completed BOOLEAN DEFAULT FALSE,
                claimed BOOLEAN DEFAULT FALSE,
                reset_date DATE,
                PRIMARY KEY (user_id, chat_id, quest_id)
            )
        ''')
        logger.info("✅ Таблиця daily_quests створена")

        # Таблиця лотереї
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS lottery (
                id SERIAL PRIMARY KEY,
                chat_id BIGINT,
                jackpot BIGINT DEFAULT 1000,
                last_draw BIGINT,
                participants_json TEXT
            )
        ''')
        logger.info("✅ Таблиця lottery створена")

        # Таблиця командних дуелей
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS team_duels (
                duel_id TEXT PRIMARY KEY,
                chat_id BIGINT,
                team1_json TEXT,
                team2_json TEXT,
                status TEXT DEFAULT 'waiting',
                created_at BIGINT,
                started_at BIGINT,
                finished_at BIGINT,
                winner_team INTEGER
            )
        ''')
        logger.info("✅ Таблиця team_duels створена")

        # Таблиця щоденного бонусу
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS daily_bonus (
                user_id BIGINT,
                chat_id BIGINT,
                last_claim BIGINT,
                streak BIGINT DEFAULT 0,
                PRIMARY KEY (user_id, chat_id)
            )
        ''')
        logger.info("✅ Таблиця daily_bonus створена")

        # Таблиця статистики користувача
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_stats (
                user_id BIGINT,
                chat_id BIGINT,
                duels_won BIGINT DEFAULT 0,
                duels_lost BIGINT DEFAULT 0,
                quests_completed BIGINT DEFAULT 0,
                total_weight_gained BIGINT DEFAULT 0,
                casino_wins BIGINT DEFAULT 0,
                casino_losses BIGINT DEFAULT 0,
                last_duel BIGINT DEFAULT 0,
                PRIMARY KEY (user_id, chat_id)
            )
        ''')
        logger.info("✅ Таблиця user_stats створена")

        # Додаємо колонку last_duel якщо її немає (міграція)
        try:
            cursor.execute('ALTER TABLE user_stats ADD COLUMN IF NOT EXISTS last_duel BIGINT DEFAULT 0')
            conn.commit()
            logger.info("✅ Додано колонку last_duel в user_stats")
        except Exception:
            pass

        # Таблиця магазину
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS shop_items (
                item_id TEXT PRIMARY KEY,
                name TEXT,
                description TEXT,
                price BIGINT,
                price_currency TEXT DEFAULT 'coins',
                effect_type TEXT,
                effect_value BIGINT,
                duration BIGINT DEFAULT 0
            )
        ''')
        logger.info("✅ Таблиця shop_items створена")

        # Таблиця інвентарю
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_inventory (
                user_id BIGINT,
                chat_id BIGINT,
                item_id TEXT,
                quantity BIGINT DEFAULT 1,
                expires_at BIGINT,
                PRIMARY KEY (user_id, chat_id, item_id)
            )
        ''')
        logger.info("✅ Таблиця user_inventory створена")

        # Таблиця трахензебітену (спарювань)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS trachenzebiten (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                chat_id BIGINT,
                partner_user_id BIGINT,
                partner_hryak_name TEXT,
                weight_change BIGINT,
                energy_used BIGINT DEFAULT 10,
                created_at BIGINT
            )
        ''')
        logger.info("✅ Таблиця trachenzebiten створена")

        # Видаляємо UNIQUE constraint якщо він існує (міграція)
        try:
            cursor.execute('ALTER TABLE trachenzebiten DROP CONSTRAINT IF EXISTS trachenzebiten_user_id_chat_id_key')
            conn.commit()
            logger.info("✅ Видалено UNIQUE constraint з trachenzebiten")
        except Exception as e:
            logger.warning(f"⚠️ Можливо constraint вже видалено: {e}")

        # Таблиця вагітностей
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS pregnancies (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                chat_id BIGINT,
                father_user_id BIGINT,
                father_hryak_name TEXT,
                mother_hryak_name TEXT,
                is_pregnant BOOLEAN DEFAULT TRUE,
                pregnancy_start BIGINT,
                due_date BIGINT,
                children_count INTEGER DEFAULT 0,
                claimed BOOLEAN DEFAULT FALSE
            )
        ''')
        logger.info("✅ Таблиця pregnancies створена")

        # Таблиця дітей
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS children (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                chat_id BIGINT,
                father_user_id BIGINT,
                mother_user_id BIGINT,
                name TEXT,
                weight INTEGER,
                inherited_trait TEXT,
                born_at BIGINT,
                gene_rarity TEXT DEFAULT 'C',
                bonus_type TEXT,
                bonus_value INTEGER DEFAULT 0,
                color_type TEXT DEFAULT 'normal',
                co_owner_id BIGINT DEFAULT NULL
            )
        ''')
        logger.info("✅ Таблиця children створена")
        
        # Таблиця активних рейдів дітей
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS child_raids (
                id SERIAL PRIMARY KEY,
                child_id BIGINT,
                user_id BIGINT,
                chat_id BIGINT,
                raid_type TEXT,
                reward INTEGER,
                start_time BIGINT,
                end_time BIGINT,
                claimed BOOLEAN DEFAULT FALSE
            )
        ''')
        logger.info("✅ Таблиця child_raids створена")
        
        # Таблиця витривалості дітей (спільна для всіх дітей користувача)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS child_stamina (
                user_id BIGINT,
                chat_id BIGINT,
                stamina_level INTEGER DEFAULT 1,
                last_raid_time BIGINT DEFAULT 0,
                PRIMARY KEY (user_id, chat_id)
            )
        ''')
        logger.info("✅ Таблиця child_stamina створена")
        
        # Додаємо co_owner_id якщо колонка відсутня (для існуючих баз)
        try:
            cursor.execute('ALTER TABLE children ADD COLUMN IF NOT EXISTS co_owner_id BIGINT DEFAULT NULL')
            logger.info("✅ Додано колонку co_owner_id")
        except Exception:
            pass  # Колонка вже існує

        # Таблиця генів хряка
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS hryak_genes (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                chat_id BIGINT,
                gene_rarity TEXT DEFAULT 'C',
                bonus_type TEXT,
                bonus_value INTEGER DEFAULT 0,
                color_type TEXT DEFAULT 'normal',
                mutation_chance REAL DEFAULT 0.05,
                last_train BIGINT DEFAULT 0,
                updated_at BIGINT,
                UNIQUE(user_id, chat_id)
            )
        ''')
        logger.info("✅ Таблиця hryak_genes створена")

        # Додаємо колонку last_train якщо її немає (міграція)
        try:
            cursor.execute('ALTER TABLE hryak_genes ADD COLUMN IF NOT EXISTS last_train BIGINT DEFAULT 0')
            conn.commit()
            logger.info("✅ Додано колонку last_train в hryak_genes")
        except Exception:
            pass

        # Таблиця турнірів
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tournaments (
                id SERIAL PRIMARY KEY,
                chat_id BIGINT,
                name TEXT,
                entry_fee BIGINT DEFAULT 10,
                status TEXT DEFAULT 'waiting',
                participants_json TEXT,
                winner_id BIGINT,
                prize_pool BIGINT DEFAULT 0,
                created_at BIGINT,
                started_at BIGINT,
                finished_at BIGINT
            )
        ''')
        logger.info("✅ Таблиця tournaments створена")

        # Таблиця учасників турніру
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tournament_participants (
                id SERIAL PRIMARY KEY,
                tournament_id INTEGER,
                user_id BIGINT,
                chat_id BIGINT,
                hryak_weight BIGINT,
                eliminated BOOLEAN DEFAULT FALSE,
                eliminated_round INTEGER,
                joined_at BIGINT
            )
        ''')
        logger.info("✅ Таблиця tournament_participants створена")

        # Таблиця учасників бос-дуелей
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS boss_battle_participants (
                id SERIAL PRIMARY KEY,
                boss_id INTEGER,
                user_id BIGINT,
                chat_id BIGINT,
                damage_dealt BIGINT DEFAULT 0,
                joined_at BIGINT,
                UNIQUE(boss_id, user_id, chat_id)
            )
        ''')
        logger.info("✅ Таблиця boss_battle_participants створена")

        # Таблиця гільдій
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS guilds (
                id SERIAL PRIMARY KEY,
                chat_id BIGINT,
                name TEXT UNIQUE,
                owner_user_id BIGINT,
                description TEXT,
                level INTEGER DEFAULT 1,
                xp INTEGER DEFAULT 0,
                coins INTEGER DEFAULT 0,
                member_count INTEGER DEFAULT 1,
                created_at BIGINT
            )
        ''')
        logger.info("✅ Таблиця guilds створена")

        # Таблиця членів гільдії
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS guild_members (
                id SERIAL PRIMARY KEY,
                guild_id INTEGER,
                user_id BIGINT,
                chat_id BIGINT,
                role TEXT DEFAULT 'member',
                joined_at BIGINT,
                contribution INTEGER DEFAULT 0,
                FOREIGN KEY (guild_id) REFERENCES guilds(id) ON DELETE CASCADE
            )
        ''')
        logger.info("✅ Таблиця guild_members створена")

        # Таблиця територій гільдій
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS guild_territories (
                id SERIAL PRIMARY KEY,
                name TEXT UNIQUE,
                owner_guild_id INTEGER,
                bonus_type TEXT,
                bonus_value INTEGER DEFAULT 0,
                captured_at BIGINT,
                income_per_hour INTEGER DEFAULT 0,
                last_income_at BIGINT,
                FOREIGN KEY (owner_guild_id) REFERENCES guilds(id) ON DELETE SET NULL
            )
        ''')
        logger.info("✅ Таблиця guild_territories створена")

        # Таблиця гільдійних скриньок
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS guild_chests (
                id SERIAL PRIMARY KEY,
                guild_id INTEGER,
                item_type TEXT,
                item_name TEXT,
                quantity INTEGER DEFAULT 0,
                donated_by_user_id BIGINT,
                donated_at BIGINT,
                FOREIGN KEY (guild_id) REFERENCES guilds(id) ON DELETE CASCADE
            )
        ''')
        logger.info("✅ Таблиця guild_chests створена")

        # Таблиця гільдійних воєн
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS guild_wars (
                id SERIAL PRIMARY KEY,
                attacker_guild_id INTEGER,
                defender_guild_id INTEGER,
                territory_id INTEGER,
                status TEXT DEFAULT 'active',
                started_at BIGINT,
                ended_at BIGINT,
                winner_guild_id INTEGER,
                attacker_score INTEGER DEFAULT 0,
                defender_score INTEGER DEFAULT 0,
                FOREIGN KEY (attacker_guild_id) REFERENCES guilds(id) ON DELETE CASCADE,
                FOREIGN KEY (defender_guild_id) REFERENCES guilds(id) ON DELETE CASCADE,
                FOREIGN KEY (territory_id) REFERENCES guild_territories(id) ON DELETE SET NULL
            )
        ''')
        logger.info("✅ Таблиця guild_wars створена")

        # Таблиця участі в гільдійних війнах
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS guild_war_participants (
                id SERIAL PRIMARY KEY,
                war_id INTEGER,
                user_id BIGINT,
                guild_id INTEGER,
                contribution INTEGER DEFAULT 0,
                battles_fought INTEGER DEFAULT 0,
                battles_won INTEGER DEFAULT 0,
                joined_at BIGINT,
                FOREIGN KEY (war_id) REFERENCES guild_wars(id) ON DELETE CASCADE,
                FOREIGN KEY (guild_id) REFERENCES guilds(id) ON DELETE CASCADE
            )
        ''')
        logger.info("✅ Таблиця guild_war_participants створена")

        # Таблиця воїнів гільдії (свинарі)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS guild_warriors (
                id SERIAL PRIMARY KEY,
                guild_id INTEGER,
                warrior_type TEXT DEFAULT 'regular',
                quantity INTEGER DEFAULT 0,
                power INTEGER DEFAULT 10,
                hired_at BIGINT,
                FOREIGN KEY (guild_id) REFERENCES guilds(id) ON DELETE CASCADE
            )
        ''')
        logger.info("✅ Таблиця guild_warriors створена")

        # Таблиця захисту територій
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS territory_defense (
                id SERIAL PRIMARY KEY,
                territory_id INTEGER,
                guild_id INTEGER,
                warrior_type TEXT,
                warrior_count INTEGER DEFAULT 0,
                defense_power INTEGER DEFAULT 0,
                stationed_at BIGINT,
                FOREIGN KEY (territory_id) REFERENCES guild_territories(id) ON DELETE CASCADE,
                FOREIGN KEY (guild_id) REFERENCES guilds(id) ON DELETE CASCADE
            )
        ''')
        logger.info("✅ Таблиця territory_defense створена")

        # Таблиця предметів з бонусами
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS guild_items (
                id SERIAL PRIMARY KEY,
                guild_id INTEGER,
                item_type TEXT,
                item_name TEXT,
                rarity TEXT DEFAULT 'common',
                bonus_type TEXT,
                bonus_value INTEGER DEFAULT 0,
                quantity INTEGER DEFAULT 1,
                donated_by_user_id BIGINT,
                donated_at BIGINT,
                FOREIGN KEY (guild_id) REFERENCES guilds(id) ON DELETE CASCADE
            )
        ''')
        logger.info("✅ Таблиця guild_items створена")

        # Таблиця інвентарю користувача (предмети)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_items (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                chat_id BIGINT,
                item_type TEXT,
                item_name TEXT,
                rarity TEXT DEFAULT 'common',
                bonus_type TEXT,
                bonus_value INTEGER DEFAULT 0,
                quantity INTEGER DEFAULT 1,
                obtained_at BIGINT,
                UNIQUE(user_id, chat_id, item_type, item_name)
            )
        ''')
        logger.info("✅ Таблиця user_items створена")

        # Таблиця трейдів предметами
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS item_trades (
                id SERIAL PRIMARY KEY,
                sender_id BIGINT,
                receiver_id BIGINT,
                chat_id BIGINT,
                sender_items_json TEXT,
                receiver_items_json TEXT,
                sender_coins INTEGER DEFAULT 0,
                receiver_coins INTEGER DEFAULT 0,
                status TEXT DEFAULT 'pending',
                created_at BIGINT,
                completed_at BIGINT
            )
        ''')
        logger.info("✅ Таблиця item_trades створена")

        # Таблиця трейдів скінами
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS skin_trades (
                id SERIAL PRIMARY KEY,
                sender_id BIGINT,
                receiver_id BIGINT,
                chat_id BIGINT,
                sender_skins_json TEXT,
                receiver_skins_json TEXT,
                status TEXT DEFAULT 'pending',
                created_at BIGINT,
                completed_at BIGINT
            )
        ''')
        logger.info("✅ Таблиця skin_trades створена")

        # Таблиця історії битв за території
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS territory_battles (
                id SERIAL PRIMARY KEY,
                territory_id INTEGER,
                attacker_guild_id INTEGER,
                defender_guild_id INTEGER,
                attacker_warriors INTEGER,
                defender_warriors INTEGER,
                attacker_loss INTEGER,
                defender_loss INTEGER,
                winner_guild_id INTEGER,
                battle_date BIGINT,
                FOREIGN KEY (territory_id) REFERENCES guild_territories(id) ON DELETE SET NULL
            )
        ''')
        logger.info("✅ Таблиця territory_battles створена")

        # Таблиця приватних казино
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS private_casinos (
                id SERIAL PRIMARY KEY,
                owner_user_id BIGINT,
                chat_id BIGINT,
                name TEXT,
                casino_coins BIGINT DEFAULT 0,
                min_bet BIGINT DEFAULT 10,
                max_bet BIGINT DEFAULT 1000,
                win_chance REAL DEFAULT 0.35,
                created_at BIGINT,
                is_active BOOLEAN DEFAULT TRUE
            )
        ''')
        logger.info("✅ Таблиця private_casinos створена")

        # Таблиця ігор в казино
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS casino_games (
                id SERIAL PRIMARY KEY,
                casino_id INTEGER,
                player_user_id BIGINT,
                bet_amount BIGINT,
                win_amount BIGINT DEFAULT 0,
                is_win BOOLEAN DEFAULT FALSE,
                game_result TEXT,
                played_at BIGINT,
                FOREIGN KEY (casino_id) REFERENCES private_casinos(id) ON DELETE CASCADE
            )
        ''')
        logger.info("✅ Таблиця casino_games створена")

        # Таблиця командних босів гільдій
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS guild_bosses (
                id SERIAL PRIMARY KEY,
                name TEXT,
                level INTEGER DEFAULT 1,
                health BIGINT,
                max_health BIGINT,
                damage BIGINT,
                reward_coins INTEGER,
                reward_xp INTEGER,
                reward_chest_items TEXT,
                owner_guild_id INTEGER,
                is_active BOOLEAN DEFAULT TRUE,
                spawn_date BIGINT,
                defeat_date BIGINT,
                defeated_by_guild_id INTEGER,
                defeat_count INTEGER DEFAULT 0,
                FOREIGN KEY (owner_guild_id) REFERENCES guilds(id) ON DELETE SET NULL
            )
        ''')
        logger.info("✅ Таблиця guild_bosses створена")

        # Таблиця участі в боях з босом
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS guild_boss_participants (
                id SERIAL PRIMARY KEY,
                boss_id INTEGER,
                user_id BIGINT,
                guild_id INTEGER,
                damage_dealt BIGINT DEFAULT 0,
                joined_at BIGINT,
                FOREIGN KEY (boss_id) REFERENCES guild_bosses(id) ON DELETE CASCADE,
                FOREIGN KEY (guild_id) REFERENCES guilds(id) ON DELETE CASCADE
            )
        ''')
        logger.info("✅ Таблиця guild_boss_participants створена")

        # Таблиця скінів
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS skins (
                id SERIAL PRIMARY KEY,
                name TEXT UNIQUE,
                display_name TEXT,
                description TEXT,
                price INTEGER DEFAULT 0,
                rarity TEXT DEFAULT 'common',
                bonus_type TEXT,
                bonus_value INTEGER DEFAULT 0,
                icon TEXT
            )
        ''')
        logger.info("✅ Таблиця skins створена")

        # Таблиця скінів користувача
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_skins (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                chat_id BIGINT,
                skin_id INTEGER,
                equipped BOOLEAN DEFAULT FALSE,
                obtained_at BIGINT,
                FOREIGN KEY (skin_id) REFERENCES skins(id) ON DELETE CASCADE,
                UNIQUE(user_id, chat_id, skin_id)
            )
        ''')
        logger.info("✅ Таблиця user_skins створена")

        # Таблиця босів
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS bosses (
                id SERIAL PRIMARY KEY,
                name TEXT,
                level INTEGER DEFAULT 1,
                health BIGINT,
                max_health BIGINT,
                damage BIGINT,
                reward_coins INTEGER,
                reward_xp INTEGER,
                is_active BOOLEAN DEFAULT TRUE,
                spawn_date BIGINT,
                defeat_date BIGINT,
                defeated_by_user_id BIGINT,
                defeat_count INTEGER DEFAULT 0
            )
        ''')
        logger.info("✅ Таблиця bosses створена")
        
        # Додаємо відсутні колонки якщо їх немає
        try:
            cursor.execute('ALTER TABLE bosses ADD COLUMN IF NOT EXISTS defeat_count INTEGER DEFAULT 0')
            logger.info("✅ Додано колонку defeat_count")
        except Exception as e:
            logger.info(f"ℹ️ defeat_count вже існує: {e}")

        # Таблиця участі в бос-дуелях
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS boss_battle_participants (
                id SERIAL PRIMARY KEY,
                boss_id INTEGER,
                user_id BIGINT,
                chat_id BIGINT,
                damage_dealt BIGINT DEFAULT 0,
                joined_at BIGINT,
                FOREIGN KEY (boss_id) REFERENCES bosses(id) ON DELETE CASCADE
            )
        ''')
        logger.info("✅ Таблиця boss_battle_participants створена")

        # Першого боса додаємо нижче, лише якщо активного боса ще немає

        # Таблиця сезонних івентів
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS seasonal_events (
                id SERIAL PRIMARY KEY,
                name TEXT,
                event_type TEXT,
                start_date BIGINT,
                end_date BIGINT,
                is_active BOOLEAN DEFAULT TRUE,
                special_reward_coins INTEGER DEFAULT 0,
                special_reward_xp INTEGER DEFAULT 0,
                description TEXT
            )
        ''')
        logger.info("✅ Таблиця seasonal_events створена")

        # Таблиця участі в івентах
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS event_participation (
                id SERIAL PRIMARY KEY,
                event_id INTEGER,
                user_id BIGINT,
                chat_id BIGINT,
                progress INTEGER DEFAULT 0,
                completed BOOLEAN DEFAULT FALSE,
                reward_claimed BOOLEAN DEFAULT FALSE,
                participated_at BIGINT,
                FOREIGN KEY (event_id) REFERENCES seasonal_events(id) ON DELETE CASCADE
            )
        ''')
        # Унікальність (event_id, user_id) потрібна для ON CONFLICT у update_event_progress
        cursor.execute('''
            DELETE FROM event_participation a USING event_participation b
            WHERE a.event_id = b.event_id AND a.user_id = b.user_id AND a.id < b.id
        ''')
        cursor.execute('''
            CREATE UNIQUE INDEX IF NOT EXISTS event_participation_event_user_uniq
            ON event_participation (event_id, user_id)
        ''')
        logger.info("✅ Таблиця event_participation створена")

        # Таблиця мов користувачів
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_languages (
                user_id BIGINT PRIMARY KEY,
                language TEXT DEFAULT 'uk',
                username TEXT,
                updated_at BIGINT
            )
        ''')
        logger.info("✅ Таблиця user_languages створена")

        # Таблиця налаштувань бота (для автовайпу та інших глобальних параметрів)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS bot_settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        ''')
        logger.info("✅ Таблиця bot_settings створена")

        # Додаємо колонку username якщо її немає
        try:
            cursor.execute('ALTER TABLE user_languages ADD COLUMN IF NOT EXISTS username TEXT')
            logger.info("✅ Додано колонку username до user_languages")
        except Exception as e:
            logger.warning(f"⚠️ Можливо колонка username вже існує: {e}")

        # Додаємо тестовий івент (якщо не існують)
        now = int(time.time())
        cursor.execute('''
            INSERT INTO seasonal_events (name, event_type, start_date, end_date, is_active, special_reward_coins, special_reward_xp, description)
            SELECT '🎄 Новорічний Івент', 'christmas', %s, %s, TRUE, 100, 50, 'Збері 10 сніжинок та отримай нагороду!'
            WHERE NOT EXISTS (SELECT 1 FROM seasonal_events WHERE event_type = 'christmas')
        ''', seasonal_window('christmas', now))  # Новий рік і Різдво: 1 грудня – 14 січня
        
        cursor.execute('''
            INSERT INTO seasonal_events (name, event_type, start_date, end_date, is_active, special_reward_coins, special_reward_xp, description)
            SELECT '🎃 Хелловін 2026', 'halloween', %s, %s, FALSE, 150, 75, 'Переможи 5 гарбузів-босів!'
            WHERE NOT EXISTS (SELECT 1 FROM seasonal_events WHERE name = '🎃 Хелловін 2026')
        ''', seasonal_window('halloween', now))  # Хелловін: 24 жовтня – 1 листопада
        
        cursor.execute('''
            INSERT INTO seasonal_events (name, event_type, start_date, end_date, is_active, special_reward_coins, special_reward_xp, description)
            SELECT '🐰 Великодній Івент', 'easter', %s, %s, TRUE, 80, 40, 'Знайди 20 великодніх яєць!'
            WHERE NOT EXISTS (SELECT 1 FROM seasonal_events WHERE name = '🐰 Великодній Івент')
        ''', seasonal_window('easter', now))  # Великдень: тиждень до і тиждень після

        cursor.execute('''
            INSERT INTO seasonal_events (name, event_type, start_date, end_date, is_active, special_reward_coins, special_reward_xp, description)
            SELECT '💘 День закоханих хряків', 'valentine', %s, %s, TRUE, 100, 50, 'Збери 14 сердечок і отримай скін «Купідон»!'
            WHERE NOT EXISTS (SELECT 1 FROM seasonal_events WHERE event_type = 'valentine')
        ''', seasonal_window('valentine', now))  # День закоханих: 7–15 лютого
        
        logger.info("✅ Сезонні івенти додано")

        # Додаємо скіни в базу (якщо не існують)
        skins_data = [
            ('classic', '🐷 Класичний', 'Звичайний хряк', 0, 'common', None, 0, '🐷'),
            ('wild', '🐗 Дикий кабан', 'Міцний як дуб', 100, 'rare', 'weight_bonus', 5, '🐗'),
            ('golden', '✨ Золотий', 'Багатий хряк', 500, 'epic', 'luck_bonus', 10, '✨'),
            ('rainbow', '🌈 Веселка', 'Яскравий як мрія', 1000, 'legendary', 'xp_bonus', 15, '🌈'),
            ('merchant', '💰 Купець', 'Майстер торгівлі', 750, 'epic', 'coin_bonus', 10, '💰'),
            ('tycoon', '🏦 Магнат', 'Король бізнесу', 1500, 'legendary', 'coin_bonus', 20, '🏦'),
            ('cyber', '🤖 Кіберхряк', 'Майбутнє вже тут', 2000, 'legendary', 'all_bonus', 20, '🤖'),
            ('royal', '👑 Королівський', 'Для обраних', 5000, 'mythic', 'all_bonus', 30, '👑')
        ]
        
        for skin in skins_data:
            cursor.execute('''
                INSERT INTO skins (name, display_name, description, price, rarity, bonus_type, bonus_value, icon)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (name) DO NOTHING
            ''', skin)
        logger.info("✅ Скіни додано в базу")

        # Додаємо першого боса, лише якщо в базі ще немає жодного боса.
        # Раніше init_db() створював нового боса з повним HP при кожному
        # запуску бота, і бос «скидався» після кожного рестарту.
        now = int(time.time())
        cursor.execute('''
            INSERT INTO bosses (name, level, health, max_health, damage, reward_coins, reward_xp, spawn_date)
            SELECT '🐲 Древній Дракон', 1, 1000, 1000, 50, 500, 250, %s
            WHERE NOT EXISTS (SELECT 1 FROM bosses)
        ''', (now,))
        if cursor.rowcount:
            logger.info("✅ Перший бос додано")

        # Додаємо предмети в магазин (оновлюємо якщо існують)
        shop_items_data = [
            ('vitamins', '🍎 Вітаміни', '+5 кг ваги одразу', 50, 'coins', 'weight_bonus', 5, 0),
            ('trainer', '💪 Тренажер', '+10% до проворності на 24 год', 100, 'coins', 'agility_bonus', 10, 86400),
            ('shield', '🛡️ Щит', 'Наступна програна дуель забирає на 10% ваги менше', 75, 'coins', 'shield', 10, 0),
            ('energy', '⚡ Енергетик', 'Зняти кулдаун з /feed', 50, 'coins', 'remove_cooldown', 0, 0),
            ('spermobak', '🧪 Спермобак', 'Зняти кулдаун з /trachen та /breed', 100, 'coins', 'remove_trachen_cooldown', 0, 0),
            ('pastors_milk', '🥛 Молочко пастора', 'Зняти кулдаун з тренування дітей', 100, 'coins', 'remove_child_train_cooldown', 0, 0),
            ('lucky_charm', '🍀 Підкова', '+5% шанс критичного удару в дуелях на 24 год', 200, 'coins', 'luck_bonus', 5, 86400)
        ]

        for item in shop_items_data:
            cursor.execute('''
                INSERT INTO shop_items (item_id, name, description, price, price_currency, effect_type, effect_value, duration)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (item_id) DO UPDATE SET
                    name = EXCLUDED.name,
                    description = EXCLUDED.description,
                    price = EXCLUDED.price,
                    price_currency = EXCLUDED.price_currency,
                    effect_type = EXCLUDED.effect_type,
                    effect_value = EXCLUDED.effect_value,
                    duration = EXCLUDED.duration
            ''', item)
        conn.commit()
        logger.info("✅ Предмети додано в магазин")

        conn.commit()
        logger.info("✅ База даних ініціалізована")
    except Exception as e:
        logger.error(f"❌ Помилка ініціалізації БД: {e}")
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

# Функції для хряків
def get_hryak_from_db(key):
    """Отримує хряка з БД"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT * FROM hryaky WHERE key = %s', (key,))
        row = cursor.fetchone()
        if not row:
            return None

        return {
            'user_id': int(row[1]) if row[1] else None,
            'chat_id': int(row[2]) if row[2] else None,
            'username': row[3],
            'name': row[4],
            'weight': int(row[5]) if row[5] else 0,
            'last_feed': int(row[6]) if row[6] else 0,
            'feed_count': int(row[7]) if row[7] else 0,
            'max_weight': int(row[8]) if row[8] else 0,
            'created_at': int(row[9]) if row[9] else int(time.time()),
            'has_lost_weight': bool(row[10]) if row[10] is not None else False,
            'max_gain': int(row[11]) if row[11] is not None else 0,
            'max_gains_20': int(row[12]) if row[12] is not None else 0,
            'fed_on_1st': bool(row[13]) if row[13] is not None else False
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання хряка: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def save_hryak_to_db(key, hryak):
    """Зберігає хряка в БД"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO hryaky (key, user_id, chat_id, username, name, weight, last_feed, feed_count, max_weight, created_at, has_lost_weight, max_gain, max_gains_20, fed_on_1st)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (key) DO UPDATE SET
                username = EXCLUDED.username,
                name = EXCLUDED.name,
                weight = EXCLUDED.weight,
                last_feed = EXCLUDED.last_feed,
                feed_count = EXCLUDED.feed_count,
                max_weight = EXCLUDED.max_weight,
                has_lost_weight = EXCLUDED.has_lost_weight,
                max_gain = EXCLUDED.max_gain,
                max_gains_20 = EXCLUDED.max_gains_20,
                fed_on_1st = EXCLUDED.fed_on_1st
        ''', (
            key, int(hryak['user_id']), int(hryak['chat_id']), hryak['username'], hryak['name'],
            int(hryak['weight']), int(hryak['last_feed']), int(hryak['feed_count']), int(hryak['max_weight']),
            int(hryak['created_at']), bool(hryak.get('has_lost_weight', False)), int(hryak.get('max_gain', 0)),
            int(hryak.get('max_gains_20', 0)), bool(hryak.get('fed_on_1st', False))
        ))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка збереження хряка: {e}")
        conn.rollback()
        cursor.close()
        conn.close()
        return

    # Вага за сьогодні для графіка (окремо: збій тут не заважає збереженню хряка)
    try:
        _log_weight(cursor, key, int(hryak['weight']))
        conn.commit()
    except Exception as e:
        logger.warning(f"⚠️ Не вдалося записати вагу в історію: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()


def _kyiv_day(offset_days=0):
    from datetime import datetime, timedelta
    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo('Europe/Kiev'))
    except Exception:
        now = datetime.utcnow() + timedelta(hours=2)
    return (now - timedelta(days=offset_days)).strftime('%Y-%m-%d')


def _log_weight(cursor, key, weight):
    cursor.execute('''
        INSERT INTO pig_weight_log (key, day, weight) VALUES (%s, %s, %s)
        ON CONFLICT (key, day) DO UPDATE SET weight = EXCLUDED.weight
    ''', (key, _kyiv_day(), weight))
    if random.random() < 0.05:
        cursor.execute('DELETE FROM pig_weight_log WHERE key = %s AND day < %s', (key, _kyiv_day(60)))


def get_weight_history(key, days=14):
    """Вага хряка по днях (від старих до нових), до days останніх днів."""
    conn = get_connection()
    if not conn:
        return []
    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT weight FROM (
                SELECT day, weight FROM pig_weight_log WHERE key = %s ORDER BY day DESC LIMIT %s
            ) t ORDER BY day
        ''', (key, days))
        return [int(r[0]) for r in cursor.fetchall()]
    except Exception as e:
        logger.warning(f"⚠️ Не вдалося прочитати історію ваги: {e}")
        conn.rollback()
        return []
    finally:
        cursor.close()
        conn.close()


def get_pig_rank(chat_id, weight):
    """Місце хряка в чаті за вагою: (місце, усього хряків)."""
    conn = get_connection()
    if not conn:
        return None, None
    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT COUNT(*) FILTER (WHERE weight > %s), COUNT(*) FROM hryaky WHERE chat_id = %s
        ''', (int(weight), int(chat_id)))
        greater, total = cursor.fetchone()
        return int(greater) + 1, int(total)
    except Exception as e:
        logger.warning(f"⚠️ Не вдалося порахувати місце хряка: {e}")
        conn.rollback()
        return None, None
    finally:
        cursor.close()
        conn.close()

def load_from_db(hryaky_data, stats_data, warns_data, spam_data, manual_users):
    """Завантажує всі дані з бази в пам'ять"""
    global logger
    import logging
    logger = logging.getLogger(__name__)

    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()

    try:
        # Завантажуємо хряків
        cursor.execute('SELECT key, user_id, chat_id, username, name, weight, last_feed, feed_count, max_weight, created_at, has_lost_weight, max_gain, max_gains_20, fed_on_1st FROM hryaky')
        rows = cursor.fetchall()
        for row in rows:
            key = row[0]
            hryaky_data[key] = {
                'user_id': int(row[1]) if row[1] else None,
                'chat_id': int(row[2]) if row[2] else None,
                'username': row[3],
                'name': row[4],
                'weight': int(row[5]) if row[5] else 0,
                'last_feed': int(row[6]) if row[6] else 0,
                'feed_count': int(row[7]) if row[7] else 0,
                'max_weight': int(row[8]) if row[8] else 0,
                'created_at': int(row[9]) if row[9] else int(time.time()),
                'has_lost_weight': bool(row[10]) if row[10] is not None else False,
                'max_gain': int(row[11]) if row[11] is not None else 0,
                'max_gains_20': int(row[12]) if row[12] is not None else 0,
                'fed_on_1st': bool(row[13]) if row[13] is not None else False
            }
        logger.info(f"📦 Завантажено {len(hryaky_data)} хряків з БД")

        # Завантажуємо статистику
        cursor.execute('SELECT key, user_id, chat_id, username, count, first_message, last_message FROM stats')
        rows = cursor.fetchall()
        for row in rows:
            key = row[0]
            stats_data[key] = {
                'user_id': int(row[1]) if row[1] else None,
                'chat_id': int(row[2]) if row[2] else None,
                'username': row[3],
                'count': int(row[4]) if row[4] else 0,
                'first_message': int(row[5]) if row[5] else 0,
                'last_message': int(row[6]) if row[6] else 0
            }
        logger.info(f"📊 Завантажено {len(stats_data)} записів статистики з БД")

        # Завантажуємо попередження
        cursor.execute('SELECT key, user_id, chat_id, username, warns_json, banned FROM warns')
        rows = cursor.fetchall()
        for row in rows:
            key = row[0]
            warns_data[key] = {
                'user_id': int(row[1]) if row[1] else None,
                'chat_id': int(row[2]) if row[2] else None,
                'username': row[3],
                'warns': json.loads(row[4]) if row[4] else [],
                'banned': bool(row[5])
            }
        logger.info(f"⚠️ Завантажено {len(warns_data)} записів попереджень з БД")

        # Завантажуємо спам
        cursor.execute('SELECT key, messages_json, muted, mute_until FROM spam')
        rows = cursor.fetchall()
        for row in rows:
            key = row[0]
            spam_data[key] = {
                'messages': json.loads(row[1]) if row[1] else [],
                'muted': bool(row[2]),
                'mute_until': int(row[3]) if row[3] else 0
            }
        logger.info(f"🛡️ Завантажено {len(spam_data)} записів спаму з БД")

        # Завантажуємо ручних юзернеймів
        cursor.execute('SELECT key, chat_id, users_json FROM manual_users')
        rows = cursor.fetchall()
        for row in rows:
            key = row[0]
            chat_id = int(row[1]) if row[1] else None
            manual_users[chat_id] = json.loads(row[2]) if row[2] else []
        logger.info(f"👥 Завантажено {len(manual_users)} чатів з ручними юзернеймами")
        
    except Exception as e:
        logger.error(f"❌ Помилка завантаження з БД: {e}")
    finally:
        cursor.close()
        conn.close()

# Функції для статистики — індивідуальне збереження (без JSON файлів)
def save_stats_record(key, user_id, chat_id, username, count, first_message, last_message):
    """Зберігає окремий запис статистики в БД"""
    conn = get_connection()
    if not conn:
        return
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO stats (key, user_id, chat_id, username, count, first_message, last_message)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (key) DO UPDATE SET
                count = EXCLUDED.count,
                last_message = EXCLUDED.last_message,
                username = EXCLUDED.username
        ''', (key, int(user_id), int(chat_id), username, int(count), int(first_message), int(last_message)))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка збереження статистики: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()

def save_stats_batch(stats_data):
    """Масове збереження статистики (для ініціалізації)"""
    conn = get_connection()
    if not conn:
        return
    cursor = conn.cursor()
    try:
        for key, data in stats_data.items():
            cursor.execute('''
                INSERT INTO stats (key, user_id, chat_id, username, count, first_message, last_message)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (key) DO UPDATE SET
                    count = EXCLUDED.count,
                    last_message = EXCLUDED.last_message,
                    username = EXCLUDED.username
            ''', (key, int(data['user_id']), int(data['chat_id']), data['username'],
                  int(data['count']), int(data['first_message']), int(data['last_message'])))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка збереження статистики: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()

# Функції для попереджень — індивідуальне збереження
def save_warns_record(key, user_id, chat_id, username, warns_list, banned):
    """Зберігає окремий запис попереджень в БД"""
    conn = get_connection()
    if not conn:
        return
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO warns (key, user_id, chat_id, username, warns_json, banned)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (key) DO UPDATE SET
                warns_json = EXCLUDED.warns_json,
                banned = EXCLUDED.banned
        ''', (key, int(user_id), int(chat_id), username, json.dumps(warns_list), bool(banned)))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка збереження попереджень: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()

def save_warns_batch(warns_data):
    """Масове збереження попереджень (для ініціалізації)"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    try:
        for key, data in warns_data.items():
            cursor.execute('''
                INSERT INTO warns (key, user_id, chat_id, username, warns_json, banned)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (key) DO UPDATE SET
                    warns_json = EXCLUDED.warns_json,
                    banned = EXCLUDED.banned
            ''', (key, int(data['user_id']), int(data['chat_id']), data['username'],
                  json.dumps(data['warns']), bool(data['banned'])))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка збереження попереджень: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()

# Функції для спаму — індивідуальне збереження
def save_spam_record(key, messages_list, muted, mute_until):
    """Зберігає окремий запис спаму в БД"""
    conn = get_connection()
    if not conn:
        return
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO spam (key, messages_json, muted, mute_until)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (key) DO UPDATE SET
                messages_json = EXCLUDED.messages_json,
                muted = EXCLUDED.muted,
                mute_until = EXCLUDED.mute_until
        ''', (key, json.dumps(messages_list), bool(muted), int(mute_until) if mute_until else None))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка збереження спаму: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()

def save_spam_batch(spam_data):
    """Масове збереження спаму (для ініціалізації)"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    try:
        for key, data in spam_data.items():
            cursor.execute('''
                INSERT INTO spam (key, messages_json, muted, mute_until)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (key) DO UPDATE SET
                    messages_json = EXCLUDED.messages_json,
                    muted = EXCLUDED.muted,
                    mute_until = EXCLUDED.mute_until
            ''', (key, json.dumps(data['messages']), bool(data['muted']), int(data['mute_until']) if data.get('mute_until') else None))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка збереження спаму: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()

# Функції для ручних юзернеймів
def save_manual_users_to_db(manual_users):
    """Зберігає ручних юзернеймів в БД"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    try:
        for chat_id, users in manual_users.items():
            key = f"manual_{chat_id}"
            cursor.execute('''
                INSERT INTO manual_users (key, chat_id, users_json)
                VALUES (%s, %s, %s)
                ON CONFLICT (key) DO UPDATE SET
                    users_json = EXCLUDED.users_json
            ''', (key, int(chat_id), json.dumps(users)))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка збереження юзернеймів: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()


# ============================================
# ФУНКЦІЇ ДЛЯ ВАЛЮТИ (МОНЕТИ/XP)
# ============================================

def get_user_currency(user_id, chat_id):
    """Отримує валюту користувача"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT coins, xp, level FROM user_currencies WHERE user_id = %s AND chat_id = %s', (user_id, chat_id))
        row = cursor.fetchone()
        if not row:
            # Створюємо новий запис
            cursor.execute('INSERT INTO user_currencies (user_id, chat_id, coins, xp, level) VALUES (%s, %s, 0, 0, 1) ON CONFLICT DO NOTHING', (user_id, chat_id))
            conn.commit()
            return {'coins': 0, 'xp': 0, 'level': 1}
        return {'coins': int(row[0]), 'xp': int(row[1]), 'level': int(row[2])}
    except Exception as e:
        logger.error(f"❌ Помилка отримання валюти: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def update_user_currency(user_id, chat_id, coins=None, xp=None, level=None):
    """Оновлює валюту користувача"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    try:
        current = get_user_currency(user_id, chat_id)
        if not current:
            return

        new_coins = coins if coins is not None else current['coins']
        new_xp = xp if xp is not None else current['xp']
        new_level = level if level is not None else current['level']

        cursor.execute('''
            INSERT INTO user_currencies (user_id, chat_id, coins, xp, level)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (user_id, chat_id) DO UPDATE SET
                coins = EXCLUDED.coins,
                xp = EXCLUDED.xp,
                level = EXCLUDED.level
        ''', (user_id, chat_id, new_coins, new_xp, new_level))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка оновлення валюти: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()

def add_coins(user_id, chat_id, amount, apply_skin_bonus=True):
    """Додає монети з урахуванням бонусів від скінів.

    Одним запитом (coins = coins + X): дві нагороди одночасно більше не губляться."""
    total_bonus = 0
    if apply_skin_bonus:
        # coin_bonus уже включає all_bonus
        total_bonus = get_skin_bonus(user_id, chat_id, 'coin_bonus')
    final_amount = int(amount)
    if total_bonus > 0 and amount > 0:
        final_amount = amount + int(amount * total_bonus / 100)

    _q('''
        INSERT INTO user_currencies (user_id, chat_id, coins, xp, level)
        VALUES (%s, %s, GREATEST(0, %s), 0, 1)
        ON CONFLICT (user_id, chat_id) DO UPDATE SET
            coins = GREATEST(0, user_currencies.coins + %s)
    ''', (user_id, chat_id, final_amount, final_amount))
    if final_amount:
        _coin_flow(_caller_name(), final_amount if final_amount > 0 else 0,
                   -final_amount if final_amount < 0 else 0)
    return final_amount

def add_xp(user_id, chat_id, amount, apply_skin_bonus=True):
    """Додає XP з урахуванням бонусів від скінів. Рівень кожні 100 XP, одним запитом."""
    total_bonus = 0
    if apply_skin_bonus:
        # xp_bonus уже включає all_bonus
        total_bonus = get_skin_bonus(user_id, chat_id, 'xp_bonus')
    final_amount = int(amount)
    if total_bonus > 0 and amount > 0:
        final_amount = amount + int(amount * total_bonus / 100)

    _q('''
        INSERT INTO user_currencies (user_id, chat_id, coins, xp, level)
        VALUES (%s, %s, 0, MOD(GREATEST(0, %s), 100), 1 + GREATEST(0, %s) / 100)
        ON CONFLICT (user_id, chat_id) DO UPDATE SET
            level = user_currencies.level + (user_currencies.xp + %s) / 100,
            xp = MOD(user_currencies.xp + %s, 100)
    ''', (user_id, chat_id, final_amount, final_amount, max(0, final_amount), max(0, final_amount)))
    return final_amount


# ============================================
# ФУНКЦІЇ ДЛЯ КРИПТО-МОНЕТ (TON)
# ============================================

CONVERSION_RATE = 1000  # 1000 game coins = 1 CRYPTO
MIN_CONVERT = 10000  # 10,000 game coins (10 CRYPTO)
MAX_DAILY_WITHDRAW = 100000  # 100,000 game coins (100 CRYPTO)

def get_crypto_balance(user_id, chat_id):
    """Отримує крипто-баланс користувача"""
    conn = get_connection()
    if not conn:
        return 0

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT crypto_coins FROM user_currencies WHERE user_id = %s AND chat_id = %s', (user_id, chat_id))
        row = cursor.fetchone()
        return int(row[0]) if row else 0
    except Exception as e:
        logger.error(f"❌ Помилка отримання crypto балансу: {e}")
        return 0
    finally:
        cursor.close()
        conn.close()

def convert_game_to_crypto(user_id, chat_id, game_coins):
    """Конвертує ігрові монети в крипто"""
    if game_coins < MIN_CONVERT:
        return {'success': False, 'message': f'Мінімум для конвертації: {MIN_CONVERT} монет'}
    
    crypto_amount = game_coins // CONVERSION_RATE
    
    conn = get_connection()
    if not conn:
        return {'success': False, 'message': 'Помилка БД'}

    cursor = conn.cursor()
    try:
        # Перевіряємо баланс
        cursor.execute('SELECT coins, crypto_coins FROM user_currencies WHERE user_id = %s AND chat_id = %s', (user_id, chat_id))
        row = cursor.fetchone()
        
        if not row or row[0] < game_coins:
            return {'success': False, 'message': 'Недостатньо монет'}
        
        # Конвертуємо
        new_game_coins = row[0] - game_coins
        new_crypto = (row[1] if row[1] else 0) + crypto_amount
        
        cursor.execute('''
            UPDATE user_currencies 
            SET coins = %s, crypto_coins = %s, total_converted = COALESCE(total_converted, 0) + %s
            WHERE user_id = %s AND chat_id = %s
        ''', (new_game_coins, new_crypto, game_coins, user_id, chat_id))
        
        conn.commit()
        return {
            'success': True,
            'game_coins_deducted': game_coins,
            'crypto_received': crypto_amount,
            'new_crypto_balance': new_crypto
        }
    except Exception as e:
        logger.error(f"❌ Помилка конвертації: {e}")
        conn.rollback()
        return {'success': False, 'message': f'Помилка: {str(e)}'}
    finally:
        cursor.close()
        conn.close()

def get_conversion_info(user_id, chat_id):
    """Отримує інформацію про конвертацію"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT coins, crypto_coins, total_converted, last_withdrawal 
            FROM user_currencies 
            WHERE user_id = %s AND chat_id = %s
        ''', (user_id, chat_id))
        row = cursor.fetchone()
        
        if not row:
            return {
                'game_coins': 0,
                'crypto_coins': 0,
                'total_converted': 0,
                'last_withdrawal': 0
            }
        
        return {
            'game_coins': row[0] if row[0] else 0,
            'crypto_coins': row[1] if row[1] else 0,
            'total_converted': row[2] if row[2] else 0,
            'last_withdrawal': row[3] if row[3] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання інформації: {e}")
        return None
    finally:
        cursor.close()
        conn.close()


# ============================================
# ФУНКЦІЇ ДЛЯ КРИПТО-ТРАНЗАКЦІЙ
# ============================================

def record_crypto_transaction(user_id, chat_id, tx_type, amount, wallet_address='', tx_hash=''):
    """Записує крипто-транзакцію в БД"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO crypto_transactions 
            (user_id, chat_id, transaction_type, amount, wallet_address, status, tx_hash, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ''', (user_id, chat_id, tx_type, amount, wallet_address, 'pending', tx_hash, now))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка запису транзакції: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def update_transaction_status(tx_id, status, tx_hash=''):
    """Оновлює статус транзакції"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        if tx_hash:
            cursor.execute('''
                UPDATE crypto_transactions 
                SET status = %s, tx_hash = %s, completed_at = %s
                WHERE id = %s
            ''', (status, tx_hash, int(time.time()), tx_id))
        else:
            cursor.execute('''
                UPDATE crypto_transactions 
                SET status = %s, completed_at = %s
                WHERE id = %s
            ''', (status, int(time.time()), tx_id))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка оновлення транзакції: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def get_user_transactions(user_id, chat_id, limit=20):
    """Отримує історію транзакцій користувача"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM crypto_transactions 
            WHERE user_id = %s AND chat_id = %s
            ORDER BY created_at DESC
            LIMIT %s
        ''', (user_id, chat_id, limit))
        rows = cursor.fetchall()
        
        transactions = []
        for row in rows:
            transactions.append({
                'id': int(row[0]),
                'user_id': int(row[1]),
                'chat_id': int(row[2]),
                'transaction_type': row[3],
                'amount': int(row[4]) if row[4] else 0,
                'wallet_address': row[5],
                'status': row[6],
                'tx_hash': row[7],
                'created_at': int(row[8]) if row[8] else 0,
                'completed_at': int(row[9]) if row[9] else 0
            })
        return transactions
    except Exception as e:
        logger.error(f"❌ Помилка отримання транзакцій: {e}")
        return []
    finally:
        cursor.close()
        conn.close()


# ============================================
# ФУНКЦІЇ ДЛЯ ТРЕЙДІВ
# ============================================

def create_trade(sender_id, receiver_id, chat_id, coins_offered):
    """Створює трейд"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO trades (sender_id, receiver_id, chat_id, coins_offered, status, created_at)
            VALUES (%s, %s, %s, %s, 'pending', %s)
            RETURNING id
        ''', (sender_id, receiver_id, chat_id, coins_offered, now))
        trade_id = cursor.fetchone()[0]
        conn.commit()
        return trade_id
    except Exception as e:
        logger.error(f"❌ Помилка створення трейду: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()

def accept_trade(trade_id, sender_id, receiver_id, chat_id):
    """Приймає трейд (отримувач приймає трейд від відправника)"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        # Отримуємо трейд
        cursor.execute('SELECT * FROM trades WHERE id = %s', (trade_id,))
        trade = cursor.fetchone()

        if not trade:
            logger.error(f"❌ Трейд {trade_id} не знайдено!")
            return False

        coins = int(trade[4]) if trade[4] else 0
        trade_sender_id = int(trade[1])  # Отримуємо реальний ID відправника з трейду

        # Перевіряємо баланс ВІДПРАВНИКА (той хто створив трейд)
        cursor.execute('SELECT coins FROM user_currencies WHERE user_id = %s AND chat_id = %s', (trade_sender_id, chat_id))
        sender_row = cursor.fetchone()

        if not sender_row or sender_row[0] < coins:
            logger.error(f"❌ У відправника (ID {trade_sender_id}) недостатньо монет! Є: {sender_row[0] if sender_row else 0}, потрібно: {coins}")
            return False

        # Переказ монет: від відправника до отримувача
        cursor.execute('UPDATE user_currencies SET coins = coins - %s WHERE user_id = %s AND chat_id = %s',
                      (coins, trade_sender_id, chat_id))
        cursor.execute('UPDATE user_currencies SET coins = coins + %s WHERE user_id = %s AND chat_id = %s',
                      (coins, receiver_id, chat_id))

        # Оновлюємо статус трейду
        cursor.execute('''
            UPDATE trades
            SET status = 'completed', completed_at = %s
            WHERE id = %s
        ''', (int(time.time()), trade_id))

        conn.commit()
        logger.info(f"✅ Трейд {trade_id} виконано: {trade_sender_id} -> {receiver_id}, сума: {coins} монет")
        return True
    except Exception as e:
        logger.error(f"❌ Помилка прийняття трейду: {e}", exc_info=True)
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def cancel_trade(trade_id):
    """Скасовує трейд"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE trades SET status = 'cancelled' WHERE id = %s
        ''', (trade_id,))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка скасування трейду: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def get_pending_trades(user_id, chat_id):
    """Отримує активні трейди для користувача"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM trades 
            WHERE receiver_id = %s AND chat_id = %s AND status = 'pending'
            ORDER BY created_at DESC
        ''', (user_id, chat_id))
        rows = cursor.fetchall()
        
        trades = []
        for row in rows:
            trades.append({
                'id': int(row[0]),
                'sender_id': int(row[1]),
                'receiver_id': int(row[2]),
                'chat_id': int(row[3]),
                'coins_offered': int(row[4]) if row[4] else 0,
                'status': row[5],
                'created_at': int(row[6]) if row[6] else 0,
                'completed_at': int(row[7]) if row[7] else 0
            })
        return trades
    except Exception as e:
        logger.error(f"❌ Помилка отримання трейдів: {e}")
        return []
    finally:
        cursor.close()
        conn.close()


# ============================================
# ФУНКЦІЇ ДЛЯ КВІЗУ
# ============================================

def get_user_quiz_progress(user_id, chat_id):
    """Отримує прогрес квізу користувача"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        # Питання за сьогодні (день за Києвом, як у квестів)
        today_start = kyiv_day_start()
        
        cursor.execute('''
            SELECT question_id, correct FROM quiz_progress 
            WHERE user_id = %s AND chat_id = %s AND answered_at >= %s
        ''', (user_id, chat_id, today_start))
        rows = cursor.fetchall()
        
        progress = []
        for row in rows:
            progress.append({
                'question_id': int(row[0]),
                'correct': bool(row[1])
            })
        return progress
    except Exception as e:
        logger.error(f"❌ Помилка отримання прогресу квізу: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def record_quiz_answer(user_id, chat_id, question_id, correct):
    """Записує відповідь на питання квізу"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO quiz_progress (user_id, chat_id, question_id, answered_at, correct)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (user_id, chat_id, question_id) DO UPDATE SET
                answered_at = EXCLUDED.answered_at,
                correct = EXCLUDED.correct
        ''', (user_id, chat_id, question_id, now, correct))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка запису відповіді квізу: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def get_quiz_stats(user_id, chat_id):
    """Отримує статистику квізу користувача"""
    conn = get_connection()
    if not conn:
        return {'total': 0, 'correct': 0, 'today': 0}

    cursor = conn.cursor()
    try:
        # Всього відповідей
        cursor.execute('''
            SELECT COUNT(*), SUM(CASE WHEN correct THEN 1 ELSE 0 END)
            FROM quiz_progress WHERE user_id = %s AND chat_id = %s
        ''', (user_id, chat_id))
        row = cursor.fetchone()
        
        total = int(row[0]) if row[0] else 0
        correct = int(row[1]) if row[1] else 0
        
        # Сьогодні (день за Києвом)
        today_start = kyiv_day_start()
        cursor.execute('''
            SELECT COUNT(*) FROM quiz_progress 
            WHERE user_id = %s AND chat_id = %s AND answered_at >= %s
        ''', (user_id, chat_id, today_start))
        today = cursor.fetchone()[0]
        
        return {'total': total, 'correct': correct, 'today': today}
    except Exception as e:
        logger.error(f"❌ Помилка отримання статистики квізу: {e}")
        return {'total': 0, 'correct': 0, 'today': 0}
    finally:
        cursor.close()
        conn.close()


# ============================================
# ФУНКЦІЇ ДЛЯ ЩОДЕННИХ КВЕСТІВ
# ============================================

def _quest_today():
    """Сьогоднішня дата за Києвом: щоденні квести оновлюються опівночі за київським часом."""
    import datetime as _dt
    try:
        from zoneinfo import ZoneInfo
        return _dt.datetime.now(ZoneInfo('Europe/Kiev')).date()
    except Exception:
        return (_dt.datetime.utcnow() + _dt.timedelta(hours=2)).date()


def get_daily_quests(user_id, chat_id):
    """Отримує сьогоднішні квести користувача.

    Записи з минулих днів не повертаються, тож кожного дня квести починаються з нуля
    і нагороду знову можна забрати.
    """
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        today = _quest_today()
        cursor.execute('SELECT quest_id, progress, target, completed, claimed, reset_date FROM daily_quests WHERE user_id = %s AND chat_id = %s', (user_id, chat_id))
        rows = cursor.fetchall()
        quests = []
        for row in rows:
            if row[5] is None or str(row[5]) != today.isoformat():
                continue  # квест з минулого дня, сьогодні він новий
            quests.append({
                'quest_id': row[0],
                'progress': int(row[1]),
                'target': int(row[2]),
                'completed': bool(row[3]),
                'claimed': bool(row[4]),
                'reset_date': row[5]
            })
        return quests
    except Exception as e:
        logger.error(f"❌ Помилка отримання квестів: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def update_daily_quest(user_id, chat_id, quest_id, progress, target, completed=False, claimed=False):
    """Оновлює прогрес квесту"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    try:
        today = _quest_today()
        # Забрана сьогодні нагорода лишається забраною: раніше кожне нове оновлення
        # прогресу скидало claimed, і ту саму нагороду можна було забирати знову й знову.
        cursor.execute('''
            INSERT INTO daily_quests (user_id, chat_id, quest_id, progress, target, completed, claimed, reset_date)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id, chat_id, quest_id) DO UPDATE SET
                progress = EXCLUDED.progress,
                target = EXCLUDED.target,
                completed = EXCLUDED.completed,
                claimed = CASE WHEN daily_quests.reset_date = EXCLUDED.reset_date
                               THEN (daily_quests.claimed OR EXCLUDED.claimed)
                               ELSE EXCLUDED.claimed END,
                reset_date = EXCLUDED.reset_date
        ''', (user_id, chat_id, quest_id, progress, target, completed, claimed, today))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка оновлення квесту: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()

def claim_daily_quest(user_id, chat_id, quest_id):
    """Позначає нагороду за сьогоднішній квест забраною.

    Повертає True лише тому виклику, який справді забрав нагороду: два швидкі
    /questclaim поспіль не дадуть нагороду двічі.
    """
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE daily_quests SET claimed = TRUE
            WHERE user_id = %s AND chat_id = %s AND quest_id = %s
              AND completed AND NOT claimed AND reset_date = %s
            RETURNING quest_id
        ''', (user_id, chat_id, quest_id, _quest_today()))
        ok = cursor.fetchone() is not None
        conn.commit()
        return ok
    except Exception as e:
        logger.error(f"❌ Помилка отримання нагороди за квест: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def reset_daily_quests(user_id, chat_id):
    """Скидає всі квести користувача"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    try:
        today = time.strftime('%Y-%m-%d')
        cursor.execute('UPDATE daily_quests SET progress = 0, completed = FALSE, claimed = FALSE, reset_date = %s WHERE user_id = %s AND chat_id = %s', (today, user_id, chat_id))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка скидання квестів: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()


# ============================================
# ФУНКЦІЇ ДЛЯ ЛОТЕРЕЇ
# ============================================

def get_lottery(chat_id):
    """Отримує дані лотереї"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT jackpot, last_draw, participants_json FROM lottery WHERE chat_id = %s ORDER BY id DESC LIMIT 1', (chat_id,))
        row = cursor.fetchone()
        if not row:
            # Створюємо нову лотерею
            cursor.execute('INSERT INTO lottery (chat_id, jackpot, last_draw, participants_json) VALUES (%s, 1000, 0, %s)', (chat_id, '[]'))
            conn.commit()
            return {'jackpot': 1000, 'last_draw': 0, 'participants': []}
        return {'jackpot': int(row[0]), 'last_draw': int(row[1]), 'participants': json.loads(row[2]) if row[2] else []}
    except Exception as e:
        logger.error(f"❌ Помилка отримання лотереї: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def update_lottery(chat_id, jackpot, last_draw, participants):
    """Оновлює дані лотереї"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    try:
        # У таблиці немає унікального ключа на chat_id, тому ON CONFLICT тут не працює:
        # оновлюємо останній запис чату, а якщо його ще немає, створюємо.
        cursor.execute('''
            UPDATE lottery SET jackpot = %s, last_draw = %s, participants_json = %s
            WHERE id = (SELECT id FROM lottery WHERE chat_id = %s ORDER BY id DESC LIMIT 1)
        ''', (jackpot, last_draw, json.dumps(participants), chat_id))
        if cursor.rowcount == 0:
            cursor.execute(
                'INSERT INTO lottery (chat_id, jackpot, last_draw, participants_json) VALUES (%s, %s, %s, %s)',
                (chat_id, jackpot, last_draw, json.dumps(participants)))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка оновлення лотереї: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()


# ============================================
# ФУНКЦІЇ ДЛЯ КОМАНДНИХ ДУЕЛЕЙ
# ============================================

def get_team_duel(duel_id):
    """Отримує дані дуелі"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT chat_id, team1_json, team2_json, status, created_at, started_at, finished_at, winner_team FROM team_duels WHERE duel_id = %s', (duel_id,))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'duel_id': duel_id,
            'chat_id': int(row[0]),
            'team1': json.loads(row[1]) if row[1] else [],
            'team2': json.loads(row[2]) if row[2] else [],
            'status': row[3],
            'created_at': int(row[4]),
            'started_at': int(row[5]) if row[5] else None,
            'finished_at': int(row[6]) if row[6] else None,
            'winner_team': int(row[7]) if row[7] else None
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання дуелі: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def create_team_duel(duel_id, chat_id, team1, team2, status='waiting'):
    """Створює нову дуель"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO team_duels (duel_id, chat_id, team1_json, team2_json, status, created_at)
            VALUES (%s, %s, %s, %s, %s, %s)
        ''', (duel_id, chat_id, json.dumps(team1), json.dumps(team2), status, now))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка створення дуелі: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()

def update_team_duel_status(duel_id, status, winner_team=None):
    """Оновлює статус дуелі"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    try:
        now = int(time.time())
        if status == 'started':
            cursor.execute('UPDATE team_duels SET status = %s, started_at = %s WHERE duel_id = %s', (status, now, duel_id))
        elif status == 'finished':
            cursor.execute('UPDATE team_duels SET status = %s, finished_at = %s, winner_team = %s WHERE duel_id = %s', (status, now, winner_team, duel_id))
        else:
            cursor.execute('UPDATE team_duels SET status = %s WHERE duel_id = %s', (status, duel_id))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка оновлення дуелі: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()


# ============================================
# ФУНКЦІЇ ДЛЯ ЩОДЕННОГО БОНУСУ
# ============================================

def get_daily_bonus(user_id, chat_id):
    """Отримує дані щоденного бонусу"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT last_claim, streak FROM daily_bonus WHERE user_id = %s AND chat_id = %s', (user_id, chat_id))
        row = cursor.fetchone()
        if not row:
            cursor.execute('INSERT INTO daily_bonus (user_id, chat_id, last_claim, streak) VALUES (%s, %s, 0, 0)', (user_id, chat_id))
            conn.commit()
            return {'last_claim': 0, 'streak': 0}
        return {'last_claim': int(row[0]), 'streak': int(row[1])}
    except Exception as e:
        logger.error(f"❌ Помилка отримання бонусу: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def update_daily_bonus(user_id, chat_id, last_claim, streak):
    """Оновлює дані щоденного бонусу"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO daily_bonus (user_id, chat_id, last_claim, streak)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (user_id, chat_id) DO UPDATE SET
                last_claim = EXCLUDED.last_claim,
                streak = EXCLUDED.streak
        ''', (user_id, chat_id, last_claim, streak))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка оновлення бонусу: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()


# ============================================
# ФУНКЦІЇ ДЛЯ СТАТИСТИКИ КОРИСТУВАЧА
# ============================================

def get_user_stats(user_id, chat_id):
    """Отримує статистику користувача"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT duels_won, duels_lost, quests_completed, total_weight_gained, casino_wins, casino_losses, last_duel FROM user_stats WHERE user_id = %s AND chat_id = %s', (user_id, chat_id))
        row = cursor.fetchone()
        if not row:
            cursor.execute('INSERT INTO user_stats (user_id, chat_id) VALUES (%s, %s) ON CONFLICT DO NOTHING', (user_id, chat_id))
            conn.commit()
            return {'duels_won': 0, 'duels_lost': 0, 'quests_completed': 0, 'total_weight_gained': 0, 'casino_wins': 0, 'casino_losses': 0, 'last_duel': 0}
        return {
            'duels_won': int(row[0]),
            'duels_lost': int(row[1]),
            'quests_completed': int(row[2]),
            'total_weight_gained': int(row[3]),
            'casino_wins': int(row[4]),
            'casino_losses': int(row[5]),
            'last_duel': int(row[6]) if row[6] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання статистики: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def update_user_stats(user_id, chat_id, stats):
    """Оновлює статистику користувача"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    try:
        # Перевіряємо чи є last_duel в stats
        if 'last_duel' in stats:
            cursor.execute('''
                INSERT INTO user_stats (user_id, chat_id, duels_won, duels_lost, quests_completed, total_weight_gained, casino_wins, casino_losses, last_duel)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, chat_id) DO UPDATE SET
                    duels_won = EXCLUDED.duels_won,
                    duels_lost = EXCLUDED.duels_lost,
                    quests_completed = EXCLUDED.quests_completed,
                    total_weight_gained = EXCLUDED.total_weight_gained,
                    casino_wins = EXCLUDED.casino_wins,
                    casino_losses = EXCLUDED.casino_losses,
                    last_duel = EXCLUDED.last_duel
            ''', (user_id, chat_id, stats.get('duels_won', 0), stats.get('duels_lost', 0),
                  stats.get('quests_completed', 0), stats.get('total_weight_gained', 0),
                  stats.get('casino_wins', 0), stats.get('casino_losses', 0),
                  stats.get('last_duel', 0)))
        else:
            cursor.execute('''
                INSERT INTO user_stats (user_id, chat_id, duels_won, duels_lost, quests_completed, total_weight_gained, casino_wins, casino_losses)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, chat_id) DO UPDATE SET
                    duels_won = EXCLUDED.duels_won,
                    duels_lost = EXCLUDED.duels_lost,
                    quests_completed = EXCLUDED.quests_completed,
                    total_weight_gained = EXCLUDED.total_weight_gained,
                    casino_wins = EXCLUDED.casino_wins,
                    casino_losses = EXCLUDED.casino_losses
            ''', (user_id, chat_id, stats.get('duels_won', 0), stats.get('duels_lost', 0),
                  stats.get('quests_completed', 0), stats.get('total_weight_gained', 0),
                  stats.get('casino_wins', 0), stats.get('casino_losses', 0)))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка оновлення статистики: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()

def increment_user_stat(user_id, chat_id, stat_name, amount=1):
    """Збільшує статистику на значення"""
    stats = get_user_stats(user_id, chat_id)
    if stats:
        stats[stat_name] = stats.get(stat_name, 0) + amount
        update_user_stats(user_id, chat_id, stats)

def update_casino_quest(user_id, chat_id, is_win):
    """Оновлює квести казино"""
    quests = get_daily_quests(user_id, chat_id)
    quest_progress = {q['quest_id']: q for q in quests}
    
    # Квест: виграти в казино (потрібно 3 перемоги)
    if is_win:
        casino_quest = quest_progress.get('casino_wins', {'progress': 0, 'target': 3})
        new_progress = min(casino_quest['progress'] + 1, 3)
        completed = new_progress >= 3
        update_daily_quest(user_id, chat_id, 'casino_wins', new_progress, 3, completed=completed)


# ============================================
# ФУНКЦІЇ ДЛЯ МАГАЗИНУ
# ============================================

def get_shop_items():
    """Отримує всі предмети магазину"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT item_id, name, description, price, price_currency, effect_type, effect_value, duration FROM shop_items')
        rows = cursor.fetchall()
        items = []
        for row in rows:
            items.append({
                'item_id': row[0],
                'name': row[1],
                'description': row[2],
                'price': int(row[3]),
                'price_currency': row[4],
                'effect_type': row[5],
                'effect_value': int(row[6]),
                'duration': int(row[7])
            })
        return items
    except Exception as e:
        logger.error(f"❌ Помилка отримання магазину: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def get_item(item_id):
    """Отримує предмет за ID"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT item_id, name, description, price, price_currency, effect_type, effect_value, duration FROM shop_items WHERE item_id = %s', (item_id,))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'item_id': row[0],
            'name': row[1],
            'description': row[2],
            'price': int(row[3]),
            'price_currency': row[4],
            'effect_type': row[5],
            'effect_value': int(row[6]),
            'duration': int(row[7])
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання предмету: {e}")
        return None
    finally:
        cursor.close()
        conn.close()


# ============================================
# ФУНКЦІЇ ДЛЯ ІНВЕНТАРЮ
# ============================================

def add_to_inventory(user_id, chat_id, item_id, quantity=1, duration=0):
    """Додає предмет в інвентар"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    try:
        now = int(time.time())
        expires_at = now + duration if duration > 0 else None
        cursor.execute('''
            INSERT INTO user_inventory (user_id, chat_id, item_id, quantity, expires_at)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (user_id, chat_id, item_id) DO UPDATE SET
                quantity = user_inventory.quantity + EXCLUDED.quantity,
                expires_at = EXCLUDED.expires_at
        ''', (user_id, chat_id, item_id, quantity, expires_at))
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка додавання до інвентарю: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()

def remove_from_inventory(user_id, chat_id, item_id, quantity=1):
    """Видаляє предмет з інвентарю"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT quantity FROM user_inventory WHERE user_id = %s AND chat_id = %s AND item_id = %s', (user_id, chat_id, item_id))
        row = cursor.fetchone()
        if row and row[0] >= quantity:
            if row[0] == quantity:
                cursor.execute('DELETE FROM user_inventory WHERE user_id = %s AND chat_id = %s AND item_id = %s', (user_id, chat_id, item_id))
            else:
                cursor.execute('UPDATE user_inventory SET quantity = quantity - %s WHERE user_id = %s AND chat_id = %s AND item_id = %s', (quantity, user_id, chat_id, item_id))
            conn.commit()
            return True
        return False
    except Exception as e:
        logger.error(f"❌ Помилка видалення з інвентарю: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def has_item(user_id, chat_id, item_id):
    """Перевіряє наявність предмету"""
    inventory = get_user_inventory(user_id, chat_id)
    for item in inventory:
        if item['item_id'] == item_id and item['quantity'] > 0:
            return True
    return False

def get_item_effect(user_id, chat_id, effect_type):
    """Отримує ефект предмету"""
    inventory = get_user_inventory(user_id, chat_id)
    items = get_shop_items()
    total_effect = 0
    now = int(time.time())

    for inv_item in inventory:
        if inv_item['expires_at'] is None or inv_item['expires_at'] > now:
            for item in items:
                if item['item_id'] == inv_item['item_id'] and item['effect_type'] == effect_type:
                    total_effect += item['effect_value'] * inv_item['quantity']

    return total_effect


# ============================================
# ФУНКЦІЇ ДЛЯ ТРАХЕНЗЕБІТЕНУ (СПАРЮВАННЯ)
# ============================================

def get_trachen_stats(user_id, chat_id):
    """Отримує статистику трахензебітену користувача"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT 
                COUNT(*) as total_times,
                COUNT(DISTINCT partner_user_id) as unique_partners,
                SUM(weight_change) as total_weight_change
            FROM trachenzebiten 
            WHERE user_id = %s AND chat_id = %s
        ''', (user_id, chat_id))
        row = cursor.fetchone()
        if not row:
            return {'total_times': 0, 'unique_partners': 0, 'total_weight_change': 0}
        return {
            'total_times': int(row[0]) if row[0] else 0,
            'unique_partners': int(row[1]) if row[1] else 0,
            'total_weight_change': int(row[2]) if row[2] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання статистики трахензебітену: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def get_last_trachen_time(user_id, chat_id):
    """Отримує час останнього трахензебітену"""
    conn = get_connection()
    if not conn:
        return 0

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT created_at FROM trachenzebiten WHERE user_id = %s AND chat_id = %s ORDER BY id DESC LIMIT 1', (user_id, chat_id))
        row = cursor.fetchone()
        if not row:
            return 0
        return int(row[0])
    except Exception as e:
        logger.error(f"❌ Помилка отримання часу трахензебітену: {e}")
        return 0
    finally:
        cursor.close()
        conn.close()

def add_trachen_record(user_id, chat_id, partner_user_id, partner_hryak_name, weight_change, energy_used=10):
    """Додає запис про трахензебітен"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO trachenzebiten (user_id, chat_id, partner_user_id, partner_hryak_name, weight_change, energy_used, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        ''', (user_id, chat_id, partner_user_id, partner_hryak_name, weight_change, energy_used, int(time.time())))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка додавання запису трахензебітену: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def get_pregnancy(user_id, chat_id):
    """Отримує вагітність користувача"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM pregnancies 
            WHERE user_id = %s AND chat_id = %s AND is_pregnant = TRUE 
            ORDER BY id DESC LIMIT 1
        ''', (user_id, chat_id))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': int(row[0]),
            'user_id': int(row[1]),
            'chat_id': int(row[2]),
            'father_user_id': int(row[3]),
            'father_hryak_name': row[4],
            'mother_hryak_name': row[5],
            'is_pregnant': bool(row[6]),
            'pregnancy_start': int(row[7]) if row[7] else 0,
            'due_date': int(row[8]) if row[8] else 0,
            'children_count': int(row[9]) if row[9] else 0,
            'claimed': bool(row[10])
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання вагітності: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def create_pregnancy(user_id, chat_id, father_user_id, father_hryak_name, mother_hryak_name, children_count=1):
    """Створює вагітність"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        due_date = now + (10 * 60)  # 10 хвилин для тестування (можна змінити на 24*60*60 для 24 годин)
        cursor.execute('''
            INSERT INTO pregnancies (user_id, chat_id, father_user_id, father_hryak_name, mother_hryak_name, pregnancy_start, due_date, children_count, is_pregnant, claimed)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE, FALSE)
        ''', (user_id, chat_id, father_user_id, father_hryak_name, mother_hryak_name, now, due_date, children_count))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка створення вагітності: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def claim_pregnancy(pregnancy_id):
    """Позначає вагітність як виконану"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('UPDATE pregnancies SET is_pregnant = FALSE, claimed = TRUE WHERE id = %s', (pregnancy_id,))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка оновлення вагітності: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def get_children(user_id, chat_id):
    """Отримує всіх дітей користувача (включаючи співвласників)"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM children
            WHERE (user_id = %s OR co_owner_id = %s OR mother_user_id = %s OR father_user_id = %s) AND chat_id = %s
            ORDER BY born_at DESC
        ''', (user_id, user_id, user_id, user_id, chat_id))
        rows = cursor.fetchall()
        children = []
        for row in rows:
            children.append({
                'id': int(row[0]),
                'user_id': int(row[1]),
                'chat_id': int(row[2]),
                'father_user_id': int(row[3]),
                'mother_user_id': int(row[4]),
                'name': row[5],
                'weight': int(row[6]) if row[6] else 0,
                'inherited_trait': row[7],
                'born_at': int(row[8]) if row[8] else 0,
                'gene_rarity': row[9] if len(row) > 9 else 'C',
                'bonus_type': row[10] if len(row) > 10 else None,
                'bonus_value': int(row[11]) if len(row) > 11 else 0,
                'color_type': row[12] if len(row) > 12 else 'normal',
                'co_owner_id': int(row[13]) if len(row) > 13 and row[13] else None
            })
        return children
    except Exception as e:
        logger.error(f"❌ Помилка отримання дітей: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def add_child(user_id, chat_id, father_user_id, mother_user_id, name, weight, inherited_trait='', co_owner_id=None):
    """Додає дитину (з обмеженням 10 дітей на гравця)"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        # Перевірка кількості дітей у гравця (максимум 10)
        cursor.execute('''
            SELECT COUNT(*) FROM children
            WHERE user_id = %s AND chat_id = %s
        ''', (user_id, chat_id))
        
        current_children = cursor.fetchone()[0]
        
        if current_children >= 10:
            logger.warning(f"⚠️ Гравець {user_id} досяг ліміту дітей (10)")
            return {'error': 'limit', 'current': current_children, 'max': 10}
        
        cursor.execute('''
            INSERT INTO children (user_id, chat_id, father_user_id, mother_user_id, name, weight, inherited_trait, born_at, co_owner_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ''', (user_id, chat_id, father_user_id, mother_user_id, name, weight, inherited_trait, int(time.time()), co_owner_id))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка додавання дитини: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def get_children_count(user_id, chat_id):
    """Отримує кількість дітей гравця"""
    conn = get_connection()
    if not conn:
        return 0

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT COUNT(*) FROM children
            WHERE user_id = %s AND chat_id = %s
        ''', (user_id, chat_id))
        
        count = cursor.fetchone()[0]
        return int(count)
    except Exception as e:
        logger.error(f"❌ Помилка підрахунку дітей: {e}")
        return 0
    finally:
        cursor.close()
        conn.close()

def get_all_pregnancies(chat_id):
    """Отримує всі вагітності в чаті"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM pregnancies 
            WHERE chat_id = %s AND is_pregnant = TRUE 
            ORDER BY due_date ASC
        ''', (chat_id,))
        rows = cursor.fetchall()
        pregnancies = []
        for row in rows:
            pregnancies.append({
                'id': int(row[0]),
                'user_id': int(row[1]),
                'chat_id': int(row[2]),
                'father_user_id': int(row[3]),
                'father_hryak_name': row[4],
                'mother_hryak_name': row[5],
                'is_pregnant': bool(row[6]),
                'pregnancy_start': int(row[7]) if row[7] else 0,
                'due_date': int(row[8]) if row[8] else 0,
                'children_count': int(row[9]) if row[9] else 0,
                'claimed': bool(row[10])
            })
        return pregnancies
    except Exception as e:
        logger.error(f"❌ Помилка отримання вагітностей: {e}")
        return []
    finally:
        cursor.close()
        conn.close()


# ============================================
# ФУНКЦІЇ ДЛЯ ТУРНІРІВ
# ============================================

def create_tournament(chat_id, name, entry_fee=10):
    """Створює новий турнір"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO tournaments (chat_id, name, entry_fee, status, prize_pool, created_at)
            VALUES (%s, %s, %s, 'waiting', 0, %s)
            RETURNING id
        ''', (chat_id, name, entry_fee, now))
        tournament_id = cursor.fetchone()[0]
        conn.commit()
        return tournament_id
    except Exception as e:
        logger.error(f"❌ Помилка створення турніру: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()

def get_tournament(tournament_id):
    """Отримує турнір"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT * FROM tournaments WHERE id = %s', (tournament_id,))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': int(row[0]),
            'chat_id': int(row[1]),
            'name': row[2],
            'entry_fee': int(row[3]) if row[3] else 10,
            'status': row[4],
            'participants_json': row[5],
            'winner_id': int(row[6]) if row[6] else None,
            'prize_pool': int(row[7]) if row[7] else 0,
            'created_at': int(row[8]) if row[8] else 0,
            'started_at': int(row[9]) if row[9] else 0,
            'finished_at': int(row[10]) if row[10] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання турніру: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def get_active_tournament(chat_id):
    """Отримує активний турнір в чаті"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM tournaments 
            WHERE chat_id = %s AND status IN ('waiting', 'in_progress') 
            ORDER BY id DESC LIMIT 1
        ''', (chat_id,))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': int(row[0]),
            'chat_id': int(row[1]),
            'name': row[2],
            'entry_fee': int(row[3]) if row[3] else 10,
            'status': row[4],
            'participants_json': row[5],
            'winner_id': int(row[6]) if row[6] else None,
            'prize_pool': int(row[7]) if row[7] else 0,
            'created_at': int(row[8]) if row[8] else 0,
            'started_at': int(row[9]) if row[9] else 0,
            'finished_at': int(row[10]) if row[10] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання активного турніру: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def join_tournament(tournament_id, user_id, chat_id, hryak_weight):
    """Додає учасника до турніру"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO tournament_participants (tournament_id, user_id, chat_id, hryak_weight, joined_at)
            VALUES (%s, %s, %s, %s, %s)
        ''', (tournament_id, user_id, chat_id, hryak_weight, now))
        
        # Оновлюємо призовий фонд
        cursor.execute('SELECT entry_fee FROM tournaments WHERE id = %s', (tournament_id,))
        fee = cursor.fetchone()[0]
        cursor.execute('''
            UPDATE tournaments 
            SET prize_pool = prize_pool + %s 
            WHERE id = %s
        ''', (fee, tournament_id))
        
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка вступу до турніру: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def get_tournament_participants(tournament_id):
    """Отримує учасників турніру"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM tournament_participants 
            WHERE tournament_id = %s AND eliminated = FALSE
            ORDER BY hryak_weight DESC
        ''', (tournament_id,))
        rows = cursor.fetchall()
        participants = []
        for row in rows:
            participants.append({
                'id': int(row[0]),
                'tournament_id': int(row[1]),
                'user_id': int(row[2]),
                'chat_id': int(row[3]),
                'hryak_weight': int(row[4]) if row[4] else 0,
                'eliminated': bool(row[5]),
                'eliminated_round': int(row[6]) if row[6] else 0,
                'joined_at': int(row[7]) if row[7] else 0
            })
        return participants
    except Exception as e:
        logger.error(f"❌ Помилка отримання учасників: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def update_tournament_status(tournament_id, status, winner_id=None):
    """Оновлює статус турніру"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        if status == 'in_progress':
            cursor.execute('''
                UPDATE tournaments SET status = %s, started_at = %s WHERE id = %s
            ''', (status, now, tournament_id))
        elif status == 'finished':
            cursor.execute('''
                UPDATE tournaments 
                SET status = %s, finished_at = %s, winner_id = %s 
                WHERE id = %s
            ''', (status, now, winner_id, tournament_id))
        else:
            cursor.execute('''
                UPDATE tournaments SET status = %s WHERE id = %s
            ''', (status, tournament_id))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка оновлення статусу турніру: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def eliminate_participant(participant_id, round_num):
    """Вибування учасника"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE tournament_participants 
            SET eliminated = TRUE, eliminated_round = %s 
            WHERE id = %s
        ''', (round_num, participant_id))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка вибуття учасника: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def get_user_tournament_stats(user_id, chat_id):
    """Отримує статистику турнірів користувача"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT 
                COUNT(*) as tournaments_joined,
                SUM(CASE WHEN t.winner_id = %s THEN 1 ELSE 0 END) as tournaments_won,
                COALESCE(SUM(tp.hryak_weight), 0) as total_weight
            FROM tournament_participants tp
            JOIN tournaments t ON tp.tournament_id = t.id
            WHERE tp.user_id = %s AND tp.chat_id = %s
        ''', (user_id, user_id, chat_id))
        row = cursor.fetchone()
        if not row:
            return {'tournaments_joined': 0, 'tournaments_won': 0, 'total_weight': 0}
        return {
            'tournaments_joined': int(row[0]) if row[0] else 0,
            'tournaments_won': int(row[1]) if row[1] else 0,
            'total_weight': int(row[2]) if row[2] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання статистики турнірів: {e}")
        return None
    finally:
        cursor.close()
        conn.close()


# ============================================
# ФУНКЦІЇ ДЛЯ ГІЛЬДІЙ
# ============================================

def create_guild(chat_id, name, owner_user_id, description=""):
    """Створює нову гільдію"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO guilds (chat_id, name, owner_user_id, description, member_count, created_at)
            VALUES (%s, %s, %s, %s, 1, %s)
            RETURNING id
        ''', (chat_id, name, owner_user_id, description, now))
        guild_id = cursor.fetchone()[0]
        
        # Додаємо власника як члена
        cursor.execute('''
            INSERT INTO guild_members (guild_id, user_id, chat_id, role, joined_at, contribution)
            VALUES (%s, %s, %s, 'owner', %s, 0)
        ''', (guild_id, owner_user_id, chat_id, now))
        
        conn.commit()
        return guild_id
    except Exception as e:
        logger.error(f"❌ Помилка створення гільдії: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()

def get_guild(guild_id):
    """Отримує гільдію"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT * FROM guilds WHERE id = %s', (guild_id,))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': int(row[0]),
            'chat_id': int(row[1]),
            'name': row[2],
            'owner_user_id': int(row[3]),
            'description': row[4],
            'level': int(row[5]) if row[5] else 1,
            'xp': int(row[6]) if row[6] else 0,
            'coins': int(row[7]) if row[7] else 0,
            'member_count': int(row[8]) if row[8] else 1,
            'created_at': int(row[9]) if row[9] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання гільдії: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def get_guild_by_name(name):
    """Отримує гільдію за назвою"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT * FROM guilds WHERE name = %s', (name,))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': int(row[0]),
            'chat_id': int(row[1]),
            'name': row[2],
            'owner_user_id': int(row[3]),
            'description': row[4],
            'level': int(row[5]) if row[5] else 1,
            'xp': int(row[6]) if row[6] else 0,
            'coins': int(row[7]) if row[7] else 0,
            'member_count': int(row[8]) if row[8] else 1,
            'created_at': int(row[9]) if row[9] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання гільдії за назвою: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def get_user_guild(user_id, chat_id):
    """Отримує гільдію користувача"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT g.* FROM guilds g
            JOIN guild_members gm ON g.id = gm.guild_id
            WHERE gm.user_id = %s AND gm.chat_id = %s
        ''', (user_id, chat_id))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': int(row[0]),
            'chat_id': int(row[1]),
            'name': row[2],
            'owner_user_id': int(row[3]),
            'description': row[4],
            'level': int(row[5]) if row[5] else 1,
            'xp': int(row[6]) if row[6] else 0,
            'coins': int(row[7]) if row[7] else 0,
            'member_count': int(row[8]) if row[8] else 1,
            'created_at': int(row[9]) if row[9] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання гільдії користувача: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def promote_guild_member(guild_id, user_id, promoter_user_id):
    """
    Підвищує члена гільдії до офіцера
    Повертає: {'success': bool, 'error': str, 'officer_count': int}
    """
    conn = get_connection()
    if not conn:
        return {'success': False, 'error': 'Помилка БД'}

    cursor = conn.cursor()
    try:
        # Перевіряємо хто підвищує (має бути owner або officer)
        cursor.execute('''
            SELECT role FROM guild_members
            WHERE guild_id = %s AND user_id = %s
        ''', (guild_id, promoter_user_id))
        promoter_row = cursor.fetchone()
        
        if not promoter_row or promoter_row[0] not in ['owner', 'officer']:
            return {'success': False, 'error': 'Тільки власник або офіцер може підвищувати'}
        
        # Перевіряємо поточну роль того кого підвищують
        cursor.execute('''
            SELECT role FROM guild_members
            WHERE guild_id = %s AND user_id = %s
        ''', (guild_id, user_id))
        member_row = cursor.fetchone()
        
        if not member_row:
            return {'success': False, 'error': 'Користувач не в гільдії'}
        
        if member_row[0] == 'officer':
            return {'success': False, 'error': 'Користувач вже є офіцером'}
        
        if member_row[0] == 'owner':
            return {'success': False, 'error': 'Неможливо підвищити власника'}
        
        # Рахуємо поточну кількість офіцерів
        cursor.execute('''
            SELECT COUNT(*) FROM guild_members
            WHERE guild_id = %s AND role = 'officer'
        ''', (guild_id,))
        officer_count = cursor.fetchone()[0] if cursor.fetchone() else 0
        
        # Перевірка на максимальну кількість офіцерів (5)
        if officer_count >= 5:
            return {'success': False, 'error': 'Максимум 5 офіцерів в гільдії'}
        
        # Підвищуємо до офіцера
        cursor.execute('''
            UPDATE guild_members SET role = 'officer'
            WHERE guild_id = %s AND user_id = %s
        ''', (guild_id, user_id))
        
        conn.commit()
        
        return {
            'success': True,
            'officer_count': officer_count + 1
        }
    except Exception as e:
        logger.error(f"❌ Помилка підвищення: {e}")
        conn.rollback()
        return {'success': False, 'error': str(e)}
    finally:
        cursor.close()
        conn.close()

def demote_guild_member(guild_id, user_id, demoter_user_id):
    """
    Знижує офіцера до члена
    Повертає: {'success': bool, 'error': str}
    """
    conn = get_connection()
    if not conn:
        return {'success': False, 'error': 'Помилка БД'}

    cursor = conn.cursor()
    try:
        # Перевіряємо хто знижує (має бути owner)
        cursor.execute('''
            SELECT role FROM guild_members
            WHERE guild_id = %s AND user_id = %s
        ''', (guild_id, demoter_user_id))
        demoter_row = cursor.fetchone()
        
        if not demoter_row or demoter_row[0] != 'owner':
            return {'success': False, 'error': 'Тільки власник може знижувати офіцерів'}
        
        # Перевіряємо поточну роль
        cursor.execute('''
            SELECT role FROM guild_members
            WHERE guild_id = %s AND user_id = %s
        ''', (guild_id, user_id))
        member_row = cursor.fetchone()
        
        if not member_row or member_row[0] != 'officer':
            return {'success': False, 'error': 'Користувач не є офіцером'}
        
        # Знижуємо до члена
        cursor.execute('''
            UPDATE guild_members SET role = 'member'
            WHERE guild_id = %s AND user_id = %s
        ''', (guild_id, user_id))
        
        conn.commit()
        
        return {'success': True}
    except Exception as e:
        logger.error(f"❌ Помилка зниження: {e}")
        conn.rollback()
        return {'success': False, 'error': str(e)}
    finally:
        cursor.close()
        conn.close()

def get_guild_members(guild_id):
    """Отримує членів гільдії"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM guild_members 
            WHERE guild_id = %s 
            ORDER BY 
                CASE WHEN role = 'owner' THEN 1 
                     WHEN role = 'officer' THEN 2 
                     ELSE 3 END,
                contribution DESC
        ''', (guild_id,))
        rows = cursor.fetchall()
        members = []
        for row in rows:
            members.append({
                'id': int(row[0]),
                'guild_id': int(row[1]),
                'user_id': int(row[2]),
                'chat_id': int(row[3]),
                'role': row[4],
                'joined_at': int(row[5]) if row[5] else 0,
                'contribution': int(row[6]) if row[6] else 0
            })
        return members
    except Exception as e:
        logger.error(f"❌ Помилка отримання членів гільдії: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def join_guild(guild_id, user_id, chat_id):
    """Приєднується до гільдії"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO guild_members (guild_id, user_id, chat_id, role, joined_at, contribution)
            VALUES (%s, %s, %s, 'member', %s, 0)
        ''', (guild_id, user_id, chat_id, now))
        
        cursor.execute('''
            UPDATE guilds SET member_count = member_count + 1 WHERE id = %s
        ''', (guild_id,))
        
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка вступу до гільдії: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def leave_guild(guild_id, user_id):
    """Виходить з гільдії"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        # Перевіряємо чи не власник
        cursor.execute('SELECT owner_user_id FROM guilds WHERE id = %s', (guild_id,))
        row = cursor.fetchone()
        if row and row[0] == user_id:
            logger.error("❌ Власник не може вийти з гільдії, має передати володіння")
            return False
        
        cursor.execute('DELETE FROM guild_members WHERE guild_id = %s AND user_id = %s', (guild_id, user_id))
        cursor.execute('''
            UPDATE guilds SET member_count = member_count - 1 WHERE id = %s
        ''', (guild_id,))
        
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка виходу з гільдії: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def get_guild_rank(guild_id, user_id):
    """Отримує роль користувача в гільдії"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT role, contribution FROM guild_members 
            WHERE guild_id = %s AND user_id = %s
        ''', (guild_id, user_id))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'role': row[0],
            'contribution': int(row[1]) if row[1] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання ролі в гільдії: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def update_guild_xp(guild_id, xp):
    """Оновлює XP гільдії"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE guilds SET xp = xp + %s, level = level + FLOOR((xp + %s) / 1000) 
            WHERE id = %s
        ''', (xp, xp, guild_id))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка оновлення XP гільдії: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def add_guild_contribution(guild_id, user_id, contribution):
    """Додає внесок користувача"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE guild_members SET contribution = contribution + %s 
            WHERE guild_id = %s AND user_id = %s
        ''', (contribution, guild_id, user_id))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка оновлення внеску: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def get_all_guilds(chat_id):
    """Отримує всі гільдії в чаті"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM guilds 
            WHERE chat_id = %s 
            ORDER BY xp DESC
        ''', (chat_id,))
        rows = cursor.fetchall()
        guilds = []
        for row in rows:
            guilds.append({
                'id': int(row[0]),
                'chat_id': int(row[1]),
                'name': row[2],
                'owner_user_id': int(row[3]),
                'description': row[4],
                'level': int(row[5]) if row[5] else 1,
                'xp': int(row[6]) if row[6] else 0,
                'coins': int(row[7]) if row[7] else 0,
                'member_count': int(row[8]) if row[8] else 1,
                'created_at': int(row[9]) if row[9] else 0
            })
        return guilds
    except Exception as e:
        logger.error(f"❌ Помилка отримання всіх гільдій: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def get_user_guild_stats(user_id, chat_id):
    """Отримує статистику гільдій користувача"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT 
                COUNT(*) as guilds_joined,
                COALESCE(SUM(gm.contribution), 0) as total_contribution
            FROM guild_members gm
            JOIN guilds g ON gm.guild_id = g.id
            WHERE gm.user_id = %s AND gm.chat_id = %s
        ''', (user_id, chat_id))
        row = cursor.fetchone()
        if not row:
            return {'guilds_joined': 0, 'total_contribution': 0}
        return {
            'guilds_joined': int(row[0]) if row[0] else 0,
            'total_contribution': int(row[1]) if row[1] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання статистики гільдій: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def transfer_guild_owner(guild_id, new_owner_user_id):
    """Передає володіння гільдією"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        # Змінюємо роль старого власника
        cursor.execute('''
            UPDATE guild_members SET role = 'member' 
            WHERE guild_id = %s AND role = 'owner'
        ''', (guild_id,))
        
        # Призначаємо нового власника
        cursor.execute('''
            UPDATE guild_members SET role = 'owner' 
            WHERE guild_id = %s AND user_id = %s
        ''', (guild_id, new_owner_user_id))
        
        # Оновлюємо власника в гільдії
        cursor.execute('''
            UPDATE guilds SET owner_user_id = %s WHERE id = %s
        ''', (new_owner_user_id, guild_id))
        
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка передачі володіння: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def delete_guild(guild_id):
    """Видаляє гільдію"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('DELETE FROM guilds WHERE id = %s', (guild_id,))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка видалення гільдії: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


# ============================================
# ФУНКЦІЇ ДЛЯ СКІНІВ
# ============================================

def get_all_skins():
    """Отримує всі скіни"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT * FROM skins ORDER BY price ASC')
        rows = cursor.fetchall()
        skins = []
        for row in rows:
            skins.append({
                'id': int(row[0]),
                'name': row[1],
                'display_name': row[2],
                'description': row[3],
                'price': int(row[4]) if row[4] else 0,
                'rarity': row[5],
                'bonus_type': row[6],
                'bonus_value': int(row[7]) if row[7] else 0,
                'icon': row[8]
            })
        return skins
    except Exception as e:
        logger.error(f"❌ Помилка отримання скінів: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def get_skin(skin_id):
    """Отримує скін за ID"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT * FROM skins WHERE id = %s', (skin_id,))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': int(row[0]),
            'name': row[1],
            'display_name': row[2],
            'description': row[3],
            'price': int(row[4]) if row[4] else 0,
            'rarity': row[5],
            'bonus_type': row[6],
            'bonus_value': int(row[7]) if row[7] else 0,
            'icon': row[8]
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання скіну: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def get_skin_by_name(name):
    """Отримує скін за назвою"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT * FROM skins WHERE name = %s', (name,))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': int(row[0]),
            'name': row[1],
            'display_name': row[2],
            'description': row[3],
            'price': int(row[4]) if row[4] else 0,
            'rarity': row[5],
            'bonus_type': row[6],
            'bonus_value': int(row[7]) if row[7] else 0,
            'icon': row[8]
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання скіну за назвою: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def get_user_skins(user_id, chat_id):
    """Отримує скіни користувача"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT s.*, us.equipped 
            FROM user_skins us
            JOIN skins s ON us.skin_id = s.id
            WHERE us.user_id = %s AND us.chat_id = %s
            ORDER BY us.equipped DESC, s.price DESC
        ''', (user_id, chat_id))
        rows = cursor.fetchall()
        skins = []
        for row in rows:
            skins.append({
                'id': int(row[0]),
                'name': row[1],
                'display_name': row[2],
                'description': row[3],
                'price': int(row[4]) if row[4] else 0,
                'rarity': row[5],
                'bonus_type': row[6],
                'bonus_value': int(row[7]) if row[7] else 0,
                'icon': row[8],
                'equipped': bool(row[9])
            })
        return skins
    except Exception as e:
        logger.error(f"❌ Помилка отримання скінів користувача: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def get_user_equipped_skin(user_id, chat_id):
    """Отримує активний скін користувача"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT s.* FROM user_skins us
            JOIN skins s ON us.skin_id = s.id
            WHERE us.user_id = %s AND us.chat_id = %s AND us.equipped = TRUE
        ''', (user_id, chat_id))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': int(row[0]),
            'name': row[1],
            'display_name': row[2],
            'description': row[3],
            'price': int(row[4]) if row[4] else 0,
            'rarity': row[5],
            'bonus_type': row[6],
            'bonus_value': int(row[7]) if row[7] else 0,
            'icon': row[8]
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання активного скіну: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def get_user_inventory(user_id, chat_id):
    """Отримує інвентар користувача"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT ui.item_id, ui.quantity, ui.expires_at, s.name, s.description, s.effect_type
            FROM user_inventory ui
            LEFT JOIN shop_items s ON ui.item_id = s.item_id
            WHERE ui.user_id = %s AND ui.chat_id = %s
        ''', (user_id, chat_id))
        rows = cursor.fetchall()
        inventory = []
        now = int(time.time())
        for row in rows:
            # Check if not expired
            expires_at = int(row[2]) if row[2] else None
            if expires_at is None or expires_at > now:
                # Get icon based on effect_type
                icon_map = {
                    'weight_bonus': '🍎',
                    'agility_bonus': '💪',
                    'shield': '🛡️',
                    'remove_cooldown': '⚡',
                    'luck_bonus': '🍀'
                }
                icon = icon_map.get(row[5], '📦')
                
                inventory.append({
                    'item_id': row[0],
                    'quantity': int(row[1]) if row[1] else 0,
                    'expires_at': expires_at,
                    'name': row[3] or row[0],
                    'description': row[4] or '',
                    'icon': icon
                })
        return inventory
    except Exception as e:
        logger.error(f"❌ Помилка отримання інвентарю: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def buy_skin(user_id, chat_id, skin_id):
    """Купує скін"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO user_skins (user_id, chat_id, skin_id, equipped, obtained_at)
            VALUES (%s, %s, %s, FALSE, %s)
            ON CONFLICT (user_id, chat_id, skin_id) DO NOTHING
        ''', (user_id, chat_id, skin_id, now))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка купівлі скіну: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def equip_skin(user_id, chat_id, skin_id):
    """Одягає скін"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        # Знімаємо всі одягнені скіни
        cursor.execute('''
            UPDATE user_skins SET equipped = FALSE 
            WHERE user_id = %s AND chat_id = %s
        ''', (user_id, chat_id))
        
        # Одягаємо новий
        cursor.execute('''
            UPDATE user_skins SET equipped = TRUE 
            WHERE user_id = %s AND chat_id = %s AND skin_id = %s
        ''', (user_id, chat_id, skin_id))
        
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка одягання скіну: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def has_skin(user_id, chat_id, skin_id):
    """Перевіряє чи має користувач скін"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT 1 FROM user_skins 
            WHERE user_id = %s AND chat_id = %s AND skin_id = %s
        ''', (user_id, chat_id, skin_id))
        row = cursor.fetchone()
        return row is not None
    except Exception as e:
        logger.error(f"❌ Помилка перевірки скіну: {e}")
        return False
    finally:
        cursor.close()
        conn.close()

def get_skin_bonus(user_id, chat_id, bonus_type):
    """
    Отримує бонус від скіну
    Враховує як прямі бонуси, так і all_bonus (вже включений, не додавай його ще раз)
    """
    conn = get_connection()
    if not conn:
        return 0

    cursor = conn.cursor()
    try:
        # Спочатку шукаємо прямий бонус
        cursor.execute('''
            SELECT s.bonus_value FROM user_skins us
            JOIN skins s ON us.skin_id = s.id
            WHERE us.user_id = %s AND us.chat_id = %s
            AND us.equipped = TRUE
            AND s.bonus_type = %s
        ''', (user_id, chat_id, bonus_type))
        row = cursor.fetchone()
        direct_bonus = int(row[0]) if row else 0

        # Тепер шукаємо all_bonus (універсальний бонус)
        cursor.execute('''
            SELECT s.bonus_value FROM user_skins us
            JOIN skins s ON us.skin_id = s.id
            WHERE us.user_id = %s AND us.chat_id = %s
            AND us.equipped = TRUE
            AND s.bonus_type = 'all_bonus'
        ''', (user_id, chat_id))
        row = cursor.fetchone()
        all_bonus = int(row[0]) if row else 0

        # Повертаємо суму бонусів; для самого 'all_bonus' рахуємо його один раз
        total_bonus = all_bonus if bonus_type == 'all_bonus' else direct_bonus + all_bonus
        logger.debug(f"🎨 Skin bonus for {user_id}/{chat_id} [{bonus_type}]: direct={direct_bonus}%, all={all_bonus}%, total={total_bonus}%")
        return total_bonus
    except Exception as e:
        logger.error(f"❌ Помилка отримання бонусу скіну: {e}")
        return 0
    finally:
        cursor.close()
        conn.close()


# ============================================
# ФУНКЦІЇ ДЛЯ БОС-ДУЕЛЕЙ
# ============================================

def get_active_boss():
    """Отримує активного боса"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM bosses 
            WHERE is_active = TRUE 
            ORDER BY id DESC LIMIT 1
        ''')
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': int(row[0]),
            'name': row[1],
            'level': int(row[2]),
            'health': int(row[3]),
            'max_health': int(row[4]),
            'damage': int(row[5]),
            'reward_coins': int(row[6]),
            'reward_xp': int(row[7]),
            'is_active': bool(row[8]),
            'spawn_date': int(row[9]) if row[9] else 0,
            'defeat_date': int(row[10]) if row[10] else 0,
            'defeated_by_user_id': int(row[11]) if row[11] else None
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання боса: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def get_last_boss():
    """Отримує останнього боса (активного або переможеного)"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM bosses 
            ORDER BY id DESC LIMIT 1
        ''')
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': int(row[0]),
            'name': row[1],
            'level': int(row[2]),
            'health': int(row[3]),
            'max_health': int(row[4]),
            'damage': int(row[5]),
            'reward_coins': int(row[6]),
            'reward_xp': int(row[7]),
            'is_active': bool(row[8]),
            'spawn_date': int(row[9]) if row[9] else 0,
            'defeat_date': int(row[10]) if row[10] else 0,
            'defeated_by_user_id': int(row[11]) if row[11] else None
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання останнього боса: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

# ============================================
# БОСИ - РІЗНОВИДИ
# ============================================

BOSS_VARIETIES = [
    # Егоша
    ("Синок Егоши", 1),
    ("Егоша", 2),
    # Фіталь
    ("Синок Фіталя", 1),
    ("Фіталь", 2),
    # Кліктор
    ("Синок Кліктора", 1),
    ("Кліктор", 2),
    # Пастор
    ("Синок Пастора", 1),
    ("Пастор", 2),
]

def get_random_boss_variety(base_level=1):
    """
    Отримує випадкову назву боса з варіативності.
    
    Args:
        base_level: базовий рівень боса
    
    Returns:
        tuple: (назва, модифікатор_рівня)
    """
    import random
    boss_name, level_mod = random.choice(BOSS_VARIETIES)
    
    # Додаємо рівень до назви якщо бос вже не перший
    if base_level > 1:
        full_name = f"{boss_name} #{base_level}"
    else:
        full_name = boss_name
    
    return full_name, level_mod

# ============================================

def spawn_boss(name, level, health, damage, reward_coins, reward_xp):
    """Створює нового боса"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO bosses (name, level, health, max_health, damage, reward_coins, reward_xp, spawn_date, is_active)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE)
            RETURNING id
        ''', (name, level, health, health, damage, reward_coins, reward_xp, now))
        boss_id = cursor.fetchone()[0]
        conn.commit()
        return boss_id
    except Exception as e:
        logger.error(f"❌ Помилка створення боса: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()

def attack_boss(boss_id, user_id, chat_id, damage):
    """Атакує боса"""
    logger.info(f"🗡️ Атака боса: boss_id={boss_id}, user_id={user_id}, chat_id={chat_id}, damage={damage}")
    
    conn = None
    cursor = None
    try:
        conn = get_connection()
        if not conn:
            logger.error("❌ Не вдалося підключитися до БД в attack_boss")
            return {'error': 'DB connection failed'}

        cursor = conn.cursor()
        now = int(time.time())

        # Отримуємо поточне здоров'я боса ПЕРЕД будь-яких дій
        logger.info(f"SELECT health, max_health, is_active FROM bosses WHERE id = {boss_id}")
        cursor.execute('SELECT health, max_health, is_active FROM bosses WHERE id = %s FOR UPDATE', (boss_id,))
        boss_row = cursor.fetchone()
        logger.info(f"Boss row: {boss_row}")

        if not boss_row:
            logger.error(f"❌ Бос {boss_id} не знайдений в БД!")
            return {'error': 'Boss not found'}

        current_health = int(boss_row[0]) if boss_row[0] else 0
        max_health = int(boss_row[1]) if boss_row[1] else 1000
        is_active = bool(boss_row[2])
        
        logger.info(f"📊 Бос: HP {current_health}/{max_health}, ваша шкода={damage}, active={is_active}")

        # Перевіряємо чи бос ще активний
        if not is_active:
            logger.info(f"⚠️ Бос вже переможений!")
            return {'defeated': True, 'boss_id': boss_id, 'already_defeated': True}

        # Перевіряємо чи бос вже мертвий (HP <= 0)
        if current_health <= 0:
            logger.error(f"❌ Бос має HP={current_health}! Примусово переможемо його.")
            # Примусово переможемо боса
            cursor.execute('''
                UPDATE bosses
                SET is_active = FALSE,
                    defeat_date = %s,
                    defeated_by_user_id = %s,
                    defeat_count = COALESCE(defeat_count, 0) + 1,
                    level = COALESCE(level, 1) + 1
                WHERE id = %s
            ''', (now, user_id, boss_id))
            conn.commit()
            return {'defeated': True, 'boss_id': boss_id, 'defeated_by_user_id': user_id, 'was_bugged': True}

        # Обмежуємо шкоду поточним HP боса (не можна завдати більше ніж у боса HP)
        actual_damage = min(damage, current_health)
        if damage > current_health:
            logger.info(f"⚠️ Шкода обмежена: {damage} → {actual_damage} (бос мав {current_health} HP)")
        
        new_health = current_health - actual_damage
        logger.info(f"💥 Нове HP боса: {current_health} - {actual_damage} = {new_health}")

        # Додаємо шкоду до учасника (оновлюємо joined_at для кулдауну)
        logger.info(f"INSERT/UPDATE boss_battle_participants")
        cursor.execute('''
            INSERT INTO boss_battle_participants (boss_id, user_id, chat_id, damage_dealt, joined_at)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (boss_id, user_id, chat_id) DO UPDATE SET
                damage_dealt = boss_battle_participants.damage_dealt + %s,
                joined_at = EXCLUDED.joined_at
        ''', (boss_id, user_id, chat_id, actual_damage, now, actual_damage))
        logger.info(f"✅ Додано шкоду в boss_battle_participants")

        # Оновлюємо здоров'я боса
        logger.info(f"UPDATE bosses SET health = {new_health} WHERE id = {boss_id}")
        cursor.execute('''
            UPDATE bosses SET health = %s WHERE id = %s
        ''', (new_health, boss_id))
        logger.info(f"✅ Оновлено HP боса: {current_health} → {new_health}")

        # Перевіряємо чи переможено
        if new_health <= 0:
            logger.info(f"🎉 Бос переможений!")
            # Бос переможений - збільшуємо рівень та силу
            cursor.execute('''
                UPDATE bosses
                SET is_active = FALSE,
                    defeat_date = %s,
                    defeated_by_user_id = %s,
                    defeat_count = COALESCE(defeat_count, 0) + 1,
                    level = COALESCE(level, 1) + 1,
                    health = 0
                WHERE id = %s
            ''', (now, user_id, boss_id))
            conn.commit()
            logger.info(f"✅ Бос переможений, повертаємо result")
            return {'defeated': True, 'boss_id': boss_id, 'defeated_by_user_id': user_id}

        conn.commit()
        logger.info(f"✅ Атака успішна, бос живий: {new_health} HP, повертаємо result")
        return {'defeated': False, 'boss_id': boss_id, 'remaining_health': new_health, 'max_health': max_health}
    except Exception as e:
        logger.error(f"❌ Помилка атаки боса: {e}", exc_info=True)
        if conn:
            conn.rollback()
        return {'error': str(e)}
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

def get_boss_participants(boss_id):
    """Отримує учасників бою з босом"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM boss_battle_participants 
            WHERE boss_id = %s 
            ORDER BY damage_dealt DESC
        ''', (boss_id,))
        rows = cursor.fetchall()
        participants = []
        for row in rows:
            participants.append({
                'id': int(row[0]),
                'boss_id': int(row[1]),
                'user_id': int(row[2]),
                'chat_id': int(row[3]),
                'damage_dealt': int(row[4]) if row[4] else 0,
                'joined_at': int(row[5]) if row[5] else 0
            })
        return participants
    except Exception as e:
        logger.error(f"❌ Помилка отримання учасників: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def get_user_boss_stats(user_id, chat_id):
    """Отримує статистику бос-дуелей користувача"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT 
                COUNT(DISTINCT bbp.boss_id) as bosses_fought,
                COALESCE(SUM(bbp.damage_dealt), 0) as total_damage,
                COUNT(DISTINCT b.defeated_by_user_id) as bosses_defeated
            FROM boss_battle_participants bbp
            LEFT JOIN bosses b ON bbp.boss_id = b.id
            WHERE bbp.user_id = %s AND bbp.chat_id = %s
        ''', (user_id, chat_id))
        row = cursor.fetchone()
        if not row:
            return {'bosses_fought': 0, 'total_damage': 0, 'bosses_defeated': 0}
        return {
            'bosses_fought': int(row[0]) if row[0] else 0,
            'total_damage': int(row[1]) if row[1] else 0,
            'bosses_defeated': int(row[2]) if row[2] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання статистики босів: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def get_last_boss_attack_time(user_id, chat_id):
    """Отримує час останньої атаки боса"""
    conn = get_connection()
    if not conn:
        return 0

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT joined_at FROM boss_battle_participants 
            WHERE user_id = %s AND chat_id = %s 
            ORDER BY joined_at DESC LIMIT 1
        ''', (user_id, chat_id))
        row = cursor.fetchone()
        return int(row[0]) if row else 0
    except Exception as e:
        logger.error(f"❌ Помилка отримання часу атаки: {e}")
        return 0
    finally:
        cursor.close()
        conn.close()

def get_boss_defeat_time():
    """Отримує час останньої перемоги над босом (тільки якщо немає активного боса)"""
    conn = get_connection()
    if not conn:
        return 0

    cursor = conn.cursor()
    try:
        # Спочатку перевіряємо чи є активний бос
        cursor.execute('SELECT id FROM bosses WHERE is_active = TRUE LIMIT 1')
        active_boss = cursor.fetchone()
        
        # Якщо є активний бос - повертаємо 0 (немає блоку)
        if active_boss:
            return 0
        
        # Якщо немає активного боса - перевіряємо коли був переможений останній
        cursor.execute('''
            SELECT defeat_date FROM bosses 
            WHERE is_active = FALSE AND defeat_date IS NOT NULL
            ORDER BY id DESC LIMIT 1
        ''')
        row = cursor.fetchone()
        return int(row[0]) if row else 0
    except Exception as e:
        logger.error(f"❌ Помилка отримання часу перемоги: {e}")
        return 0
    finally:
        cursor.close()
        conn.close()

def save_boss_attack_time(user_id, chat_id, timestamp):
    """Зберігає час атаки боса"""
    # Already saved in attack_boss function
    pass


# ============================================
# ФУНКЦІЇ ДЛЯ ДІТЕЙ
# ============================================

def rename_child(child_id, user_id, chat_id, new_name):
    """Перейменувати дитину (доступно власнику або співвласнику)"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE children SET name = %s
            WHERE id = %s AND (user_id = %s OR co_owner_id = %s) AND chat_id = %s
        ''', (new_name, child_id, user_id, user_id, chat_id))
        conn.commit()
        return cursor.rowcount > 0
    except Exception as e:
        logger.error(f"❌ Помилка перейменування дитини: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def get_child(child_id, chat_id):
    """Отримує інформацію про дитину"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT * FROM children WHERE id = %s AND chat_id = %s', (child_id, chat_id))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': int(row[0]),
            'user_id': int(row[1]),
            'chat_id': int(row[2]),
            'father_user_id': int(row[3]),
            'mother_user_id': int(row[4]),
            'name': row[5],
            'weight': int(row[6]) if row[6] else 0,
            'inherited_trait': row[7],
            'born_at': int(row[8]) if row[8] else 0,
            'gene_rarity': row[9] if len(row) > 9 else 'C',
            'bonus_type': row[10] if len(row) > 10 else None,
            'bonus_value': int(row[11]) if len(row) > 11 else 0,
            'color_type': row[12] if len(row) > 12 else 'normal',
            'co_owner_id': int(row[13]) if len(row) > 13 and row[13] else None
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання дитини: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def get_top_children(chat_id, limit=10):
    """Топ дітей за вагою"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT c.*, 
                   (SELECT name FROM hryaky WHERE key = %s || '_' || c.father_user_id) as father_name,
                   (SELECT name FROM hryaky WHERE key = %s || '_' || c.mother_user_id) as mother_name
            FROM children c
            WHERE c.chat_id = %s
            ORDER BY c.weight DESC
            LIMIT %s
        ''', (chat_id, chat_id, chat_id, limit))
        rows = cursor.fetchall()
        children = []
        for row in rows:
            children.append({
                'id': int(row[0]),
                'user_id': int(row[1]),
                'chat_id': int(row[2]),
                'father_user_id': int(row[3]),
                'mother_user_id': int(row[4]),
                'name': row[5],
                'weight': int(row[6]) if row[6] else 0,
                'inherited_trait': row[7],
                'born_at': int(row[8]) if row[8] else 0,
                'father_name': row[9] or 'Невідомо',
                'mother_name': row[10] or 'Невідомо'
            })
        return children
    except Exception as e:
        logger.error(f"❌ Помилка отримання топу дітей: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def sacrifice_child(child_id, user_id, chat_id):
    """Жертва дитини для бонусів (доступно власнику або співвласнику)"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        # Отримуємо дитину
        cursor.execute('''
            SELECT * FROM children 
            WHERE id = %s AND (user_id = %s OR co_owner_id = %s) AND chat_id = %s
        ''', (child_id, user_id, user_id, chat_id))
        child = cursor.fetchone()

        if not child:
            return None

        # Розраховуємо бонуси на основі ваги дитини
        weight = int(child[6]) if child[6] else 0
        coins_reward = weight * 2
        xp_reward = weight

        # Видаляємо дитину
        cursor.execute('DELETE FROM children WHERE id = %s', (child_id,))
        conn.commit()

        return {
            'coins': coins_reward,
            'xp': xp_reward,
            'weight': weight
        }
    except Exception as e:
        logger.error(f"❌ Помилка жертви дитини: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()

def marry_children(child1_id, child2_id, user_id, chat_id):
    """Одруження дітей (створення онуків з співвласництвом)"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        import random
        
        # Отримуємо обох дітей
        cursor.execute('SELECT * FROM children WHERE id = %s AND chat_id = %s', (child1_id, chat_id))
        child1 = cursor.fetchone()

        cursor.execute('SELECT * FROM children WHERE id = %s AND chat_id = %s', (child2_id, chat_id))
        child2 = cursor.fetchone()

        if not child1 or not child2:
            return {'error': 'Дитину не знайдено'}

        # Перевіряємо що це різні діти
        if child1[0] == child2[0]:
            return {'error': 'Не можна одружити одну й ту саму дитину'}

        # Перевіряємо права (один з батьків має бути власником)
        child1_owner = int(child1[1])
        child2_owner = int(child1[1])
        child1_co_owner = int(child1[13]) if len(child1) > 13 and child1[13] else None
        child2_co_owner = int(child2[13]) if len(child2) > 13 and child2[13] else None
        
        # Перевірка що користувач має право на одруження
        if user_id not in [child1_owner, child1_co_owner, child2_owner, child2_co_owner]:
            return {'error': 'У тебе немає прав одружувати цих дітей'}

        # Створюємо онука
        now = int(time.time())
        child_weight = max(1, int((child1[6] + child2[6]) / 2) + random.randint(-3, 3))
        
        # Визначаємо співвласника (якщо діти від різних користувачів)
        co_owner = None
        if child1_owner != child2_owner:
            # Якщо одружуються діти від різних користувачів - обидва стають співвласниками
            co_owner = child2_owner if child1_owner == user_id else child1_owner

        cursor.execute('''
            INSERT INTO children (user_id, chat_id, father_user_id, mother_user_id,
                                name, weight, inherited_trait, born_at, co_owner_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        ''', (user_id, chat_id, child1[3], child2[3],
              f"{child1[5][:3]}-{child2[5][:3]}-F1", child_weight, '', now, co_owner))

        grandchild_id = cursor.fetchone()[0]
        conn.commit()

        return {
            'grandchild_id': grandchild_id,
            'weight': child_weight,
            'co_owner_id': co_owner,
            'success': True
        }
    except Exception as e:
        logger.error(f"❌ Помилка одруження дітей: {e}")
        conn.rollback()
        return {'error': str(e)}
    finally:
        cursor.close()
        conn.close()


# ============================================
# НОВІ ФУНКЦІЇ ДЛЯ БОНУСІВ ВІД ДІТЕЙ
# ============================================

def get_children_bonuses(user_id, chat_id):
    """
    Отримує бонуси від всіх дітей користувача
    Повертає: {'total_bonus': float, 'bonuses': list}
    """
    conn = get_connection()
    if not conn:
        return {'total_bonus': 0, 'bonuses': []}

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT id, name, weight, inherited_trait, born_at
            FROM children
            WHERE (user_id = %s OR father_user_id = %s OR mother_user_id = %s) 
            AND chat_id = %s
            ORDER BY weight DESC
        ''', (user_id, user_id, user_id, chat_id))
        rows = cursor.fetchall()

        bonuses = []
        total_bonus = 0

        for row in rows:
            child_id = int(row[0])
            name = row[1]
            weight = int(row[2]) if row[2] else 0
            trait = row[3] or ''
            born_at = int(row[4]) if row[4] else 0

            # Розрахунок бонусів на основі ваги та особливостей
            bonus = 0
            bonus_type = ''

            # Базовий бонус від ваги (1% за кожні 10 кг)
            base_bonus = weight / 10

            # Бонус за особливість
            if 'мутація' in trait.lower():
                bonus = base_bonus * 2  # Подвійний бонус за мутацію
                bonus_type = 'mutation'
            elif 'легендарний' in trait.lower() or '⭐' in trait:
                bonus = base_bonus * 1.5
                bonus_type = 'legendary'
            elif 'рідкісний' in trait.lower() or '🔵' in trait:
                bonus = base_bonus * 1.2
                bonus_type = 'rare'
            else:
                bonus = base_bonus
                bonus_type = 'normal'

            # Бонус за вік (старші діти дають +10% бонусу за кожен день)
            age_days = (time.time() - born_at) / 86400
            age_bonus = 1 + (min(age_days, 30) * 0.1)  # Макс +300% за 30 днів

            bonus = bonus * age_bonus
            total_bonus += bonus

            bonuses.append({
                'id': child_id,
                'name': name,
                'weight': weight,
                'bonus': bonus,
                'bonus_type': bonus_type,
                'age_days': int(age_days)
            })

        return {
            'total_bonus': total_bonus,
            'bonuses': bonuses,
            'children_count': len(bonuses)
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання бонусів дітей: {e}")
        return {'total_bonus': 0, 'bonuses': [], 'children_count': 0}
    finally:
        cursor.close()
        conn.close()


def train_child(child_id, user_id, chat_id, training_type='weight'):
    """
    Тренує дитину (покращує статистику)
    training_type: 'weight', 'genes', 'skills'
    Повертає: {'success': bool, 'new_weight': int, 'cost': int}
    """
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        # Отримуємо дитину (доступно власнику або співвласнику)
        cursor.execute('''
            SELECT * FROM children 
            WHERE id = %s AND (user_id = %s OR co_owner_id = %s) AND chat_id = %s
        ''', (child_id, user_id, user_id, chat_id))
        child = cursor.fetchone()

        if not child:
            return None

        current_weight = int(child[6]) if child[6] else 0
        cost = 50  # Вартість тренування

        # Тренування
        weight_gain = random.randint(2, 8)
        new_weight = current_weight + weight_gain

        # Оновлюємо вагу
        cursor.execute('''
            UPDATE children SET weight = %s WHERE id = %s
        ''', (new_weight, child_id))
        conn.commit()

        return {
            'success': True,
            'new_weight': new_weight,
            'weight_gain': weight_gain,
            'cost': cost
        }
    except Exception as e:
        logger.error(f"❌ Помилка тренування дитини: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def send_child_on_raid(child_id, user_id, chat_id, raid_type='coins'):
    """
    Відправляє дитину в рейд за ресурсами
    raid_type: 'coins', 'xp', 'items'
    Повертає: {'success': bool, 'reward': int, 'time': int, 'raid_id': int}
    """
    import random
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        # Отримуємо дитину (доступно власнику або співвласнику)
        cursor.execute('''
            SELECT * FROM children
            WHERE id = %s AND (user_id = %s OR co_owner_id = %s) AND chat_id = %s
        ''', (child_id, user_id, user_id, chat_id))
        child = cursor.fetchone()

        if not child:
            return None

        weight = int(child[6]) if child[6] else 0
        
        # Отримуємо витривалість
        stamina = get_child_stamina(user_id, chat_id)
        stamina_level = stamina['stamina_level']
        
        # Перевірка кулдауну (4 години)
        now = int(time.time())
        last_raid = stamina['last_raid_time']
        cooldown = 14400  # 4 години
        
        if last_raid > 0 and (now - last_raid) < cooldown:
            return {'error': 'cooldown', 'cooldown_left': cooldown - (now - last_raid)}

        # Розрахунок нагороди (ЗМЕНШЕНО в 10 разів)
        base_reward = weight  # Було: weight * 5
        reward = random.randint(int(base_reward * 0.8), int(base_reward * 1.2))

        # Час рейду: залежить від витривалості (5 хв за рівень, макс 2 години)
        max_raid_time = min(120, stamina_level * 5) * 60  # в секундах
        raid_time = max_raid_time  # Використовуємо максимальний доступний час
        
        end_time = now + raid_time
        
        # Зберігаємо рейд в БД
        cursor.execute('''
            INSERT INTO child_raids (child_id, user_id, chat_id, raid_type, reward, start_time, end_time)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        ''', (child_id, user_id, chat_id, raid_type, reward, now, end_time))
        
        raid_id = cursor.fetchone()[0]
        
        # Оновлюємо час останнього рейду
        update_child_raid_time(user_id, chat_id, now)
        
        conn.commit()

        return {
            'success': True,
            'reward': reward,
            'raid_time': raid_time,
            'raid_type': raid_type,
            'raid_id': raid_id,
            'end_time': end_time,
            'max_raid_time': max_raid_time,
            'stamina_level': stamina_level
        }
    except Exception as e:
        logger.error(f"❌ Помилка рейду дитини: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def get_active_child_raid(child_id, chat_id):
    """Отримує активний рейд дитини"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM child_raids
            WHERE child_id = %s AND chat_id = %s AND claimed = FALSE
            ORDER BY end_time DESC
            LIMIT 1
        ''', (child_id, chat_id))
        
        row = cursor.fetchone()
        if not row:
            return None
        
        return {
            'id': int(row[0]),
            'child_id': int(row[1]),
            'user_id': int(row[2]),
            'chat_id': int(row[3]),
            'raid_type': row[4],
            'reward': int(row[5]),
            'start_time': int(row[6]),
            'end_time': int(row[7]),
            'claimed': bool(row[8])
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання рейду: {e}")
        return None
    finally:
        cursor.close()
        conn.close()


def claim_child_raid(raid_id, user_id, chat_id):
    """
    Отримує нагороду за рейд
    Повертає: {'success': bool, 'reward': int, 'raid_type': str}
    """
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        now = int(time.time())
        
        # Отримуємо рейд
        cursor.execute('''
            SELECT * FROM child_raids
            WHERE id = %s AND user_id = %s AND chat_id = %s AND claimed = FALSE
        ''', (raid_id, user_id, chat_id))
        
        raid = cursor.fetchone()
        if not raid:
            return None
        
        end_time = int(raid[7])
        
        # Перевіряємо чи рейд завершився
        if now < end_time:
            return {'error': ' Рейд ще не завершився', 'end_time': end_time}
        
        # Позначаємо як отриманий
        cursor.execute('''
            UPDATE child_raids SET claimed = TRUE WHERE id = %s
        ''', (raid_id,))
        
        conn.commit()
        
        return {
            'success': True,
            'reward': int(raid[5]),
            'raid_type': raid[4],
            'child_id': int(raid[1])
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання нагороди: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def get_child_stamina(user_id, chat_id):
    """Отримує витривалість користувача"""
    conn = get_connection()
    if not conn:
        return {'stamina_level': 1, 'last_raid_time': 0}

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT stamina_level, last_raid_time FROM child_stamina
            WHERE user_id = %s AND chat_id = %s
        ''', (user_id, chat_id))
        
        row = cursor.fetchone()
        if not row:
            # Створюємо новий запис
            cursor.execute('''
                INSERT INTO child_stamina (user_id, chat_id, stamina_level, last_raid_time)
                VALUES (%s, %s, 1, 0)
            ''', (user_id, chat_id))
            conn.commit()
            return {'stamina_level': 1, 'last_raid_time': 0}
        
        return {
            'stamina_level': int(row[0]),
            'last_raid_time': int(row[1])
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання витривалості: {e}")
        return {'stamina_level': 1, 'last_raid_time': 0}
    finally:
        cursor.close()
        conn.close()


def upgrade_child_stamina(user_id, chat_id):
    """
    Покращує рівень витривалості
    Повертає: {'success': bool, 'new_level': int, 'cost': int}
    """
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        stamina = get_child_stamina(user_id, chat_id)
        current_level = stamina['stamina_level']
        
        # Формула вартості: 100 × 2^(рівень-1)
        upgrade_cost = int(100 * (2 ** (current_level - 1)))
        
        # Оновлюємо рівень
        cursor.execute('''
            INSERT INTO child_stamina (user_id, chat_id, stamina_level, last_raid_time)
            VALUES (%s, %s, %s, 0)
            ON CONFLICT (user_id, chat_id) DO UPDATE SET
                stamina_level = child_stamina.stamina_level + 1
            RETURNING stamina_level
        ''', (user_id, chat_id, current_level + 1))
        
        new_level = cursor.fetchone()[0]
        conn.commit()
        
        return {
            'success': True,
            'new_level': new_level,
            'cost': upgrade_cost,
            'max_raid_time': min(120, new_level * 5)  # 5 хв за рівень, макс 2 години
        }
    except Exception as e:
        logger.error(f"❌ Помилка покращення витривалості: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def update_child_raid_time(user_id, chat_id, timestamp):
    """Оновлює час останнього рейду"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO child_stamina (user_id, chat_id, stamina_level, last_raid_time)
            VALUES (%s, %s, 1, %s)
            ON CONFLICT (user_id, chat_id) DO UPDATE SET
                last_raid_time = %s
        ''', (user_id, chat_id, timestamp, timestamp))
        
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка оновлення часу рейду: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def get_child_power(child_id, chat_id):
    """
    Розраховує силу дитини для дуелей
    Повертає: {'power': int, 'stats': dict}
    """
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT * FROM children WHERE id = %s AND chat_id = %s',
                      (child_id, chat_id))
        child = cursor.fetchone()

        if not child:
            return None

        weight = int(child[6]) if child[6] else 0
        trait = child[7] or ''

        # Отримуємо гени дитини
        cursor.execute('SELECT * FROM hryak_genes WHERE user_id = %s AND chat_id = %s',
                      (child[1], chat_id))
        genes = cursor.fetchone()

        # Базова сила = вага * 2
        power = weight * 2

        # Бонус від генів
        if genes:
            gene_rarity = genes[3] or 'C'
            rarity_mult = {'C': 1, 'R': 1.5, 'E': 2, 'L': 3, 'S': 5}.get(gene_rarity, 1)
            power *= rarity_mult

            bonus_type = genes[4]
            bonus_value = int(genes[5]) if genes[5] else 0

            if bonus_type == 'strength':
                power *= (1 + bonus_value / 100)

        # Бонус від особливості
        if 'мутація' in trait.lower():
            power *= 2
        elif 'легендарний' in trait.lower():
            power *= 1.5

        return {
            'power': int(power),
            'weight': weight,
            'trait': trait,
            'has_genes': genes is not None
        }
    except Exception as e:
        logger.error(f"❌ Помилка розрахунку сили дитини: {e}")
        return None
    finally:
        cursor.close()
        conn.close()


# ============================================
# ФУНКЦІЇ ДЛЯ СЕЗОННИХ ІВЕНТІВ
# ============================================

# Дати сезонних івентів рахуються щороку автоматично (час Києва).
# Великдень — православний (як святкують в Україні); новорічний івент іде
# з 1 грудня по 14 січня (Новий рік, Різдво 25 грудня і старий Новий рік).
_EVENT_DATES_SYNCED_AT = 0
NEW_YEAR_EVENT_NAME = '🎄 Новорічний Івент'


def _kyiv_ts(year, month, day):
    """Unix-час для 00:00 за Києвом у вказаний день."""
    from datetime import datetime, timezone, timedelta
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo('Europe/Kiev')
    except Exception:
        tz = timezone(timedelta(hours=2))
    return int(datetime(year, month, day, tzinfo=tz).timestamp())


def orthodox_easter(year):
    """Дата православного Великодня (григоріанський календар), 1900–2099."""
    from datetime import date, timedelta
    a, b, c = year % 4, year % 7, year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month = (d + e + 114) // 31
    day = (d + e + 114) % 31 + 1
    return date(year, month, day) + timedelta(days=13)


def seasonal_window_for_year(event_type, year):
    """(start, end) івенту для року year або None для невідомого типу."""
    from datetime import timedelta
    if event_type == 'easter':
        easter = orthodox_easter(year)
        start, end = easter - timedelta(days=7), easter + timedelta(days=8)
        return _kyiv_ts(start.year, start.month, start.day), _kyiv_ts(end.year, end.month, end.day)
    if event_type == 'christmas':
        return _kyiv_ts(year, 12, 1), _kyiv_ts(year + 1, 1, 15)
    if event_type == 'halloween':
        return _kyiv_ts(year, 10, 24), _kyiv_ts(year, 11, 2)
    if event_type == 'valentine':
        return _kyiv_ts(year, 2, 7), _kyiv_ts(year, 2, 16)  # 7–15 лютого
    return None


def seasonal_window(event_type, now=None):
    """Поточне вікно івенту, а якщо він зараз не йде — найближче наступне."""
    from datetime import datetime, timezone
    now = int(now or time.time())
    year = datetime.fromtimestamp(now, timezone.utc).year
    windows = [w for w in (seasonal_window_for_year(event_type, y) for y in (year - 1, year, year + 1)) if w]
    for start, end in windows:
        if start <= now < end:
            return start, end
    upcoming = [w for w in windows if w[0] > now]
    return min(upcoming) if upcoming else None


def sync_seasonal_event_dates(force=False):
    """Ставить правильні дати сезонним івентам (не частіше разу на годину)."""
    global _EVENT_DATES_SYNCED_AT
    now = int(time.time())
    if not force and now - _EVENT_DATES_SYNCED_AT < 3600:
        return
    _EVENT_DATES_SYNCED_AT = now
    conn = get_connection()
    if not conn:
        return
    cursor = conn.cursor()
    try:
        cursor.execute('SELECT id, event_type, start_date, end_date, is_active, name FROM seasonal_events')
        for event_id, event_type, start_date, end_date, is_active, name in cursor.fetchall():
            if event_type == 'christmas' and name != NEW_YEAR_EVENT_NAME:
                cursor.execute('UPDATE seasonal_events SET name = %s WHERE id = %s', (NEW_YEAR_EVENT_NAME, event_id))
            window = seasonal_window(event_type, now)
            if not window:
                continue
            if (int(start_date or 0), int(end_date or 0), bool(is_active)) == (window[0], window[1], True):
                continue
            old_end = int(end_date or 0)
            # Минулий сезон закінчився — новий сезон починається з нуля
            if old_end and old_end <= now and window[0] >= old_end:
                cursor.execute('DELETE FROM event_participation WHERE event_id = %s', (event_id,))
            cursor.execute(
                'UPDATE seasonal_events SET start_date = %s, end_date = %s, is_active = TRUE WHERE id = %s',
                (window[0], window[1], event_id))
            logger.info(f"📅 Івент {event_type} (ID {event_id}): нові дати {window[0]}–{window[1]}")
        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка оновлення дат івентів: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()


def get_active_events():
    """Отримує активні івенти"""
    sync_seasonal_event_dates()
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            SELECT * FROM seasonal_events 
            WHERE is_active = TRUE AND start_date <= %s AND end_date >= %s
            ORDER BY start_date DESC
        ''', (now, now))
        rows = cursor.fetchall()
        events = []
        for row in rows:
            events.append({
                'id': int(row[0]),
                'name': row[1],
                'event_type': row[2],
                'start_date': int(row[3]) if row[3] else 0,
                'end_date': int(row[4]) if row[4] else 0,
                'is_active': bool(row[5]),
                'special_reward_coins': int(row[6]) if row[6] else 0,
                'special_reward_xp': int(row[7]) if row[7] else 0,
                'description': row[8]
            })
        return events
    except Exception as e:
        logger.error(f"❌ Помилка отримання активних івентів: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def get_all_events():
    """Отримує всі івенти (тільки унікальні за назвою)"""
    sync_seasonal_event_dates()
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        # Отримуємо тільки унікальні івенти (останній запис для кожної назви)
        cursor.execute('''
            SELECT DISTINCT ON (name) *
            FROM seasonal_events
            ORDER BY name, start_date DESC
        ''')
        rows = cursor.fetchall()
        events = []
        for row in rows:
            events.append({
                'id': int(row[0]),
                'name': row[1],
                'event_type': row[2],
                'start_date': int(row[3]) if row[3] else 0,
                'end_date': int(row[4]) if row[4] else 0,
                'is_active': bool(row[5]),
                'special_reward_coins': int(row[6]) if row[6] else 0,
                'special_reward_xp': int(row[7]) if row[7] else 0,
                'description': row[8]
            })
        return events
    except Exception as e:
        logger.error(f"❌ Помилка отримання всіх івентів: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def cleanup_duplicate_events():
    """Видаляє дублікати івентів з бази даних"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        # Видаляємо дублікати, залишаючи тільки останній запис для кожної назви
        cursor.execute('''
            DELETE FROM seasonal_events
            WHERE id NOT IN (
                SELECT MAX(id)
                FROM seasonal_events
                GROUP BY name
            )
        ''')
        deleted = cursor.rowcount
        conn.commit()
        logger.info(f"✅ Видалено {deleted} дублікатів івентів")
        return True
    except Exception as e:
        logger.error(f"❌ Помилка видалення дублікатів: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def get_user_event_progress(user_id, event_id):
    """Отримує прогрес користувача в івенті"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM event_participation 
            WHERE user_id = %s AND event_id = %s
        ''', (user_id, event_id))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': int(row[0]),
            'event_id': int(row[1]),
            'user_id': int(row[2]),
            'chat_id': int(row[3]),
            'progress': int(row[4]) if row[4] else 0,
            'completed': bool(row[5]),
            'reward_claimed': bool(row[6]),
            'participated_at': int(row[7]) if row[7] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання прогресу івенту: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def update_event_progress(user_id, event_id, chat_id, progress_add=1):
    """Оновлює прогрес в івенті"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO event_participation (event_id, user_id, chat_id, progress, participated_at)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (event_id, user_id) DO UPDATE SET
                progress = event_participation.progress + %s
        ''', (event_id, user_id, chat_id, progress_add, now, progress_add))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка оновлення прогресу івенту: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def claim_event_reward(user_id, event_id):
    """Позначає нагороду за івент забраною. True лише перший раз (подвійне натискання не платить двічі)."""
    row = _q('''
        UPDATE event_participation
        SET reward_claimed = TRUE, completed = TRUE
        WHERE user_id = %s AND event_id = %s AND NOT COALESCE(reward_claimed, FALSE)
        RETURNING id
    ''', (user_id, event_id), fetch='one')
    return row is not None


# ============================================
# ФУНКЦІЇ ДЛЯ МУЛЬТИ-МОВНОСТІ
# ============================================

def get_user_language(user_id):
    """Отримує мову користувача"""
    conn = get_connection()
    if not conn:
        return 'uk'

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT language FROM user_languages WHERE user_id = %s', (user_id,))
        row = cursor.fetchone()
        if not row:
            return 'uk'
        return row[0]
    except Exception as e:
        logger.error(f"❌ Помилка отримання мови: {e}")
        return 'uk'
    finally:
        cursor.close()
        conn.close()


def update_user_username(user_id, username):
    """Оновлює username користувача в user_languages"""
    if not username:
        return False
    
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO user_languages (user_id, username, updated_at)
            VALUES (%s, %s, %s)
            ON CONFLICT (user_id) DO UPDATE SET
                username = EXCLUDED.username,
                updated_at = EXCLUDED.updated_at
        ''', (user_id, username, now))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка оновлення username: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def get_level_bonuses(level):
    """Отримує бонуси за рівень"""
    return {
        'coins_bonus': (level - 1) * 5,  # +5% монет за рівень
        'xp_bonus': (level - 1) * 2,  # +2% XP за рівень
        'power_bonus': (level - 1) * 1,  # +1% сили за рівень
        'duel_bonus': (level - 1) * 0.5  # +0.5% до дуелей за рівень
    }

def set_user_language(user_id, language, username=None):
    """Встановлює мову користувача"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO user_languages (user_id, language, username, updated_at)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (user_id) DO UPDATE SET
                language = EXCLUDED.language,
                username = COALESCE(EXCLUDED.username, user_languages.username),
                updated_at = EXCLUDED.updated_at
        ''', (user_id, language, username, now))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка встановлення мови: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


# ============================================
# ГЕНЕТИКА - НОВІ ФУНКЦІЇ
# ============================================

# Рідкості генів
GENE_RARITIES = {
    'C': {'name': 'Звичайний', 'color': '⚪', 'chance': 70, 'bonus_mult': 1},
    'R': {'name': 'Рідкісний', 'color': '🔵', 'chance': 20, 'bonus_mult': 2},
    'E': {'name': 'Епічний', 'color': '🟣', 'chance': 7, 'bonus_mult': 3},
    'L': {'name': 'Легендарний', 'color': '🟡', 'chance': 2.5, 'bonus_mult': 5},
    'S': {'name': 'Особливий', 'color': '🔴', 'chance': 0.5, 'bonus_mult': 10}
}

# Типи бонусів
BONUS_TYPES = {
    'weight_gain': {'name': 'Приріст ваги', 'desc': '+X% до приросту ваги'},
    'strength': {'name': 'Сила', 'desc': '+X% до сили в дуелі'},
    'luck': {'name': 'Удача', 'desc': '+X% шанс критичного удару'},
    'xp_bonus': {'name': 'Досвід', 'desc': '+X% до отриманого XP'},
    'coin_bonus': {'name': 'Монети', 'desc': '+X% до отриманих монет'},
    'mutation': {'name': 'Мутація', 'desc': 'Унікальна здібність'}
}

# Кольори хряків
COLOR_TYPES = {
    'normal': {'name': 'Звичайний', 'emoji': '🐷', 'chance': 60},
    'wild': {'name': 'Дикий', 'emoji': '🐗', 'chance': 20},
    'golden': {'name': 'Золотий', 'emoji': '✨', 'chance': 10},
    'rainbow': {'name': 'Веселка', 'emoji': '🌈', 'chance': 5},
    'cyber': {'name': 'Кібер', 'emoji': '🤖', 'chance': 3},
    'royal': {'name': 'Королівський', 'emoji': '👑', 'chance': 1.5},
    'void': {'name': 'Порожнеча', 'emoji': '🌑', 'chance': 0.5}
}


def get_hryak_genes(user_id, chat_id):
    """Отримує гени хряка користувача"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM hryak_genes
            WHERE user_id = %s AND chat_id = %s
        ''', (user_id, chat_id))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': int(row[0]),
            'user_id': int(row[1]),
            'chat_id': int(row[2]),
            'gene_rarity': row[3] or 'C',
            'bonus_type': row[4],
            'bonus_value': int(row[5]) if row[5] else 0,
            'color_type': row[6] or 'normal',
            'mutation_chance': float(row[7]) if row[7] else 0.05,
            'updated_at': int(row[8]) if row[8] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання генів: {e}")
        return None
    finally:
        cursor.close()
        conn.close()


def create_hryak_genes(user_id, chat_id, gene_rarity='C', bonus_type=None, bonus_value=0, color_type='normal'):
    """Створює гени для хряка"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO hryak_genes (user_id, chat_id, gene_rarity, bonus_type, bonus_value, color_type, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id, chat_id) DO UPDATE SET
                gene_rarity = EXCLUDED.gene_rarity,
                bonus_type = EXCLUDED.bonus_type,
                bonus_value = EXCLUDED.bonus_value,
                color_type = EXCLUDED.color_type,
                updated_at = EXCLUDED.updated_at
        ''', (user_id, chat_id, gene_rarity, bonus_type, bonus_value, color_type, now))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка створення генів: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def calculate_offspring_genes(father_genes, mother_genes):
    """
    Розраховує гени потомства на основі генів батьків
    Повертає: gene_rarity, bonus_type, bonus_value, color_type, has_mutation
    """
    import random
    
    # Визначаємо рідкість гена потомства
    father_rarity = father_genes.get('gene_rarity', 'C') if father_genes else 'C'
    mother_rarity = mother_genes.get('gene_rarity', 'C') if mother_genes else 'C'
    
    # Шанс на підвищення рідкості (5% на кожну рідкість вище)
    rarity_upgrade_chance = 0.05
    if father_rarity != mother_rarity:
        rarity_upgrade_chance += 0.03  # Бонус за різні гени
    
    # Визначаємо базову рідкість (середня або краща)
    rarity_order = ['C', 'R', 'E', 'L', 'S']
    father_idx = rarity_order.index(father_rarity) if father_rarity in rarity_order else 0
    mother_idx = rarity_order.index(mother_rarity) if mother_rarity in rarity_order else 0
    
    # Базова рідкість - середня або краща з шансом
    if random.random() < 0.6:  # 60% шанс взяти кращий ген
        base_rarity_idx = max(father_idx, mother_idx)
    else:  # 40% шанс середнього
        base_rarity_idx = (father_idx + mother_idx) // 2
    
    # Перевірка на підвищення рідкості
    if random.random() < rarity_upgrade_chance and base_rarity_idx < len(rarity_order) - 1:
        base_rarity_idx += 1
    
    offspring_rarity = rarity_order[base_rarity_idx]
    
    # Визначаємо тип бонусу (успадковується від одного з батьків)
    bonus_type = None
    bonus_value = 0
    
    father_bonus = father_genes.get('bonus_type') if father_genes else None
    mother_bonus = mother_genes.get('bonus_type') if mother_genes else None
    
    if father_bonus and mother_bonus:
        # Обидва мають бонус - обираємо випадково або комбінуємо
        if random.random() < 0.5:
            bonus_type = father_bonus
            bonus_value = father_genes.get('bonus_value', 0)
        else:
            bonus_type = mother_bonus
            bonus_value = mother_genes.get('bonus_value', 0)
    elif father_bonus:
        bonus_type = father_bonus
        bonus_value = father_genes.get('bonus_value', 0)
    elif mother_bonus:
        bonus_type = mother_bonus
        bonus_value = mother_genes.get('bonus_value', 0)
    
    # Розраховуємо значення бонусу на основі рідкості
    if bonus_type:
        rarity_mult = GENE_RARITIES.get(offspring_rarity, {}).get('bonus_mult', 1)
        bonus_value = int(bonus_value * rarity_mult * random.uniform(0.8, 1.2))
    
    # Визначаємо колір потомства
    father_color = father_genes.get('color_type', 'normal') if father_genes else 'normal'
    mother_color = mother_genes.get('color_type', 'normal') if mother_genes else 'normal'
    
    # 70% шанс успадкувати один з батьківських кольорів
    if random.random() < 0.7:
        offspring_color = random.choice([father_color, mother_color])
    else:
        # 30% шанс на новий колір на основі ймовірностей
        rand = random.random() * 100
        cumulative = 0
        offspring_color = 'normal'
        for color, data in COLOR_TYPES.items():
            cumulative += data['chance']
            if rand <= cumulative:
                offspring_color = color
                break
    
    # Перевірка на мутацію (1-5% залежно від генів)
    father_mutation_chance = father_genes.get('mutation_chance', 0.05) if father_genes else 0.05
    mother_mutation_chance = mother_genes.get('mutation_chance', 0.05) if mother_genes else 0.05
    mutation_chance = (father_mutation_chance + mother_mutation_chance) / 2
    
    has_mutation = random.random() < mutation_chance
    
    return {
        'gene_rarity': offspring_rarity,
        'bonus_type': bonus_type,
        'bonus_value': bonus_value,
        'color_type': offspring_color,
        'has_mutation': has_mutation
    }


def breed_hryaks(father_user_id, mother_user_id, chat_id, father_hryak, mother_hryak):
    """
    Схрещує двох хряків та створює потомство
    Повертає: {'success': bool, 'child': dict, 'error': str}
    """
    import random
    
    # Отримуємо гени батьків
    father_genes = get_hryak_genes(father_user_id, chat_id)
    mother_genes = get_hryak_genes(mother_user_id, chat_id)
    
    # Розраховуємо гени потомства
    offspring_genes = calculate_offspring_genes(father_genes, mother_genes)
    
    # Розраховуємо вагу потомства (середня батьків + рандом)
    father_weight = father_hryak.get('weight', 10) if father_hryak else 10
    mother_weight = mother_hryak.get('weight', 10) if mother_hryak else 10
    
    # Вага = середня + генетичний бонус + рандом
    base_weight = (father_weight + mother_weight) // 2
    gene_bonus = GENE_RARITIES.get(offspring_genes['gene_rarity'], {}).get('bonus_mult', 1) * 2
    random_variance = random.randint(-5, 10)
    child_weight = max(1, base_weight + gene_bonus + random_variance)
    
    # Визначаємо назву особливості
    inherited_trait = ""
    if offspring_genes['has_mutation']:
        inherited_trait = "🧬 Мутація!"
    elif offspring_genes['gene_rarity'] in ['L', 'S']:
        inherited_trait = f"⭐ {GENE_RARITIES[offspring_genes['gene_rarity']]['name']}"
    elif offspring_genes['bonus_type']:
        bonus_name = BONUS_TYPES.get(offspring_genes['bonus_type'], {}).get('name', 'Бонус')
        inherited_trait = f"+{offspring_genes['bonus_value']}% {bonus_name}"
    
    # Створюємо запис про дитину
    child_name = f"Нащадок {father_hryak['name'][:10]} та {mother_hryak['name'][:10]}"
    
    # Генеруємо унікальне ім'я на основі кольору
    color_emoji = COLOR_TYPES.get(offspring_genes['color_type'], {}).get('emoji', '🐷')
    child_name = f"{color_emoji} {offspring_genes['gene_rarity']}-{random.randint(1, 999)}"
    
    success = add_child(
        user_id=father_user_id,  # Власник = батько
        chat_id=chat_id,
        father_user_id=father_user_id,
        mother_user_id=mother_user_id,
        name=child_name,
        weight=child_weight,
        inherited_trait=inherited_trait
    )
    
    if not success:
        return {'success': False, 'error': 'Не вдалося створити потомство'}
    
    # Зберігаємо гени дитини (для майбутнього використання)
    # Note: add_child повертає ID дитини, але нам потрібно оновити з генами
    
    return {
        'success': True,
        'child': {
            'name': child_name,
            'weight': child_weight,
            'gene_rarity': offspring_genes['gene_rarity'],
            'bonus_type': offspring_genes['bonus_type'],
            'bonus_value': offspring_genes['bonus_value'],
            'color_type': offspring_genes['color_type'],
            'has_mutation': offspring_genes['has_mutation'],
            'inherited_trait': inherited_trait
        }
    }


def update_child_genes(child_id, gene_rarity, bonus_type=None, bonus_value=0, color_type='normal'):
    """Оновлює гени дитини (використовується при народженні)"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        # Отримуємо user_id та chat_id з дитини
        cursor.execute('SELECT user_id, chat_id FROM children WHERE id = %s', (child_id,))
        row = cursor.fetchone()
        if not row:
            return False
        
        user_id, chat_id = int(row[0]), int(row[1])
        now = int(time.time())
        
        cursor.execute('''
            INSERT INTO hryak_genes (user_id, chat_id, gene_rarity, bonus_type, bonus_value, color_type, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id, chat_id) DO UPDATE SET
                gene_rarity = EXCLUDED.gene_rarity,
                bonus_type = EXCLUDED.bonus_type,
                bonus_value = EXCLUDED.bonus_value,
                color_type = EXCLUDED.color_type,
                updated_at = EXCLUDED.updated_at
        ''', (user_id, chat_id, gene_rarity, bonus_type, bonus_value, color_type, now))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка оновлення генів дитини: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def get_genetic_compatibility(father_user_id, mother_user_id, chat_id):
    """
    Перевіряє генетичну сумісність пари
    Повертає: {'compatibility': str, 'bonus_chance': float, 'mutation_chance': float}
    """
    father_genes = get_hryak_genes(father_user_id, chat_id)
    mother_genes = get_hryak_genes(mother_user_id, chat_id)
    
    if not father_genes or not mother_genes:
        return {'compatibility': 'unknown', 'bonus_chance': 0.5, 'mutation_chance': 0.05}
    
    # Сумісність за рідкістю
    father_rarity = father_genes.get('gene_rarity', 'C')
    mother_rarity = mother_genes.get('gene_rarity', 'C')
    
    rarity_order = ['C', 'R', 'E', 'L', 'S']
    father_idx = rarity_order.index(father_rarity) if father_rarity in rarity_order else 0
    mother_idx = rarity_order.index(mother_rarity) if mother_rarity in rarity_order else 0
    
    # Чим ближчі рідкості - тим вища сумісність
    rarity_diff = abs(father_idx - mother_idx)
    compatibility_score = max(0, 100 - (rarity_diff * 15))
    
    if compatibility_score >= 85:
        compatibility = 'Ідеальна'
    elif compatibility_score >= 70:
        compatibility = 'Висока'
    elif compatibility_score >= 50:
        compatibility = 'Середня'
    else:
        compatibility = 'Низька'
    
    # Шанс на бонус залежить від сумісності
    bonus_chance = 0.3 + (compatibility_score / 200)
    
    # Шанс на мутацію
    mutation_chance = (father_genes.get('mutation_chance', 0.05) + mother_genes.get('mutation_chance', 0.05)) / 2
    
    return {
        'compatibility': compatibility,
        'bonus_chance': bonus_chance,
        'mutation_chance': mutation_chance
    }


# ============================================
# ГІЛЬДІЙНІ ВІЙНИ - НОВІ ФУНКЦІЇ
# ============================================

# Типи територій
TERRITORY_TYPES = {
    'mine': {'name': 'Шахта', 'bonus_type': 'coins', 'bonus_value': 100, 'income': 50},
    'forest': {'name': 'Ліс', 'bonus_type': 'xp', 'bonus_value': 50, 'income': 25},
    'castle': {'name': 'Замок', 'bonus_type': 'power', 'bonus_value': 10, 'income': 100},
    'temple': {'name': 'Храм', 'bonus_type': 'blessing', 'bonus_value': 5, 'income': 75},
    'market': {'name': 'Ринок', 'bonus_type': 'trade', 'bonus_value': 15, 'income': 120},
    'fortress': {'name': 'Фортеця', 'bonus_type': 'defense', 'bonus_value': 20, 'income': 80}
}


def create_territory(name, territory_type, owner_guild_id=None):
    """Створює нову територію"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        now = int(time.time())
        territory_data = TERRITORY_TYPES.get(territory_type, TERRITORY_TYPES['mine'])
        
        cursor.execute('''
            INSERT INTO guild_territories (name, owner_guild_id, bonus_type, bonus_value, captured_at, income_per_hour, last_income_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        ''', (name, owner_guild_id, territory_data['bonus_type'], territory_data['bonus_value'], 
              now, territory_data['income'], now))
        
        territory_id = cursor.fetchone()[0]
        conn.commit()
        return territory_id
    except Exception as e:
        logger.error(f"❌ Помилка створення території: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def get_all_territories():
    """Отримує всі території"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT gt.id, gt.name, gt.owner_guild_id, gt.bonus_type, 
                   gt.bonus_value, gt.captured_at, gt.income_per_hour, 
                   gt.last_income_at, g.name as guild_name
            FROM guild_territories gt
            LEFT JOIN guilds g ON gt.owner_guild_id = g.id
            ORDER BY gt.income_per_hour DESC
        ''')
        rows = cursor.fetchall()

        territories = []
        for row in rows:
            territories.append({
                'id': int(row[0]),
                'name': row[1],
                'owner_guild_id': int(row[2]) if row[2] else None,
                'bonus_type': row[3],
                'bonus_value': int(row[4]) if row[4] else 0,
                'captured_at': int(row[5]) if row[5] else 0,
                'income_per_hour': int(row[6]) if row[6] else 0,
                'last_income_at': int(row[7]) if row[7] else 0,
                'guild_name': row[8]
            })
        logger.info(f"✅ Отримано {len(territories)} територій")
        return territories
    except Exception as e:
        logger.error(f"❌ Помилка отримання територій: {e}", exc_info=True)
        return []
    finally:
        cursor.close()
        conn.close()


def get_territory(territory_id):
    """Отримує територію за ID"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT gt.*, g.name as guild_name
            FROM guild_territories gt
            LEFT JOIN guilds g ON gt.owner_guild_id = g.id
            WHERE gt.id = %s
        ''', (territory_id,))
        row = cursor.fetchone()
        
        if not row:
            return None
            
        return {
            'id': int(row[0]),
            'name': row[1],
            'owner_guild_id': int(row[2]) if row[2] else None,
            'guild_name': row[3],
            'bonus_type': row[4],
            'bonus_value': int(row[5]) if row[5] else 0,
            'captured_at': int(row[6]) if row[6] else 0,
            'income_per_hour': int(row[7]) if row[7] else 0,
            'last_income_at': int(row[8]) if row[8] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання території: {e}")
        return None
    finally:
        cursor.close()
        conn.close()


def capture_territory(territory_id, guild_id):
    """Захоплює територію"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            UPDATE guild_territories
            SET owner_guild_id = %s, captured_at = %s, last_income_at = %s
            WHERE id = %s
        ''', (guild_id, now, now, territory_id))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка захоплення території: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def collect_territory_income(guild_id):
    """Збирає дохід з всіх територій гільдії"""
    logger.info(f"💰 Збір доходу для гільдії {guild_id}")
    
    conn = get_connection()
    if not conn:
        return {'coins': 0, 'xp': 0}

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            SELECT id, name, owner_guild_id, bonus_type, bonus_value, 
                   captured_at, income_per_hour, last_income_at
            FROM guild_territories
            WHERE owner_guild_id = %s
        ''', (guild_id,))
        rows = cursor.fetchall()

        total_coins = 0
        total_xp = 0
        territories_count = 0

        for row in rows:
            territory_id = int(row[0])
            territory_name = row[1]
            bonus_type = row[3]
            income = int(row[6]) if row[6] else 0  # income_per_hour
            last_income = int(row[7]) if row[7] else 0  # last_income_at

            # Розраховуємо скільки годин пройшло
            hours_passed = (now - last_income) / 3600
            logger.info(f"📊 Територія {territory_name}: {hours_passed:.1f} год, дохід {income}/год")

            if hours_passed >= 1:
                income_amount = int(income * hours_passed)
                territories_count += 1

                if bonus_type == 'coins' or bonus_type == 'trade':
                    total_coins += income_amount
                    logger.info(f"  💰 +{income_amount} монет")
                elif bonus_type == 'xp':
                    total_xp += income_amount
                    logger.info(f"  ⭐ +{income_amount} XP")

                # Оновлюємо last_income_at
                cursor.execute('''
                    UPDATE guild_territories SET last_income_at = %s WHERE id = %s
                ''', (now, territory_id))

        conn.commit()
        logger.info(f"✅ Зібрано дохід: {total_coins} монет, {total_xp} XP з {territories_count} територій")
        return {'coins': total_coins, 'xp': total_xp}
    except Exception as e:
        logger.error(f"❌ Помилка збору доходу: {e}", exc_info=True)
        conn.rollback()
        return {'coins': 0, 'xp': 0}
    finally:
        cursor.close()
        conn.close()


# ============================================
# ГІЛЬДІЙНІ СКРИНЬКИ
# ============================================

def donate_to_chest(guild_id, user_id, item_type, item_name, quantity=1, username=None):
    """Вносить предмет до гільдійної скриньки"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())

        # Оновлюємо username в user_languages якщо вказано
        if username:
            cursor.execute('''
                INSERT INTO user_languages (user_id, username, updated_at)
                VALUES (%s, %s, %s)
                ON CONFLICT (user_id) DO UPDATE SET
                    username = EXCLUDED.username,
                    updated_at = EXCLUDED.updated_at
            ''', (user_id, username, now))

        # Перевіряємо чи вже є такий предмет
        cursor.execute('''
            SELECT id, quantity FROM guild_chests
            WHERE guild_id = %s AND item_type = %s AND item_name = %s
        ''', (guild_id, item_type, item_name))
        row = cursor.fetchone()

        if row:
            # Оновлюємо кількість
            cursor.execute('''
                UPDATE guild_chests SET quantity = quantity + %s WHERE id = %s
            ''', (quantity, int(row[0])))
        else:
            # Додаємо новий предмет
            cursor.execute('''
                INSERT INTO guild_chests (guild_id, item_type, item_name, quantity, donated_by_user_id, donated_at)
                VALUES (%s, %s, %s, %s, %s, %s)
            ''', (guild_id, item_type, item_name, quantity, user_id, now))

        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка внеску до скриньки: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def donate_coins_to_chest(guild_id, user_id, coins, username=None):
    """Вносить монети до гільдійної скриньки"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())

        # Оновлюємо username
        if username:
            cursor.execute('''
                INSERT INTO user_languages (user_id, username, updated_at)
                VALUES (%s, %s, %s)
                ON CONFLICT (user_id) DO UPDATE SET
                    username = EXCLUDED.username,
                    updated_at = EXCLUDED.updated_at
            ''', (user_id, username, now))

        # Перевіряємо чи вже є монети
        cursor.execute('''
            SELECT id, quantity FROM guild_chests
            WHERE guild_id = %s AND item_type = 'coins'
        ''', (guild_id,))
        row = cursor.fetchone()

        if row:
            cursor.execute('''
                UPDATE guild_chests SET quantity = quantity + %s WHERE id = %s
            ''', (coins, int(row[0])))
        else:
            cursor.execute('''
                INSERT INTO guild_chests (guild_id, item_type, item_name, quantity, donated_by_user_id, donated_at)
                VALUES (%s, 'coins', 'Монети', %s, %s, %s)
            ''', (guild_id, coins, user_id, now))

        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка внеску монет до скриньки: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def get_guild_chest(guild_id):
    """Отримує вміст гільдійної скриньки"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT gc.id, gc.guild_id, gc.item_type, gc.item_name, gc.quantity,
                   gc.donated_by_user_id, gc.donated_at, u.username as donor_name
            FROM guild_chests gc
            LEFT JOIN user_languages u ON gc.donated_by_user_id = u.user_id
            WHERE gc.guild_id = %s
            ORDER BY gc.quantity DESC
        ''', (guild_id,))
        rows = cursor.fetchall()

        items = []
        for row in rows:
            items.append({
                'id': int(row[0]),
                'guild_id': int(row[1]),
                'item_type': row[2],
                'item_name': row[3],
                'quantity': int(row[4]) if row[4] else 0,
                'donated_by_user_id': int(row[5]) if row[5] else None,
                'donor_name': row[7],
                'donated_at': int(row[6]) if row[6] else 0
            })
        return items
    except Exception as e:
        logger.error(f"❌ Помилка отримання скриньки: {e}")
        return []
    finally:
        cursor.close()
        conn.close()


def withdraw_from_chest(guild_id, item_id, quantity=1):
    """Виводить предмет з гільдійної скриньки (старий метод)"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        # Перевіряємо кількість
        cursor.execute('SELECT quantity FROM guild_chests WHERE id = %s AND guild_id = %s', (item_id, guild_id))
        row = cursor.fetchone()

        if not row or row[0] < quantity:
            return False

        if quantity == row[0]:
            cursor.execute('DELETE FROM guild_chests WHERE id = %s', (item_id,))
        else:
            cursor.execute('UPDATE guild_chests SET quantity = quantity - %s WHERE id = %s', (quantity, item_id))

        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка виводу зі скриньки: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def withdraw_guild_item_to_user(guild_id, user_id, chat_id, item_id, quantity=1):
    """
    Виводить предмет з гільдійної скриньки в особистий інвентар користувача
    Повертає: {'success': bool, 'item': dict, 'error': str}
    """
    conn = get_connection()
    if not conn:
        return {'success': False, 'error': 'Помилка БД'}

    cursor = conn.cursor()
    try:
        # Отримуємо предмет з гільдійної скриньки
        cursor.execute('''
            SELECT * FROM guild_items
            WHERE id = %s AND guild_id = %s
        ''', (item_id, guild_id))
        row = cursor.fetchone()

        if not row:
            return {'success': False, 'error': 'Предмет не знайдено'}

        item_quantity = int(row[7]) if row[7] else 0
        if item_quantity < quantity:
            return {'success': False, 'error': 'Недостатньо предметів'}

        # Створюємо предмет в інвентарі користувача
        now = int(time.time())
        item_data = {
            'id': int(row[0]),
            'item_type': row[2],
            'item_name': row[3],
            'rarity': row[4],
            'bonus_type': row[5],
            'bonus_value': int(row[6]) if row[6] else 0
        }

        # Додаємо до інвентарю користувача
        cursor.execute('''
            INSERT INTO user_items (user_id, chat_id, item_type, item_name, rarity,
                                   bonus_type, bonus_value, quantity, obtained_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id, chat_id, item_type, item_name) DO UPDATE SET
                quantity = user_items.quantity + EXCLUDED.quantity,
                bonus_value = GREATEST(user_items.bonus_value, EXCLUDED.bonus_value)
        ''', (user_id, chat_id, item_data['item_type'], item_data['item_name'],
              item_data['rarity'], item_data['bonus_type'], item_data['bonus_value'], quantity, now))

        # Видаляємо з гільдійної скриньки
        if quantity >= item_quantity:
            cursor.execute('DELETE FROM guild_items WHERE id = %s', (item_id,))
        else:
            cursor.execute('UPDATE guild_items SET quantity = quantity - %s WHERE id = %s', (quantity, item_id))

        conn.commit()

        return {
            'success': True,
            'item': {
                'name': item_data['item_name'],
                'type': item_data['item_type'],
                'rarity': item_data['rarity'],
                'bonus_type': item_data['bonus_type'],
                'bonus_value': item_data['bonus_value'],
                'quantity': quantity
            }
        }
    except Exception as e:
        logger.error(f"❌ Помилка виводу предмета: {e}")
        conn.rollback()
        return {'success': False, 'error': str(e)}
    finally:
        cursor.close()
        conn.close()


def use_item(user_id, chat_id, item_id):
    """
    Використовує предмет (дає баф)
    Повертає: {'success': bool, 'effect': str, 'duration': int, 'bonus_type': str}
    """
    conn = get_connection()
    if not conn:
        return {'success': False, 'error': 'Помилка БД'}

    cursor = conn.cursor()
    try:
        # Отримуємо предмет
        cursor.execute('''
            SELECT * FROM user_items
            WHERE id = %s AND user_id = %s AND chat_id = %s
        ''', (item_id, user_id, chat_id))
        row = cursor.fetchone()

        if not row:
            return {'success': False, 'error': 'Предмет не знайдено'}

        quantity = int(row[7]) if row[7] else 0
        if quantity <= 0:
            return {'success': False, 'error': 'Предметів немає'}

        item_type = row[3]
        bonus_type = row[6]
        bonus_value = int(row[7]) if row[7] else 0
        rarity = row[5]

        # Розрахунок ефекту
        rarity_mult = ITEM_RARITIES.get(rarity, {}).get('bonus_mult', 1)
        effect_value = bonus_value * rarity_mult

        # Тривалість залежить від типу
        duration = 3600  # 1 година за замовчуванням
        if item_type == 'consumable':
            duration = 1800  # 30 хвилин
        elif rarity == 'legendary':
            duration = 7200  # 2 години
        elif rarity == 'mythic':
            duration = 14400  # 4 години

        # Видаляємо предмет (споживний)
        if item_type == 'consumable':
            if quantity == 1:
                cursor.execute('DELETE FROM user_items WHERE id = %s', (item_id,))
            else:
                cursor.execute('UPDATE user_items SET quantity = quantity - 1 WHERE id = %s', (item_id,))
            conn.commit()

        # Формуємо опис ефекту
        if bonus_type == 'remove_cooldown':
            effect_desc = "Знято кулдаун з годування"
        elif bonus_type == 'remove_trachen_cooldown':
            effect_desc = "Знято кулдаун з трахену"
        elif bonus_type == 'remove_child_train_cooldown':
            effect_desc = "Знято кулдаун з тренування дітей"
        else:
            effect_desc = f"+{effect_value} {bonus_type}"

        return {
            'success': True,
            'effect': effect_desc,
            'duration': duration,
            'item_name': row[4],
            'bonus_type': bonus_type
        }
    except Exception as e:
        logger.error(f"❌ Помилка використання предмета: {e}")
        conn.rollback()
        return {'success': False, 'error': str(e)}
    finally:
        cursor.close()
        conn.close()


# ============================================
# ГІЛЬДІЙНІ ВІЙНИ
# ============================================

def declare_war(attacker_guild_id, defender_guild_id, territory_id=None):
    """Оголошує війну між гільдіями"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO guild_wars (attacker_guild_id, defender_guild_id, territory_id, started_at, status)
            VALUES (%s, %s, %s, %s, 'active')
            RETURNING id
        ''', (attacker_guild_id, defender_guild_id, territory_id, now))
        
        war_id = cursor.fetchone()[0]
        conn.commit()
        return war_id
    except Exception as e:
        logger.error(f"❌ Помилка оголошення війни: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def join_war(war_id, user_id, guild_id):
    """Гравець приєднується до війни"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO guild_war_participants (war_id, user_id, guild_id, joined_at)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT DO NOTHING
        ''', (war_id, user_id, guild_id, now))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка приєднання до війни: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def add_war_contribution(war_id, user_id, guild_id, contribution):
    """Додає внесок у війну"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE guild_war_participants
            SET contribution = contribution + %s,
                battles_fought = battles_fought + 1
            WHERE war_id = %s AND user_id = %s AND guild_id = %s
        ''', (contribution, war_id, user_id, guild_id))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка додавання внеску: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def end_war(war_id, winner_guild_id):
    """Завершує війну"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        
        # Отримуємо інформацію про війну
        cursor.execute('''
            SELECT territory_id FROM guild_wars WHERE id = %s
        ''', (war_id,))
        row = cursor.fetchone()
        
        if row and row[0]:
            # Передаємо територію переможцю
            cursor.execute('''
                UPDATE guild_territories SET owner_guild_id = %s WHERE id = %s
            ''', (winner_guild_id, int(row[0])))
        
        # Завершуємо війну
        cursor.execute('''
            UPDATE guild_wars
            SET status = 'ended', ended_at = %s, winner_guild_id = %s
            WHERE id = %s
        ''', (now, winner_guild_id, war_id))
        
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка завершення війни: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def get_active_wars(guild_id=None):
    """Отримує активні війни"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        if guild_id:
            cursor.execute('''
                SELECT gw.*, 
                    ag.name as attacker_name, 
                    dg.name as defender_name
                FROM guild_wars gw
                JOIN guilds ag ON gw.attacker_guild_id = ag.id
                JOIN guilds dg ON gw.defender_guild_id = dg.id
                WHERE gw.status = 'active' AND (gw.attacker_guild_id = %s OR gw.defender_guild_id = %s)
            ''', (guild_id, guild_id))
        else:
            cursor.execute('''
                SELECT gw.*, 
                    ag.name as attacker_name, 
                    dg.name as defender_name
                FROM guild_wars gw
                JOIN guilds ag ON gw.attacker_guild_id = ag.id
                JOIN guilds dg ON gw.defender_guild_id = dg.id
                WHERE gw.status = 'active'
            ''')
        
        rows = cursor.fetchall()
        wars = []
        for row in rows:
            wars.append({
                'id': int(row[0]),
                'attacker_guild_id': int(row[1]),
                'defender_guild_id': int(row[2]),
                'territory_id': int(row[3]) if row[3] else None,
                'status': row[4],
                'started_at': int(row[5]) if row[5] else 0,
                'ended_at': int(row[6]) if row[6] else 0,
                'winner_guild_id': int(row[7]) if row[7] else None,
                'attacker_score': int(row[8]) if row[8] else 0,
                'defender_score': int(row[9]) if row[9] else 0,
                'attacker_name': row[10],
                'defender_name': row[11]
            })
        return wars
    except Exception as e:
        logger.error(f"❌ Помилка отримання воєн: {e}")
        return []
    finally:
        cursor.close()
        conn.close()


# ============================================
# ГІЛЬДІЙНІ БОСИ
# ============================================

def spawn_guild_boss(name, level, health, damage, reward_coins, reward_xp, owner_guild_id=None):
    """Створює боса для гільдії"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO guild_bosses (name, level, health, max_health, damage, reward_coins, reward_xp, 
                                      owner_guild_id, spawn_date, is_active)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
            RETURNING id
        ''', (name, level, health, health, damage, reward_coins, reward_xp, owner_guild_id, now))
        
        boss_id = cursor.fetchone()[0]
        conn.commit()
        return boss_id
    except Exception as e:
        logger.error(f"❌ Помилка створення боса гільдії: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def attack_guild_boss(boss_id, user_id, guild_id, damage):
    """Атакує боса гільдії"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        now = int(time.time())

        # Перевіряємо чи існує запис
        cursor.execute('''
            SELECT id, damage_dealt FROM guild_boss_participants
            WHERE boss_id = %s AND user_id = %s AND guild_id = %s
        ''', (boss_id, user_id, guild_id))
        
        existing = cursor.fetchone()
        
        if existing:
            # Оновлюємо шкоду
            new_damage = int(existing[1]) + damage
            cursor.execute('''
                UPDATE guild_boss_participants
                SET damage_dealt = %s, joined_at = %s
                WHERE boss_id = %s AND user_id = %s AND guild_id = %s
            ''', (new_damage, now, boss_id, user_id, guild_id))
        else:
            # Створюємо новий запис
            cursor.execute('''
                INSERT INTO guild_boss_participants (boss_id, user_id, guild_id, damage_dealt, joined_at)
                VALUES (%s, %s, %s, %s, %s)
            ''', (boss_id, user_id, guild_id, damage, now))

        # Отримуємо поточне здоров'я
        cursor.execute('SELECT health, max_health FROM guild_bosses WHERE id = %s', (boss_id,))
        row = cursor.fetchone()
        
        if not row:
            return None
        
        current_health = int(row[0])
        max_health = int(row[1])
        new_health = max(0, current_health - damage)
        
        # Оновлюємо здоров'я
        cursor.execute('UPDATE guild_bosses SET health = %s WHERE id = %s', (new_health, boss_id))
        
        # Перевіряємо чи переможений
        if new_health <= 0:
            cursor.execute('''
                UPDATE guild_bosses
                SET is_active = FALSE, defeat_date = %s, defeated_by_guild_id = %s,
                    defeat_count = COALESCE(defeat_count, 0) + 1
                WHERE id = %s
            ''', (now, guild_id, boss_id))
            conn.commit()
            return {'defeated': True, 'boss_id': boss_id}
        
        conn.commit()
        return {'defeated': False, 'remaining_health': new_health, 'max_health': max_health}
    except Exception as e:
        logger.error(f"❌ Помилка атаки боса гільдії: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def get_active_guild_boss(guild_id):
    """Отримує активного боса гільдії"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT id, name, level, health, max_health, damage, reward_coins, reward_xp,
                   owner_guild_id, spawn_date, is_active, defeat_date, defeated_by_guild_id, defeat_count
            FROM guild_bosses
            WHERE owner_guild_id = %s AND is_active = TRUE
            ORDER BY spawn_date DESC
            LIMIT 1
        ''', (guild_id,))

        row = cursor.fetchone()
        if not row:
            return None

        return {
            'id': int(row[0]),
            'name': row[1],
            'level': int(row[2]),
            'health': int(row[3]),
            'max_health': int(row[4]),
            'damage': int(row[5]),
            'reward_coins': int(row[6]),
            'reward_xp': int(row[7]),
            'owner_guild_id': int(row[8]),
            'spawn_date': int(row[9]) if row[9] else 0,
            'is_active': bool(row[10]),
            'defeat_date': int(row[11]) if row[11] else 0,
            'defeated_by_guild_id': int(row[12]) if row[12] else None,
            'defeat_count': int(row[13]) if row[13] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання активного боса гільдії: {e}")
        return None
    finally:
        cursor.close()
        conn.close()


def get_guild_boss_participants(boss_id):
    """Отримує учасників бою з босом"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT gbp.*, u.username
            FROM guild_boss_participants gbp
            LEFT JOIN user_languages u ON gbp.user_id = u.user_id
            WHERE gbp.boss_id = %s
            ORDER BY gbp.damage_dealt DESC
        ''', (boss_id,))

        rows = cursor.fetchall()
        participants = []
        for row in rows:
            participants.append({
                'id': int(row[0]),
                'boss_id': int(row[1]),
                'user_id': int(row[2]),
                'guild_id': int(row[3]),
                'damage_dealt': int(row[4]),
                'joined_at': int(row[5]),
                'username': row[6]
            })
        return participants
    except Exception as e:
        logger.error(f"❌ Помилка отримання учасників боса гільдії: {e}")
        return []
    finally:
        cursor.close()
        conn.close()


def get_last_guild_boss_attack_time(user_id, boss_id):
    """Отримує час останньої атаки боса гільдії"""
    conn = get_connection()
    if not conn:
        return 0

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT joined_at FROM guild_boss_participants
            WHERE user_id = %s AND boss_id = %s
            ORDER BY joined_at DESC LIMIT 1
        ''', (user_id, boss_id))
        row = cursor.fetchone()
        return int(row[0]) if row else 0
    except Exception as e:
        logger.error(f"❌ Помилка отримання часу атаки гільдії: {e}")
        return 0
    finally:
        cursor.close()
        conn.close()


def save_guild_boss_attack_time(user_id, boss_id, timestamp):
    """Зберігає час атаки боса гільдії (оновлює існуючий запис)"""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    try:
        # Отримуємо guild_id з боса
        cursor.execute('SELECT owner_guild_id FROM guild_bosses WHERE id = %s', (boss_id,))
        row = cursor.fetchone()
        if not row:
            return

        guild_id = row[0]

        # Перевіряємо чи існує запис
        cursor.execute('''
            SELECT id FROM guild_boss_participants
            WHERE boss_id = %s AND user_id = %s AND guild_id = %s
        ''', (boss_id, user_id, guild_id))
        
        existing = cursor.fetchone()
        
        if existing:
            # Оновлюємо час атаки
            cursor.execute('''
                UPDATE guild_boss_participants
                SET joined_at = %s
                WHERE boss_id = %s AND user_id = %s AND guild_id = %s
            ''', (timestamp, boss_id, user_id, guild_id))
        else:
            # Створюємо новий запис
            cursor.execute('''
                INSERT INTO guild_boss_participants (boss_id, user_id, guild_id, damage_dealt, joined_at)
                VALUES (%s, %s, %s, 0, %s)
            ''', (boss_id, user_id, guild_id, timestamp))

        conn.commit()
    except Exception as e:
        logger.error(f"❌ Помилка збереження часу атаки гільдії: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()


# ============================================
# ГІЛЬДІЙНІ ВОЇНИ (СВИНАРІ) - НОВІ ФУНКЦІЇ
# ============================================

# Типи воїнів
WARRIOR_TYPES = {
    'regular': {'name': 'Свинар', 'cost': 100, 'power': 10, 'emoji': '🐷'},
    'matochnik': {'name': 'Свинар-Маточник', 'cost': 500, 'power': 60, 'emoji': '🐗'},
    'elite': {'name': 'Елітний Свинар', 'cost': 1000, 'power': 150, 'emoji': '⚔️'},
    'legendary': {'name': 'Легендарний Герой', 'cost': 5000, 'power': 1000, 'emoji': '👑'}
}


def buy_warrior(guild_id, warrior_type='regular', quantity=1):
    """Купує воїнів для гільдії"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        warrior_data = WARRIOR_TYPES.get(warrior_type, WARRIOR_TYPES['regular'])
        total_power = warrior_data['power'] * quantity
        
        # Перевіряємо чи вже є такі воїни
        cursor.execute('''
            SELECT id, quantity, power FROM guild_warriors
            WHERE guild_id = %s AND warrior_type = %s
        ''', (guild_id, warrior_type))
        row = cursor.fetchone()
        
        if row:
            # Оновлюємо кількість
            new_quantity = int(row[1]) + quantity
            new_power = int(row[2]) + (warrior_data['power'] * quantity)
            cursor.execute('''
                UPDATE guild_warriors SET quantity = %s, power = %s WHERE id = %s
            ''', (new_quantity, new_power, int(row[0])))
        else:
            # Додаємо нових воїнів
            cursor.execute('''
                INSERT INTO guild_warriors (guild_id, warrior_type, quantity, power, hired_at)
                VALUES (%s, %s, %s, %s, %s)
            ''', (guild_id, warrior_type, quantity, total_power, now))
        
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка купівлі воїнів: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def get_guild_warriors(guild_id):
    """Отримує всіх воїнів гільдії"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM guild_warriors
            WHERE guild_id = %s
            ORDER BY power DESC
        ''', (guild_id,))
        rows = cursor.fetchall()
        
        warriors = []
        for row in rows:
            warriors.append({
                'id': int(row[0]),
                'guild_id': int(row[1]),
                'warrior_type': row[2],
                'quantity': int(row[3]) if row[3] else 0,
                'power': int(row[4]) if row[4] else 0,
                'hired_at': int(row[5]) if row[5] else 0
            })
        return warriors
    except Exception as e:
        logger.error(f"❌ Помилка отримання воїнів: {e}")
        return []
    finally:
        cursor.close()
        conn.close()


def get_total_warrior_power(guild_id):
    """Отримує загальну силу воїнів гільдії"""
    warriors = get_guild_warriors(guild_id)
    total_power = sum(w['power'] for w in warriors)
    total_quantity = sum(w['quantity'] for w in warriors)
    return {'total_power': total_power, 'total_quantity': total_quantity, 'warriors': warriors}


def station_warriors(territory_id, guild_id, warrior_type, warrior_count):
    """Розміщує воїнів на захист території"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        warrior_data = WARRIOR_TYPES.get(warrior_type, WARRIOR_TYPES['regular'])
        defense_power = warrior_data['power'] * warrior_count
        
        # Перевіряємо чи вже є захист
        cursor.execute('''
            SELECT id, warrior_count, defense_power FROM territory_defense
            WHERE territory_id = %s AND guild_id = %s AND warrior_type = %s
        ''', (territory_id, guild_id, warrior_type))
        row = cursor.fetchone()
        
        if row:
            new_count = int(row[1]) + warrior_count
            new_power = int(row[2]) + defense_power
            cursor.execute('''
                UPDATE territory_defense SET warrior_count = %s, defense_power = %s WHERE id = %s
            ''', (new_count, new_power, int(row[0])))
        else:
            cursor.execute('''
                INSERT INTO territory_defense (territory_id, guild_id, warrior_type, warrior_count, defense_power, stationed_at)
                VALUES (%s, %s, %s, %s, %s, %s)
            ''', (territory_id, guild_id, warrior_type, warrior_count, defense_power, now))
        
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка розміщення воїнів: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def get_territory_defense(territory_id):
    """Отримує захист території"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT td.*, g.name as guild_name
            FROM territory_defense td
            JOIN guilds g ON td.guild_id = g.id
            WHERE td.territory_id = %s
            ORDER BY td.defense_power DESC
        ''', (territory_id,))
        rows = cursor.fetchall()
        
        defense = []
        total_power = 0
        for row in rows:
            power = int(row[5]) if row[5] else 0
            total_power += power
            defense.append({
                'id': int(row[0]),
                'territory_id': int(row[1]),
                'guild_id': int(row[2]),
                'guild_name': row[3],
                'warrior_type': row[4],
                'warrior_count': int(row[5]) if row[5] else 0,
                'defense_power': power,
                'stationed_at': int(row[6]) if row[6] else 0
            })
        
        return {'defense': defense, 'total_power': total_power}
    except Exception as e:
        logger.error(f"❌ Помилка отримання захисту: {e}")
        return {'defense': [], 'total_power': 0}
    finally:
        cursor.close()
        conn.close()


def remove_warriors_from_guild(guild_id, warrior_type, quantity):
    """Видаляє воїнів з гільдії (після битви)"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT id, quantity FROM guild_warriors
            WHERE guild_id = %s AND warrior_type = %s
        ''', (guild_id, warrior_type))
        row = cursor.fetchone()
        
        if not row:
            return False
        
        new_quantity = int(row[1]) - quantity
        if new_quantity <= 0:
            cursor.execute('DELETE FROM guild_warriors WHERE id = %s', (int(row[0]),))
        else:
            warrior_data = WARRIOR_TYPES.get(warrior_type, WARRIOR_TYPES['regular'])
            new_power = warrior_data['power'] * new_quantity
            cursor.execute('''
                UPDATE guild_warriors SET quantity = %s, power = %s WHERE id = %s
            ''', (new_quantity, new_power, int(row[0])))
        
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка видалення воїнів: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def record_territory_battle(territory_id, attacker_guild_id, defender_guild_id, 
                            attacker_warriors, defender_warriors, 
                            attacker_loss, defender_loss, winner_guild_id):
    """Записує історію битви за територію"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO territory_battles (territory_id, attacker_guild_id, defender_guild_id,
                                          attacker_warriors, defender_warriors,
                                          attacker_loss, defender_loss, winner_guild_id, battle_date)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ''', (territory_id, attacker_guild_id, defender_guild_id,
              attacker_warriors, defender_warriors,
              attacker_loss, defender_loss, winner_guild_id, now))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка запису битви: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


# ============================================
# ПРЕДМЕТИ З БОНУСАМИ - НОВІ ФУНКЦІЇ
# ============================================

# Рідкості предметів
ITEM_RARITIES = {
    'common': {'name': 'Звичайний', 'color': '⚪', 'bonus_mult': 1},
    'rare': {'name': 'Рідкісний', 'color': '🔵', 'bonus_mult': 2},
    'epic': {'name': 'Епічний', 'color': '🟣', 'bonus_mult': 3},
    'legendary': {'name': 'Легендарний', 'color': '🟡', 'bonus_mult': 5},
    'mythic': {'name': 'Міфічний', 'color': '🔴', 'bonus_mult': 10}
}

# Типи предметів
ITEM_TYPES = {
    'weapon': {'name': 'Зброя', 'bonus_type': 'power'},
    'armor': {'name': 'Броня', 'bonus_type': 'defense'},
    'accessory': {'name': 'Аксесуар', 'bonus_type': 'luck'},
    'consumable': {'name': 'Споживне', 'bonus_type': 'temporary'},
    'special': {'name': 'Особливе', 'bonus_type': 'special'}
}


def add_item_to_user(user_id, chat_id, item_type, item_name, rarity='common', 
                     bonus_type=None, bonus_value=0, quantity=1):
    """Додає предмет до інвентарю користувача"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO user_items (user_id, chat_id, item_type, item_name, rarity, 
                                   bonus_type, bonus_value, quantity, obtained_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id, chat_id, item_type, item_name) DO UPDATE SET
                quantity = user_items.quantity + EXCLUDED.quantity,
                bonus_value = GREATEST(user_items.bonus_value, EXCLUDED.bonus_value)
        ''', (user_id, chat_id, item_type, item_name, rarity, bonus_type, bonus_value, quantity, now))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка додавання предмета: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def get_user_items(user_id, chat_id):
    """Отримує предмети користувача"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM user_items
            WHERE user_id = %s AND chat_id = %s
            ORDER BY 
                CASE rarity 
                    WHEN 'mythic' THEN 1 
                    WHEN 'legendary' THEN 2 
                    WHEN 'epic' THEN 3 
                    WHEN 'rare' THEN 4 
                    ELSE 5 
                END,
                bonus_value DESC
        ''', (user_id, chat_id))
        rows = cursor.fetchall()
        
        items = []
        for row in rows:
            items.append({
                'id': int(row[0]),
                'user_id': int(row[1]),
                'chat_id': int(row[2]),
                'item_type': row[3],
                'item_name': row[4],
                'rarity': row[5],
                'bonus_type': row[6],
                'bonus_value': int(row[7]) if row[7] else 0,
                'quantity': int(row[8]) if row[8] else 0,
                'obtained_at': int(row[9]) if row[9] else 0
            })
        return items
    except Exception as e:
        logger.error(f"❌ Помилка отримання предметів: {e}")
        return []
    finally:
        cursor.close()
        conn.close()


def remove_user_item(user_id, chat_id, item_name, quantity=1, item_type=None):
    """Видаляє предмет у користувача"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        # Перевіряємо наявність
        if item_type:
            cursor.execute('''
                SELECT quantity FROM user_items
                WHERE user_id = %s AND chat_id = %s AND item_name = %s AND item_type = %s
            ''', (user_id, chat_id, item_name, item_type))
        else:
            cursor.execute('''
                SELECT quantity, item_type FROM user_items
                WHERE user_id = %s AND chat_id = %s AND item_name = %s
            ''', (user_id, chat_id, item_name))
        
        row = cursor.fetchone()

        if not row or row[0] < quantity:
            return False
        
        # Якщо item_type не вказано, використовуємо той що з БД
        if not item_type and row:
            item_type = row[1]

        if quantity >= row[0]:
            if item_type:
                cursor.execute('''
                    DELETE FROM user_items
                    WHERE user_id = %s AND chat_id = %s AND item_name = %s AND item_type = %s
                ''', (user_id, chat_id, item_name, item_type))
            else:
                cursor.execute('''
                    DELETE FROM user_items
                    WHERE user_id = %s AND chat_id = %s AND item_name = %s
                ''', (user_id, chat_id, item_name))
        else:
            if item_type:
                cursor.execute('''
                    UPDATE user_items SET quantity = quantity - %s
                    WHERE user_id = %s AND chat_id = %s AND item_name = %s AND item_type = %s
                ''', (quantity, user_id, chat_id, item_name, item_type))
            else:
                cursor.execute('''
                    UPDATE user_items SET quantity = quantity - %s
                    WHERE user_id = %s AND chat_id = %s AND item_name = %s
                ''', (quantity, user_id, chat_id, item_name))

        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка видалення предмета: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def get_user_total_bonuses(user_id, chat_id):
    """Отримує загальні бонуси від всіх предметів користувача"""
    items = get_user_items(user_id, chat_id)
    
    bonuses = {
        'power': 0,
        'defense': 0,
        'luck': 0,
        'special': 0
    }
    
    for item in items:
        bonus_type = item.get('bonus_type')
        bonus_value = item.get('bonus_value', 0)
        quantity = item.get('quantity', 1)
        
        if bonus_type in bonuses:
            bonuses[bonus_type] += bonus_value * quantity
    
    return bonuses


# ============================================
# ТРЕЙДИ ПРЕДМЕТАМИ - НОВІ ФУНКЦІЇ
# ============================================

def create_item_trade(sender_id, receiver_id, chat_id, 
                     sender_items=None, receiver_items=None,
                     sender_coins=0, receiver_coins=0):
    """Створює трейд між гравцями"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        now = int(time.time())
        import json
        sender_items_json = json.dumps(sender_items) if sender_items else '[]'
        receiver_items_json = json.dumps(receiver_items) if receiver_items else '[]'
        
        cursor.execute('''
            INSERT INTO item_trades (sender_id, receiver_id, chat_id,
                                    sender_items_json, receiver_items_json,
                                    sender_coins, receiver_coins, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        ''', (sender_id, receiver_id, chat_id, 
              sender_items_json, receiver_items_json,
              sender_coins, receiver_coins, now))
        
        trade_id = cursor.fetchone()[0]
        conn.commit()
        return trade_id
    except Exception as e:
        logger.error(f"❌ Помилка створення трейду: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def get_item_trade(trade_id):
    """Отримує інформацію про трейд"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        import json
        cursor.execute('SELECT * FROM item_trades WHERE id = %s', (trade_id,))
        row = cursor.fetchone()
        
        if not row:
            return None
        
        return {
            'id': int(row[0]),
            'sender_id': int(row[1]),
            'receiver_id': int(row[2]),
            'chat_id': int(row[3]),
            'sender_items': json.loads(row[4]) if row[4] else [],
            'receiver_items': json.loads(row[5]) if row[5] else [],
            'sender_coins': int(row[6]) if row[6] else 0,
            'receiver_coins': int(row[7]) if row[7] else 0,
            'status': row[8],
            'created_at': int(row[9]) if row[9] else 0,
            'completed_at': int(row[10]) if row[10] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання трейду: {e}")
        return None
    finally:
        cursor.close()
        conn.close()


def accept_item_trade(trade_id):
    """Приймає трейд"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            UPDATE item_trades SET status = 'accepted', completed_at = %s
            WHERE id = %s
        ''', (now, trade_id))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка прийняття трейду: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def cancel_item_trade(trade_id):
    """Скасовує трейд"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE item_trades SET status = 'cancelled'
            WHERE id = %s
        ''', (trade_id,))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка скасування трейду: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def get_pending_item_trades(user_id):
    """Отримує активні трейди предметами користувача"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM item_trades
            WHERE (sender_id = %s OR receiver_id = %s) AND status = 'pending'
            ORDER BY created_at DESC
        ''', (user_id, user_id))
        rows = cursor.fetchall()

        trades = []
        for row in rows:
            trades.append({
                'id': int(row[0]),
                'sender_id': int(row[1]),
                'receiver_id': int(row[2]),
                'chat_id': int(row[3]),
                'status': row[8],
                'created_at': int(row[9]) if row[9] else 0
            })
        return trades
    except Exception as e:
        logger.error(f"❌ Помилка отримання трейдів: {e}")
        return []
    finally:
        cursor.close()
        conn.close()


# ============================================
# ТРЕЙДИ СКІНАМИ - НОВІ ФУНКЦІЇ
# ============================================

def create_skin_trade(sender_id, receiver_id, chat_id, sender_skins=None, receiver_skins=None):
    """Створює трейд скінами між гравцями"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        now = int(time.time())
        import json
        sender_skins_json = json.dumps(sender_skins) if sender_skins else '[]'
        receiver_skins_json = json.dumps(receiver_skins) if receiver_skins else '[]'
        
        cursor.execute('''
            INSERT INTO skin_trades (sender_id, receiver_id, chat_id,
                                    sender_skins_json, receiver_skins_json,
                                    status, created_at)
            VALUES (%s, %s, %s, %s, %s, 'pending', %s)
            RETURNING id
        ''', (sender_id, receiver_id, chat_id, 
              sender_skins_json, receiver_skins_json, now))
        
        trade_id = cursor.fetchone()[0]
        conn.commit()
        return trade_id
    except Exception as e:
        logger.error(f"❌ Помилка створення трейду скінами: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def get_skin_trade(trade_id):
    """Отримує інформацію про трейд скінами"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        import json
        cursor.execute('SELECT * FROM skin_trades WHERE id = %s', (trade_id,))
        row = cursor.fetchone()
        
        if not row:
            return None
        
        return {
            'id': int(row[0]),
            'sender_id': int(row[1]),
            'receiver_id': int(row[2]),
            'chat_id': int(row[3]),
            'sender_skins': json.loads(row[4]) if row[4] else [],
            'receiver_skins': json.loads(row[5]) if row[5] else [],
            'status': row[6],
            'created_at': int(row[7]) if row[7] else 0,
            'completed_at': int(row[8]) if row[8] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання трейду скінами: {e}")
        return None
    finally:
        cursor.close()
        conn.close()


def accept_skin_trade(trade_id):
    """Приймає трейд скінами"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            UPDATE skin_trades SET status = 'accepted', completed_at = %s
            WHERE id = %s
        ''', (now, trade_id))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка прийняття трейду скінами: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def cancel_skin_trade(trade_id):
    """Скасовує трейд скінами"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE skin_trades SET status = 'cancelled'
            WHERE id = %s
        ''', (trade_id,))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка скасування трейду скінами: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def get_pending_skin_trades(user_id):
    """Отримує активні трейди скінами користувача"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM skin_trades
            WHERE (sender_id = %s OR receiver_id = %s) AND status = 'pending'
            ORDER BY created_at DESC
        ''', (user_id, user_id))
        rows = cursor.fetchall()

        trades = []
        for row in rows:
            trades.append({
                'id': int(row[0]),
                'sender_id': int(row[1]),
                'receiver_id': int(row[2]),
                'chat_id': int(row[3]),
                'status': row[6],
                'created_at': int(row[7]) if row[7] else 0
            })
        return trades
    except Exception as e:
        logger.error(f"❌ Помилка отримання трейдів скінами: {e}")
        return []
    finally:
        cursor.close()
        conn.close()


# ============================================
# ПРИВАТНІ КАЗИНО - НОВІ ФУНКЦІЇ
# ============================================

def create_casino(owner_user_id, chat_id, name, initial_coins=1000):
    """Створює приватне казино"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('''
            INSERT INTO private_casinos (owner_user_id, chat_id, name, casino_coins, created_at)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
        ''', (owner_user_id, chat_id, name, initial_coins, now))
        
        casino_id = cursor.fetchone()[0]
        conn.commit()
        return casino_id
    except Exception as e:
        logger.error(f"❌ Помилка створення казино: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def get_casino(casino_id):
    """Отримує інформацію про казино"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT * FROM private_casinos WHERE id = %s', (casino_id,))
        row = cursor.fetchone()
        
        if not row:
            return None
        
        return {
            'id': int(row[0]),
            'owner_user_id': int(row[1]),
            'chat_id': int(row[2]),
            'name': row[3],
            'casino_coins': int(row[4]) if row[4] else 0,
            'min_bet': int(row[5]) if row[5] else 10,
            'max_bet': int(row[6]) if row[6] else 1000,
            'win_chance': float(row[7]) if row[7] else 0.3,
            'created_at': int(row[8]) if row[8] else 0,
            'is_active': bool(row[9])
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання казино: {e}")
        return None
    finally:
        cursor.close()
        conn.close()


def get_user_casino(user_id, chat_id):
    """Отримує казино користувача"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM private_casinos
            WHERE owner_user_id = %s AND chat_id = %s
            ORDER BY id DESC LIMIT 1
        ''', (user_id, chat_id))
        row = cursor.fetchone()

        if not row:
            return None

        return {
            'id': int(row[0]),
            'owner_user_id': int(row[1]),
            'chat_id': int(row[2]),
            'name': row[3],
            'casino_coins': int(row[4]) if row[4] else 0,
            'min_bet': int(row[5]) if row[5] else 10,
            'max_bet': int(row[6]) if row[6] else 1000,
            'win_chance': float(row[7]) if row[7] else 0.3,
            'created_at': int(row[8]) if row[8] else 0,
            'is_active': bool(row[9])
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання казино: {e}")
        return None
    finally:
        cursor.close()
        conn.close()


def get_all_casinos_in_chat(chat_id):
    """Отримує всі казино в чаті"""
    conn = get_connection()
    if not conn:
        return []

    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT * FROM private_casinos
            WHERE chat_id = %s AND is_active = TRUE
            ORDER BY casino_coins DESC
        ''', (chat_id,))
        rows = cursor.fetchall()

        casinos = []
        for row in rows:
            casinos.append({
                'id': int(row[0]),
                'owner_user_id': int(row[1]),
                'chat_id': int(row[2]),
                'name': row[3],
                'casino_coins': int(row[4]) if row[4] else 0,
                'min_bet': int(row[5]) if row[5] else 10,
                'max_bet': int(row[6]) if row[6] else 1000,
                'win_chance': float(row[7]) if row[7] else 0.3,
                'created_at': int(row[8]) if row[8] else 0,
                'is_active': bool(row[9])
            })
        return casinos
    except Exception as e:
        logger.error(f"❌ Помилка отримання казино: {e}")
        return []
    finally:
        cursor.close()
        conn.close()


def get_casino_by_id(casino_id):
    """Отримує казино за ID"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        cursor.execute('SELECT * FROM private_casinos WHERE id = %s', (casino_id,))
        row = cursor.fetchone()

        if not row:
            return None

        return {
            'id': int(row[0]),
            'owner_user_id': int(row[1]),
            'chat_id': int(row[2]),
            'name': row[3],
            'casino_coins': int(row[4]) if row[4] else 0,
            'min_bet': int(row[5]) if row[5] else 10,
            'max_bet': int(row[6]) if row[6] else 1000,
            'win_chance': float(row[7]) if row[7] else 0.3,
            'created_at': int(row[8]) if row[8] else 0,
            'is_active': bool(row[9])
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання казино: {e}")
        return None
    finally:
        cursor.close()
        conn.close()


def deposit_to_casino(casino_id, amount):
    """Вносить монети до казино"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE private_casinos SET casino_coins = casino_coins + %s
            WHERE id = %s
        ''', (amount, casino_id))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка внесення до казино: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def withdraw_from_casino(casino_id, amount):
    """Виводить монети з казино"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        # Один запит: два швидкі виводи не віддадуть більше, ніж є в казино
        cursor.execute('''
            UPDATE private_casinos SET casino_coins = casino_coins - %s
            WHERE id = %s AND casino_coins >= %s
            RETURNING casino_coins
        ''', (amount, casino_id, amount))
        row = cursor.fetchone()
        conn.commit()
        return bool(row)
    except Exception as e:
        logger.error(f"❌ Помилка виводу з казино: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def set_casino_limits(casino_id, min_bet=None, max_bet=None, win_chance=None):
    """Встановлює обмеження казино"""
    conn = get_connection()
    if not conn:
        return False

    cursor = conn.cursor()
    try:
        updates = []
        values = []
        
        if min_bet is not None:
            updates.append('min_bet = %s')
            values.append(min_bet)
        
        if max_bet is not None:
            updates.append('max_bet = %s')
            values.append(max_bet)
        
        if win_chance is not None:
            updates.append('win_chance = %s')
            values.append(win_chance)
        
        if not updates:
            return False
        
        values.append(casino_id)
        cursor.execute(f'''
            UPDATE private_casinos SET {', '.join(updates)}
            WHERE id = %s
        ''', values)
        
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ Помилка встановлення обмежень: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def play_casino_game(casino_id, player_user_id, bet_amount, luck_bonus=0):
    """
    Гра в казино
    Повертає: {'win': bool, 'amount': int, 'result': str, 'actual_chance': float}

    МЕХАНІКА:
    - Власник казино отримує прибуток завдяки математиці
    - Гравці бачать чесні результати
    - Шанс виграшу трохи нижчий за заявлений (це нормально для казино)
    - Бонус удачі збільшує шанс виграшу
    """
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        # Отримуємо казино
        cursor.execute('''
            SELECT win_chance, casino_coins FROM private_casinos WHERE id = %s
        ''', (casino_id,))
        row = cursor.fetchone()

        if not row:
            return None

        win_chance = float(row[0]) if row[0] else 0.3
        casino_coins = int(row[1]) if row[1] else 0

        # Перевірка чи вистачає монет в казино
        if casino_coins < bet_amount * 2:
            return {'win': False, 'amount': 0, 'result': 'Недостатньо монет в казино', 'actual_chance': win_chance}

        # Визначаємо результат
        # Реальний шанс = заявлений шанс * 0.85 (15% перевага казино)
        # Це стандартна практика для всіх казино світу
        base_win_chance = win_chance * 0.85
        
        # Додаємо бонус удачі (кожен % удачі = 0.5% реального шансу)
        luck_bonus_effect = luck_bonus * 0.5
        actual_win_chance = min(0.9, base_win_chance + (luck_bonus_effect / 100))
        
        logger.info(f"🎰 Casino game: base_chance={base_win_chance:.2%}, luck_bonus={luck_bonus}%, luck_effect={luck_bonus_effect:.2%}, final_chance={actual_win_chance:.2%}")
        
        is_win = random.random() < actual_win_chance

        # Генеруємо результат гри
        if is_win:
            win_amount = bet_amount * 2
            # Випадкове виграшне число
            result_num = random.randint(7, 77)
            result = f"Випало {result_num} - ВИГРАШ!"
        else:
            win_amount = 0
            # Випадкове число для програшу
            result_num = random.randint(1, 76)
            # 30% шанс на "майже виграш" для залучення
            if random.random() < 0.3 and result_num > 70:
                result = f"Випало {result_num} - МАЙЖЕ! Спробуй ще!"
            else:
                result = f"Випало {result_num} - ПРОГРАШ"

        # Оновлюємо баланс казино
        if is_win:
            cursor.execute('''
                UPDATE private_casinos SET casino_coins = casino_coins - %s WHERE id = %s
            ''', (win_amount, casino_id))
        else:
            cursor.execute('''
                UPDATE private_casinos SET casino_coins = casino_coins + %s WHERE id = %s
            ''', (bet_amount, casino_id))

        # Записуємо гру в історію
        now = int(time.time())
        cursor.execute('''
            INSERT INTO casino_games (casino_id, player_user_id, bet_amount, win_amount, is_win, game_result, played_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        ''', (casino_id, player_user_id, bet_amount, win_amount, is_win, result, now))

        conn.commit()

        return {
            'win': is_win,
            'amount': win_amount,
            'result': result,
            'actual_chance': actual_win_chance
        }
    except Exception as e:
        logger.error(f"❌ Помилка гри в казино: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def get_casino_stats(casino_id):
    """Отримує статистику казино"""
    conn = get_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        # Загальна статистика
        cursor.execute('''
            SELECT 
                COUNT(*) as total_games,
                COALESCE(SUM(bet_amount), 0) as total_bets,
                COALESCE(SUM(CASE WHEN is_win THEN win_amount ELSE 0 END), 0) as total_wins,
                COALESCE(SUM(CASE WHEN is_win THEN 1 ELSE 0 END), 0) as wins_count
            FROM casino_games
            WHERE casino_id = %s
        ''', (casino_id,))
        row = cursor.fetchone()
        
        if not row:
            return None
        
        return {
            'total_games': int(row[0]) if row[0] else 0,
            'total_bets': int(row[1]) if row[1] else 0,
            'total_wins': int(row[2]) if row[2] else 0,
            'wins_count': int(row[3]) if row[3] else 0
        }
    except Exception as e:
        logger.error(f"❌ Помилка отримання статистики: {e}")
        return None
    finally:
        cursor.close()
        conn.close()



# ============================================
# ХРЯКИ ДЛЯ ВЕБ-ЗАСТОСУНКУ (прямо з БД, без кешу)
# ============================================

def list_hryaky(user_id=None, chat_id=None, limit=None):
    """Хряки з БД за гравцем і/або чатом, від найважчого."""
    conn = get_connection()
    if not conn:
        return []
    cursor = conn.cursor()
    try:
        where, args = [], []
        if user_id is not None:
            where.append('user_id = %s'); args.append(user_id)
        if chat_id is not None:
            where.append('chat_id = %s'); args.append(chat_id)
        sql = 'SELECT user_id, chat_id, username, name, weight, max_weight, feed_count FROM hryaky'
        if where:
            sql += ' WHERE ' + ' AND '.join(where)
        sql += ' ORDER BY weight DESC'
        if limit:
            sql += ' LIMIT %s'; args.append(int(limit))
        cursor.execute(sql, tuple(args))
        return [{
            'user_id': int(r[0]) if r[0] else None,
            'chat_id': int(r[1]) if r[1] else None,
            'username': r[2],
            'name': r[3],
            'weight': int(r[4]) if r[4] else 0,
            'max_weight': int(r[5]) if r[5] else 0,
            'feed_count': int(r[6]) if r[6] else 0,
        } for r in cursor.fetchall()]
    except Exception as e:
        logger.error(f"❌ Помилка list_hryaky: {e}")
        return []
    finally:
        cursor.close()
        conn.close()


# ============================================
# АТОМАРНЕ СПИСАННЯ МОНЕТ
# ============================================

def spend_coins(user_id, chat_id, amount):
    """Списує монети одним запитом лише якщо їх вистачає.
    Повертає новий баланс або None, якщо монет не вистачило."""
    amount = int(amount)
    if amount <= 0:
        cur = get_user_currency(user_id, chat_id)
        return cur['coins'] if cur else 0
    conn = get_connection()
    if not conn:
        return None
    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE user_currencies SET coins = coins - %s
            WHERE user_id = %s AND chat_id = %s AND coins >= %s
            RETURNING coins
        ''', (amount, user_id, chat_id, amount))
        row = cursor.fetchone()
        conn.commit()
        if row:
            _coin_flow(_caller_name(), 0, amount)
        return int(row[0]) if row else None
    except Exception as e:
        logger.error(f"❌ Помилка spend_coins: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


SHOP_MAX_QUANTITY = 100


def buy_shop_item_bulk(user_id, chat_id, item_id, quantity):
    """Купівля кількох однакових предметів магазину одним записом у БД.
    Списання й додавання в інвентар — в одній транзакції: монети не можуть піти
    в мінус, і не буває, що монети списались, а предмет не додався.
    Повертає dict: success, error ('bad_quantity'|'no_item'|'not_enough'|'db'),
    item, quantity, total, currency, balance."""
    try:
        quantity = int(quantity)
    except (TypeError, ValueError):
        return {'success': False, 'error': 'bad_quantity'}
    if quantity < 1 or quantity > SHOP_MAX_QUANTITY:
        return {'success': False, 'error': 'bad_quantity'}
    item = get_item(item_id)
    if not item:
        return {'success': False, 'error': 'no_item'}
    currency = 'xp' if item.get('price_currency') == 'xp' else 'coins'
    total = int(item['price']) * quantity
    get_user_currency(user_id, chat_id)  # створює запис балансу, якщо його ще немає
    conn = get_connection()
    if not conn:
        return {'success': False, 'error': 'db'}
    cursor = conn.cursor()
    try:
        cursor.execute(f'''
            UPDATE user_currencies SET {currency} = {currency} - %s
            WHERE user_id = %s AND chat_id = %s AND {currency} >= %s
            RETURNING {currency}
        ''', (total, user_id, chat_id, total))
        row = cursor.fetchone()
        if not row:
            conn.rollback()
            cursor.execute(f'SELECT {currency} FROM user_currencies WHERE user_id = %s AND chat_id = %s', (user_id, chat_id))
            bal = cursor.fetchone()
            return {'success': False, 'error': 'not_enough', 'item': item, 'quantity': quantity,
                    'total': total, 'currency': currency, 'balance': int(bal[0]) if bal else 0}
        balance = int(row[0])
        # Тривалість ефекту рахується з моменту використання (/use), тож у
        # інвентарі куплені предмети не згорають.
        cursor.execute('''
            INSERT INTO user_inventory (user_id, chat_id, item_id, quantity, expires_at)
            VALUES (%s, %s, %s, %s, NULL)
            ON CONFLICT (user_id, chat_id, item_id) DO UPDATE SET
                quantity = user_inventory.quantity + EXCLUDED.quantity,
                expires_at = NULL
        ''', (user_id, chat_id, item_id, quantity))
        conn.commit()
        if currency == 'coins':
            _coin_flow('shop', 0, total)
        return {'success': True, 'item': item, 'quantity': quantity, 'total': total,
                'currency': currency, 'balance': balance}
    except Exception as e:
        logger.error(f"❌ Помилка buy_shop_item_bulk: {e}")
        conn.rollback()
        return {'success': False, 'error': 'db'}
    finally:
        cursor.close()
        conn.close()


# ============================================
# ВЕЛИКЕ ОНОВЛЕННЯ 14.12: нові таблиці (лише додаються, старі дані не чіпаються)
# ============================================

def ensure_big_update_tables():
    conn = get_connection()
    if not conn:
        return
    cursor = conn.cursor()
    try:
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS active_buffs (
                user_id BIGINT, chat_id BIGINT, buff TEXT,
                value INTEGER DEFAULT 0, expires_at BIGINT,
                PRIMARY KEY (user_id, chat_id, buff)
            )
        ''')
        cursor.execute('ALTER TABLE guild_war_participants ADD COLUMN IF NOT EXISTS last_battle BIGINT DEFAULT 0')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS event_rewards_claimed (
                user_id BIGINT, event_id INTEGER, tier INTEGER, claimed_at BIGINT,
                PRIMARY KEY (user_id, event_id, tier)
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS event_gifts_sent (
                gift_key TEXT PRIMARY KEY, sent_at BIGINT
            )
        ''')
        # Ексклюзивні скіни новорічного івенту: не продаються (rarity = 'event')
        for skin in (
            ('santa_hog', '🎅 Дід Хряк', 'Лише за новорічний івент: 50 сніжинок', 0, 'event', 'coin_bonus', 10, '🎅'),
            ('snow_boar', '☃️ Сніговий кабан', 'Лише за новорічний івент: 100 сніжинок', 0, 'event', 'all_bonus', 15, '☃️'),
            ('cupid_hog', '💘 Купідон', 'Лише за День закоханих: 14 сердечок', 0, 'event', 'luck_bonus', 10, '💘'),
            ('season_champ', '🏆 Чемпіон сезону', 'Лише за перше місце в сезоні чату', 0, 'event', 'xp_bonus', 10, '🏆'),
        ):
            cursor.execute('''
                INSERT INTO skins (name, display_name, description, price, rarity, bonus_type, bonus_value, icon)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (name) DO NOTHING
            ''', skin)
        conn.commit()
        logger.info("✅ Таблиці великого оновлення готові")
    except Exception as e:
        logger.error(f"❌ ensure_big_update_tables: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()


def _q(sql, args=(), fetch=None):
    """Маленький помічник: один запит, одне підключення."""
    conn = get_connection()
    if not conn:
        return None
    cursor = conn.cursor()
    try:
        cursor.execute(sql, args)
        result = None
        if fetch == 'one':
            result = cursor.fetchone()
        elif fetch == 'all':
            result = cursor.fetchall()
        elif fetch == 'rowcount':
            result = cursor.rowcount
        conn.commit()
        return result
    except Exception as e:
        logger.error(f"❌ Запит не вдався: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def set_buff(user_id, chat_id, buff, value, duration):
    """Баф гравця. duration у секундах (для щита — довгий, знімається при використанні)."""
    _q('''
        INSERT INTO active_buffs (user_id, chat_id, buff, value, expires_at)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (user_id, chat_id, buff) DO UPDATE SET value = EXCLUDED.value, expires_at = EXCLUDED.expires_at
    ''', (user_id, chat_id, buff, int(value), int(time.time()) + int(duration)))


def get_buff(user_id, chat_id, buff):
    row = _q('SELECT value FROM active_buffs WHERE user_id = %s AND chat_id = %s AND buff = %s AND expires_at > %s',
             (user_id, chat_id, buff, int(time.time())), fetch='one')
    return int(row[0]) if row else 0


def take_buff(user_id, chat_id, buff):
    """Забирає одноразовий баф (щит). Повертає його значення або 0."""
    row = _q('DELETE FROM active_buffs WHERE user_id = %s AND chat_id = %s AND buff = %s AND expires_at > %s RETURNING value',
             (user_id, chat_id, buff, int(time.time())), fetch='one')
    return int(row[0]) if row else 0


# ---------- війни гільдій ----------

def war_battle(war_id, user_id, guild_id, contribution, cooldown=86400):
    """Удар у війні: раз на cooldown секунд, лише для учасника війни.
    Повертає 'ok', 'cooldown' (з часом до кінця) або 'not_joined'."""
    now = int(time.time())
    conn = get_connection()
    if not conn:
        return ('error', 0)
    cursor = conn.cursor()
    try:
        cursor.execute('''
            UPDATE guild_war_participants
            SET contribution = contribution + %s, battles_fought = battles_fought + 1, last_battle = %s
            WHERE war_id = %s AND user_id = %s AND guild_id = %s AND COALESCE(last_battle, 0) <= %s
            RETURNING id
        ''', (contribution, now, war_id, user_id, guild_id, now - cooldown))
        if cursor.fetchone():
            cursor.execute('''
                UPDATE guild_wars SET
                    attacker_score = attacker_score + CASE WHEN attacker_guild_id = %s THEN %s ELSE 0 END,
                    defender_score = defender_score + CASE WHEN defender_guild_id = %s THEN %s ELSE 0 END
                WHERE id = %s
            ''', (guild_id, contribution, guild_id, contribution, war_id))
            conn.commit()
            return ('ok', 0)
        cursor.execute('SELECT COALESCE(last_battle, 0) FROM guild_war_participants WHERE war_id = %s AND user_id = %s AND guild_id = %s',
                       (war_id, user_id, guild_id))
        row = cursor.fetchone()
        conn.commit()
        if not row:
            return ('not_joined', 0)
        return ('cooldown', int(row[0]) + cooldown - now)
    except Exception as e:
        logger.error(f"❌ war_battle: {e}")
        conn.rollback()
        return ('error', 0)
    finally:
        cursor.close()
        conn.close()


def get_expired_wars(max_age=7 * 86400):
    rows = _q('''
        SELECT gw.id, gw.attacker_guild_id, gw.defender_guild_id, gw.attacker_score, gw.defender_score,
               ag.name, dg.name, ag.chat_id, dg.chat_id
        FROM guild_wars gw
        JOIN guilds ag ON gw.attacker_guild_id = ag.id
        JOIN guilds dg ON gw.defender_guild_id = dg.id
        WHERE gw.status = 'active' AND gw.started_at < %s
    ''', (int(time.time()) - max_age,), fetch='all')
    return rows or []


def get_war_top_contributors(war_id, guild_id, limit=3):
    rows = _q('''
        SELECT user_id, contribution FROM guild_war_participants
        WHERE war_id = %s AND guild_id = %s AND contribution > 0
        ORDER BY contribution DESC LIMIT %s
    ''', (war_id, guild_id, limit), fetch='all')
    return [(int(r[0]), int(r[1])) for r in (rows or [])]


# ---------- новорічна драбина ----------

def claimed_event_tiers(user_id, event_id):
    rows = _q('SELECT tier FROM event_rewards_claimed WHERE user_id = %s AND event_id = %s', (user_id, event_id), fetch='all')
    return {int(r[0]) for r in (rows or [])}


def claim_event_tier(user_id, event_id, tier):
    """True лише перший раз (захист від подвійного натискання)."""
    n = _q('''
        INSERT INTO event_rewards_claimed (user_id, event_id, tier, claimed_at)
        VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING
    ''', (user_id, event_id, tier, int(time.time())), fetch='rowcount')
    return bool(n)


def mark_gift_sent(gift_key):
    """True лише для першої копії бота, яка взяла подарунок."""
    n = _q('INSERT INTO event_gifts_sent (gift_key, sent_at) VALUES (%s, %s) ON CONFLICT DO NOTHING',
           (gift_key, int(time.time())), fetch='rowcount')
    return bool(n)


def user_hryak_chats(user_id):
    """chat_id усіх хряків гравця."""
    rows = _q('SELECT chat_id FROM hryaky WHERE user_id = %s', (user_id,), fetch='all')
    return [int(r[0]) for r in (rows or []) if r[0]]


def all_hryak_owners():
    """(user_id, chat_id) усіх хряків."""
    rows = _q('SELECT user_id, chat_id FROM hryaky', fetch='all')
    return [(int(r[0]), int(r[1])) for r in (rows or []) if r[0] and r[1]]


# ============================================
# ДРУГЕ ВЕЛИКЕ ОНОВЛЕННЯ (14.12.2026): атомарні дії, квести, адвент
# ============================================

def kyiv_day_start(ts=None):
    """Unix-час початку сьогоднішнього дня за Києвом."""
    from datetime import datetime, timedelta
    try:
        from zoneinfo import ZoneInfo
        now = datetime.fromtimestamp(ts if ts is not None else time.time(), ZoneInfo('Europe/Kiev'))
    except Exception:
        now = datetime.utcfromtimestamp((ts if ts is not None else time.time()) + 7200)
        return int((now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=2)).timestamp())
    return int(now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())


def ensure_update2_tables():
    """Нові таблиці другого оновлення (лише додаються, наявні дані не чіпаються)."""
    conn = get_connection()
    if not conn:
        return
    cursor = conn.cursor()
    try:
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS cooldowns (
                user_id BIGINT, chat_id BIGINT, kind TEXT, last_at BIGINT,
                PRIMARY KEY (user_id, chat_id, kind)
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS advent_opened (
                user_id BIGINT, day TEXT, chat_id BIGINT, gift TEXT, opened_at BIGINT,
                PRIMARY KEY (user_id, day)
            )
        ''')
        conn.commit()
        logger.info("✅ Таблиці другого оновлення готові")
    except Exception as e:
        logger.error(f"❌ ensure_update2_tables: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()


def claim_cooldown(user_id, chat_id, kind, seconds, now=None):
    """Атомарно «займає» кулдаун. Повертає (True, 0), якщо дію можна робити зараз,
    або (False, секунд_залишилось). Два одночасні натискання: пройде лише одне."""
    now = int(now or time.time())
    row = _q('''
        INSERT INTO cooldowns (user_id, chat_id, kind, last_at) VALUES (%s, %s, %s, %s)
        ON CONFLICT (user_id, chat_id, kind) DO UPDATE SET last_at = EXCLUDED.last_at
        WHERE cooldowns.last_at <= %s
        RETURNING last_at
    ''', (user_id, chat_id, kind, now, now - int(seconds)), fetch='one')
    if row is not None:
        return True, 0
    last = _q('SELECT last_at FROM cooldowns WHERE user_id = %s AND chat_id = %s AND kind = %s',
              (user_id, chat_id, kind), fetch='one')
    left = int(seconds) - (now - int(last[0])) if last else 0
    return False, max(1, left)


def release_cooldown(user_id, chat_id, kind, at):
    """Повертає кулдаун, якщо дія не відбулась (наприклад, нема хряка)."""
    _q('DELETE FROM cooldowns WHERE user_id = %s AND chat_id = %s AND kind = %s AND last_at = %s',
       (user_id, chat_id, kind, int(at)))


def get_cooldown_time(user_id, chat_id, kind):
    row = _q('SELECT last_at FROM cooldowns WHERE user_id = %s AND chat_id = %s AND kind = %s',
             (user_id, chat_id, kind), fetch='one')
    return int(row[0]) if row else 0


def claim_feed(key, now, cooldown):
    """Атомарно позначає годування: last_feed = now, feed_count + 1, лише якщо кулдаун минув.
    Повертає (weight, feed_count) або None, якщо ще рано (або хряка нема)."""
    row = _q('''
        UPDATE hryaky SET last_feed = %s, feed_count = COALESCE(feed_count, 0) + 1
        WHERE key = %s AND (COALESCE(last_feed, 0) = 0 OR last_feed <= %s)
        RETURNING weight, feed_count
    ''', (int(now), key, int(now) - int(cooldown)), fetch='one')
    if not row:
        return None
    return int(row[0] or 0), int(row[1] or 0)


def add_hryak_weight(key, delta, need=None):
    """Змінює вагу хряка одним запитом: вага не нижче 1 кг, максимум оновлюється.
    need: якщо задано, зміна проходить лише коли вага >= need (ставка в казино).
    Повертає (стара_вага, нова_вага) або None."""
    conn = get_connection()
    if not conn:
        return None
    cursor = conn.cursor()
    try:
        if need is None:
            cursor.execute('SELECT weight FROM hryaky WHERE key = %s FOR UPDATE', (key,))
        else:
            cursor.execute('SELECT weight FROM hryaky WHERE key = %s AND weight >= %s FOR UPDATE', (key, int(need)))
        row = cursor.fetchone()
        if not row:
            conn.rollback()
            return None
        old = int(row[0] or 0)
        new = max(1, old + int(delta))
        cursor.execute('UPDATE hryaky SET weight = %s, max_weight = GREATEST(COALESCE(max_weight, 0), %s) WHERE key = %s',
                       (new, new, key))
        try:
            _log_weight(cursor, key, new)
        except Exception:
            pass
        conn.commit()
        return old, new
    except Exception as e:
        logger.error(f"❌ add_hryak_weight: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


# ============================================
# ⚡ КІЛЬКА ЕНЕРГЕТИКІВ / ГОДУВАНЬ ЗА РАЗ
# ============================================

def count_usable_item(user_id, chat_id, item_id):
    """Скільки штук предмета можна використати: магазинний інвентар (не прострочений)
    плюс предмети з трейдів (user_items з такою ж назвою)."""
    now = int(time.time())
    row = _q('''SELECT COALESCE(SUM(quantity), 0) FROM user_inventory
                WHERE user_id = %s AND chat_id = %s AND item_id = %s
                AND (expires_at IS NULL OR expires_at > %s)''',
             (user_id, chat_id, item_id, now), fetch='one')
    total = int(row[0] or 0) if row else 0
    row = _q('''SELECT COALESCE(SUM(quantity), 0) FROM user_items
                WHERE user_id = %s AND chat_id = %s AND LOWER(item_name) = LOWER(%s) AND quantity > 0''',
             (user_id, chat_id, item_id), fetch='one')
    total += int(row[0] or 0) if row else 0
    return total


def take_items(user_id, chat_id, item_id, want):
    """Атомарно забирає до want штук предмета (спершу з інвентарю магазину, потім з трейдових).
    Два одночасні запити не заберуть ту саму штуку двічі. Повертає (забрано, залишилось)."""
    want = max(0, int(want or 0))
    conn = get_connection()
    if not conn:
        return 0, 0
    cursor = conn.cursor()
    taken = 0
    try:
        now = int(time.time())
        if want > 0:
            cursor.execute('''SELECT quantity FROM user_inventory
                              WHERE user_id = %s AND chat_id = %s AND item_id = %s
                              AND (expires_at IS NULL OR expires_at > %s) FOR UPDATE''',
                           (user_id, chat_id, item_id, now))
            row = cursor.fetchone()
            have = int(row[0] or 0) if row else 0
            if have > 0:
                take = min(have, want)
                if take == have:
                    cursor.execute('DELETE FROM user_inventory WHERE user_id = %s AND chat_id = %s AND item_id = %s',
                                   (user_id, chat_id, item_id))
                else:
                    cursor.execute('''UPDATE user_inventory SET quantity = quantity - %s
                                      WHERE user_id = %s AND chat_id = %s AND item_id = %s''',
                                   (take, user_id, chat_id, item_id))
                taken += take
        if taken < want:
            cursor.execute('''SELECT id, quantity FROM user_items
                              WHERE user_id = %s AND chat_id = %s AND LOWER(item_name) = LOWER(%s) AND quantity > 0
                              ORDER BY id FOR UPDATE''', (user_id, chat_id, item_id))
            for row_id, qty in cursor.fetchall():
                if taken >= want:
                    break
                qty = int(qty or 0)
                take = min(qty, want - taken)
                if take == qty:
                    cursor.execute('DELETE FROM user_items WHERE id = %s', (row_id,))
                else:
                    cursor.execute('UPDATE user_items SET quantity = quantity - %s WHERE id = %s', (take, row_id))
                taken += take
        conn.commit()
    except Exception as e:
        logger.error(f"❌ take_items {item_id}: {e}")
        conn.rollback()
        taken = 0
    finally:
        cursor.close()
        conn.close()
    return taken, count_usable_item(user_id, chat_id, item_id)


def add_feeds(key, n, now):
    """Енергетик знімає кулдаун, тож n годувань з енергетиками: feed_count + n, last_feed = now.
    Повертає (weight, feed_count) або None, якщо хряка немає."""
    row = _q('''UPDATE hryaky SET last_feed = %s, feed_count = COALESCE(feed_count, 0) + %s
                WHERE key = %s RETURNING weight, feed_count''',
             (int(now), int(n), key), fetch='one')
    if not row:
        return None
    return int(row[0] or 0), int(row[1] or 0)


def apply_weight_steps(key, deltas):
    """Зміни ваги по черзі одним записом (як n годувань підряд): після кожної вага не нижче 1 кг.
    Повертає (стара_вага, нова_вага, [фактична зміна кожного кроку]) або None."""
    conn = get_connection()
    if not conn:
        return None
    cursor = conn.cursor()
    try:
        cursor.execute('SELECT weight FROM hryaky WHERE key = %s FOR UPDATE', (key,))
        row = cursor.fetchone()
        if not row:
            conn.rollback()
            return None
        old = int(row[0] or 0)
        w, peak, actual = old, old, []
        for d in deltas:
            nw = max(1, w + int(d))
            actual.append(nw - w)
            w = nw
            peak = max(peak, w)
        cursor.execute('UPDATE hryaky SET weight = %s, max_weight = GREATEST(COALESCE(max_weight, 0), %s) WHERE key = %s',
                       (w, peak, key))
        try:
            _log_weight(cursor, key, w)
        except Exception:
            pass
        conn.commit()
        return old, w, actual
    except Exception as e:
        logger.error(f"❌ apply_weight_steps: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def claim_daily_bonus(user_id, chat_id, now=None, day=86400, with_freeze=False):
    """Атомарно забирає /daily. Повертає (True, стрік) або (False, секунд_залишилось).
    Пропуск одного дня рятує «вихідний»: раз на тиждень, якщо стрік уже 3+.
    З with_freeze=True при успіху повертає (True, стрік, чи_використано_вихідний)."""
    now = int(now or time.time())
    row = _q('''
        INSERT INTO daily_bonus (user_id, chat_id, last_claim, streak, freeze_used_at) VALUES (%s, %s, %s, 1, 0)
        ON CONFLICT (user_id, chat_id) DO UPDATE SET
            streak = CASE
                WHEN COALESCE(daily_bonus.last_claim, 0) > %s THEN daily_bonus.streak + 1
                WHEN COALESCE(daily_bonus.last_claim, 0) > %s AND daily_bonus.streak >= 3
                     AND COALESCE(daily_bonus.freeze_used_at, 0) <= %s THEN daily_bonus.streak + 1
                ELSE 1 END,
            freeze_used_at = CASE
                WHEN COALESCE(daily_bonus.last_claim, 0) <= %s AND COALESCE(daily_bonus.last_claim, 0) > %s
                     AND daily_bonus.streak >= 3 AND COALESCE(daily_bonus.freeze_used_at, 0) <= %s THEN %s
                ELSE COALESCE(daily_bonus.freeze_used_at, 0) END,
            last_claim = EXCLUDED.last_claim
        WHERE COALESCE(daily_bonus.last_claim, 0) <= %s
        RETURNING streak, freeze_used_at = %s
    ''', (user_id, chat_id, now,
          now - 2 * day, now - 3 * day, now - 7 * day,
          now - 2 * day, now - 3 * day, now - 7 * day, now,
          now - day, now), fetch='one')
    if row is not None:
        if with_freeze:
            return True, int(row[0]), bool(row[1])
        return True, int(row[0])
    last = _q('SELECT last_claim FROM daily_bonus WHERE user_id = %s AND chat_id = %s', (user_id, chat_id), fetch='one')
    left = day - (now - int(last[0] or 0)) if last else 0
    if with_freeze:
        return False, max(1, left), False
    return False, max(1, left)


def quest_add_progress(user_id, chat_id, quest_id, inc, target):
    """Атомарно додає прогрес квесту за сьогодні (за Києвом).
    Повертає (progress, completed, claimed)."""
    today = _quest_today()
    row = _q('''
        INSERT INTO daily_quests (user_id, chat_id, quest_id, progress, target, completed, claimed, reset_date)
        VALUES (%s, %s, %s, LEAST(%s, %s), %s, %s >= %s, FALSE, %s)
        ON CONFLICT (user_id, chat_id, quest_id) DO UPDATE SET
            progress = CASE WHEN daily_quests.reset_date = EXCLUDED.reset_date
                            THEN LEAST(daily_quests.progress + %s, EXCLUDED.target) ELSE EXCLUDED.progress END,
            completed = CASE WHEN daily_quests.reset_date = EXCLUDED.reset_date
                             THEN (daily_quests.completed OR daily_quests.progress + %s >= EXCLUDED.target)
                             ELSE EXCLUDED.completed END,
            claimed = CASE WHEN daily_quests.reset_date = EXCLUDED.reset_date THEN daily_quests.claimed ELSE FALSE END,
            target = EXCLUDED.target,
            reset_date = EXCLUDED.reset_date
        RETURNING progress, completed, claimed
    ''', (user_id, chat_id, quest_id, inc, target, target, inc, target, today, inc, inc), fetch='one')
    if not row:
        return 0, False, False
    return int(row[0]), bool(row[1]), bool(row[2])


def claim_all_quests_bonus(user_id, chat_id):
    """Бонус за всі квести дня: True лише перший раз за день."""
    today = _quest_today()
    row = _q('''
        INSERT INTO daily_quests (user_id, chat_id, quest_id, progress, target, completed, claimed, reset_date)
        VALUES (%s, %s, '_all_done', 1, 1, TRUE, TRUE, %s)
        ON CONFLICT (user_id, chat_id, quest_id) DO UPDATE SET reset_date = EXCLUDED.reset_date, claimed = TRUE, completed = TRUE
        WHERE daily_quests.reset_date IS DISTINCT FROM EXCLUDED.reset_date
        RETURNING quest_id
    ''', (user_id, chat_id, today), fetch='one')
    return row is not None


def add_user_stat(user_id, chat_id, stat_name, amount=1):
    """Атомарно збільшує лічильник у user_stats (лише відомі колонки)."""
    if stat_name not in ('quests_completed', 'casino_wins', 'casino_losses', 'duels_won', 'duels_lost'):
        return
    _q(f'''
        INSERT INTO user_stats (user_id, chat_id, {stat_name}) VALUES (%s, %s, %s)
        ON CONFLICT (user_id, chat_id) DO UPDATE SET {stat_name} = COALESCE(user_stats.{stat_name}, 0) + %s
    ''', (user_id, chat_id, amount, amount))


def give_gift_flakes(gift_key, user_id, event_id, chat_id, amount):
    """Подарунок сніжинок одному гравцю: позначка й сніжинки в одній транзакції.
    True лише якщо цей гравець отримав подарунок саме зараз."""
    conn = get_connection()
    if not conn:
        return False
    cursor = conn.cursor()
    try:
        cursor.execute('INSERT INTO event_gifts_sent (gift_key, sent_at) VALUES (%s, %s) ON CONFLICT DO NOTHING',
                       (f"{gift_key}:u:{user_id}", int(time.time())))
        if cursor.rowcount == 0:
            conn.rollback()
            return False
        cursor.execute('''
            INSERT INTO event_participation (event_id, user_id, chat_id, progress, participated_at)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (event_id, user_id) DO UPDATE SET progress = event_participation.progress + %s
        ''', (event_id, user_id, chat_id, amount, int(time.time()), amount))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"❌ give_gift_flakes: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def gift_already_sent(key):
    row = _q('SELECT 1 FROM event_gifts_sent WHERE gift_key = %s', (key,), fetch='one')
    return row is not None


def open_advent(user_id, day, chat_id, gift):
    """Віконце адвент-календаря: True лише перший раз за день."""
    row = _q('''
        INSERT INTO advent_opened (user_id, day, chat_id, gift, opened_at) VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT DO NOTHING RETURNING day
    ''', (user_id, day, chat_id, gift, int(time.time())), fetch='one')
    return row is not None


def advent_count(user_id, since_day, until_day):
    row = _q('SELECT COUNT(*) FROM advent_opened WHERE user_id = %s AND day >= %s AND day <= %s',
             (user_id, since_day, until_day), fetch='one')
    return int(row[0]) if row else 0


def advent_opened_today(user_id, day):
    row = _q('SELECT gift FROM advent_opened WHERE user_id = %s AND day = %s', (user_id, day), fetch='one')
    return row[0] if row else None


# ============================================
# ТРЕТЄ ОНОВЛЕННЯ
# ============================================

def ensure_update3_tables():
    """Нові таблиці й стовпці третього оновлення (лише додаються, наявні дані не чіпаються)."""
    conn = get_connection()
    if not conn:
        return
    cursor = conn.cursor()
    try:
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS chat_settings (
                chat_id BIGINT, key TEXT, value BOOLEAN,
                PRIMARY KEY (chat_id, key)
            )
        ''')
        cursor.execute('ALTER TABLE user_currencies ADD COLUMN IF NOT EXISTS rewarded_level BIGINT')
        cursor.execute('ALTER TABLE daily_bonus ADD COLUMN IF NOT EXISTS freeze_used_at BIGINT DEFAULT 0')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_achievements (
                user_id BIGINT, chat_id BIGINT, ach_id TEXT, unlocked_at BIGINT DEFAULT 0,
                PRIMARY KEY (user_id, chat_id, ach_id)
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS snowball_throws (
                user_id BIGINT, day TEXT, throws INTEGER DEFAULT 0, hits INTEGER DEFAULT 0,
                PRIMARY KEY (user_id, day)
            )
        ''')
        conn.commit()
        logger.info("✅ Таблиці третього оновлення готові")
    except Exception as e:
        logger.error(f"❌ ensure_update3_tables: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()


_chat_settings_cache = {}


def chat_setting(chat_id, key, default=True):
    """Налаштування чату (/settings). Кеш на 60 с, щоб не ходити в базу на кожну команду."""
    now = time.time()
    ck = (int(chat_id), key)
    hit = _chat_settings_cache.get(ck)
    if hit and now - hit[1] < 60:
        return hit[0]
    row = _q('SELECT value FROM chat_settings WHERE chat_id = %s AND key = %s', (int(chat_id), key), fetch='one')
    value = default if row is None or row[0] is None else bool(row[0])
    _chat_settings_cache[ck] = (value, now)
    return value


def set_chat_setting(chat_id, key, value):
    _q('''
        INSERT INTO chat_settings (chat_id, key, value) VALUES (%s, %s, %s)
        ON CONFLICT (chat_id, key) DO UPDATE SET value = EXCLUDED.value
    ''', (int(chat_id), key, bool(value)))
    _chat_settings_cache[(int(chat_id), key)] = (bool(value), time.time())


def boss_active_raiders(days=7):
    """Скільки різних гравців били босів за останні дні."""
    since = int(time.time()) - days * 86400
    row = _q('SELECT COUNT(DISTINCT user_id) FROM boss_battle_participants WHERE joined_at >= %s',
             (since,), fetch='one')
    return int(row[0]) if row and row[0] else 0


def boss_participant_chats(boss_id):
    """chat_id усіх чатів, звідки били цього боса."""
    rows = _q('SELECT DISTINCT chat_id FROM boss_battle_participants WHERE boss_id = %s AND chat_id IS NOT NULL',
              (boss_id,), fetch='all')
    return [int(r[0]) for r in (rows or []) if r[0]]


def get_quiz_history(user_id, chat_id):
    """Усі відповіді гравця у квізі: {question_id: (correct, answered_at)}."""
    rows = _q('SELECT question_id, correct, answered_at FROM quiz_progress WHERE user_id = %s AND chat_id = %s',
              (user_id, chat_id), fetch='all')
    return {int(r[0]): (bool(r[1]), int(r[2] or 0)) for r in (rows or [])}


def claim_level_rewards(user_id, chat_id):
    """Атомарно забирає ще не нагороджені рівні. Повертає (від_рівня, до_рівня) або None.
    Хто ще не мав нагород (rewarded_level порожній), отримує їх за вже набрані рівні один раз."""
    row = _q('''
        WITH o AS (
            SELECT user_id, chat_id, COALESCE(rewarded_level, 1) AS old
            FROM user_currencies WHERE user_id = %s AND chat_id = %s FOR UPDATE
        )
        UPDATE user_currencies u SET rewarded_level = u.level
        FROM o WHERE u.user_id = o.user_id AND u.chat_id = o.chat_id AND o.old < u.level
        RETURNING o.old, u.level
    ''', (user_id, chat_id), fetch='one')
    if not row:
        return None
    return int(row[0]) + 1, int(row[1])


def snowball_throw(user_id, day, hit, max_throws=3, max_hits=2):
    """Атомарний кидок сніжки. Повертає (кидків_сьогодні, чи_зараховано_влучання) або None, якщо кидки скінчились."""
    _q('INSERT INTO snowball_throws (user_id, day, throws, hits) VALUES (%s, %s, 0, 0) ON CONFLICT DO NOTHING',
       (user_id, day))
    row = _q('''
        UPDATE snowball_throws s SET
            throws = s.throws + 1,
            hits = s.hits + CASE WHEN %s AND s.hits < %s THEN 1 ELSE 0 END
        FROM (SELECT user_id, day, hits AS old FROM snowball_throws
              WHERE user_id = %s AND day = %s FOR UPDATE) o
        WHERE s.user_id = o.user_id AND s.day = o.day AND s.throws < %s
        RETURNING s.throws, s.hits, o.old
    ''', (bool(hit), max_hits, user_id, day, max_throws), fetch='one')
    if not row:
        return None
    return int(row[0]), int(row[1]) > int(row[2])


# ============================================
# ДОСЯГНЕННЯ, ЩО ЗБЕРІГАЮТЬСЯ (15.12.2026)
# ============================================

def get_achievements(user_id, chat_id):
    """Відкриті досягнення гравця в чаті: {ach_id: unlocked_at} (0 = відкрито до того, як їх почали зберігати)."""
    rows = _q('SELECT ach_id, unlocked_at FROM user_achievements WHERE user_id = %s AND chat_id = %s',
              (user_id, chat_id), fetch='all')
    return {r[0]: int(r[1] or 0) for r in (rows or [])}


def get_achievements_all_chats(user_id):
    """Досягнення гравця в будь-якому чаті: {ach_id: unlocked_at} (найраніше)."""
    rows = _q('SELECT ach_id, MIN(unlocked_at) FROM user_achievements WHERE user_id = %s GROUP BY ach_id',
              (user_id,), fetch='all')
    return {r[0]: int(r[1] or 0) for r in (rows or [])}


def unlock_achievement(user_id, chat_id, ach_id, unlocked_at=None):
    """True лише першого разу: так нагорода й оголошення приходять один раз."""
    if unlocked_at is None:
        unlocked_at = int(time.time())
    n = _q('INSERT INTO user_achievements (user_id, chat_id, ach_id, unlocked_at) VALUES (%s, %s, %s, %s) '
           'ON CONFLICT DO NOTHING', (user_id, chat_id, ach_id, unlocked_at), fetch='rowcount')
    return bool(n)


# ---------- 🏅 Герой і лох дня (/today, /titles) ----------

_day_titles_ready = False


def _ensure_day_titles(cursor):
    global _day_titles_ready
    if _day_titles_ready:
        return
    cursor.execute('''CREATE TABLE IF NOT EXISTS day_titles (
        chat_id BIGINT NOT NULL, day TEXT NOT NULL,
        hero_id BIGINT, hero_name TEXT, hero_reason TEXT,
        loser_id BIGINT, loser_name TEXT, loser_reason TEXT,
        PRIMARY KEY (chat_id, day))''')
    _day_titles_ready = True


def chat_players(chat_id):
    """[(user_id, username)] гравців з хряками в цьому чаті."""
    conn = get_connection()
    if not conn:
        return []
    try:
        with conn.cursor() as cursor:
            cursor.execute('''SELECT DISTINCT ON (user_id) user_id, username FROM hryaky
                              WHERE chat_id = %s AND user_id IS NOT NULL ORDER BY user_id''', (chat_id,))
            return [(r[0], r[1] or str(r[0])) for r in cursor.fetchall()]
    except Exception as e:
        logger.error(f"❌ chat_players: {e}")
        return []
    finally:
        conn.close()


def day_titles(chat_id, day, pick=None):
    """Титули чату на день. Якщо їх ще немає і є pick() -> (hero, loser, hero_reason, loser_reason),
    записує вибір один раз (повторний виклик того ж дня повертає вже обраних)."""
    conn = get_connection()
    if not conn:
        return None
    try:
        with conn.cursor() as cursor:
            _ensure_day_titles(cursor)
            cursor.execute('''SELECT hero_name, hero_reason, loser_name, loser_reason FROM day_titles
                              WHERE chat_id = %s AND day = %s''', (chat_id, day))
            row = cursor.fetchone()
            if row or pick is None:
                conn.commit()
                return row
            chosen = pick()
            if not chosen:
                conn.commit()
                return None
            (hid, hname), (lid, lname), hreason, lreason = chosen
            cursor.execute('''INSERT INTO day_titles (chat_id, day, hero_id, hero_name, hero_reason,
                                                      loser_id, loser_name, loser_reason)
                              VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (chat_id, day) DO NOTHING''',
                           (chat_id, day, hid, hname, hreason, lid, lname, lreason))
            cursor.execute('''SELECT hero_name, hero_reason, loser_name, loser_reason FROM day_titles
                              WHERE chat_id = %s AND day = %s''', (chat_id, day))
            row = cursor.fetchone()
        conn.commit()
        return row
    except Exception as e:
        logger.error(f"❌ day_titles: {e}")
        try:
            conn.rollback()
        except Exception:
            pass
        return None
    finally:
        conn.close()


def title_counts(chat_id, limit=10):
    """[(ім'я, разів героєм, разів лохом)] за весь час, найчастіші першими."""
    conn = get_connection()
    if not conn:
        return []
    try:
        with conn.cursor() as cursor:
            _ensure_day_titles(cursor)
            cursor.execute('''
                SELECT max(name), sum(hero), sum(loser) FROM (
                    SELECT hero_id AS uid, hero_name AS name, 1 AS hero, 0 AS loser FROM day_titles WHERE chat_id = %s
                    UNION ALL
                    SELECT loser_id, loser_name, 0, 1 FROM day_titles WHERE chat_id = %s
                ) t GROUP BY uid ORDER BY sum(hero) + sum(loser) DESC, max(name) LIMIT %s''',
                           (chat_id, chat_id, limit))
            rows = [(r[0], int(r[1]), int(r[2])) for r in cursor.fetchall()]
        conn.commit()
        return rows
    except Exception as e:
        logger.error(f"❌ title_counts: {e}")
        return []
    finally:
        conn.close()



# ---------- 📊 Економіка: звідки приходять і куди йдуть монети (/economy) ----------

_extra_ready = set()


def _ensure(name, ddl):
    if name in _extra_ready:
        return
    _q(ddl)
    _extra_ready.add(name)


def _caller_name():
    import sys
    try:
        return sys._getframe(2).f_code.co_name
    except Exception:
        return '?'


def _coin_flow(source, issued, spent):
    """Додає до денного підсумку: скільки монет видано і витрачено з цього місця коду."""
    try:
        _ensure('coin_flow', '''CREATE TABLE IF NOT EXISTS coin_flow (
            day TEXT NOT NULL, source TEXT NOT NULL, issued BIGINT DEFAULT 0, spent BIGINT DEFAULT 0,
            n INTEGER DEFAULT 0, PRIMARY KEY (day, source))''')
        _q('''INSERT INTO coin_flow (day, source, issued, spent, n) VALUES (%s, %s, %s, %s, 1)
              ON CONFLICT (day, source) DO UPDATE SET issued = coin_flow.issued + EXCLUDED.issued,
                  spent = coin_flow.spent + EXCLUDED.spent, n = coin_flow.n + 1''',
           (_kyiv_day(), str(source)[:60], int(issued), int(spent)))
    except Exception as e:
        logger.warning(f"⚠️ coin_flow: {e}")


def coin_flow_report(days=7):
    """(за сьогодні [(source, issued, spent, n)], за days днів [...], (видано, витрачено) всього, монет у гравців)."""
    _ensure('coin_flow', '''CREATE TABLE IF NOT EXISTS coin_flow (
        day TEXT NOT NULL, source TEXT NOT NULL, issued BIGINT DEFAULT 0, spent BIGINT DEFAULT 0,
        n INTEGER DEFAULT 0, PRIMARY KEY (day, source))''')
    today = _kyiv_day()
    since = _kyiv_day(days - 1)
    q = '''SELECT source, sum(issued), sum(spent), sum(n) FROM coin_flow WHERE day >= %s AND day <= %s
             GROUP BY source ORDER BY sum(issued) + sum(spent) DESC'''
    day_rows = _q(q, (today, today), fetch='all') or []
    week_rows = _q(q, (since, today), fetch='all') or []
    held = _q('SELECT coalesce(sum(coins), 0), count(*) FROM user_currencies', fetch='one') or (0, 0)
    return day_rows, week_rows, (int(held[0]), int(held[1]))


# ---------- 🎯 Тижнева мета (/week) ----------

def _week_key():
    from datetime import datetime, timedelta
    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo('Europe/Kiev'))
    except Exception:
        now = datetime.utcnow() + timedelta(hours=2)
    y, w, _ = now.isocalendar()
    return f"{y}-W{w:02d}"


def _ensure_week():
    _ensure('weekly_goals', '''CREATE TABLE IF NOT EXISTS weekly_goals (
        user_id BIGINT NOT NULL, chat_id BIGINT NOT NULL, week TEXT NOT NULL, goal TEXT NOT NULL,
        progress INTEGER DEFAULT 0, done BOOLEAN DEFAULT FALSE,
        PRIMARY KEY (user_id, chat_id, week, goal))''')


def week_add(user_id, chat_id, goal, inc, target):
    """+inc до цілі тижня. Повертає True рівно один раз, коли ціль щойно виконана."""
    _ensure_week()
    week = _week_key()
    row = _q('''INSERT INTO weekly_goals (user_id, chat_id, week, goal, progress) VALUES (%s, %s, %s, %s, %s)
                 ON CONFLICT (user_id, chat_id, week, goal) DO UPDATE SET progress = weekly_goals.progress + EXCLUDED.progress
                 RETURNING progress, done''', (user_id, chat_id, week, goal, int(inc)), fetch='one')
    if not row or row[1] or row[0] < target:
        return False
    flipped = _q('''UPDATE weekly_goals SET done = TRUE
                     WHERE user_id = %s AND chat_id = %s AND week = %s AND goal = %s AND NOT done''',
                 (user_id, chat_id, week, goal), fetch='rowcount')
    return bool(flipped)


def week_mark_all(user_id, chat_id, goals):
    """Якщо всі goals виконані і бонус «усі» ще не видано — позначає його. True рівно один раз."""
    _ensure_week()
    week = _week_key()
    row = _q('''SELECT count(*) FROM weekly_goals WHERE user_id = %s AND chat_id = %s AND week = %s
                 AND goal = ANY(%s) AND done''', (user_id, chat_id, week, list(goals)), fetch='one')
    if not row or row[0] < len(goals):
        return False
    ins = _q('''INSERT INTO weekly_goals (user_id, chat_id, week, goal, progress, done)
                 VALUES (%s, %s, %s, 'all', 1, TRUE) ON CONFLICT DO NOTHING''',
             (user_id, chat_id, week, ), fetch='rowcount')
    return bool(ins)


def week_progress(user_id, chat_id):
    """{goal: (progress, done)} за цей тиждень."""
    _ensure_week()
    rows = _q('''SELECT goal, progress, done FROM weekly_goals WHERE user_id = %s AND chat_id = %s AND week = %s''',
              (user_id, chat_id, _week_key()), fetch='all') or []
    return {g: (int(p), bool(d)) for g, p, d in rows}


# ---------- 🏆 Історія /top (/hallofshame) ----------

def top_save(chat_id, category, names):
    _ensure('top_history', '''CREATE TABLE IF NOT EXISTS top_history (
        id BIGSERIAL PRIMARY KEY, chat_id BIGINT NOT NULL, at BIGINT NOT NULL, category TEXT,
        first TEXT, second TEXT, third TEXT)''')
    names = list(names) + [None, None, None]
    _q('''INSERT INTO top_history (chat_id, at, category, first, second, third)
          VALUES (%s, %s, %s, %s, %s, %s)''', (chat_id, int(time.time()), category, names[0], names[1], names[2]))


def top_hall(chat_id, limit=10):
    """[(ім'я, разів першим, разів у трійці)]."""
    _ensure('top_history', '''CREATE TABLE IF NOT EXISTS top_history (
        id BIGSERIAL PRIMARY KEY, chat_id BIGINT NOT NULL, at BIGINT NOT NULL, category TEXT,
        first TEXT, second TEXT, third TEXT)''')
    rows = _q('''SELECT name, sum(gold), count(*) FROM (
                     SELECT first AS name, 1 AS gold FROM top_history WHERE chat_id = %s
                     UNION ALL SELECT second, 0 FROM top_history WHERE chat_id = %s
                     UNION ALL SELECT third, 0 FROM top_history WHERE chat_id = %s) t
                  WHERE name IS NOT NULL GROUP BY name ORDER BY sum(gold) DESC, count(*) DESC LIMIT %s''',
              (chat_id, chat_id, chat_id, limit), fetch='all') or []
    return [(r[0], int(r[1]), int(r[2])) for r in rows]


# ---------- 🤝 Квест чату на тиждень (/chatquest) ----------

def _ensure_chat_week():
    _ensure('chat_week', '''CREATE TABLE IF NOT EXISTS chat_week (
        chat_id BIGINT NOT NULL, week TEXT NOT NULL, kg BIGINT DEFAULT 0, done BOOLEAN DEFAULT FALSE,
        PRIMARY KEY (chat_id, week))''')


def chat_week_add(chat_id, kg, target):
    """+kg до спільної ваги чату за тиждень. Повертає True рівно один раз, коли ціль щойно досягнута."""
    _ensure_chat_week()
    week = _week_key()
    row = _q('''INSERT INTO chat_week (chat_id, week, kg) VALUES (%s, %s, %s)
                ON CONFLICT (chat_id, week) DO UPDATE SET kg = chat_week.kg + EXCLUDED.kg
                RETURNING kg, done''', (chat_id, week, int(kg)), fetch='one')
    if not row or row[1] or row[0] < target:
        return False
    flipped = _q('UPDATE chat_week SET done = TRUE WHERE chat_id = %s AND week = %s AND NOT done',
                 (chat_id, week), fetch='rowcount')
    return bool(flipped)


def chat_week_get(chat_id):
    """(кг за цей тиждень, виконано)."""
    _ensure_chat_week()
    row = _q('SELECT kg, done FROM chat_week WHERE chat_id = %s AND week = %s',
             (chat_id, _week_key()), fetch='one')
    return (int(row[0]), bool(row[1])) if row else (0, False)



# ---------- 🧠 /quizparty: вікторина на весь чат (стан у базі) ----------

def _ensure_quiz_party():
    _ensure('quiz_party', '''CREATE TABLE IF NOT EXISTS quiz_party (
        chat_id BIGINT PRIMARY KEY, round_id BIGINT NOT NULL, q_index INTEGER DEFAULT 0,
        question_id INTEGER, answered_by BIGINT, active BOOLEAN DEFAULT TRUE, updated_at BIGINT)''')


def quiz_party_start(chat_id, round_id, stale_after=600):
    """Починає раунд, якщо в чаті немає живого. True, якщо почали."""
    _ensure_quiz_party()
    now = int(time.time())
    row = _q('''INSERT INTO quiz_party (chat_id, round_id, q_index, question_id, answered_by, active, updated_at)
                 VALUES (%s, %s, 0, NULL, NULL, TRUE, %s)
                 ON CONFLICT (chat_id) DO UPDATE SET round_id = EXCLUDED.round_id, q_index = 0, question_id = NULL,
                     answered_by = NULL, active = TRUE, updated_at = EXCLUDED.updated_at
                 WHERE NOT quiz_party.active OR quiz_party.updated_at < %s
                 RETURNING round_id''', (chat_id, round_id, now, now - stale_after), fetch='one')
    return bool(row)


def quiz_party_set_question(chat_id, round_id, q_index, question_id):
    _q('''UPDATE quiz_party SET q_index = %s, question_id = %s, answered_by = NULL, updated_at = %s
          WHERE chat_id = %s AND round_id = %s AND active''',
       (q_index, question_id, int(time.time()), chat_id, round_id))


def quiz_party_answer(chat_id, round_id, q_index, user_id):
    """Перша правильна відповідь на питання. True лише для одного гравця."""
    _ensure_quiz_party()
    n = _q('''UPDATE quiz_party SET answered_by = %s, updated_at = %s
              WHERE chat_id = %s AND round_id = %s AND q_index = %s AND active AND answered_by IS NULL''',
           (user_id, int(time.time()), chat_id, round_id, q_index), fetch='rowcount')
    return bool(n)


def quiz_party_state(chat_id):
    """(round_id, q_index, answered_by, active) або None."""
    _ensure_quiz_party()
    return _q('SELECT round_id, q_index, answered_by, active FROM quiz_party WHERE chat_id = %s',
              (chat_id,), fetch='one')


def quiz_party_end(chat_id, round_id):
    _q('UPDATE quiz_party SET active = FALSE, updated_at = %s WHERE chat_id = %s AND round_id = %s',
       (int(time.time()), chat_id, round_id))


# ---------- ✍️ Фрази гравців (/addphrase) ----------

def _ensure_custom_phrases():
    _ensure('custom_phrases', '''CREATE TABLE IF NOT EXISTS custom_phrases (
        id BIGSERIAL PRIMARY KEY, chat_id BIGINT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL,
        author_id BIGINT, status TEXT DEFAULT 'pending', created_at BIGINT)''')


def phrase_add(chat_id, kind, text, author_id, max_pending=5):
    """Нова фраза на перевірку. Повертає id або None, якщо в автора вже max_pending на перевірці."""
    _ensure_custom_phrases()
    row = _q('''SELECT count(*) FROM custom_phrases WHERE chat_id = %s AND author_id = %s AND status = 'pending' ''',
             (chat_id, author_id), fetch='one')
    if row and row[0] >= max_pending:
        return None
    row = _q('''INSERT INTO custom_phrases (chat_id, kind, text, author_id, created_at)
                VALUES (%s, %s, %s, %s, %s) RETURNING id''',
             (chat_id, kind, text, author_id, int(time.time())), fetch='one')
    return int(row[0]) if row else None


def phrase_decide(phrase_id, chat_id, approve):
    """Схвалити/відхилити фразу на перевірці. Повертає (kind, text) або None, якщо вже вирішено."""
    _ensure_custom_phrases()
    row = _q('''UPDATE custom_phrases SET status = %s WHERE id = %s AND chat_id = %s AND status = 'pending'
                RETURNING kind, text''', ('ok' if approve else 'no', phrase_id, chat_id), fetch='one')
    return (row[0], row[1]) if row else None


def phrases_approved(chat_id):
    """{kind: [text]} схвалених фраз чату."""
    _ensure_custom_phrases()
    rows = _q('''SELECT kind, text FROM custom_phrases WHERE chat_id = %s AND status = 'ok' ORDER BY id''',
              (chat_id,), fetch='all') or []
    out = {}
    for kind, text in rows:
        out.setdefault(kind, []).append(text)
    return out


# ---------- 🏆 Сезон чату (/season) ----------

def _month_key(offset=0):
    from datetime import datetime, timedelta
    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo('Europe/Kiev'))
    except Exception:
        now = datetime.utcnow() + timedelta(hours=2)
    y, m = now.year, now.month - offset
    while m <= 0:
        m += 12
        y -= 1
    return f"{y}-{m:02d}"


def _ensure_season():
    _ensure('season_points', '''CREATE TABLE IF NOT EXISTS season_points (
        chat_id BIGINT NOT NULL, month TEXT NOT NULL, user_id BIGINT NOT NULL, name TEXT, kg BIGINT DEFAULT 0,
        PRIMARY KEY (chat_id, month, user_id))''')
    _ensure('season_rewarded', '''CREATE TABLE IF NOT EXISTS season_rewarded (
        chat_id BIGINT NOT NULL, month TEXT NOT NULL, winner_id BIGINT, winner_name TEXT, kg BIGINT,
        PRIMARY KEY (chat_id, month))''')


def season_add(chat_id, user_id, name, kg):
    _ensure_season()
    _q('''INSERT INTO season_points (chat_id, month, user_id, name, kg) VALUES (%s, %s, %s, %s, %s)
          ON CONFLICT (chat_id, month, user_id) DO UPDATE SET kg = season_points.kg + EXCLUDED.kg,
              name = COALESCE(EXCLUDED.name, season_points.name)''',
       (chat_id, _month_key(), user_id, name, int(kg)))


def season_top(chat_id, month=None, limit=10):
    _ensure_season()
    rows = _q('''SELECT user_id, name, kg FROM season_points WHERE chat_id = %s AND month = %s
                 ORDER BY kg DESC, user_id LIMIT %s''', (chat_id, month or _month_key(), limit), fetch='all') or []
    return [(int(u), n or str(u), int(k)) for u, n, k in rows]


def season_champion(chat_id, month):
    _ensure_season()
    row = _q('SELECT winner_id, winner_name, kg FROM season_rewarded WHERE chat_id = %s AND month = %s',
             (chat_id, month), fetch='one')
    return (int(row[0]), row[1], int(row[2])) if row and row[0] else None


def season_close_month(month):
    """Для кожного чату з очками за month, ще не нагородженого: записує переможця рівно один раз.
    Повертає [(chat_id, winner_id, name, kg)] щойно закритих."""
    _ensure_season()
    rows = _q('''SELECT DISTINCT ON (p.chat_id) p.chat_id, p.user_id, p.name, p.kg FROM season_points p
                 WHERE p.month = %s AND p.kg > 0
                   AND NOT EXISTS (SELECT 1 FROM season_rewarded r WHERE r.chat_id = p.chat_id AND r.month = %s)
                 ORDER BY p.chat_id, p.kg DESC, p.user_id''', (month, month), fetch='all') or []
    done = []
    for chat_id, uid, name, kg in rows:
        n = _q('''INSERT INTO season_rewarded (chat_id, month, winner_id, winner_name, kg)
                  VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING''',
               (chat_id, month, uid, name, kg), fetch='rowcount')
        if n:
            done.append((int(chat_id), int(uid), name or str(uid), int(kg)))
    return done


# ---------- 🏁 Перегони хряків (/race) ----------

def _ensure_races():
    _ensure('races', '''CREATE TABLE IF NOT EXISTS races (
        chat_id BIGINT PRIMARY KEY, race_id BIGINT NOT NULL, status TEXT NOT NULL,
        players JSONB DEFAULT '[]'::jsonb, updated_at BIGINT)''')


def race_get(chat_id):
    """(race_id, status, players, updated_at) або None."""
    _ensure_races()
    row = _q('SELECT race_id, status, players, updated_at FROM races WHERE chat_id = %s', (chat_id,), fetch='one')
    if not row:
        return None
    players = row[2] if isinstance(row[2], list) else json.loads(row[2] or '[]')
    return int(row[0]), row[1], players, int(row[3] or 0)


def race_open(chat_id, race_id):
    """Відкриває запис на перегони, якщо в чаті немає незакінчених. True, якщо відкрито."""
    _ensure_races()
    row = _q('''INSERT INTO races (chat_id, race_id, status, players, updated_at) VALUES (%s, %s, 'join', '[]'::jsonb, %s)
                ON CONFLICT (chat_id) DO UPDATE SET race_id = EXCLUDED.race_id, status = 'join',
                    players = '[]'::jsonb, updated_at = EXCLUDED.updated_at
                WHERE races.status = 'done'
                RETURNING race_id''', (chat_id, race_id, int(time.time())), fetch='one')
    return bool(row)


def race_join(chat_id, race_id, user_id, name, max_players=8):
    """Додає гравця. Повертає кількість учасників або None (запис закрито, повно або вже записаний)."""
    _ensure_races()
    entry = json.dumps([[int(user_id), name]])
    row = _q('''UPDATE races SET players = players || %s::jsonb, updated_at = %s
                WHERE chat_id = %s AND race_id = %s AND status = 'join'
                  AND jsonb_array_length(players) < %s
                  AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(players) e WHERE (e->>0)::bigint = %s)
                RETURNING jsonb_array_length(players)''',
             (entry, int(time.time()), chat_id, race_id, max_players, int(user_id)), fetch='one')
    return int(row[0]) if row else None


def race_set_status(chat_id, race_id, status, from_status=None):
    """Міняє стан перегонів. True, якщо змінено (з from_status, якщо вказано)."""
    _ensure_races()
    if from_status:
        n = _q('''UPDATE races SET status = %s, updated_at = %s WHERE chat_id = %s AND race_id = %s AND status = %s''',
               (status, int(time.time()), chat_id, race_id, from_status), fetch='rowcount')
    else:
        n = _q('''UPDATE races SET status = %s, updated_at = %s WHERE chat_id = %s AND race_id = %s''',
               (status, int(time.time()), chat_id, race_id), fetch='rowcount')
    return bool(n)
