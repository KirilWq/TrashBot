"""
📰 Хроніка свинарника: раз на день, ввечері, жовта преса про те, що сталось у грі цього чату.

- Щодня інший жанр: кримінал, спорт, погода, серіал. Пише розумніша модель, якщо Google її ще дає.
- Факти лише з бази: порівнюємо кожного хряка й лічильники гравця з тим, що було в минулому випуску
  (таблиця chronicle_marks). Нічого не сталось, то й випуску нема.
- Модель отримує факти з номерами замість імен: {1}, {2}. Імена підставляємо в себе, вже після відповіді.
- Відповідь перевіряємо: чужих номерів і чисел, яких нема у фактах, бути не може. Інакше, або якщо
  ШІ недоступний, виходить простий випуск із готових фраз.
"""
import logging
import random
import re
import time

import chat_talk
import db as _db
import i18n
from i18n import no_translate
import pig_ai
import update_posts

logger = logging.getLogger(__name__)

HOUR, MINUTE, WINDOW = 20, 30, 3600     # виходить о 20:30, запізнитись може на годину
MIN_FACTS, MAX_FACTS = 2, 5
LANG_NAME = {'uk': 'Ukrainian', 'en': 'English', 'ru': 'Russian'}

TITLES = {'uk': "📰 Хроніка свинарника", 'en': "📰 Barn Chronicle", 'ru': "📰 Хроника свинарника"}
# Готові фрази: коли ШІ нема. {p} це хряк і хазяїн, {n} число, {w} вага
GENRES = (
    ({'uk': "кримінал", 'en': "crime desk", 'ru': "криминал"}, "a crime report: suspects, evidence, the investigation is stuck in mud"),
    ({'uk': "спорт", 'en': "sports", 'ru': "спорт"}, "an overexcited sports broadcast from the barn arena"),
    ({'uk': "прогноз погоди", 'en': "weather", 'ru': "прогноз погоды"}, "a weather forecast where every fact is a front, a storm or a pressure change"),
    ({'uk': "серіал, нова серія", 'en': "soap opera, new episode", 'ru': "сериал, новая серия"}, "a teaser for tonight's episode of a melodramatic soap opera"),
    ({'uk': "світське життя", 'en': "high society", 'ru': "светская жизнь"}, "a snobbish high-society column about barn aristocracy"),
    ({'uk': "дика природа", 'en': "wildlife", 'ru': "дикая природа"}, "a whispering wildlife documentary narrator watching pigs"),
    ({'uk': "економіка", 'en': "economy", 'ru': "экономика"}, "a panicking market report where kilograms and coins are the stock exchange"),
    ({'uk': "скарги мешканців", 'en': "residents' complaints", 'ru': "жалобы жильцов"}, "petty complaints from barn residents to the management"),
)
LINES = {
    'down': {'uk': ("{p} схуд на {n} кг. Каже, що так і було задумано.", "Мінус {n} кг за {p}. Корито в шоці."),
             'en': ("{p} lost {n} kg. Claims it was the plan all along.", "{p} is down {n} kg. The trough is in shock."),
             'ru': ("{p} похудел на {n} кг. Говорит, так и задумано.", "{p}: минус {n} кг. Корыто в шоке.")},
    'up': {'uk': ("{p} від'ївся на {n} кг і вже важить {w} кг. Двері хліва просять пощади.",),
           'en': ("{p} put on {n} kg and now weighs {w} kg. The barn door begs for mercy.",),
           'ru': ("{p} отъелся на {n} кг и весит уже {w} кг. Дверь хлева просит пощады.",)},
    'casino': {'uk': ("{p} програє в казино. Разів за випуск: {n}. Казино дякує за ремонт.",),
               'en': ("{p} keeps losing at the casino. Count for this issue: {n}. The casino says thanks for the new roof.",),
               'ru': ("{p} проигрывает в казино. Раз за выпуск: {n}. Казино благодарит за ремонт.",)},
    'luck': {'uk': ("{p} обніс казино. Виграшів: {n}. Охорона нервує.",),
             'en': ("{p} cleaned out the casino. Wins: {n}. Security is nervous.",),
             'ru': ("{p} обчистил казино. Выигрышей: {n}. Охрана нервничает.",)},
    'duel': {'uk': ("{p} тримає район. Перемог у дуелях: {n}.",),
             'en': ("{p} runs this yard. Duels won: {n}.",),
             'ru': ("{p} держит район. Побед в дуэлях: {n}.",)},
    'beaten': {'uk': ("{p} отримує по п'ятачку. Програних дуелей: {n}.",),
               'en': ("{p} takes it on the snout. Duels lost: {n}.",),
               'ru': ("{p} получает по пятачку. Проигранных дуэлей: {n}.",)},
    'boss': {'uk': ("{p} лупить боса, вже {n} урону. Бос пише скаргу.",),
             'en': ("{p} is beating up the boss, {n} damage so far. The boss is filing a complaint.",),
             'ru': ("{p} лупит босса, уже {n} урона. Босс пишет жалобу.",)},
    'kids': {'uk': ("{p} знову з приплодом. Малих за випуск: {n}. Пелюшки скінчились.",),
             'en': ("{p} has offspring again. Little ones this issue: {n}. The barn is out of nappies.",),
             'ru': ("{p} снова с приплодом. Малых за выпуск: {n}. Пелёнки кончились.",)},
    'hungry': {'uk': ("{p} сидить голодний. Днів без корму: {n}. Сусіди вже ховають взуття.",),
               'en': ("{p} is starving. Days without food: {n}. The neighbours are hiding their shoes.",),
               'ru': ("{p} сидит голодный. Дней без корма: {n}. Соседи уже прячут обувь.",)},
}
# Ті самі факти для моделі
FACTS = {
    'down': "pig {p} lost {n} kg", 'up': "pig {p} gained {n} kg and now weighs {w} kg",
    'casino': "the owner of pig {p} lost at the casino, times: {n}", 'luck': "the owner of pig {p} won at the casino, times: {n}",
    'duel': "pig {p} won duels, count: {n}", 'beaten': "pig {p} lost duels, count: {n}",
    'boss': "pig {p} dealt {n} damage to the boss", 'kids': "pig {p} became a parent, newborn piglets: {n}", 'hungry': "pig {p} has not been fed, days: {n}",
}
TASK = """You are now the editor of the barn's yellow press. Write today's issue in {lang}: two to four short sentences of gossip, under 500 characters,
in the tone of a trashy tabloid about pigs. Today's form: {genre}. One sharp image per pig, no filler. Use ONLY the facts below. Never add an event, a number, a reason presented as fact, or a person.
Pigs are given as tokens like {{1}}. Copy a token exactly wherever you mention that pig, and write it so the sentence works
when a name in the nominative case replaces it. Mention every token once. No headline, no list."""


def _tables():
    _db._ensure('chronicle_marks', '''CREATE TABLE IF NOT EXISTS chronicle_marks (
        chat_id BIGINT NOT NULL, user_id BIGINT NOT NULL, at BIGINT NOT NULL, weight BIGINT, duels_won BIGINT,
        duels_lost BIGINT, casino_wins BIGINT, casino_losses BIGINT, PRIMARY KEY (chat_id, user_id))''')


def _now_state(chat_id):
    rows = _db._q('''SELECT h.user_id, h.username, h.name, h.weight, h.last_feed, h.feed_count,
                            COALESCE(s.duels_won, 0), COALESCE(s.duels_lost, 0), COALESCE(s.casino_wins, 0), COALESCE(s.casino_losses, 0)
                     FROM hryaky h LEFT JOIN user_stats s ON s.user_id = h.user_id AND s.chat_id = h.chat_id
                     WHERE h.chat_id = %s AND h.user_id IS NOT NULL''', (chat_id,), fetch='all') or []
    keys = ('owner', 'name', 'weight', 'last_feed', 'feeds', 'duels_won', 'duels_lost', 'casino_wins', 'casino_losses')
    return {int(r[0]): dict(zip(keys, (r[1] or '', r[2] or 'Хряк', *(int(x or 0) for x in r[3:])))) for r in rows}


def _marks(chat_id):
    rows = _db._q('''SELECT user_id, at, weight, duels_won, duels_lost, casino_wins, casino_losses
                     FROM chronicle_marks WHERE chat_id = %s''', (chat_id,), fetch='all') or []
    keys = ('at', 'weight', 'duels_won', 'duels_lost', 'casino_wins', 'casino_losses')
    return {int(r[0]): dict(zip(keys, map(int, r[1:]))) for r in rows}


def _save_marks(chat_id, state, now):
    for uid, s in state.items():
        _db._q('''INSERT INTO chronicle_marks (chat_id, user_id, at, weight, duels_won, duels_lost, casino_wins, casino_losses)
                  VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                  ON CONFLICT (chat_id, user_id) DO UPDATE SET at = EXCLUDED.at, weight = EXCLUDED.weight,
                      duels_won = EXCLUDED.duels_won, duels_lost = EXCLUDED.duels_lost,
                      casino_wins = EXCLUDED.casino_wins, casino_losses = EXCLUDED.casino_losses''',
               (chat_id, uid, int(now), s['weight'], s['duels_won'], s['duels_lost'], s['casino_wins'], s['casino_losses']))


def facts(chat_id, state, marks, now):
    """[(вид, user_id, число)] від найцікавішого, по одному на вид. Порожньо, якщо нічого не сталось."""
    diff = {}
    for uid, s in state.items():
        old = marks.get(uid)
        if not old:
            continue
        diff[uid] = {k: s[k] - old[k] for k in ('weight', 'duels_won', 'duels_lost', 'casino_wins', 'casino_losses')}
    if not diff:
        return []
    since = min(m['at'] for m in marks.values())
    boss = {int(r[0]): int(r[1] or 0) for r in _db._q(
        '''SELECT user_id, SUM(damage_dealt) FROM boss_battle_participants WHERE chat_id = %s AND joined_at >= %s GROUP BY user_id''',
        (chat_id, since), fetch='all') or []}
    found = []

    def best(kind, table):
        table = {u: n for u, n in table.items() if u in diff and n > 0}
        if table:
            uid = max(table, key=lambda u: (table[u], -u))
            found.append((kind, uid, table[uid]))

    big = lambda uid: max(5, state[uid]['weight'] // 100)   # дрібниці на пів кіло не новина
    best('down', {u: -d['weight'] for u, d in diff.items() if -d['weight'] >= big(u)})
    best('casino', {u: d['casino_losses'] for u, d in diff.items()})
    best('luck', {u: d['casino_wins'] for u, d in diff.items()})
    best('duel', {u: d['duels_won'] for u, d in diff.items()})
    best('beaten', {u: d['duels_lost'] for u, d in diff.items()})
    best('up', {u: d['weight'] for u, d in diff.items() if d['weight'] >= big(u)})
    best('boss', boss)
    best('kids', {int(r[0]): int(r[1]) for r in _db._q(
        'SELECT user_id, COUNT(*) FROM children WHERE chat_id = %s AND born_at >= %s GROUP BY user_id',
        (chat_id, since), fetch='all') or [] if r[0]})
    if found:   # сам голод без подій не новина: інакше покинутий чат отримував би її щодня
        days = {u: int((now - s['last_feed']) // 86400) for u, s in state.items() if s['last_feed'] and s['feeds'] >= 3}
        best('hungry', {u: n for u, n in days.items() if 2 <= n <= 7})
    return found[:MAX_FACTS]


def _who(s):
    owner = s['owner'].lstrip('@')      # без @, щоб хроніка нікого не дзенькала
    return f"{s['name']} ({owner})" if owner else s['name']


def _simple(found, state, lang):
    return '\n\n'.join(random.choice(LINES[kind][lang]).format(p=_who(state[uid]), n=n, w=state[uid]['weight'])
                       for kind, uid, n in found)


def genre(chat_id, now):
    """Жанр на цей вечір: по колу, у кожного чату зі свого місця."""
    return GENRES[(chat_talk.kyiv(now).toordinal() + abs(chat_id)) % len(GENRES)]


def _written(chat_id, found, state, lang, style=GENRES[0]):
    """Випуск від ШІ або None, якщо його нема чи він щось вигадав."""
    if not pig_ai.ready() or not pig_ai.allowed(chat_id):
        return None
    ids = []
    for _k, uid, _n in found:
        if uid not in ids:
            ids.append(uid)
    token = {uid: '{%d}' % (i + 1) for i, uid in enumerate(ids)}
    lines = [FACTS[kind].format(p=token[uid], n=n, w=state[uid]['weight']) for kind, uid, n in found]
    out, _why = pig_ai.ask(pig_ai.PERSONA + TASK.format(lang=LANG_NAME[lang], genre=style[1]),
                            'Facts:\n- ' + '\n- '.join(lines), smart=True, rough=_db.chat_setting(chat_id, 'offensive'))
    text = check(out, lines, len(ids))
    if not text:
        return None
    for uid, tok in token.items():
        text = text.replace(tok, _who(state[uid]), 1).replace(tok, state[uid]['name'])
    return text


def check(out, lines, n_tokens):
    """Чистить текст моделі. None, якщо там зайвий номер або число, якого нема у фактах."""
    if not out or len(out) > 900:
        return None
    text = re.sub(r'\s*[—–]\s*', ', ', out.replace('**', '').strip())
    if pig_ai._LINK.search(text) or pig_ai._USER.search(text):
        return None
    tokens = re.findall(r'\{(\d+)\}', text)
    if set(tokens) != {str(i + 1) for i in range(n_tokens)}:
        return None
    rest = re.sub(r'\{\d+\}', ' ', text)
    if '{' in rest or '}' in rest:
        return None
    numbers = lambda s: set(re.findall(r'\d+', re.sub(r'(?<=\d)[ \u00a0,.](?=\d{3}(?!\d))', '', s)))
    known = numbers(re.sub(r'\{\d+\}', ' ', ' ; '.join(lines)))
    return text if numbers(rest) <= known else None


def issue(chat_id, now):
    """Текст випуску або None. Запам'ятовує, з чим порівнювати наступний."""
    _tables()
    state, marks = _now_state(chat_id), _marks(chat_id)
    if not state:
        return None
    found = facts(chat_id, state, marks, now)
    _save_marks(chat_id, state, now)
    if len(found) < MIN_FACTS:
        return None
    lang = chat_talk.chat_lang(chat_id)
    style = genre(chat_id, now)
    body = _written(chat_id, found, state, lang, style)
    if body:
        return f"{TITLES[lang]}: {style[0][lang]}\n\n{body}"
    return f"{TITLES[lang]}\n\n{_simple(found, state, lang)}"


def tick(now):
    d = chat_talk.kyiv(now)
    late = (d.hour * 60 + d.minute) * 60 + d.second - (HOUR * 60 + MINUTE) * 60
    if not 0 <= late < WINDOW or not chat_talk.awake(now):
        return
    update_posts.init_tables()
    for chat_id in update_posts.known_chats():
        if not chat_talk.enabled(chat_id, 'chronicle'):
            continue
        # один випуск на день, хоч би скільки копій бота працювало
        if not _db.claim_cooldown(0, chat_id, 'chronicle', 20 * 3600, int(now))[0]:
            continue
        try:
            text = issue(chat_id, now)
            if text and chat_talk.take_slot(chat_id, now):
                _bot.send_message(chat_id, no_translate(text))
                logger.info(f"📰 Хроніка в {chat_id}")
        except Exception as e:
            logger.warning(f"⚠️ Хроніка в {chat_id} не вийшла: {str(e)[:150]}")
            chat_talk.send_failed(chat_id, e)
    pig_ai.cleanup()


_bot = None


def setup(bot):
    global _bot
    _bot = bot
