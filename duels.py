"""
⚔️ Дуелі: /duel (один на один, з прихованим ударом) і /duelteambattle (стінка на стінку).

/duel: виклик, суперник приймає, і обидва тиснуть свій удар. Чужий вибір видно лише в кінці.
Таран збиває укус, укус ловить ухил, ухил пускає таран повз. Хто не встиг за PICK_SECONDS, б'є навмання.

Сила: вага^WEIGHT_POWER, тож у 18 разів важчий хряк виграє десь у 7 боях з 10, а не завжди.
Далі прокачка «М'язи», тренажер, крит від удачі й підкови, вгаданий удар ×MOVE_BONUS і 5% на диво.
На кону 10-30% ваги ЛЕГШОГО хряка, однаково для обох. Половину втраченого забирає переможець.
Важкий більше не ризикує тоннами заради трьохсот кіло.

- Стан бою в таблицях duel_fights і duel_teams. Рядок закриває один UPDATE, тож ні подвійне
  натискання, ні дві копії бота не зіграють бій двічі. Прострочені бої добиває tick() з farm.py.
"""
import json
import logging
import random
import time

import barn
import db as _db
import farm
import i18n
from farm import kb, pig_name, safe
from party_games import coins_at_level

logger = logging.getLogger(__name__)

COOLDOWN = 7200
PICK_SECONDS = 90
WEIGHT_POWER = 0.08
MOVE_BONUS = 1.4
CRIT_CHANCE, CRIT_BONUS = 0.10, 1.5
MIRACLE_CHANCE = 0.05
STAKE = (10, 30)             # % ваги легшого
WIN_COINS = 20               # росте з рівнем, як у /bomb
PAID_WINS = 3                # стільки перемог на день приносять монети

MOVES = {'ram': "🐗 Таран", 'bite': "🦷 Укус", 'dodge': "💨 Ухил"}
BEATS = {'ram': 'bite', 'bite': 'dodge', 'dodge': 'ram'}
BEAT_TEXT = {
    'ram': "Таран зніс того, хто поліз кусатись.",
    'bite': "Поки той ухилявся, його вкусили за сраку.",
    'dodge': "Таран пролетів повз і поцілував паркан.",
}

TEAM_MAX = 3
TEAM_MIN = 2
TEAM_STAKE = 5               # % ваги, яку губить кожен програвший

RULES = (
    "⚔️ <b>Як б'ються хряки</b>\n\n"
    "Обидва тиснуть удар, і чужого вибору не видно.\n"
    "🐗 Таран збиває укус\n🦷 Укус ловить ухил\n💨 Ухил пускає таран повз\n\n"
    "Важчий сильніший, але не настільки, щоб легкому не було чого ловити. "
    "Допомагають ще прокачка «М'язи», тренажер і підкова, а раз на двадцять боїв стається диво.\n\n"
    f"На кону {STAKE[0]}-{STAKE[1]}% ваги легшого хряка. Переможець забирає половину втраченого. "
    f"За перші {PAID_WINS} перемоги на день дають ще й монети."
)

_bot = None
_get_hryak = None
_after_win = None


# ---------------------------------------------------------------- база

def init_tables():
    _db._ensure('duel_fights', '''CREATE TABLE IF NOT EXISTS duel_fights (
        id BIGSERIAL PRIMARY KEY, chat_id BIGINT NOT NULL, msg_id BIGINT, a_id BIGINT NOT NULL, b_id BIGINT NOT NULL,
        a_move TEXT, b_move TEXT, deadline BIGINT NOT NULL, done BOOLEAN NOT NULL DEFAULT FALSE)''')
    _db._ensure('duel_teams', '''CREATE TABLE IF NOT EXISTS duel_teams (
        id BIGSERIAL PRIMARY KEY, chat_id BIGINT NOT NULL, team1 TEXT NOT NULL, team2 TEXT NOT NULL,
        version INTEGER NOT NULL DEFAULT 0, done BOOLEAN NOT NULL DEFAULT FALSE, created_at BIGINT)''')


_COLS = 'id, chat_id, msg_id, a_id, b_id, a_move, b_move, deadline, done'


def _fight(row):
    if not row:
        return None
    f = dict(zip(_COLS.split(', '), row))
    for k in ('id', 'chat_id', 'a_id', 'b_id', 'deadline'):
        f[k] = int(f[k])
    return f


def _load(fight_id):
    return _fight(_db._q(f'SELECT {_COLS} FROM duel_fights WHERE id = %s', (fight_id,), fetch='one'))


# ---------------------------------------------------------------- сила

def strength(user_id, chat_id, weight):
    """Сила без удару, криту й випадковості."""
    import upgrades
    power = max(1, int(weight or 1)) ** WEIGHT_POWER
    power *= upgrades.duel_multiplier(user_id, chat_id)
    return power * (1 + _db.get_buff(user_id, chat_id, 'agility') / 100)


def _crit_chance(user_id, chat_id):
    luck = _db.get_skin_bonus(user_id, chat_id, 'luck_bonus')
    return CRIT_CHANCE + luck * 0.5 / 100 + _db.get_buff(user_id, chat_id, 'luck') / 100


def fight_result(chat_id, a, b, a_move, b_move, rng=random):
    """a, b: (user_id, вага). Повертає dict: winner (0 або 1), сили, крити, хто вгадав удар, диво."""
    powers, crits = [], []
    for uid, weight in (a, b):
        crit = rng.random() < _crit_chance(uid, chat_id)
        crits.append(crit)
        powers.append(strength(uid, chat_id, weight) * rng.uniform(0.8, 1.2) * (CRIT_BONUS if crit else 1))
    beat = 0 if BEATS[a_move] == b_move else 1 if BEATS[b_move] == a_move else None
    if beat is not None:
        powers[beat] *= MOVE_BONUS
    winner = 0 if powers[0] >= powers[1] else 1
    miracle = rng.random() < MIRACLE_CHANCE
    if miracle:
        winner = 1 - winner
    return {'winner': winner, 'powers': powers, 'crits': crits, 'beat': beat, 'miracle': miracle}


def duel_stake(w1, w2, percent):
    """Скільки кілограмів на кону: відсоток ваги легшого, хоча б 1."""
    return max(1, int(min(w1, w2) * percent / 100))


# ---------------------------------------------------------------- виклик

def challenge(chat_id, challenger_id, hryak, target_id=None, target_name=None, reply_to=None):
    data = f"duel_accept_{challenger_id}_{hryak['weight']}" + (f"_{target_id}" if target_id else "")
    who = f"🎯 Кличе: {safe(target_name)}" if target_id else "Хто прийме виклик?"
    _bot.send_message(
        chat_id,
        f"🥊 <b>Виклик на дуель</b>\n\n🐗 {pig_name(hryak)}, {hryak['weight']} кг, рветься в бій.\n{who}\n\n"
        f"На кону {STAKE[0]}-{STAKE[1]}% ваги легшого, однаково для обох.",
        parse_mode="HTML", reply_to_message_id=reply_to,
        reply_markup=kb([("⚔️ Прийняти виклик", data)], [("📜 Правила", "duel_rules")]))


def _duel_left(user_id, chat_id):
    return farm.cooldown_left(user_id, chat_id, 'duel', COOLDOWN)


def ready(user_id, chat_id):
    return chat_id < 0 and not _duel_left(user_id, chat_id)


def _accept(call):
    chat_id, me = call.message.chat.id, call.from_user.id
    say = lambda text: _bot.answer_callback_query(call.id, text, show_alert=True)
    parts = call.data.split('_')
    challenger, target = int(parts[2]), (int(parts[4]) if len(parts) > 4 else 0)
    if target and me != target:
        return say("🎯 Цей виклик для іншого гравця. Створи свій: /duel")
    if me == challenger:
        return say("❌ Сам себе не поб'єш. Чекай суперника.")
    mine, other = _get_hryak(me, chat_id), _get_hryak(challenger, chat_id)
    if not mine:
        return say("❌ У тебе немає хряка! Напиши /grow")
    if not other:
        return say("❌ Хряк, що кликав на бій, кудись зник.")
    now = int(time.time())
    ok, left = _db.claim_cooldown(challenger, chat_id, 'duel', COOLDOWN, now)
    if not ok:
        return say(f"⏳ Той, хто кликав, ще зализує рани. Чекати {farm.left_text(left)}.")
    ok, left = _db.claim_cooldown(me, chat_id, 'duel', COOLDOWN, now)
    if not ok:
        _db.release_cooldown(challenger, chat_id, 'duel', now)
        return say(f"⏳ Твій хряк ще зализує рани. Чекати {farm.left_text(left)}.")
    if not _db.mark_gift_sent(f"duel:{chat_id}:{call.message.message_id}"):
        for uid in (challenger, me):
            _db.release_cooldown(uid, chat_id, 'duel', now)
        return say("⚔️ Цю дуель уже прийнято.")
    init_tables()
    row = _db._q('''INSERT INTO duel_fights (chat_id, msg_id, a_id, b_id, deadline) VALUES (%s, %s, %s, %s, %s)
                    RETURNING id''', (chat_id, call.message.message_id, challenger, me, now + PICK_SECONDS), fetch='one')
    if not row:
        for uid in (challenger, me):
            _db.release_cooldown(uid, chat_id, 'duel', now)
        return say("❌ Дуель зламалась, спробуй ще раз.")
    _bot.answer_callback_query(call.id)
    _draw(_load(int(row[0])))


def _draw(f):
    a, b = (_get_hryak(f[k], f['chat_id']) or {} for k in ('a_id', 'b_id'))
    ready_line = "\n".join(f"{'✅' if f[m] else '⏳'} {pig_name(h)}, {h.get('weight', 1)} кг"
                           for h, m in ((a, 'a_move'), (b, 'b_move')))
    _bot.edit_message_text(
        f"⚔️ <b>Бій почався, тисніть удар</b>\n\n{ready_line}\n\n"
        f"🐗 Таран збиває укус\n🦷 Укус ловить ухил\n💨 Ухил пускає таран повз\n\n"
        f"Чужого вибору не видно. На роздуми {PICK_SECONDS} секунд, хто заснув, той б'є навмання.",
        f['chat_id'], f['msg_id'], parse_mode="HTML",
        reply_markup=kb([(MOVES[m], f"duel_hit_{f['id']}_{m}") for m in MOVES]))


def _hit(call):
    _d, _h, fight_id, move = call.data.split('_')
    f = _load(int(fight_id))
    me = call.from_user.id
    if not f or f['done']:
        return _bot.answer_callback_query(call.id, "⚔️ Цей бій уже скінчився.")
    if me not in (f['a_id'], f['b_id']) or move not in MOVES:
        return _bot.answer_callback_query(call.id, "🍿 Це не твій бій. Сиди й дивись.", show_alert=True)
    side = 'a_move' if me == f['a_id'] else 'b_move'
    row = _db._q(f'''UPDATE duel_fights SET {side} = %s WHERE id = %s AND NOT done AND {side} IS NULL
                     RETURNING {_COLS}''', (move, f['id']), fetch='one')
    if not row:
        return _bot.answer_callback_query(call.id, "✋ Удар уже обрано, назад не забереш.")
    _bot.answer_callback_query(call.id, f"{MOVES[move]}. Чекаємо суперника.")
    f = _fight(row)
    if f['a_move'] and f['b_move']:
        _resolve(f['id'])
    else:
        _draw(f)


# ---------------------------------------------------------------- кінець бою

def duel_reward(user_id, chat_id):
    """Монети за перемогу, до PAID_WINS на день."""
    if not farm.take_daily(user_id, chat_id, 'duelwin', PAID_WINS):
        return 0
    level = (_db.get_user_currency(user_id, chat_id) or {}).get('level') or 1
    coins = coins_at_level(WIN_COINS, level) * barn.duel_percent(chat_id) // 100
    return _db.add_coins(user_id, chat_id, coins, apply_skin_bonus=False)


def _resolve(fight_id):
    """Рахує бій один раз і переписує повідомлення результатом."""
    f = _fight(_db._q(f'UPDATE duel_fights SET done = TRUE WHERE id = %s AND NOT done RETURNING {_COLS}',
                      (fight_id,), fetch='one'))
    if not f:
        return
    chat_id, ids = f['chat_id'], (f['a_id'], f['b_id'])
    pigs = [_get_hryak(uid, chat_id) for uid in ids]
    if not all(pigs):
        _bot.edit_message_text("⚔️ Один із хряків утік просто з рингу. Бою не буде.", chat_id, f['msg_id'])
        return
    slept = [not f['a_move'], not f['b_move']]
    moves = [f[k] or random.choice(list(MOVES)) for k in ('a_move', 'b_move')]
    r = fight_result(chat_id, (ids[0], pigs[0]['weight']), (ids[1], pigs[1]['weight']), *moves)
    w, l = r['winner'], 1 - r['winner']

    percent = random.randint(*STAKE)
    shield = _db.take_buff(ids[l], chat_id, 'shield')
    percent = max(0, percent - shield)
    loss = duel_stake(pigs[0]['weight'], pigs[1]['weight'], percent) if percent else 0
    res = _db.add_hryak_weight(f"{chat_id}_{ids[l]}", -loss) if loss else None
    lost = res[0] - res[1] if res else 0
    gain = max(1, loss // 2)
    _db.add_hryak_weight(f"{chat_id}_{ids[w]}", gain)
    coins = duel_reward(ids[w], chat_id)
    now = int(time.time())
    _db.add_user_stat(ids[w], chat_id, 'duels_won')
    _db.add_user_stat(ids[l], chat_id, 'duels_lost')
    for uid in ids:
        _db._q('UPDATE user_stats SET last_duel = %s WHERE user_id = %s AND chat_id = %s', (now, uid, chat_id))

    lines = [f"🥊 <b>{pig_name(pigs[w])} переміг!</b>", ""]
    for i in (0, 1):
        lines.append(f"{pig_name(pigs[i])}: {MOVES[moves[i]]}, сила {round(r['powers'][i] * 100)}"
                     + (" 💥 крит" if r['crits'][i] else "") + (" 😴 навмання" if slept[i] else ""))
    lines.append("")
    if r['beat'] is not None:
        lines.append(BEAT_TEXT[moves[r['beat']]])
    else:
        lines.append("Обидва вдарили однаково, тож вирішили сало й дурна сила.")
    if r['miracle']:
        lines.append("🙃 А потім слабший послизнувся, впав на сильнішого і якось виграв.")
    lines.append("")
    if shield:
        lines.append("🛡️ Щит зменшив втрату.")
    lines.append(f"📉 {pig_name(pigs[l])}: -{lost} кг" if lost else f"📉 {pig_name(pigs[l])} не загубив ні кіла")
    lines.append(f"📈 {pig_name(pigs[w])}: +{gain} кг" + (f", {coins} монет" if coins else ""))
    extra = _after_win(ids[w], chat_id) if _after_win else []
    if extra:
        lines += [""] + extra
    _bot.edit_message_text("\n".join(lines), chat_id, f['msg_id'], parse_mode="HTML",
                           reply_markup=kb([("🔁 Реванш", f"duel_rematch_{ids[0]}_{ids[1]}")]))


def tick():
    """Фонова справа: добиває бої, де хтось так і не натиснув удар."""
    init_tables()
    rows = _db._q('SELECT id, a_id FROM duel_fights WHERE NOT done AND deadline <= %s', (int(time.time()),), fetch='all') or []
    for fight_id, a_id in rows:
        try:
            farm.in_lang(int(a_id), _resolve, int(fight_id))
        except Exception as e:
            logger.warning(f"⚠️ Дуель {fight_id}: {str(e)[:150]}")


def _rematch(call):
    chat_id, me = call.message.chat.id, call.from_user.id
    a, b = (int(x) for x in call.data.split('_')[2:4])
    say = lambda text: _bot.answer_callback_query(call.id, text, show_alert=True)
    if me not in (a, b):
        return say("❌ Реванш можуть почати лише учасники цієї дуелі.")
    other = b if me == a else a
    mine, theirs = _get_hryak(me, chat_id), _get_hryak(other, chat_id)
    if not mine or not theirs:
        return say("❌ Хряка вже немає.")
    left = _duel_left(me, chat_id)
    if left:
        return say(f"⏳ Реванш можна через {farm.left_text(left)}.")
    if not _db.mark_gift_sent(f"rematch:{chat_id}:{call.message.message_id}"):
        return say("🔁 Реванш уже запропоновано.")
    _bot.answer_callback_query(call.id)
    challenge(chat_id, me, mine, other, theirs.get('username') or theirs.get('name'))


# ---------------------------------------------------------------- стінка на стінку

def _team_load(team_id):
    init_tables()
    row = _db._q('SELECT id, chat_id, team1, team2, version, done FROM duel_teams WHERE id = %s', (team_id,), fetch='one')
    if not row:
        return None
    return {'id': int(row[0]), 'chat_id': int(row[1]), 'teams': [json.loads(row[2]), json.loads(row[3])],
            'version': int(row[4]), 'done': bool(row[5])}


def _team_save(g, done=False):
    n = _db._q('''UPDATE duel_teams SET team1 = %s, team2 = %s, version = version + 1, done = %s
                  WHERE id = %s AND version = %s AND NOT done''',
               (json.dumps(g['teams'][0], ensure_ascii=False), json.dumps(g['teams'][1], ensure_ascii=False), done,
                g['id'], g['version']), fetch='rowcount')
    return bool(n)


def _team_view(g):
    blocks = []
    for title, team in zip(("🔵 Ліва стінка", "🔴 Права стінка"), g['teams']):
        rows = "\n".join(f"🐗 {safe(name)}" for _uid, name in team) or "поки нікого"
        blocks.append(f"<b>{title}</b> ({len(team)}/{TEAM_MAX})\n{rows}")
    text = ("🥊 <b>Стінка на стінку</b>\n\n" + "\n\n".join(blocks)
            + f"\n\nТреба порівну, по {TEAM_MIN}-{TEAM_MAX} з кожного боку. "
              f"Хто програв, губить до {TEAM_STAKE}% ваги, половину ділять переможці.")
    return text, kb([("🔵 Я зліва", f"tduel_1_{g['id']}"), ("🔴 Я справа", f"tduel_2_{g['id']}")],
                    [("⚔️ Почати бійку", f"tduel_go_{g['id']}")])


def _team_press(call):
    chat_id, user = call.message.chat.id, call.from_user
    _p, act, team_id = call.data.split('_')
    say = lambda text: _bot.answer_callback_query(call.id, text, show_alert=True)
    if not _get_hryak(user.id, chat_id):
        return say("❌ Спершу заведи хряка: /grow")
    for _try in range(5):
        g = _team_load(int(team_id))
        if not g or g['done']:
            return say("🥊 Ця бійка вже скінчилась. Нова: /duelteambattle")
        if act == 'go':
            return _team_fight(call, g)
        side = int(act) - 1
        if user.id in [u for u, _n in g['teams'][side]]:
            return say("🐗 Ти вже тут стоїш.")
        if len(g['teams'][side]) >= TEAM_MAX:
            return say("🐗 Тут уже повно. Ставай навпроти.")
        g['teams'] = [[p for p in team if p[0] != user.id] for team in g['teams']]
        g['teams'][side].append([user.id, farm.user_name(user)])
        if _team_save(g):
            _bot.answer_callback_query(call.id)
            text, markup = _team_view(g)
            _bot.edit_message_text(text, chat_id, call.message.message_id, parse_mode="HTML", reply_markup=markup)
            return
    say("Забагато лап на одній кнопці. Тисни ще раз.")


def _team_fight(call, g):
    chat_id = call.message.chat.id
    say = lambda text: _bot.answer_callback_query(call.id, text, show_alert=True)
    teams = g['teams']
    if call.from_user.id not in [u for t in teams for u, _n in t]:
        return say("🍿 Почати може той, хто стоїть у стінці.")
    if len(teams[0]) != len(teams[1]) or len(teams[0]) < TEAM_MIN:
        return say(f"🐗 Треба порівну з обох боків, хоча б по {TEAM_MIN}.")
    pigs = [[(u, n, _get_hryak(u, chat_id)) for u, n in t] for t in teams]
    if not all(h for t in pigs for _u, _n, h in t):
        return say("❌ Хтось прийшов без хряка. Зберіть нову стінку.")
    now = int(time.time())
    claimed = []
    for u, n in teams[0] + teams[1]:
        ok, left = _db.claim_cooldown(u, chat_id, 'teamduel', COOLDOWN, now)
        if not ok:
            for c in claimed:
                _db.release_cooldown(c, chat_id, 'teamduel', now)
            return say(f"⏳ {i18n.no_translate(n)} ще відходить від минулої бійки. Чекати {farm.left_text(left)}.")
        claimed.append(u)
    if not _team_save(g, done=True):
        for c in claimed:
            _db.release_cooldown(c, chat_id, 'teamduel', now)
        return say("Забагато лап на одній кнопці. Тисни ще раз.")
    _bot.answer_callback_query(call.id)
    powers = [sum(strength(u, chat_id, h['weight']) for u, _n, h in t) * random.uniform(0.75, 1.25) for t in pigs]
    w = 0 if powers[0] >= powers[1] else 1
    # Ніхто не губить більше, ніж 5% середньої ваги слабшої стінки: важкий не платить тоннами
    cap = min(sum(h['weight'] for _u, _n, h in t) / len(t) for t in pigs)
    pool, lost = 0, []
    for u, n, h in pigs[1 - w]:
        loss = int(min(h['weight'], cap) * TEAM_STAKE / 100)
        res = _db.add_hryak_weight(f"{chat_id}_{u}", -loss) if loss else None
        real = res[0] - res[1] if res else 0
        pool += real
        lost.append(f"{safe(n)} -{real} кг")
        _db.add_user_stat(u, chat_id, 'duels_lost')
    gain = max(1, pool // 2 // len(pigs[w]))
    won, extra = [], []
    for u, n, _h in pigs[w]:
        _db.add_hryak_weight(f"{chat_id}_{u}", gain)
        coins = duel_reward(u, chat_id)
        won.append(f"{safe(n)} +{gain} кг" + (f", {coins} монет" if coins else ""))
        _db.add_user_stat(u, chat_id, 'duels_won')
        extra += _after_win(u, chat_id) if _after_win else []
    side = "🔵 Ліва стінка" if w == 0 else "🔴 Права стінка"
    text = (f"🥊 <b>{side} перемогла!</b>\n\nСила: {round(powers[0] * 100)} проти {round(powers[1] * 100)}\n\n"
            f"📈 {', '.join(won)}\n📉 {', '.join(lost)}")
    if extra:
        text += "\n\n" + "\n".join(extra)
    _bot.edit_message_text(text, chat_id, call.message.message_id, parse_mode="HTML")


# ---------------------------------------------------------------- команди

def setup(bot, get_hryak, reply_target, after_win):
    """after_win(user_id, chat_id) -> рядки про квести й івенти."""
    global _bot, _get_hryak, _after_win
    _bot, _get_hryak, _after_win = bot, get_hryak, after_win
    farm.JOBS.append(tick)

    @bot.message_handler(commands=['duel'])
    def duel_cmd(message):
        chat_id, me = message.chat.id, message.from_user.id
        if chat_id >= 0:
            bot.reply_to(message, "🥊 Битися ходять у групу. Клич мене туди й пиши /duel")
            return
        hryak = get_hryak(me, chat_id)
        if not hryak:
            bot.reply_to(message, "❌ Спочатку отримай хряка: /grow")
            return
        target_id, target_name = reply_target(message)
        if target_id and target_id != me:
            if not get_hryak(target_id, chat_id):
                bot.reply_to(message, "❌ Цей гравець ще не має хряка в цьому чаті.")
                return
            challenge(chat_id, me, hryak, target_id, target_name, reply_to=message.message_id)
            return
        left = _duel_left(me, chat_id)
        if left:
            bot.reply_to(message, f"⏳ Твій хряк ще зализує рани. Чекати {farm.left_text(left)}.")
            return
        challenge(chat_id, me, hryak, reply_to=message.message_id)

    @bot.message_handler(commands=['duelteambattle'])
    def team_cmd(message):
        chat_id, user = message.chat.id, message.from_user
        if chat_id >= 0:
            bot.reply_to(message, "🥊 Стінка на стінку буває лише в групі.")
            return
        if not get_hryak(user.id, chat_id):
            bot.reply_to(message, "❌ Спочатку отримай хряка: /grow")
            return
        init_tables()
        row = _db._q('''INSERT INTO duel_teams (chat_id, team1, team2, created_at) VALUES (%s, %s, '[]', %s) RETURNING id''',
                     (chat_id, json.dumps([[user.id, farm.user_name(user)]], ensure_ascii=False), int(time.time())), fetch='one')
        if not row:
            bot.reply_to(message, "❌ Не вдалося зібрати стінку, спробуй ще раз.")
            return
        text, markup = _team_view(_team_load(int(row[0])))
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=markup)

    @bot.callback_query_handler(func=lambda call: (call.data or '').startswith(('duel_', 'tduel_', 'team1_', 'team2_', 'team_battle_')))
    def duel_button(call):
        data = call.data
        if not call.message:   # кнопка під inline-повідомленням: бот не знає, у якому вона чаті
            bot.answer_callback_query(call.id, "🥊 Тут не поб'єшся. Напиши в групі /duel", show_alert=True)
            return
        if data == 'duel_rules':
            bot.answer_callback_query(call.id)
            bot.send_message(call.message.chat.id, RULES, parse_mode="HTML")
        elif data in ('duel_start', 'duel_create'):
            hryak = get_hryak(call.from_user.id, call.message.chat.id)
            if not hryak:
                bot.answer_callback_query(call.id, "❌ Спочатку отримай хряка: /grow", show_alert=True)
                return
            if call.message.chat.id >= 0:
                bot.answer_callback_query(call.id, "🥊 Битися ходять у групу.", show_alert=True)
                return
            bot.answer_callback_query(call.id)
            challenge(call.message.chat.id, call.from_user.id, hryak)
        elif data.startswith('duel_accept_'):
            _accept(call)
        elif data.startswith('duel_hit_'):
            _hit(call)
        elif data.startswith('duel_rematch_'):
            _rematch(call)
        elif data.startswith('tduel_'):
            _team_press(call)
        else:
            bot.answer_callback_query(call.id, "🥊 Ця дуель застаріла. Нова: /duel або /duelteambattle", show_alert=True)
