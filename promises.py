"""
🤞 Пам'ять на обіцянки. Хтось пише «завтра точно в зал», бот ставить під цим ✍ і завтра
питає відповіддю на те саме повідомлення, як воно пройшло.

- Що вважати обіцянкою, вирішує promise_words.parse(), без ШІ.
- Текст повідомлення не зберігається: у базі лише номер повідомлення, хто, тема і коли спитати.
  Питання йде відповіддю (reply), тож саму обіцянку показує Telegram. Видалили її, то й бот мовчить.
- Рядок живе до відповіді, найдовше ще дві доби після питання. Далі лишається тільки рахунок.
- Відповісти може лише той, хто обіцяв: кнопкою або словами («так», «ні», «завтра»).
- /promises показує свої обіцянки, і будь-яку можна викинути.
"""
import json
import logging
import random
import time
from datetime import timedelta

from telebot import apihelper, types

import chat_talk
import db as _db
import i18n
from i18n import no_translate
import promise_words

logger = logging.getLogger(__name__)

MAX_OPEN = 10            # відкритих обіцянок на людину в чаті
MAX_PER_DAY = 3          # і стільки з них на той самий день
MAX_POSTPONED = 2
FORGET_AFTER = 2 * 86400

QUESTIONS = {
    'gym': ("🏋️ Ну що, як зал? Штанга тебе впізнала?",
            "🏋️ Тут хтось збирався тренуватись. Піт був?",
            "🏋️ Хряк питає, ти вже качок чи ще диван?"),
    'quit': ("🚭 Як воно, тримаєшся?",
             "🚭 Перевірка сили волі. Хто кого, ти чи звичка?"),
    'study': ("📚 Ну що, наука пішла? Чи підручник досі закритий?",
              "📚 Доповідай, як навчання. Хряк теж колись хотів бути розумним."),
    'sleep': ("⏰ Як там твій режим? Подушка відпустила?",
              "⏰ Ну що, вийшло за планом чи будильник програв?"),
    'clean': ("🧹 Як прибирання? Бо в хліві зараз чистіше, ніж учора.",
              "🧹 Показуй, де блищить. Чи гора посуду досі стоїть?"),
    'work': ("💻 Ну що, готово? Чи лежить і чекає на диво?",
             "💻 Дедлайн дихає в п'ятачок. Як справи з цим?"),
    'debt': ("💸 Тут комусь щось обіцяли віддати. Віддано?",
             "💸 Хряк рахує чужі борги. Цей уже закрито?"),
    'hold': ("🤞 Слово ще тримається? Чи вже тріснуло?",
             "🤞 Звіряю обіцянки. Ця ще жива?"),
    'event': ("🎫 Ну як пройшло? Хряк хоче подробиць.",
              "🎫 Воно вже було чи ще ні? Розказуй."),
    'when': ("📅 Дочекались. Є що розказати?",
             "📅 Хряк вів календар. Час звітувати.",
             "📅 Той час настав. Що там вийшло?"),
    'any': ("🐽 А що там із цим? Рухається?",
            "🐽 Нагадую, бо в мене записано. Є діло?",
            "🐽 Я це пам'ятаю. Ну що, було?",
            "🐽 Хряк нічого не забуває. Як воно, вийшло?",
            "🐽 Твої слова, не мої. Зроблено?",
            "🐽 Прийшов по обіцянку. Є що показати?",
            "🐽 Час розплати за язик. Було чи не було?"),
}
LABELS = {
    'gym': "🏋️ Тренування", 'quit': "🚭 Кинути звичку", 'study': "📚 Навчання", 'sleep': "⏰ Режим сну",
    'clean': "🧹 Прибирання", 'work': "💻 Доробити справу", 'debt': "💸 Віддати борг", 'hold': "🤞 Тримати слово",
    'event': "🎫 Подія", 'when': "📅 Щось на цей день", 'any': "🐽 Обіцянка",
}
KEPT = ("✅ Слово хряка міцніше за паркан. Поважаю.",
        "✅ Ого, не брехня. Хряк знімає шапку.",
        "✅ Зараховано. Корито аплодує.",
        "✅ Красиво. Запишу, бо ніхто ж не повірить.")
BROKEN = ("🙈 Нічого, хряк теж щопонеділка худне.",
          "🙈 Ну й ладно. Калюжа завжди поруч.",
          "🙈 Чесно, і на тому дякую. Наступного разу вийде.",
          "🙈 Буває. Цього разу переміг диван.")
LATER = "⏳ Гаразд, завтра прийду ще раз."
NOT_YOURS = "Це чужа обіцянка. Хай людина сама викручується."
CLOSED = "Цю обіцянку вже закрито."
BTN_KEPT, BTN_BROKEN, BTN_LATER = "✅ Було", "🙈 Не вийшло", "⏳ Спитай завтра"

_bot = None


def _tables():
    _db._ensure('promises', '''CREATE TABLE IF NOT EXISTS promises (
        id BIGSERIAL PRIMARY KEY, chat_id BIGINT NOT NULL, user_id BIGINT NOT NULL, message_id BIGINT NOT NULL,
        topic TEXT NOT NULL, due_at BIGINT NOT NULL, first_due BIGINT NOT NULL, postponed INTEGER NOT NULL DEFAULT 0,
        asked_at BIGINT, asked_msg BIGINT, UNIQUE (chat_id, message_id))''')
    _db._ensure('promise_score', '''CREATE TABLE IF NOT EXISTS promise_score (
        chat_id BIGINT NOT NULL, user_id BIGINT NOT NULL, kept INTEGER NOT NULL DEFAULT 0,
        broken INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (chat_id, user_id))''')


# ---------------------------------------------------------------- чуємо

def react(chat_id, message_id, emoji='✍'):
    """Реакція під повідомленням. У pyTelegramBotAPI 4.14 такого методу ще нема, тому запит напряму."""
    try:
        apihelper._make_request(_bot.token, 'setMessageReaction', method='post', params={
            'chat_id': chat_id, 'message_id': message_id,
            'reaction': json.dumps([{'type': 'emoji', 'emoji': emoji}])})
    except Exception as e:
        logger.info(f"🤞 Реакція в {chat_id} не стала: {str(e)[:100]}")


def add(chat_id, user_id, message_id, topic, due):
    """Записує обіцянку. Не більше MAX_PER_DAY на той самий день і MAX_OPEN загалом."""
    _tables()
    due = int(due)
    day = chat_talk.kyiv(due).strftime('%Y-%m-%d')
    # «завтра» без справи не забирає місця в справжніх обіцянок
    rows = _db._q('SELECT due_at, topic FROM promises WHERE chat_id = %s AND user_id = %s', (chat_id, user_id), fetch='all')
    if rows is None or len([r for r in rows if (r[1] == 'when') == (topic == 'when')]) >= MAX_OPEN:
        return False
    same = [r[1] for r in rows if chat_talk.kyiv(int(r[0])).strftime('%Y-%m-%d') == day]
    if 'when' in same if topic == 'when' else len(same) - same.count('when') >= MAX_PER_DAY:   # десять «завтра» це одне «завтра»
        return False
    return bool(_db._q('''INSERT INTO promises (chat_id, user_id, message_id, topic, due_at, first_due)
                          VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING''',
                       (chat_id, user_id, message_id, topic, due, due), fetch='rowcount'))


def hear(message, now=None):
    """Звичайне повідомлення в групі. Записує обіцянку, якщо вона там є.
    True лише для відповіді на питання бота: решту слухають ще й pig_ai та butt_in."""
    chat_id, user = message.chat.id, message.from_user
    if message.chat.type not in ('group', 'supergroup') or not user or user.is_bot:
        return False
    if _answered_in_words(message):
        return True
    raw = message.json if isinstance(getattr(message, 'json', None), dict) else {}
    if any(raw.get(k) for k in ('forward_origin', 'forward_date', 'forward_from', 'via_bot', 'sender_chat')):
        return False
    now = time.time() if now is None else now
    found = promise_words.parse(message.text, chat_talk.kyiv(now), jitter=random.randint(0, 25))
    if not chat_talk.enabled(chat_id, 'promises'):
        return False
    if not found:
        glimpse = promise_words.seen(message.text)
        if glimpse:
            logger.info(f"🤞 {chat_id}: є слово про час, не записую: {glimpse[0]}")
            if glimpse[1]:
                react(chat_id, message.message_id, '👀')
        return False
    topic, due = found
    if not add(chat_id, user.id, message.message_id, topic, due.timestamp()):
        logger.info(f"🤞 {chat_id}: на {due:%d.%m} уже досить записаного")
        react(chat_id, message.message_id, '👀')
        return False
    logger.info(f"🤞 Обіцянка в {chat_id}: {topic}, спитаю {due:%d.%m %H:%M}")
    react(chat_id, message.message_id)
    return False


# ---------------------------------------------------------------- питаємо

def _markup(pid, postponed=0):
    m = types.InlineKeyboardMarkup(row_width=2)
    m.add(types.InlineKeyboardButton(BTN_KEPT, callback_data=f'prm_y_{pid}'),
          types.InlineKeyboardButton(BTN_BROKEN, callback_data=f'prm_n_{pid}'))
    if postponed < MAX_POSTPONED:
        m.add(types.InlineKeyboardButton(BTN_LATER, callback_data=f'prm_l_{pid}'))
    return m


def _drop_buttons(chat_id, message_id):
    try:
        _bot.edit_message_reply_markup(chat_id, message_id, reply_markup=None)
    except Exception as e:
        logger.info(f"🤞 Кнопки в {chat_id} не зняв: {str(e)[:100]}")


def tick(now):
    _tables()
    now = int(now)
    for chat_id, msg in _db._q('DELETE FROM promises WHERE asked_at < %s RETURNING chat_id, asked_msg',
                               (now - FORGET_AFTER,), fetch='all') or []:
        if msg:
            _drop_buttons(int(chat_id), int(msg))
    # бот довго спав або чат переповнений: питати про позаминулий тиждень уже нецікаво
    _db._q('DELETE FROM promises WHERE asked_at IS NULL AND first_due < %s', (now - FORGET_AFTER,))
    if not chat_talk.awake(now):
        return
    rows = _db._q('''SELECT id, chat_id, user_id, message_id, topic, postponed FROM promises
                     WHERE asked_at IS NULL AND due_at <= %s ORDER BY (topic = 'when'), due_at LIMIT 50''', (now,), fetch='all') or []
    full = set()
    for pid, chat_id, user_id, msg_id, topic, postponed in rows:
        chat_id = int(chat_id)
        if chat_id in full:
            continue
        if not chat_talk.enabled(chat_id, 'promises'):
            _db._q('DELETE FROM promises WHERE id = %s', (pid,))
            continue
        if not chat_talk.take_slot(chat_id, now):
            full.add(chat_id)
            continue
        # лише одна копія бота проходить далі
        if _db._q('UPDATE promises SET asked_at = %s WHERE id = %s AND asked_at IS NULL', (now, pid), fetch='rowcount'):
            _ask(int(pid), chat_id, int(user_id), int(msg_id), topic, int(postponed))


def _ask(pid, chat_id, user_id, msg_id, topic, postponed):
    i18n._ctx.lang = i18n.get_lang(user_id)
    try:
        sent = _bot.send_message(chat_id, random.choice(QUESTIONS.get(topic) or QUESTIONS['any']),
                                 reply_to_message_id=msg_id, allow_sending_without_reply=False,
                                 reply_markup=_markup(pid, postponed))
        _db._q('UPDATE promises SET asked_msg = %s WHERE id = %s', (sent.message_id, pid))
    except Exception as e:
        logger.info(f"🤞 Питання в {chat_id} не пішло: {str(e)[:120]}")
        if chat_talk.send_failed(chat_id, e):   # обіцянку видалили або бота вигнали
            _db._q('DELETE FROM promises WHERE id = %s', (pid,))
        else:
            _db._q('UPDATE promises SET asked_at = NULL, due_at = %s WHERE id = %s', (int(time.time()) + 600, pid))
    finally:
        i18n._ctx.lang = None


# ---------------------------------------------------------------- відповіді

def close(pid, user_id, what, now=None):
    """what: 'y', 'n' або 'l'. Повертає текст для чату або None, якщо вже закрито."""
    now = time.time() if now is None else now
    if what == 'l':
        due = chat_talk.kyiv(now) + timedelta(days=1)
        due = int(due.replace(hour=20, minute=random.randint(0, 25), second=0).timestamp())
        n = _db._q('''UPDATE promises SET due_at = %s, first_due = %s, postponed = postponed + 1, asked_at = NULL, asked_msg = NULL
                      WHERE id = %s AND user_id = %s AND asked_at IS NOT NULL AND postponed < %s''',
                   (due, due, pid, user_id, MAX_POSTPONED), fetch='rowcount')
        return LATER if n else None
    row = _db._q('DELETE FROM promises WHERE id = %s AND user_id = %s AND asked_at IS NOT NULL RETURNING chat_id',
                 (pid, user_id), fetch='one')
    if not row:
        return None
    kept = int(what == 'y')
    score = _db._q('''INSERT INTO promise_score (chat_id, user_id, kept, broken) VALUES (%s, %s, %s, %s)
                      ON CONFLICT (chat_id, user_id) DO UPDATE SET kept = promise_score.kept + EXCLUDED.kept,
                          broken = promise_score.broken + EXCLUDED.broken RETURNING kept, broken''',
                   (int(row[0]), user_id, kept, 1 - kept), fetch='one')
    text = random.choice(KEPT if kept else BROKEN)
    return f"{text}\n{_score_text(*score)}" if score and sum(score) > 1 else text


def _score_text(kept, broken):
    return f"Дотримано обіцянок: {kept}/{kept + broken}"


def _answered_in_words(message):
    """«так», «ні» чи «завтра» відповіддю на питання бота."""
    asked = getattr(message, 'reply_to_message', None)
    if not asked or not asked.from_user or not asked.from_user.is_bot:
        return False
    what = promise_words.answer(message.text)
    if not what:
        return False
    _tables()
    row = _db._q('SELECT id FROM promises WHERE chat_id = %s AND asked_msg = %s AND user_id = %s',
                 (message.chat.id, asked.message_id, message.from_user.id), fetch='one')
    text = close(int(row[0]), message.from_user.id, what) if row else None
    if not text:
        return False
    _bot.reply_to(message, text)
    _drop_buttons(message.chat.id, asked.message_id)
    return True


def press(call):
    _x, act, pid = call.data.split('_')
    pid, user_id, chat_id = int(pid), call.from_user.id, call.message.chat.id
    _tables()
    row = _db._q('SELECT user_id FROM promises WHERE id = %s AND chat_id = %s', (pid, chat_id), fetch='one')
    if not row:
        _bot.answer_callback_query(call.id, CLOSED)
        return
    if int(row[0]) != user_id:
        _bot.answer_callback_query(call.id, NOT_YOURS, show_alert=True)
        return
    if act == 'f':
        _db._q('DELETE FROM promises WHERE id = %s AND user_id = %s', (pid, user_id))
        _bot.answer_callback_query(call.id, "🗑 Забуто")
        text, kb = my_view(chat_id, user_id)
        _bot.edit_message_text(text, chat_id, call.message.message_id, reply_markup=kb)
        return
    text = close(pid, user_id, act)
    _bot.answer_callback_query(call.id, None if text else CLOSED)
    if text:
        question = getattr(call.message, 'text', None)
        _bot.edit_message_text(f"{no_translate(question)}\n\n{text}" if question else text, chat_id, call.message.message_id)


# ---------------------------------------------------------------- /promises

def my_view(chat_id, user_id):
    _tables()
    rows = _db._q('SELECT id, topic, due_at FROM promises WHERE chat_id = %s AND user_id = %s ORDER BY due_at',
                  (chat_id, user_id), fetch='all') or []
    score = _db._q('SELECT kept, broken FROM promise_score WHERE chat_id = %s AND user_id = %s', (chat_id, user_id), fetch='one')
    kb = None
    if rows:
        lines = ["🤞 Твої обіцянки в цьому чаті", ""]
        kb = types.InlineKeyboardMarkup()
        for pid, topic, due in rows:
            line = f"{LABELS.get(topic, LABELS['any'])}, {chat_talk.kyiv(int(due)):%d.%m}"
            lines.append(line)
            kb.add(types.InlineKeyboardButton(f"🗑 {line}", callback_data=f'prm_f_{pid}'))
        lines += ["", "Не хочеш, щоб питав? Тисни кошик."]
    else:
        lines = ["🤞 Твоїх обіцянок у мене нема.", "",
                 "Напиши в чат щось на кшталт «завтра точно в зал». Поставлю ✍ і завтра спитаю, як воно."]
    if score:
        lines += ["", _score_text(int(score[0]), int(score[1]))]
    if not chat_talk.enabled(chat_id, 'promises'):
        lines += ["", "Зараз я нічого не записую, так вирішив адмін (/settings)."]
    lines += ["", "Самих повідомлень не зберігаю, лише тему й день."]
    return '\n'.join(lines), kb


def setup(bot):
    global _bot
    _bot = bot

    @bot.message_handler(commands=['promises'])
    def promises_cmd(message):
        try:
            if message.chat.type not in ('group', 'supergroup'):
                bot.reply_to(message, "🤞 Обіцянки я слухаю лише в групах, при свідках.")
                return
            text, kb = my_view(message.chat.id, message.from_user.id)
            bot.reply_to(message, text, reply_markup=kb)
        except Exception as e:
            logger.error(f"❌ /promises: {e}", exc_info=True)
            bot.reply_to(message, "❌ Обіцянки не відкрились. Спробуй за хвилину.")

    @bot.callback_query_handler(func=lambda call: (call.data or '').startswith('prm_'))
    def promise_button(call):
        try:
            press(call)
        except Exception as e:
            logger.error(f"❌ promise button {call.data}: {e}", exc_info=True)
