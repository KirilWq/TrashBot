"""Ігри /bomb і /rat: повні раунди з кількома гравцями, перезапуск посеред гри, дві копії бота,
денна межа нагород і переклади. Справжня база (DATABASE_URL), фальшивий бот.

Run: DATABASE_URL=postgresql://... python tests/party_games_test.py ."""
import os, sys, re, time, itertools, threading
from types import SimpleNamespace as NS
sys.path.insert(0, os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else '.'))
import db
import i18n
import party_games as pg
from party_words import THEMES

ok = True
def check(cond, msg):
    global ok
    print(('OK   ' if cond else 'FAIL ') + msg, flush=True)
    ok = ok and bool(cond)


class FakeBot:
    """Пише все, що бачить чат, уже перекладеним (через i18n.install, як у справжнього бота)."""
    def __init__(self):
        self.mid = itertools.count(1)
        self.log, self.answers, self.handlers, self.buttons = [], [], {}, None
        self.lock = threading.Lock()

    def send_message(self, chat_id, text, reply_markup=None, **kw):
        with self.lock:
            m = next(self.mid)
            self.log.append(('send', chat_id, m, text, reply_markup))
        return NS(message_id=m)

    def edit_message_text(self, text, chat_id=None, message_id=None, reply_markup=None, **kw):
        with self.lock:
            self.log.append(('edit', chat_id, message_id, text, reply_markup))

    def answer_callback_query(self, cid, text=None, **kw):
        self.answers.append(text)

    def answer_inline_query(self, *a, **k): pass
    def _exec_task(self, task, *a, **k): task(*a, **k)
    def reply_to(self, message, text, **kw): return self.send_message(message.chat.id, text, **kw)

    def message_handler(self, commands=None, **kw):
        def deco(fn):
            for c in commands: self.handlers[c] = fn
            return fn
        return deco

    def callback_query_handler(self, func=None):
        def deco(fn):
            self.buttons = fn
            return fn
        return deco


db.init_db()
db.ensure_update2_tables()
db.ensure_update3_tables()
pg._tables()
CHATS = (-9001, -9002, -9003, -9004)
USERS = [NS(id=9100 + i, username=(f'pl_{i}' if i % 2 else None), first_name=f'Player{i}') for i in range(10)]
def clean():
    for c in CHATS:
        for t in ('party_games', 'cooldowns', 'user_currencies'):
            db._q(f'DELETE FROM {t} WHERE chat_id = %s', (c,))
    db._q('DELETE FROM party_paid WHERE user_id BETWEEN 9100 AND 9200')
clean()

# Швидкі таймери: логіка та сама, тест не чекає хвилинами
REAL = {k: getattr(pg, k) for k in ('BOMB_FUSE', 'BOMB_STICKY', 'RAT_TALK', 'RAT_VOTE', 'RAT_GUESS')}
pg.BOMB_FUSE = (0.6, 0.9)
pg.BOMB_STICKY = 0
pg.DRAW_PAUSE = 0.01
pg.RAT_TALK = pg.RAT_VOTE = pg.RAT_GUESS = 30

bot = FakeBot()
i18n.install(bot)
pg.setup(bot)

def cmd(name, chat, user, ctype='supergroup'):
    i18n._ctx.lang = LANG
    bot.handlers[name](NS(chat=NS(id=chat, type=ctype), from_user=user, text='/' + name))

def press(data, chat, user):
    i18n._ctx.lang = LANG
    n = len(bot.answers)
    bot.buttons(NS(id='1', data=data, from_user=user, message=NS(chat=NS(id=chat))))
    return bot.answers[-1] if len(bot.answers) > n else None

def wait(cond, sec=8):
    end = time.time() + sec
    while time.time() < end:
        if cond(): return True
        time.sleep(0.03)
    return False

def said(chat, part):
    with bot.lock:
        return any(e[1] == chat and part in e[3] for e in bot.log)

def coins(u, chat):
    row = db._q('SELECT coins FROM user_currencies WHERE user_id = %s AND chat_id = %s', (u.id, chat), fetch='one')
    return int(row[0]) if row else 0

def gather(name, chat, users):
    cmd(name, chat, users[0])
    gid = pg.load(chat)['id']
    for u in users[1:]:
        press(f'pg_j_{gid}', chat, u)
    return gid

LANG = 'uk'

# ---------------- /bomb ----------------
C = CHATS[0]
cmd('bomb', 9100, USERS[0], 'private')
check(said(9100, 'групу'), '/bomb у приваті кличе в групу')
gid = gather('bomb', C, USERS[:4])
g = pg.load(C)
check(len(g['st']['players']) == 4 and g['phase'] == 'join', 'четверо записались')
check(50 < g['next_at'] - time.time() <= 60, '/bomb збирає гравців 60 секунд')
check(press(f'pg_j_{gid}', C, USERS[1]) == 'Ти вже в грі.', 'двічі не записатись')
check('той, хто зібрав' in press(f'pg_s_{gid}', C, USERS[2]), 'почати раніше може лише той, хто зібрав')
cmd('rat', C, USERS[2])
check(said(C, 'вже йде гра'), 'друга гра в чаті не починається')
press(f'pg_s_{gid}', C, USERS[0])
check(wait(lambda: pg.load(C)['phase'] == 'hot'), 'раунд почався')
g = pg.load(C)
holder = g['st']['holder']
other = next(u for u in USERS[:4] if u.id != holder)
hold = next(u for u in USERS[:4] if u.id == holder)
check('не в тебе' in press(f'pg_t_{gid}_{holder}', C, other), 'чужий лантух не кинеш')
check(press(f'pg_t_{gid}_{other.id}', C, hold) == '💨 Полетів', 'тримач кидає далі')
g = pg.load(C)
check(g['phase'] != 'hot' or g['st']['round'] > 1 or holder not in pg.bomb_targets(g), 'назад тому самому не можна, коли грає четверо')
check(wait(lambda: pg.load(C)['phase'] == 'done'), 'гра дійшла до кінця')
check(wait(lambda: said(C, 'Сухим вийшов тільки')), 'оголошено переможця')
winner = next(u for u in USERS if u.id == pg.load(C)['st']['alive'][0])
check(wait(lambda: coins(winner, C) == 30), f'переможець отримав 30 монет ({coins(winner, C)})')
with bot.lock:
    booms = sum(1 for e in bot.log if e[1] == C and 'Бабах' in e[3])
check(booms == 3, f'троє вилетіли, три вибухи ({booms})')
check('скінчилась' in press(f'pg_j_{gid}', C, USERS[5]), 'стара кнопка каже, що гра скінчилась')
cmd('bomb', C, USERS[0])
check(said(C, 'Хлів ще відмивають'), 'між іграми є пауза')

# Не набралось людей
C = CHATS[1]
cmd('bomb', C, USERS[0])
gid = pg.load(C)['id']
check('замало' in press(f'pg_s_{gid}', C, USERS[0]), 'сам із собою не почнеш')
db._q('UPDATE party_games SET next_at = 0, version = version + 1 WHERE chat_id = %s', (C,))
pg._wake(C, gid)
check(wait(lambda: said(C, 'Не набралось людей')), 'без гравців гра скасовується')
check(wait(lambda: 0 < db.claim_cooldown(0, C, 'party_bomb', pg.COOLDOWN)[1] <= pg.RETRY_AFTER), 'після скасування пауза коротша')

# Одночасні натискання не губляться
C = CHATS[2]
cmd('bomb', C, USERS[0])
gid = pg.load(C)['id']
ts = [threading.Thread(target=press, args=(f'pg_j_{gid}', C, u)) for u in USERS[1:7]]
[t.start() for t in ts]; [t.join() for t in ts]
check(len(pg.load(C)['st']['players']) == 7, f"семеро записались одночасно ({len(pg.load(C)['st']['players'])})")
db._q("UPDATE party_games SET phase = 'done', version = version + 1 WHERE chat_id = %s", (C,))
db._q('DELETE FROM cooldowns WHERE chat_id = %s', (C,))

# ---------------- /rat ----------------
def rat_round(chat, users, lang='uk'):
    global LANG
    LANG = lang
    db._q('DELETE FROM cooldowns WHERE chat_id = %s', (chat,))
    gid = gather('rat', chat, users)
    check(290 < pg.load(chat)['next_at'] - time.time() <= 300, '/rat збирає гравців 5 хвилин')
    press(f'pg_s_{gid}', chat, users[0])
    check(wait(lambda: pg.load(chat)['phase'] == 'talk'), f'/rat почався ({lang})')
    g = pg.load(chat)
    rat = next(u for u in users if u.id == g['st']['rat'])
    return gid, rat, [u for u in users if u is not rat], g

def to_vote(gid, chat, users):
    for u in users[:len(users) // 2 + 1]:
        press(f'pg_r_{gid}', chat, u)
    return wait(lambda: pg.load(chat)['phase'] == 'vote')

C = CHATS[2]
gid, rat, hogs, g = rat_round(C, USERS[:4])
word = THEMES[g['st']['theme']]['uk']['words'][g['st']['word']]
check(all(word in press(f'pg_w_{gid}', C, h) for h in hogs), 'хряки бачать слово')
a = press(f'pg_w_{gid}', C, rat)
check('щур' in a and word not in a, 'щур слова не бачить')
check(press(f'pg_w_{gid}', C, USERS[8]) == 'Ти не в грі.', 'чужий слова не бачить')
with bot.lock:
    leaked = [e for e in bot.log if e[1] == C and word in e[3]]
check(not leaked, 'слово не потрапило в чат до кінця гри')
check(to_vote(gid, C, USERS[:4]), 'більшість починає голосування раніше')

# Перезапуск бота посеред голосування. Старий потік лишається живим: це друга копія бота під час деплою
time.sleep(0.4)
db._q('UPDATE party_games SET next_at = %s WHERE chat_id = %s', (time.time() - 5, C))
pg._threads.clear()
check(pg.resume() >= 1, 'після перезапуску гра продовжується')
g = pg.load(C)
check(g['phase'] == 'vote' and g['next_at'] > time.time() + 5, 'і голосування ще має час')
check('хитра' in press(f'pg_v_{gid}_{rat.id}', C, rat), 'за себе голосувати не можна')
for h in hogs:
    press(f'pg_v_{gid}_{rat.id}', C, h)
press(f'pg_v_{gid}_{hogs[0].id}', C, rat)
check(wait(lambda: pg.load(C)['phase'] == 'guess'), 'щура спіймали, він вгадує')
wrong = next(i for i in g['st']['options'] if i != g['st']['word'])
check(press(f'pg_g_{gid}_{wrong}', C, hogs[0]) == 'Вгадує лише щур.', 'хряк за щура не вгадує')
c0 = {u.id: coins(u, C) for u in USERS[:4]}
press(f'pg_g_{gid}_{wrong}', C, rat)
check(wait(lambda: said(C, 'Хряки відбили кукурудзу')), 'щур схибив, хряки виграли')
check(wait(lambda: all(coins(h, C) - c0[h.id] == 15 for h in hogs)), 'кожен, хто голосував правильно, має 15 монет')
check(coins(rat, C) == c0[rat.id], 'щур нічого не отримав')
time.sleep(0.5)
with bot.lock:
    finals = sum(1 for e in bot.log if e[1] == C and e[0] == 'send' and 'Хряки відбили кукурудзу' in e[3])
check(finals == 1, f'дві копії гри не задублювали фінал ({finals})')

# Щур вгадує слово
db._q('DELETE FROM party_paid WHERE user_id BETWEEN 9100 AND 9200')
gid, rat, hogs, g = rat_round(C, USERS[:3])
to_vote(gid, C, USERS[:3])
for h in hogs: press(f'pg_v_{gid}_{rat.id}', C, h)
press(f'pg_v_{gid}_{hogs[0].id}', C, rat)
wait(lambda: pg.load(C)['phase'] == 'guess')
before = coins(rat, C)
press(f"pg_g_{gid}_{g['st']['word']}", C, rat)
check(wait(lambda: coins(rat, C) - before == 30), 'щур вгадав слово і отримав 30 монет')

# Нічия: щур утік
gid, rat, hogs, g = rat_round(C, USERS[:3])
to_vote(gid, C, USERS[:3])
db._q('UPDATE party_games SET next_at = 0, version = version + 1 WHERE chat_id = %s', (C,))
pg._wake(C, gid)
check(wait(lambda: said(C, 'Хряки не домовились')), 'ніхто не проголосував, щур утік')

# Денна межа нагород
db._q('DELETE FROM party_paid WHERE user_id BETWEEN 9100 AND 9200')
db._q('INSERT INTO user_currencies (user_id, chat_id, coins, xp, level) VALUES (9151, %s, 0, 0, 7), (9152, %s, 0, 0, 104)',
      (CHATS[3], CHATS[3]))
got = [pg.bomb_reward(9150, CHATS[3], 10) for _ in range(5)]
check(got == [10, 10, 10, 0, 0], f'монети лише за 3 перемоги на добу ({got})')

got = [pg.rat_reward(9151, CHATS[3], 30), pg.bomb_reward(9152, CHATS[3], 30), pg.bomb_reward(9152, CHATS[3], 70)]
check(got == [39, 90, 210], f'нагорода росте з рівнем: 7-й має 39 з 30, 104-й не більше ніж утричі ({got})')
table = [pg.coins_at_level(30, n) for n in range(1, 200)]
check(table[0] == 30 and table == sorted(table) and max(table) == 90, 'від 30 на 1-му рівні до 90, без стрибків униз')

# Гра, покинута давно, після перезапуску не оживає
C = CHATS[3]
LANG = 'uk'
cmd('bomb', C, USERS[0])
db._q('UPDATE party_games SET updated_at = 1, next_at = 1 WHERE chat_id = %s', (C,))
pg._threads.clear()
pg.resume()
check(pg.load(C)['phase'] == 'done', 'стара гра закрита після перезапуску')

# ---------------- Переклади ----------------
for k, v in REAL.items():  # тексти містять справжні числа
    setattr(pg, k, v)

def leftovers(text, lang):
    """Що лишилось українською (або кирилицею для en). Імена, слова й теми вже без маркерів, тож їх не рахуємо."""
    text = i18n._NT_SPLIT.sub('', text)
    text = i18n.translate(text, lang)
    return re.findall(r'[А-Яа-яЁёІіЇїЄєҐґ]+' if lang == 'en' else r'\w*[ІіЇїЄєҐґ]\w*', text)

bad = {}
def scan(lang, *texts):
    for t in texts:
        if t and leftovers(t, lang):
            bad.setdefault(lang, set()).add(t[:90])

def screens():
    """Усі тексти гри до перекладу."""
    out = []
    def show(g):
        t, kb = pg.view(g)
        out.append(t)
        out.extend(b.text for row in kb.keyboard for b in row)
    for kind, n in (('bomb', 4), ('rat', 4)):
        for few in (True, False):
            g = {'chat_id': -1, 'id': 1, 'kind': kind, 'phase': 'join', 'version': 0, 'next_at': 0, 'updated_at': 0,
                 'st': {'lang': LANG, 'host': 1, 'players': [[i, f'p{i}'] for i in range(1, (1 if few else n) + 1)]}}
            show(g)
            out.append(pg.STEPS['join'](g, 0)[0])
            if few: continue
            while g['phase'] != 'done':
                show(g)
                if g['phase'] == 'vote' and catch: g['st']['votes'] = {'1': g['st']['rat'], '2': g['st']['rat']}
                if g['phase'] == 'vote' and wrongly: g['st']['votes'] = {'9': next(i for i in range(1, 5) if i != g['st']['rat'])}
                if g['phase'] == 'guess' and guess is not None:
                    g['st']['guess'] = g['st']['word'] if guess else next(i for i in g['st']['options'] if i != g['st']['word'])
                close, fin = pg.STEPS[g['phase']](g, 0)
                out.append(close)
                if fin:
                    pay, final = fin
                    out += [final({u: 10 for u in pay}), final({})]
    return out

src = open(os.path.join(os.path.dirname(os.path.abspath(pg.__file__)), 'party_games.py'), encoding='utf-8').read()
notes = [m for m in re.findall(r'return (?:False|True), f?"([^"]+)"', src)]
notes += [m for m in re.findall(r'return f?"([^"]+)"', src) if '\\n' not in m and 'PAID_PER_DAY' not in m]
notes += list(pg.BOOMS) + [pg.GONE]
notes += ["Лантух не в тебе. Радій.", "Ти не в грі.", "❌ Гра не завелась. Спробуй за хвилину.",
          "Гнойова бомба: кидай, поки не рвонуло (2–8 гравців)", "Щур у хліві: хто не знає слова (3–10 гравців)"]
for LANG in ('en', 'ru'):
    for catch, wrongly, guess in ((False, False, None), (False, True, None), (True, False, None), (True, False, True), (True, False, False)):
        scan(LANG, *screens())
    scan(LANG, *[re.sub(r'\{[^}]*\}', '1', n) for n in notes])
check(not bad, f'усе перекладено на en і ru {({l: sorted(t)[:5] for l, t in bad.items()}) or ""}')
for th in THEMES:
    if len({len(th[l]['words']) for l in ('uk', 'en', 'ru')}) != 1 or any(len(set(th[l]['words'])) != len(th[l]['words']) for l in th):
        check(False, f"тема «{th['uk']['name']}»: різна кількість слів або повтори")
longest = max(len(i18n.translate(f"🐷 Ти хряк. Слово: {w}. Прямо його не кажи.", l)) for th in THEMES for l in th for w in th[l]['words'])
check(longest <= 200, f'підказка влазить у ліміт Telegram ({longest})')
check('—' not in src, 'у текстах нема довгих тире')

clean()
print('ALL OK' if ok else 'SOME FAILED', flush=True)
os._exit(0 if ok else 1)
