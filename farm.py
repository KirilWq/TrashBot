"""
🧰 Спільне для хліва, мандрів, малих і дуелей (п'яте велике оновлення).

- Денні лічильники (take_daily): скільки разів сьогодні гравець уже зробив те чи інше.
- Лічильник команд і кнопок (command_usage): лише назва і кількість за день, без імен.
- Один фоновий потік (start), який раз на TICK секунд питає модулі, чи не час щось зробити:
  хряк вернувся з мандрів, народились малі, скінчився час на удар у дуелі.
  Стан цих справ у базі, тож перезапуск на Render нічого не губить.
"""
import logging
import re
import threading
import time
from html import escape

from telebot import types

import db as _db
import i18n
from i18n import no_translate

logger = logging.getLogger(__name__)

TICK = 15
JOBS = []            # функції без аргументів, кожна сама ловить те, чий час настав


# ---------------------------------------------------------------- база

def init_tables():
    _db._ensure('daily_counts', '''CREATE TABLE IF NOT EXISTS daily_counts (
        user_id BIGINT NOT NULL, chat_id BIGINT NOT NULL, kind TEXT NOT NULL, day TEXT NOT NULL,
        n INTEGER NOT NULL, PRIMARY KEY (user_id, chat_id, kind))''')
    _db._ensure('command_usage', '''CREATE TABLE IF NOT EXISTS command_usage (
        day TEXT NOT NULL, name TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY (day, name))''')


def take_daily(user_id, chat_id, kind, limit):
    """Займає одну спробу на сьогодні. True, якщо ліміт ще не вичерпано."""
    init_tables()
    day = _db._kyiv_day()
    row = _db._q('''INSERT INTO daily_counts (user_id, chat_id, kind, day, n) VALUES (%s, %s, %s, %s, 1)
                    ON CONFLICT (user_id, chat_id, kind) DO UPDATE SET
                        n = CASE WHEN daily_counts.day = EXCLUDED.day THEN daily_counts.n + 1 ELSE 1 END,
                        day = EXCLUDED.day
                    WHERE daily_counts.day <> EXCLUDED.day OR daily_counts.n < %s
                    RETURNING n''', (user_id, chat_id, kind, day, int(limit)), fetch='one')
    return bool(row)


def give_back_daily(user_id, chat_id, kind):
    """Повертає спробу, якщо дія не відбулась."""
    _db._q('UPDATE daily_counts SET n = GREATEST(0, n - 1) WHERE user_id = %s AND chat_id = %s AND kind = %s AND day = %s',
           (user_id, chat_id, kind, _db._kyiv_day()))


def used_daily(user_id, chat_id, kind):
    init_tables()
    row = _db._q('SELECT n FROM daily_counts WHERE user_id = %s AND chat_id = %s AND kind = %s AND day = %s',
                 (user_id, chat_id, kind, _db._kyiv_day()), fetch='one')
    return int(row[0]) if row else 0


def cooldown_left(user_id, chat_id, kind, seconds):
    """Скільки секунд лишилось до кінця кулдауну (0, якщо вже можна)."""
    return max(0, int(seconds) - (int(time.time()) - _db.get_cooldown_time(user_id, chat_id, kind)))


# ---------------------------------------------------------------- тексти й кнопки (усе в HTML)

def safe(text):
    """Ім'я чи нік: без розмітки і без перекладу."""
    return no_translate(escape(str(text or '')))


def mention(user_id, name):
    return f'<a href="tg://user?id={int(user_id)}">{safe(name or "Гравець")}</a>'


def user_name(user):
    return f"@{user.username}" if user.username else (user.first_name or str(user.id))[:40]


def pig_name(hryak):
    return safe((hryak or {}).get('name') or 'Хряк')


def kb(*rows):
    """kb([("текст", "дані"), ...], [...]): кожен список це рядок кнопок."""
    markup = types.InlineKeyboardMarkup()
    for row in rows:
        if row:
            markup.row(*[types.InlineKeyboardButton(text, callback_data=data) for text, data in row])
    return markup


def left_text(seconds):
    from feed_reminders import time_left_text
    return time_left_text(seconds)


def kg_word(n):
    return f"{n:+d} кг"


def in_lang(user_id, fn, *args):
    """Викликає fn мовою гравця (для повідомлень із фонового потоку)."""
    prev = getattr(i18n._ctx, 'lang', None)
    i18n._ctx.lang = i18n.get_lang(user_id)
    try:
        return fn(*args)
    finally:
        i18n._ctx.lang = prev


# ---------------------------------------------------------------- лічильник команд

_COMMAND = re.compile(r'^/([^\s@]+)')


_usage = {}
_usage_lock = threading.Lock()


def _count(name):
    """Рахуємо в пам'яті, у базу пише flush_usage раз на TICK секунд: кнопки не чекають на запит."""
    with _usage_lock:
        key = (_db._kyiv_day(), name[:40])
        _usage[key] = _usage.get(key, 0) + 1


def flush_usage():
    with _usage_lock:
        batch = dict(_usage)
        _usage.clear()
    if batch:
        init_tables()
    for (day, name), n in batch.items():
        _db._q('''INSERT INTO command_usage (day, name, n) VALUES (%s, %s, %s)
                  ON CONFLICT (day, name) DO UPDATE SET n = command_usage.n + EXCLUDED.n''', (day, name, n))


def install_counter(bot):
    """Рахує лише відомі боту команди й кнопки. Хто натиснув, не записуємо."""
    known = {c for h in bot.message_handlers for c in (h['filters'].get('commands') or [])}

    def on_messages(messages):
        for m in messages:
            hit = _COMMAND.match(getattr(m, 'text', None) or '')
            if hit and hit.group(1).lower() in known:
                _count('/' + hit.group(1).lower())
    bot.set_update_listener(on_messages)

    process = bot.process_new_callback_query

    def process_new_callback_query(calls):
        process(calls)
        for c in calls:
            name = re.split(r'[:_]?-?\d', getattr(c, 'data', None) or '')[0]
            if name:
                _count('кнопка ' + name)
    bot.process_new_callback_query = process_new_callback_query


def usage_report(days=7, limit=40):
    init_tables()
    flush_usage()
    rows = _db._q('''SELECT name, SUM(n) FROM command_usage WHERE day >= %s GROUP BY name
                     ORDER BY SUM(n) DESC, name LIMIT %s''', (_db._kyiv_day(days - 1), limit), fetch='all') or []
    return [(r[0], int(r[1])) for r in rows]


# ---------------------------------------------------------------- фоновий потік

def run_jobs():
    for job in list(JOBS):
        try:
            job()
        except Exception as e:
            logger.error(f"❌ {getattr(job, '__module__', '')}.{getattr(job, '__name__', job)}: {e}", exc_info=True)


def start():
    def loop():
        time.sleep(5)
        while True:
            run_jobs()
            time.sleep(TICK)
    threading.Thread(target=loop, daemon=True, name='farm').start()
    logger.info(f"🧰 Фоновий потік хліва запущено: {len(JOBS)} справи")
