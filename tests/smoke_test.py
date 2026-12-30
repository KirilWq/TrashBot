"""Smoke test: every bot command, in a group and in a private chat, against a real Postgres
(DATABASE_URL) and a fake Telegram API. Fails on handler errors, "❌ Помилка" replies,
broken Markdown, slow commands (>5 s) and commands registered twice.

Run: DATABASE_URL=postgresql://... python tests/smoke_test.py ."""
import os, sys, json, time, threading, logging, types, itertools
sys.path.insert(0, os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else '.'))
os.environ.setdefault('BOT_TOKEN', '123456:FAKE')
os.environ.setdefault('PORT', '18080')
import telebot
from telebot import apihelper

_mid = itertools.count(1000)
CALLS = []
SENT = []
BADMD = []
INLINE = []
def chat(cid):
    return {"id": cid, "type": "private" if cid > 0 else "supergroup", "title": "T", "first_name": "A"}
USER = {"id": 111, "is_bot": False, "first_name": "Tester", "username": "tester_1"}
BOTU = {"id": 999, "is_bot": True, "first_name": "TB", "username": "trash_bot"}
class R:
    def __init__(s, res): s.status_code = 200; s._j = {"ok": True, "result": res}; s.text = json.dumps(s._j); s.reason='OK'
    def json(s): return s._j
def sender(method, url, params=None, files=None, **kw):
    m = url.rsplit('/', 1)[-1]
    CALLS.append(m)
    p = params or {}
    txt = str(p.get('text') or p.get('caption') or '')
    if txt:
        SENT.append(txt)
        if str(p.get('parse_mode','')).lower() == 'markdown':
            import re
            t = re.sub(r'\\[_*`\[]', '', txt)
            t = re.sub(r'`[^`]*`', '', t)
            if t.count('_') % 2 or t.count('*') % 2:
                BADMD.append(txt[:120])
            # У звичайному Markdown екрануються лише _ * ` [ : решту «\\» гравець бачить як є
            if re.search(r'\\[^_*`\[]', txt):
                BADMD.append('видима скісна риска: ' + txt[:120])
        # Без parse_mode «**» теж лишаються зірочками
        if not p.get('parse_mode') and '**' in txt:
            BADMD.append('зірочки без parse_mode: ' + txt[:120])
        # У HTML зірочки Markdown гравець бачить як є, а неекранований «<» з назви ламає все повідомлення
        if str(p.get('parse_mode', '')).lower() == 'html' and ('**' in txt or '<x>' in txt):
            BADMD.append('Markdown або сирий < в HTML: ' + txt[:120])
    cid = int(p.get('chat_id', -100) or -100)
    if m == 'answerInlineQuery': INLINE.append(json.loads(p['results']))
    if m == 'getMe': return R(BOTU)
    if m in ('getChatMember',): return R({"user": USER, "status": "creator"})
    if m == 'getChatAdministrators': return R([{"user": USER, "status": "creator"}])
    if m == 'getChat': return R(chat(cid))
    if m == 'getChatMemberCount': return R(5)
    if m == 'getUserProfilePhotos': return R({"total_count": 0, "photos": []})
    if m.startswith('send') or m.startswith('edit') or m in ('copyMessage', 'forwardMessage'):
        msg = {"message_id": next(_mid), "date": int(time.time()), "chat": chat(cid), "from": BOTU, "text": "x",
               "photo": [{"file_id": "f", "file_unique_id": "u", "width": 1, "height": 1}],
               "animation": {"file_id": "a", "file_unique_id": "b", "width": 1, "height": 1, "duration": 1}}
        return R(msg)
    if m == 'getUpdates': return R([])
    return R(True)
apihelper.CUSTOM_REQUEST_SENDER = sender

_real_sleep = time.sleep
def _sleep(s):
    if threading.current_thread() is threading.main_thread(): return
    _real_sleep(s)
time.sleep = _sleep

errors = []
class Cap(logging.Handler):
    def emit(self, r):
        if r.levelno >= logging.ERROR: errors.append(r.getMessage()[:300])
logging.getLogger().addHandler(Cap())

import bot as B
B.bot.threaded = False
errors.clear()

upd = itertools.count(1)
def send(text, cid=-100500, uid=111):
    u = dict(USER, id=uid)
    d = {"update_id": next(upd), "message": {"message_id": next(_mid), "date": int(time.time()), "chat": chat(cid), "from": u, "text": text,
         "entities": [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}] if text.startswith('/') else []}}
    B.bot.process_new_updates([telebot.types.Update.de_json(d)])

cmds = set()
dups = []
for h in B.bot.message_handlers:
    for c in (h['filters'].get('commands') or []):
        if c in cmds: dups.append(c)
        cmds.add(c)
skip = {'resetdb', 'setwipedb', 'broadcast'}
for cid in (-100500, 111):
    send('/start', cid); send('/grow', cid); send('/name Свин_1 [x] (Т.-Р.)', cid); send('/feed', cid); send('/daily', cid)
results = {}
if BADMD:
    results['setup'] = [{"err": ['BAD_MARKDOWN: ' + x for x in BADMD[:3]]}]
for c in sorted(cmds):
    if c in skip: continue
    for cid in (-100500, 111):
        before = len(errors); sb = len(SENT); mb = len(BADMD)
        t0 = time.time()
        try:
            send('/' + c, cid)
        except Exception as e:
            errors.append(f'UNCAUGHT {e!r}')
        dt = time.time() - t0
        new = errors[before:] + ['REPLY: ' + x[:150] for x in SENT[sb:] if 'Помилка:' in x or 'Error' in x] + ['BAD_MARKDOWN: ' + x for x in BADMD[mb:]]
        if new or dt > 5:
            results.setdefault(c, []).append({"chat": "group" if cid < 0 else "private", "sec": round(dt, 1), "err": new[:2]})
# Кнопки, які гравці тиснуть найчастіше (друга хвиля)
def press(data, cid=-100500, uid=111):
    d = {"update_id": next(upd), "callback_query": {"id": str(next(_mid)), "from": dict(USER, id=uid), "chat_instance": "1",
         "data": data, "message": {"message_id": next(_mid), "date": int(time.time()), "chat": chat(cid), "from": BOTU, "text": "x"}}}
    B.bot.process_new_updates([telebot.types.Update.de_json(d)])
for data in getattr(B, 'SMOKE_BUTTONS', []):
    for cid in (-100500, 111):
        before = len(errors); sb = len(SENT); mb = len(BADMD)
        try:
            press(data, cid)
        except Exception as e:
            errors.append(f'UNCAUGHT {e!r}')
        new = errors[before:] + ['REPLY: ' + x[:150] for x in SENT[sb:] if 'Помилка:' in x] + ['BAD_MARKDOWN: ' + x for x in BADMD[mb:]]
        if new:
            results.setdefault('button:' + data, []).append({"chat": "group" if cid < 0 else "private", "err": new[:2]})
# Квіз: відповідь зі спецсимволом («Go_A») не має ламати розмітку
for qid, q in enumerate(B.QUIZ_QUESTIONS):
    if not any(ch in str(o) for o in [q['question'], *q['options']] for ch in '_*`['):
        continue
    for n, ans in enumerate((q['correct'], (q['correct'] + 1) % len(q['options']))):
        before = len(errors); mb = len(BADMD)
        press(f"quiz_{7000 + n}_{qid}_{ans}", uid=7000 + n)
        new = errors[before:] + ['BAD_MARKDOWN: ' + x for x in BADMD[mb:]]
        if new:
            results.setdefault(f'quiz:{qid}', []).append({"err": new[:2]})
# Меню @бота в чужому чаті: одна зламана розмітка, і Telegram відкидає всю відповідь
def md_broken(t):
    import re
    t = re.sub(r'\\[_*`\[]', '', t)
    t = re.sub(r'`[^`]*`', '', t)
    return t.count('_') % 2 or t.count('*') % 2 or '[' in t


for q in ('', 'grow', 'feed', 'my', 'top', 'globaltop', 'achievements', 'pidor', 'roast', 'fortune', 'rate', 'name', 'duel'):
    before = len(errors); ib = len(INLINE)
    try:
        B.bot.process_new_updates([telebot.types.Update.de_json({"update_id": next(upd), "inline_query": {
            "id": str(next(_mid)), "from": dict(USER), "query": q, "offset": ""}})])
    except Exception as e:
        errors.append(f'UNCAUGHT {e!r}')
    new = errors[before:] + ([] if INLINE[ib:] else ['немає відповіді'])
    for r in (r for res in INLINE[ib:] for r in res):
        c = r.get('input_message_content') or {}
        if str(c.get('parse_mode', '')).lower() == 'markdown' and md_broken(c['message_text']):
            new.append('BAD_MARKDOWN: ' + c['message_text'][:120])
    if new:
        results.setdefault('inline:' + (q or 'menu'), []).append({"err": new[:2]})
# Гільдія й турнір від створення до переможця, з назвами, у яких є спецсимволи
def scenario(name, steps, want=()):
    before = len(errors); mb = len(BADMD); sb = len(SENT)
    for text, uid in steps:
        send(text, -100700, uid)
    new = errors[before:] + ['BAD_MARKDOWN: ' + x for x in BADMD[mb:]]
    out = '\n'.join(SENT[sb:])
    new += [f'немає «{w}» у відповідях: {out[-300:]}' for w in want if w not in out]
    if new:
        results.setdefault(name, []).append({"err": new[:3]})
for uid in (8001, 8002, 8003):
    send('/grow', -100700, uid); send(f'/name Хряк_{uid} <x>', -100700, uid)
    B.add_coins(uid, -100700, 500)
for data in ('menu_name', 'menu_grow', 'menu_my', 'menu_top'):
    mb = len(BADMD); before = len(errors)
    press(data)
    new = errors[before:] + ['BAD_MARKDOWN: ' + x for x in BADMD[mb:]]
    if new:
        results.setdefault('button:' + data, []).append({"err": new[:2]})
scenario('flow:name', [('/name \n Перший\nрядок\u202e  і   другий ', 8002)], ('перейменовано на **Перший рядок і другий**',))
scenario('flow:name', [('/name \u3164\u200b\u2800', 8002)], ('ніхто не побачить',))
scenario('flow:name', [('/name 👨\u200d🌾 Хряк_8002 <x>', 8002)], ('на **👨\u200d🌾 Хряк\\_8002 <x>**',))
scenario('flow:guild', [('/createguild Гільдія_1<x> Опис_[a<x>', 8001), ('/guild', 8001), ('/guildtop', 8001), ('/guild_chest', 8001),
                        ('/guild_warriors', 8001)], ('ГІЛЬДІЯ СТВОРЕНА',))
scenario('flow:tournament', [('/tournament create Кубок_1 <x>', 8001)] +
         [('/tournament join', u) for u in (8001, 8002, 8003)] +
         [('/tournament', 8001), ('/tournament info', 8001), ('/tournament start', 111)],
         ('Статус: набираємо гравців', 'Учасників: 3', 'Всього учасників: 3', 'Призовий фонд: 30 монет'))
# Веб-застосунок: головні запити від гравця з хряком (підписані initData, як від Telegram)
def init_data(uid=111):
    import hmac, hashlib, urllib.parse
    params = {"auth_date": str(int(time.time())), "query_id": "q", "user": json.dumps(dict(USER, id=uid))}
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(params.items()))
    key = hmac.new(b"WebAppData", os.environ['BOT_TOKEN'].encode(), hashlib.sha256).digest()
    params["hash"] = hmac.new(key, dcs.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(params)
client = B.flask_app.test_client()
hdr = {"X-Telegram-Init-Data": init_data()}
web_checks = [("GET", "/api/webapp/today?chat_id=-100500", None), ("GET", "/api/webapp/today?chat_id=111", None),
              ("GET", "/api/webapp/user?chat_id=-100500", None)]
web_checks += [("GET", f"/api/webapp/{p}{'&' if '?' in p else '?'}chat_id=-100500", None)
               for p in ("user-chats", "shop", "skins", "inventory", "my-skins", "help", "stars", "ny-event",
                         "leaderboard/chat", "leaderboard/global")]
web_checks += [("POST", "/api/webapp/execute", {"chat_id": -100500, "command": c})
               for c in ("daily", "quests", "week", "boss", "boss_attack", "menu")]
# Веб-застосунок після вибору чату шле chat_id рядком
web_checks += [("POST", "/api/webapp/execute", {"chat_id": "-100500", "command": "quests"})]
for method, url, body in web_checks:
    before = len(errors)
    try:
        r = client.get(url, headers=hdr) if method == "GET" else client.post(url, headers=hdr, json=body)
        j = r.get_json(silent=True) or {}
        bad = r.status_code != 200 or not j.get("success")
        new = errors[before:] + ([f"HTTP {r.status_code}: {str(j)[:150]}"] if bad else [])
    except Exception as e:
        new = [f"UNCAUGHT {e!r}"]
    if new:
        results.setdefault("web:" + url + (" " + body["command"] if body else ""), []).append({"err": new[:2]})
if dups:
    results['duplicate_handlers'] = sorted(set(dups))
print(json.dumps({"commands": len(cmds), "failing": len(results), "details": results}, ensure_ascii=False, indent=1), flush=True)
os._exit(1 if results else 0)
