"""Донат за зірки: рахунок, перевірка перед оплатою, видача один раз, повернення, веб-застосунок.
Справжня база (DATABASE_URL), фальшивий Telegram API.

Run: DATABASE_URL=postgresql://... python tests/stars_test.py ."""
import os, sys, json, time, itertools, threading, logging, hmac, hashlib, urllib.parse
sys.path.insert(0, os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else '.'))
os.environ.setdefault('BOT_TOKEN', '123456:FAKE')
os.environ.setdefault('PORT', '18081')
import telebot
from telebot import apihelper

_mid = itertools.count(5000)
CALLS = []   # (method, params)
USER = {"id": 222, "is_bot": False, "first_name": "Payer", "username": "payer_1"}
OTHER = {"id": 333, "is_bot": False, "first_name": "Other", "username": "other_1"}
BOTU = {"id": 999, "is_bot": True, "first_name": "TB", "username": "trash_bot"}


def chat(cid):
    return {"id": cid, "type": "private" if cid > 0 else "supergroup", "title": "T", "first_name": "A"}


class R:
    def __init__(s, res): s.status_code = 200; s._j = {"ok": True, "result": res}; s.text = json.dumps(s._j); s.reason = 'OK'
    def json(s): return s._j


def sender(method, url, params=None, files=None, **kw):
    m = url.rsplit('/', 1)[-1]
    p = dict(params or {})
    CALLS.append((m, p))
    cid = int(p.get('chat_id', -100) or -100)
    if m == 'getMe': return R(BOTU)
    if m == 'getChatMember': return R({"user": USER, "status": "member"})
    if m == 'getChatAdministrators': return R([])
    if m == 'createInvoiceLink': return R("https://t.me/$fakeinvoice")
    if m.startswith('send') or m.startswith('edit'):
        return R({"message_id": next(_mid), "date": int(time.time()), "chat": chat(cid), "from": BOTU, "text": "x"})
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
import stars_shop as S
import db as D
B.bot.threaded = False
errors.clear()
upd = itertools.count(1)
GROUP = -100777
fails = []


def check(cond, what):
    if not cond:
        fails.append(what)
        print('FAIL', what)


def process(d):
    d['update_id'] = next(upd)
    B.bot.process_new_updates([telebot.types.Update.de_json(d)])


def send(text, cid=GROUP, user=USER):
    process({"message": {"message_id": next(_mid), "date": int(time.time()), "chat": chat(cid), "from": user, "text": text,
                         "entities": [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]}})


def press(data, cid=GROUP, user=USER):
    process({"callback_query": {"id": str(next(_mid)), "from": user, "chat_instance": "1", "data": data,
                                "message": {"message_id": next(_mid), "date": int(time.time()), "chat": chat(cid), "from": BOTU, "text": "x"}}})


def precheckout(payload, amount, user=USER):
    process({"pre_checkout_query": {"id": str(next(_mid)), "from": user, "currency": "XTR", "total_amount": amount,
                                    "invoice_payload": payload}})
    ans = [p for m, p in CALLS if m == 'answerPreCheckoutQuery'][-1]
    return str(ans.get('ok')).lower() == 'true', ans.get('error_message')


def paid(payload, amount, charge, cid=GROUP, user=USER):
    process({"message": {"message_id": next(_mid), "date": int(time.time()), "chat": chat(cid), "from": user,
                         "successful_payment": {"currency": "XTR", "total_amount": amount, "invoice_payload": payload,
                                                "telegram_payment_charge_id": charge, "provider_payment_charge_id": ""}}})


def last(method):
    return [p for m, p in CALLS if m == method][-1]


def coins(uid=222, cid=GROUP):
    return (D.get_user_currency(uid, cid) or {}).get('coins', 0)


D._q('DELETE FROM star_orders WHERE user_id IN (222, 333)')
D._q('DELETE FROM user_badges WHERE user_id IN (222, 333)')
D._q('DELETE FROM user_badge_shown WHERE user_id IN (222, 333)')
D._q('DELETE FROM user_skins WHERE user_id = 222')
D.add_coins(222, GROUP, 1, apply_skin_bonus=False)

# Магазин і категорії
send('/stars')
check('ДОНАТ ЗА ЗІРКИ' in str(last('sendMessage').get('text')), '/stars shows the shop')
check('st:cat:coins' in str(last('sendMessage').get('reply_markup')), '/stars has category buttons')
press('st:cat:coins')
check('1 000' in str(last('editMessageText').get('text')), 'coins category lists packs')

# Купівля монет: рахунок → перевірка → оплата
press('st:buy:coins_1k')
inv = last('sendInvoice')
check(inv.get('currency') == 'XTR' and inv.get('provider_token') == '', 'invoice in XTR with empty provider token')
check('"amount": 25' in str(inv.get('prices')) or "'amount': 25" in str(inv.get('prices')), 'invoice price 25 stars')
payload = inv.get('payload')
ok, why = precheckout(payload, 25, user=OTHER)
check(not ok, 'other user cannot pay someone else\'s invoice')
ok, why = precheckout(payload, 24)
check(not ok, 'wrong amount rejected')
ok, why = precheckout(payload, 25)
check(ok, f'pre-checkout ok ({why})')
before = coins()
paid(payload, 25, 'charge-1')
check(coins() == before + 1000, f'coins delivered once: {before} -> {coins()}')
paid(payload, 25, 'charge-1')
check(coins() == before + 1000, 'duplicate payment message gives nothing')
check('supporter' in S.user_badges(222), 'any purchase gives the 💖 badge')
ok, why = precheckout(payload, 25)
check(not ok, 'paid order cannot be paid again')

# Пачка монет росте з рівнем: 11 рівень = +50%
D._q('UPDATE user_currencies SET level = 11 WHERE user_id = 222 AND chat_id = %s', (GROUP,))
press('st:cat:coins')
check('1 500' in str(last('editMessageText').get('text')), 'coin pack shows the amount for the level')
press('st:buy:coins_1k')
inv = last('sendInvoice')
check('1 500' in str(inv.get('title')), f"invoice title has the level amount: {inv.get('title')}")
c1 = coins()
paid(inv.get('payload'), 25, 'charge-lvl')
check(coins() == c1 + 1500, f'level 11 pack gives 1500: {c1} -> {coins()}')
D._q('UPDATE user_currencies SET level = 30 WHERE user_id = 222 AND chat_id = %s', (GROUP,))
press('st:buy:coins_1k')
inv = last('sendInvoice')
D._q('UPDATE user_currencies SET level = 31 WHERE user_id = 222 AND chat_id = %s', (GROUP,))
c1 = coins()
paid(inv.get('payload'), 25, 'charge-lvl2')
check(coins() == c1 + 2450, f'amount fixed at order time (level 30 = 2450): {c1} -> {coins()}')
D._q('UPDATE user_currencies SET level = 1 WHERE user_id = 222 AND chat_id = %s', (GROUP,))

# Скін лише за зірки: не купується за монети, купується за зірки, вдруге — ні
send('/buyskin star_hog')
check('лише за зірки' in str(last('sendMessage').get('text')), 'star skin not sold for coins')
oid, err = S.create_order(222, GROUP, 'skin_star_hog')
check(oid and not err, 'skin order created')
oid2, _ = S.create_order(222, GROUP, 'skin_star_hog')
paid(S.PAYLOAD_PREFIX + str(oid), 75, 'charge-2')
skin = D.get_skin_by_name('star_hog')
check(D.has_skin(222, GROUP, skin['id']), 'star skin delivered')
ok, why = precheckout(S.PAYLOAD_PREFIX + str(oid2), 75)
check(not ok, 'second order for an owned skin rejected before payment')
oid3, err = S.create_order(222, GROUP, 'skin_star_hog')
check(oid3 is None and err, 'cannot even create an order for an owned skin')

# Значок і показ біля імені
oid, _ = S.create_order(222, GROUP, 'badge_patron')
paid(S.PAYLOAD_PREFIX + str(oid), 250, 'charge-3')
S._badge_cache.clear()
check(S.badge_icon(222) == '💎', 'highest badge shown by default')
send('/badge supporter')
check(S.badge_icon(222) == '💖', '/badge switches the shown badge')
send('/badge off')
check(S.badge_icon(222) == '', '/badge off hides the badge')
S.set_shown_badge(222, 'patron')

# Підтримка на свою суму
send('/donate 77')
check("'amount': 77" in str(last('sendInvoice').get('prices')) or '"amount": 77' in str(last('sendInvoice').get('prices')), '/donate 77 makes a 77-star invoice')
send('/donate 0')
check('Вкажи суму' in str(last('sendMessage').get('text')), '/donate 0 rejected')

# Предмети
oid, _ = S.create_order(222, GROUP, 'pack_energy')
e0 = B.energy_count(222, GROUP)
paid(S.PAYLOAD_PREFIX + str(oid), 15, 'charge-4')
check(B.energy_count(222, GROUP) == e0 + 10, 'energy pack delivered')

# Покупки, підтримка, адмін
send('/mystars')
check('МОЇ ПОКУПКИ' in str(last('sendMessage').get('text')), '/mystars works')
send('/paysupport')
check('ПІДТРИМКА ОПЛАТ' in str(last('sendMessage').get('text')), '/paysupport works')
send('/starrefund 1')
check('Лише для адміна' in str(last('sendMessage').get('text')), 'refund is admin-only')
admin = dict(USER, id=B.ADMIN_ID, username='admin')
first = D._q("SELECT id FROM star_orders WHERE charge_id = 'charge-1'", (), 'one')[0]
c0 = coins()
send(f'/starrefund {first}', cid=B.ADMIN_ID, user=admin)
check(any(m == 'refundStarPayment' for m, _ in CALLS), 'refundStarPayment called')
check(coins() == max(0, c0 - 1000), 'refund takes the coins back')
check(S.get_order(first)['status'] == 'refunded', 'order marked refunded')
send('/starsales', cid=B.ADMIN_ID, user=admin)
check('ПРОДАЖІ ЗА ЗІРКИ' in str(last('sendMessage').get('text')), '/starsales works')

# Веб-застосунок


def init_data(user):
    params = {"auth_date": str(int(time.time())), "query_id": "q", "user": json.dumps(user)}
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(params.items()))
    key = hmac.new(b"WebAppData", os.environ['BOT_TOKEN'].encode(), hashlib.sha256).digest()
    params["hash"] = hmac.new(key, dcs.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(params)


client = B.flask_app.test_client()
hdr = {"X-Telegram-Init-Data": init_data(USER)}
r = client.get(f'/api/webapp/stars?chat_id={GROUP}', headers=hdr)
j = r.get_json() or {}
check(r.status_code == 200 and j.get('success'), f'GET /api/webapp/stars: {r.status_code}')
cats = {c['id']: c for c in (j.get('data') or {}).get('categories', [])}
check(set(cats) == {'coins', 'items', 'skins', 'badges', 'tips'}, 'all categories in the web app')
check(any(i['id'] == 'skin_star_hog' and i['owned'] for i in cats.get('skins', {}).get('items', [])), 'owned skin marked')
r = client.post('/api/webapp/stars/invoice', headers=hdr, json={'product_id': 'coins_5k', 'chat_id': GROUP})
j = r.get_json() or {}
check(j.get('success') and j.get('link', '').startswith('https://t.me/'), f'invoice link: {j}')
r = client.post('/api/webapp/stars/invoice', headers=hdr, json={'product_id': 'tip', 'chat_id': GROUP, 'stars': 5})
check((r.get_json() or {}).get('success'), 'custom tip link')
r = client.post('/api/webapp/stars/badge', headers=hdr, json={'badge_id': 'legend'})
check(r.status_code == 400, 'cannot show a badge you do not own')
r = client.post('/api/webapp/stars/badge', headers=hdr, json={'badge_id': 'supporter'})
check(r.status_code == 200, 'show own badge')
S._badge_cache.clear()
r = client.get(f'/api/webapp/user?chat_id={GROUP}', headers=hdr)
check(((r.get_json() or {}).get('data') or {}).get('badge') == '💖', 'badge in /api/webapp/user')
r = client.get('/api/webapp/stars', headers={})
check(r.status_code == 401, 'web app shop needs Telegram sign-in')

real_errors = [e for e in errors if 'Telegram не повернув' not in e]
check(not real_errors, f'no errors logged: {real_errors[:3]}')
print(json.dumps({"failed": fails}, ensure_ascii=False))
os._exit(1 if fails else 0)
