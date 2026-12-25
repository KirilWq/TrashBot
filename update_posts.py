"""
📣 Пости про оновлення бота.

Як це працює:
- Кожне оновлення, яке гравці помітять, додає в кінець UPDATES один запис:
  id (новий, ніколи не міняється), gif (id гіфки свині з GIPHY під настрій поста)
  і text (короткий живий переказ змін за правилами text-style.md, до 1000 символів).
- Після деплою, коли бот стартує, він бере НАЙНОВІШИЙ запис. Якщо в таблиці
  update_posts його ще нема, бот один раз розсилає пост у всі групи, де він є:
  гіфка свині з підписом. Старіші записи без поста просто позначаються, щоб після
  збою не прилетіло кілька постів підряд.
- Перезапуск бота (Render засинає й прокидається) нічого не шле повторно: запис
  у базі вже є. Дві копії під час деплою теж не задублюють пост: запис займає
  одна вставка в базу.
- Чат, де адмін вимкнув «📣 Повідомлення бота в чат» у /settings, пост не отримує.
- UPDATE_POSTS=0 у змінних середовища вимикає розсилку.

Адмін бота: /updatepost показує в поточному чаті, як виглядатиме найновіший пост,
і скільки чатів отримали його.
"""
import logging
import os
import threading
import time

import db as _db

logger = logging.getLogger(__name__)

START_DELAY = 120     # стара копія бота встигає вимкнутись, гіфки встигають перевіритись
WAIT = 'чекаємо ШІ'
AI_TRIES, AI_PAUSE = 72, 600    # пост про ШІ чекає до 12 годин, поки той відповість
SEND_PAUSE = 1.0      # пауза між чатами, щоб не впертися в ліміти Telegram
CAPTION_MAX = 1024    # ліміт Telegram на підпис до гіфки

# Від старих до нових. Новий запис додається в кінець.
UPDATES = [
    {
        'id': '2026-12-21-four-updates',
        'gif': 'OKCUZ2z8KTzAojODMa',  # свиня танцює на дискотеці
        'text': (
            "🐷 У свинарнику оновлення, і їх назбиралось одразу кілька.\n\n"
            "Енергетики можна жерти пачкою: /feed 10 або /feed всі, а під /feed є кнопки ×5, ×10 і ×25. "
            "У веб-застосунку так само. За кожен рівень після 12-го тепер дають 300 монет, бо хряка вже качали безкінечно.\n\n"
            "Нових команд купа. /today раз на день обирає героя й лоха чату, /week дає цілі на тиждень, "
            "а в /race хряки біжать наввипередки, на кону енергетики. Є ще /quizparty, сезон чату в /season "
            "і /addphrase, де можна запропонувати свою фразу для /insult чи /roast. "
            "З 7 по 15 лютого чекає День закоханих хряків.\n\n"
            "І /stars: донат зірками Telegram. Там монети, енергетики, чотири скіни, яких за монети не купиш, "
            "і значок біля імені. Що вищий рівень, то більша пачка монет.\n\n"
            "Усе інше в /help"
        ),
    },
    {
        'id': '2026-12-22-newcomers',
        'gif': 'ZFuPxYpT4qYOWnDAno',  # голодна свиня
        'text': (
            "🐷 Хто досі без хряка, тепер заведе його однією кнопкою.\n\n"
            "Напиши /start, і під повідомленням буде «Отримати хряка». Кнопка спільна на весь чат, "
            "а свиня в кожного своя. Далі бот сам підкаже, як її погодувати, а тицьнеш «Нагадати», то й покличе через 12 годин. "
            "Найперше годування тепер завжди в плюс, мінімум 5 кг.\n\n"
            "Забув, що тут узагалі робити? У /help зверху з'явилась кнопка «З чого почати», "
            "там уся гра на шість рядків.\n\n"
            "Тож тягни в свинарник того друга, який усе питав, як у це грати."
        ),
    },
    {
        'id': '2026-12-newyear-night',
        'gif': '9P5h1I3s8nev4jDTZs',  # рік свині
        'text': (
            "🎆 Новий рік зустрічаємо тут, у чаті. Ялинки не буде, зате буде таз.\n\n"
            "31 грудня о 18:00 викладу підсумки чату: хто найжирніший, хто схуд до кісток, а хто весь час "
            "годував казино. Глянути можна вже зараз, команда /recap.\n\n"
            "О 21:00 хряки сідають кришити олів'є. Таз один на всіх, кидати в нього можна раз на 10 хвилин. "
            "Наповните до опівночі, і кожен, хто кришив, забере 2 енергетики й 5 сніжинок. "
            "Проспите, то буде по одному енергетику.\n\n"
            "Рівно опівночі цокаємось. Твій хряк почує, що його чекає у 2027-му, і нічого доброго я не обіцяю. "
            "Перший, хто цокнеться, отримає 50 монет.\n\n"
            "Скільки лишилось чекати, каже /newyear"
        ),
    },
    {
        'id': '2026-12-22-party-games',
        'gif': 'LSQjPniAHL31zPrXB0',  # свиня в болоті
        'text': (
            "💩 Дві нові ігри на весь чат, щоб ви не сиділи без діла між годуваннями.\n\n"
            "/bomb: по колу ходить лантух гною. Прилетів тобі, то кидай кнопкою комусь іншому, "
            "бо в якусь мить він рвоне, і ти вилетиш. Грають від 2 до 8 людей, виграє останній сухий.\n\n"
            "/rat: усі отримують таємне слово, а один із вас щур і його не знає. Кидаєте в чат натяки, "
            "потім голосуєте, хто бреше. Треба хоча б троє. Спійманий щур ще може викрутитись, якщо вгадає слово.\n\n"
            "За перемогу капають монети, і що вищий у тебе рівень, то більше. "
            "Платимо лише тричі на добу, тож нафармити мішок не вийде. "
            "Клич своїх і пиши /bomb"
        ),
    },
    {
        'id': '2026-12-22-webapp-repair',
        'gif': 'c85Ke5MKNGiWO8DTOS',  # щаслива свиня
        'text': (
            "📱 У веб-застосунку був ремонт. На світлій темі там майже нічого не було видно, "
            "а на вході замість твоєї свині висіло «Немає хряка».\n\n"
            "Тепер хряк на місці, щойно відкриєш. Усі шість вкладок внизу, під великим пальцем, "
            "а світлу чи темну тему застосунок бере з твого Telegram. Годування, щоденний бонус і удар по босу "
            "лежать поруч на вкладці «Сьогодні».\n\n"
            "У магазині кнопка одразу каже ціну всієї пачки або скільки монет тобі бракує. "
            "Предмети, які прийшли трейдом, нарешті можна використати просто з інвентаря.\n\n"
            "Глянь сам: /webapp"
        ),
    },
    {
        'id': '2026-12-25-barn-trips',
        'gif': 'mY4uM2SY60BJC',  # поросята
        'text': (
            "🏚 У чату тепер є спільний хлів. Поки що це дві дошки й калюжа.\n\n"
            "Скидайтеся монетами в /barn, і з кожним рівнем усім житиметься ситніше: "
            "уже з першого хряк щодня жере безплатну кашу. Рівнів десять, самотужки замахаєшся.\n\n"
            "/trip відправляє хряка в мандри на годину, три або вісім. Він вернеться з історією, "
            "а ти вирішиш, забрати своє чи ризикнути.\n\n"
            "Дуелі перероблено. Обидва потай обирають таран, укус або ухил, тож легший теж може навалити. "
            "/duelteambattle ожила: стінка на стінку, 2 на 2 або 3 на 3.\n\n"
            "Малі народжуються самі, забирати їх не треба. Троє хряків ходять вагітні ще з середини грудня, "
            "тож зараз почнеться. У рейд малі йдуть гуртом, з /children.\n\n"
            "Не знаєш, чим зайнятись? Пиши /now"
        ),
    },
    {
        'id': '2026-12-25-bot-talks',
        'gif': '1yjqpYcPkZfdzVU9bL',  # свиня тренується
        'text': (
            "🐽 Хряк навчився слухати, тож тепер стеж за язиком.\n\n"
            "Напишеш у чат «завтра точно в зал», і я поставлю під цим ✍. А завтра прийду й спитаю, як там зал. "
            "Відповісти можна кнопкою або просто «так» чи «ні». Самих повідомлень не зберігаю, лише тему й день. "
            "Свої обіцянки видно в /promises, там же їх можна викинути.\n\n"
            "О 20:30 виходить «Хроніка свинарника»: хто схуд, хто знову програв у казино, а хто забув погодувати свиню. "
            "Нічого не сталось, то й газети не буде.\n\n"
            "Сам пишу не більше трьох разів на день і ніколи вночі. Набрид? Адмін вимкне мене в /settings"
        ),
        # лише коли ШІ справді відповідає
        'ai_text': (
            "А ще я вмію огризатись. Дай відповідь на моє повідомлення або напиши «Трешбот, ...». "
            "Твій текст без імені піде в Google, тож секретів не пиши."
        ),
    },
    {
        'id': '2026-12-25-ai-brain',
        'gif': 'olgeswTlVqYJiYzYEF',  # свиня посміхається
        'needs_ai': True,             # пост про ШІ чекає, доки той справді відповість
        'text': (
            "🧠 Хряку вставили мізки. Б/у, зате працюють.\n\n"
            "Тепер він тримає розмову: можна сперечатись із ним кілька реплік поспіль, і він не забуде, з чого почалось. "
            "Ще він знає гру. Спитай «бот, хто тут найжирніший?» або «бот, що мені робити?», і почуєш про своїх, а не казку. "
            "На «хто сьогодні платить?» теж відповість, жереб чесний.\n\n"
            "Щодня в нього новий настрій, від філософа до бандита з калюжі. І він пам'ятає, хто як із ним говорить: "
            "хвалиш, станеш улюбленцем, а за образи він дметься. Глянь /mood\n\n"
            "«Хроніка» о 20:30 щовечора виходить в іншому жанрі: то кримінал, то серіал, то прогноз погоди.\n\n"
            "Твоє звертання до хряка йде в Google без імені, разом з останніми репліками вашої розмови з ним. "
            "Адмін може все це вимкнути в /settings"
        ),
    },
]


def latest():
    """Найновіший запис. Абзац про ШІ є лише тоді, коли він справді відповів (butt_in.selfcheck після деплою)."""
    if not UPDATES:
        return None
    upd = dict(UPDATES[-1])
    import pig_ai   # тут, бо pig_ai сам бере цей модуль
    if upd.get('ai_text') and pig_ai.ready() and pig_ai.answered:
        start, _, end = upd['text'].rpartition('\n\n')
        upd['text'] = f"{start}\n\n{upd['ai_text']}\n\n{end}"
    return upd


# ---------------- База ----------------

def init_tables():
    _db._q('''CREATE TABLE IF NOT EXISTS update_posts (
        update_id TEXT PRIMARY KEY,
        posted_at BIGINT,
        chats_total INTEGER DEFAULT 0,
        chats_sent INTEGER DEFAULT 0,
        skipped BOOLEAN DEFAULT FALSE
    )''')
    _db._q('''CREATE TABLE IF NOT EXISTS bot_chats (
        chat_id BIGINT PRIMARY KEY,
        active BOOLEAN DEFAULT TRUE,
        title TEXT,
        updated_at BIGINT
    )''')


def record_chat(chat_id, active, title=None):
    """Бота додали в групу (active=True) або вигнали з неї (False)."""
    try:
        chat_id = int(chat_id)
    except (TypeError, ValueError):
        return
    if chat_id >= 0:
        return
    _db._q('''INSERT INTO bot_chats (chat_id, active, title, updated_at) VALUES (%s, %s, %s, %s)
              ON CONFLICT (chat_id) DO UPDATE SET active = EXCLUDED.active,
                  title = COALESCE(EXCLUDED.title, bot_chats.title), updated_at = EXCLUDED.updated_at''',
           (chat_id, bool(active), (title or '')[:200] or None, int(time.time())))


# Таблиці, де лишаються сліди груп: хряки, лічильник повідомлень, щоденна свиня, /settings
_CHAT_SOURCES = (
    'SELECT chat_id FROM hryaky WHERE chat_id < 0',
    'SELECT chat_id FROM stats WHERE chat_id < 0',
    'SELECT chat_id FROM pig_daily WHERE chat_id < 0',
    'SELECT chat_id FROM chat_settings WHERE chat_id < 0',
    'SELECT chat_id FROM bot_chats WHERE active',
)


def known_chats():
    """Усі групи, де є бот: з даних гри плюс таблиця bot_chats, мінус ті, звідки його вигнали."""
    chats = set()
    for sql in _CHAT_SOURCES:
        rows = _db._q(sql, fetch='all') or []
        chats.update(int(r[0]) for r in rows if r and r[0] is not None)
    gone = _db._q('SELECT chat_id FROM bot_chats WHERE NOT active', fetch='all') or []
    chats -= {int(r[0]) for r in gone}
    return sorted(chats)


def _claim(update_id, skipped=False):
    """Займає запис. True лише для тієї копії бота, яка вставила рядок першою."""
    row = _db._q('''INSERT INTO update_posts (update_id, posted_at, skipped) VALUES (%s, %s, %s)
                    ON CONFLICT (update_id) DO NOTHING RETURNING update_id''',
                 (update_id, int(time.time()), bool(skipped)), fetch='one')
    return bool(row)


def status(update_id):
    return _db._q('SELECT posted_at, chats_total, chats_sent, skipped FROM update_posts WHERE update_id = %s',
                  (update_id,), fetch='one')


# ---------------- Відправка ----------------

def _is_gone(err):
    text = str(err).lower()
    return any(s in text for s in ('bot was kicked', 'bot is not a member', 'chat not found',
                                   'group chat was upgraded', 'bot was blocked', 'chat_write_forbidden'))


def send_post(bot, chat_id, upd):
    """Гіфка свині з підписом. Якщо гіфка не пройшла, будь-яка інша свиня, а потім просто текст."""
    import pigs
    text = upd['text'][:CAPTION_MAX]
    gid = upd.get('gif')
    if gid:
        for url in pigs._giphy_urls(gid):
            try:
                bot.send_animation(chat_id, url, caption=text)
                return True
            except Exception as e:
                if _is_gone(e) or pigs._is_chat_problem(e):
                    raise
                logger.info(f"📣 Гіфка {gid} не пройшла в {chat_id}: {str(e)[:120]}")
    if pigs.send_random(bot, chat_id, kind='giphy', caption=text):
        return True
    bot.send_message(chat_id, text)
    return True


def publish_pending(bot):
    """Розсилає найновіший пост, якщо його ще не було. Повертає (надіслано, усього), None або WAIT, якщо ШІ ще мовчить."""
    upd = latest()
    if not upd:
        return None
    if upd.get('needs_ai'):
        import pig_ai
        if not (pig_ai.ready() and pig_ai.answered):
            return WAIT
    init_tables()
    for old in UPDATES[:-1]:
        _claim(old['id'], skipped=True)
    if not _claim(upd['id']):
        return None
    chats = known_chats()
    sent = 0
    for chat_id in chats:
        try:
            if not _db.chat_setting(chat_id, 'autoposts'):
                continue
            send_post(bot, chat_id, upd)
            sent += 1
        except Exception as e:
            logger.warning(f"⚠️ Пост про оновлення не дійшов у {chat_id}: {str(e)[:150]}")
            if _is_gone(e):
                record_chat(chat_id, False)
        time.sleep(SEND_PAUSE)
    _db._q('UPDATE update_posts SET chats_total = %s, chats_sent = %s WHERE update_id = %s',
           (len(chats), sent, upd['id']))
    logger.info(f"📣 Пост про оновлення {upd['id']}: {sent} з {len(chats)} чатів")
    return sent, len(chats)


def start(bot, delay=START_DELAY):
    if os.environ.get('UPDATE_POSTS', '1') == '0':
        logger.info("📣 Пости про оновлення вимкнено (UPDATE_POSTS=0)")
        return

    def run():
        time.sleep(delay)
        try:
            for _ in range(AI_TRIES):
                if publish_pending(bot) != WAIT:
                    break
                logger.info("📣 Пост про ШІ чекає, доки ШІ відповість")
                time.sleep(AI_PAUSE)
        except Exception as e:
            logger.error(f"❌ Пост про оновлення: {e}", exc_info=True)

    threading.Thread(target=run, daemon=True, name='update-post').start()
