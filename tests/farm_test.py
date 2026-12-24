"""Хлів, мандри, дуелі з ударами, малі, /now і лічильник команд. Справжня база (DATABASE_URL), фальшивий бот.

Run: DATABASE_URL=postgresql://... python tests/farm_test.py ."""
import html, os, sys, re, time, itertools, random, threading
from types import SimpleNamespace as NS
sys.path.insert(0, os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else '.'))
import db
import i18n
import barn, duels, farm, idle, kids, trips, upgrades
from trip_scenes import SCENES

ok = True
def check(cond, msg):
    global ok
    print(('OK   ' if cond else 'FAIL ') + msg, flush=True)
    ok = ok and bool(cond)


class FakeBot:
    """Пише все, що бачить чат, уже перекладеним (через i18n.install, як у справжнього бота)."""
    def __init__(self):
        self.mid = itertools.count(1)
        self.log, self.answers, self.commands, self.buttons = [], [], {}, []
        self.message_handlers, self.listener = [], None

    def send_message(self, chat_id, text, reply_markup=None, **kw):
        m = next(self.mid)
        self.log.append((chat_id, m, text, reply_markup))
        return NS(message_id=m)

    def edit_message_text(self, text, chat_id=None, message_id=None, reply_markup=None, **kw):
        self.log.append((chat_id, message_id, text, reply_markup))

    def answer_callback_query(self, cid, text=None, **kw):
        self.answers.append(text)

    def answer_inline_query(self, *a, **k): pass
    def _exec_task(self, task, *a, **k): task(*a, **k)
    def reply_to(self, message, text, **kw): return self.send_message(message.chat.id, text, **kw)
    def set_update_listener(self, fn): self.listener = fn
    def process_new_callback_query(self, calls): pass

    def message_handler(self, commands=None, **kw):
        def deco(fn):
            self.message_handlers.append({'filters': {'commands': commands}})
            for c in commands: self.commands[c] = fn
            return fn
        return deco

    def callback_query_handler(self, func=None):
        def deco(fn):
            self.buttons.append((func, fn))
            return fn
        return deco


db.init_db()
db.ensure_big_update_tables()
db.ensure_update2_tables()
db.ensure_update3_tables()
upgrades.init_table()

CHAT, CHAT2, CHAT3 = -9501, -9502, -9503
USERS = [NS(id=9500 + i, username=(f'farm_{i}' if i % 2 else None), first_name=f'<Farm{i}>', is_bot=False) for i in range(8)]
TABLES = ('hryaky', 'chat_barn', 'barn_gifts', 'trips', 'duel_fights', 'duel_teams', 'kid_raids', 'children', 'pregnancies',
          'trachenzebiten', 'cooldowns', 'user_currencies', 'user_inventory', 'user_stats', 'daily_counts', 'hryak_genes',
          'child_stamina', 'daily_bonus', 'chat_settings')

def clean():
    for m in (farm, barn, trips, duels, kids): m.init_tables()
    for c in (CHAT, CHAT2, CHAT3) + tuple(u.id for u in USERS):
        for t in TABLES:
            db._q(f'DELETE FROM {t} WHERE chat_id = %s', (c,))
    db._q("DELETE FROM event_gifts_sent WHERE gift_key LIKE 'duel:-950%%' OR gift_key LIKE 'rematch:-950%%'")
    db._q("DELETE FROM command_usage")
clean()

def pig(user, chat, weight=100, last_feed=None):
    db.save_hryak_to_db(f'{chat}_{user.id}', {
        'user_id': user.id, 'chat_id': chat, 'username': farm.user_name(user), 'name': f'Кабан_{user.id} <b>',
        'weight': weight, 'last_feed': int(time.time()) if last_feed is None else last_feed, 'feed_count': 1,
        'max_weight': weight, 'created_at': int(time.time())})

def get_hryak(user_id, chat_id): return db.get_hryak_from_db(f'{chat_id}_{user_id}')
def weight(user, chat=CHAT): return get_hryak(user.id, chat)['weight']
def coins(user, chat=CHAT): return db.get_user_currency(user.id, chat)['coins']
def give(user, n, chat=CHAT): db.add_coins(user.id, chat, n, apply_skin_bonus=False)
def items(user, item, chat=CHAT):
    row = db._q('SELECT quantity FROM user_inventory WHERE user_id = %s AND chat_id = %s AND item_id = %s', (user.id, chat, item), fetch='one')
    return int(row[0]) if row else 0

wins, went = [], []
bot = FakeBot()
i18n.install(bot)
barn.setup(bot, get_hryak)
trips.setup(bot, get_hryak, on_trip=lambda u, c: went.append(u) or [])
duels.setup(bot, get_hryak, lambda m: (m.reply_to_message.from_user.id, farm.user_name(m.reply_to_message.from_user))
            if m.reply_to_message else (None, None), lambda u, c: wins.append(u) or [])
kids.setup(bot, get_hryak, lambda u, c, n, apply_skin_bonus=True: db.add_xp(u, c, n))
idle.setup(bot, get_hryak, lambda h: 12 * 3600)

LANG = 'uk'
def ctype(chat): return 'supergroup' if chat < 0 else 'private'

def cmd(text, user, chat=CHAT, reply=None):
    """Команда. Повертає останнє повідомлення (текст, кнопки) або None."""
    i18n._ctx.lang = LANG
    n = len(bot.log)
    msg = NS(chat=NS(id=chat, type=ctype(chat)), from_user=user, text='/' + text, message_id=next(bot.mid),
             reply_to_message=NS(from_user=reply) if reply else None)
    bot.commands[text.split()[0]](msg)
    i18n._ctx.lang = None
    return bot.log[-1] if len(bot.log) > n else None

def press(data, user, mid=1, chat=CHAT):
    """Кнопка. Повертає спливний текст."""
    i18n._ctx.lang = LANG
    hit = [fn for f, fn in bot.buttons if f(NS(data=data))]
    assert len(hit) == 1, (data, len(hit))
    n = len(bot.answers)
    hit[0](NS(id='1', data=data, from_user=user, message=NS(chat=NS(id=chat), message_id=mid)))
    i18n._ctx.lang = None
    assert len(bot.answers) == n + 1, f'{data}: на кнопку відповіли {len(bot.answers) - n} разів'
    return bot.answers[-1] or ''

def datas(entry):
    return [b.callback_data for row in (entry[3].keyboard if entry and entry[3] else []) for b in row]

A, B, C, D, E, F = USERS[:6]
for u in USERS[:6]: pig(u, CHAT, 100)

# ---------------- хлів ----------------
check('лише в групах' in cmd('barn', A, A.id)[2], '/barn у приваті кличе в групу')
e = cmd('barn', A)
check('дві дошки' in e[2] and 'barn:give:50' in datas(e) and 'barn:eat' not in datas(e), 'порожній хлів без каші')
check('Корита ще нема' in press('barn:eat', A), 'каші без корита нема')
check('Не вистачає монет: треба 50, а в тебе 0' in press('barn:give:50', A), 'без монет не вкласти')
give(A, 1000)
press('barn:give:200', A)
check(barn.state(CHAT) == (0, 200) and coins(A) == 800, 'внесок списано й записано')
cmd('barn 300', A)
check(barn.state(CHAT) == (1, 0) and coins(A) == 500, 'рівень 1 за 500 монет')
check(any('Хлів виріс! Рівень 1: Корито' in x[2] for x in bot.log), 'про новий рівень сказано в чат')
for junk in ('barn 0', 'barn -5', 'barn abc', 'barn 99999999999'):
    check('Не зрозумів' in cmd(junk, A)[2], f'/{junk} відхилено')
check('+5 кг' in press('barn:eat', A) and weight(A) == 105, 'каша дала 5 кг')
check('вже вилизав' in press('barn:eat', A) and weight(A) == 105, 'друга каша за день не дається')
check('+5 кг' in press('barn:eat', B), 'каша в кожного своя')
give(B, 200000)
have = coins(B)
db._q('UPDATE chat_barn SET level = 9, coins = 19900 WHERE chat_id = %s', (CHAT,))
cmd('barn 1000', B)
check(barn.state(CHAT) == (10, 0) and coins(B) == have - 100, 'зайве понад останній рівень повернуто')
check('уже добудовано' in cmd('barn 50', B)[2] or any('уже добудовано' in x[2] for x in bot.log[-2:]), 'добудований хлів монет не бере')
check(coins(B) == have - 100, 'і нічого не списує')
db._q('UPDATE chat_barn SET level = 0, coins = 0 WHERE chat_id = %s', (CHAT,))
errs = []
def race():
    try: barn.barn_donate(CHAT, B.id, 'b', 100)
    except Exception as ex: errs.append(ex)
ts = [threading.Thread(target=race) for _ in range(6)]
[t.start() for t in ts]; [t.join() for t in ts]
check(barn.state(CHAT) == (1, 100) and not errs, 'шість внесків одночасно не губляться')
check([barn.porridge_kg(n) for n in range(11)] == [0, 5, 5, 10, 10, 10, 20, 20, 20, 35, 50], 'каша за рівнями')
total = sum(p for _n, p, _t in barn.LEVELS)
check(total == 77400, f'увесь хлів коштує {total}')

# ---------------- мандри ----------------
db._q('UPDATE chat_barn SET level = 0, coins = 0 WHERE chat_id = %s', (CHAT,))
e = cmd('trip', C)
check(set(datas(e)) == {f'tr:go:{C.id}:{r}' for r in trips.ROUTES}, 'три маршрути на вибір')
check('чужий хряк' in press(f'tr:go:{C.id}:garden', D), 'чужого хряка не відправити')
press(f'tr:go:{C.id}:garden', C, e[1])
check('почимчикував' in bot.log[-1][2] and went == [C.id], 'хряк пішов, квест зараховано')
check('у мандрах' in cmd('trip', C)[2] and 'уже десь лазить' in press(f'tr:go:{C.id}:city', C), 'другого походу поверх нема')
trips.tick()
check(trips.load(C.id, CHAT)['status'] == 'out', 'раніше часу не вертається')
def back(user):
    db._q('UPDATE trips SET ends_at = %s WHERE user_id = %s AND chat_id = %s', (int(time.time()) - 1, user.id, CHAT))
    n = len(bot.log)
    trips.tick(); trips.tick()
    return bot.log[n:]
new = back(C)
check(len(new) == 1 and 'вернувся' in new[0][2] and len(datas(new[0])) == 2, 'вернувся один раз, з двома кнопками')
tid = trips.load(C.id, CHAT)['id']
w, m = weight(C), coins(C)
check('господар' in press(f'tr:c:{tid}:a', D), 'за чужого хряка не вирішити')
press(f'tr:c:{tid}:a', C, new[0][1])
check(weight(C) == w + 3 and coins(C) == m + 10, 'напевно: +10 монет і +3 кг')
check('закрито' in press(f'tr:c:{tid}:b', C) and coins(C) == m + 10, 'двічі здобич не взяти')
trips.WIN_CHANCE = 0
press(f'tr:go:{C.id}:city', C); back(C)
w, m = weight(C), coins(C)
press(f"tr:c:{trips.load(C.id, CHAT)['id']}:b", C)
check(weight(C) == w - w // 10 and coins(C) == m, f'програний ризик не бере більше 10% ваги ({w} -> {weight(C)})')
trips.WIN_CHANCE = 1
press(f'tr:go:{C.id}:forest', C); back(C)
w, m = weight(C), coins(C)
press(f"tr:c:{trips.load(C.id, CHAT)['id']}:b", C)
check(weight(C) == w + 15 and coins(C) == m + 65, 'вдалий ризик у лісі: 65 монет і 15 кг')
check('набігався' in press(f'tr:go:{C.id}:garden', C) and 'набігався' in cmd('trip', C)[2], 'три походи на день')
press(f'tr:go:{D.id}:garden', D); back(D)
m = coins(D)
db._q('UPDATE trips SET ends_at = %s WHERE user_id = %s', (int(time.time()) - trips.AUTO_AFTER - 5, D.id))
trips.tick()
check(coins(D) == m + 10 and trips.load(D.id, CHAT)['status'] == 'done' and 'вирішив сам' in bot.log[-1][2], 'мовчиш 12 годин, хряк забирає своє сам')
db._q('UPDATE chat_barn SET level = 7 WHERE chat_id = %s', (CHAT,))
check(trips.trips_left(C.id, CHAT) == 1 and trips.seconds_of(CHAT, 'garden') == 3240, 'віз дає четвертий похід, лежанка коротший шлях')
check(barn.trip_loss(CHAT, 20) == 10, 'паркан ріже втрату вдвічі')
db._q('UPDATE chat_barn SET level = 0 WHERE chat_id = %s', (CHAT,))

# ---------------- дуель ----------------
def rest(*users):
    for u in users:
        db._q("DELETE FROM cooldowns WHERE user_id = %s AND kind IN ('duel', 'teamduel')", (u.id,))

check('у групу' in cmd('duel', A, A.id)[2], '/duel у приваті кличе в групу')
e = cmd('duel', E)
acc = datas(e)[0]
check(acc.startswith(f'duel_accept_{E.id}_'), 'виклик із кнопкою')
check('Сам себе' in press(acc, E, e[1]), 'сам із собою не б\'ється')
check('У тебе немає хряка' in press(acc, USERS[7], e[1]), 'без хряка не прийняти')
press(acc, F, e[1])
f = duels._load(db._q('SELECT MAX(id) FROM duel_fights WHERE chat_id = %s', (CHAT,), fetch='one')[0])
check('тисніть удар' in bot.log[-1][2] and bot.log[-1][1] == e[1], 'бій у тому ж повідомленні')
check('не твій бій' in press(f"duel_hit_{f['id']}_ram", A, e[1]), 'глядач не б\'є')
press(f"duel_hit_{f['id']}_ram", E, e[1])
check('Таран' not in bot.log[-1][2].split('🐗 Таран збиває')[0], 'чужого удару не видно')
check('назад не забереш' in press(f"duel_hit_{f['id']}_bite", E, e[1]), 'удар не змінити')
wins.clear()
duels.MIRACLE_CHANCE = 0
real_uniform, real_crit = random.uniform, duels._crit_chance
random.uniform = lambda a, b: (a + b) / 2
duels._crit_chance = lambda u, c: 0
we, wf, me = weight(E), weight(F), coins(E)
press(f"duel_hit_{f['id']}_bite", F, e[1])
lost = wf - weight(F)
check('переміг' in bot.log[-1][2] and wins == [E.id], 'таран збив укус, переміг той, хто вгадав')
check(wf * 0.09 <= lost <= wf * 0.3 and weight(E) - we == max(1, lost // 2), f'на кону 10-30% легшого, половина переможцю (-{lost}, +{weight(E) - we})')
check(coins(E) == me + 20, 'і 20 монет')
s = db.get_user_stats(E.id, CHAT)
check(s['duels_won'] == 1 and db.get_user_stats(F.id, CHAT)['duels_lost'] == 1, 'статистика')
check('уже скінчився' in press(f"duel_hit_{f['id']}_dodge", F, e[1]), 'після бою кнопки мовчать')
check('зализує' in cmd('duel', E)[2], 'кулдаун діє')
check('Реванш можна через' in press(f'duel_rematch_{E.id}_{F.id}', F, e[1]), 'реванш теж чекає кулдаун')
rest(E, F)
press(f'duel_rematch_{E.id}_{F.id}', F, e[1])
check('Кличе' in bot.log[-1][2] and datas(bot.log[-1])[0].endswith(f'_{E.id}'), 'реванш кличе саме суперника')
check('для іншого' in press(datas(bot.log[-1])[0], A, bot.log[-1][1]), 'іменний виклик чужому не прийняти')
def fight(a, b, ma=None, mb=None):
    rest(a, b)
    e = cmd('duel', a)
    press(datas(e)[0], b, e[1])
    fid = db._q('SELECT MAX(id) FROM duel_fights WHERE chat_id = %s', (CHAT,), fetch='one')[0]
    if ma: press(f'duel_hit_{fid}_{ma}', a, e[1])
    if mb: press(f'duel_hit_{fid}_{mb}', b, e[1])
    return fid
m = coins(E)
fight(E, F, 'bite', 'dodge'); fight(E, F, 'dodge', 'ram')
check(coins(E) == m + 40, 'три платні перемоги за день')
fight(E, F, 'dodge', 'ram')
check(coins(E) == m + 40, 'четверта вже без монет')
fid = fight(E, F, 'ram')
duels.tick()
check(not duels._load(fid)['done'], 'до кінця часу бій чекає')
db._q('UPDATE duel_fights SET deadline = 1 WHERE id = %s', (fid,))
duels.tick()
check(duels._load(fid)['done'] and 'навмання' in bot.log[-1][2], 'хто заснув, той б\'є навмання')
db.set_buff(F.id, CHAT, 'shield', 10, 3600) if hasattr(db, 'set_buff') else None
fight(E, F, 'ram', 'bite')
check('Щит' in bot.log[-1][2], 'щит спрацював')
pig(A, CHAT, 26000); pig(B, CHAT, 60)
w = weight(A)
fight(A, B, 'bite', 'ram')
check(w - weight(A) <= 18, f'важкий ризикує лише вагою легшого ({w - weight(A)} кг)')
random.uniform, duels._crit_chance = real_uniform, real_crit
duels.MIRACLE_CHANCE = 0.05
light = sum(duels.fight_result(CHAT, (E.id, 7000), (F.id, 26000), random.choice(list(duels.MOVES)), random.choice(list(duels.MOVES)))['winner'] == 0 for _ in range(400))
check(110 < light < 210, f'7 тонн проти 26 виграє {light / 4:.0f}%')
for old in ('team1_5', 'team2_5', 'team_battle_5'):
    check('застаріла' in press(old, A), f'стара кнопка {old} не мовчить')
i18n._ctx.lang = 'uk'
bot.buttons[2][1](NS(id='1', data='duel_accept_1_2', from_user=A, message=None))
check("не поб'єшся" in bot.answers[-1], 'кнопка під inline-повідомленням пояснює')

# ---------------- стінка на стінку ----------------
for u in (A, B, C, D, E, F): pig(u, CHAT, 1000)
rest(A, B, C, D, E, F)
e = cmd('duelteambattle', A)
one, two, go = datas(e)
check('порівну' in press(go, A, e[1]), 'сам не почнеш')
press(one, B, e[1]); press(two, C, e[1])
check('порівну' in press(go, A, e[1]), '2 на 1 не почнеш')
press(two, D, e[1])
check('стоїть у стінці' in press(go, E, e[1]), 'глядач не починає')
check('вже тут' in press(two, D, e[1]), 'двічі не стати')
press(one, D, e[1]); press(two, D, e[1])
check('(2/3)' in bot.log[-1][2], 'можна перебігти на інший бік')
before = {u.id: weight(u) for u in (A, B, C, D)}
wins.clear()
press(go, A, e[1])
delta = sorted(weight(u) - before[u.id] for u in (A, B, C, D))
check('стінка перемогла' in bot.log[-1][2] and delta == [-50, -50, 25, 25] and len(wins) == 2, f'2 на 2: програли по 5%, виграли половину {delta}')
check('скінчилась' in press(go, A, e[1]), 'другий раз та сама бійка не йде')

# ---------------- малі ----------------
check('Малих у тебе ще нема' in cmd('children', A)[2], 'порожній виводок підказує, що робити')
check('у відповідь' in cmd('breed', A)[2], '/breed без відповіді пояснює')
db._q('DELETE FROM trachenzebiten WHERE chat_id = %s', (CHAT,))
m = coins(B)
cmd('breed', B, reply=A)
kk = kids.kids_of(B.id, CHAT)
check(len(kk) == 1 and coins(B) == m - 100 and 10 <= kk[0]['weight'] <= 60, f"/breed: малий напевно, {kk and kk[0]['weight']} кг")
check('можна через' in cmd('breed', B, reply=A)[2] and coins(B) == m - 100, 'другий раз за добу ні, і без списання')
real_random = random.random
random.random = lambda: 0
db._q('DELETE FROM trachenzebiten WHERE chat_id = %s', (CHAT,))
cmd('trachen', A, reply=C)
random.random = real_random
check('при надії' in bot.log[-1][2], '/trachen може скінчитись вагітністю')
check('курить' in cmd('trachen', A, reply=C)[2], 'кулдаун 12 годин')
check('пологи через' in cmd('pregnancies', A)[2], '/pregnancies показує, коли пологи')
kids.tick()
check(db.get_all_pregnancies(CHAT), 'раніше часу не народжують')
# вагітність, яка висить із минулих тижнів
db._q('UPDATE pregnancies SET due_date = %s WHERE chat_id = %s', (int(time.time()) - 10 * 86400, CHAT))
n = len(bot.log)
kids.tick(); kids.tick()
born = [x for x in bot.log[n:] if 'поповнення' in x[2]]
check(len(born) == 1 and not db.get_all_pregnancies(CHAT), 'стара вагітність народжує сама, один раз')
check('народжуються самі' in cmd('claimchildren', A)[2], '/claimchildren пояснює, що забирати не треба')
db.create_pregnancy(E.id, CHAT, A.id, 'Тато', 'Мати', 2)
db._q('UPDATE pregnancies SET due_date = 1 WHERE chat_id = %s', (CHAT,))
db.set_chat_setting(CHAT, 'autoposts', False)
n = len(bot.log)
kids.tick()
check(len(bot.log) == n and len(kids.kids_of(E.id, CHAT)) == 2, 'пости вимкнено в /settings: народились тихо')
db.set_chat_setting(CHAT, 'autoposts', True)
for _ in range(12): kids.make_kid(D.id, CHAT, D.id, A.id)
check(len(kids.kids_of(D.id, CHAT)) == kids.MAX_KIDS and 'Місця нема' in cmd('trachen', D, reply=A)[2], 'не більше десяти малих')
check(kids.raid_value(D.id, CHAT) <= kids.RAID_CAP, f'рейд десяти малих: {kids.raid_value(D.id, CHAT)} монет')
press(f'kid:raid:{D.id}:coins', D)
check('вже в рейді' in press(f'kid:raid:{D.id}:coins', D), 'другий рейд поверх не йде')
m = coins(D)
kids.tick()
check(coins(D) == m, 'раніше часу здобичі нема')
db._q('UPDATE kid_raids SET ends_at = 1 WHERE chat_id = %s', (CHAT,))
kids.tick(); kids.tick()
check(0 < coins(D) - m <= kids.RAID_CAP * 1.2 and 'вернулися з рейду' in bot.log[-1][2], f'здобич прийшла сама: {coins(D) - m}')
check('відсипаються' in cmd('childraid', D)[2], 'після рейду кулдаун')
db._q("DELETE FROM cooldowns WHERE kind = 'kidraid'")
v = items(D, 'vitamins')
press(f'kid:raid:{D.id}:food', D)
db._q('UPDATE kid_raids SET ends_at = 1 WHERE chat_id = %s', (CHAT,))
kids.tick()
check(1 <= items(D, 'vitamins') - v <= 3, 'рейд по харчі дає вітаміни')
kid = kids.kids_of(D.id, CHAT)[0]
check('Чужих малих' in press(f"kid:card:{D.id}:{kid['id']}", A), 'чужої картки не відкрити')
press(f"kid:card:{D.id}:{kid['id']}", D)
give(D, 500)
check('+5 кг' in press(f"kid:train:{D.id}:{kid['id']}", D) and 'хекає' in press(f"kid:train:{D.id}:{kid['id']}", D), 'тренування раз на 12 годин')
db._q('UPDATE children SET weight = 13000 WHERE id = %s', (kid['id'],))
m = coins(D)
press(f"kid:sac:{D.id}:{kid['id']}", D); press(f"kid:sacyes:{D.id}:{kid['id']}", D)
check(coins(D) - m == kids.SACRIFICE_COINS_MAX, 'тонна малого більше не дає тисяч монет')
check('вже нема' in press(f"kid:sacyes:{D.id}:{kid['id']}", D) and coins(D) - m == kids.SACRIFICE_COINS_MAX, 'двічі одного малого не віддати')
cmd('childduel', D, reply=B)
check('побились' in bot.log[-1][2] and 'в синцях' in cmd('childduel', D, reply=B)[2], '/childduel раз на 6 годин')
ids = [k['id'] for k in kids.kids_of(D.id, CHAT)]
db._q('DELETE FROM children WHERE id = %s', (ids.pop(),))
cmd(f'childmarry {ids[0]} {ids[1]}', D)
check('онук' in bot.log[-1][2], '/childmarry дає онука')
cmd(f'renamechild {ids[0]} <i>Боб_*', D)
check('&lt;i&gt;Боб_*' in bot.log[-1][2], 'ім\'я малого не ламає розмітку')
for c in (f'childinfo {ids[0]}', f'childtrain {ids[0]}', 'childtop', 'childbonus', 'childstamina_upgrade', 'childclaim', 'childinfo', 'sacrificechild', 'renamechild', 'childmarry'):
    check(cmd(c, D), f'/{c} відповідає')
check(kids.squad_level(D.id, CHAT) == 2, 'вишкіл підріс')

# ---------------- /now і підказка ----------------
pig(E, CHAT, 500)
e = cmd('now', E)
check('Денний бонус'.lower() in e[2].lower() and f'tr:menu:{E.id}' in datas(e), '/now показує, що можна робити')
from telebot import types
base = types.InlineKeyboardMarkup(); base.add(types.InlineKeyboardButton('x', callback_data='x'))
extra, markup = idle.hint(E.id, CHAT, base)
btns = [b.callback_data for row in markup.keyboard for b in row]
check('чим зайнятись' in extra and btns[-1] == 'x' and 'nb:feed' not in btns, f'підказка під «Ще рано»: {btns}')
check(cmd('now', E, E.id), '/now у приваті без хряка кличе в /grow')
pig(E, E.id, 50)
check(cmd('now', E, E.id) and 'duel_start' not in datas(bot.log[-1]), '/now у приваті без дуелі')

# ---------------- лічильник ----------------
bot.message_handlers.append({'filters': {'commands': ['feed']}})
farm.install_counter(bot)
bot.listener([NS(text='/feed 10'), NS(text='/feed@trash1161_bot'), NS(text='/unknown'), NS(text='привіт'), NS(text=None)])
bot.process_new_callback_query([NS(data='tr:menu:123456'), NS(data='nb:feed'), NS(data=None)])
rep = dict(farm.usage_report(7))
check(rep.get('/feed') == 2 and '/unknown' not in rep and rep.get('кнопка tr:menu') == 1, f'лічильник: {rep}')

# ---------------- фоновий потік не падає від однієї поганої справи ----------------
seen = []
def broken(): raise RuntimeError('перевірка')
farm.JOBS[:] = [broken, lambda: seen.append(1)]
farm.run_jobs()
check(seen == [1], 'одна зламана справа не зупиняє решту')

# ---------------- переклади й довжини ----------------
CYR = re.compile('[А-Яа-яІіЇїЄєҐґ]')
UKR = re.compile('[ІіЇїЄєҐґ]')
def strip_names(t):
    t = html.unescape(t)   # П'ятачок у повідомленні лежить як П&#x27;ятачок
    t = re.sub(r'Кабан_\d+ <b>', '', t)
    for n in kids.NAMES: t = t.replace(n, '')
    return t
bad = {}
for u in USERS[:6]: pig(u, CHAT2, 300, last_feed=0)
for lang in ('en', 'ru'):
    LANG = lang
    rx = CYR if lang == 'en' else UKR
    db._q('DELETE FROM cooldowns WHERE chat_id = %s', (CHAT2,))
    db._q('DELETE FROM trachenzebiten WHERE chat_id = %s', (CHAT2,))
    db._q('DELETE FROM daily_counts WHERE chat_id = %s', (CHAT2,))
    db._q('DELETE FROM trips WHERE chat_id = %s', (CHAT2,))
    for u in USERS[:6]:
        db._q('''INSERT INTO user_languages (user_id, language) VALUES (%s, %s)
                 ON CONFLICT (user_id) DO UPDATE SET language = EXCLUDED.language''', (u.id, lang))
    i18n._lang_cache.clear()
    n, an = len(bot.log), len(bot.answers)
    give(A, 5000, CHAT2)
    e = cmd('barn', A, CHAT2); cmd('barn 600', A, CHAT2); cmd('barn x', A, CHAT2); cmd('barn', A, A.id)
    press('barn:eat', A, 1, CHAT2); press('barn:eat', A, 1, CHAT2); press('barn:give:1000', B, 1, CHAT2)
    for lvl in range(0, 11):
        db._q('UPDATE chat_barn SET level = %s, coins = 0 WHERE chat_id = %s', (lvl, CHAT2))
        cmd('barn', A, CHAT2)
        if lvl: barn_lang = i18n._ctx.lang; i18n._ctx.lang = lang; barn._announce(CHAT2, A.id, 'x', lvl); i18n._ctx.lang = None
    cmd('barn 50', A, CHAT2)
    for route in trips.ROUTES:
        for scene in range(len(SCENES[route])):
            for pick, chance in (('a', 1), ('b', 1), ('b', 0)):
                trips.WIN_CHANCE = chance
                db._q('DELETE FROM trips WHERE chat_id = %s', (CHAT2,)); db._q('DELETE FROM daily_counts WHERE chat_id = %s', (CHAT2,))
                cmd('trip', A, CHAT2); press(f'tr:go:{A.id}:{route}', A, 1, CHAT2); cmd('trip', A, CHAT2)
                db._q('UPDATE trips SET ends_at = 1, scene = %s WHERE chat_id = %s', (scene, CHAT2))
                db._q('UPDATE trips SET ends_at = %s WHERE chat_id = %s', (int(time.time()) - 1, CHAT2))
                trips.tick()
                press(f'tr:go:{A.id}:{route}', A, 1, CHAT2)
                press(f"tr:c:{trips.load(A.id, CHAT2)['id']}:{pick}", A, 1, CHAT2)
    for a, b in itertools.product(duels.MOVES, repeat=2):
        db._q('DELETE FROM cooldowns WHERE chat_id = %s', (CHAT2,))
        e = cmd('duel', A, CHAT2); press(datas(e)[0], B, e[1], CHAT2)
        fid = db._q('SELECT MAX(id) FROM duel_fights WHERE chat_id = %s', (CHAT2,), fetch='one')[0]
        press(f'duel_hit_{fid}_{a}', A, e[1], CHAT2); press(f'duel_hit_{fid}_{b}', B, e[1], CHAT2)
    cmd('duel', A, CHAT2); press('duel_rules', A, 1, CHAT2); press('team1_1', A, 1, CHAT2)
    e = cmd('duelteambattle', A, CHAT2); o, t, g = datas(e)
    press(g, A, e[1], CHAT2); press(t, C, e[1], CHAT2); press(t, D, e[1], CHAT2); press(o, B, e[1], CHAT2); press(g, A, e[1], CHAT2)
    db._q('DELETE FROM children WHERE chat_id = %s', (CHAT2,))
    cmd('children', B, CHAT2); cmd('pregnancies', B, CHAT2); cmd('childtop', B, CHAT2); cmd('childinfo', B, CHAT2)
    random.random = lambda: 0
    cmd('trachen', A, CHAT2, reply=B)
    random.random = real_random
    cmd('trachen', A, CHAT2, reply=B); cmd('pregnancies', A, CHAT2); cmd('claimchildren', A, CHAT2)
    db._q('UPDATE pregnancies SET due_date = 1 WHERE chat_id = %s', (CHAT2,)); kids.tick()
    give(B, 5000, CHAT2); db._q('DELETE FROM trachenzebiten WHERE chat_id = %s', (CHAT2,))
    cmd('breed', B, CHAT2); cmd('breed', B, CHAT2, reply=A); cmd('breed', B, CHAT2, reply=A); kids.make_kid(A.id, CHAT2, A.id, B.id)
    k1 = kids.make_kid(B.id, CHAT2, A.id, B.id); k2 = kids.kids_of(B.id, CHAT2)[0]
    for act in ('list', f"card:{k1['id']}", f"train:{k1['id']}", f"train:{k1['id']}"):
        p = act.split(':'); press(f"kid:{p[0]}:{B.id}" + (f':{p[1]}' if len(p) > 1 else ''), B, 1, CHAT2)
    press(f'kid:raid:{B.id}:coins', B, 1, CHAT2); press(f'kid:raid:{B.id}:coins', B, 1, CHAT2); cmd('childclaim', B, CHAT2); cmd('children', B, CHAT2)
    for tale in kids.RAID_TALES:
        real_choice = random.choice
        i18n._ctx.lang = lang
        bot.send_message(CHAT2, tale)
        i18n._ctx.lang = None
    db._q('UPDATE kid_raids SET ends_at = 1 WHERE chat_id = %s', (CHAT2,)); kids.tick(); cmd('children', B, CHAT2); cmd('childraid', B, CHAT2)
    for c in ('childtop', 'childbonus', 'childstamina_upgrade', 'childclaim', 'renamechild', 'childmarry', 'sacrificechild', 'childduel', f"renamechild {k1['id']} Bob",
              f"childmarry {k1['id']} {k2['id'] if k2['id'] != k1['id'] else kids.kids_of(B.id, CHAT2)[1]['id']}"):
        cmd(c, B, CHAT2)
    cmd('childduel', B, CHAT2, reply=A); cmd('childduel', B, CHAT2, reply=A)
    press(f"kid:sac:{B.id}:{k1['id']}", B, 1, CHAT2); press(f"kid:sacyes:{B.id}:{k1['id']}", B, 1, CHAT2); press(f"kid:card:{B.id}:{k1['id']}", B, 1, CHAT2)
    for lvl in (0, 1):
        db._q('UPDATE chat_barn SET level = %s WHERE chat_id = %s', (lvl, CHAT2))
        db._q("DELETE FROM daily_counts WHERE chat_id = %s", (CHAT2,)); db._q("DELETE FROM trips WHERE chat_id = %s", (CHAT2,))
        for u in (A, B): cmd('now', u, CHAT2)
        db._q('DELETE FROM cooldowns WHERE chat_id IN (%s, 0)', (CHAT2,))
        for u in (A, B): cmd('now', u, CHAT2)
    texts = [x[2] for x in bot.log[n:]] + [b.text for x in bot.log[n:] if x[3] for row in x[3].keyboard for b in row]
    texts += [a for a in bot.answers[an:] if a]
    for t in texts:
        if rx.search(strip_names(t)): bad.setdefault(lang, set()).add(' '.join(strip_names(t).split())[:160])
    print(f'     {lang}: перевірено {len(texts)} текстів', flush=True)
LANG = 'uk'
check(not bad, 'усе перекладено на en і ru')
for lang, ts in bad.items():
    for t in sorted(ts)[:25]: print('     ', lang, t)

long_answers = [a for a in bot.answers if a and len(a) > 200]
check(not long_answers, f'спливні вікна до 200 символів {long_answers[:2]}')
long_data = [d for x in bot.log for d in datas(x) if len(d.encode()) > 64]
check(not long_data, f'дані кнопок до 64 байтів {long_data[:2]}')
opened = [x[2][:120] for x in bot.log if any(x[2].count(f'<{t}>') + x[2].count(f'<{t} ') != x[2].count(f'</{t}>') for t in ('b', 'a', 'i'))]
check(not opened, f'HTML закрито скрізь {opened[:2]}')
check(not [x for x in bot.log if '—' in x[2]], 'нема довгих тире')

clean()
db._q('DELETE FROM user_languages WHERE user_id BETWEEN 9500 AND 9510')
print('ALL OK' if ok else 'SOME FAILED', flush=True)
os._exit(0 if ok else 1)
