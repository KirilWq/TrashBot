"""
🐽 Спільне для всього, що бот пише в групу сам: обіцянки, хроніка, встрявання в розмову.

- Разом не більше PER_DAY повідомлень на добу в одному чаті, з перервою GAP, лише вдень за Києвом.
  Лічильник у таблиці talk_days, тож перезапуск і дві копії бота під час деплою його не збивають.
- Увечері 31 грудня й зранку 1 січня мовчимо: чат зайнятий новорічною ніччю (newyear_night.py).
- Вимикачі лежать у /settings. Поки адмін не чіпав нового вимикача, він повторює «Повідомлення бота в чат».
"""
import logging
import threading
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

import db as _db
import i18n
import update_posts

logger = logging.getLogger(__name__)

PER_DAY = 4
GAP = 3600
HOURS = (10, 22)         # з 10:00 до 21:59
TICK = 60

OPT_IN = ('butt', 'ctx') # вимкнено, доки адмін сам не ввімкне


def _zone():
    from zoneinfo import ZoneInfo
    for name in ('Europe/Kyiv', 'Europe/Kiev'):   # на різних серверах є то нова назва, то стара
        try:
            return ZoneInfo(name)
        except Exception:
            continue
    return timezone(timedelta(hours=2))


KYIV = _zone()


def kyiv(ts=None):
    return datetime.fromtimestamp(time.time() if ts is None else ts, KYIV)


def newyear_night(d):
    return (d.month, d.day) == (12, 31) and d.hour >= 17 or (d.month, d.day) == (1, 1) and d.hour < 14


def awake(ts):
    d = kyiv(ts)
    return HOURS[0] <= d.hour < HOURS[1] and not newyear_night(d)


def enabled(chat_id, key):
    if key in OPT_IN:
        return _db.chat_setting(chat_id, key, default=False)
    if key in ('promises', 'chronicle'):
        return _db.chat_setting(chat_id, key, default=_db.chat_setting(chat_id, 'autoposts'))
    return _db.chat_setting(chat_id, key)


def init_tables():
    _db._ensure('talk_days', '''CREATE TABLE IF NOT EXISTS talk_days (
        chat_id BIGINT PRIMARY KEY, day TEXT NOT NULL, n INTEGER NOT NULL, last_at BIGINT NOT NULL)''')


def take_slot(chat_id, now, limit=PER_DAY):
    """True, якщо бот може зараз написати в чат сам. Місце одразу зайняте."""
    init_tables()
    now, day = int(now), kyiv(now).strftime('%Y-%m-%d')
    row = _db._q('''INSERT INTO talk_days (chat_id, day, n, last_at) VALUES (%s, %s, 1, %s)
                    ON CONFLICT (chat_id) DO UPDATE SET last_at = EXCLUDED.last_at, day = EXCLUDED.day,
                        n = CASE WHEN talk_days.day = EXCLUDED.day THEN talk_days.n + 1 ELSE 1 END
                    WHERE talk_days.last_at <= %s AND (talk_days.day <> EXCLUDED.day OR talk_days.n < %s)
                    RETURNING n''', (chat_id, day, now, now - GAP, limit), fetch='one')
    return bool(row)


def chat_lang(chat_id):
    """Мова, яку вибрала більшість гравців чату."""
    rows = _db._q('''SELECT DISTINCT h.user_id, l.language FROM hryaky h
                     LEFT JOIN user_languages l ON l.user_id = h.user_id WHERE h.chat_id = %s''', (chat_id,), fetch='all') or []
    votes = Counter(r[1] if r[1] in i18n.LANGS else i18n.DEFAULT_LANG for r in rows)
    return max(votes, key=lambda k: (votes[k], k == i18n.DEFAULT_LANG)) if votes else i18n.DEFAULT_LANG


def send_failed(chat_id, e):
    """True, якщо повторювати нема сенсу: бота вигнали або повідомлення вже нема."""
    if update_posts._is_gone(e):
        update_posts.record_chat(chat_id, False)
        return True
    return getattr(e, 'error_code', None) in (400, 403)


def start(jobs):
    """jobs: функції (now), які раз на хвилину дивляться, чи є що написати."""
    def loop():
        while True:
            for job in jobs:
                try:
                    job(time.time())
                except Exception as e:
                    logger.error(f"❌ {job.__module__}: {e}", exc_info=True)
            time.sleep(TICK)

    threading.Thread(target=loop, daemon=True, name='chat-talk').start()
    logger.info("🐽 Бот сам пише в чати: запущено")
