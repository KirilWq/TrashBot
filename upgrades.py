"""
Прокачка хряка (/upgrade): постійні апгрейди за монети з ростучою ціною.

Апгрейди окремі для кожного хряка (гравець + чат), як і монети.
Купівля атомарна: монети списуються через spend_coins(), рівень піднімається
лише якщо він не змінився за цей час (подвійне натискання не дає два рівні),
інакше монети повертаються.
"""
import logging

from db import get_connection

logger = logging.getLogger(__name__)

BASE_COOLDOWN_H = 12

# id: (емодзі, назва, макс. рівень, ціни по рівнях, опис ефекту)
FEEDER_HOURS = [12, 11, 10, 9, 8, 7, 6]


def _prices(base, mult, n):
    out = []
    p = base
    for _ in range(n):
        out.append(int(round(p / 50.0)) * 50)
        p *= mult
    return out


UPGRADES = {
    'feeder': {'emoji': '🍽️', 'name': 'Годівниця', 'max': 6,
               'prices': [500, 1200, 2500, 5000, 10000, 20000]},
    'stomach': {'emoji': '🧱', 'name': 'Шлунок', 'max': 10, 'prices': _prices(300, 1.5, 10)},
    'appetite': {'emoji': '🎯', 'name': 'Апетит', 'max': 10, 'prices': _prices(400, 1.55, 10)},
    'muscles': {'emoji': '💪', 'name': "М'язи", 'max': 10, 'prices': _prices(400, 1.5, 10)},
    'wallet': {'emoji': '💰', 'name': 'Скарбничка', 'max': 10, 'prices': _prices(250, 1.5, 10)},
    'snout': {'emoji': '🐽', 'name': 'Нюх', 'max': 8, 'prices': _prices(300, 1.6, 8)},
}
ORDER = ['feeder', 'stomach', 'appetite', 'muscles', 'wallet', 'snout']
ALIASES = {
    'feeder': 'feeder', 'годівниця': 'feeder', 'кормушка': 'feeder',
    'stomach': 'stomach', 'шлунок': 'stomach', 'желудок': 'stomach',
    'appetite': 'appetite', 'апетит': 'appetite', 'аппетит': 'appetite',
    'muscles': 'muscles', "м'язи": 'muscles', 'мязи': 'muscles', 'мышцы': 'muscles',
    'wallet': 'wallet', 'скарбничка': 'wallet', 'копилка': 'wallet',
    'snout': 'snout', 'нюх': 'snout',
}

# Звання за суму рівнів
TIERS = [(0, '🐷 Звичайний хряк'), (8, '🐗 Прокачаний хряк'), (20, '🦾 Елітний хряк'),
         (35, '👑 Легендарний хряк'), (54, '🏆 Абсолютний хряк')]


def effect_text(upg_id, level):
    """Опис ефекту на рівні level (українською, перекладається словниками)."""
    if upg_id == 'feeder':
        return f"годувати раз на {FEEDER_HOURS[level]} год"
    if upg_id == 'stomach':
        return f"найгірше годування {min(0, -10 + level):+d} кг"
    if upg_id == 'appetite':
        return f"найкраще годування +{30 + 2 * level} кг"
    if upg_id == 'muscles':
        return f"+{3 * level}% сили в дуелях"
    if upg_id == 'wallet':
        return f"+{3 * level} монет за годування"
    if upg_id == 'snout':
        return f"{7 + level}% шанс пригоди"
    return ''


def tier_of(levels):
    total = sum(levels.get(u, 0) for u in ORDER)
    name = TIERS[0][1]
    for need, title in TIERS:
        if total >= need:
            name = title
    return total, name


def init_table():
    conn = get_connection()
    if not conn:
        return
    cursor = conn.cursor()
    try:
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS hryak_upgrades (
                user_id BIGINT,
                chat_id BIGINT,
                upgrade_id TEXT,
                level INT DEFAULT 0,
                PRIMARY KEY (user_id, chat_id, upgrade_id)
            )
        ''')
        conn.commit()
        logger.info("✅ Таблиця hryak_upgrades готова")
    except Exception as e:
        logger.error(f"❌ Не вдалося створити hryak_upgrades: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()


def get_levels(user_id, chat_id):
    """{upgrade_id: рівень} для хряка; порожній словник, якщо апгрейдів немає або БД недоступна."""
    if not user_id or not chat_id:
        return {}
    conn = get_connection()
    if not conn:
        return {}
    cursor = conn.cursor()
    try:
        cursor.execute('SELECT upgrade_id, level FROM hryak_upgrades WHERE user_id = %s AND chat_id = %s',
                       (user_id, chat_id))
        return {u: int(l) for u, l in cursor.fetchall() if u in UPGRADES}
    except Exception as e:
        logger.error(f"❌ get_levels: {e}")
        conn.rollback()
        return {}
    finally:
        cursor.close()
        conn.close()


def next_price(upg_id, level):
    u = UPGRADES[upg_id]
    if level >= u['max']:
        return None
    return u['prices'][level]


def _bump(user_id, chat_id, upg_id, expected):
    """Підняти рівень з expected на expected+1. True, якщо вдалося."""
    conn = get_connection()
    if not conn:
        return False
    cursor = conn.cursor()
    try:
        if expected == 0:
            cursor.execute('''
                INSERT INTO hryak_upgrades (user_id, chat_id, upgrade_id, level) VALUES (%s, %s, %s, 1)
                ON CONFLICT (user_id, chat_id, upgrade_id) DO UPDATE SET level = hryak_upgrades.level + 1
                WHERE hryak_upgrades.level = 0
                RETURNING level
            ''', (user_id, chat_id, upg_id))
        else:
            cursor.execute('''
                UPDATE hryak_upgrades SET level = level + 1
                WHERE user_id = %s AND chat_id = %s AND upgrade_id = %s AND level = %s
                RETURNING level
            ''', (user_id, chat_id, upg_id, expected))
        ok = cursor.fetchone() is not None
        conn.commit()
        return ok
    except Exception as e:
        logger.error(f"❌ upgrades._bump: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def buy(user_id, chat_id, upg_id, spend_coins, refund):
    """
    Купує наступний рівень. Повертає (код, новий_рівень, ціна):
    'ok', 'max', 'no_coins', 'error'.
    """
    levels = get_levels(user_id, chat_id)
    level = levels.get(upg_id, 0)
    price = next_price(upg_id, level)
    if price is None:
        return 'max', level, 0
    if spend_coins(user_id, chat_id, price) is None:
        return 'no_coins', level, price
    if not _bump(user_id, chat_id, upg_id, level):
        refund(user_id, chat_id, price)
        return 'error', level, price
    logger.info(f"⬆️ Апгрейд {upg_id} {level}→{level + 1} для {chat_id}_{user_id} за {price}")
    return 'ok', level + 1, price


# ---------- ефекти ----------

def feed_cooldown(user_id, chat_id, levels=None):
    lv = (levels if levels is not None else get_levels(user_id, chat_id)).get('feeder', 0)
    return FEEDER_HOURS[min(lv, len(FEEDER_HOURS) - 1)] * 3600


def feed_range(levels):
    """(мін, макс) зміни ваги за годування."""
    return min(0, -10 + levels.get('stomach', 0)), 30 + 2 * levels.get('appetite', 0)


def duel_multiplier(user_id, chat_id):
    return 1 + 0.03 * get_levels(user_id, chat_id).get('muscles', 0)


def feed_bonus_coins(levels):
    return 3 * levels.get('wallet', 0)


def adventure_chance(levels):
    return 0.07 + 0.01 * levels.get('snout', 0)
