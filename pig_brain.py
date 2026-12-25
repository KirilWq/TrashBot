"""
🧠 Що хряк знає й відчуває, коли відповідає через ШІ (pig_ai.py): гра, настрій, ставлення до людей, нитка розмови.

- Імена в Google не йдуть. Кожен гравець це номер: {1} людина, {1p} її хряк. Імена підставляємо в себе, вже у відповідь.
- Випадок чесний: монетку, кубик, відсоток і «хто сьогодні лох» тягне бот, модель лише жартує про результат.
- Настрій у кожного чату свій і міняється опівночі. Він рахується з дати, тож зберігати нема чого.
- Ставлення до людини це одне число від -10 до 10 (таблиця ai_bond). За що воно змінилось, ніде не записано.
- Нитка розмови: останні репліки між людьми й ботом. Лише ті, де зверталися до бота, лише в пам'яті, пів години.
"""
import logging
import random
import re
import time
from collections import deque

import chat_talk
import db as _db
import i18n

logger = logging.getLogger(__name__)

LANGS = i18n.LANGS
MAX_PEOPLE = 12
MOOD_CHANCE = 1 / 3     # настрій видно не в кожній відповіді, інакше всі жарти про одне
TURNS, TURN_TTL = 8, 30 * 60
BOND_MAX = 10
FORGET_DAYS = 60

# ---------------------------------------------------------------- настрій дня

# ключ: (як це видно в /mood, що чує модель)
MOODS = {
    'philosopher': ({'uk': "🧐 Сьогодні хряк філософ. Дивиться в корито й бачить у ньому вічність.",
                     'en': "🧐 The hog is a philosopher today. Stares into the trough and sees eternity.",
                     'ru': "🧐 Сегодня хряк философ. Смотрит в корыто и видит там вечность."},
                    "a drunk philosopher who finds deep meaning in slop and mud"),
    'hangover': ({'uk': "🥴 Сьогодні хряк після вчорашнього. Говори тихіше.",
                  'en': "🥴 The hog is recovering from last night. Keep it down.",
                  'ru': "🥴 Сегодня хряк после вчерашнего. Говори потише."},
                 "badly hungover, every word hurts, everything is too loud"),
    'romantic': ({'uk': "😍 Сьогодні хряк закоханий. У сусідську свиню, у борщ і трохи в тебе.",
                  'en': "😍 The hog is in love today. With the neighbour's sow, with soup and a bit with you.",
                  'ru': "😍 Сегодня хряк влюблён. В соседскую свинью, в борщ и немного в тебя."},
                 "hopelessly in love with the neighbour's sow and drags her into every answer"),
    'detective': ({'uk': "🕵 Сьогодні хряк детектив. Хтось зжер його обід, і підозрювані всі.",
                   'en': "🕵 The hog is a detective today. Somebody ate his lunch and everyone is a suspect.",
                   'ru': "🕵 Сегодня хряк детектив. Кто-то сожрал его обед, и под подозрением все."},
                  "a noir detective investigating who ate his lunch, suspicious of the person he talks to"),
    'boss': ({'uk': "💼 Сьогодні хряк бізнесмен. Продає повітря з хліва, перша партія вже поїхала.",
              'en': "💼 The hog is a businessman today. Sells barn air, the first batch has shipped.",
              'ru': "💼 Сегодня хряк бизнесмен. Продаёт воздух из хлева, первая партия уже уехала."},
             "a shady businessman who sees a deal in everything and offers terrible partnerships"),
    'granny': ({'uk': "👵 Сьогодні хряк буркотить, як баба на лавці. Усе не так, і шапку вдягни.",
                'en': "👵 The hog grumbles like a granny on a bench today. Everything is wrong, and wear a hat.",
                'ru': "👵 Сегодня хряк ворчит, как бабка на лавке. Всё не так, и шапку надень."},
               "an old village granny on a bench: gossip, omens, complaints, and have you eaten"),
    'gangster': ({'uk': "🕶 Сьогодні хряк тримає район. Район це калюжа за хлівом.",
                  'en': "🕶 The hog runs the neighbourhood today. The neighbourhood is the puddle behind the barn.",
                  'ru': "🕶 Сегодня хряк держит район. Район это лужа за хлевом."},
                 "a nineties gangster whose whole turf is one puddle, threatens softly and pathetically"),
    'commentator': ({'uk': "🎙 Сьогодні хряк коментує все підряд, ніби це фінал чемпіонату.",
                     'en': "🎙 The hog commentates on everything today as if it were a cup final.",
                     'ru': "🎙 Сегодня хряк комментирует всё подряд, будто это финал чемпионата."},
                    "an overexcited sports commentator calling the person's life like a cup final"),
    'diet': ({'uk': "🥦 Сьогодні хряк на дієті. Третя година без їжі, він злий на весь світ.",
              'en': "🥦 The hog is on a diet today. Three hours without food and he hates the world.",
              'ru': "🥦 Сегодня хряк на диете. Третий час без еды, он зол на весь мир."},
             "three hours into a diet, furious, every topic turns into food"),
    'poet': ({'uk': "🪶 Сьогодні хряк поет. Римує погано, зате з душею.",
              'en': "🪶 The hog is a poet today. Rhymes badly, but from the heart.",
              'ru': "🪶 Сегодня хряк поэт. Рифмует плохо, зато от души."},
             "a terrible proud poet, answers with a clumsy two-line rhyme when it fits"),
    'conspiracy': ({'uk': "👁 Сьогодні хряк знає правду. Корито прослуховують, ковбаса це змова.",
                    'en': "👁 The hog knows the truth today. The trough is bugged and sausage is a plot.",
                    'ru': "👁 Сегодня хряк знает правду. Корыто прослушивают, колбаса это заговор."},
                   "a harmless barn conspiracy nut: the trough is bugged, chickens are drones, sausage is a cover-up"),
    'king': ({'uk': "👑 Сьогодні хряк король. Говорить про себе «ми» і чекає на данину кашею.",
              'en': "👑 The hog is king today. Says “we” about himself and awaits tribute in porridge.",
              'ru': "👑 Сегодня хряк король. Говорит о себе «мы» и ждёт дань кашей."},
             "a pompous king of the barn who says 'we' and demands tribute in porridge"),
    'sleepy': ({'uk': "😴 Сьогодні хряк не виспався. Відповідає, бо ліньки мовчати.",
                'en': "😴 The hog did not sleep enough. Answers because silence takes effort too.",
                'ru': "😴 Сегодня хряк не выспался. Отвечает, потому что молчать тоже лень."},
               "half asleep and gloriously lazy, does the bare minimum and is proud of it"),
    'coach': ({'uk': "📣 Сьогодні хряк тренер успіху. Поради безплатні, шкода справжня.",
               'en': "📣 The hog is a success coach today. The advice is free, the damage is real.",
               'ru': "📣 Сегодня хряк тренер успеха. Советы бесплатные, вред настоящий."},
              "a fake success coach whose motivational advice is always about lying in mud"),
}
_MOOD_KEYS = tuple(MOODS)


def mood(chat_id, day=None):
    """Ключ настрою на цей день. Два дні поспіль той самий не випадає."""
    day = day or _db._kyiv_day()
    y, m, d = map(int, day.split('-'))
    from datetime import date
    n = date(y, m, d).toordinal()
    order = list(_MOOD_KEYS)
    lap, i = divmod(n, len(order))
    rnd = random.Random(f'{chat_id}:{lap}')
    rnd.shuffle(order)
    if i < 2:       # стик двох кіл: перший настрій кола не повторює останній попереднього
        prev = list(_MOOD_KEYS)
        random.Random(f'{chat_id}:{lap - 1}').shuffle(prev)
        if prev[-1] == order[0]:
            order[0], order[1] = order[1], order[0]
    return order[i]


# ---------------------------------------------------------------- ставлення до людей

BONDS = (       # (від якого числа, що видно в /mood, що чує модель)
    (6, {'uk': "🤝 Ти для нього свій. Поділиться останнім жолудем, якщо не встигне з'їсти.",
         'en': "🤝 You are family. He'd share his last acorn, unless he eats it first.",
         'ru': "🤝 Ты для него свой. Поделится последним жёлудем, если не успеет съесть."},
     "is your best mate in this chat: you are openly on their side and tease them like a brother"),
    (2, {'uk': "🙂 Ти йому подобаєшся. Поки що.", 'en': "🙂 He likes you. So far.", 'ru': "🙂 Ты ему нравишься. Пока что."},
     "has been nice to you: you like them, a bit warmer than usual"),
    (-1, {'uk': "😐 Він до тебе придивляється.", 'en': "😐 He is still sizing you up.", 'ru': "😐 Он к тебе присматривается."},
     "is an ordinary acquaintance"),
    (-5, {'uk': "😒 Він на тебе дметься. Скажи йому щось хороше.", 'en': "😒 He is sulking at you. Say something nice to him.",
          'ru': "😒 Он на тебя дуется. Скажи ему что-нибудь хорошее."},
     "has been rude to you lately: you sulk, remind them of it in a petty way, but still answer"),
    (-BOND_MAX, {'uk': "😤 Ти в нього в чорному списку. Список на стіні хліва, вугіллям.",
                 'en': "😤 You are on his blacklist. It hangs on the barn wall, written in coal.",
                 'ru': "😤 Ты у него в чёрном списке. Список на стене хлева, углём."},
     "is your sworn enemy number one: theatrical petty revenge in every answer, yet you do answer the question"),
)


def _tables():
    _db._ensure('ai_bond', '''CREATE TABLE IF NOT EXISTS ai_bond (
        chat_id BIGINT NOT NULL, user_id BIGINT NOT NULL, score INTEGER NOT NULL DEFAULT 0,
        talks INTEGER NOT NULL DEFAULT 0, at BIGINT NOT NULL, PRIMARY KEY (chat_id, user_id))''')


def _faded(score, at, now):
    """Образи й дружба вивітрюються: на один бал за добу тиші."""
    days = max(0, int(now - at) // 86400)
    return max(0, score - days) if score > 0 else min(0, score + days)


def bond(chat_id, user_id, now=None):
    """(число, скільки разів говорили)."""
    _tables()
    row = _db._q('SELECT score, talks, at FROM ai_bond WHERE chat_id = %s AND user_id = %s', (chat_id, user_id), fetch='one')
    return (_faded(int(row[0]), int(row[2]), now or time.time()), int(row[1])) if row else (0, 0)


def feel(chat_id, user_id, delta, now=None):
    """Людина була мила (+) чи груба (-). За раз не більше двох балів."""
    now = int(now or time.time())
    score, _talks = bond(chat_id, user_id, now)
    score = max(-BOND_MAX, min(BOND_MAX, score + max(-2, min(2, int(delta)))))
    _db._q('''INSERT INTO ai_bond (chat_id, user_id, score, talks, at) VALUES (%s, %s, %s, 1, %s)
              ON CONFLICT (chat_id, user_id) DO UPDATE SET score = EXCLUDED.score, talks = ai_bond.talks + 1, at = EXCLUDED.at''',
           (chat_id, user_id, score, now))
    return score


def _bond_row(score):
    return next(b for b in BONDS if score >= b[0])


def cleanup(now=None):
    _tables()
    _db._q('DELETE FROM ai_bond WHERE at < %s', (int(now or time.time()) - FORGET_DAYS * 86400,))


# ---------------------------------------------------------------- гравці: номери замість імен

_seen = {}               # (chat_id, user_id) -> ім'я з Telegram, лише в пам'яті
_COMMON = {'хряк', 'свиня', 'свин', 'сало', 'бекон', 'порося', 'кабан', 'бот', 'pig', 'hog', 'bacon', 'свинья', 'поросёнок'}


def saw(chat_id, user):
    """Запам'ятовує, як людину звати, щоб потім назвати її у відповіді."""
    name = _plain(getattr(user, 'first_name', '') or '')
    if name:
        _seen[(chat_id, user.id)] = name
        while len(_seen) > 2000:
            _seen.pop(next(iter(_seen)))


def _plain(s):
    """Ім'я без @, посилань і фігурних дужок: нікого не дзенькаємо й нічого не ламаємо."""
    return re.sub(r'(?:https?://|t\.me/)\S*|[@{}<>\n]', '', s or '').strip()[:32]


def people(chat_id, user_id):
    """Гравці чату, перший завжди той, хто говорить. Лише числа з гри, а імена окремо."""
    rows = _db._q('''SELECT h.user_id, h.username, h.name, h.weight, h.last_feed, COALESCE(c.coins, 0), COALESCE(c.level, 1),
                            COALESCE(s.duels_won, 0), COALESCE(s.duels_lost, 0), COALESCE(s.casino_losses, 0)
                     FROM hryaky h LEFT JOIN user_currencies c ON c.user_id = h.user_id AND c.chat_id = h.chat_id
                     LEFT JOIN user_stats s ON s.user_id = h.user_id AND s.chat_id = h.chat_id
                     WHERE h.chat_id = %s AND h.user_id IS NOT NULL ORDER BY (h.user_id = %s) DESC, h.last_feed DESC NULLS LAST LIMIT %s''',
                  (chat_id, user_id, MAX_PEOPLE), fetch='all') or []
    keys = ('uid', 'owner', 'pig', 'weight', 'last_feed', 'coins', 'level', 'won', 'lost', 'casino')
    out = [dict(zip(keys, (int(r[0]), r[1] or '', r[2] or '', *(int(x or 0) for x in r[3:])))) for r in rows]
    if not out or out[0]['uid'] != user_id:
        out.insert(0, {'uid': user_id, 'owner': '', 'pig': '', 'weight': None})
    for i, p in enumerate(out, 1):
        p['n'] = i
        p['name'] = _seen.get((chat_id, p['uid'])) or _plain(p['owner']) or _plain(p['pig']) or '???'
        p['pig'] = _plain(p['pig'])
    return out


def hide_names(text, folk):
    """Імена й клички гравців у тексті стають їхніми номерами."""
    text = text.replace('{', '(').replace('}', ')')
    pairs = [(v, '{%d}' % p['n']) for p in folk for v in {p['name'], _plain(p['owner'])}] + [(p['pig'], '{%dp}' % p['n']) for p in folk]
    for name, token in sorted(pairs, key=lambda x: -len(x[0])):
        if len(name) < 2 or name.lower() in _COMMON or name == '???':
            continue
        text = re.sub(r'(?<![\w{])@?' + re.escape(name) + r'(?!\w)', token, text, flags=re.I)
        if len(name) >= 4 and name[0].isalpha():      # «Бориса», «Зефіру»: лише з великої літери, щоб не чіпати звичайних слів
            stem = name[0].upper() + (name[1:-1] if name[-1].lower() in 'аяоейьіиy' else name[1:])
            text = re.sub(r'(?<![\w{])' + re.escape(stem) + r'\w{1,3}(?!\w)', token, text)
    return text


_TOKEN = re.compile(r'\{\s*(\d+)\s*(p?)\s*\}', re.I)


def show_names(text, folk):
    """Номери у відповіді моделі знову стають іменами. None, якщо номера нема."""
    by = {p['n']: p for p in folk}
    lost = []

    def put(m):
        p = by.get(int(m.group(1)))
        if not p:
            lost.append(m.group(0))
            return ''
        return (p['pig'] or p['name']) if m.group(2) else p['name']

    text = _TOKEN.sub(put, text)
    return None if lost or '{' in text or '}' in text else text


# ---------------------------------------------------------------- що модель знає

_GAME = re.compile(r"хряк|свин|кабан|ваг[аиіу]|важ|\bкг\b|кіло|топ|монет|грош|бабк|баланс|рівен|рівн|левел|лвл|товст|жирн|худ|голод|корм|году|"
                   r"бос|дуел|казино|квест|команд|скін|діт|рейд|мандр|хлів|корит|гільд|нагород|хто|кого|кому|чий|порівня|"
                   r"вес|деньг|уров|толст|кормит|кто|чей|сравни|pig|weigh|coin|level|fat|who|hungry|boss|duel", re.I)
_HOWTO = re.compile(r"як(?!що)|що (?:тут|мені|можна|робити|вмієш|ти)|шо (?:тут|можна|робити|вмієш)|де |навіщо|команд|можна|гра|допомо|вмієш|"
                    r"как|что (?:тут|мне|можно|делать|умеешь)|где|помог|игр|how|what can|where|help|command", re.I)

# «хто сьогодні платить?»: обрати треба жеребом. «хто найжирніший?» сюди не входить, там відповідь у числах
_PICK = re.compile(r"(?<!\w)(?:хто|кого|кому|кто|who)(?!\w)(?!.*(?:най|сам(?:ий|ый|ая|а)\b|більш|больше|\w+est\b|most))", re.I | re.S)

_commands = {}           # команда -> опис, з /help


def set_commands(sections):
    """Розділи /help: звідси модель знає команди, і лише ці може радити."""
    _commands.clear()
    for _key, _title, cmds in sections:
        for cmd, desc in cmds:
            _commands.setdefault(cmd, desc)


def fix_commands(text):
    """Вигадану команду міняє на /help."""
    def one(m):
        return m.group(0) if m.group(1).lower() in _commands else '/help'
    return re.sub(r'(?<![\w/:.])/([A-Za-z][A-Za-z0-9_]+)', one, text)


def _about(p, now):
    if p.get('weight') is None:
        return "{%d} has no pig yet, gets one with /grow" % p['n']
    ago = int((now - p['last_feed']) // 3600) if p['last_feed'] else None
    fed = 'never fed' if ago is None else 'fed less than an hour ago' if ago < 1 else f'fed {ago} h ago' if ago < 72 else f'not fed for {ago // 24} days'
    return ("{%d} owns pig {%dp}: %d kg, %s; level %d, %d coins, duels %d won %d lost, casino losses %d"
            % (p['n'], p['n'], p['weight'], fed, p['level'], p['coins'], p['won'], p['lost'], p['casino']))


def _can_do(user_id, chat_id, has_pig):
    """Що хряк може просто зараз, те саме, що /now."""
    if not has_pig:
        return []
    try:
        import idle
        hryak = idle._get_hryak(user_id, chat_id) if idle._get_hryak else None
        return [line for ready, line, _b in idle.things(user_id, chat_id, hryak) if ready] if hryak else []
    except Exception as e:
        logger.info(f"🧠 /now для ШІ не вийшов: {type(e).__name__}")
        return []


def luck(rnd=random):
    """Випадок тягне бот: модель на прохання «обери» завжди називає те саме."""
    return (f"coin: {rnd.choice(('heads', 'tails'))}; dice: {rnd.randint(1, 6)}; percent: {rnd.randint(0, 100)}; "
            f"if they give options, take of two the {('1st', '2nd')[rnd.randrange(2)]}, of three number {rnd.randint(1, 3)}, "
            f"of four number {rnd.randint(1, 4)}, of five or more number {rnd.randint(1, 5)}")


_WEEKDAYS = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')


def knowledge(chat_id, user_id, text, folk, now=None):
    """Довідка для моделі: число, настрій, ставлення, гра. Без жодного імені."""
    now = now or time.time()
    d = chat_talk.kyiv(now)
    score, talks = bond(chat_id, user_id, now)
    me = folk[0]
    out = [f"Now: {_WEEKDAYS[d.weekday()]} {d:%d.%m.%Y %H:%M}, Kyiv.",
           "The person talking to you is {1}. {1} " + ("is new to you, sniff them" if talks < 2 else _bond_row(score)[2]) + ".",
           "Luck, already drawn by the barn: " + luck() + "."]
    if len(folk) > 1 and _PICK.search(text):
        out.append("If they want you to pick a person, the lot fell on {%d}: name that token." % random.choice(folk)['n'])
    if random.random() < MOOD_CHANCE:
        out.insert(1, f"Your mood today: {MOODS[mood(chat_id, d.strftime('%Y-%m-%d'))][1]}. A light touch in the voice; the joke is still about their words.")
    game = bool(_GAME.search(text) or _TOKEN.search(text))
    out.append("Game facts: " + _about(me, now) + ".")
    if game:
        rest = [p for p in folk[1:] if p.get('weight') is not None]
        out += ["- " + _about(p, now) for p in rest]
        ranked = sorted((p for p in folk if p.get('weight') is not None), key=lambda p: -p['weight'])
        if len(ranked) > 1:
            out.append("Heaviest first: " + ', '.join('{%dp} of {%d}' % (p['n'], p['n']) for p in ranked))
        try:
            boss = _db.get_active_boss()
            if boss:
                out.append(f"Boss alive: level {int(boss['level'])}, {int(boss['health'])} of {int(boss['max_health'])} health, hit it with /boss attack.")
        except Exception:
            pass
    if game or _HOWTO.search(text):
        ready = _can_do(user_id, chat_id, me.get('weight') is not None)
        if ready:
            out.append("{1} can do right now: " + '; '.join(ready))
        out.append("Real commands (in Ukrainian), the only ones that exist: " + '; '.join(f'/{c} {t}' for c, t in _commands.items()))
    return '\n'.join(out)


# ---------------------------------------------------------------- нитка розмови

_turns = {}              # chat_id -> deque[(коли, хто або None для бота, готовий рядок)]


def remember(chat_id, user_id, line, now=None):
    """line без імен: або вже почищений текст людини, або репліка бота з номерами. Номери тримаємо як id людей."""
    _turns.setdefault(chat_id, deque(maxlen=TURNS)).append((now or time.time(), user_id, line))
    while len(_turns) > 500:
        _turns.pop(next(iter(_turns)))


def freeze(text, folk):
    """{2p} -> {u123p}: номери щоразу інші, а id людини той самий."""
    ids = {p['n']: p['uid'] for p in folk}
    return _TOKEN.sub(lambda m: '{u%d%s}' % (ids.get(int(m.group(1)), 0), m.group(2)), text)


def _thaw(text, folk):
    ns = {p['uid']: p['n'] for p in folk}
    return re.sub(r'\{u(-?\d+)(p?)\}', lambda m: '{%d%s}' % (ns[int(m.group(1))], m.group(2)) if int(m.group(1)) in ns else '[someone]', text)


def talk(chat_id, folk, now=None):
    """Попередні репліки рядками: «{1}: ...», «You: ...»."""
    now = now or time.time()
    ns = {p['uid']: '{%d}' % p['n'] for p in folk}
    return [f"{'You' if uid is None else ns.get(uid, '[someone]')}: {_thaw(line, folk)}"
            for at, uid, line in _turns.get(chat_id, ()) if now - at <= TURN_TTL]


def forget(chat_id):
    _turns.pop(chat_id, None)


# ---------------------------------------------------------------- /mood

MOOD_TEXT = {
    'you': {'uk': "До тебе", 'en': "About you", 'ru': "К тебе"},
    'new': {'uk': "👃 Ще не знайомі. Напиши «бот, привіт».", 'en': "👃 You haven't met. Write “bot, hi”.", 'ru': "👃 Ещё не знакомы. Напиши «бот, привет»."},
    'best': {'uk': "🤝 Улюбленець", 'en': "🤝 Favourite", 'ru': "🤝 Любимчик"},
    'worst': {'uk': "😤 Ворог хліва", 'en': "😤 Enemy of the barn", 'ru': "😤 Враг хлева"},
    'tip': {'uk': "Настрій міняється опівночі, а ставлення від того, як ти з ним говориш.",
            'en': "The mood changes at midnight. How he treats you depends on how you talk to him.",
            'ru': "Настроение меняется в полночь, а отношение от того, как ты с ним говоришь."},
    'off': {'uk': "Зараз хряк лише рохкає: відповіді через ШІ вимкнено.", 'en': "The hog only grunts for now: AI replies are off.",
            'ru': "Сейчас хряк только хрюкает: ответы через ИИ выключены."},
}


def mood_view(chat_id, user_id, lang, talking=True, now=None):
    now = now or time.time()
    if lang not in LANGS:
        lang = i18n.DEFAULT_LANG
    t = lambda key: MOOD_TEXT[key][lang]
    lines = [MOODS[mood(chat_id, chat_talk.kyiv(now).strftime('%Y-%m-%d'))][0][lang]]
    if not talking:
        return lines[0] + '\n\n' + t('off')
    score, talks = bond(chat_id, user_id, now)
    lines.append(f"{t('you')}: " + (_bond_row(score)[1][lang] if talks else t('new')))
    if chat_id < 0:
        rows = _db._q('''SELECT b.user_id, b.score, b.at, h.username FROM ai_bond b
                         LEFT JOIN hryaky h ON h.user_id = b.user_id AND h.chat_id = b.chat_id WHERE b.chat_id = %s''', (chat_id,), fetch='all') or []
        now_scores = sorted((_faded(int(r[1]), int(r[2]), now), _seen.get((chat_id, int(r[0]))) or _plain(r[3] or '')) for r in rows)
        now_scores = [x for x in now_scores if x[1]]
        both = []
        if now_scores and now_scores[-1][0] >= 2:
            both.append(f"{t('best')}: {now_scores[-1][1]}")
        if now_scores and now_scores[0][0] <= -2:
            both.append(f"{t('worst')}: {now_scores[0][1]}")
        if both:
            lines.append('\n'.join(both))
    lines.append(t('tip'))
    return '\n\n'.join(lines)
