"""Шлях новачка: бота додали в групу, хряк кнопкою, перше годування, перший кулдаун, приват, en/ru.
Справжня база (DATABASE_URL), фальшивий Telegram. Друкує всю розмову, щоб тексти можна було прочитати.

Run: DATABASE_URL=postgresql://... python tests/newcomer_test.py ."""
import os, sys, json, time, itertools, logging, re
sys.path.insert(0, os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else '.'))
os.environ.setdefault('BOT_TOKEN', '123456:FAKE')
os.environ.setdefault('PORT', '18082')
import telebot
from telebot import apihelper

_id = itertools.count(1)
OUT = []       # (метод, chat_id, текст, [(кнопка, дія)], параметри)
TITLES = {}
BOTU = {"id": 999, "is_bot": True, "first_name": "TB", "username": "trash_bot"}


def chat(cid):
    if cid > 0:
        return {"id": cid, "type": "private", "first_name": "A"}
    return {"id": cid, "type": "supergroup", "title": TITLES.get(cid, "Test")}


class R:
    status_code, reason = 200, 'OK'
    def __init__(self, res):
        self._j = {"ok": True, "result": res}
        self.text = json.dumps(self._j)
    def json(self):
        return self._j


def sender(method, url, params=None, files=None, **kw):
    m, p = url.rsplit('/', 1)[-1], params or {}
    cid = int(p.get('chat_id') or 1)
    if m == 'getMe':
        return R(BOTU)
    if m == 'getChatAdministrators':
        return R([])
    if m == 'getUpdates':
        return R([])
    text = p.get('text') or p.get('caption')
    if text:
        kb = json.loads(p['reply_markup'])['inline_keyboard'] if p.get('reply_markup') else []
        btns = [(b['text'], b.get('callback_data') or b.get('url') or 'webapp') for row in kb for b in row]
        OUT.append((m, cid, text, btns, p))
    if m.startswith(('send', 'edit')):
        return R({"message_id": next(_id), "date": int(time.time()), "chat": chat(cid), "from": BOTU, "text": "x"})
    return R(True)


apihelper.CUSTOM_REQUEST_SENDER = sender
errors = []
class Cap(logging.Handler):
    def emit(self, r):
        if r.levelno >= logging.ERROR:
            errors.append(r.getMessage()[:300])
logging.getLogger().addHandler(Cap())

import bot as B
import onboarding, db, i18n, update_posts
B.bot.threaded = False
update_posts.init_tables()  # у боті її створює фоновий потік після старту
errors.clear()

ok = True
def check(cond, msg):
    global ok
    print(('OK   ' if cond else 'FAIL ') + msg, flush=True)
    ok = ok and bool(cond)


def user(uid, lang='uk'):
    return {"id": uid, "is_bot": False, "first_name": f"Гравець_{uid}", "username": f"u_{uid}", "language_code": lang}


def run(update, title):
    """Один апдейт від Telegram. Повертає те, що бот на нього надіслав."""
    before = len(OUT)
    update["update_id"] = next(_id)
    B.bot.process_new_updates([telebot.types.Update.de_json(update)])
    new = OUT[before:]
    print(f"\n--- {title}")
    for m, cid, text, btns, _p in new:
        print(f"[{m}] {text}")
        for t, d in btns:
            print(f"    [{t}] -> {d}")
    if not new:
        print("(мовчить)")
    print(flush=True)
    return new


def member(cid, uid, old, new, lang='uk', title=''):
    def st(s):
        d = {"user": BOTU, "status": s}
        if s == 'kicked':
            d["until_date"] = 0
        return d
    return run({"my_chat_member": {"chat": chat(cid), "from": user(uid, lang), "date": int(time.time()),
                                   "old_chat_member": st(old), "new_chat_member": st(new)}},
               title or f"бот {old} -> {new} у {cid}")


def say(cid, uid, text, lang='uk'):
    return run({"message": {"message_id": next(_id), "date": int(time.time()), "chat": chat(cid), "from": user(uid, lang),
                            "text": text, "entities": [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]}},
               f"{uid} пише {text}")


def press(cid, uid, data, lang='uk'):
    return run({"callback_query": {"id": str(next(_id)), "from": user(uid, lang), "chat_instance": "1", "data": data,
                                   "message": {"message_id": next(_id), "date": int(time.time()), "chat": chat(cid),
                                               "from": BOTU, "text": "x"}}}, f"{uid} тисне {data}")


def actions(sent):
    return [d for s in sent for _t, d in s[3]]


G, G_EN, G_UA = -7001, -7002, -7003
A, C, D, P, E1, E2, F = 7101, 7102, 7103, 7104, 7105, 7106, 7107
TITLES.update({G: "Test", G_EN: "Friends", G_UA: "Свої люди і хряки"})
for t in ('hryaky', 'user_languages'):
    db._q(f"DELETE FROM {t} WHERE user_id BETWEEN 7100 AND 7199")
db._q("DELETE FROM chat_greetings WHERE chat_id IN (%s, %s, %s)", (G, G_EN, G_UA))

print("\n===== ГРУПА =====")
r = member(G, A, 'left', 'member')
check(len(r) == 1 and 'startgrow' in actions(r), 'після додавання одне вітання з кнопкою хряка')
r = say(G, A, '/start@trash_bot true')
check(not r, 'друга подія про те саме додавання мовчить')
check(not member(G, A, 'member', 'administrator'), 'підвищення до адміна не викликає вітання')
check(not member(A, A, 'kicked', 'member'), 'розблокування в приваті не викликає групове вітання')
check(len(say(G, A, '/start')) == 1, '/start у групі відповідає')

r = say(G, A, '/my')
check('startgrow' in actions(r), '«немає хряка» приходить з кнопкою')
r = press(G, A, 'startgrow')
check(len(r) == 1 and 'nb:feed' in actions(r) and 'startgrow' in actions(r), 'хряк з кнопками «Нагодувати» і «Хочу й собі»')
check(onboarding.ALONE_LINE in r[0][2], 'перший гравець бачить, що він сам')
r = press(G, C, 'startgrow')
check(onboarding.ALONE_LINE not in r[0][2], 'другий гравець уже не сам')
r = press(G, A, 'startgrow')
check(len(r) == 1 and r[0][0] == 'answerCallbackQuery', 'хто має хряка, бачить лише спливне вікно')
r = press(G, A, 'nb:feed')
check(any('feedremind' in actions([x]) and '/daily' in x[2] for x in r), 'після першого годування підказка й нагадування')
h = B.get_hryak(A, G)
check(h['feed_count'] == 1, 'хряка нагодовано один раз')
r = press(G, A, 'nb:feed')
check([x[0] for x in r] == ['answerCallbackQuery'], 'друге натискання: лише спливне вікно з часом')
r = say(G, A, '/feed')
check('feedremind' in actions(r) and '/quests' in r[0][2], 'на кулдауні новачок бачить, що робити далі')
r = press(G, D, 'nb:feed')
check(len(r) == 1 and 'nb:feed' in actions(r), 'чужа кнопка годування дає хряка тому, хто без нього')
check('startgrow' in actions(press(G, A, 'nb:guide')), 'інструкція має кнопку хряка')
check('nb:guide' in actions(say(G, A, '/help')), '/help починається з «З чого почати»')
check(len(press(G, A, 'nb:lang')) == 1, 'вибір мови окремим повідомленням')

gains = []
for i in range(40):
    uid = 7150 + i % 40
    B.create_hryak(uid, G, 'x')
    res, _err = B.feed_hryak(uid, G)
    gains.append(res['change'])
check(min(gains) >= 5, f'перше годування завжди в плюс: від {min(gains)} до {max(gains)} кг')

print("\n===== ПРИВАТ =====")
r = say(P, P, '/start')
check(len(r) == 1 and actions(r)[0] == 'startgrow', 'у приваті перша кнопка дає хряка')
r = press(P, P, 'startgrow')
check(actions(r) == ['nb:feed'], 'у приваті під хряком лише «Нагодувати»')
r = press(P, P, 'nb:feed')
check(any('startgroup' in d for d in actions(r)), 'після годування в приваті є «Додати в групу»')
check(len(press(P, P, 'nb:feed')) >= 1, 'повторне годування в приваті відповідає')
db._q("UPDATE hryaky SET last_feed = 1 WHERE user_id = %s", (P,))
r = say(P, P, '/feed')
check('/invite' in r[-1][2] and 'feedremind' in actions(r), 'друге годування: запрошення й нагадування')
db._q("UPDATE hryaky SET last_feed = 1, feed_count = 50 WHERE user_id = %s", (P,))
r = say(P, P, '/feed')
check('feedremind' not in actions(r) and '🐣' not in r[-1][2], 'досвідчений гравець підказок не бачить')
r = say(P, P, '/start')
check('webapp' in actions(r), 'хто вже грає, бачить звичний /start')

print("\n===== АНГЛІЙСЬКОЮ Й РОСІЙСЬКОЮ =====")
CYR = re.compile('[а-яіїєґ]', re.I)
def clean(sent):
    """Без імен гравців і хряка: їх не перекладають."""
    return [re.sub(r'Гравець_\d+|Гравець\\_\d+|Безіменний Хряк|Мова|Язык|Українська|Русский', '', s[2] + ' '.join(t for t, _d in s[3]))
            for s in sent]
r = member(G_EN, E1, 'left', 'member', lang='en')
r += press(G_EN, E1, 'startgrow', lang='en') + press(G_EN, E1, 'startgrow', lang='en') + press(G_EN, E1, 'nb:guide', lang='en')
r += press(G_EN, E1, 'nb:feed', lang='en')[-1:]
left = [t for t in clean(r) if CYR.search(t)]
check(not left, f'англійською без українських слів: {left}')
r = press(G_EN, E2, 'startgrow', lang='de')
check(not [t for t in clean(r) if CYR.search(t)], 'новий гравець англійської групи отримує англійську')
member(G_UA, E2, 'left', 'member', lang='en')
check('Хрю' in OUT[-1][2], 'група з українською назвою отримує українське вітання')
r = say(F, F, '/start', lang='ru') + press(F, F, 'startgrow', lang='ru') + press(F, F, 'nb:feed', lang='ru')
r += say(F, F, '/feed', lang='ru') + press(F, F, 'nb:guide', lang='ru')
left = [t for t in clean(r) if re.search('[іїєґ]', t, re.I)]
check(not left, f'російською без українських літер: {left}')

for s in OUT:
    if s[4].get('parse_mode') == 'Markdown':
        t = re.sub(r'\\[_*`\[]', '', s[2])
        t = re.sub(r'`[^`]*`', '', t)
        check(t.count('_') % 2 == 0 and t.count('*') % 2 == 0, 'розмітка ціла: ' + s[2][:40].replace('\n', ' '))
check(not errors, f'без помилок у логах: {errors[:5]}')

for t in ('hryaky', 'user_languages'):
    db._q(f"DELETE FROM {t} WHERE user_id BETWEEN 7100 AND 7199")
db._q("DELETE FROM chat_greetings WHERE chat_id IN (%s, %s, %s)", (G, G_EN, G_UA))
db._q("DELETE FROM bot_chats WHERE chat_id IN (%s, %s, %s)", (G, G_EN, G_UA))
print('ALL OK' if ok else 'SOME FAILED', flush=True)
os._exit(0 if ok else 1)
