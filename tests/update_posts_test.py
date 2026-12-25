"""Пости про оновлення: розсилка раз на оновлення, лише в групи, з урахуванням /settings і вигнаних чатів.
Справжня база (DATABASE_URL), фальшивий бот.

Run: DATABASE_URL=postgresql://... python tests/update_posts_test.py ."""
import os, sys, time
sys.path.insert(0, os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else '.'))
import db, pigs, update_posts as up

ok = True
def check(cond, msg):
    global ok
    print(('OK   ' if cond else 'FAIL ') + msg)
    ok = ok and cond


class FakeBot:
    def __init__(self, fail_gif=False):
        self.calls = []
        self.fail_gif = fail_gif

    def send_animation(self, chat_id, media, caption=None, **kw):
        if chat_id == -300:
            raise Exception('A request to the Telegram API was unsuccessful. Error code: 403. Description: Forbidden: bot was kicked from the supergroup chat')
        if self.fail_gif and 'OKCUZ2z8KTzAojODMa' in str(media):
            raise Exception('Bad Request: wrong file identifier/HTTP URL specified')
        self.calls.append(('animation', chat_id, media, caption))

    def send_message(self, chat_id, text, **kw):
        self.calls.append(('message', chat_id, None, text))


db.init_db()
db.ensure_update3_tables()
pigs.init_tables()
up.SEND_PAUSE = 0
for t in ('update_posts', 'bot_chats'):
    db._q(f'DROP TABLE IF EXISTS {t}')
up.init_tables()
db._q("DELETE FROM stats WHERE chat_id IN (-100, -200, -300, -400, 55)")
db._q("DELETE FROM chat_settings WHERE chat_id IN (-100, -200, -300, -400)")
now = int(time.time())
for cid, key in ((-100, 'a'), (-200, 'b'), (-300, 'c'), (55, 'private')):
    db._q("INSERT INTO stats (key, user_id, chat_id, username, count, first_message, last_message) VALUES (%s, 1, %s, 'u', 1, %s, %s)",
          (f'test_up_{key}', cid, now, now))
db._q("INSERT INTO chat_settings (chat_id, key, value) VALUES (-200, 'autoposts', FALSE)")
up.record_chat(-400, True, 'New group')
up.record_chat(-500, True, 'Left group')
up.record_chat(-500, False)

chats = up.known_chats()
check(-100 in chats and -200 in chats and -400 in chats, 'групи з даних гри і з bot_chats у списку')
check(55 not in chats, 'приватний чат не отримує пост')
check(-500 not in chats, 'група, звідки бота вигнали, не в списку')

upd = up.latest()
check(len(upd['text']) <= up.CAPTION_MAX, f"підпис влазить у ліміт Telegram ({len(upd['text'])} символів)")
check(all('—' not in u['text'] for u in up.UPDATES), 'у постах нема довгих тире')
check(len({u['id'] for u in up.UPDATES}) == len(up.UPDATES), 'id постів не повторюються')

import pig_ai
os.environ['GEMINI_API_KEY'], pig_ai.answered = 'x', False
if upd.get('needs_ai'):
    check(up.publish_pending(FakeBot()) == up.WAIT and not up.status(upd['id']), 'пост про ШІ чекає, доки ШІ відповість')
pig_ai.answered = True
bot = FakeBot()
res = up.publish_pending(bot)
TEST_CHATS = {-100, -200, -300, -400, -500, 55}
bot.calls = [c for c in bot.calls if c[1] in TEST_CHATS]  # інші групи в базі (від smoke-тесту) не рахуємо
others = res[0] - len(bot.calls) if res else 0
sent_to = [c[1] for c in bot.calls]
check(res is not None and len(bot.calls) == 2, f'пост дійшов у 2 тестові групи: {res}')
check(sorted(sent_to) == [-400, -100], f'отримали -100 і -400: {sent_to}')
check(all(c[0] == 'animation' and c[3] == upd['text'] for c in bot.calls), 'кожен пост: гіфка свині з підписом')
check(-300 not in up.known_chats(), 'чат, звідки вигнали під час розсилки, позначено')
st = up.status(upd['id'])
check(st and st[2] == 2 + others, f'у базі записано, скільки чатів отримали: {st}')

bot2 = FakeBot()
check(up.publish_pending(bot2) is None and not bot2.calls, 'повторний старт бота нічого не шле')

# Нове оновлення: шле лише його, старі не доганяють
up.UPDATES.append({'id': 'test-next', 'gif': 'OKCUZ2z8KTzAojODMa', 'text': '🐷 Тест'})
up.UPDATES.append({'id': 'test-next-2', 'gif': 'OKCUZ2z8KTzAojODMa', 'text': '🐷 Тест 2'})
bot3 = FakeBot(fail_gif=True)
up.publish_pending(bot3)
bot3.calls = [c for c in bot3.calls if c[1] in TEST_CHATS]
texts = {c[3] for c in bot3.calls}
check(texts == {'🐷 Тест 2'}, f'після збою приходить лише найновіший пост: {texts}')
check(up.status('test-next')[3] is True, 'пропущений пост позначено як skipped')
check(len(bot3.calls) == 2, 'якщо гіфка не пройшла, пост усе одно дійшов (інша свиня або текст)')

for key in ('a', 'b', 'c', 'private'):
    db._q("DELETE FROM stats WHERE key = %s", (f'test_up_{key}',))
db._q("DELETE FROM chat_settings WHERE chat_id = -200")
for t in ('update_posts', 'bot_chats'):
    db._q(f'DROP TABLE IF EXISTS {t}')

print('ALL OK' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
