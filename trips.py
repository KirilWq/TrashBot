"""
🚶 /trip: мандри хряка.

Гравець обирає маршрут, хряк іде на годину, три або вісім, а потім вертається з історією.
Під історією дві кнопки: забрати своє чи ризикнути. Поки хряк у мандрах, його можна годувати,
він ходить і на боса, і на дуелі: мандри нічого не блокують.

- Один похід за раз, TRIPS_PER_DAY на день (рахуємо за днем виходу, за Києвом).
- Увесь стан у таблиці trips, один рядок на хряка. Повернення ловить tick() з фонового потоку farm.py,
  рядок займається одним UPDATE, тож дві копії бота не напишуть двічі.
- Не обрав за AUTO_AFTER, забирає своє сам, без нового повідомлення.
- Монети ростуть із рівнем гравця так само, як у /bomb і /rat (до ×3).
- Хряк не губить більше ніж 10% ваги за раз.
Історії лежать у trip_scenes.py, одразу трьома мовами.
"""
import logging
import random
import time

import barn
import db as _db
import farm
import i18n
from farm import kb
from i18n import no_translate
from party_games import coins_at_level
from trip_scenes import SCENES

logger = logging.getLogger(__name__)

TRIPS_PER_DAY = 3
AUTO_AFTER = 12 * 3600
WIN_CHANCE = 0.55
MAX_LOSS_SHARE = 0.10

# safe і win: (монети, кг), lose: скільки кг губить; item: (предмет, шанс при вдалому ризику)
ROUTES = {
    'garden': {'title': "🌽 Сусідський город", 'hours': 1, 'safe': (10, 3), 'win': (25, 8), 'lose': 5, 'item': None},
    'forest': {'title': "🌲 Ліс", 'hours': 3, 'safe': (25, 6), 'win': (65, 15), 'lose': 12, 'item': ('vitamins', 0.35)},
    'city': {'title': "🏙 Місто", 'hours': 8, 'safe': (50, 10), 'win': (130, 25), 'lose': 20, 'item': ('energy', 0.35)},
}
ITEM_NAMES = {'vitamins': "🍎 вітаміни", 'energy': "⚡ енергетик"}

_bot = None
_get_hryak = None
_COLS = 'id, chat_id, user_id, name, route, scene, ends_at, status, msg_id, topic'


# ---------------------------------------------------------------- база

def init_tables():
    _db._ensure('trips', '''CREATE TABLE IF NOT EXISTS trips (
        id BIGSERIAL, chat_id BIGINT NOT NULL, user_id BIGINT NOT NULL, name TEXT, route TEXT NOT NULL,
        scene INTEGER NOT NULL, ends_at BIGINT NOT NULL, status TEXT NOT NULL, msg_id BIGINT, topic BIGINT,
        PRIMARY KEY (chat_id, user_id))''')


def _trip(row):
    if not row:
        return None
    t = dict(zip([c.strip() for c in _COLS.split(',')], row))
    for k in ('id', 'chat_id', 'user_id', 'scene', 'ends_at'):
        t[k] = int(t[k])
    return t


def load(user_id, chat_id):
    init_tables()
    return _trip(_db._q(f'SELECT {_COLS} FROM trips WHERE chat_id = %s AND user_id = %s', (chat_id, user_id), fetch='one'))


def limit(chat_id):
    return barn.trips_per_day(chat_id, TRIPS_PER_DAY)


def trips_left(user_id, chat_id):
    return max(0, limit(chat_id) - farm.used_daily(user_id, chat_id, 'trip'))


def ready(user_id, chat_id):
    """Чи можна вирушати просто зараз."""
    t = load(user_id, chat_id)
    return (not t or t['status'] == 'done') and trips_left(user_id, chat_id) > 0


def seconds_of(chat_id, route):
    return barn.trip_seconds(chat_id, ROUTES[route]['hours'] * 3600)


def go(user, chat_id, route, topic=None):
    """Відправляє хряка. Повертає (вдалося, текст)."""
    user_id = user.id
    hryak = _get_hryak(user_id, chat_id)
    if not hryak:
        return False, "❌ Спершу заведи хряка: /grow"
    old = load(user_id, chat_id)
    if old and old['status'] == 'out':
        return False, f"🚶 Хряк уже десь лазить. Повернеться через {farm.left_text(old['ends_at'] - time.time())}."
    if old and old['status'] == 'choice':
        return False, "🎒 Хряк уже вернувся й чекає, що ти вирішиш. Напиши /trip"
    if not farm.take_daily(user_id, chat_id, 'trip', limit(chat_id)):
        return False, "🦶 Хряк набігався, ноги гудуть. Знов у мандри після опівночі."
    seen = old['scene'] if old and old['route'] == route else None
    scene = random.choice([i for i in range(len(SCENES[route])) if i != seen])
    ends = int(time.time()) + seconds_of(chat_id, route)
    row = _db._q('''INSERT INTO trips (chat_id, user_id, name, route, scene, ends_at, status, topic)
                    VALUES (%s, %s, %s, %s, %s, %s, 'out', %s)
                    ON CONFLICT (chat_id, user_id) DO UPDATE SET id = EXCLUDED.id, name = EXCLUDED.name,
                        route = EXCLUDED.route, scene = EXCLUDED.scene, ends_at = EXCLUDED.ends_at,
                        status = 'out', msg_id = NULL, topic = EXCLUDED.topic
                    WHERE trips.status = 'done' RETURNING id''',
                 (chat_id, user_id, farm.user_name(user), route, scene, ends, topic), fetch='one')
    if not row:
        farm.give_back_daily(user_id, chat_id, 'trip')
        return False, "🚶 Хряк уже десь лазить."
    left = trips_left(user_id, chat_id)
    return True, (f"🚶 {farm.pig_name(hryak)} почимчикував. Маршрут: {ROUTES[route]['title']}.\n\n"
                  f"Повернеться через {farm.left_text(ends - time.time())}, я напишу. "
                  f"Годувати й битися можна як завжди.\nПоходів на сьогодні лишилось: {left}")


# ---------------------------------------------------------------- повернення й вибір

def _scene(t):
    texts = SCENES[t['route']][t['scene'] % len(SCENES[t['route']])]
    return texts.get(i18n.current_lang(t['user_id'])) or texts['uk']


def _story(t):
    """(текст, кнопки) із вибором."""
    scene = _scene(t)
    route = ROUTES[t['route']]
    hryak = _get_hryak(t['user_id'], t['chat_id'])
    level = _level(t)
    sure, win = (coins_at_level(route[k][0], level) for k in ('safe', 'win'))
    text = (f"🎒 {farm.mention(t['user_id'], t['name'])}, {farm.pig_name(hryak)} вернувся. "
            f"Маршрут: {route['title']}.\n\n{no_translate(scene['story'])}\n\n"
            f"1️⃣ Напевно: {sure} монет і {route['safe'][1]} кг.\n"
            f"2️⃣ Ризик: {win} монет і {route['win'][1]} кг, або схудне.")
    return text, kb([("1️⃣ " + no_translate(scene['a']), f"tr:c:{t['id']}:a")],
                    [("2️⃣ " + no_translate(scene['b']), f"tr:c:{t['id']}:b")])


def _level(t):
    return (_db.get_user_currency(t['user_id'], t['chat_id']) or {}).get('level') or 1


def _arrive(t):
    text, markup = _story(t)
    kw = {'message_thread_id': t['topic']} if t.get('topic') else {}
    msg = _bot.send_message(t['chat_id'], text, parse_mode="HTML", reply_markup=markup, **kw)
    _db._q('UPDATE trips SET msg_id = %s WHERE id = %s', (getattr(msg, 'message_id', None), t['id']))
    logger.info(f"🎒 Хряк {t['chat_id']}_{t['user_id']} вернувся з мандрів: {t['route']} #{t['scene']}")


def _finish(trip_id, user_id=None):
    """Закриває похід один раз. Повертає рядок, якщо закрили саме ми."""
    who = 'AND user_id = %s' if user_id else ''
    args = (trip_id, user_id) if user_id else (trip_id,)
    return _trip(_db._q(f"UPDATE trips SET status = 'done' WHERE id = %s AND status = 'choice' {who} RETURNING {_COLS}",
                        args, fetch='one'))


def trip_reward(t, risky):
    """Видає здобич. Повертає (чи пощастило, рядок про здобич)."""
    route, uid, cid = ROUTES[t['route']], t['user_id'], t['chat_id']
    key = f"{cid}_{uid}"
    lucky = not risky or random.random() < WIN_CHANCE
    if not lucky:
        weight = int((_get_hryak(uid, cid) or {}).get('weight') or 1)
        loss = min(barn.trip_loss(cid, route['lose']), int(weight * MAX_LOSS_SHARE))
        res = _db.add_hryak_weight(key, -loss) if loss else None
        lost = res[0] - res[1] if res else 0
        return False, (f"📉 Схуд на {lost} кг" if lost else "🍀 Худнути нема куди, вага та сама")
    coins, kg = route['win'] if risky else route['safe']
    coins = _db.add_coins(uid, cid, coins_at_level(coins, _level(t)), apply_skin_bonus=False)
    _db.add_hryak_weight(key, kg)
    line = f"💰 +{coins} монет, ⚖️ +{kg} кг"
    if risky and route['item'] and random.random() < route['item'][1]:
        item = route['item'][0]
        _db.add_to_inventory(uid, cid, item, 1)
        line += f", {ITEM_NAMES[item]} ×1"
    return True, line


def _result(t, risky):
    lucky, loot = trip_reward(t, risky)
    scene = _scene(t)
    ending = scene['a_end'] if not risky else scene['win'] if lucky else scene['lose']
    hryak = _get_hryak(t['user_id'], t['chat_id'])
    text = (f"🎒 {farm.mention(t['user_id'], t['name'])}, {farm.pig_name(hryak)}. {ROUTES[t['route']]['title']}\n\n"
            f"{no_translate(scene['story'])}\n\n<b>{no_translate(scene['b'] if risky else scene['a'])}</b>. "
            f"{no_translate(ending)}\n\n{loot}")
    again = kb([("🚶 Ще похід", f"tr:menu:{t['user_id']}")]) if trips_left(t['user_id'], t['chat_id']) else None
    return text, again


def tick():
    """Фонова справа: хто вернувся і хто так нічого й не обрав."""
    init_tables()
    now = int(time.time())
    rows = _db._q(f"UPDATE trips SET status = 'choice' WHERE status = 'out' AND ends_at <= %s RETURNING {_COLS}",
                  (now,), fetch='all') or []
    for t in map(_trip, rows):
        try:
            farm.in_lang(t['user_id'], _arrive, t)
        except Exception as e:  # історія лишається в базі: її покаже /trip
            logger.warning(f"⚠️ Мандри: не вдалося написати в {t['chat_id']}: {str(e)[:150]}")
    rows = _db._q("SELECT id FROM trips WHERE status = 'choice' AND ends_at <= %s", (now - AUTO_AFTER,), fetch='all') or []
    for (trip_id,) in rows:
        t = _finish(trip_id)
        if t:
            farm.in_lang(t['user_id'], _auto, t)


def _auto(t):
    text, markup = _result(t, False)
    if t.get('msg_id'):
        try:
            _bot.edit_message_text(text + "\n\n😴 Ти мовчав пів дня, тож хряк вирішив сам.", t['chat_id'], t['msg_id'],
                                   parse_mode="HTML", reply_markup=markup)
        except Exception as e:
            logger.info(f"ℹ️ Мандри, автовибір: {str(e)[:120]}")


# ---------------------------------------------------------------- меню

def view(user_id, chat_id):
    """(текст, кнопки) для /trip."""
    t = load(user_id, chat_id)
    if t and t['status'] == 'out':
        return (f"🚶 Хряк у мандрах. Маршрут: {ROUTES[t['route']]['title']}.\n"
                f"Повернеться через {farm.left_text(t['ends_at'] - time.time())}."), None
    if t and t['status'] == 'choice':
        return _story(t)
    left = trips_left(user_id, chat_id)
    if not left:
        return "🦶 Хряк набігався, ноги гудуть. Знов у мандри після опівночі.", None
    level = (_db.get_user_currency(user_id, chat_id) or {}).get('level') or 1
    lines = []
    for key, r in ROUTES.items():
        lines.append(f"{r['title']}: {farm.left_text(seconds_of(chat_id, key))}, "
                     f"до {coins_at_level(r['win'][0], level)} монет і {r['win'][1]} кг")
    text = ("🚶 <b>Куди відправимо хряка?</b>\n\nПовернеться з історією, а ти вирішиш: забрати своє чи ризикнути.\n\n"
            + "\n".join(lines) + f"\n\nПоходів на сьогодні: {left}")
    return text, kb(*[[(r['title'], f"tr:go:{user_id}:{key}")] for key, r in ROUTES.items()])


def setup(bot, get_hryak, on_trip=None):
    """on_trip(user_id, chat_id) -> рядки про виконані квести."""
    global _bot, _get_hryak
    _bot, _get_hryak = bot, get_hryak
    farm.JOBS.append(tick)

    @bot.message_handler(commands=['trip'])
    def trip_cmd(message):
        user, chat_id = message.from_user, message.chat.id
        if not get_hryak(user.id, chat_id):
            bot.reply_to(message, "❌ Спершу заведи хряка: /grow")
            return
        text, markup = view(user.id, chat_id)
        bot.reply_to(message, text, parse_mode="HTML", reply_markup=markup)

    @bot.callback_query_handler(func=lambda call: (call.data or '').startswith('tr:'))
    def trip_button(call):
        parts, user, chat_id = call.data.split(':'), call.from_user, call.message.chat.id
        if parts[1] == 'c':
            _choose(call, int(parts[2]), parts[3] == 'b')
            return
        if parts[1] == 'menu':
            owner = int(parts[2]) if len(parts) > 2 else user.id
            if owner not in (0, user.id):
                bot.answer_callback_query(call.id, "🐽 Це чужий хряк. Свого відправляй через /trip", show_alert=True)
                return
            if not get_hryak(user.id, chat_id):
                bot.answer_callback_query(call.id, "❌ Спершу заведи хряка: /grow", show_alert=True)
                return
            bot.answer_callback_query(call.id)
            text, markup = view(user.id, chat_id)
            bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=markup)
            return
        if int(parts[2]) != user.id:
            bot.answer_callback_query(call.id, "🐽 Це чужий хряк. Свого відправляй через /trip", show_alert=True)
            return
        if parts[3] not in ROUTES:
            bot.answer_callback_query(call.id)
            return
        topic = call.message.message_thread_id if getattr(call.message, 'is_topic_message', None) else None
        ok, text = go(user, chat_id, parts[3], topic)
        if not ok:
            bot.answer_callback_query(call.id, text, show_alert=True)
            return
        bot.answer_callback_query(call.id)
        lines = on_trip(user.id, chat_id) if on_trip else []
        if lines:
            text += "\n\n" + "\n".join(lines)
        bot.edit_message_text(text, chat_id, call.message.message_id, parse_mode="HTML")

    def _choose(call, trip_id, risky):
        t = _finish(trip_id, call.from_user.id)
        if not t:
            row = _db._q('SELECT user_id, status FROM trips WHERE id = %s', (trip_id,), fetch='one')
            if row and int(row[0]) != call.from_user.id:
                bot.answer_callback_query(call.id, "🐽 Хай вирішує господар хряка.", show_alert=True)
            else:
                bot.answer_callback_query(call.id, "🎒 Цей похід уже закрито. Новий: /trip", show_alert=True)
            return
        bot.answer_callback_query(call.id)
        text, markup = _result(t, risky)
        bot.edit_message_text(text, t['chat_id'], call.message.message_id, parse_mode="HTML", reply_markup=markup)
