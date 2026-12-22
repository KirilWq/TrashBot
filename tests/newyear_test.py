"""Новорічна ніч: дати й час за Києвом, пости раз на чат, таз олів'є, тости, нагороди, перезапуск, підсумки, переклади.
Справжня база (DATABASE_URL), фальшивий Telegram API і підмінений годинник.

Run: DATABASE_URL=postgresql://... python tests/newyear_test.py ."""
import os, sys, re, json, time, itertools, threading, logging
sys.path.insert(0, os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else '.'))
os.environ.setdefault('BOT_TOKEN', '123456:FAKE')
os.environ.setdefault('PORT', '18082')
import telebot
from telebot import apihelper

_mid = itertools.count(9000)
CALLS = []   # (method, params, час за підміненим годинником)
BOTU = {"id": 999, "is_bot": True, "first_name": "TB", "username": "trash_bot"}
NOW = [0.0]
KICKED = set()


def user(uid):
    return {"id": uid, "is_bot": False, "first_name": f"U{uid}", "username": f"ny_user_{uid}"}


def chat(cid):
    return {"id": cid, "type": "private" if cid > 0 else "supergroup", "title": "Трешня", "first_name": "A"}


class R:
    status_code, reason = 200, 'OK'
    def __init__(s, res): s._j = {"ok": True, "result": res}; s.text = json.dumps(s._j)
    def json(s): return s._j


def sender(method, url, params=None, files=None, **kw):
    m = url.rsplit('/', 1)[-1]
    p = dict(params or {})
    cid = int(p.get('chat_id', -100) or -100)
    CALLS.append((m, p, NOW[0]))
    if m.startswith('send') and cid in KICKED:
        raise Exception('Forbidden: bot was kicked from the supergroup chat')
    if m == 'getMe': return R(BOTU)
    if m == 'getChat': return R(chat(cid))
    if m == 'getChatMember': return R({"user": user(1), "status": "member"})
    if m == 'getChatAdministrators': return R([])
    if m.startswith('send') or m.startswith('edit'):
        return R({"message_id": next(_mid), "date": int(time.time()), "chat": chat(cid), "from": BOTU, "text": "x",
                  "photo": [{"file_id": "f", "file_unique_id": "u", "width": 1, "height": 1}]})
    return R(True)


apihelper.CUSTOM_REQUEST_SENDER = sender
_real_sleep = time.sleep
time.sleep = lambda s: None if threading.current_thread() is threading.main_thread() else _real_sleep(s)
errors = []


class Cap(logging.Handler):
    def emit(self, r):
        if r.levelno >= logging.ERROR: errors.append(r.getMessage()[:300])


logging.getLogger().addHandler(Cap())
import bot as B
import db as D
import i18n
import newyear_night as N
import update_posts as UP
B.bot.threaded = False
errors.clear()
fails = []


def check(cond, what):
    print(('OK   ' if cond else 'FAIL ') + what)
    if not cond:
        fails.append(what)


def nap(s):
    NOW[0] += max(0, s)


N.clock = lambda: NOW[0]
N.nap = nap
upd = itertools.count(1)


def process(d):
    d['update_id'] = next(upd)
    B.bot.process_new_updates([telebot.types.Update.de_json(d)])


def cmd(text, cid, uid):
    process({"message": {"message_id": next(_mid), "date": int(time.time()), "chat": chat(cid), "from": user(uid), "text": text,
                         "entities": [{"type": "bot_command", "offset": 0, "length": len(text)}]}})


def press(data, cid, uid):
    """Повертає текст відповіді на натискання."""
    n = len(CALLS)
    process({"callback_query": {"id": str(next(_mid)), "from": user(uid), "chat_instance": "1", "data": data,
                                "message": {"message_id": 77, "date": int(time.time()), "chat": chat(cid), "from": BOTU, "text": "x"}}})
    return next((c[1].get('text') or '' for c in CALLS[n:] if c[0] == 'answerCallbackQuery'), None)


def sent(cid, since, *methods):
    return [c for c in CALLS[since:] if c[0] in (methods or ('sendMessage', 'sendPhoto')) and int(c[1].get('chat_id', 0)) == cid]


def buttons(c):
    """Підписи кнопок (Telegram отримує їх як JSON з \\u-кодами)."""
    return ' '.join(b['text'] for row in json.loads(c[1].get('reply_markup') or '{}').get('inline_keyboard', []) for b in row)


def body(c):
    return str(c[1].get('text') or c[1].get('caption') or '')


def energy(uid, cid):
    row = D._q("SELECT quantity FROM user_inventory WHERE user_id=%s AND chat_id=%s AND item_id='energy'", (uid, cid), fetch='one')
    return int(row[0]) if row else 0


def coins(uid, cid):
    row = D._q("SELECT coins FROM user_currencies WHERE user_id=%s AND chat_id=%s", (uid, cid), fetch='one')
    return int(row[0]) if row else 0


EVENT = D._q("SELECT id FROM seasonal_events WHERE event_type='christmas'", fetch='one')[0]


def flakes(uid):
    row = D._q("SELECT progress FROM event_participation WHERE user_id=%s AND event_id=%s", (uid, EVENT), fetch='one')
    return int(row[0]) if row else 0


def tick_at(ts):
    NOW[0] = float(ts)
    return N.tick()


def restart():
    N._done.clear()


# ---------------- дані: A звичайний чат, Q з вимкненими постами, P без хряків, K вигнав бота, L приєднається пізно
A, Q, P, K, L = -7001, -7002, -7003, -7004, -7005
YEAR = 2027
T0 = D._kyiv_ts(YEAR, 1, 1)
N.init_tables()
UP.init_tables()
# Івент на підмінений рік, без синхронізації з реальною датою
D._EVENT_DATES_SYNCED_AT = time.time() + 10 ** 6
D._q("UPDATE seasonal_events SET start_date=%s, end_date=%s, is_active=TRUE WHERE id=%s",
     (D._kyiv_ts(2026, 12, 1), D._kyiv_ts(2027, 1, 15), EVENT))
for c in (A, Q, P, K, L):
    for t in ('hryaky', 'user_stats', 'user_inventory', 'user_currencies', 'ny_night', 'ny_table', 'ny_toast', 'chat_settings',
              'trachenzebiten', 'boss_battle_participants', 'quiz_progress', 'bot_chats', 'stats'):
        D._q(f'DELETE FROM {t} WHERE chat_id = %s', (c,))
D._q("DELETE FROM event_gifts_sent WHERE gift_key LIKE 'nynight-%%'")
D._q("DELETE FROM event_participation WHERE user_id BETWEEN 7100 AND 7199")
BORN = D._kyiv_ts(2026, 12, 13) + 3600


def hog(uid, cid, name, weight, top=None, feeds=5, fed=None):
    D.save_hryak_to_db(f"{cid}_{uid}", dict(user_id=uid, chat_id=cid, username=f"@ny_user_{uid}", name=name, weight=weight,
                                            last_feed=int(fed or T0 - 86400), feed_count=feeds, max_weight=top or weight, created_at=BORN))


hog(7101, A, 'Борис Хрякович 🐽', 25159, feeds=1632)
hog(7102, A, 'Скелет_1', 1, top=3186, feeds=45)
hog(7103, A, 'Соня', 1082, feeds=110)
hog(7104, A, 'Старий', 50, feeds=3, fed=BORN)      # давно не їв, на мету не впливає
hog(7101, Q, 'Тихий', 100)
hog(7111, K, 'Чужий', 100)
D._q("INSERT INTO chat_settings (chat_id, key, value) VALUES (%s, 'autoposts', FALSE)", (Q,))
D._chat_settings_cache.clear()
UP.record_chat(P, True, 'Порожній')
D._q("INSERT INTO user_stats (user_id, chat_id, duels_won, casino_losses) VALUES (7103, %s, 4, 166)", (A,))
D._q("INSERT INTO trachenzebiten (user_id, chat_id, created_at) VALUES (7102, %s, %s)", (A, BORN + 50))
D._q("INSERT INTO boss_battle_participants (user_id, chat_id, damage_dealt, joined_at) VALUES (7101, %s, 900, %s)", (A, BORN - 3000))

# ---------------- дати
day = lambda *a: D._kyiv_ts(*a)
for ts, want in ((day(2026, 11, 30), 'off'), (day(2026, 12, 1), 'soon'), (T0 - N.TABLE_BEFORE - 1, 'soon'),
                 (T0 - N.TABLE_BEFORE, 'table'), (T0 - 1, 'table'), (T0, 'toast'), (T0 + 86399, 'toast'), (T0 + 86400, 'off'),
                 (day(2027, 7, 1), 'off'), (day(2027, 12, 31), 'soon')):
    check(N.phase(ts) == want, f"{N._kyiv(ts):%d.%m.%Y %H:%M:%S} за Києвом: {want}")
check(f"{N._kyiv(T0 - N.RECAP_BEFORE):%d.%m %H:%M}" == '31.12 18:00', 'підсумки о 18:00 31 грудня')
check(f"{N._kyiv(T0 - N.TABLE_BEFORE):%d.%m %H:%M}" == '31.12 21:00', 'таз о 21:00 31 грудня')
check(N.night_of(T0 + 5)[0] == 2027 and N.night_of(T0 + 86400)[0] == 2028, '1 січня ще та сама ніч, 2 січня вже наступна')

# ---------------- до ночі
i0 = len(CALLS)
pause = tick_at(T0 - N.RECAP_BEFORE - 30)
check(not sent(A, i0) and abs(pause - 30) < 0.1, f'до 18:00 тихо, прокинеться рівно о 18:00 ({pause:.1f} с)')
cmd('/newyear', A, 7101)
check('лишилось: 6 год 0 хв' in body(sent(A, i0)[-1]), 'до ночі /newyear каже, скільки лишилось')
cmd('/newyear', Q, 7101)
check('/settings' in body(sent(Q, i0)[-1]), 'чат без постів бачить підказку, що треба покликати самому')
check('лише в новорічну ніч' in press('nyn:cut', A, 7101), 'кнопка до ночі пояснює, коли працює')

# ---------------- 18:00 підсумки
i0 = len(CALLS)
tick_at(T0 - N.RECAP_BEFORE)
got = sent(A, i0)
check(len(got) == 1 and got[0][0] == 'sendPhoto', f'18:00: картка підсумків прийшла раз ({[g[0] for g in got]})')
check('Рахую з 13.12.2026' in body(got[0]), 'підсумки кажуть, з якої дати рахують')
check(not sent(Q, i0) and not sent(P, i0), 'без постів: чат із вимкненими повідомленнями і чат без хряків')
KICKED.add(K)
restart(); tick_at(T0 - N.RECAP_BEFORE + 600)
check(len(sent(A, i0)) == 1, 'перезапуск о 18:10 нічого не дублює')

d = N.recap_data(A, 'Трешня')
aw = {a[1]: a for a in d['awards']}
check(d['hogs'] == 4 and d['weight'] == 25159 + 1 + 1082 + 50 and d['feeds'] == 1790, 'суми по чату правильні')
check(d['since'] == '13.12.2026', f"дата відліку найраніша з записів чату: {d['since']}")
check(aw['Найжирніший'][3] == '@ny_user_7101' and aw['Схуд до кісток'][5] == 3185 and aw['Спонсор казино'][5] == 166, 'номінації правильні')
check('Найрозумніша свиня' not in aw, 'номінація без даних не показується')
check(N.recap_data(P) is None, 'чат без хряків: нема підсумків')
i0 = len(CALLS)
cmd('/recap', A, 7101); cmd('/recap', P, 7101); cmd('/recap', 7101, 7101)
check(sent(A, i0)[-1][0] == 'sendPhoto' and '/grow' in body(sent(P, i0)[-1]), '/recap: картка, а без хряків підказка')
for lang in ('uk', 'en', 'ru'):
    buf = N.render_recap(d, lang)
    out = os.environ.get('NY_CARD_DIR')
    if out:
        open(os.path.join(out, f'recap-{lang}.jpg'), 'wb').write(buf.getvalue())
    check(buf.getbuffer().nbytes > 20000, f'картка намальована ({lang})')

# ---------------- 21:00 таз
i0 = len(CALLS)
tick_at(T0 - N.TABLE_BEFORE)
got = sent(A, i0)
check(len(got) == 1 and 'Кришити' in buttons(got[0]), '21:00: таз із кнопкою')
check(not sent(Q, i0) and not sent(P, i0), 'таза нема там, де пости вимкнено або нема хряків')
restart(); tick_at(T0 - N.TABLE_BEFORE + 60)
check(len(sent(A, i0)) == 1, 'таз не дублюється після перезапуску')
st = N.table_state(A, YEAR)
check(st['goal'] == 12, f"мета за хряками, що їли за 2 тижні: {st['goal']}")
check('заведи хряка' in press('nyn:cut', A, 7199), 'без хряка кришити не можна')

ROLL = [0.9]
N.random.random = lambda: ROLL[0]
base_e = {u: energy(u, A) for u in (7101, 7102, 7103)}
base_c = {u: coins(u, A) for u in (7101, 7102, 7103)}
base_f = {u: flakes(u) for u in (7101, 7102, 7103)}
t = T0 - N.TABLE_BEFORE + 100
NOW[0] = float(t)
check('+1' in press('nyn:cut', A, 7101), 'кришить: +1')
check('ще жує' in press('nyn:cut', A, 7101), 'друге натискання одразу: треба чекати')
NOW[0] = t + 599
check('через 1 хв' in press('nyn:cut', A, 7101), 'на 599-й секунді ще рано')
NOW[0] = t + 600
check('+1' in press('nyn:cut', A, 7101), 'через 10 хвилин можна знову')
ROLL[0] = 0.05
check('нічого' in press('nyn:cut', A, 7102), 'хряк усе зжер: 0 в таз')
ROLL[0] = 0.2
for k in range(5):
    NOW[0] += 600
    press('nyn:cut', A, 7103)
st = N.table_state(A, YEAR)
check(st['total'] == 12 and st['players'][0][1] == '@ny_user_7103', f"у тазі {st['total']} з {st['goal']}, перший кухар 7103")
i0 = len(CALLS)
cmd('/newyear', Q, 7101)
check('Кришити' in buttons(sent(Q, i0)[-1]), 'у чаті без постів таз відкриває /newyear')
press('nyn:cut', Q, 7101)
check(all(energy(u, A) == base_e[u] for u in base_e), 'до опівночі нагород нема')

# ---------------- північ
i0 = len(CALLS)
pause = tick_at(T0 - 100)
check(abs(pause - 90) < 0.1, 'прокинеться за 10 секунд до півночі')
tick_at(T0 - N.COUNTDOWN)
a_calls = [c for c in CALLS[i0:] if int(c[1].get('chat_id', 0) or 0) == A and c[0] in ('sendMessage', 'editMessageText')]
texts = [body(c) for c in a_calls]
check(texts[0].startswith('🕛 До') and texts[1:6] == ['🕛 7', '🕛 5', '🕛 3', '🕛 2', '🕛 1'], f'відлік: {texts[:6]}')
final = a_calls[-1]
check('Уже 2027' in body(final) and 0 <= final[2] - T0 < 1, f'привітання рівно опівночі ({final[2] - T0:+.2f} с)')
check('вистачило на весь чат' in body(final) and 'Цокнутись' in buttons(final), 'у привітанні результат таза і кнопка')
check(not sent(Q, i0, 'sendMessage', 'editMessageText', 'sendAnimation'), 'чат із вимкненими постами опівночі мовчить')
check('Уже 2027' in body(sent(P, i0, 'sendMessage', 'editMessageText')[-1]), 'чат без хряків теж привітали')
check(all(energy(u, A) == base_e[u] + 2 for u in base_e), 'усім, хто кришив, по 2 енергетики')
check(coins(7103, A) == base_c[7103] + 50 and coins(7101, A) == base_c[7101], '50 монет лише головному кухарю')
check(all(flakes(u) == base_f[u] + 5 for u in base_f), 'усім, хто кришив, по 5 сніжинок')
check(K not in UP.known_chats(), 'чат, звідки бота вигнали, більше не турбуємо')
check(N.table_state(Q, YEAR)['total'] == 2 and energy(7101, Q) == 1, 'чат без постів: таз неповний, по одному енергетику')
UP.record_chat(L, True, 'Пізній')
i0 = len(CALLS)
restart(); tick_at(T0 + 420)
check(not sent(A, i0, 'sendMessage', 'editMessageText', 'sendAnimation'), 'перезапуск о 00:07 не дублює привітання')
check(len(sent(L, i0, 'sendMessage')) == 1, 'чат, який проспав північ, отримує привітання після старту')
check(all(energy(u, A) == base_e[u] + 2 for u in base_e) and coins(7103, A) == base_c[7103] + 50, 'нагороди вдруге не видаються')

# ---------------- тости
f0, c0 = flakes(7102), coins(7102, A)
r1 = press('nyn:toast', A, 7102)
check('+3 ❄️' in r1 and '+50 монет' in r1, f'перший тост: {r1!r}')
check(flakes(7102) == f0 + 3 and coins(7102, A) == c0 + 50, 'перший тост: +3 сніжинки і 50 монет')
r2 = press('nyn:toast', A, 7102)
check(r2.startswith('🔮') and flakes(7102) == f0 + 3 and coins(7102, A) == c0 + 50, 'повторний тост лише нагадує передбачення')
c1, f1 = coins(7101, A), flakes(7101)
r3 = press('nyn:toast', A, 7101)
check('+3 ❄️' in r3 and 'монет' not in r3 and coins(7101, A) == c1, 'другий у чаті без 50 монет')
press('nyn:toast', Q, 7101)
check(flakes(7101) == f1 + 3, 'сніжинки за тост раз за ніч, навіть у двох чатах')
wishes = [w for _n, _h, w in N.toasts(A, YEAR)]
check(len(set(wishes)) == 2, 'передбачення в чаті не повторюються')
check('таз прибрали' in press('nyn:cut', A, 7101), 'після півночі кришити пізно')
i0 = len(CALLS)
cmd('/newyear', A, 7103)
check('@ny_user_7102' in body(sent(A, i0)[-1]), '/newyear 1 січня показує, хто цокнувся')
NOW[0] = float(T0 + 2 * 86400)
cmd('/newyear', A, 7102)
check('напророчив' in body(sent(A, i0)[-1]), 'після свята /newyear нагадує передбачення')
check('лише в новорічну ніч' in press('nyn:toast', A, 7103), '3 січня цокатись пізно')
i0 = len(CALLS)
restart()
for h in range(0, 24 * 40, 1):
    tick_at(T0 + 86400 + h * 3600)
check(not [c for c in CALLS[i0:] if c[0].startswith('send')], 'у січні й лютому нічого не шле')

# ---------------- переклади й ліміти
CYR = re.compile('[А-Яа-яІіЇїЄєҐґ]+')
UKR = re.compile('[ІіЇїЄєҐґ]|\'[яюєї]')
full = N.table_state(A, YEAR)
part = dict(goal=12, total=3, players=full['players'])
texts = [N.table_text(full), N.table_text(part), N.table_result(part), N.table_result(dict(goal=6, total=0, players=[])),
         N.toast_text(A, YEAR, full), N.soon_text(Q, T0 - 9 * 86400), N.soon_text(Q, T0 - 9000),
         N.recap_text(dict(d, awards=[(i, l, 'Боря', '@b', w, 5) for i, l, w in (
             ('🏋️', 'Найжирніший', 'кг'), ('🍽️', 'Жере за трьох', 'годувань'), ('🦴', 'Схуд до кісток', 'кг втрачено'),
             ('⚔️', 'Перший на районі', 'перемог у дуелях'), ('🐲', 'Гроза босів', 'урону босам'),
             ('🎰', 'Спонсор казино', 'програшів'), ('💕', 'Головний безсоромник', 'спарювань'),
             ('🧠', 'Найрозумніша свиня', 'правильних відповідей'))]))]
texts += [f"🐷 {N._nt('Боря')} {x}." for x in N.CUTS_ONE + N.CUTS_TWO + N.CUTS_ZERO] + list(N.WISHES)
src = open(N.__file__, encoding='utf-8').read()
texts += [re.sub(r'\{[^}]*\}', '5', s) for s in re.findall(
    r'(?:reply_to\(message, |answer_callback_query\(call\.id, |InlineKeyboardButton\(|send_message\(chat_id, )f?"([^"]+)"', src)]
texts += ["🎆 Новорічна ніч уже минула. Наступна 31 грудня о 21:00.\n\nЩо я тоді напророчив.", "+3 ❄️, +50 монет за перший тост",
          "🐽 У таз не потрапило нічого", "🔪 Одразу +2 в таз", "🔪 +1 у таз",
          "Підсумки чату", "рахую з", "Хряків", "Разом важать", "Годувань", "Урон босам",
          "Новорічна ніч: таз олів'є і тости", "Підсумки чату картинкою"]
for tx in texts:
    en, ru = i18n.translate(tx, 'en'), i18n.translate(tx, 'ru')
    shown = re.sub('⁣⁤.*?⁤⁣', '', tx, flags=re.S)
    names = set(CYR.findall(tx)) - set(CYR.findall(shown))
    left = [w for w in CYR.findall(en) if w not in names]
    if left: check(False, f'en: лишилось {left[:6]} у {shown[:60]!r}')
    bad = [w for w in re.findall(r"\S+", ru) if UKR.search(w)]
    if bad: check(False, f'ru: лишилось {bad[:6]} у {shown[:60]!r}')
    if '—' in tx + en + ru: check(False, f'довге тире: {shown[:60]!r}')
check(len(texts) > 60, f'перевірено переклад {len(texts)} текстів')
longest = 0
for w in N.WISHES:
    for lang in i18n.LANGS:
        longest = max(longest, len(i18n.translate(f"🥂 {N._nt('Х' * 60, 24)}: {w}\n\n+3 ❄️, +50 монет за перший тост", lang)))
check(longest <= 200, f'відповідь на тост влазить у ліміт Telegram ({longest} з 200)')
check(all(len(i18n.translate(N.recap_caption(d, 'x' * 90), g)) < 1024 for g in i18n.LANGS), 'підпис картки влазить у ліміт')

errors = [e for e in errors if 'nynight' in e or 'овор' in e or 'ny_' in e or 'recap' in e or 'Картинка' in e or 'Запит' in e]
check(not errors, f'без помилок у логах: {errors[:3]}')
print('ALL OK' if not fails else f'FAILED: {len(fails)}', flush=True)
os._exit(1 if fails else 0)
