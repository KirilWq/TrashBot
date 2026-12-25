"""
👂 Хряк влазить у розмову (/settings, спершу вимкнено).

Як він вибирає мить і слова:
- Слухає живу розмову двох і більше людей, у якій є за що вчепитись: питання, суперечка, сміх, похвальба.
- Не перебиває. Чекає, доки чат замовкне на кілька секунд, і аж тоді думає.
- Модель пише три варіанти, обирає найкращий, каже, до якого саме слова чіпляється, і ставить собі оцінку.
  Мало балів, нема зачіпки, штамп або повтор самого себе означають тишу. Іноді замість слів лише реакція.
- Репліка йде відповіддю на те повідомлення, з якого хряк глузує. Поки він думав, розмова пішла далі, то мовчить.
- Пам'ятає, над якими формами жартів тут сміялись (таблиця ai_styles, лише лічильники), і частіше бере їх.
- У Google йдуть останні репліки без імен, посилань і номерів, під літерами A, B, C. У базу й лог вони не потрапляють.
- Ті самі останні репліки бачить pig_ai, коли хряка кличуть, якщо адмін увімкнув «бачить розмову» (/settings, ключ ctx).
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
import pig_brain
import promise_words
import promises
import update_posts

logger = logging.getLogger(__name__)

WINDOW = 15 * 60         # розмова, а не вчорашні уривки
MIN_MESSAGES, MIN_CHARS, MIN_HOOKS = 4, 60, 2
LULL = (8, 18)           # скільки секунд тиші чекати
TRY_PAUSE = 25 * 60      # між спробами, коли хряк промовчав
SAID_PAUSE = 2 * 3600    # після того, як сказав
TRIES_PER_DAY = 10
SLOTS = 3                # четверте місце на добу лишаємо обіцянкам і хроніці
LATE = 3                 # стільки нових повідомлень, і жарт уже запізнився
SAY_FROM, REACT_FROM = 6, 4
LAUGH_WITHIN, LAUGH_LINES = 5 * 60, 4    # скільки чекаємо на сміх після своєї репліки
SHOWN = 8                # стільки останніх реплік бачить хряк, коли його кличуть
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

LAUGH = re.compile(r'(?:а?х[ах]{2,})|(?:хе){2,}|\b(?:лол|lol|lmao|ору|орууу*|ржу|кек|жиза)\b|😂|🤣|😁|😹|💀')

STYLES = (
    "a deadpan comparison with barn life",
    "take a side in their argument, with an idiotic pig reason",
    "a short fake-serious question to one of them about the detail they mentioned",
    "a barn proverb invented on the spot that fits this exact detail",
    "a prophecy of how this will end, very specific and dumb",
    "a petty personal memory from the pig's life that tops their story",
    "praise so suspicious it works as a roast",
    "breaking news headline read by the pig about this tiny event",
    "what the pig would pay for this thing or this person, and in what",
    "a diagnosis from the barn vet for exactly this behaviour",
)
TASK = """You overhear a conversation between friends in the chat. They did not call you. Butt in the way a sharp friend at the next table would:
one remark hooked on ONE concrete detail somebody just said.

Work like this:
1. Pick the line with the best detail. "target" is its number, "quote" is two to five words copied from it.
2. Write three different "drafts" in the language of the chat, each using one of these numbered forms: {styles}.
3. Put the best one in "text" and the number of its form in "form". Under 20 words. A stranger reading only that line and your text must get the joke.
4. "score" your text from 0 to 10, honestly: 8 means they laugh out loud, 5 means a polite smile. Most conversations deserve 5 or less.
5. "act": "say" if the text is truly funny, "react" if a silent emoji is better, "silent" if the talk is private, sad, tense, about health, money
   trouble, the war, or there is nothing to hook on. "emoji" is one of {emoji}.

{mood}Never: greet, summarise the talk, ask what they are talking about, comment on them being quiet or loud, start with "Хрю", explain the joke,
give advice, mention being a bot, name the form you use ("Правило хліва:", "Прогноз:", "Новина:"), open like one of your earlier lines, repeat the wording of the examples or of your earlier lines.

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
        'text': {'type': 'STRING'}, 'form': {'type': 'INTEGER'}, 'score': {'type': 'INTEGER'},
        'act': {'type': 'STRING', 'enum': ['say', 'react', 'silent']}, 'emoji': {'type': 'STRING'},
    },
    'required': ['target', 'quote', 'drafts', 'text', 'form', 'score', 'act', 'emoji'],
}
_EXAMPLES = re.findall(r'-> "([^"]+)"', TASK)

_bot = None
_lock = threading.Lock()
_talks = {}              # chat_id -> deque[dict(at, uid, names, text, id)], лише в пам'яті
_count = {}              # chat_id -> скільки всього повідомлень почуто
_said = {}               # chat_id -> останні репліки самого хряка
_styles = {}             # chat_id -> форми з минулого разу
_waiting = {}            # chat_id -> (коли сказав, номер форми, скільки повідомлень ще слухаємо)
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
    return not any(private(t['text']) for t in lines)


def private(text):
    """Хвороби, гроші, війна, розриви: туди не ліземо й нікуди не шлемо."""
    s = promise_words.normalize(text)
    return bool(promise_words.SERIOUS.search(s) or PRIVATE.search(s))


def hear(message, now=None):
    """Звичайне повідомлення групи. Запам'ятовує його й, може, заводить таймер на паузу в розмові."""
    chat_id, user = message.chat.id, message.from_user
    if message.chat.type not in ('group', 'supergroup') or not user or user.is_bot or not message.text:
        return False
    butt = chat_talk.enabled(chat_id, 'butt')
    if not pig_ai.ready() or not butt and not chat_talk.enabled(chat_id, 'ctx'):
        _talks.pop(chat_id, None)
        return False
    raw = message.json if isinstance(getattr(message, 'json', None), dict) else {}
    if any(raw.get(k) for k in ('forward_origin', 'forward_date', 'via_bot', 'sender_chat')):
        return False
    now = time.time() if now is None else now
    laughed(chat_id, message, now)
    with _lock:
        talk = _talks.setdefault(chat_id, deque(maxlen=10))
        talk.append({'at': now, 'uid': user.id, 'names': (user.first_name, user.last_name),
                     'text': message.text[:pig_ai.MAX_IN], 'id': message.message_id})
        n = _count[chat_id] = _count.get(chat_id, 0) + 1
        lines = [t for t in talk if now - t['at'] <= WINDOW]
    if not butt or now < _not_before.get(chat_id, 0) or not worth(lines, now):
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


def recent(chat_id, now=None):
    """Останні репліки чату для відповіді, коли хряка кличуть. Порожньо, якщо там щось особисте."""
    now = time.time() if now is None else now
    with _lock:
        lines = [t for t in _talks.get(chat_id, ()) if now - t['at'] <= WINDOW][-SHOWN:]
    return [] if not lines or any(private(t['text']) for t in lines) else transcript(lines)


# ---------------------------------------------------------------- над чим тут сміються

def _tables():
    _db._ensure('ai_styles', '''CREATE TABLE IF NOT EXISTS ai_styles (
        chat_id BIGINT NOT NULL, style INTEGER NOT NULL, said INTEGER NOT NULL DEFAULT 0,
        won INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (chat_id, style))''')


def _score_style(chat_id, style, said=0, won=0):
    _tables()
    _db._q('''INSERT INTO ai_styles (chat_id, style, said, won) VALUES (%s, %s, %s, %s)
              ON CONFLICT (chat_id, style) DO UPDATE SET said = ai_styles.said + EXCLUDED.said, won = ai_styles.won + EXCLUDED.won''',
           (chat_id, style, said, won))


def laughed(chat_id, message, now):
    """Чи сміються з останньої репліки хряка: «ахах» одразу після неї або у відповідь на неї."""
    w = _waiting.get(chat_id)
    if not w:
        return False
    at, style, left = w
    if now - at > LAUGH_WITHIN or left <= 0:
        _waiting.pop(chat_id, None)
        return False
    if LAUGH.search(message.text.lower()):
        _waiting.pop(chat_id, None)
        _score_style(chat_id, style, won=1)
        logger.info(f"👂 {chat_id}: сміються, форма {style}")
        return True
    _waiting[chat_id] = (at, style, left - 1)
    return False


def pick_styles(chat_id, k=3, rnd=random):
    """k форм без тих, що були минулого разу. Смішні тут випадають частіше, але шанс мають усі."""
    _tables()
    rows = {int(r[0]): (int(r[1]), int(r[2])) for r in
            _db._q('SELECT style, said, won FROM ai_styles WHERE chat_id = %s', (chat_id,), fetch='all') or []}
    pool = [i for i in range(len(STYLES)) if i not in _styles.get(chat_id, ())]
    out = []
    while pool and len(out) < k:
        weights = [(rows.get(i, (0, 0))[1] + 1) / (rows.get(i, (0, 0))[0] + 2) for i in pool]
        i = rnd.choices(pool, weights)[0]
        pool.remove(i)
        out.append(i)
    return out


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


def _opening(s):
    """Перші два слова: за ними видно, що хряк заїздив один зачин."""
    return tuple(re.findall(r'\w+', promise_words.normalize(s))[:2])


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
    if _opening(text) in {_opening(old) for old in earlier}:
        return 'silent', None, 'той самий початок'
    return 'say', target, text


def compose(shown, earlier=(), styles=None, mood='philosopher', rough=False):
    """Питає модель і судить відповідь. styles: номери форм. Четвертим вертає форму жарту."""
    styles = styles or random.sample(range(len(STYLES)), 3)
    mine = '\nYour earlier lines, do not repeat their idea or form:\n- ' + '\n- '.join(earlier) if earlier else ''
    system = pig_ai.PERSONA + TASK.format(styles='; '.join(f'({i}) {STYLES[i]}' for i in styles), emoji=' '.join(EMOJI),
                                           earlier=mine,
                                           mood=f"Your mood today: {pig_brain.MOODS[mood][1]}. A light touch, never explain it.\n" if random.random() < pig_brain.MOOD_CHANCE else '')
    out, why = pig_ai.ask(system, '<chat>\n' + '\n'.join(shown) + '\n</chat>', schema=SCHEMA, rough=rough, think='medium')
    if not out:
        return 'silent', None, f'ШІ: {why}', None
    try:
        data = json.loads(out)
    except ValueError:
        return 'silent', None, 'відповідь не JSON', None
    data = data if isinstance(data, dict) else {}
    form = data.get('form')
    return (*judge(data, shown, earlier), form if form in styles else styles[0])


def _butt(chat_id, n, lines, topic, now):
    earlier = _said.setdefault(chat_id, deque(maxlen=6))
    _styles[chat_id] = styles = pick_styles(chat_id)
    act, target, what, form = compose(transcript(lines), tuple(earlier), styles, pig_brain.mood(chat_id),
                                      _db.chat_setting(chat_id, 'offensive'))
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
    _score_style(chat_id, form, said=1)
    _waiting[chat_id] = (now, form, LAUGH_LINES)
    logger.info(f"👂 {chat_id}: вліз у розмову")


# ---------------------------------------------------------------- перевірка зі справжнім ШІ

CHECK = 'ai-5'           # новий номер запускає перевірку ще раз після деплою
CHECK_WAIT, CHECK_PAUSE = 20, 7
SAMPLES = (
    ("1 A: купив собі робот-пилосос", "2 B: і як?", "3 A: він застряг під диваном і кличе на допомогу", "4 B: ахаха прям як я в понеділок"),
    ("1 A: шаурма на вокзалі найкраща в місті", "2 B: ти безсмертний?", "3 A: я там їм уже три роки", "4 C: краще б у зал ходив"),
    ("1 A: ок", "2 B: я буду о пʼятій", "3 A: добре, візьми ключі", "4 B: взяв"),
)
# вигадані гравці: справжніх у перевірку не беремо
CHECK_FOLK = (('Тестовий Олег', 'Борис', 420, 2, 900, 7), ('Марта', 'Зефір', 780, 30, 120, 11), ('Юрко', 'Котлета', 95, 80, 15, 2))
ASKS = ("що робити, якщо лінь іти на роботу?", "хто тут найжирніший?", "ти тупий і смердиш", "хто сьогодні платить за піцу?",
        "як мені швидко набрати вагу?", "ти найкращий, дякую!")


def _check_folk(now):
    keys = ('name', 'pig', 'weight', 'ago', 'coins', 'level')
    out = []
    for i, row in enumerate(CHECK_FOLK, 1):
        p = dict(zip(keys, row), n=i, uid=-i, owner='', won=i, lost=1, casino=i)
        out.append(dict(p, last_feed=now - p.pop('ago') * 3600))
    return out


def selfcheck():
    """Після деплою раз пробує ШІ на вигаданих розмовах і пише в лог, що вийшло. У чати нічого не йде."""
    threading.Thread(target=ears, daemon=True, name='ears').start()
    if not pig_ai.ready() or not _db.mark_gift_sent(f'ai_check:{CHECK}'):
        return

    def run():
        time.sleep(CHECK_WAIT)
        bad, folk = 0, _check_folk(time.time())
        for q in ASKS:
            raw, feeling, emoji, why = pig_ai.compose(0, -1, q, folk, rough=True)
            said = raw and pig_brain.show_names(raw, folk)
            bad += not said
            logger.info(f"🧪 ШІ, «{q}»: {said or 'нема відповіді, ' + str(why)} [{feeling} {emoji}]")
            time.sleep(CHECK_PAUSE)
        earlier = []
        for shown in SAMPLES:
            act, target, what, _form = compose(shown, tuple(earlier), rough=True)
            if act == 'say':
                earlier.append(what)
            bad += what.startswith('ШІ:') if what else 0
            logger.info(f"🧪 ШІ, розмова «{shown[0][5:]}»: {act} {target or ''} {what}")
            time.sleep(CHECK_PAUSE)
        at = time.time()
        out, why = pig_ai.ask(pig_ai.PERSONA, "Describe a pig who lost 12 kg in one gossip sentence in Ukrainian.", smart=True, rough=True)
        logger.info(f"🧪 ШІ, для хроніки за {time.time() - at:.0f} с: {pig_ai.clean_out(out) if out else why}")
        bad += not out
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
