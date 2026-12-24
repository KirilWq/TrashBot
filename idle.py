"""
⏰ /now: що хряк може робити просто зараз, і скільки чекати решту.

Те саме, лише коротко і тільки готове, стоїть під «Ще рано» в /feed (hint).
"""
import time

import barn
import db as _db
import duels
import farm
import kids
import trips
from farm import kb, pig_name

BOSS_COOLDOWN = 7200

_get_hryak = None
_feed_cooldown = None


def setup(bot, get_hryak, feed_cooldown):
    """feed_cooldown(hryak) -> секунди між годуваннями."""
    global _get_hryak, _feed_cooldown
    _get_hryak, _feed_cooldown = get_hryak, feed_cooldown

    @bot.message_handler(commands=['now'])
    def now_cmd(message):
        me, chat_id = message.from_user.id, message.chat.id
        hryak = get_hryak(me, chat_id)
        if not hryak:
            bot.reply_to(message, "❌ Спершу заведи хряка: /grow")
            return
        text, markup = view(me, chat_id, hryak)
        bot.reply_to(message, text, parse_mode="HTML", reply_markup=markup)


def _boss_left(user_id):
    return farm.cooldown_left(user_id, 0, 'boss', BOSS_COOLDOWN)


def _daily_left(user_id, chat_id):
    row = _db.get_daily_bonus(user_id, chat_id) or {}
    return max(0, 86400 - (int(time.time()) - int(row.get('last_claim') or 0)))


def things(user_id, chat_id, hryak):
    """[(що, готово, рядок, кнопка або None)] у порядку важливості."""
    out = []

    def add(ready, yes, wait, button=None):
        out.append((ready, yes if ready else wait, button))

    left = max(0, _feed_cooldown(hryak) - (int(time.time()) - int(hryak.get('last_feed') or 0)))
    add(not left, "🍽️ Хряк голодний: /feed", f"🍽️ Годувати через {farm.left_text(left)}", ("🍽️ Нагодувати", 'nb:feed'))
    left = _daily_left(user_id, chat_id)
    add(not left, "🎁 Лежить денний бонус: /daily", f"🎁 Денний бонус через {farm.left_text(left)}")
    if barn.level(chat_id):
        add(barn.porridge_ready(user_id, chat_id), "🥣 У кориті каша: /barn", "🥣 Каша з'їдена, нова після опівночі",
            ("🥣 Каша", 'barn:eat'))
    left = _boss_left(user_id)
    add(not left, "🐲 Бос чекає на прочухана: /boss", f"🐲 На боса через {farm.left_text(left)}", ("⚔️ Вдарити боса", 'boss_attack'))
    t = trips.load(user_id, chat_id)
    if t and t['status'] == 'out':
        add(False, "", f"🚶 Хряк у мандрах, повернеться через {farm.left_text(t['ends_at'] - time.time())}")
    elif t and t['status'] == 'choice':
        add(True, "🎒 Хряк вернувся й чекає твого рішення: /trip", "", ("🎒 Вирішити", f'tr:menu:{user_id}'))
    else:
        n = trips.trips_left(user_id, chat_id)
        add(n > 0, f"🚶 Можна в мандри, лишилось походів: {n}. /trip", "🚶 Мандри на сьогодні все",
            ("🚶 У мандри", f'tr:menu:{user_id}'))
    if kids.kids_of(user_id, chat_id):
        left = farm.cooldown_left(user_id, chat_id, 'kidraid', kids.RAID_COOLDOWN)
        add(not left, "👶 Малі готові в рейд: /children", f"👶 Малих у рейд через {farm.left_text(left)}",
            ("👶 Малих у рейд", f'kid:raid:{user_id}:coins'))
    if chat_id < 0:
        left = farm.cooldown_left(user_id, chat_id, 'duel', duels.COOLDOWN)
        add(not left, "🥊 Можна битися: /duel", f"🥊 Дуель через {farm.left_text(left)}", ("🥊 Дуель", 'duel_start'))
    return out


def _buttons(items, limit):
    btns = [b for ready, _line, b in items if ready and b][:limit]
    return [btns[i:i + 2] for i in range(0, len(btns), 2)]


def view(user_id, chat_id, hryak):
    items = things(user_id, chat_id, hryak)
    ready = [line for ok, line, _b in items if ok]
    wait = [line for ok, line, _b in items if not ok]
    text = f"🐷 <b>{pig_name(hryak)}, {hryak['weight']} кг</b>\n\n"
    text += "\n".join(ready) if ready else "Усе зроблено. Хряк лежить і товстіє."
    if wait:
        text += "\n\nПотім:\n" + "\n".join(wait)
    return text, kb(*_buttons(items, 6))


def hint(user_id, chat_id, markup):
    """Під «Ще рано» в /feed: (рядок, кнопки до markup). Порожньо, якщо нема чого робити."""
    hryak = _get_hryak(user_id, chat_id)
    if not hryak:
        return '', markup
    items = [i for i in things(user_id, chat_id, hryak)[1:] if i[0]]
    rows = _buttons(items, 4)
    if not rows:
        return '', markup
    extra = kb(*rows)
    if markup is not None:
        for row in markup.keyboard:
            extra.keyboard.append(row)
    return "\n\nПоки хряк перетравлює, є чим зайнятись:", extra
