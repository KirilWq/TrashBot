"""
👂 Хряк влазить у розмову (/settings, спершу вимкнено).

Як він вибирає мить і слова:
- Слухає живу розмову двох і більше людей, у якій є за що вчепитись: питання, суперечка, сміх, похвальба.
- Не перебиває. Чекає, доки чат замовкне на кілька секунд, і аж тоді думає.
- Модель пише три варіанти, обирає найкращий, каже, до якого саме слова чіпляється, і ставить собі оцінку.
  Мало балів, нема зачіпки, штамп або повтор самого себе означають тишу. Іноді замість слів лише реакція.
- Репліка йде відповіддю на те повідомлення, з якого хряк глузує. Поки він думав, розмова пішла далі, то мовчить.
- У Google йдуть останні репліки без імен, посилань і номерів, під літерами A, B, C. У базу й лог вони не потрапляють.
"""
import difflib
import json
import logging
import random
import re
import threading
import time
from collections import deque

import chat_talk
import db as _db
import i18n
from i18n import no_translate
import pig_ai
import promise_words
import promises
import update_posts

logger = logging.getLogger(__name__)

WINDOW = 15 * 60         # розмова, а не вчорашні уривки
MIN_MESSAGES, MIN_CHARS, MIN_HOOKS = 4, 60, 2
LULL = (8, 18)           # скільки секунд тиші чекати
TRY_PAUSE = 25 * 60      # між спробами, коли хряк промовчав
SAID_PAUSE = 3 * 3600    # після того, як сказав
TRIES_PER_DAY = 10
SLOTS = 2                # третє місце на добу лишаємо обіцянкам і хроніці
LATE = 3                 # стільки нових повідомлень, і жарт уже запізнився
SAY_FROM, REACT_FROM = 7, 5
MAX_TEXT = 220
EMOJI = ('😁', '🤣', '🤡', '🗿', '🔥', '🤔', '🤨', '😱', '🥱', '💩', '🌚', '🫡', '👀', '🏆', '💅', '🙈')

HOOKS = (
    re.compile(r'\?'),
    re.compile(r'(?:а?ха){2,}|(?:а?хе){2,}|\bлол\b|\blol\b|\blmao\b|😂|🤣|😁|!'),
    re.compile(r"\b(?:краще|гірше|найкращ\w*|найгірш\w*|та ні|нє|не згод\w+|нормально ж|топ|фігня|хуйня|лучше|хуже|лучш\w+|да нет|"
               r"фигня|better|worse|best|worst|overrated|vs)\b"),
    re.compile(r"\b(?:купи\w+|взяв|взяла|взял\w?|знайш\w+|нашел|нашла|зроби\w+|сдела\w+|вигра\w+|выигра\w+|програ\w+|проигра\w+|"
               r"зламал\w+|сломал\w+|проспа\w+|забу\w+|bought|found|won|lost|broke|forgot)\b"),
    re.compile(r"свин|хряк|сало|поросят|корит|їст|їсти|жерт|жрат|пив[оа]|піц|пицц|шаурм|борщ|кіт\b|кота\b|собак|\bpig|bacon|pizza|beer|\bcat\b|\bdog\b"),
    re.compile(r'\S.{45,}'),
)
PRIVATE = re.compile(r"хвор|болить|болит|темпер(?:атура)|вагітн|беремен|розійш|расста|зрад|измен|плач|депрес|самотн|одинок|звільнил|уволил|"
                     r"зарплат|кредит|загину|погиб|ракет|шахед|приліт|прилет|вибух|взрыв|breakup|cheat|pregnan|depress|cancer|fired")
CLICHE = re.compile(r"чому мовчите|чого мовчите|чего молчите|що тут у вас|про що (?:ви|мова)|о чем (?:вы|речь)|цікава розмова|интересный разговор|"
                    r"весело у вас|як ші|как ии|as an ai|why so quiet|interesting (?:chat|conversation)|привіт усім|всем привет|друзі[,!]|друзья[,!]")

STYLES = (
    "a deadpan comparison with barn life",
    "take a side in their argument, with an idiotic pig reason",
    "a short fake-serious question to one of them about the detail they mentioned",
    "a barn proverb invented on the spot that fits this exact detail",
    "a prophecy of how this will end, very specific and dumb",
    "a petty personal memory from the pig's life that tops their story",
    "praise so suspicious it works as a roast",
)
TASK = """You overhear a conversation between friends in the chat. They did not call you. Butt in the way a sharp friend at the next table would:
one remark hooked on ONE concrete detail somebody just said.

Work like this:
1. Pick the line with the best detail. "target" is its number, "quote" is two to five words copied from it.
2. Write three different "drafts" in the language of the chat, each using one of these forms: {styles}.
3. Put the best one in "text". Under 20 words. A stranger reading only that line and your text must get the joke.
4. "score" your text from 0 to 10, honestly: 8 means they laugh out loud, 5 means a polite smile. Most conversations deserve 5 or less.
5. "act": "say" if the text is truly funny, "react" if a silent emoji is better, "silent" if the talk is private, sad, tense, about health, money
   trouble, the war, or there is nothing to hook on. "emoji" is one of {emoji}.

Never: greet, summarise the talk, ask what they are talking about, comment on them being quiet or loud, start with "Хрю", explain the joke,
give advice, mention being a bot, repeat the wording of the examples or of your earlier lines.

Examples of the level:
- "купив механічну клаву" / "гучна?" / "як трактор" -> "Нарешті в чаті хтось звучить, як мій хлів о п'ятій ранку."
- "ананас на піці це топ" / "ти хворий" -> "Я їм гвіздки з корита, і навіть мені за цю піцу соромно."
- "проспав першу пару" / "знову?" -> "Де тут записують у свинарник? Режим у людини вже наш."
Bad, never like this: "Яка цікава розмова!", "Хрю, що тут у вас?", "О, піца! Я теж люблю їсти."
{earlier}"""
SCHEMA = {
    'type': 'OBJECT',
    'properties': {
        'target': {'type': 'INTEGER'}, 'quote': {'type': 'STRING'},
        'drafts': {'type': 'ARRAY', 'items': {'type': 'STRING'}},
        'text': {'type': 'STRING'}, 'score': {'type': 'INTEGER'},
        'act': {'type': 'STRING', 'enum': ['say', 'react', 'silent']}, 'emoji': {'type': 'STRING'},
    },
    'required': ['target', 'quote', 'drafts', 'text', 'score', 'act', 'emoji'],
}
_EXAMPLES = re.findall(r'-> "([^"]+)"', TASK)

_bot = None
_lock = threading.Lock()
_talks = {}              # chat_id -> deque[dict(at, uid, names, text, id)], лише в пам'яті
_count = {}              # chat_id -> скільки всього повідомлень почуто
_said = {}               # chat_id -> останні репліки самого хряка
_styles = {}             # chat_id -> форми з минулого разу
_not_before = {}         # chat_id -> коли знову думати, щоб не питати базу на кожне повідомлення


# ---------------------------------------------------------------- мить

def hooks(lines):
    """Скільки різних зачіпок у розмові."""
    text = '\n'.join(t['text'].lower() for t in lines)
    return sum(1 for rx in HOOKS if rx.search(text)) + (len({t['uid'] for t in lines}) > 2)


def worth(lines, now):
    """Чи є тут жива розмова, у яку варто лізти."""
    if len(lines) < MIN_MESSAGES or len({t['uid'] for t in lines}) < 2 or not chat_talk.awake(now):
        return False
    if sum(len(t['text']) for t in lines) < MIN_CHARS or hooks(lines) < MIN_HOOKS:
        return False
    for t in lines:
        s = promise_words.normalize(t['text'])
        if promise_words.SERIOUS.search(s) or PRIVATE.search(s):
            return False
    return True


def hear(message, now=None):
    """Звичайне повідомлення групи. Запам'ятовує його й, може, заводить таймер на паузу в розмові."""
    chat_id, user = message.chat.id, message.from_user
    if message.chat.type not in ('group', 'supergroup') or not user or user.is_bot or not message.text:
        return False
    if not pig_ai.ready() or not chat_talk.enabled(chat_id, 'butt'):
        _talks.pop(chat_id, None)
        return False
    raw = message.json if isinstance(getattr(message, 'json', None), dict) else {}
    if any(raw.get(k) for k in ('forward_origin', 'forward_date', 'via_bot', 'sender_chat')):
        return False
    now = time.time() if now is None else now
    with _lock:
        talk = _talks.setdefault(chat_id, deque(maxlen=10))
        talk.append({'at': now, 'uid': user.id, 'names': (user.first_name, user.last_name),
                     'text': message.text[:pig_ai.MAX_IN], 'id': message.message_id})
        n = _count[chat_id] = _count.get(chat_id, 0) + 1
        lines = [t for t in talk if now - t['at'] <= WINDOW]
    if now < _not_before.get(chat_id, 0) or not worth(lines, now):
        return False
    topic = message.message_thread_id if getattr(message, 'is_topic_message', None) else None
    timer = threading.Timer(random.uniform(*LULL), _quiet_now, (chat_id, n, lines, topic, now))
    timer.daemon = True
    timer.name = 'butt-in'
    timer.start()
    return True


def _quiet_now(chat_id, n, lines, topic, now):
    """Кілька секунд ніхто не писав. Якщо писали, спрацює таймер новішого повідомлення."""
    try:
        if _count.get(chat_id) != n or now < _not_before.get(chat_id, 0):
            return
        if pig_ai._game_on(chat_id) or not chat_talk.enabled(chat_id, 'butt'):
            return
        said_left = SAID_PAUSE - (int(now) - int(_db.get_cooldown_time(0, chat_id, 'ai_butt_said') or 0))
        ok, left = (False, said_left) if said_left > 0 else _db.claim_cooldown(0, chat_id, 'ai_butt', TRY_PAUSE, int(now))
        _not_before[chat_id] = now + (TRY_PAUSE if ok else left)
        if ok and pig_ai._count(f'b:{chat_id}', TRIES_PER_DAY) and pig_ai.allowed(chat_id):
            _butt(chat_id, n, lines, topic, now)
    except Exception as e:
        logger.warning(f"👂 Не вліз у розмову: {type(e).__name__}: {str(e)[:120]}")


# ---------------------------------------------------------------- слова

def transcript(lines):
    """Розмова для моделі: номери й літери замість людей."""
    names = {n for t in lines for n in t['names'] if n}
    who, out = {}, []
    for i, t in enumerate(lines, 1):
        letter = who.setdefault(t['uid'], 'ABCDEFGHIJ'[min(len(who), 9)])
        out.append(f"{i} {letter}: {' '.join(pig_ai.clean_in(t['text'], names, strict=True).split())}")
    return out


def _words(s):
    return set(re.findall(r'\w{3,}', promise_words.normalize(s or '')))


def judge(data, shown, earlier=()):
    """(дія, рядок, текст або емодзі) з відповіді моделі, або ('silent', None, чому)."""
    try:
        act, score, target = data['act'], int(data['score']), int(data['target'])
        text, emoji = pig_ai.clean_out(str(data.get('text') or '')), str(data.get('emoji') or '').strip()
    except (KeyError, TypeError, ValueError):
        return 'silent', None, 'відповідь не за формою'
    if act == 'silent':
        return 'silent', None, 'нема з чого жартувати'
    if not 1 <= target <= len(shown):
        return 'silent', None, 'такого рядка нема'
    react = ('react', target, emoji) if emoji in EMOJI and score >= REACT_FROM else ('silent', None, f'оцінка {score}')
    if act == 'react' or score < SAY_FROM:
        return react
    low = promise_words.normalize(text)
    if not text or len(text) > MAX_TEXT or CLICHE.search(low):
        return 'silent', None, 'штамп або задовго'
    if not _words(data.get('quote')) & _words(shown[target - 1]):
        return 'silent', None, 'зачіпка вигадана'
    if any(difflib.SequenceMatcher(None, low, promise_words.normalize(old)).ratio() > 0.6 for old in (*earlier, *_EXAMPLES)):
        return 'silent', None, 'таке вже було'
    return 'say', target, text


def compose(shown, earlier=(), styles=None):
    """Питає модель і судить відповідь."""
    styles = styles or random.sample(STYLES, 3)
    mine = '\nYour earlier lines, do not repeat their idea or form:\n- ' + '\n- '.join(earlier) if earlier else ''
    system = pig_ai.PERSONA + TASK.format(styles='; '.join(styles), emoji=' '.join(EMOJI), earlier=mine)
    out, why = pig_ai.ask(system, '<chat>\n' + '\n'.join(shown) + '\n</chat>', temperature=1.1, schema=SCHEMA)
    if not out:
        return 'silent', None, f'ШІ: {why}'
    try:
        data = json.loads(out)
    except ValueError:
        return 'silent', None, 'відповідь не JSON'
    return judge(data if isinstance(data, dict) else {}, shown, earlier)


def _butt(chat_id, n, lines, topic, now):
    earlier = _said.setdefault(chat_id, deque(maxlen=6))
    fresh = [s for s in STYLES if s not in _styles.get(chat_id, ())]
    _styles[chat_id] = styles = random.sample(fresh, 3)
    act, target, what = compose(transcript(lines), tuple(earlier), styles)
    if act != 'silent' and _count.get(chat_id, 0) - n >= LATE:
        act, what = 'silent', 'розмова пішла далі'
    if act == 'silent':
        logger.info(f"👂 {chat_id}: мовчу, {what}")
        return
    msg_id = lines[target - 1]['id']
    if act == 'react':
        promises.react(chat_id, msg_id, what)
        logger.info(f"👂 {chat_id}: реакція")
        return
    if not chat_talk.take_slot(chat_id, now, limit=SLOTS):
        logger.info(f"👂 {chat_id}: мовчу, на сьогодні досить")
        return
    _db.claim_cooldown(0, chat_id, 'ai_butt_said', SAID_PAUSE, int(now))
    _not_before[chat_id] = now + SAID_PAUSE
    kw = {'message_thread_id': topic} if topic else {}
    sent = _bot.send_message(chat_id, no_translate(what), reply_to_message_id=msg_id, allow_sending_without_reply=True, **kw)
    earlier.append(what)
    pig_ai._remember(chat_id, sent)
    logger.info(f"👂 {chat_id}: вліз у розмову")


# ---------------------------------------------------------------- перевірка зі справжнім ШІ

CHECK = 'butt-2'         # новий номер запускає перевірку ще раз після деплою
CHECK_WAIT, CHECK_PAUSE = 20, 5
SAMPLES = (
    ("1 A: купив собі робот-пилосос", "2 B: і як?", "3 A: він застряг під диваном і кличе на допомогу", "4 B: ахаха прям як я в понеділок"),
    ("1 A: шаурма на вокзалі найкраща в місті", "2 B: ти безсмертний?", "3 A: я там їм уже три роки", "4 C: краще б у зал ходив"),
    ("1 A: я поставив будильник на 6, щоб побігати", "2 B: і що, побігав?", "3 A: до холодильника", "4 B: теж спорт!"),
    ("1 A: ок", "2 B: я буду о пʼятій", "3 A: добре, візьми ключі", "4 B: взяв"),
)


def selfcheck():
    """Після деплою раз пробує ШІ на вигаданих розмовах і пише в лог, що вийшло. У чати нічого не йде."""
    threading.Thread(target=ears, daemon=True, name='ears').start()
    if not pig_ai.ready() or not _db.mark_gift_sent(f'ai_check:{CHECK}'):
        return

    def run():
        time.sleep(CHECK_WAIT)
        bad = 0
        out, why = pig_ai.ask(pig_ai.PERSONA + pig_ai.REPLY_TASK, '<chat>\nТрешбот, що робити, якщо лінь іти на роботу?\n</chat>')
        logger.info(f"🧪 ШІ, звертання: {pig_ai.clean_out(out) if out else 'нема відповіді, ' + str(why)}")
        bad += not out
        for shown in SAMPLES:
            act, target, what = compose(shown)
            bad += what.startswith('ШІ:') if what else 0
            logger.info(f"🧪 ШІ, розмова «{shown[0][5:]}»: {act} {target or ''} {what}")
            time.sleep(CHECK_PAUSE)
        logger.info(f"🧪 ШІ перевірено, збоїв: {bad}")

    threading.Thread(target=run, daemon=True, name='ai-check').start()


def ears():
    """У лог після кожного запуску: де бот чує звичайні повідомлення (там, де він адмін, або коли privacy mode вимкнено)."""
    try:
        me = _bot.get_me()
        update_posts.init_tables()
        for c in update_posts.known_chats():
            try:
                status = _bot.get_chat_member(c, me.id).status
            except Exception as e:
                status = str(e)[:80]
            hears = getattr(me, 'can_read_all_group_messages', None) or status in ('administrator', 'creator')
            logger.info(f"👂 Група {c}: бот там {status}, звичайні повідомлення {'чує' if hears else 'НЕ чує'}")
    except Exception as e:
        logger.info(f"👂 Не дізнався, де чує: {str(e)[:100]}")


def setup(bot):
    global _bot
    _bot = bot
