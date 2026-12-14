"""
🔔 Нагадування про годування хряка.

Коли /feed відповідає «Ще рано!», під відповіддю є кнопка «🔔 Нагадати».
Гравець натискає її, і коли 12 годин мине, бот пише в той самий чат,
що хряка вже можна годувати. Одне нагадування на гравця в чаті.
"""
import html
import logging
import threading
import time

logger = logging.getLogger(__name__)

FEED_COOLDOWN = 43200  # 12 годин, як у feed_hryak
CALLBACK_DATA = 'feedremind'
BUTTON_TEXT = '🔔 Нагадати, коли можна годувати'


def _keep(text):
    """Імена не перекладаємо."""
    try:
        import i18n
        return i18n.no_translate(text)
    except Exception:
        return text


def _db(query, params=(), fetch=False):
    from db import get_connection
    conn = get_connection()
    if not conn:
        return None
    try:
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall() if fetch else cur.rowcount
        conn.commit()
        return rows
    except Exception as e:
        logger.error(f"❌ feed_reminders запит: {e}")
        return None
    finally:
        conn.close()


def init_tables():
    _db('''
        CREATE TABLE IF NOT EXISTS feed_reminders (
            chat_id BIGINT NOT NULL,
            user_id BIGINT NOT NULL,
            remind_at BIGINT NOT NULL,
            name TEXT,
            created_at BIGINT,
            PRIMARY KEY (chat_id, user_id)
        )
    ''')
    logger.info("✅ Таблиця feed_reminders готова")


def markup():
    from telebot import types
    m = types.InlineKeyboardMarkup()
    m.add(types.InlineKeyboardButton(BUTTON_TEXT, callback_data=CALLBACK_DATA))
    return m


def time_left_text(seconds):
    """'5 год 12 хв' або '12 хв' (не '0 год', коли лишилось менше години)."""
    seconds = max(0, int(seconds))
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    if hours and minutes:
        return f"{hours} год {minutes} хв"
    if hours:
        return f"{hours} год"
    return f"{max(1, minutes)} хв"


def set_reminder(chat_id, user_id, remind_at, name):
    return _db('''
        INSERT INTO feed_reminders (chat_id, user_id, remind_at, name, created_at)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (chat_id, user_id) DO UPDATE SET remind_at = EXCLUDED.remind_at,
            name = EXCLUDED.name, created_at = EXCLUDED.created_at
    ''', (chat_id, user_id, int(remind_at), name, int(time.time())))


def _take_due(now):
    """Забирає нагадування, час яких настав (видаляє їх, щоб не надіслати двічі)."""
    return _db('''
        DELETE FROM feed_reminders WHERE remind_at <= %s
        RETURNING chat_id, user_id, name
    ''', (int(now),), fetch=True) or []


def _loop(bot, get_hryak, set_lang, cooldown=None):
    while True:
        try:
            for chat_id, user_id, name in _take_due(time.time()):
                try:
                    hryak = get_hryak(user_id, chat_id)
                    if not hryak:
                        continue
                    cd = FEED_COOLDOWN
                    if cooldown:
                        try:
                            cd = cooldown(hryak)
                        except Exception:
                            cd = FEED_COOLDOWN
                    if hryak['last_feed'] and time.time() - hryak['last_feed'] < cd - 60:
                        continue  # вже нагодував раніше, нагадувати нема про що
                    set_lang(user_id)
                    who = f'<a href="tg://user?id={int(user_id)}">{_keep(html.escape(name or "Гравець"))}</a>'
                    pig = _keep(html.escape(str(hryak.get('name') or '')))
                    bot.send_message(
                        chat_id,
                        f"🔔 {who}, твого хряка вже можна годувати! Пиши /feed\n\n🐷 {pig}",
                        parse_mode='HTML',
                    )
                    logger.info(f"🔔 Нагадування про годування: {chat_id}_{user_id}")
                except Exception as e:
                    logger.warning(f"⚠️ Не вдалося нагадати {chat_id}_{user_id}: {str(e)[:150]}")
        except Exception as e:
            logger.error(f"❌ Нагадування про годування: {e}")
        time.sleep(30)


def start(bot, get_hryak, set_lang, cooldown=None):
    """cooldown(hryak) -> секунди між годуваннями (з урахуванням прокачки «Годівниця»)."""
    init_tables()
    threading.Thread(target=_loop, args=(bot, get_hryak, set_lang, cooldown), daemon=True,
                     name='feed-reminders').start()
    logger.info("🔔 Нагадування про годування запущено")
