"""
🏚 /barn: хлів чату. Будують гуртом за монети, користь мають усі гравці чату.

- 10 рівнів, у кожного своя ціна (LEVELS). Монети кидають кнопками або /barn 300.
- Користь: каша раз на день (за Києвом), коротші мандри, м'якші невдачі в мандрах,
  більша здобич малих, четвертий похід на день, монети за виграну дуель.
- Хлів не дає монет за годування: інакше енергетики почали б окупати себе (див. LEVEL_COINS_CAP у bot.py).
- Гроші йдуть одним запитом: спершу списуємо з гравця, потім кладемо в хлів. Не поклалось, повертаємо.
"""
import logging
import time

import db as _db
import farm
from farm import kb, safe

logger = logging.getLogger(__name__)

# (назва, ціна рівня, що нового дає)
LEVELS = (
    ("Корито", 500, "🥣 каша раз на день, +5 кг"),
    ("Лежанка", 1200, "🚶 мандри на 10% коротші"),
    ("Друге відро", 2200, "🥣 каша вже +10 кг"),
    ("Паркан", 3500, "🛡 у мандрах хряк губить удвічі менше"),
    ("Дитячий куток", 5000, "👶 малі приносять з рейду на 20% більше"),
    ("Кухня", 7000, "🥣 каша вже +20 кг"),
    ("Віз", 9500, "🚶 четвертий похід на день"),
    ("Арена", 12500, "⚔️ за виграну дуель у півтора раза більше монет"),
    ("Льох", 16000, "🥣 каша вже +35 кг"),
    ("Золоте корито", 20000, "🥣 каша +50 кг і 🍎 вітаміни до неї"),
)
MAX_LEVEL = len(LEVELS)
PORRIDGE = ((10, 50), (9, 35), (6, 20), (3, 10), (1, 5))   # (з якого рівня, скільки кг)
GIVE = (50, 200, 1000)
GIVE_MAX = 100000

_bot = None
_get_hryak = None


# ---------------------------------------------------------------- база

def init_tables():
    _db._ensure('chat_barn', '''CREATE TABLE IF NOT EXISTS chat_barn (
        chat_id BIGINT PRIMARY KEY, level INTEGER NOT NULL DEFAULT 0, coins BIGINT NOT NULL DEFAULT 0,
        updated_at BIGINT)''')
    _db._ensure('barn_gifts', '''CREATE TABLE IF NOT EXISTS barn_gifts (
        chat_id BIGINT NOT NULL, user_id BIGINT NOT NULL, name TEXT, total BIGINT NOT NULL,
        PRIMARY KEY (chat_id, user_id))''')


def state(chat_id):
    """(рівень, монет уже зібрано на наступний)."""
    if int(chat_id) >= 0:
        return 0, 0
    init_tables()
    row = _db._q('SELECT level, coins FROM chat_barn WHERE chat_id = %s', (chat_id,), fetch='one')
    return (int(row[0]), int(row[1])) if row else (0, 0)


def level(chat_id):
    return state(chat_id)[0]


def donors(chat_id, limit=5):
    rows = _db._q('SELECT name, total FROM barn_gifts WHERE chat_id = %s ORDER BY total DESC, user_id LIMIT %s',
                  (chat_id, limit), fetch='all') or []
    return [(r[0], int(r[1])) for r in rows]


def _put(chat_id, user_id, name, amount):
    """Кладе монети в хлів. Повертає (старий рівень, новий рівень, лишок понад останній рівень) або None."""
    conn = _db.get_connection()
    if not conn:
        return None
    cursor = conn.cursor()
    try:
        now = int(time.time())
        cursor.execute('INSERT INTO chat_barn (chat_id, updated_at) VALUES (%s, %s) ON CONFLICT DO NOTHING', (chat_id, now))
        cursor.execute('SELECT level, coins FROM chat_barn WHERE chat_id = %s FOR UPDATE', (chat_id,))
        old, coins = (int(x) for x in cursor.fetchone())
        lvl, coins = old, coins + int(amount)
        while lvl < MAX_LEVEL and coins >= LEVELS[lvl][1]:
            coins -= LEVELS[lvl][1]
            lvl += 1
        extra = coins if lvl == MAX_LEVEL else 0
        coins -= extra
        cursor.execute('UPDATE chat_barn SET level = %s, coins = %s, updated_at = %s WHERE chat_id = %s',
                       (lvl, coins, now, chat_id))
        cursor.execute('''INSERT INTO barn_gifts (chat_id, user_id, name, total) VALUES (%s, %s, %s, %s)
                          ON CONFLICT (chat_id, user_id) DO UPDATE SET name = EXCLUDED.name,
                              total = barn_gifts.total + EXCLUDED.total''',
                       (chat_id, user_id, name, int(amount) - extra))
        conn.commit()
        return old, lvl, extra
    except Exception as e:
        logger.error(f"❌ Хлів, внесок: {e}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()


def barn_donate(chat_id, user_id, name, amount):
    """Повертає (вдалося, що сказати гравцю, новий рівень або None)."""
    if level(chat_id) >= MAX_LEVEL:
        return False, "🏚 Хлів уже добудовано. Лиши монети собі.", None
    if _db.spend_coins(user_id, chat_id, amount) is None:
        have = (_db.get_user_currency(user_id, chat_id) or {}).get('coins') or 0
        return False, f"💸 Не вистачає монет: треба {amount}, а в тебе {have}.", None
    res = _put(chat_id, user_id, name, amount)
    if res is None:
        barn_refund(user_id, chat_id, amount)
        return False, "❌ Монети не дійшли до хліва, я їх повернув. Спробуй ще раз.", None
    old, new, extra = res
    if extra:
        barn_refund(user_id, chat_id, extra)
    note = f"🧱 У хлів пішло {amount - extra} монет."
    if extra:
        note += f" Зайві {extra} повернув."
    return True, note, new if new > old else None


def barn_refund(user_id, chat_id, amount):
    _db.add_coins(user_id, chat_id, amount, apply_skin_bonus=False)


# ---------------------------------------------------------------- користь

def porridge_kg(lvl):
    return next((kg for need, kg in PORRIDGE if lvl >= need), 0)


def trip_seconds(chat_id, seconds):
    return int(seconds * 0.9) if level(chat_id) >= 2 else int(seconds)


def trip_loss(chat_id, kg):
    return max(1, kg // 2) if level(chat_id) >= 4 and kg else kg


def raid_percent(chat_id):
    return 120 if level(chat_id) >= 5 else 100


def trips_per_day(chat_id, base):
    return base + 1 if level(chat_id) >= 7 else base


def duel_percent(chat_id):
    return 150 if level(chat_id) >= 8 else 100


def porridge_ready(user_id, chat_id):
    return level(chat_id) >= 1 and not farm.used_daily(user_id, chat_id, 'porridge')


def eat(user_id, chat_id):
    """(вдалося, текст спливного вікна)."""
    lvl = level(chat_id)
    kg = porridge_kg(lvl)
    if not kg:
        return False, "🥣 Корита ще нема. Скиньтеся на перший рівень хліва, і каша буде щодня."
    if not _get_hryak(user_id, chat_id):
        return False, "❌ Спершу заведи хряка: /grow"
    if not farm.take_daily(user_id, chat_id, 'porridge', 1):
        return False, "🥣 Твій хряк сьогодні вже вилизав миску. Нова каша після опівночі."
    res = _db.add_hryak_weight(f"{chat_id}_{user_id}", kg)
    if not res:
        farm.give_back_daily(user_id, chat_id, 'porridge')
        return False, "❌ Каша пригоріла. Спробуй ще раз."
    text = f"🥣 Хряк зжер кашу: +{kg} кг, тепер {res[1]} кг."
    if lvl >= MAX_LEVEL:
        _db.add_to_inventory(user_id, chat_id, 'vitamins', 1)
        text += " І вітаміни на додачу."
    return True, text


# ---------------------------------------------------------------- що бачить чат

def _perks(lvl):
    """Що вже працює (без старих версій каші)."""
    lines = []
    if lvl:
        lines.append(f"🥣 каша раз на день, +{porridge_kg(lvl)} кг" + (" і 🍎 вітаміни" if lvl >= MAX_LEVEL else ""))
    for n in range(lvl):
        text = LEVELS[n][2]
        if not text.startswith("🥣"):
            lines.append(text)
    return lines


def view(chat_id):
    lvl, coins = state(chat_id)
    if lvl:
        text = f"🏚 <b>Хлів чату, рівень {lvl}: {LEVELS[lvl - 1][0]}</b>\n\n" + "\n".join(_perks(lvl))
    else:
        text = ("🏚 <b>Хлів чату</b>\n\nПоки що це дві дошки й калюжа. Скидайтеся монетами, "
                "і з кожним рівнем усім хрякам чату житиметься ситніше.")
    if lvl < MAX_LEVEL:
        name, price, perk = LEVELS[lvl]
        done = min(10, coins * 10 // price)
        text += (f"\n\nДалі «{name}»: {perk}\n{'🟩' * done}{'⬜' * (10 - done)} {coins}/{price} монет")
    else:
        text += "\n\nБудувати більше нічого. Живіть і товстійте."
    top = donors(chat_id)
    if top:
        text += "\n\n💰 Хто скільки вклав:\n" + "\n".join(f"{safe(n)}: {total}" for n, total in top)
    rows = []
    if lvl:
        rows.append([("🥣 Похавати кашу", "barn:eat")])
    if lvl < MAX_LEVEL:
        rows.append([(f"💰 +{n}", f"barn:give:{n}") for n in GIVE])
        text += "\n\nСвоя сума: /barn 300"
    return text, kb(*rows)


def _announce(chat_id, user_id, name, lvl):
    title, _price, perk = LEVELS[lvl - 1]
    _bot.send_message(chat_id, f"🏚 <b>Хлів виріс! Рівень {lvl}: {title}</b>\n\nТепер у всіх {perk}.\n"
                               f"Останню дошку прибив {farm.mention(user_id, name)}.\n\nГлянути: /barn", parse_mode="HTML")


def setup(bot, get_hryak):
    global _bot, _get_hryak
    _bot, _get_hryak = bot, get_hryak

    @bot.message_handler(commands=['barn'])
    def barn_cmd(message):
        chat_id = message.chat.id
        if chat_id >= 0:
            bot.reply_to(message, "🏚 Хлів будують гуртом, тож він є лише в групах. Напиши /barn там.")
            return
        args = (message.text or '').split()[1:]
        if args:
            amount = int(args[0]) if args[0].isdigit() else 0
            if not 1 <= amount <= GIVE_MAX:
                bot.reply_to(message, "❌ Не зрозумів, скільки монет. Напиши так: /barn 300")
                return
            name = farm.user_name(message.from_user)
            ok, note, new_level = barn_donate(chat_id, message.from_user.id, name, amount)
            bot.reply_to(message, note)
            if new_level:
                _announce(chat_id, message.from_user.id, name, new_level)
            if not ok:
                return
        text, markup = view(chat_id)
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=markup)

    @bot.callback_query_handler(func=lambda call: (call.data or '').startswith('barn:'))
    def barn_button(call):
        chat_id, user = call.message.chat.id, call.from_user
        parts = call.data.split(':')
        if chat_id >= 0:
            bot.answer_callback_query(call.id, "🏚 Хлів є лише в групах.")
            return
        if parts[1] == 'eat':
            ok, note = eat(user.id, chat_id)
            bot.answer_callback_query(call.id, note, show_alert=True)
            return
        if parts[1] == 'show':
            bot.answer_callback_query(call.id)
            text, markup = view(chat_id)
            bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=markup)
            return
        amount = int(parts[2])
        if amount not in GIVE:
            bot.answer_callback_query(call.id)
            return
        ok, note, new_level = barn_donate(chat_id, user.id, farm.user_name(user), amount)
        bot.answer_callback_query(call.id, note, show_alert=not ok)
        if ok:
            text, markup = view(chat_id)
            bot.edit_message_text(text, chat_id, call.message.message_id, parse_mode="HTML", reply_markup=markup)
        if new_level:
            _announce(chat_id, user.id, farm.user_name(user), new_level)
