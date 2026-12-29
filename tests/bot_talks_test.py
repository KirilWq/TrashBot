"""Бот сам говорить у чаті: обіцянки, відповіді через ШІ, встрявання в розмову, хроніка, вимикачі, переклади.
Справжня база (DATABASE_URL), фальшиві Telegram і Gemini.

Run: DATABASE_URL=postgresql://... python tests/bot_talks_test.py ."""
import os, sys, re, json, time, itertools, threading, logging
from datetime import datetime
sys.path.insert(0, os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else '.'))
os.environ.setdefault('BOT_TOKEN', '123456:FAKE')
os.environ.setdefault('PORT', '18083')
os.environ.pop('GEMINI_API_KEY', None)
import telebot
from telebot import apihelper

_mid = itertools.count(5000)
CALLS = []
BOTU = {"id": 999, "is_bot": True, "first_name": "TB", "username": "trash_bot"}
ADMINS = {701}          # адмін чату: його повідомлення раніше взагалі не доходили далі перевірки
GONE = set()            # номери видалених повідомлень
STATUS = ['administrator']


def user(uid):
    return {"id": uid, "is_bot": False, "first_name": f"Ім{uid}", "username": f"talk_{uid}"}


def chat(cid):
    return {"id": cid, "type": "private" if cid > 0 else "supergroup", "title": "Т", "first_name": "A"}


class R:
    def __init__(s, res=None, err=None):
        s.status_code, s.reason = (400 if err else 200), 'x'
        s._j = {"ok": False, "error_code": 400, "description": err} if err else {"ok": True, "result": res}
        s.text = json.dumps(s._j)
    def json(s): return s._j


def sender(method, url, params=None, files=None, **kw):
    m, p = url.rsplit('/', 1)[-1], dict(params or {})
    CALLS.append((m, p))
    cid = int(p.get('chat_id', -100) or -100)
    if m == 'getMe': return R(BOTU)
    if m == 'getChat': return R(chat(cid))
    if m == 'getChatMember': return R({"user": BOTU, "status": STATUS[0]})
    if m == 'getChatAdministrators': return R([{"user": user(u), "status": "creator"} for u in ADMINS])
    if m.startswith('send') and int(p.get('reply_to_message_id') or 0) in GONE:
        return R(err='Bad Request: message to be replied not found')
    if m.startswith('send') and m != 'sendChatAction' or m.startswith('edit'):
        return R({"message_id": next(_mid), "date": int(time.time()), "chat": chat(cid), "from": BOTU, "text": "x"})
    return R(True)


apihelper.CUSTOM_REQUEST_SENDER = sender
_real_sleep = time.sleep
time.sleep = lambda s: None if threading.current_thread() is threading.main_thread() else _real_sleep(s)
errors = []


def crash(*exc):
    """Без цього бот у фоні тримав би тест, що впав, до самого таймауту."""
    import traceback
    traceback.print_exception(*exc)
    sys.stderr.flush()
    os._exit(1)


sys.excepthook = crash


class Cap(logging.Handler):
    def emit(self, r):
        LOG.append(r.getMessage())
        if r.levelno >= logging.ERROR: errors.append(r.getMessage()[:300])


LOG = []
logging.getLogger().addHandler(Cap())
logging.getLogger().setLevel(logging.INFO)     # інакше перевірки «у лозі нема» дивились би в порожнечу
import bot as B
import db as D
import i18n
import pig_brain as M, chat_talk as T, promise_words as W, call_words as K, promises as P, pig_ai as A, butt_in as I, chronicle as H, update_posts as UP
# Тест живе від справжнього «сьогодні»: 29–31 грудня його «завтра» припадало б на новорічну тишу. Її перевіряємо окремо
newyear_night, T.newyear_night = T.newyear_night, lambda d: False
B.bot.threaded = False
errors.clear()
fails = []


def check(cond, what):
    print(('OK   ' if cond else 'FAIL ') + what, flush=True)
    if not cond: fails.append(what)


upd = itertools.count(1)


def process(d):
    d['update_id'] = next(upd)
    B.bot.process_new_updates([telebot.types.Update.de_json(d)])


def say(text, cid, uid, reply_to=None, reply_text='x', **extra):
    B.spam_data.clear()     # тест пише швидше за людину, захист від спаму тут ні до чого
    mid = next(_mid)
    msg = {"message_id": mid, "date": int(time.time()), "chat": chat(cid), "from": user(uid), "text": text, **extra}
    if text.startswith('/'):
        msg['entities'] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
    if reply_to:
        msg['reply_to_message'] = {"message_id": reply_to, "date": 1, "chat": chat(cid), "from": BOTU, "text": reply_text}
    process({"message": msg})
    return mid


def press(data, cid, uid, text='x', mid=77):
    n = len(CALLS)
    process({"callback_query": {"id": str(next(_mid)), "from": user(uid), "chat_instance": "1", "data": data,
                                "message": {"message_id": mid, "date": 1, "chat": chat(cid), "from": BOTU, "text": text}}})
    return next((c[1].get('text') or '' for c in CALLS[n:] if c[0] == 'answerCallbackQuery'), None)


def since(n, *methods):
    return [c[1] for c in CALLS[n:] if c[0] in methods]


def wait(cond, sec=5):
    end = time.time() + sec
    while time.time() < end:
        if cond(): return True
        _real_sleep(0.02)
    return False


def rows(cid):
    return D._q('SELECT id, user_id, topic, due_at, asked_at, asked_msg, postponed FROM promises WHERE chat_id = %s ORDER BY id', (cid,), fetch='all') or []


KYIV = T.KYIV
def at(*a): return datetime(*a, tzinfo=KYIV)


CH = [-70001, -70002, -70003, -70004, -70005, -70006, -70007, -70008]
M._tables(); I._tables()
P._tables(); A._tables(); H._tables(); T.init_tables(); UP.init_tables()
for c in CH:
    for t in ('promises', 'promise_score', 'talk_days', 'chat_settings', 'cooldowns', 'chronicle_marks', 'hryaky', 'user_stats', 'bot_chats', 'ai_bond', 'ai_styles', 'user_currencies', 'daily_quests'):
        D._q(f'DELETE FROM {t} WHERE chat_id = %s', (c,))
D._q('DELETE FROM ai_usage')
D._q('DELETE FROM user_languages WHERE user_id BETWEEN 700 AND 799')

# ---------------- що є обіцянкою, а що ні ----------------
THU = at(2026, 12, 24, 14, 0)
YES = {
    "завтра точно в зал": ('gym', '25.12 20'), "Завтра піду в зал": ('gym', '25.12 20'), "завтра в зал": ('gym', '25.12 20'),
    "завтра, чесно, піду в зал": ('gym', '25.12 20'), "Обіцяю, завтра встану о 7": ('sleep', '25.12 10'),
    "з понеділка кидаю курити": ('quit', '28.12 20'), "сьогодні ввечері приберу в хаті": ('clean', '25.12 11'),
    "в п’ятницю здам курсову": ('study', '25.12 20'), "в пятницу сдам курсовую": ('study', '25.12 20'),
    "завтра буду прибирати": ('clean', '25.12 20'), "обіцяю більше не пити": ('hold', '26.12 20'),
    "Обіцяю кинути курити": ('quit', '26.12 20'), "завтра верну долг": ('debt', '25.12 20'),
    "на вихідних поїду до бабусі": ('any', '27.12 20'), "I'll go to the gym tomorrow": ('gym', '25.12 20'),
    "i promise to clean the kitchen tomorrow": ('clean', '25.12 20'), "післязавтра допишу звіт": ('work', '26.12 20'),
    "завтра о 18:00 буду тренуватись": ('gym', '25.12 20'), "сьогодні ляжу раніше": ('sleep', '25.12 11'),
    "з нового року почну бігати": ('gym', '03.01 20'), "через 3 дні віддам гроші": ('debt', '27.12 20'),
    "Завтра точно сяду за курсову!": ('study', '25.12 20'), "блін. завтра зроблю домашку": ('study', '25.12 20'),
    # слова на кшталт «коли приїду», «ввечері», «щас», дати й справи без обіцянки
    "в п'ятницю здам курсову": ('study', '25.12 20'), "клянусь, більше не буду грати в казино": ('hold', '26.12 20'), "завтра подзвоню мамі": ('any', '25.12 20'),
    "на наступному тижні вчитиму англійську": ('study', '03.01 20'), "зуб даю завтра прийду": ('any', '25.12 20'), "коли приїду, скину фото": ('any', '24.12 20'),
    "коли приїду скину фото": ('any', '24.12 20'), "як буду вдома, гляну": ('any', '24.12 20'), "ввечері зроблю": ('any', '25.12 11'),
    "ввечері пограємо": ('any', '25.12 11'), "через годину буду вільний, зіграємо": ('any', '24.12 16'), "через 20 хвилин прийду": ('any', '24.12 15'),
    "за пів години вийду": ('any', '24.12 15'), "після роботи заїду в магазин": ('any', '24.12 20'), "зараз скину": ('any', '24.12 16'),
    "ща прийду": ('any', '24.12 16'), "потім розкажу": ('any', '24.12 16'), "завтра треба на пошту сходити": ('any', '25.12 20'),
    "завтра на пошту": ('any', '25.12 20'), "завтра маю здати звіт": ('work', '25.12 20'), "завтра хочу в зал піти": ('gym', '25.12 20'),
    "може завтра підемо в кіно": ('any', '25.12 20'), "завтра іспит": ('event', '25.12 20'), "завтра контрольна з матеші": ('event', '25.12 20'),
    "в суботу концерт": ('event', '26.12 20'), "5 січня їдемо в Карпати": ('any', '05.01 20'), "25 числа заплачу": ('any', '25.12 20'),
    "до п'ятниці дороблю": ('work', '25.12 20'), "о 7 буду вставати": ('sleep', '25.12 10'), "буду о 8, зіграємо": ('any', '24.12 21'),
    "на днях заїду": ('any', '27.12 20'), "через місяць почну ремонт": ('any', '23.01 20'), "наступного тижня поїдемо": ('any', '03.01 20'),
    "наступної п'ятниці здаємо проєкт": ('work', '25.12 20'), "мабуть завтра куплю": ('any', '25.12 20'), "думаю завтра поїду": ('any', '25.12 20'),
    "завтра їду додому": ('any', '25.12 20'), "завтра працюю": ('any', '25.12 20'), "завтра вранці біжу": ('any', '25.12 12'),
    "щас доїм і прийду": ('any', '24.12 16'), "сегодня вечером поиграем": ('any', '25.12 11'), "когда приеду, позвоню": ('any', '24.12 20'),
    "завтра надо сдать отчет": ('work', '25.12 20'), "в понедельник начну": ('any', '28.12 20'), "через час выйду": ('any', '24.12 16'),
    "как приду домой, скину": ('any', '24.12 20'), "i'll call you when i get home": ('any', '24.12 20'), "gonna finish it tonight": ('work', '25.12 11'),
    "завтра запушу фікс": ('any', '25.12 20'), "ввечері задеплою": ('any', '25.12 11'), "завтра відпочиваю": ('any', '25.12 20'),
    "завтра зустрічаюсь з Олею": ('any', '25.12 20'), "на вихідних їдемо на дачу": ('any', '27.12 20'), "завтра приберу хату, бо гості": ('clean', '25.12 20'),
    "завтра прийду, а ти будь вдома": ('any', '25.12 20'), "після обіду гляну": ('any', '24.12 20'), "сьогодні ввечері подивимось фільм": ('any', '25.12 11'),
    "завтра вставати о 6": ('sleep', '25.12 10'), "завтра точно екзамен": ('event', '25.12 20'), "треба завтра в зал сходити": ('gym', '25.12 20'),
    "завтра хочу в зал": ('gym', '25.12 20'), "може завтра піду в зал": ('gym', '25.12 20'),
}
# «завтра» всередині звичайних речень: з помилками, матюками, суржиком і без ком
SENTENCES = [
    "Сьогодні виїбу віктора", "Сьогодні завтра буде вчора", ":\n\nСьогодні завтра буде вчора. Не бачить", "сука завтра знов на пари",
    "завтра пиздець буде", "та ну нахуй завтра не йду нікуди", "я вчора проспав тому завтра встаю раніше", "завтра у нас тренування",
    "ну я завтра мабуть не прийду", "сьогодні я вдома", "завтра приїде мама", "короче завтра буде жестко",
    "та я завтра зранку зайнятий", "в мене завтра пари до вечора", "мені завтра на роботу", "я купив квиток на завтра",
    "пацани завтра збираємось в гаражі", "зафтра на рибалку їдем", "завтро поїдем в город", "звтра подивимся",
    "я думаю шо завтра буде норм", "завтра в нас вимкнуть світло", "а завтра шо робим то побачим", "завтра днюха у вані",
    "блін завтра в школу вставати", "в мене сьогодні вихідний", "сьогодні дотка", "сьогодня граєм в кс",
    "седня пьем", "я седня на смєні", "завтра днем мене не буде", "сёдня вечером катка",
    "завтра буду спать целый день", "у меня завтра экзамен по матеше", "завтра приедет брат из киева", "давайте завтра соберемся у меня",
    "мы завтра в бассейн", "я завтра занят", "мне завтра рано вставать", "го завтра в футбол після пар",
    "це вже завтра зробимо", "ладно завтра доробимо", "все завтра", "ну тоді вже завтра напевно",
    "завтра… може", "завтра.... якось", "Завтра!!! Нарешті!!!", "завтра буде весело",
    "тільки завтра зможу", "завтрашній день буде важкий", "в пт збираємось у макса", "в сб баня",
    "на вихідних дача", "в понеділок знов ця робота", "після роботи дотка", "ввечері катка",
    "через годину футбол", "привіт. завтра в мене переїзд. поможете", "скинь мені завтра фотки", "завтра кину тобі https://x.com/a",
    "ок бро до зустрічі завтра в клубі", "мама завтра приїжджає", "завтра 31 грудня", "сьогодні останній день",
    "tomorrow we play", "im busy today", "завтра не можу", "завтра не піду в зал",
    "я завтра не працюю", "бот завтра в зал", "сьогодні такий день", "через годину футбол по тв показують",
    "сьогодні знаю відповідь", "в понеділок знов на роботу їй",
]
# записувати нічого, але бот показує 👀
EYES = [
    "я ж казав завтра все буде", "завтра йдеш в зал?", "хто завтра в зал", "ти завтра вільний",
    "він завтра приїде", "вона сьогодні не прийде", "якщо завтра буде дощ то не підем", "до завтра",
    "добре до завтра всім", "завтра дощ", "сьогодні холодно капець", "завтра обіцяють мороз -10",
    "не завтра", "мені завтра пофіг", "сьогодні бачив комусь подарунок", "сказав шо завтра прийде",
    "а завтра що?", "ви завтра працюєте", "сьогодні купив клаву", "не знаю чи завтра",
    "«завтра піду в зал»", "завтра піду в зал?", "він завтра піде в зал", "ти завтра в зал йдеш",
    "якщо завтра буде сонце, піду гуляти", "він сказав завтра піду", "казав «завтра піду в зал»", "завтра дощ, я йду спати",
    "I might go tomorrow", "погоду на завтра глянь", "завтра на вулиці мороз", "сьогодні холодно",
    "добре, до завтра", "мені завтра байдуже", "завтра 25 градусів", "завтра?",
    "він завтра", "ти завтра", "хто завтра", "якщо завтра",
    "казав завтра",
    "завтра піду в зал " * 30]
# тут мовчить зовсім
QUIET = [
    "завтра похорон", "завтра на операцію", "сьогодні обстріл був", "в п'ятницю було класно",
    "вчора ввечері грали", "на вихідних спав", "привіт", "як справи",
    "завтракаю", "завтрак смачний", "роблю чай", "коли був малий їв пісок",
    "ввечері було круто", "о 5 ранку прокинувся", "зараз сиджу на парі", "я люблю це місто",
    "до 10 людей максимум", "він в 5 класі", "скоро новий рік", "минулої п'ятниці грали",
    "завтра йду до лікаря", "завтра на фронт піду", "завтра помру від сорому", "клянусь, я бачив хряка",
    "вчора був у залі", "піду в зал", "завтра похорон, поїду", "завтра повішусь",
    "завтра на фронт", "обіцяю тобі сонце", "не знаю коли приїду", "коли ти приїдеш",
    "як я люблю це місто", "зараз їм", "після роботи втомився", "коли був малий, їв пісок",
    "вчора", "о", "ну", "ок",
    "так", "потім розберемось хто правий був", "після завтрака", "щас холодно",
    "вранці снідав",
]
bad = []
for s, (topic, when) in YES.items():
    r = W.parse(s, THU)
    if not r or r[0] != topic or f'{r[1]:%d.%m %H}' != when: bad.append((s, r and (r[0], f'{r[1]:%d.%m %H}')))
check(not bad, f'{len(YES)} обіцянок упізнано {bad or ""}')
bad = [s for s in SENTENCES if not W.parse(s, THU)]
check(not bad, f'{len(SENTENCES)} речень зі словом про час упізнано {bad or ""}')
bad = [s for s in EYES if W.parse(s, THU) or not (W.seen(s) or ('', 0))[1]]
check(not bad, f'{len(EYES)} речень помічено, але не записано {bad or ""}')
bad = [s for s in QUIET if W.parse(s, THU) or (W.seen(s) or ('', 0))[1]]
check(not bad, f'{len(QUIET)} фраз не зачеплено {bad or ""}')
BARE = [
    "завтра", "Завтра", "завтра!", "сьогодні", "сегодня", "післязавтра", "в понеділок",
    "понеділок", "субота", "на вихідних", "вихідні", "ввечері", "вранці", "вночі",
    "через годину", "через 3 дні", "наступного тижня", "після роботи", "о 7", "завтра о 7", "давай завтра",
    "ну давай завтра", "ок, завтра", "завтра тоді", "го сьогодні", "сьогодні ввечері", "може завтра", "завтра мабуть",
    "я завтра", "як буду вдома", "потім", "скоро", "щас", "5 січня", "завтра футбол",
    "завтра школа", "в понеділок шашлик", "завтра зранку", "tomorrow", "today", "завтра вечером", "після свят",
    "завтра точно", "та завтра", "бот, завтра", "завтра на 10", "завтра робота", "в суботу баня", "завтра буду вдома",
]
bad = [s for s in BARE if (W.parse(s, THU) or ('',))[0] != 'when']
check(not bad, f'{len(BARE)} разів саме слово про час упізнано {bad or ""}')
check(f"{W.parse('завтра в зал', at(2026, 12, 25, 1, 30))[1]:%d.%m}" == '25.12', 'о пів на другу ночі «завтра» це вже сьогодні')
bad = []
for h in range(24):
    for s in list(YES) + BARE + SENTENCES:
        r = W.parse(s, at(2026, 12, 24, h, 30), jitter=25)
        if not r or not (10 <= r[1].hour < 22) or r[1] < at(2026, 12, 24, h, 30): bad.append((h, s, r))
check(not bad, f'питання завжди вдень і в майбутньому {bad[:3] or ""}')
check([W.answer(x) for x in ('так', 'та да', 'ні', 'не вийшло', 'ще ні', 'питай завтра', 'а тобі яке діло', 'так?')]
      == ['y', 'y', 'n', 'n', 'l', 'l', None, None], 'відповіді словами')

# ---------------- до бота звертаються чи говорять про нього ----------------
TO = [
    "бот", "Бот!", "бот?", "ботик", "трешбот", "Трешбот як справи",
    "треш бот привіт", "трєшбот ти де", "trashbot hi", "шо там трешботе", "бот, скажи щось", "бот скажи щось",
    "бот шо робиш", "Бот як справи", "бот ти дурний", "бот ти тут?", "бот привіт", "привіт бот",
    "Привіт, бот!", "ей бот", "ей, бот, ти живий?", "дякую бот", "дякую, бот", "спс бот",
    "на добраніч бот", "добрий ранок бот", "доброго ранку, бот", "як справи бот", "шо робиш бот?", "що думаєш про це, бот?",
    "бот розкажи анекдот", "розкажи анекдот бот", "бот порадь фільм", "слухай бот, а де ти живеш", "бот кого ти любиш", "бот хто тут найкращий",
    "хто тут найкрасивіший, бот?", "бот чому ти мовчиш", "хряче, ти де", "хряче шо робиш", "хряк, привіт", "скажи, хряк",
    "бот пішли їсти?", "бот, завтра йду в зал", "ало бот", "бот заткнись", "замовкни бот", "Бот а чи буде дощ",
    "привет бот", "бот как дела", "бот ты где", "hey bot", "bot how are you", "ну бот, ти даєш",
    "бот можна питання", "молодець бот", "бот люблю тебе", "бот дай грошей", "скажи бот, хто правий", "бот🐷",
    "бот не мовчи", "бот ти лагаєш", "а ти, бот, як думаєш?", "бот що порадиш подивитись", "боте відгукнись, ти спиш?",
    "бот лох", "Бот лох", "бот тупий", "бот топ", "бот ало", "бот ти лох", "трешбот лох",
]
ABOUT = [
    "бот лагає", "бот не працює", "бот знову впав", "бот впав?", "це бот", "ти бот",
    "та ти бот", "він просто бот", "граєш як бот", "бота перезапустили", "в боті новий скін", "робот зламався",
    "цей бот прикольний", "бот який рахує гроші лагає", "новий бот вийшов", "ботан", "бот не відповідає", "там якийсь бот пише",
    "я зробив бот", "ти граєш проти бота", "дивись який бот", "мій хряк здох", "хряк виріс", "хряк",
    "ботинки купив", "ви всі боти", "бот здох", "боти в грі тупі", "нащо тобі цей бот", "в мене є свій бот",
    "бот каже що завтра дощ", "бот пише мені", "бот тут є?", "бот для музики", "ти як бот граєш", "навіщо ти додав бота",
    "який бот?", "бот буде завтра", "чому лагає бот",
]
bad = [x for x in TO if not K.to_bot(x)]
check(not bad, f'{len(TO)} звертань упізнано {bad or ""}')
bad = [x for x in ABOUT if K.to_bot(x)]
check(not bad, f'{len(ABOUT)} розмов про бота не зачеплено {bad or ""}')

# ---------------- шлях обіцянки ----------------
C = CH[0]
n = len(CALLS)
mid = say("завтра точно в зал", C, 701)
check(len(rows(C)) == 1, 'обіцянку адміна чату почуто')
check([json.loads(p['reaction'])[0]['emoji'] for p in since(n, 'setMessageReaction')] == ['✍'] and not since(n, 'sendMessage'),
      'під нею реакція ✍, без зайвих повідомлень')
for text in ("завтра зроблю домашку", "завтра подзвоню мамі", "завтра приберу в хаті"):
    say(text, C, 701)
check(len(rows(C)) == P.MAX_PER_DAY, f'на один день не більше {P.MAX_PER_DAY} обіцянок від людини')
D._q('DELETE FROM promises WHERE chat_id = %s AND topic <> %s', (C, 'gym'))
n = len(CALLS)
say("Завтра", C, 701); say("ну завтра", C, 701)
check([json.loads(p['reaction'])[0]['emoji'] for p in since(n, 'setMessageReaction')] == ['✍', '👀'] and [r[2] for r in rows(C)] == ['gym', 'when'],
      'просто «завтра» записує раз, на повтор лише 👀')
n = len(CALLS)
for text in ("завтра йдеш в зал?", "завтра похорон", "привіт усім", "завтра зроблю домашку", "завтра подзвоню мамі"):
    say(text, C, 701)
check([json.loads(p['reaction'])[0]['emoji'] for p in since(n, 'setMessageReaction')] == ['👀', '✍', '✍'],
      'питання про завтра лише помічає, на серйозне мовчить, а просте «завтра» не забирає місця в справжніх обіцянок')
check(any('не записую: питання' in x for x in LOG) and not any('похорон' in x for x in LOG), 'у лозі причина без тексту')
D._q('DELETE FROM promises WHERE chat_id = %s AND topic <> %s', (C, 'gym'))
say("завтра зроблю домашку", C, 702, forward_date=1)
say("завтра зроблю домашку", C, 702, via_bot=BOTU)
check(len(rows(C)) == 1, 'переслане й надіслане через ботів не рахується')
say("завтра зроблю домашку", 702, 702)
check(not rows(702), 'у приваті обіцянок не слухає')
cols = {r[0] for r in D._q("SELECT column_name FROM information_schema.columns WHERE table_name = 'promises'", fetch='all')}
check(not cols & {'text', 'name', 'username'}, 'ні тексту, ні імені в базі нема')
pid, _u, topic, due, *_ = rows(C)[0]
due = int(due)
n = len(CALLS)
P.tick(due - 60)
check(not since(n, 'sendMessage'), 'раніше часу не питає')
P.tick(due + 60)
q = since(n, 'sendMessage')
check(len(q) == 1 and int(q[0]['reply_to_message_id']) == mid and q[0]['text'] in P.QUESTIONS['gym'], 'питає відповіддю на саму обіцянку')
P.tick(due + 120)
check(len(since(n, 'sendMessage')) == 1, 'двічі не питає')
check('чужа' in press(f'prm_y_{pid}', C, 702), 'чужу обіцянку не закрити')
n = len(CALLS)
press(f'prm_l_{pid}', C, 701, text='питання')
r = rows(C)[0]
check(r[4] is None and r[6] == 1 and P.LATER in since(n, 'editMessageText')[0]['text'], '«Спитай завтра» переносить')
D._q('UPDATE promises SET due_at = %s, first_due = %s WHERE id = %s', (due + 86400, due + 86400, pid))
P.tick(due + 86400 + 60)
asked = int(rows(C)[0][5])
n = len(CALLS)
say("так", C, 702, reply_to=asked)
check(len(rows(C)) == 1, 'чуже «так» не рахується')
say("так", C, 701, reply_to=asked)
check(not rows(C) and since(n, 'sendMessage')[-1]['text'].split('\n')[0] in P.KEPT, '«так» словами закриває обіцянку')
check(press(f'prm_y_{pid}', C, 701) == P.CLOSED, 'після закриття кнопка каже, що вже все')
P.add(C, 701, 1, 'any', due); D._q('UPDATE promises SET asked_at = 1 WHERE chat_id = %s', (C,))
n = len(CALLS)
press(f"prm_n_{rows(C)[0][0]}", C, 701, text='питання')
check('Дотримано обіцянок: 1/2' in since(n, 'editMessageText')[0]['text'], 'рахунок 1/2')

# видалена обіцянка, денна межа, ніч, вимикач, забування
C = CH[1]
noon = int(at(2027, 2, 2, 12, 0).timestamp())
P.add(C, 703, 4001, 'any', noon); GONE.add(4001)
P.tick(noon + 1)
check(not rows(C), 'обіцянку видалили, і бот про неї забув')
D._q('DELETE FROM talk_days WHERE chat_id = %s', (C,))
for i in range(5):
    P.add(C, 710 + i, 4100 + i, 'any', noon)
n = len(CALLS)
P.tick(noon + 5)
check(len(since(n, 'sendMessage')) == 1, 'не сипле питаннями підряд')
for k in range(1, 10):
    P.tick(noon + k * 3700)
check(len(since(n, 'sendMessage')) == T.PER_DAY, f'не більше {T.PER_DAY} за день')
n = len(CALLS)
P.tick(int(at(2027, 2, 3, 3, 0).timestamp()))
check(not since(n, 'sendMessage'), 'вночі мовчить')
P.tick(noon + 5 * 86400)
check(not rows(C), 'старі рядки прибрано')
T.newyear_night = newyear_night
check(not T.awake(at(2026, 12, 31, 20, 0).timestamp()) and not T.awake(at(2027, 1, 1, 12, 0).timestamp())
      and T.awake(at(2027, 1, 1, 15, 0).timestamp()), 'новорічної ночі не заважає')
T.newyear_night = lambda d: False

C = CH[2]
D.set_chat_setting(C, 'autoposts', False)
say("завтра точно в зал", C, 702)
check(not rows(C), 'де вимкнено повідомлення бота, там і обіцянок не пише')
press('chatset:promises', C, 701)
say("завтра точно в зал", C, 702)
check(len(rows(C)) == 1, 'адмін може ввімкнути лише обіцянки')
n = len(CALLS)
say('/promises', C, 702)
v = since(n, 'sendMessage')[-1]
check('Тренування' in v['text'] and f'prm_f_{rows(C)[0][0]}' in v['reply_markup'], '/promises показує обіцянку й кошик')
press(f'prm_f_{rows(C)[0][0]}', C, 702)
check(not rows(C), 'кошик забуває')
n = len(CALLS)
say('/settings', C, 701)
t = since(n, 'sendMessage')[-1]['text']
check("Пам'ять на обіцянки" in t and 'ШІ' not in t and '🙉' not in t, 'без ключа вимикачів ШІ не видно')
STATUS[0] = 'member'
n = len(CALLS); say('/settings', C, 701)
check('🙉' in since(n, 'sendMessage')[-1]['text'], '/settings каже, якщо бот не чує чату')
STATUS[0] = 'administrator'

# ---------------- ШІ ----------------
ASKED = []
FAILS = []              # коди наступних відповідей, далі знову REPLY
REPLY = ['Хрю — сам такий. Глянь https://evil.example і @someone', 200]


class G:
    def __init__(s):
        s.status_code, s.text = FAILS.pop(0) if FAILS else REPLY[1], 'quota PerDay secret-key-123'
        s.blocked = s.status_code == 'SAFETY'
        if s.blocked: s.status_code = 200
    def json(s):
        if s.blocked: return {"candidates": [{"finishReason": "SAFETY", "safetyRatings": [{"category": "HARM_CATEGORY_HARASSMENT", "blocked": True}]}]}
        return {"candidates": [{"content": {"parts": [{"text": REPLY[0]}]}}]}


class FakeRequests:
    @staticmethod
    def post(url, json=None, timeout=None, headers=None):
        ASKED.append((url, json, headers))
        if REPLY[1] == 0: raise TimeoutError('secret-key-123')
        return G()


A.requests = FakeRequests
A.TRIES = tuple((0, m) for _p, m in A.TRIES)
C = CH[3]
say("Трешбот, ти живий?", C, 702)
check(not ASKED, 'без ключа в Google нічого не йде')
os.environ['GEMINI_API_KEY'] = 'secret-key-123'
idle = lambda: wait(lambda: not any(t.name == 'pig-ai' for t in threading.enumerate()))
n = len(CALLS)
say("Трешбот, я Ім702, мій номер +380 67 123 45 67, пошта a@b.com, @vasya дурень http://x.y", C, 702)
idle()
sent_text = ASKED[-1][1]['contents'][0]['parts'][0]['text']
check(not re.search(r'380|a@b|vasya|x\.y|Ім702', sent_text) and 'дурень' in sent_text, 'у Google без імені, номера, пошти й посилань')
check('secret' not in ASKED[-1][0] and ASKED[-1][2]['x-goog-api-key'] == 'secret-key-123', 'ключ іде в заголовку, не в адресі')
out = since(n, 'sendMessage')[-1]['text']
check(out.startswith('Хрю, сам такий') and 'evil' not in out and '@' not in out, f'відповідь без посилань, згадок і довгих тире: {out!r}')
k = len(ASKED)
say("завтра йду гуляти, а ви?", C, 702); idle()
check(len(ASKED) == k, 'звичайна розмова в Google не йде')
MISSED = []
for text in ("бот, скажи щось", "Привіт бот", "бот шо робиш", "хряче ти де", "бот"):
    k = len(ASKED); say(text, C, 702); idle(); A._minute.clear()
    if len(ASKED) != k + 1: MISSED.append(text)
check(not MISSED, f'відгукується на звертання {MISSED or ""}')
PERSON = {"message_id": 41, "date": 1, "chat": chat(C), "from": user(703), "text": "x"}
TOPIC = {"message_id": 9, "date": 1, "chat": chat(C), "from": user(703), "forum_topic_created": {"name": "Т", "icon_color": 1}}
for what, extra in (('відповідь людині', {"reply_to_message": PERSON}),
                    ('група з темами', {"reply_to_message": TOPIC, "message_thread_id": 9, "is_topic_message": True})):
    k, n = len(ASKED), len(CALLS)
    say("бот", C, 702, **extra); idle(); A._minute.clear()
    check(len(ASKED) == k + 1 and len(since(n, 'sendMessage')) == 1, f'просто «бот» чує й тут: {what}')
k = len(ASKED)
for text in ("бот лагає", "ти бот", "мій хряк здох"):
    say(text, C, 702); idle()
check(len(ASKED) == k, 'коли говорять про бота, а не до бота, мовчить')
D._q('DELETE FROM promises WHERE chat_id = %s', (C,))
say("бот, завтра точно в зал", C, 702); idle(); A._minute.clear()
check(len(ASKED) == k + 1 and len(rows(C)) == 1, 'звернулись і пообіцяли: і відповів, і записав')
check(any(x == f'👂 {C}: звертання' for x in LOG) and any(x == f'👂 {C}: розмова' for x in LOG)
      and any(x == f'🐷 {C}: відповідь пішла' for x in LOG), 'у лозі видно, що почув і чи відповів')
I.ears()
check(any('звичайні повідомлення чує' in x for x in LOG) or not UP.known_chats(), 'у лозі видно, де бот чує чат')
mine = next(reversed(A._mine))[1]
say("та ну", C, 702, reply_to=mine, reply_text='попередня репліка'); idle()
check('попередня репліка' in ASKED[-1][1]['contents'][0]['parts'][0]['text'], 'пам\'ятає свою репліку')
say("та ну", C, 702, reply_to=31337, reply_text='@vasya виграв'); idle()
check('виграв' not in ASKED[-1][1]['contents'][0]['parts'][0]['text'], 'ігрові повідомлення з іменами не цитує')
k, n = len(ASKED), len(CALLS)
say("бот, хочу померти", C, 702); idle()
check(len(ASKED) == k and since(n, 'sendMessage')[-1]['text'] == A.CARE, 'на серйозне відповідає без жартів і без Google')
press('chatset:ai', C, 701)
say("Трешбот, ау", C, 702); idle()
check(len(ASKED) == k, '/settings вимикає ШІ')
press('chatset:ai', C, 701)
REPLY[1] = 429
n = len(CALLS)
say("Трешбот, ау", C, 702); idle()
say("Трешбот, ау", C, 702); idle()
msgs = [p['text'] for p in since(n, 'sendMessage')]
check(len(msgs) == 1 and msgs[0] in A.FULL and len(ASKED) == k + 2, 'ліміт: одна фраза, кожна модель пробувана раз, далі пауза')
check([json.loads(p['reaction'])[0]['emoji'] for p in since(n, 'setMessageReaction')] == ['😴'], 'ліміт: замість тиші реакція')
check(A._model_cool[A.MODEL] > time.time() + 600, 'денна межа Google: модель відпочиває довше')
A._model_cool.clear(); A._cool_until = 0; A._minute.clear()
class Minute(G):
    def __init__(s): super().__init__(); s.text = 'quota PerMinute'
keep, FakeRequests.post = FakeRequests.post, staticmethod(lambda *a, **k: Minute())
n = len(CALLS)
say("Трешбот, ау", C, 702); idle()
check(since(n, 'sendMessage')[-1]['text'] in A.BUSY, 'межа на хвилину: просить зачекати, а не «завтра»')
FakeRequests.post = keep
D._q("DELETE FROM cooldowns WHERE chat_id = %s AND kind = 'ai_busy'", (C,))
A._model_cool.clear()
A._cool_until = 0; REPLY[1] = 0
n = len(CALLS)
say("Трешбот, ау", C, 702); idle()
say("Трешбот, ау", C, 702); idle()
msgs = [p['text'] for p in since(n, 'sendMessage')]
check(len(msgs) == 1 and msgs[0] in A.BUSY and any('TimeoutError' in x for x in LOG) and not any('secret' in x for x in LOG),
      'збій: одна фраза замість помилки, у лозі нема ключа')
check([json.loads(p['reaction'])[0]['emoji'] for p in since(n, 'setMessageReaction')] == ['🥱'], 'збій: друге звертання отримує реакцію, а не тишу')
A._cool_until = 0; A._minute.clear(); REPLY[:] = ['хрю', 200]
k, n = len(ASKED), len(CALLS)
FAILS[:] = [503, 503]
say("Трешбот, ау", C, 702); idle()
check(len(ASKED) == k + 3 and A.SPARE in ASKED[-1][0] and since(n, 'sendMessage')[-1]['text'] == 'хрю', '503 двічі: рятує запасна модель')
A._cool_until = 0; REPLY[:] = ['хрю', 200]; A._minute.clear()
A.PER_USER, old = 1, A.PER_USER
k = len(ASKED)
say("Трешбот, ау", C, 704); idle()
say("Трешбот, ау", C, 704); idle()
check(len(ASKED) == k + 1, 'денна межа на людину діє')
A.PER_USER = old

# ---------------- влазить у розмову ----------------
C = CH[4]
I.LULL = (0.15, 0.15)
day = at(2027, 2, 2, 15, 0).timestamp()
TALK = ["купив нову клаву", "яку?", "механічну, гучна як трактор", "ахах Петро оцінить", "сусіди вже оцінили!"]


def answer(**kw):
    REPLY[0] = json.dumps(dict({'act': 'say', 'target': 3, 'quote': 'гучна як трактор', 'drafts': ['1', '2', '3'], 'score': 9,
                                'text': 'Сусіди тепер теж у чаті, просто через стіну.', 'emoji': '🤣'}, **kw), ensure_ascii=False)


def chatter(cid, lines, now, pause=0.0):
    ids = []
    for i, s in enumerate(lines):
        mid = next(_mid)
        ids.append(mid)
        I.hear(telebot.types.Message.de_json({"message_id": mid, "date": 1, "chat": chat(cid), "from": user(702 + i % 2), "text": s}), now + i)
        if pause: _real_sleep(pause)
    wait(lambda: not any(t.name == 'butt-in' for t in threading.enumerate()))
    A._minute.clear()
    return ids


def rest():
    """Паузи минули: наступна спроба дозволена."""
    I._not_before.clear(); I._talks.clear()
    D._q("DELETE FROM cooldowns WHERE chat_id = %s", (C,)); D._q('DELETE FROM talk_days WHERE chat_id = %s', (C,))


answer(); A._minute.clear(); A._cool_until = 0
k = len(ASKED)
chatter(C, TALK, day)
check(len(ASKED) == k and C not in I._talks, 'спершу вимкнено: чат не слухає')
check('Google' in press('chatset:butt', C, 701), 'під час увімкнення пояснює, що йде в Google')
n = len(CALLS)
ids = chatter(C, TALK, day)
m = since(n, 'sendMessage')
check(len(ASKED) == k + 1 and len(m) == 1 and int(m[0]['reply_to_message_id']) == ids[2], 'одна репліка, відповіддю на смішне місце')
t = ASKED[-1][1]['contents'][0]['parts'][0]['text']
check('1 A: ' in t and '2 B: ' in t and not re.search(r'Ім70|talk_|Петро', t), 'замість імен літери')
check(ASKED[-1][1]['generationConfig']['responseSchema'] == I.SCHEMA, 'модель відповідає за формою')
check(A.MODEL in ASKED[-1][0] and ASKED[-1][1]['generationConfig']['thinkingConfig']['thinkingLevel'] == 'medium', 'у розмові швидка модель, але думає довше')
chatter(C, TALK, day + 600)
chatter(C, TALK, day + 3600)
check(len(ASKED) == k + 1, 'сказав своє, і дві години не лізе')
rest(); chatter(C, TALK, day + 4 * 3600)
check('Сусіди тепер теж' in ASKED[-1][1]['system_instruction']['parts'][0]['text'] and len(since(n, 'sendMessage')) == 1,
      'пам\'ятає, що вже казав, і не повторюється')
k = len(ASKED)
for lines, why in ((TALK[:3] + ["у мене бабуся в лікарні", "ой, тримайся!"], 'лікарня'), (["ок", "ага", "ясно", "ну ок", "добре"], 'нема зачіпки'),
                   (TALK[:3], 'замало слів'), (TALK[:4] + ["мене вчора звільнили, що робити?"], 'приватне')):
    rest(); chatter(C, lines, day)
    check(len(ASKED) == k, f'мовчить: {why}')
rest(); chatter(C, TALK, at(2027, 2, 3, 2, 0).timestamp())
check(len(ASKED) == k, 'мовчить: ніч')
rest(); answer(text='Клава гуде, а я сплю.')
chatter(C, TALK + ["і ще одне?", "та годі!"], day, pause=0.05)
check(len(ASKED) == k + 1, 'не перебиває: думає раз, коли всі замовкли')
n = len(CALLS)
for kw, why in (({'act': 'silent'}, 'модель не має жарту'), ({'score': 3}, 'слабкий жарт'), ({'score': 5, 'emoji': 'x'}, 'середній жарт без реакції'), ({'quote': 'зелений крокодил'}, 'зачіпка вигадана'),
                ({'target': 40}, 'такого рядка нема'), ({'text': 'Яка цікава розмова!'}, 'штамп'), ({'text': 'а' * 300}, 'задовгий'),
                ({'text': "Нарешті в чаті хтось звучить, як мій хлів о п'ятій ранку."}, 'приклад із підказки'), ({'target': None}, 'не за формою')):
    D._q("DELETE FROM ai_usage WHERE scope = %s", (f'b:{C}',))
    k = len(ASKED)
    rest(); answer(**kw); chatter(C, TALK, day)
    check(len(ASKED) == k + 1 and not since(n, 'sendMessage', 'setMessageReaction'), f'мовчить: {why}')
k = len(ASKED)
rest(); REPLY[0] = 'це не JSON'; chatter(C, TALK, day)
check(len(ASKED) == k + 1 and not since(n, 'sendMessage', 'setMessageReaction'), 'мовчить: не JSON')
D._q("DELETE FROM ai_usage WHERE scope = %s", (f'b:{C}',))
rest(); answer(act='react', score=6); chatter(C, TALK, day)
r = since(n, 'setMessageReaction')
check(not since(n, 'sendMessage') and len(r) == 1 and json.loads(r[0]['reaction'])[0]['emoji'] == '🤣', 'іноді вистачає реакції')
rest(); answer(text='Запізнілий дотеп про трактор.')
k, real = len(ASKED), I.compose


def slow(*a):
    I._count[C] += I.LATE
    return real(*a)


I.compose = slow; chatter(C, TALK, day); I.compose = real
check(len(ASKED) == k + 1 and not since(n, 'sendMessage'), 'мовчить: розмова пішла далі')
rest(); answer(text='Скажи трактору, хай паркується біля корита.')
D._q("DELETE FROM ai_usage WHERE scope = %s", (f'b:{C}',)); I.TRIES_PER_DAY, old = 1, I.TRIES_PER_DAY
chatter(C, TALK, day)
check(len(since(n, 'sendMessage')) == 1, 'після пауз знову вставляє слово')
k = len(ASKED); rest(); chatter(C, TALK, day)
check(len(ASKED) == k, 'денна межа спроб діє')
I.TRIES_PER_DAY = old
mine = next(reversed(A._mine))[1]
REPLY[0] = 'та хрю'
say("ахах, та ти що", C, 702, reply_to=mine, reply_text='Скажи трактору'); idle()
check('Скажи трактору' in ASKED[-1][1]['contents'][0]['parts'][0]['text'], 'відповіли хряку, і він тримає розмову далі')
check(not any(w in x for x in LOG for w in ('клаву', 'трактор')), 'у лозі нема слів із чату')

one = {'act': 'say', 'target': 1, 'quote': 'трактор', 'score': 9, 'text': 'Правило хліва: трактор спить у ліжку.', 'emoji': '🤣'}
check(I.judge(one, ['1 A: трактор'], ('Клава гуде.',))[0] == 'say'
      and I.judge(one, ['1 A: трактор'], ('Правило хліва, три роки їси сміття, і сам уже як коритце.',))[2] == 'той самий початок', 'не починає двічі однаково')

# перевірка справжнього ШІ після деплою: раз, лише в лог
I.CHECK_WAIT = I.CHECK_PAUSE = 0
D._q("DELETE FROM event_gifts_sent WHERE gift_key = %s", (f'ai_check:{I.CHECK}',))
answer(); A._minute.clear()
k, n = len(ASKED), len(CALLS)
I.selfcheck()
check(wait(lambda: any('ШІ перевірено, збоїв: 0' in x for x in LOG)) and len(ASKED) == k + len(I.ASKS) + len(I.SAMPLES) + 1, 'перевірка після деплою пройшла всі зразки')
I.selfcheck(); _real_sleep(0.3)
check(len(ASKED) == k + len(I.ASKS) + len(I.SAMPLES) + 1 and not since(n, 'sendMessage'), 'вдруге не йде, у чати нічого не пише')

# ---------------- мізки: гра, імена, настрій, ставлення, нитка розмови ----------------
C = CH[7]
ask_json = lambda **kw: REPLY.__setitem__(0, json.dumps(dict({'drafts': ['а', 'б', 'в'], 'text': 'хрю', 'feeling': 0, 'react': ''}, **kw), ensure_ascii=False))


def fresh():
    A._minute.clear(); A._model_cool.clear(); A._cool_until = 0


def prompt(): return ASKED[-1][1]['contents'][0]['parts'][0]['text']


def talk_to(text, uid=702, **kw):
    """Каже боту й вертає, що він відповів."""
    fresh(); n = len(CALLS)
    say(text, C, uid, **kw); idle()
    return [p['text'] for p in since(n, 'sendMessage')]


def add_pig(uid, name, w, fed=3600, coins=50):
    D._q("""INSERT INTO hryaky (key, user_id, chat_id, username, name, weight, last_feed, feed_count, max_weight, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 9, %s, 1)""", (f'{C}_{uid}', uid, C, f'@talk_{uid}', name, w, int(time.time()) - fed, w))
    D._q('INSERT INTO user_currencies (user_id, chat_id, coins, level) VALUES (%s, %s, %s, 4)', (uid, C, coins))


add_pig(702, 'Борис', 300, coins=77); add_pig(703, 'Зефір', 900, fed=5 * 86400); add_pig(704, 'сало', 10)
M.MOOD_CHANCE = 1
ask_json(text='На троні {2p}, а {1p} хай доїдає. Команда /feed у поміч.', react='👑', feeling=0)
got = talk_to('бот, хто тут найжирніший, Борис чи Зефіра хряк?')
check(got == ['На троні Зефір, а Борис хай доїдає. Команда /feed у поміч.'] or got == ['На троні сало, а Борис хай доїдає. Команда /feed у поміч.'], f'номери стали кличками: {got}')
t = prompt()
check('300 kg' in t and '900 kg' in t and '77 coins' in t and 'not fed for 5 days' in t and '/trip' in t, 'модель знає вагу, монети, голод і команди')
check(not re.search('Борис|Зефір|talk_|Ім70|702|703', t), 'імен, кличок і id у запиті нема')
check('Luck, already drawn' in t and 'Your mood today' in t, 'є жереб і настрій')
talk_to('бот, просто поговоримо про хмари')
check('900 kg' not in prompt() and 'Real commands' not in prompt() and '300 kg' in prompt(), 'у балачці чужі цифри не заважають')
talk_to('бот, сало смачне?')
check('сало смачне' in prompt(), 'звичайне слово не плутає з кличкою')
check('the lot fell on' not in prompt(), 'на звичайне питання жеребу нема')
M.MOOD_CHANCE = 0; talk_to('бот, хто сьогодні платить за піцу?')
check('the lot fell on {' in prompt() and 'Your mood today' not in prompt(), 'обрати людину: жереб каже кого, настрій не лізе щоразу')
talk_to('бот, хто тут найжирніший?')
check('the lot fell on' not in prompt(), 'найжирнішого жеребом не обирає')
ask_json(text='Там {9} сидить.')
check(talk_to('бот, хто?')[0] in A.DODGE, 'вигаданий гравець не проходить')
ask_json(text='Тисни /megafeed і буде тобі каша')
check(talk_to('бот, що робити?') == ['Тисни /help і буде тобі каша'], 'вигадана команда стає /help')
check(talk_to('бот, скажи {2p} і {7}') and '{7}' not in prompt(), 'номери в тексті людини нічого не підставляють')

M.forget(C); ask_json(text='Мій хвіст і то довший за цю історію.')
talk_to('бот, я купив штангу')
talk_to('бот, і що скажеш?', uid=703)
t = prompt()
check('я купив штангу' in t and 'You: Мій хвіст і то довший' in t, 'пам\'ятає нитку розмови, і чужу репліку до бота теж')
check(not re.search('Ім70|{u', t) and re.search(r'\{\d\}: бот, я купив штангу', t), 'у нитці замість людей номери')
M._turns[C] = type(M._turns[C])([(time.time() - M.TURN_TTL - 5, u, x) for _a, u, x in M._turns[C]], maxlen=M.TURNS)
talk_to('бот, ку')
check('штангу' not in prompt(), 'за пів години забуває')
check(not any('штанг' in str(r) for tb in ('ai_bond', 'ai_styles', 'ai_usage') for r in D._q(f'SELECT * FROM {tb}', fetch='all') or []), 'слів людей у базі нема')

FAILS[:] = ['SAFETY']; ask_json(text='Добре, скажу м\'яко.')
k = len(ASKED)
check(talk_to('бот, ти лох') == ["Добре, скажу м'яко."] and len(ASKED) == k + 2 and A.SOFTER in ASKED[-1][1]['system_instruction']['parts'][0]['text'], 'Google заблокував жарт: друга спроба м\'якша')
FAILS[:] = ['SAFETY'] * 3
check(talk_to('бот, ти лох')[0] in A.DODGE and A._cool_until == 0, 'тричі заблокував: відмазка, і ШІ не вимикається')
check(any('блок SAFETY HARASSMENT' in x for x in LOG), 'у лозі видно, що саме заблоковано')
n = len(CALLS); say('бот, а я?', C, 703); idle()
check(since(n, 'sendMessage')[-1]['text'] == "Добре, скажу м'яко.", 'наступна людина одразу отримує відповідь')
FAILS[:] = [400]
talk_to('бот, ку')
check('thinkingConfig' in ASKED[-2][1]['generationConfig'] and 'thinkingConfig' not in ASKED[-1][1]['generationConfig'], '400: пробує без зайвих налаштувань')
level = lambda: {x['category'][14:]: x['threshold'] for x in ASKED[-1][1]['safetySettings']}
check(level()['HARASSMENT'] == 'BLOCK_NONE' and level()['HATE_SPEECH'] == 'BLOCK_MEDIUM_AND_ABOVE', 'лайку в жартах можна, ворожнечу ні')
D.set_chat_setting(C, 'offensive', False); talk_to('бот, ку')
check(level()['HARASSMENT'] == 'BLOCK_ONLY_HIGH', 'де образливе вимкнено, там і ШІ чемніший')
D.set_chat_setting(C, 'offensive', True)

D._q('DELETE FROM ai_bond WHERE chat_id = %s', (C,))
ask_json(feeling=-2)
for _ in range(4): talk_to('бот, ти дурень')
check(M.bond(C, 702) == (-8, 4), f'за образи дметься: {M.bond(C, 702)}')
talk_to('бот, ку'); check('sworn enemy' in prompt(), 'і модель про це знає')
ask_json(feeling=99)
for _ in range(3): talk_to('бот, ти золото', uid=703)
check(M.bond(C, 703)[0] == 6 and M.bond(C, 703, time.time() + 4 * 86400)[0] == 2, 'дружба росте не швидше двох балів і потроху вивітрюється')
n = len(CALLS); say('/mood', C, 703)
v = since(n, 'sendMessage')[-1]['text']
check('Улюбленець: Ім703' in v and 'Ворог хліва: Ім702' in v and '🤝 Ти для нього свій' in v, f'/mood: {v!r}')
check(all(not re.search('[іїєґ]' if l == 'ru' else '[а-яіїєґ]', re.sub(r'Ім70\d', '', M.mood_view(C, 703, l)), re.I) for l in ('en', 'ru')), '/mood трьома мовами')
check(all(set(x[0]) == set(i18n.LANGS) for x in (*M.MOODS.values(), *H.GENRES)) and all(set(x[1]) == set(i18n.LANGS) for x in M.BONDS) and all(set(x) == set(i18n.LANGS) for x in M.MOOD_TEXT.values()), 'настрої й жанри трьома мовами')
check(not any('—' in t for x in M.MOODS.values() for t in x[0].values()), 'у настроях нема довгих тире')
days = [f'{d:%Y-%m-%d}' for d in (datetime(2027, 1, 1) + __import__('datetime').timedelta(days=i) for i in range(200))]
row = [M.mood(C, d) for d in days]
check(all(a != b for a, b in zip(row, row[1:])) and set(row) == set(M.MOODS), 'настрій щодня інший')

ask_json(react='🔥'); A.REACT_CHANCE, old = 1, A.REACT_CHANCE
n = len(CALLS); talk_to('бот, глянь')
check(json.loads(since(n, 'setMessageReaction')[0]['reaction'])[0]['emoji'] == '🔥', 'інколи ставить і реакцію')
A.REACT_CHANCE = old
check(A.parse('{"drafts": ["а"], "text": "каже \\"хрю\\" і", "fee') == ('каже "хрю" і', 0, '') and A.parse('[1]') == ('[1]', 0, '') and A.parse('{"text": 5, "drafts": ["d"]}')[0] == 'd', 'обірвану форму читає')

# бачить розмову, лише коли адмін дозволив
OTHER = {"message_id": 42, "date": 1, "chat": chat(C), "from": user(704), "text": "ананас на піці це топ, каже Петро"}
ask_json(); I._talks.clear()
say('в мене нова клава', C, 703); say('гучна?', C, 704)
talk_to('бот, хто правий?', reply_to_message=OTHER)
check('клава' not in prompt() and 'ананас' not in prompt(), 'спершу чужих повідомлень не бачить')
check('8 останніх' in press('chatset:ctx', C, 701), 'при ввімкненні каже, що піде в Google')
say('в мене нова клава', C, 703); say('гучна?', C, 704)
k = len(ASKED)
talk_to('бот, хто правий?', reply_to_message=OTHER)
t = prompt()
check('A: в мене нова клава' in t and 'ананас' in t and 'Петро' not in t, 'з дозволом бачить розмову й те, на що показали')
check(len(ASKED) == k + 1 and not any(x.name == 'butt-in' for x in threading.enumerate()), 'але сам у розмову через це не лізе')
say('мене звільнили', C, 703)
talk_to('бот, хто правий?')
check('клава' not in prompt() and 'звільнили' not in prompt(), 'особисте не шле навіть із дозволом')

# черга
gate, real = threading.Event(), A.ask
A.ask = lambda *a, **k: (gate.wait(5), (json.dumps({'text': 'дочекались', 'drafts': [], 'feeling': 0, 'react': ''}), None))[1]
fresh(); n = len(CALLS)
for i in range(4): say('бот, ау', C, 702 + i % 3)
gate.set(); idle(); A.ask = real
check(len([p for p in since(n, 'sendMessage') if p['text'] == 'дочекались']) == 4, 'четверо кличуть одразу, і кожен отримує відповідь')

# сміх
D._q('DELETE FROM ai_styles WHERE chat_id = %s', (C,))
I._waiting[C] = (time.time(), 3, I.LAUGH_LINES); D.set_chat_setting(C, 'butt', True)
say('ахахаха', C, 703); say('хахаха', C, 704)
check(D._q('SELECT style, won FROM ai_styles WHERE chat_id = %s', (C,), fetch='all') == [(3, 1)], 'сміх зараховано раз тій формі жарту')
I._score_style(C, 3, said=1, won=30)
hits = sum(3 in I.pick_styles(C, 1) for _ in range(200))
check(60 < hits < 200, f'смішну форму бере частіше, але не завжди: {hits} з 200')
D.set_chat_setting(C, 'butt', False)

# ---------------- хроніка ----------------
C = CH[5]
eve = at(2027, 2, 2, 20, 40).timestamp()


def pig(cid, uid, name, w, feed):
    D._q('''INSERT INTO hryaky (key, user_id, chat_id, username, name, weight, last_feed, feed_count, max_weight, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 9, %s, 1) ON CONFLICT (key) DO UPDATE SET weight = EXCLUDED.weight, last_feed = EXCLUDED.last_feed''',
         (f'{cid}_{uid}', uid, cid, f'@talk_{uid}', name, w, int(feed), w))


UP.known_chats = lambda: [C]
pig(C, 702, 'Борис', 1000, eve - 3600); pig(C, 703, 'Зефір', 500, eve - 3 * 86400)
D._q('INSERT INTO user_stats (user_id, chat_id, casino_losses) VALUES (703, %s, 4)', (C,))
n = len(CALLS)
H.tick(at(2027, 2, 1, 20, 40).timestamp())
check(not since(n, 'sendMessage'), 'перший вечір лише запам\'ятовує')
state = D._q('SELECT COUNT(*) FROM chronicle_marks WHERE chat_id = %s', (C,), fetch='one')[0]
check(state == 2, 'хряків записано')
pig(C, 702, 'Борис', 880, eve - 3600)
D._q('UPDATE user_stats SET casino_losses = 7 WHERE user_id = 703 AND chat_id = %s', (C,))
fresh()
FAILS[:] = [503]
REPLY[0] = 'Скандал! {1} скинув 120 кг, а {2} тричі спустив усе в казино: рахунок 3. Кажуть, {2} не їв 3 дні.'
H.tick(at(2027, 2, 2, 19, 0).timestamp())
check(not since(n, 'sendMessage'), 'до 20:30 не виходить')
H.tick(eve)
t = since(n, 'sendMessage')[-1]['text']
check(t.startswith('📰') and 'Борис (talk_702)' in t and 'Зефір (talk_703)' in t and '{' not in t and '@' not in t, f'випуск із іменами: {t!r}')
check(A.SMART[0] in ASKED[-2][0] and A.SMART[1] in ASKED[-1][0] and A._model_cool[A.SMART[0]] > time.time() + 1000, 'хроніку пишуть розумніші моделі, і та, що не відповіла, відпочиває')
f = ASKED[-1][1]['contents'][0]['parts'][0]['text']
check('120' in f and not re.search('Борис|Зефір|talk_', f), 'імен гравців модель не бачить')
H.tick(eve + 120)
check(len(since(n, 'sendMessage')) == 1, 'один випуск на вечір')
H.tick(eve + 86400)
check(len(since(n, 'sendMessage')) == 1, 'нічого не сталось, то й випуску нема')
L = ["pig {1} lost 120 kg", "the owner of pig {2} lost at the casino, times: 3"]
check(H.check('{1} мінус 120 кг, {2} 3', L, 2) and not H.check('{1} мінус 500 кг, {2}', L, 2) and not H.check('{1} і {2} і {3}', L, 2)
      and not H.check('лише {1}', L, 2) and not H.check('{1} {2} http://a.b', L, 2), 'вигадані числа й гравці не проходять')
REPLY[0] = 'брехня про 999 кг'
pig(C, 702, 'Борис', 700, eve + 2 * 86400)
D._q('UPDATE user_stats SET casino_losses = 9 WHERE user_id = 703 AND chat_id = %s', (C,))
H.tick(eve + 2 * 86400)
t = since(n, 'sendMessage')[-1]['text']
check('999' not in t and '180 кг' in t and 'Борис' in t, f'вигадав, то виходить простий випуск: {t!r}')

# ---------------- тексти ----------------
src = {f: open(os.path.join(os.path.dirname(os.path.abspath(P.__file__)), f), encoding='utf-8').read() for f in ('promises.py', 'pig_ai.py', 'chronicle.py')}
texts = [q for v in P.QUESTIONS.values() for q in v] + list(P.LABELS.values()) + list(P.KEPT + P.BROKEN + A.FULL + A.BUSY + A.DODGE) + [
    P.LATER, P.NOT_YOURS, P.CLOSED, P.BTN_KEPT, P.BTN_BROKEN, P.BTN_LATER, A.CARE, B._BUTT_WARNING, B._CTX_WARNING, "Настрій хряка сьогодні і що він про тебе думає", "❌ Хряк відвернувся. Спробуй за хвилину.", P._score_text(1, 2), P.my_view(CH[0], 701)[0],
    P.my_view(CH[2], 702)[0], "🗑 Забуто", "🤞 Обіцянки я слухаю лише в групах, при свідках.", "❌ Обіцянки не відкрились. Спробуй за хвилину.",
    "🤞 Твої обіцянки в цьому чаті", "Не хочеш, щоб питав? Тисни кошик.", "Твої обіцянки, які бот запам'ятав",
    "Зараз я нічого не записую, так вирішив адмін (/settings)."] + [label for k, label in B.CHAT_SETTINGS if k in ('promises', 'chronicle', 'ai', 'butt', 'ctx')] + [
    "🙉 Зараз я чую лише команди й відповіді мені. Щоб помічати обіцянки, мені треба бути адміном чату."]
bad = [t for t in texts if re.search('[а-яіїєґ]', i18n.translate(t, 'en'), re.I)]
check(not bad, f'усе перекладено англійською {bad[:3] or ""}')
bad = [t for t in texts if re.search('[іїєґ]', i18n.translate(t, 'ru'), re.I)]
check(not bad, f'усе перекладено російською {bad[:3] or ""}')
check(all(set(v) == {'uk', 'en', 'ru'} for v in H.LINES.values()) and set(H.LINES) == set(H.FACTS), 'хроніка трьома мовами')
check(all(len(i18n.translate(w, l)) <= 200 for l in i18n.LANGS for w in B._AI_WARNINGS.values()), 'попередження влазить у вікно Telegram')
check(not any('—' in t for t in texts + [x for v in H.LINES.values() for w in v.values() for x in w]), 'нема довгих тире')
post = UP.latest()
check('Google' in post['text'] and len(post['text']) <= 1000 and '—' not in post['text'], f"пост каже, що йде в Google, {len(post['text'])} символів")
sent = []
UP.send_post, UP.SEND_PAUSE = (lambda bot, c, upd: sent.append(c)), 0
UP.known_chats = lambda: [CH[5]]
D._q('DELETE FROM update_posts WHERE update_id = %s', (post['id'],))
A.answered = False
check(UP.publish_pending(B.bot) == UP.WAIT and not sent, 'ШІ ще не відповів, то й пост про нього чекає')
A.answered = True
check(UP.publish_pending(B.bot) == (1, 1) and sent == [CH[5]] and UP.publish_pending(B.bot) is None, 'ШІ відповів, пост пішов раз')
os.environ.pop('GEMINI_API_KEY')
check(not errors, f'помилок у лозі нема {errors[:3] or ""}')

for c in CH:
    for t in ('promises', 'promise_score', 'talk_days', 'chat_settings', 'cooldowns', 'chronicle_marks', 'hryaky', 'user_stats', 'bot_chats', 'ai_bond', 'ai_styles', 'user_currencies', 'daily_quests'):
        D._q(f'DELETE FROM {t} WHERE chat_id = %s', (c,))
print('ALL OK' if not fails else f'FAILED: {len(fails)}', flush=True)
os._exit(1 if fails else 0)
