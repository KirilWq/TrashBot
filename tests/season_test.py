"""Сезон чату (/season) і квест чату рахують і годування пачкою (енергетики, /feed 10), а не лише по одному.
Справжня база (DATABASE_URL), фальшивий Telegram.

Run: DATABASE_URL=postgresql://... python tests/season_test.py ."""
import os, sys, json, time, itertools, logging
sys.path.insert(0, os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else '.'))
os.environ.setdefault('BOT_TOKEN', '123456:FAKE')
os.environ.setdefault('PORT', '18084')
from telebot import apihelper

_id = itertools.count(1)
BOTU = {"id": 999, "is_bot": True, "first_name": "TB", "username": "trash_bot"}


class R:
    status_code, reason = 200, 'OK'
    def __init__(self, res):
        self._j = {"ok": True, "result": res}
        self.text = json.dumps(self._j)
    def json(self):
        return self._j


def sender(method, url, params=None, files=None, **kw):
    m = url.rsplit('/', 1)[-1]
    if m == 'getMe':
        return R(BOTU)
    if m in ('getUpdates', 'getChatAdministrators'):
        return R([])
    if m.startswith(('send', 'edit')):
        return R({"message_id": next(_id), "date": int(time.time()), "chat": {"id": 1, "type": "private"}, "from": BOTU, "text": "x"})
    return R(True)


apihelper.CUSTOM_REQUEST_SENDER = sender
errors = []
class Cap(logging.Handler):
    def emit(self, r):
        if r.levelno >= logging.ERROR or 'season' in r.getMessage():
            errors.append(r.getMessage()[:300])
logging.getLogger().addHandler(Cap())

import bot as B
import db
errors.clear()

ok = True
def check(cond, msg):
    global ok
    print(('OK   ' if cond else 'FAIL ') + msg, flush=True)
    ok = ok and bool(cond)


CHAT, U, V = -7301, 7301, 7302
def clean():
    db._ensure_season()
    db._ensure_chat_week()
    for t in ('hryaky', 'user_inventory', 'season_points', 'chat_week'):
        db._q(f'DELETE FROM {t} WHERE chat_id = %s', (CHAT,))

def points(uid):
    return {u: kg for u, _n, kg in db.season_top(CHAT)}.get(uid, 0)

clean()
for uid in (U, V):
    B.create_hryak(uid, CHAT, f'season_{uid}')
B.feed_events.roll = lambda chance=0: None   # без випадкових пригод, щоб рахувати точно
def series(vals):
    it = iter(vals)
    B._feed_change = lambda *a: next(it)

db._q('UPDATE hryaky SET weight = 100, last_feed = %s WHERE chat_id = %s', (int(time.time()), CHAT))
db.add_to_inventory(U, CHAT, 'energy', 20)
series([10, -4, 7])
res, err = B.feed_bulk(U, CHAT, energy=3)
check(not err and res['fed'] == 3, f'пачка з 3 енергетиків: {err or res["fed"]}')
check(res['new_weight'] - res['old_weight'] == 13, 'вага змінилась на 10-4+7')
check(points(U) == 17, f'у сезон пішли набрані 17 кг (мінусові не рахуються): {points(U)}')
check(db.chat_week_get(CHAT)[0] == 17, f'і в квест чату: {db.chat_week_get(CHAT)}')

series([-3, -2])
B.feed_bulk(U, CHAT, energy=2)
check(points(U) == 17, 'пачка лише з мінусів сезон не змінює')

series([200, 200])
res, err = B.feed_bulk(U, CHAT, energy=2)
check(points(U) == 417, f'наступна пачка додається: {points(U)}')
check(any('Квест чату' in x for x in res['extra']) and db.chat_week_get(CHAT)[1], 'квест чату закривається пачкою і бот про це каже')
n = db.count_usable_item(V, CHAT, 'vitamins')
series([5])
res, err = B.feed_bulk(U, CHAT, energy=1)
check(not any('Квест чату' in x for x in res['extra']) and db.count_usable_item(V, CHAT, 'vitamins') == n == 3,
      f'нагорода за квест одна: {n}')

before = points(V)
db._q('UPDATE hryaky SET last_feed = 0 WHERE chat_id = %s AND user_id = %s', (CHAT, V))
_t, err, res, _e = B.feed_full(V, CHAT)
check(not err and points(V) - before == max(0, res['new_weight'] - res['old_weight']), 'звичайне годування рахується як і раніше, один раз')
check(not errors, f'без помилок у логах: {errors[:5]}')

clean()
print('ALL OK' if ok else 'SOME FAILED', flush=True)
os._exit(0 if ok else 1)
