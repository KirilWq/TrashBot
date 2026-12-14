"""
Запрошення друзів (/invite): t.me/<бот>?start=ref_<id запрошувача>.

Правила:
- зараховується лише новий гравець (без жодного хряка), не сам запрошувач,
  і запрошувач мусить мати хоча б одного хряка;
- один новачок — одне запрошення (invitee_id — ключ таблиці);
- нагорода, коли новачок погодує хряка в REQUIRED_DAYS різних днів (за Києвом),
  щоб другі акаунти не ставали фермою;
- запрошувач отримує нагороду не більше ніж за MAX_REWARDED_PER_INVITER друзів.
"""
import logging
import time

from db import get_connection, _kyiv_day

logger = logging.getLogger(__name__)

REQUIRED_DAYS = 3
MAX_REWARDED_PER_INVITER = 20


def init_table():
    conn = get_connection()
    if not conn:
        return
    cursor = conn.cursor()
    try:
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS referrals (
                invitee_id BIGINT PRIMARY KEY,
                inviter_id BIGINT NOT NULL,
                created_at BIGINT,
                feed_days INT DEFAULT 0,
                last_day TEXT,
                rewarded BOOLEAN DEFAULT FALSE,
                inviter_rewarded BOOLEAN DEFAULT FALSE
            )
        ''')
        cursor.execute('CREATE INDEX IF NOT EXISTS referrals_inviter_idx ON referrals (inviter_id)')
        conn.commit()
        logger.info("✅ Таблиця referrals готова")
    except Exception as e:
        logger.error(f"❌ Не вдалося створити таблицю referrals: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()


def has_any_pig(user_id):
    """True, якщо в гравця є хоч один хряк у будь-якому чаті. None — якщо БД недоступна."""
    conn = get_connection()
    if not conn:
        return None
    cursor = conn.cursor()
    try:
        cursor.execute('SELECT 1 FROM hryaky WHERE user_id = %s LIMIT 1', (user_id,))
        return cursor.fetchone() is not None
    except Exception as e:
        logger.error(f"❌ has_any_pig: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def best_pig_chat(user_id):
    """Чат найважчого хряка гравця (туди йде нагорода предметами) або None."""
    conn = get_connection()
    if not conn:
        return None
    cursor = conn.cursor()
    try:
        cursor.execute('SELECT chat_id FROM hryaky WHERE user_id = %s ORDER BY weight DESC LIMIT 1', (user_id,))
        row = cursor.fetchone()
        return row[0] if row else None
    except Exception as e:
        logger.error(f"❌ best_pig_chat: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def register(invitee_id, inviter_id):
    """
    Записує запрошення. Повертає код:
    'ok', 'self', 'not_new', 'bad_inviter', 'already', 'error'.
    """
    if invitee_id == inviter_id:
        return 'self'
    invitee_has = has_any_pig(invitee_id)
    if invitee_has is None:
        return 'error'
    if invitee_has:
        return 'not_new'
    if not has_any_pig(inviter_id):
        return 'bad_inviter'
    conn = get_connection()
    if not conn:
        return 'error'
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO referrals (invitee_id, inviter_id, created_at)
            VALUES (%s, %s, %s)
            ON CONFLICT (invitee_id) DO NOTHING
        ''', (invitee_id, inviter_id, int(time.time())))
        inserted = cursor.rowcount == 1
        conn.commit()
        return 'ok' if inserted else 'already'
    except Exception as e:
        logger.error(f"❌ referrals.register: {e}")
        conn.rollback()
        return 'error'
    finally:
        cursor.close()
        conn.close()


def note_feed(invitee_id):
    """
    Зараховує день годування новачка. Якщо це REQUIRED_DAYS-й день, атомарно
    позначає нагороду й повертає (inviter_id, inviter_gets_reward). Інакше None.
    """
    conn = get_connection()
    if not conn:
        return None
    cursor = conn.cursor()
    try:
        today = _kyiv_day()
        cursor.execute('''
            UPDATE referrals SET feed_days = feed_days + 1, last_day = %s
            WHERE invitee_id = %s AND NOT rewarded AND (last_day IS NULL OR last_day <> %s)
            RETURNING inviter_id, feed_days
        ''', (today, invitee_id, today))
        row = cursor.fetchone()
        if not row or row[1] < REQUIRED_DAYS:
            conn.commit()
            return None
        inviter_id = row[0]
        cursor.execute('''
            UPDATE referrals SET rewarded = TRUE
            WHERE invitee_id = %s AND NOT rewarded
            RETURNING inviter_id
        ''', (invitee_id,))
        if not cursor.fetchone():
            conn.commit()
            return None
        cursor.execute('SELECT COUNT(*) FROM referrals WHERE inviter_id = %s AND inviter_rewarded',
                       (inviter_id,))
        inviter_ok = cursor.fetchone()[0] < MAX_REWARDED_PER_INVITER
        if inviter_ok:
            cursor.execute('UPDATE referrals SET inviter_rewarded = TRUE WHERE invitee_id = %s', (invitee_id,))
        conn.commit()
        return inviter_id, inviter_ok
    except Exception as e:
        logger.error(f"❌ referrals.note_feed: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def stats(inviter_id):
    """(скільки запрошено, скільки вже з нагородою)."""
    conn = get_connection()
    if not conn:
        return 0, 0
    cursor = conn.cursor()
    try:
        cursor.execute('''
            SELECT COUNT(*), COUNT(*) FILTER (WHERE rewarded)
            FROM referrals WHERE inviter_id = %s
        ''', (inviter_id,))
        row = cursor.fetchone()
        return int(row[0] or 0), int(row[1] or 0)
    except Exception as e:
        logger.error(f"❌ referrals.stats: {e}")
        conn.rollback()
        return 0, 0
    finally:
        cursor.close()
        conn.close()


def get_language_row(user_id):
    """Мова з таблиці user_languages або None, якщо рядка немає."""
    conn = get_connection()
    if not conn:
        return None
    cursor = conn.cursor()
    try:
        cursor.execute('SELECT language FROM user_languages WHERE user_id = %s', (user_id,))
        row = cursor.fetchone()
        return row[0] if row else None
    except Exception as e:
        logger.error(f"❌ get_language_row: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()
