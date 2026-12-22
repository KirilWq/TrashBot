"""
🎆 Новорічна ніч у чатах і підсумки чату.

Що бачать гравці (час за Києвом):
- 31.12 о 18:00: картка з підсумками чату. Та сама картка будь-коли: /recap.
- 31.12 о 21:00: таз олів'є на весь чат. Кожен кришить кнопкою раз на 10 хвилин.
  Наповнили до опівночі: усім, хто кришив, більша нагорода.
- 00:00: відлік, привітання і кнопка «Цокнутись»: передбачення для хряка на новий рік.
  Цокатись можна до кінця 1 січня.
- /newyear показує, що відбувається зараз.

Як це працює:
- Увесь стан у базі (ny_night, ny_table, ny_toast), а кожен пост і кожна нагорода мають
  позначку в event_gifts_sent. Перезапуск на Render нічого не губить і не дублює:
  бот після старту доганяє пропущений пост, якщо його час ще не минув.
- Чат, де вимкнено «📣 Повідомлення бота в чат» (/settings), постів не отримує.
  Команди й кнопки там працюють.
- Підсумки беруть лише те, що справді є в базі, і кажуть, з якої дати рахують.
  Лічильник повідомлень сюди не входить: він не бачить повідомлень адмінів чату.
"""
import logging
import random
import threading
import time

from telebot import types

import db as _db
import i18n
import pigs
import update_posts
import visuals

logger = logging.getLogger(__name__)

RECAP_BEFORE = 6 * 3600     # 18:00
TABLE_BEFORE = 3 * 3600     # 21:00
TABLE_POST_UNTIL = 20 * 60  # за 20 хвилин до півночі стіл уже не оголошуємо
COUNTDOWN = 10              # секунд до півночі
COUNTDOWN_MAX_CHATS = 10    # на більше чатів одразу секунд не вистачить
MIDNIGHT_POST_UNTIL = 12 * 3600
TOAST_SECONDS = 24 * 3600

CUT_COOLDOWN = 600
GOAL_PER_HOG, GOAL_MIN, GOAL_MAX = 4, 6, 60
ACTIVE_DAYS = 14

FULL_ENERGY, FULL_FLAKES, CHEF_COINS = 2, 5, 50
PART_ENERGY = 1
TOAST_FLAKES, FIRST_COINS = 3, 50
TOASTS_SHOWN = 8

CUTS_ONE = (
    "кинув у таз варену картоплю",
    "покришив огірок разом із ратицею",
    "висипав банку горошку",
    "вилив туди пів відра майонезу",
    "натер моркви, бо її не шкода",
    "розбив яйця. На щастя, курячі",
    "приніс ковбасу й просив не питати, хто це був",
    "покришив цибулю й розревівся",
)
CUTS_TWO = (
    "вкрав у сусідів готове олів'є й перекинув у наш таз",
    "притягнув мішок картоплі й брата на підмогу",
    "кришив обома ратицями й ледь не відхопив собі хвіст",
)
CUTS_ZERO = (
    "зжер усе, що мав кришити",
    "заснув мордою в тазу",
    "упустив миску й злизав усе з підлоги",
)

# Номер передбачення лежить у базі: нові додаємо лише в кінець
WISHES = (
    "Розжереться так, що двері доведеться різати болгаркою.",
    "Виграє в казино й того ж вечора все спустить.",
    "Закохається в сусідське корито.",
    "Тричі втече з дому й тричі повернеться жерти.",
    "Стане блогером. П'ять підписників, усі родичі.",
    "Навчиться відкривати холодильник рилом.",
    "Дасть босу в п'ятак і пів року про це розповідатиме.",
    "Сяде на дієту першого січня, другого злізе.",
    "Побачить сало в магазині й упізнає дядька.",
    "Зжере ялинку, гірлянду й твою заначку.",
    "Шість разів поспіль стане лохом дня.",
    "Купить скін, у якому його рідна мати не впізнає.",
    "Проспить увесь березень, і ніхто не помітить.",
    "Очолить гільдію, бо решта просто не прийшла.",
    "Знайде трюфель і проміняє його на пиво.",
    "Напише мемуари «Як я не став ковбасою».",
    "Виграє перегони, бо суперник здохне на старті.",
    "Піде у вегетаріанці й об'їсть їх до нитки.",
    "Облисіє. Зате смалити вже не треба.",
    "Відкриє шаурмічну. З чого шаурма, краще не питай.",
    "Переживе ще одне олів'є й знову не потрапить туди ковбасою.",
    "Набере стільки, що під ним трісне асфальт.",
    "Заведе коханку в чужому чаті й спалиться на першій же гіфці.",
    "Обісреться в найважливіший момент, але красиво.",
)

_bot = None
_done = set()        # (рік, що) вже зроблено цією копією бота
clock = time.time    # тести підміняють час
nap = time.sleep


# ---------------------------------------------------------------- час

def _kyiv(ts):
    from datetime import datetime, timezone, timedelta
    try:
        from zoneinfo import ZoneInfo
        return datetime.fromtimestamp(ts, ZoneInfo('Europe/Kiev'))
    except Exception:
        return datetime.fromtimestamp(ts, timezone(timedelta(hours=2)))


def night_of(now):
    """(рік, північ) новорічної ночі, що триває або буде наступною. 1 січня це ще та сама ніч."""
    d = _kyiv(now)
    year = d.year if (d.month, d.day) == (1, 1) else d.year + 1
    return year, _db._kyiv_ts(year, 1, 1)


def phase(now):
    """soon (грудень), table (21:00–00:00), toast (1 січня) або off."""
    _, midnight = night_of(now)
    if midnight <= now < midnight + TOAST_SECONDS:
        return 'toast'
    if midnight - TABLE_BEFORE <= now < midnight:
        return 'table'
    return 'soon' if _kyiv(now).month == 12 else 'off'


# ---------------------------------------------------------------- база

def init_tables():
    _db._ensure('ny_night', '''CREATE TABLE IF NOT EXISTS ny_night (
        chat_id BIGINT NOT NULL, year INTEGER NOT NULL, goal INTEGER NOT NULL,
        settled BOOLEAN NOT NULL DEFAULT FALSE, opened_at BIGINT, PRIMARY KEY (chat_id, year))''')
    _db._ensure('ny_table', '''CREATE TABLE IF NOT EXISTS ny_table (
        chat_id BIGINT NOT NULL, year INTEGER NOT NULL, user_id BIGINT NOT NULL, name TEXT,
        n INTEGER NOT NULL DEFAULT 0, last_at BIGINT NOT NULL, PRIMARY KEY (chat_id, year, user_id))''')
    _db._ensure('ny_toast', '''CREATE TABLE IF NOT EXISTS ny_toast (
        chat_id BIGINT NOT NULL, year INTEGER NOT NULL, user_id BIGINT NOT NULL, name TEXT, hog TEXT,
        wish INTEGER NOT NULL, at BIGINT NOT NULL, PRIMARY KEY (chat_id, year, user_id))''')


def _key(year, what):
    return f"nynight-{year}:{what}"


def open_table(chat_id, year, now):
    """Заводить таз для чату (раз на ніч). Мета залежить від того, скільки хряків ще їдять."""
    init_tables()
    row = _db._q('SELECT COUNT(*) FROM hryaky WHERE chat_id = %s AND last_feed >= %s',
                 (chat_id, int(now) - ACTIVE_DAYS * 86400), fetch='one')
    goal = max(GOAL_MIN, min(GOAL_MAX, GOAL_PER_HOG * int(row[0] if row else 0)))
    _db._q('''INSERT INTO ny_night (chat_id, year, goal, opened_at) VALUES (%s, %s, %s, %s)
              ON CONFLICT DO NOTHING''', (chat_id, year, goal, int(now)))


def table_state(chat_id, year):
    """None, якщо таза не було, або dict(goal, total, players=[(user_id, name, n)])."""
    init_tables()
    row = _db._q('SELECT goal FROM ny_night WHERE chat_id = %s AND year = %s', (chat_id, year), fetch='one')
    if not row:
        return None
    rows = _db._q('''SELECT user_id, name, n FROM ny_table WHERE chat_id = %s AND year = %s
                     ORDER BY n DESC, last_at, user_id''', (chat_id, year), fetch='all') or []
    players = [(int(u), nm or str(u), int(n)) for u, nm, n in rows]
    return dict(goal=int(row[0]), total=sum(p[2] for p in players), players=players)


def add_cut(chat_id, year, user_id, name, n, now):
    """True, якщо покришив. Інакше скільки секунд ще чекати."""
    now = int(now)
    row = _db._q('''INSERT INTO ny_table (chat_id, year, user_id, name, n, last_at) VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (chat_id, year, user_id) DO UPDATE SET n = ny_table.n + EXCLUDED.n,
                        name = EXCLUDED.name, last_at = EXCLUDED.last_at
                    WHERE ny_table.last_at <= %s RETURNING n''',
                 (chat_id, year, user_id, name, n, now, now - CUT_COOLDOWN), fetch='one')
    if row:
        return True
    last = _db._q('SELECT last_at FROM ny_table WHERE chat_id = %s AND year = %s AND user_id = %s',
                  (chat_id, year, user_id), fetch='one')
    return max(1, CUT_COOLDOWN - (now - int(last[0]))) if last else CUT_COOLDOWN


def get_toast(chat_id, year, user_id):
    init_tables()
    row = _db._q('SELECT hog, wish FROM ny_toast WHERE chat_id = %s AND year = %s AND user_id = %s',
                 (chat_id, year, user_id), fetch='one')
    return (row[0] or '', int(row[1])) if row else None


def toasts(chat_id, year):
    """[(name, hog, wish)] від першого до останнього."""
    init_tables()
    rows = _db._q('SELECT name, hog, wish FROM ny_toast WHERE chat_id = %s AND year = %s ORDER BY at, user_id',
                  (chat_id, year), fetch='all') or []
    return [(n or '', h or '', int(w)) for n, h, w in rows]


def _flakes(what, year, user_id, chat_id, amount):
    """Сніжинки спільні для всіх чатів гравця, тож даємо їх раз за ніч. True, якщо дали зараз."""
    now = int(clock())
    event = next((e for e in _db.get_all_events() if e['event_type'] == 'christmas' and e['is_active']
                  and e['start_date'] <= now <= e['end_date']), None)
    return bool(event) and _db.give_gift_flakes(_key(year, what), user_id, event['id'], chat_id, amount)


def settle(chat_id, year):
    """Роздає нагороди за таз. Кожна нагорода має свою позначку, тож повтор безпечний."""
    st = table_state(chat_id, year)
    if not st:
        return None
    full = st['total'] >= st['goal']
    for user_id, _name, _n in st['players']:
        if not _db.mark_gift_sent(_key(year, f'table:{chat_id}:{user_id}')):
            continue
        _db.add_to_inventory(user_id, chat_id, 'energy', FULL_ENERGY if full else PART_ENERGY)
        if full:
            _flakes('tableflakes', year, user_id, chat_id, FULL_FLAKES)
    if full and _db.mark_gift_sent(_key(year, f'chef:{chat_id}')):
        _db.add_coins(st['players'][0][0], chat_id, CHEF_COINS, apply_skin_bonus=False)
    _db._q('UPDATE ny_night SET settled = TRUE WHERE chat_id = %s AND year = %s', (chat_id, year))
    return st


def settle_pending(year):
    init_tables()
    rows = _db._q('SELECT chat_id FROM ny_night WHERE year = %s AND NOT settled', (year,), fetch='all') or []
    for (chat_id,) in rows:
        settle(int(chat_id), year)


# ---------------------------------------------------------------- тексти

def _nt(name, limit=32):
    name = ' '.join(str(name or '').split())
    return i18n.no_translate(name if len(name) <= limit else name[:limit - 1] + '…')


def _user_name(user):
    return f"@{user.username}" if user.username else (user.first_name or str(user.id))


def _bar(total, goal, width=10):
    filled = min(width, total * width // goal)
    return '▓' * filled + '░' * (width - filled)


def table_text(st, last=''):
    lines = ["🥗 Новорічний таз олів'є", "",
             "Хряки кришать на весь чат. Тисни кнопку й кидай, що знайшов удома: раз на 10 хвилин, до опівночі.", "",
             f"{_bar(st['total'], st['goal'])} {st['total']} / {st['goal']}"]
    if last:
        lines += [last]
    if st['players']:
        who = ', '.join(f"{_nt(n)} ({k})" for _u, n, k in st['players'][:15])
        lines += ["", f"Кришили: {who}"]
    lines += ["", "Таз повний, але ще влізе. Хто не кришив, встигни до опівночі, бо лишишся без нагороди."
              if st['total'] >= st['goal'] else
              "Наповните: кожному, хто кришив, 2 енергетики й 5 сніжинок, а головному кухарю ще 50 монет. "
              "Не встигнете: по одному енергетику."]
    return '\n'.join(lines)


def table_markup():
    m = types.InlineKeyboardMarkup()
    m.add(types.InlineKeyboardButton("🔪 Кришити", callback_data='nyn:cut'))
    return m


def table_result(st):
    if not st:
        return ''
    if not st['players']:
        return "Олів'є ніхто не кришив, тож закушуємо хлібом."
    if st['total'] >= st['goal']:
        return ("Олів'є вистачило на весь чат. Хто кришив, забирає 2 енергетики й 5 сніжинок. "
                f"Головний кухар: {_nt(st['players'][0][1])}, йому ще 50 монет.")
    return f"Таз лишився неповний: {st['total']} / {st['goal']}. Хто кришив, має по енергетику, решта гризе сухий хліб."


def toast_text(chat_id, year, st):
    lines = [f"🎆 З Новим роком, свинарнику! Уже {year}", ""]
    result = table_result(st)
    if result:
        lines += [result, ""]
    lines.append("Цокайся кнопкою, і хряк почує, що його чекає цього року. За тост 3 сніжинки, "
                 "першому в чаті ще 50 монет. Наливаємо до кінця 1 січня.")
    done = toasts(chat_id, year)
    if done:
        lines += ["", "Цокнулись:"]
        lines += [f"🥂 {_nt(n)}, {_nt(h)}: {WISHES[w % len(WISHES)]}" for n, h, w in done[-TOASTS_SHOWN:]]
        if len(done) > TOASTS_SHOWN:
            lines.append(f"Раніше цокнулись ще: {len(done) - TOASTS_SHOWN}")
    return '\n'.join(lines)


def toast_markup():
    m = types.InlineKeyboardMarkup()
    m.add(types.InlineKeyboardButton("🥂 Цокнутись", callback_data='nyn:toast'))
    return m


def soon_text(chat_id, now):
    year, midnight = night_of(now)
    left = int(midnight - now)
    days, hours, mins = left // 86400, left % 86400 // 3600, left % 3600 // 60
    left_text = f"{days} дн. {hours} год" if days else f"{hours} год {mins} хв"
    lines = ["🎆 Новорічна ніч у свинарнику", "",
             "31 грудня о 18:00 покажу підсумки чату. Не терпиться: /recap",
             "О 21:00 виставлю таз, і хряки кришитимуть олів'є. Наповните до опівночі: кожному, хто кришив, "
             "2 енергетики й 5 сніжинок.",
             "Опівночі цокаємось. Хряк почує передбачення на рік, а ти отримаєш 3 сніжинки. Перший у чаті ще й 50 монет.",
             "",
             "Сніжинки за ніч даю раз, у скількох чатах ти б не святкував.",
             "", f"До Нового року лишилось: {left_text}"]
    if not _db.chat_setting(chat_id, 'autoposts'):
        lines += ["", "Сам я в цей чат не пишу, так вирішив адмін (/settings). О 21:00 і опівночі поклич мене: /newyear"]
    return '\n'.join(lines)


# ---------------------------------------------------------------- підсумки чату

def recap_data(chat_id, title=''):
    """Дані для картки або None, якщо хряків у чаті нема. Усе рахуємо з першого запису про цей чат."""
    q = lambda sql: _db._q(sql, (chat_id,), fetch='all') or []
    hogs = {int(r[0]): dict(owner=r[1] or str(r[0]), name=r[2] or 'Безіменний Хряк', weight=int(r[3] or 0),
                            max_weight=int(r[4] or 0), feeds=int(r[5] or 0), born=int(r[6] or 0))
            for r in q('SELECT user_id, username, name, weight, max_weight, feed_count, created_at '
                       'FROM hryaky WHERE chat_id = %s ORDER BY user_id')}
    if not hogs:
        return None
    starts = [h['born'] for h in hogs.values()]
    counters = {}
    for key, sql in (
        ('boss', 'SELECT user_id, SUM(damage_dealt), MIN(joined_at) FROM boss_battle_participants WHERE chat_id = %s GROUP BY user_id'),
        ('trachen', 'SELECT user_id, COUNT(*), MIN(created_at) FROM trachenzebiten WHERE chat_id = %s GROUP BY user_id'),
        ('quiz', 'SELECT user_id, COUNT(*) FILTER (WHERE correct), MIN(answered_at) FROM quiz_progress WHERE chat_id = %s GROUP BY user_id'),
        ('duels', 'SELECT user_id, duels_won, 0 FROM user_stats WHERE chat_id = %s'),
        ('casino', 'SELECT user_id, casino_losses, 0 FROM user_stats WHERE chat_id = %s'),
    ):
        rows = q(sql)
        starts += [int(r[2] or 0) for r in rows]
        counters[key] = {int(r[0]): int(r[1] or 0) for r in rows if int(r[0]) in hogs}
    starts = [s for s in starts if s > 86400 * 365]
    since = _kyiv(min(starts)).strftime('%d.%m.%Y') if starts else ''

    awards = []   # (емодзі, номінація, хряк, власник, підпис до числа, число)

    def award(icon, label, uid, what, value):
        awards.append((icon, label, hogs[uid]['name'], hogs[uid]['owner'], what, int(value)))

    def best(icon, label, table, what):
        uid = max(table, key=lambda u: (table[u], -u), default=None)
        if uid is not None and table[uid] > 0:
            award(icon, label, uid, what, table[uid])

    best('🏋️', "Найжирніший", {u: h['weight'] for u, h in hogs.items()}, "кг")
    best('🍽️', "Жере за трьох", {u: h['feeds'] for u, h in hogs.items()}, "годувань")
    lost = {u: h['max_weight'] - h['weight'] for u, h in hogs.items()
            if h['max_weight'] >= 30 and h['weight'] < 0.7 * h['max_weight']}
    best('🦴', "Схуд до кісток", lost, "кг втрачено")
    best('⚔️', "Перший на районі", counters['duels'], "перемог у дуелях")
    best('🐲', "Гроза босів", counters['boss'], "урону босам")
    best('🎰', "Спонсор казино", counters['casino'], "програшів")
    best('💕', "Головний безсоромник", counters['trachen'], "спарювань")
    best('🧠', "Найрозумніша свиня", counters['quiz'], "правильних відповідей")
    return dict(title=' '.join(str(title or '').split()), since=since, hogs=len(hogs),
                weight=sum(h['weight'] for h in hogs.values()), feeds=sum(h['feeds'] for h in hogs.values()),
                damage=sum(counters['boss'].values()), awards=awards)


def recap_caption(data, extra=''):
    text = "📜 Підсумки чату"
    if data['since']:
        text += f"\n\nРахую з {data['since']}, старіших записів у мене нема."
    return text + (f"\n\n{extra}" if extra else '')


def recap_text(data, extra=''):
    """Ті самі підсумки словами, якщо картинка не намалювалась."""
    f = visuals._fmt
    lines = [recap_caption(data), "",
             f"Хряків у чаті: {data['hogs']}, разом {f(data['weight'])} кг. Годувань: {f(data['feeds'])}", ""]
    for icon, label, hog, owner, what, value in data['awards']:
        lines.append(f"{icon} {label}: {_nt(hog)} ({_nt(owner)}), {f(value)} {what}")
    return '\n'.join(lines) + (f"\n\n{extra}" if extra else '')


def render_recap(data, lang='uk'):
    """data з recap_data()."""
    t = lambda s: i18n.translate(s, lang)
    V = visuals
    awards = data['awards']
    rows = (len(awards) + 1) // 2
    W, H = 1200, 400 + rows * 124
    c = V.Canvas(W, H, V._ny_background(W, H))
    white, muted, gold = (255, 255, 255), (178, 196, 235), (255, 206, 100)

    V._draw_pig(c, 1066, 128, 60, dict(hat='santa'))
    c.text(56, 84, t("Підсумки чату"), 'ExtraBold', 54, white, max_w=880)
    sub = ' · '.join(x for x in (data['title'], f"{t('рахую з')} {data['since']}" if data['since'] else '') if x)
    c.text(58, 142, sub, 'Medium', 24, muted, max_w=880)

    tiles = [('🐷', t("Хряків"), V._fmt(data['hogs'])), ('⚖️', t("Разом важать"), f"{V._fmt(data['weight'])} {t('кг')}"),
             ('🍽️', t("Годувань"), V._fmt(data['feeds'])), ('🐲', t("Урон босам"), V._fmt(data['damage']))]
    tw = (1088 - 3 * 16) / 4
    for i, (icon, label, value) in enumerate(tiles):
        x, y = 56 + i * (tw + 16), 200
        c.rect((x, y, x + tw, y + 122), 22, fill=(255, 255, 255, 28))
        c.emoji(icon, x + 20, y + 20, 26)
        c.text(x + 58, y + 34, label, 'SemiBold', 19, muted, max_w=tw - 74)
        c.text(x + 20, y + 84, value, 'ExtraBold', 36, white, max_w=tw - 36)

    cw = (1088 - 16) / 2
    for i, (icon, label, hog, owner, what, value) in enumerate(awards):
        x = 56 + (i % 2) * (cw + 16)
        y = 346 + (i // 2) * 124
        c.rect((x, y, x + cw, y + 108), 22, fill=(255, 255, 255, 20), outline=(255, 255, 255, 50), width=2)
        c.emoji(icon, x + 20, y + 30, 48)
        num = V._fmt(value)
        nw = min(200, max(c.measure(num, 'ExtraBold', 32), c.measure(t(what), 'Medium', 16)))
        left = cw - 92 - nw - 34
        c.text(x + 88, y + 25, t(label), 'SemiBold', 18, gold, max_w=left)
        c.text(x + 88, y + 55, t(hog), 'Bold', 25, white, max_w=left)
        c.text(x + 88, y + 85, owner, 'Medium', 18, muted, max_w=left)
        c.text(x + cw - 20, y + 42, num, 'ExtraBold', 32, white, anchor='r', max_w=200)
        c.text(x + cw - 20, y + 76, t(what), 'Medium', 16, muted, anchor='r', max_w=200)
    c.text(W / 2, H - 28, 'TrashBot · /recap', 'Medium', 16, (130, 145, 190), anchor='m')
    return c.to_jpeg()


visuals.RENDERERS['recap'] = render_recap


# ---------------------------------------------------------------- пости вночі

def _quiet(chat_id):
    return not _db.chat_setting(chat_id, 'autoposts')


def _post(chat_id, fn):
    """Одна спроба й один повтор, якщо збій тимчасовий. Повертає результат fn або None."""
    for attempt in (1, 2):
        try:
            return fn()
        except Exception as e:
            logger.warning(f"⚠️ Новорічний пост у {chat_id} не пішов: {str(e)[:150]}")
            if update_posts._is_gone(e):
                update_posts.record_chat(chat_id, False)
                return None
            if attempt == 1:
                nap(3)
    return None


def _claim_chats(year, what):
    """Групи, куди цей пост ще не йшов. Позначка ставиться до відправки: краще пропустити, ніж задублювати."""
    update_posts.init_tables()
    return [c for c in update_posts.known_chats()
            if not _quiet(c) and _db.mark_gift_sent(_key(year, f'{what}:c:{c}'))]


def _chat_title(chat_id):
    try:
        return getattr(_bot.get_chat(chat_id), 'title', '') or ''
    except Exception:
        return ''


def post_recaps(year):
    extra = "О 21:00 хряки кришать олів'є на весь чат, опівночі цокаємось. Що там буде: /newyear"
    sent = 0
    for chat_id in _claim_chats(year, 'recap'):
        data = recap_data(chat_id, _chat_title(chat_id))
        if not data:
            continue

        def photo():
            buf, _ = visuals.render('recap', data, 'uk')
            return _bot.send_photo(chat_id, buf, caption=i18n.translate(recap_caption(data, extra), 'uk'))

        if _post(chat_id, photo) or _post(chat_id, lambda: _bot.send_message(chat_id, recap_text(data, extra))):
            sent += 1
        nap(1)
    logger.info(f"🎆 Підсумки чату: {sent} чатів")


def post_tables(year, now):
    sent = 0
    for chat_id in _claim_chats(year, 'table'):
        if not _db.chat_players(chat_id):
            continue
        open_table(chat_id, year, now)
        text = table_text(table_state(chat_id, year))
        if _post(chat_id, lambda: _bot.send_message(chat_id, text, reply_markup=table_markup())):
            sent += 1
        nap(1)
    logger.info(f"🥗 Таз олів'є: {sent} чатів")


def countdown(year, midnight):
    """Останні секунди року: одне повідомлення, яке змінюється. Повертає {chat_id: message_id}."""
    chats = [c for c in update_posts.known_chats() if not _quiet(c)]
    if not chats or len(chats) > COUNTDOWN_MAX_CHATS:
        return {}
    msgs = {}
    for chat_id in _claim_chats(year, 'countdown'):
        try:
            msgs[chat_id] = _bot.send_message(chat_id, "🕛 До Нового року лічені секунди").message_id
        except Exception as e:
            logger.warning(f"⚠️ Відлік у {chat_id}: {str(e)[:120]}")
    for sec in (7, 5, 3, 2, 1):
        wait = midnight - sec - clock()
        if wait < -0.5:
            continue
        if wait > 0:
            nap(wait)
        for chat_id, mid in msgs.items():
            try:
                _bot.edit_message_text(f"🕛 {sec}", chat_id, mid)
            except Exception:
                pass
    wait = midnight - clock()
    if wait > 0:
        nap(wait)
    return msgs


def post_midnight(year, msgs=None):
    msgs = msgs or {}
    chats = _claim_chats(year, 'midnight')
    sent = []
    for chat_id in chats:   # спершу привітання всім, потім гіфки
        text = toast_text(chat_id, year, settle(chat_id, year))

        def go():
            if chat_id in msgs:
                try:
                    _bot.edit_message_text(text, chat_id, msgs[chat_id], reply_markup=toast_markup())
                    return True
                except Exception as e:
                    logger.warning(f"⚠️ Відлік у {chat_id} не став привітанням, шлю нове: {str(e)[:120]}")
            return _bot.send_message(chat_id, text, reply_markup=toast_markup())

        if _post(chat_id, go):
            sent.append(chat_id)
    for chat_id in sent:
        try:
            pigs.send_random(_bot, chat_id, kind='giphy')
        except Exception as e:
            logger.warning(f"⚠️ Новорічна гіфка в {chat_id}: {str(e)[:120]}")
        nap(1)
    logger.info(f"🎆 Північ: {len(sent)} чатів")


def tick():
    """Робить усе, чий час настав. Повертає, скільки секунд спати."""
    now = clock()
    year, midnight = night_of(now)

    def once(what, fn):
        if (year, what) not in _done:
            fn()
            _done.add((year, what))

    if midnight - RECAP_BEFORE <= now < midnight - TABLE_BEFORE:
        once('recap', lambda: post_recaps(year))
    elif midnight - TABLE_BEFORE <= now < midnight - TABLE_POST_UNTIL:
        once('table', lambda: post_tables(year, now))
    elif midnight - COUNTDOWN - 2 <= now < midnight:
        msgs = countdown(year, midnight)
        once('midnight', lambda: post_midnight(year, msgs))
    elif midnight <= now < midnight + MIDNIGHT_POST_UNTIL:
        once('midnight', lambda: post_midnight(year))
    now = clock()   # відлік до півночі міг перейти в новий рік
    d = _kyiv(now)
    if d.month == 1 and d.day <= 14:   # чати без постів і ті, де бот проспав північ
        if (d.year, 'settle') not in _done:
            settle_pending(d.year)
            _done.add((d.year, 'settle'))
    marks = [m - now for m in (midnight - RECAP_BEFORE, midnight - TABLE_BEFORE, midnight - COUNTDOWN, midnight) if m > now]
    return max(0.2, min([600] + marks))


def start(bot):
    """Потік, що прокидається рівно о 18:00, 21:00 і за 10 секунд до півночі."""
    global _bot
    _bot = bot

    def loop():
        nap(45)   # стара копія бота під час деплою встигає вимкнутись
        while True:
            pause = 60
            try:
                pause = tick()
            except Exception as e:
                logger.error(f"❌ Новорічна ніч: {e}", exc_info=True)
            nap(pause)

    threading.Thread(target=loop, daemon=True, name='newyear-night').start()


# ---------------------------------------------------------------- команди й кнопки

def _is_group(chat):
    return chat.type in ('group', 'supergroup')


def newyear_cmd(message):
    try:
        if not _is_group(message.chat):
            _bot.reply_to(message, "🎆 Новий рік зустрічаємо в групі. Додай мене в чат із друзями й напиши там /newyear")
            return
        chat_id, now = message.chat.id, clock()
        year, _ = night_of(now)
        ph = phase(now)
        if ph == 'soon':
            _bot.reply_to(message, soon_text(chat_id, now))
        elif ph == 'table':
            open_table(chat_id, year, now)
            _bot.reply_to(message, table_text(table_state(chat_id, year)), reply_markup=table_markup())
        elif ph == 'toast':
            _bot.reply_to(message, toast_text(chat_id, year, settle(chat_id, year)), reply_markup=toast_markup())
        else:
            text = "🎆 Новорічна ніч уже минула. Наступна 31 грудня о 21:00."
            mine = get_toast(chat_id, year - 1, message.from_user.id)
            if mine:
                text += f"\n\nЩо я тоді напророчив. {_nt(mine[0])}: {WISHES[mine[1] % len(WISHES)]}"
            _bot.reply_to(message, text)
    except Exception as e:
        logger.error(f"❌ /newyear: {e}", exc_info=True)
        _bot.reply_to(message, "❌ Не вийшло. Спробуй /newyear ще раз за хвилину.")


def recap_cmd(message):
    try:
        if not _is_group(message.chat):
            _bot.reply_to(message, "📜 Підсумки рахую для групи. Напиши /recap у чаті, де живуть хряки.")
            return
        data = recap_data(message.chat.id, message.chat.title)
        if not data:
            _bot.reply_to(message, "📜 Рахувати нема кого: у чаті ще нема хряків. Заведи першого: /grow")
            return
        if visuals.send_card(_bot, message, 'recap', data, recap_caption(data)) is None:
            _bot.reply_to(message, recap_text(data))
    except Exception as e:
        logger.error(f"❌ /recap: {e}", exc_info=True)
        _bot.reply_to(message, "❌ Не вийшло порахувати. Спробуй /recap ще раз за хвилину.")


def _press_cut(call, now, year):
    chat_id, user = call.message.chat.id, call.from_user
    hog = _db.get_hryak_from_db(f"{chat_id}_{user.id}")
    if not hog:
        _bot.answer_callback_query(call.id, "Кришити нема кому. Спершу заведи хряка: /grow", show_alert=True)
        return
    open_table(chat_id, year, now)
    roll = random.random()
    n, pool, note = ((0, CUTS_ZERO, "🐽 У таз не потрапило нічого") if roll < 0.1 else
                     (2, CUTS_TWO, "🔪 Одразу +2 в таз") if roll < 0.25 else
                     (1, CUTS_ONE, "🔪 +1 у таз"))
    res = add_cut(chat_id, year, user.id, _user_name(user), n, now)
    if res is not True:
        _bot.answer_callback_query(call.id, f"⏳ Хряк ще жує. Повертайся до таза через {int(res) // 60 + 1} хв")
        return
    _bot.answer_callback_query(call.id, note)
    last = f"🐷 {_nt(hog['name'])} {random.choice(pool)}."
    _bot.edit_message_text(table_text(table_state(chat_id, year), last), chat_id, call.message.message_id,
                           reply_markup=table_markup())


def _press_toast(call, now, year):
    chat_id, user = call.message.chat.id, call.from_user
    mine = get_toast(chat_id, year, user.id)
    if mine:
        _bot.answer_callback_query(call.id, f"🔮 {_nt(mine[0], 24)}: {WISHES[mine[1] % len(WISHES)]}", show_alert=True)
        return
    hog = _db.get_hryak_from_db(f"{chat_id}_{user.id}")
    if not hog:
        _bot.answer_callback_query(call.id, "Цокатись нема кому. Спершу заведи хряка: /grow", show_alert=True)
        return
    used = {w for _n, _h, w in toasts(chat_id, year)}
    wish = random.choice([i for i in range(len(WISHES)) if i not in used] or range(len(WISHES)))
    new = _db._q('''INSERT INTO ny_toast (chat_id, year, user_id, name, hog, wish, at) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT DO NOTHING''',
                 (chat_id, year, user.id, _user_name(user), hog['name'], wish, int(now)), fetch='rowcount')
    if not new:   # друге натискання прийшло одночасно з першим
        _bot.answer_callback_query(call.id)
        return
    got = []
    if _flakes('toastflakes', year, user.id, chat_id, TOAST_FLAKES):
        got.append(f"+{TOAST_FLAKES} ❄️")
    if _db.mark_gift_sent(_key(year, f'first:{chat_id}')):
        _db.add_coins(user.id, chat_id, FIRST_COINS, apply_skin_bonus=False)
        got.append(f"+{FIRST_COINS} монет за перший тост")
    text = f"🥂 {_nt(hog['name'], 24)}: {WISHES[wish]}" + (f"\n\n{', '.join(got)}" if got else '')
    _bot.answer_callback_query(call.id, text, show_alert=True)
    _bot.edit_message_text(toast_text(chat_id, year, settle(chat_id, year)), chat_id, call.message.message_id,
                           reply_markup=toast_markup())


def night_callback(call):
    try:
        now = clock()
        year, _ = night_of(now)
        what, ph = call.data.split(':', 1)[1], phase(now)
        if not _is_group(call.message.chat):
            _bot.answer_callback_query(call.id)
        elif what == 'cut' and ph == 'table':
            _press_cut(call, now, year)
        elif what == 'toast' and ph == 'toast':
            _press_toast(call, now, year)
        elif what == 'cut' and ph == 'toast':
            _bot.answer_callback_query(call.id, "🎆 Уже Новий рік, таз прибрали. Цокатись тут: /newyear", show_alert=True)
        else:
            _bot.answer_callback_query(call.id, "🎆 Ця кнопка працює лише в новорічну ніч. Коли саме: /newyear", show_alert=True)
    except Exception as e:
        logger.error(f"❌ новорічна кнопка: {e}", exc_info=True)
        try:
            _bot.answer_callback_query(call.id, "❌ Не вийшло, натисни ще раз.")
        except Exception:
            pass


SMOKE_BUTTONS = ['nyn:cut', 'nyn:toast']


def setup(bot):
    global _bot
    _bot = bot
    bot.message_handler(commands=['newyear'])(newyear_cmd)
    bot.message_handler(commands=['recap'])(recap_cmd)
    bot.callback_query_handler(func=lambda call: (call.data or '').startswith('nyn:'))(night_callback)
