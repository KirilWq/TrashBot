"""
🎉 Короткі ігри на кілька людей у чаті: /bomb і /rat.

/bomb, «Гнойова бомба» (2–8 гравців): лантух із гноєм ходить по колу, тримач кидає його
кнопкою далі, а в випадкову мить лантух рве. Хто тримав, той вилетів. Останній сухий виграв.

/rat, «Щур у хліві» (3–10 гравців): усі знають таємне слово, крім одного щура. По черзі
кидають натяки, потім голосують. Спійманий щур має одну спробу вгадати слово.

Як це працює:
- Увесь стан гри лежить у таблиці party_games (один рядок на чат), у пам'яті нічого важливого нема.
- Кнопки лише міняють рядок у базі. Повідомлення шле й редагує тільки потік гри (_run),
  тож натискання підряд зливаються в одне редагування і ліміти Telegram не страждають.
- Кожна зміна рядка перевіряє version: дві копії бота під час деплою не зроблять один крок двічі.
- Після перезапуску resume() піднімає незакінчені ігри, і раунд триває з того ж місця.
- Монети за перемогу гравець отримує до PAID_PER_DAY разів на добу в усіх чатах разом.
- Нагорода росте з рівнем самого переможця (не середнім у грі: інакше новачкам вигідно
  підсідати до прокачаних, а прокачаним невигідно грати з новачками).
"""
import json
import logging
import random
import threading
import time

from telebot import types

import db as _db
import i18n
from i18n import no_translate
from party_words import THEMES

logger = logging.getLogger(__name__)

COOLDOWN = 600           # пауза між іграми одного виду в чаті
RETRY_AFTER = 120        # якщо гравців не набралось, можна спробувати раніше
PAID_PER_DAY = 3         # скільки перемог на добу оплачується монетами
STALE_AFTER = 900        # гру, покинуту довше, після перезапуску не продовжуємо
RESUME_GRACE = 15        # скільки секунд дати гравцям після перезапуску
DRAW_PAUSE = 0.8         # найменша пауза між редагуваннями одного повідомлення

LEVEL_PERCENT = 5        # +5% до нагороди за кожен рівень, як у пачках монет за зірки...
LEVEL_MAX_TIMES = 3      # ...але не більше ніж утричі (з 41-го рівня), щоб гра не стала фермою

BOMB_FUSE = (12, 30)     # лантух рве через стільки секунд від початку раунду
BOMB_STICKY = 3          # стільки секунд його не можна кинути далі
BOMB_COINS = 10          # монет за кожного, хто вилетів

RAT_TALK = 150
RAT_VOTE = 45
RAT_GUESS = 25
RAT_OPTIONS = 6
RAT_COINS = 30           # щуру за перемогу
HOG_COINS = 15           # кожному, хто голосував проти щура і мав рацію

GAMES = {   # join: скільки секунд збираємо гравців, gather: те саме словами
    'bomb': {'min': 2, 'max': 8, 'join': 60, 'gather': "Збираємось 60 секунд.", 'title': "💩 Гнойова бомба",
             'need': "Треба від 2 до 8 гравців.", 'few': "Не набралось людей: треба хоча б 2."},
    'rat': {'min': 3, 'max': 10, 'join': 300, 'gather': "Збираємось 5 хвилин.", 'title': "🐀 Щур у хліві",
            'need': "Треба від 3 до 10 гравців.", 'few': "Не набралось людей: треба хоча б 3."},
}

BOOMS = (
    "тепер пахне, як хлів у липні",
    "по вуха в гної і чомусь усміхається",
    "відмивається зі шланга за сараєм",
    "ловить усе обличчям",
    "сьогодні спить надворі",
    "просирає свій шанс, буквально",
    "стає найкращим добривом у селі",
)

GONE = "Ця гра вже скінчилась."

_bot = None
_threads = {}            # chat_id -> (game_id, Event)
_lock = threading.Lock()


# ---------------------------------------------------------------- база даних

def _tables():
    _db._ensure('party_games', '''CREATE TABLE IF NOT EXISTS party_games (
        chat_id BIGINT PRIMARY KEY, game_id BIGINT NOT NULL, kind TEXT NOT NULL, phase TEXT NOT NULL,
        state TEXT NOT NULL, next_at DOUBLE PRECISION NOT NULL, version INTEGER NOT NULL DEFAULT 0,
        updated_at DOUBLE PRECISION NOT NULL)''')
    _db._ensure('party_paid', '''CREATE TABLE IF NOT EXISTS party_paid (
        user_id BIGINT NOT NULL, day TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY (user_id, day))''')


_COLS = 'chat_id, game_id, kind, phase, state, next_at, version, updated_at'


def _game(row):
    return {'chat_id': int(row[0]), 'id': int(row[1]), 'kind': row[2], 'phase': row[3], 'st': json.loads(row[4]),
            'next_at': float(row[5]), 'version': int(row[6]), 'updated_at': float(row[7])}


def load(chat_id):
    _tables()
    row = _db._q(f'SELECT {_COLS} FROM party_games WHERE chat_id = %s', (chat_id,), fetch='one')
    return _game(row) if row else None


def _open(chat_id, kind, st, next_at):
    """Нова гра, якщо в чаті нема живої. Повертає id або None."""
    _tables()
    now = time.time()
    row = _db._q('''INSERT INTO party_games (chat_id, game_id, kind, phase, state, next_at, version, updated_at)
                    VALUES (%s, %s, %s, 'join', %s, %s, 0, %s)
                    ON CONFLICT (chat_id) DO UPDATE SET game_id = EXCLUDED.game_id, kind = EXCLUDED.kind,
                        phase = 'join', state = EXCLUDED.state, next_at = EXCLUDED.next_at, version = 0,
                        updated_at = EXCLUDED.updated_at
                    WHERE party_games.phase = 'done'
                    RETURNING game_id''',
                 (chat_id, int(now * 1000), kind, json.dumps(st, ensure_ascii=False), next_at, now), fetch='one')
    return int(row[0]) if row else None


def _save(g):
    """Записує гру, якщо її ніхто не змінив після читання."""
    n = _db._q('''UPDATE party_games SET phase = %s, state = %s, next_at = %s, version = version + 1, updated_at = %s
                  WHERE chat_id = %s AND game_id = %s AND version = %s''',
               (g['phase'], json.dumps(g['st'], ensure_ascii=False), g['next_at'], time.time(),
                g['chat_id'], g['id'], g['version']), fetch='rowcount')
    if n:
        g['version'] += 1
    return bool(n)


def _mutate(chat_id, game_id, fn, tries=8):
    """Змінює гру через fn(g) -> (чи зберігати, відповідь гравцю). Повторює, якщо хтось встиг раніше."""
    for attempt in range(tries):
        g = load(chat_id)
        if not g or g['id'] != game_id or g['phase'] == 'done':
            return False, GONE
        changed, note = fn(g)
        if not changed:
            return False, note
        if _save(g):
            _wake(chat_id, game_id)
            return True, note
        time.sleep(0.02 + random.random() * 0.05 * (attempt + 1))
    return False, "Забагато лап на одній кнопці. Тисни ще раз."


def _take_paid_slot(user_id):
    row = _db._q('''INSERT INTO party_paid (user_id, day, n) VALUES (%s, %s, 1)
                    ON CONFLICT (user_id, day) DO UPDATE SET n = party_paid.n + 1 WHERE party_paid.n < %s
                    RETURNING n''', (user_id, _db._kyiv_day(), PAID_PER_DAY), fetch='one')
    return bool(row)


def coins_at_level(coins, level):
    """Нагорода для гравця цього рівня: 30 на 1-му, 39 на 7-му, 90 з 41-го."""
    percent = min(100 + LEVEL_PERCENT * (max(1, int(level)) - 1), 100 * LEVEL_MAX_TIMES)
    return (coins * percent + 50) // 100


def _level(user_id, chat_id):
    return (_db.get_user_currency(user_id, chat_id) or {}).get('level') or 1


# Дві окремі функції, щоб /economy показував, скільки монет дає кожна гра

def bomb_reward(user_id, chat_id, coins):
    if not _take_paid_slot(user_id):
        return 0
    return _db.add_coins(user_id, chat_id, coins_at_level(coins, _level(user_id, chat_id)), apply_skin_bonus=False)


def rat_reward(user_id, chat_id, coins):
    if not _take_paid_slot(user_id):
        return 0
    return _db.add_coins(user_id, chat_id, coins_at_level(coins, _level(user_id, chat_id)), apply_skin_bonus=False)


# ---------------------------------------------------------------- дрібниці

def _name(g, uid):
    for u, n in g['st']['players']:
        if u == uid:
            return no_translate(n)
    return no_translate(str(uid))


def _names(g, uids):
    return ", ".join(_name(g, u) for u in uids)


def _ids(g):
    return [u for u, _n in g['st']['players']]


def _user_name(user):
    return f"@{user.username}" if user.username else (user.first_name or str(user.id))[:40]


def _kb(rows):
    kb = types.InlineKeyboardMarkup()
    for row in rows:
        kb.row(*[types.InlineKeyboardButton(text, callback_data=data) for text, data in row])
    return kb


def _pairs(items):
    return [items[i:i + 2] for i in range(0, len(items), 2)]


def theme_of(g):
    theme = THEMES[g['st']['theme']]
    lang = g['st'].get('lang')
    return theme.get(lang) or theme['uk']


def _word(g, i):
    return no_translate(theme_of(g)['words'][i])


# ---------------------------------------------------------------- що бачить чат

def view(g):
    """(текст, кнопки) для поточної фази."""
    return VIEWS[g['phase']](g)


def _view_join(g):
    game, gid, st = GAMES[g['kind']], g['id'], g['st']
    if g['kind'] == 'bomb':
        rules = (f"По колу ходить лантух гною, і скоро він рвоне. Прилетів тобі, то кидай далі кнопкою. "
                 f"У кого бабахне, той вилітає. Останньому сухому від {BOMB_COINS} монет за кожного обісраного.")
    else:
        rules = (f"Усі хряки знають таємне слово, а один із вас щур і не знає. Кидаєте натяки, шукаєте щура, голосуєте. "
                 f"Щуру за втечу від {RAT_COINS} монет, хряку за правильний голос від {HOG_COINS}.")
    rules += f" Що вищий твій рівень, то більше: +{LEVEL_PERCENT}% за кожен, але не більше ніж утричі."
    text = (f"{game['title']}\n\n{rules}\n\n"
            f"{game['gather']} {game['need']}\n"
            f"Уже тут: {_names(g, _ids(g))}")
    return text, _kb([[("🐽 Я граю", f"pg_j_{gid}"), ("▶️ Почати", f"pg_s_{gid}")]])


def bomb_targets(g):
    """Кому тримач може кинути. Назад тому самому не можна, поки в грі четверо й більше."""
    st = g['st']
    others = [u for u in st['alive'] if u != st['holder']]
    if len(st['alive']) >= 4 and st.get('prev') in others:
        others.remove(st['prev'])
    return others


def _view_hot(g):
    st = g['st']
    text = (f"💩 Раунд {st['round']}. Лантух тримає {_name(g, st['holder'])}\n\n"
            f"Він липкий, {BOMB_STICKY} секунди не відірвеш. Потім кидай, поки не рвонуло.\n"
            f"Ще сухі: {_names(g, st['alive'])}")
    rows = _pairs([(f"💩 {_name(g, u)}", f"pg_t_{g['id']}_{u}") for u in bomb_targets(g)])
    return text, _kb(rows)


def _need_early(g):
    return len(g['st']['players']) // 2 + 1


def _view_talk(g):
    st = g['st']
    text = (f"🐀 Щур уже в хліві\n\n"
            f"Тема: {no_translate(theme_of(g)['name'])}. Глянь своє слово кнопкою, його бачиш лише ти.\n"
            f"Тепер по черзі пишіть у чат по одному натяку. Скажеш прямо, і щур здогадається. "
            f"Наплетеш дурниць, і щуром вважатимуть тебе.\n\n"
            f"Черга: {_names(g, st['order'])}\n"
            f"На балачки {RAT_TALK} секунд. Голосування почнеться раніше, якщо його попросить більшість.")
    return text, _kb([[("👀 Моє слово", f"pg_w_{g['id']}")],
                      [(f"🗳 Голосуймо вже ({len(st['early'])}/{_need_early(g)})", f"pg_r_{g['id']}")]])


def _view_vote(g):
    st = g['st']
    text = (f"🗳 Хто щур?\n\nТисни на ім'я. Передумати можна, поки не вийшли {RAT_VOTE} секунд.\n"
            f"Проголосували: {len(st['votes'])}/{len(st['players'])}")
    return text, _kb(_pairs([(_name(g, u), f"pg_v_{g['id']}_{u}") for u in st['order']]))


def _view_guess(g):
    st = g['st']
    text = (f"🐀 Щура спіймано, це {_name(g, st['rat'])}\n\n"
            f"Остання спроба: {RAT_GUESS} секунд, щоб назвати слово хряків. Вгадає, і все одно втече.")
    return text, _kb(_pairs([(_word(g, i), f"pg_g_{g['id']}_{i}") for i in st['options']]))


VIEWS = {'join': _view_join, 'hot': _view_hot, 'talk': _view_talk, 'vote': _view_vote, 'guess': _view_guess}


# ---------------------------------------------------------------- переходи між фазами
# Кожен крок міняє g і повертає (чим закрити старе повідомлення, фінал або None).
# Фінал: (кому заплатити {id: монети}, функція (виплати) -> текст).

def _step_join(g, now):
    game, st = GAMES[g['kind']], g['st']
    ids = _ids(g)
    if len(ids) < game['min']:
        g['phase'] = 'done'
        return (f"{game['title']}\n\n{game['few']} "
                f"Клич друзів і пробуй ще раз через {RETRY_AFTER // 60} хв."), None
    close = f"{game['title']}\n\nПоїхали. Грають: {_names(g, ids)}"
    if g['kind'] == 'bomb':
        st['alive'] = ids
        _new_bomb(g, now, 1)
    else:
        st['theme'] = random.randrange(len(THEMES))
        words = theme_of(g)['words']
        options = random.sample(range(len(words)), RAT_OPTIONS)
        st.update(rat=random.choice(ids), word=random.choice(options), options=options,
                  order=random.sample(ids, len(ids)), early=[], votes={})
        g['phase'], g['next_at'] = 'talk', now + RAT_TALK
    return close, None


def _new_bomb(g, now, round_no):
    st = g['st']
    st.update(round=round_no, holder=random.choice(st['alive']), prev=None, got_at=now)
    g['phase'], g['next_at'] = 'hot', now + random.uniform(*BOMB_FUSE)


def _step_hot(g, now):
    st = g['st']
    loser = st['holder']
    st['alive'] = [u for u in st['alive'] if u != loser]
    close = f"💥 Бабах! {_name(g, loser)} {random.choice(BOOMS)}."
    if len(st['alive']) > 1:
        _new_bomb(g, now, st['round'] + 1)
        return close, None
    g['phase'] = 'done'
    winner = st['alive'][0]
    prize = BOMB_COINS * (len(st['players']) - 1)

    def final(paid):
        return f"🏆 Сухим вийшов тільки {_name(g, winner)}. {_paid_text(paid.get(winner))}\n\nЩе раз: /bomb"
    return close, ({winner: prize}, final)


def _paid_text(coins):
    if coins:
        return f"Тримай {coins} монет."
    return f"Монет сьогодні більше не буде: платимо за {PAID_PER_DAY} перемоги на добу."


def _step_talk(g, now):
    g['phase'], g['next_at'] = 'vote', now + RAT_VOTE
    return "🐀 Балачки скінчились, голосуємо.", None


def tally(st):
    """[(гравець, голосів)] від найбільшого."""
    counts = {}
    for target in st['votes'].values():
        counts[target] = counts.get(target, 0) + 1
    return sorted(counts.items(), key=lambda x: -x[1])


def _step_vote(g, now):
    st = g['st']
    counts = tally(st)
    lines = [f"{_name(g, u)}: {n}" for u, n in counts]
    close = "🗳 Голоси пораховано\n\n" + ("\n".join(lines) if lines else "Ніхто не проголосував, от ви ліниві свині.")
    top = [u for u, n in counts if n == counts[0][1]]
    if top == [st['rat']]:
        g['phase'], g['next_at'] = 'guess', now + RAT_GUESS
        return close, None
    if len(top) == 1:
        why = f"Вигнали {_name(g, top[0])}, а то був чесний хряк."
    else:
        why = "Хряки не домовились, кого виганяти."
    return close, _rat_wins(g, why)


def _rat_wins(g, why):
    st = g['st']
    g['phase'] = 'done'

    def final(paid):
        return (f"🐀 Щур утік, і це {_name(g, st['rat'])}. {why}\nСлово було: {_word(g, st['word'])}\n\n"
                f"{_paid_text(paid.get(st['rat']))}\nЩе раз: /rat")
    return {st['rat']: RAT_COINS}, final


def _step_guess(g, now):
    st = g['st']
    guess = st.get('guess')
    if guess == st['word']:
        return f"🐀 {_name(g, st['rat'])} тицяє в слово «{_word(g, guess)}».", _rat_wins(g, "Спіймали, але слово вгадано.")
    g['phase'] = 'done'
    close = (f"🐀 {_name(g, st['rat'])} тицяє в слово «{_word(g, guess)}». Мимо." if guess is not None
             else f"🐀 {_name(g, st['rat'])} мовчить і потіє. Час вийшов.")
    hunters = [int(u) for u, target in st['votes'].items() if target == st['rat']]

    def final(paid):
        lucky = [u for u in hunters if paid.get(u)]
        tail = "Монети: " + ", ".join(f"{_name(g, u)} +{paid[u]}" for u in lucky) if lucky else _paid_text(0)
        return f"🐷 Хряки відбили кукурудзу! Слово було: {_word(g, st['word'])}\n\n{tail}\nЩе раз: /rat"
    return close, ({u: HOG_COINS for u in hunters}, final)


STEPS = {'join': _step_join, 'hot': _step_hot, 'talk': _step_talk, 'vote': _step_vote, 'guess': _step_guess}
REWARDS = {'bomb': bomb_reward, 'rat': rat_reward}


# ---------------------------------------------------------------- потік гри

def _send(g, text, markup=None):
    kw = {'message_thread_id': g['st']['topic']} if g['st'].get('topic') else {}
    return _bot.send_message(g['chat_id'], text, reply_markup=markup, **kw)


def _edit(g, msg_id, text, markup=None):
    if not msg_id:
        return
    try:
        _bot.edit_message_text(text, g['chat_id'], msg_id, reply_markup=markup)
    except Exception as e:
        logger.info(f"🎉 Гра {g['kind']}: не вдалось відредагувати повідомлення: {str(e)[:120]}")


def _advance(g):
    """Час фази вийшов: робить наступний крок. Лише одна копія бота проходить далі за _save."""
    old_msg = g['st'].get('msg')
    now = time.time()
    joining = g['phase'] == 'join'
    close, finish = STEPS[g['phase']](g, now)
    g['st']['msg'] = None
    g['st']['sending'] = now
    if not _save(g):
        return
    _edit(g, old_msg, close)
    if finish:
        pay, final = finish
        paid = {u: REWARDS[g['kind']](u, g['chat_id'], coins) for u, coins in pay.items()}
        _send(g, final(paid))
    elif g['phase'] == 'done':
        if joining:  # не набрались: дозволяємо спробувати раніше
            _db._q('UPDATE cooldowns SET last_at = %s WHERE user_id = 0 AND chat_id = %s AND kind = %s',
                   (int(now) - COOLDOWN + RETRY_AFTER, g['chat_id'], 'party_' + g['kind']))
    else:
        _show(g)


def _show(g):
    """Нове повідомлення для поточної фази; його номер іде в базу, щоб редагувати після перезапуску."""
    msg = _send(g, *view(g))
    msg_id = getattr(msg, 'message_id', None)

    def remember(cur):
        cur['st']['msg'] = msg_id
        # версія, з якою чат уже бачить свіжий стан: її не треба перемальовувати
        cur['st']['fresh'] = cur['version'] + 1 if cur['version'] == g['version'] else None
        return True, None
    _mutate(g['chat_id'], g['id'], remember)


def _run(chat_id, game_id, wake):
    fails, drawn = 0, None
    while True:
        try:
            g = load(chat_id)
            if g is None:
                raise RuntimeError('гру не прочитано з бази')
            if g['id'] != game_id or g['phase'] == 'done':
                return
            i18n._ctx.lang = g['st'].get('lang') or i18n.DEFAULT_LANG
            left = g['next_at'] - time.time()
            if left <= 0:
                _advance(g)
                fails = 0
                continue
            if not g['st'].get('msg'):
                if time.time() - g['st'].get('sending', 0) > 10:  # попередня копія не встигла надіслати
                    _show(g)
                    continue
                left = min(left, 2)
            elif drawn != g['version']:
                drawn = g['version']
                if g['st'].get('fresh') != drawn:
                    _edit(g, g['st']['msg'], *view(g))
                    time.sleep(DRAW_PAUSE)
            fails = 0
        except Exception as e:
            fails += 1
            logger.warning(f"⚠️ Гра в чаті {chat_id}, збій {fails}: {str(e)[:200]}")
            if fails >= 4:
                _db._q("UPDATE party_games SET phase = 'done', version = version + 1 WHERE chat_id = %s AND game_id = %s",
                       (chat_id, game_id))
                return
            left = 2
        wake.wait(max(0.05, min(left, 30)))
        wake.clear()


def _wake(chat_id, game_id):
    """Будить потік гри, а якщо його нема (бот перезапускався), піднімає новий."""
    with _lock:
        cur = _threads.get(chat_id)
        if cur and cur[0] == game_id and cur[2].is_alive():
            cur[1].set()
            return
        ev = threading.Event()
        t = threading.Thread(target=_run, args=(chat_id, game_id, ev), name=f'party-{chat_id}', daemon=True)
        _threads[chat_id] = (game_id, ev, t)
        t.start()


def resume():
    """Після старту бота: продовжує незакінчені ігри, давно покинуті закриває мовчки."""
    _tables()
    rows = _db._q(f"SELECT {_COLS} FROM party_games WHERE phase <> 'done'", fetch='all') or []
    n = 0
    for row in rows:
        g = _game(row)
        now = time.time()
        if now - max(g['updated_at'], g['next_at']) > STALE_AFTER:
            g['phase'] = 'done'
            _save(g)
            continue
        g['next_at'] = max(g['next_at'], now + RESUME_GRACE)
        _save(g)
        _wake(g['chat_id'], g['id'])
        n += 1
    if n:
        logger.info(f"🎉 Продовжую ігри після перезапуску: {n}")
    return n


# ---------------------------------------------------------------- кнопки

def press_join(g, user):
    st = g['st']
    if g['phase'] != 'join':
        return False, "Гра вже почалась. Чекай наступної."
    if user.id in _ids(g):
        return False, "Ти вже в грі."
    game = GAMES[g['kind']]
    if len(st['players']) >= game['max']:
        return False, "Місць нема, хлів забитий."
    st['players'].append([user.id, _user_name(user)])
    if len(st['players']) >= game['max']:
        g['next_at'] = time.time()
    return True, "🐽 Ти в грі"


def press_start(g, user):
    if g['phase'] != 'join':
        return False, "Гра вже почалась."
    if user.id != g['st']['host']:
        return False, "Почати раніше може той, хто зібрав гру."
    if len(g['st']['players']) < GAMES[g['kind']]['min']:
        return False, "Ще замало гравців."
    g['next_at'] = time.time()
    return True, "▶️ Поїхали"


def press_throw(g, user, target):
    st, now = g['st'], time.time()
    if g['phase'] != 'hot':
        return False, GONE
    if user.id != st['holder']:
        return False, ("Лантух не в тебе. Радій." if user.id in st['alive'] else "Ти не в грі.")
    if now >= g['next_at']:
        return False, "💥 Пізно, вже рвонуло."
    if now - st['got_at'] < BOMB_STICKY:
        return False, "💩 Прилип! Смикай ще."
    if target not in bomb_targets(g):
        return False, "Йому зараз не кинеш, обери іншого."
    st.update(prev=st['holder'], holder=target, got_at=now)
    return True, "💨 Полетів"


def press_word(g, user):
    st = g['st']
    if user.id not in _ids(g):
        return False, "Ти не в грі."
    if g['phase'] == 'join':
        return False, "Гра ще не почалась."
    if user.id == st['rat']:
        return False, "🐀 Ти щур. Слова не знаєш, тож слухай натяки і прикидайся хряком."
    return False, f"🐷 Ти хряк. Слово: {_word(g, st['word'])}. Прямо його не кажи."


def press_early(g, user):
    st = g['st']
    if user.id not in _ids(g):
        return False, "Ти не в грі."
    if g['phase'] != 'talk':
        return False, "Голосування вже йде."
    if user.id in st['early']:
        return False, "Твій голос уже враховано."
    st['early'].append(user.id)
    if len(st['early']) >= _need_early(g):
        g['next_at'] = time.time()
    return True, "🗳 Враховано"


def press_vote(g, user, target):
    st = g['st']
    if user.id not in _ids(g):
        return False, "Ти не в грі."
    if g['phase'] != 'vote':
        return False, "Голосування закрите."
    if target == user.id:
        return False, "За себе не можна, хитра жопо."
    if target not in _ids(g) or st['votes'].get(str(user.id)) == target:
        return False, "Твій голос уже враховано."
    st['votes'][str(user.id)] = target
    if len(st['votes']) >= len(st['players']):
        g['next_at'] = time.time()
    return True, "🗳 Враховано"


def press_guess(g, user, option):
    st = g['st']
    if g['phase'] != 'guess':
        return False, GONE
    if user.id != st['rat']:
        return False, "Вгадує лише щур."
    if 'guess' in st or option not in st['options']:
        return False, "Спроба була одна."
    st['guess'] = option
    g['next_at'] = time.time()
    return True, None


def _press(data, user, chat_id):
    parts = data.split('_')
    act, gid, arg = parts[1], int(parts[2]), (int(parts[3]) if len(parts) > 3 else None)
    fn = {'j': press_join, 's': press_start, 'w': press_word, 'r': press_early}.get(act)
    if fn:
        return _mutate(chat_id, gid, lambda g: fn(g, user))
    fn = {'t': press_throw, 'v': press_vote, 'g': press_guess}[act]
    return _mutate(chat_id, gid, lambda g: fn(g, user, arg))


# ---------------------------------------------------------------- команди

def start_game(kind, message):
    """Повертає текст відмови або None, якщо набір гравців відкрито."""
    chat_id, user = message.chat.id, message.from_user
    if message.chat.type not in ('group', 'supergroup'):
        return "🐽 Ця гра на кілька людей. Клич мене в групу і починай там."
    cur = load(chat_id)
    if cur and cur['phase'] != 'done':
        _wake(chat_id, cur['id'])
        return "🐽 У чаті вже йде гра. Дограйте її спершу."
    now = int(time.time())
    ok, left = _db.claim_cooldown(0, chat_id, 'party_' + kind, COOLDOWN, now)
    if not ok:
        return f"⏳ Хлів ще відмивають. Наступна гра через {left // 60 + 1} хв"
    st = {'lang': i18n.current_lang(), 'host': user.id, 'players': [[user.id, _user_name(user)]],
          'topic': message.message_thread_id if getattr(message, 'is_topic_message', None) else None,
          'msg': None, 'sending': time.time()}
    gid = _open(chat_id, kind, st, time.time() + GAMES[kind]['join'])
    if not gid:
        _db.release_cooldown(0, chat_id, 'party_' + kind, now)
        return "🐽 У чаті вже йде гра. Дограйте її спершу."
    _show(load(chat_id))
    return None


def setup(bot):
    """Реєструє команди й кнопки."""
    global _bot
    _bot = bot

    def command(kind):
        def handler(message):
            try:
                refusal = start_game(kind, message)
                if refusal:
                    bot.reply_to(message, refusal)
            except Exception as e:
                logger.error(f"❌ /{kind}: {e}", exc_info=True)
                bot.reply_to(message, "❌ Гра не завелась. Спробуй за хвилину.")
        return handler

    bot.message_handler(commands=['bomb'])(command('bomb'))
    bot.message_handler(commands=['rat'])(command('rat'))

    @bot.callback_query_handler(func=lambda call: (call.data or '').startswith('pg_'))
    def party_button(call):
        try:
            _ok, note = _press(call.data, call.from_user, call.message.chat.id)
            alert = call.data.startswith('pg_w_')
            bot.answer_callback_query(call.id, note, show_alert=alert)
        except Exception as e:
            logger.error(f"❌ party button {call.data}: {e}", exc_info=True)
            try:
                bot.answer_callback_query(call.id)
            except Exception:
                pass
