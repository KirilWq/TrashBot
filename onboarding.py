"""
🐣 Шлях новачка: вітання в групі, /start, перший хряк, перше годування, перший кулдаун.

Ідея: на кожному кроці під повідомленням є одна кнопка з наступним кроком, тож
новачку не треба знати жодної команди.

  вітання або /start → 🐷 Отримати хряка → 🍽️ Нагодувати хряка → 🔔 Нагадати

Тут лише тексти, кнопки й дрібні запити. Гра (хряки, годування) лишається в bot.py,
який передає свої функції в register().

- Вітання в групі шлеться один раз на додавання (greet_group): Telegram присилає
  і подію my_chat_member, і «/start@бот true» від кнопки «Додати в групу».
- Підвищення бота до адміна, розблокування в приваті й канали вітання не викликають.
- Мову групи беремо від того, хто додав бота: новачки без своєї мови отримують її.
"""
import logging
import re
import time

from telebot import types

import db as _db
import i18n
import referrals

logger = logging.getLogger(__name__)

GREET_GAP = 60          # с: друга подія про те саме додавання мовчить
TIP_FEEDS = 3           # стільки перших годувань гравець вважається новачком

GROW = 'startgrow'
FEED = 'nb:feed'
GUIDE = 'nb:guide'
LANG = 'nb:lang'

BTN_GROW = "🐷 Отримати хряка"
BTN_ME_TOO = "🐷 Хочу й собі"
BTN_FEED = "🍽️ Нагодувати хряка"
BTN_GUIDE = "🐣 З чого почати"
BTN_GROUP = "➕ Додати в групу"
BTN_ALL = "📜 Усі команди"

GROUP_TEXT = (
    "🐷 <b>Хрю! Я TrashBot, і тепер у цьому чаті свинарник.</b>\n\n"
    "Кожен тут вирощує свого хряка, а потім чат міряється, чий жирніший.\n\n"
    "1. Тисни кнопку нижче, вона одна на всіх.\n"
    "2. Годуй хряка раз на 12 годин.\n"
    "3. Викликай друзів на дуель: /duel\n\n"
    "Образливі приколи адмін може вимкнути в /settings"
)

PRIVATE_TEXT = (
    "🐷 <b>Хрю! Я TrashBot.</b>\n\n"
    "Тут вирощують хряків і міряються, чий жирніший.\n\n"
    "1. Отримай хряка й одразу погодуй.\n"
    "2. Повертайся раз на 12 годин, я нагадаю.\n"
    "3. Додай мене в чат із друзями, бо битися краще з кимось знайомим.\n\n"
    "Перший крок під цим повідомленням."
)

GUIDE_TEXT = (
    "🐣 <b>З чого почати</b>\n\n"
    "1. /grow дає тобі хряка.\n"
    "2. /feed годує його раз на 12 годин. Зазвичай він товстіє, але може й схуднути.\n"
    "3. /daily і /quests щодня приносять монети.\n"
    "4. У /shop ці монети витрачають.\n"
    "5. /duel кличе когось на бійку, а /hryaketop показує найважчих у чаті.\n"
    "6. /boss б'ють гуртом з усіх чатів.\n\n"
    "Хряк у кожному чаті окремий. Набридне годувати, глянь /roast і /today"
)

HUNGRY_LINE = "Він голодний. Тисни кнопку й погодуй."
ALONE_LINE = "Ти тут поки єдиний свинар. Хай ще хтось тисне «Хочу й собі», і буде кого бити."

FIRST_FEED_GROUP = (
    "🐣 Перше годування позаду. Наступне за 12 годин, тисни кнопку, і я нагадаю.\n\n"
    "А поки забери монети в /daily, назви хряка (/name Борис) або кинь комусь виклик: /duel"
)
FIRST_FEED_PRIVATE = (
    "🐣 Перше годування позаду. Наступне за 12 годин, тисни кнопку, і я нагадаю.\n\n"
    "А поки забери монети в /daily або назви хряка: /name Борис\n"
    "Битися ходять у групу. Додай мене туди, і там у тебе буде ще один хряк."
)
WAIT_TIP = "Поки хряк перетравлює, забери /daily, глянь /quests або вріж босу: /boss"

# Відповіді «спершу заведи хряка»: під ними з'являється кнопка (див. install)
_NO_PIG = re.compile(r"^\W*(У тебе (ще )?немає хряка|Спочатку отримай хряка|Спершу заведи хряка)")

# Ці команди йдуть першими в підказках Telegram, коли новачок набирає «/»
FIRST_COMMANDS = ('grow', 'feed', 'my', 'daily', 'quests', 'duel', 'hryaketop', 'name', 'help', 'start')


# ---------------- База ----------------

def init_table():
    _db._q('''CREATE TABLE IF NOT EXISTS chat_greetings (
        chat_id BIGINT PRIMARY KEY,
        greeted_at BIGINT,
        lang TEXT
    )''')


def _claim_greeting(chat_id, lang):
    """True лише для першої події про додавання: решта за GREET_GAP секунд мовчить."""
    now = int(time.time())
    row = _db._q('''INSERT INTO chat_greetings (chat_id, greeted_at, lang) VALUES (%s, %s, %s)
                    ON CONFLICT (chat_id) DO UPDATE SET greeted_at = EXCLUDED.greeted_at, lang = EXCLUDED.lang
                    WHERE chat_greetings.greeted_at < %s
                    RETURNING chat_id''', (chat_id, now, lang, now - GREET_GAP), fetch='one')
    return bool(row)


def feeds_total(user_id):
    """Скільки разів гравець годував хряків у всіх чатах разом."""
    row = _db._q('SELECT COALESCE(SUM(feed_count), 0) FROM hryaky WHERE user_id = %s', (user_id,), fetch='one')
    return int(row[0]) if row else TIP_FEEDS + 1


def is_newcomer(user_id):
    return feeds_total(user_id) <= TIP_FEEDS


# ---------------- Мова ----------------

def group_lang(title, adder_id):
    """Мова групи: українська, якщо назва явно українська, інакше мова того, хто додав бота."""
    if re.search('[іїєґІЇЄҐ]', title or ''):
        return i18n.DEFAULT_LANG
    return i18n.get_lang(adder_id) if adder_id else i18n.DEFAULT_LANG


def adopt_group_lang(user, chat_id):
    """Новий гравець без обраної мови отримує мову групи (en/ru), щоб відповіді були зрозумілі."""
    if chat_id >= 0:
        return
    try:
        row = _db._q('SELECT lang FROM chat_greetings WHERE chat_id = %s', (chat_id,), fetch='one')
        lang = row[0] if row else None
        if lang in (None, i18n.DEFAULT_LANG) or referrals.get_language_row(user.id) is not None:
            return
        if referrals.has_any_pig(user.id) is False:
            i18n.set_lang(user.id, lang, user.username)
    except Exception as e:
        logger.warning(f"⚠️ adopt_group_lang: {e}")


# ---------------- Кнопки ----------------

def _btn(text, data):
    return types.InlineKeyboardButton(text, callback_data=data)


def _lang_btn():
    return _btn(i18n.no_translate(i18n.LANG_BUTTON_TEXT), LANG)


def _group_btn(username):
    return types.InlineKeyboardButton(BTN_GROUP, url=f"https://t.me/{username}?startgroup=true")


def welcome_markup(username=None):
    """Кнопки вітання. username задано лише в приваті: там є «Додати в групу»."""
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(_btn(BTN_GROW, GROW))
    if username:
        kb.add(_group_btn(username))
    kb.add(_btn(BTN_GUIDE, GUIDE), _btn(BTN_ALL, 'helpsec_main'))
    kb.add(_lang_btn())
    return kb


def grow_markup(chat_id, can_feed=True):
    """Під хряком: погодувати (або нагадати), а в групі ще й «Хочу й собі» для решти."""
    import feed_reminders
    kb = types.InlineKeyboardMarkup(row_width=1)
    if can_feed:
        kb.add(_btn(BTN_FEED, FEED))
    else:
        kb.add(_btn(feed_reminders.BUTTON_TEXT, feed_reminders.CALLBACK_DATA))
    if chat_id < 0:
        kb.add(_btn(BTN_ME_TOO, GROW))
    return kb


def no_pig_markup():
    kb = types.InlineKeyboardMarkup()
    kb.add(_btn(BTN_GROW, GROW))
    return kb


def add_grow_button(kb, user_id):
    """Дописує «Отримати хряка» в меню мови тому, хто ще без хряка, щоб він не загубився."""
    if referrals.has_any_pig(user_id) is False:
        kb.add(_btn(BTN_GROW, GROW))
    return kb


# ---------------- Тексти після дій ----------------

def new_pig_lines(chat_id):
    """Рядки під щойно отриманим хряком."""
    lines = [HUNGRY_LINE]
    if chat_id < 0 and len(_db.chat_players(chat_id)) == 1:
        lines.append(ALONE_LINE)
    return "\n\n".join(lines)


def after_feed(user_id, chat_id, username):
    """(текст, кнопки) після вдалого годування новачка. ('', None) для решти гравців."""
    import feed_reminders
    total = feeds_total(user_id)
    if total > TIP_FEEDS:
        return '', None
    kb = feed_reminders.markup()
    if total > 1:
        return '', kb
    if chat_id > 0:
        kb.add(_group_btn(username))
        return "\n\n" + FIRST_FEED_PRIVATE, kb
    return "\n\n" + FIRST_FEED_GROUP, kb


def wait_tip(user_id):
    """Що робити новачку, поки годувати рано."""
    return "\n\n" + WAIT_TIP if is_newcomer(user_id) else ''


def order_commands(commands):
    """Спершу те, що потрібно новачку, далі як було."""
    pos = {c: i for i, c in enumerate(FIRST_COMMANDS)}
    return sorted(commands, key=lambda c: pos.get(c.command, len(pos)))


# ---------------- Вітання в групі ----------------

def was_added(update):
    """True, якщо бота щойно додали саме в групу (а не підвищили, розблокували чи додали в канал)."""
    if update.chat.type not in ('group', 'supergroup'):
        return False
    old = getattr(update.old_chat_member, 'status', None)
    new = getattr(update.new_chat_member, 'status', None)
    return old in ('left', 'kicked', None) and new in ('member', 'administrator', 'restricted')


def greet_group(bot, chat, adder):
    """Одне вітання на додавання бота. Повертає True, якщо надіслано."""
    lang = group_lang(getattr(chat, 'title', None), getattr(adder, 'id', None))
    if not _claim_greeting(chat.id, lang):
        return False
    prev = getattr(i18n._ctx, 'lang', None)
    i18n._ctx.lang = lang
    try:
        bot.send_message(chat.id, GROUP_TEXT, parse_mode="HTML", reply_markup=welcome_markup())
        logger.info(f"🐣 Вітання в новій групі {chat.id} ({lang})")
        return True
    except Exception as e:
        logger.warning(f"⚠️ Вітання в {chat.id} не дійшло: {str(e)[:150]}")
        return False
    finally:
        i18n._ctx.lang = prev


# ---------------- Підключення ----------------

def install(bot):
    """Кожна відповідь «у тебе ще немає хряка» без кнопок отримує кнопку «Отримати хряка»."""
    send = bot.send_message

    def send_message(chat_id, text, *args, **kwargs):
        if len(args) == 0 and not kwargs.get('reply_markup') and isinstance(text, str) and _NO_PIG.match(text):
            kwargs['reply_markup'] = no_pig_markup()
        return send(chat_id, text, *args, **kwargs)

    bot.send_message = send_message


def register(bot, get_hryak, grow_reply, feed_reply, bot_username):
    """Кнопки новачка. grow_reply(user, chat_id) і feed_reply(user_id, chat_id) дає bot.py."""
    from html import escape

    def mention(user):
        name = i18n.no_translate(escape(user.first_name or ''))
        return f'<a href="tg://user?id={user.id}">{name}</a>'

    def give_pig(call):
        chat_id = call.message.chat.id
        adopt_group_lang(call.from_user, chat_id)
        text, markup = grow_reply(call.from_user, chat_id)
        bot.answer_callback_query(call.id)
        bot.send_message(chat_id, f"{mention(call.from_user)}\n\n{text}", parse_mode="HTML", reply_markup=markup)

    @bot.callback_query_handler(func=lambda call: call.data == GROW)
    def grow_button(call):
        """🐷 Хряк для того, хто натиснув. У групі той, хто вже має хряка, бачить лише спливне вікно."""
        try:
            chat_id = call.message.chat.id
            hryak = get_hryak(call.from_user.id, chat_id) if chat_id < 0 else None
            if hryak:
                bot.answer_callback_query(
                    call.id, f"🐷 У тебе тут уже є хряк на {hryak['weight']} кг. Годуй його: /feed", show_alert=True)
                return
            give_pig(call)
        except Exception as e:
            logger.error(f"❌ Кнопка startgrow: {e}", exc_info=True)
            bot.answer_callback_query(call.id, "❌ Не вдалося, спробуй /grow", show_alert=True)

    @bot.callback_query_handler(func=lambda call: call.data == FEED)
    def feed_button(call):
        """🍽️ Годує хряка того, хто натиснув. Хто без хряка, той його отримує."""
        try:
            chat_id, user = call.message.chat.id, call.from_user
            if not get_hryak(user.id, chat_id):
                give_pig(call)
                return
            text, mode, markup, ok = feed_reply(user.id, chat_id)
            if not ok and chat_id < 0:
                bot.answer_callback_query(call.id, text.split('\n')[0][:190], show_alert=True)
                return
            bot.answer_callback_query(call.id)
            if chat_id < 0:  # у групі видно, чийого хряка нагодовано
                name = re.sub(r'([_*`\[])', r'\\\1', (user.first_name or '').replace(']', ''))
                text = f"[{i18n.no_translate(name) or '🐷'}](tg://user?id={user.id})\n{text}"
            bot.send_message(chat_id, text, parse_mode=mode, reply_markup=markup)
        except Exception as e:
            logger.error(f"❌ Кнопка годування: {e}", exc_info=True)
            bot.answer_callback_query(call.id, "❌ Не вийшло погодувати, напиши /feed", show_alert=True)

    @bot.callback_query_handler(func=lambda call: call.data == GUIDE)
    def guide_button(call):
        """🐣 Коротка інструкція на місці того ж повідомлення, з тією ж кнопкою хряка."""
        private = call.message.chat.id > 0
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(_btn(BTN_GROW, GROW))
        if private:
            kb.add(_group_btn(bot_username()))
        kb.add(_btn(BTN_ALL, 'helpsec_main'))
        try:
            bot.edit_message_text(GUIDE_TEXT, call.message.chat.id, call.message.message_id,
                                  parse_mode="HTML", reply_markup=kb)
        finally:
            bot.answer_callback_query(call.id)

    @bot.callback_query_handler(func=lambda call: call.data == LANG)
    def lang_button(call):
        """🌐 Вибір мови окремим повідомленням, щоб вітання лишилось на місці для решти чату."""
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "🌐 **Обери мову бота:**", parse_mode="Markdown",
                         reply_markup=i18n.language_keyboard(i18n.get_lang(call.from_user.id)))
