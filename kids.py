"""
👶 Малі: /trachen, /breed, /children і все, що з ними можна робити.

- Вагітність триває 10 хвилин. Коли час вийшов, tick() сам приймає пологи й пише в чат:
  забирати нікого не треба (/claimchildren лишилась для нетерплячих).
- Мала свиня важить 10-60 кг, хоч би скільки важили батьки. Раніше вага була середня між батьками,
  і дитина 16-тонного хряка давала б 33 тисячі монет за жертву і сотні тисяч за один рейд.
- Рідкість (⚪🔵🟣🟡🔴) у кожного малого своя і лежить у його рядку таблиці children.
- У рейд іде весь виводок одразу, здобич приходить сама. Стеля RAID_CAP монет за рейд.
- Усе працює кнопками. Старі команди з ID теж живі.
"""
import logging
import math
import random
import time

import barn
import db as _db
import farm
import i18n
from db import GENE_RARITIES, COLOR_TYPES
from farm import kb, pig_name, safe

logger = logging.getLogger(__name__)

MAX_KIDS = 10
TRACHEN_COOLDOWN = 12 * 3600
BREED_COOLDOWN = 24 * 3600
PREGNANCY_CHANCE = 0.1
BREED_PRICE = 100
MARRY_PRICE = 100
BIRTH_COINS, BIRTH_XP = 50, 25

TRAIN_PRICE, TRAIN_KG, TRAIN_COOLDOWN = 50, 5, 12 * 3600

RAID_SECONDS = 2 * 3600
RAID_COOLDOWN = 6 * 3600
RAID_CAP = 150
SQUAD_MAX, SQUAD_PRICE = 10, 200     # /childstamina_upgrade: +10% здобичі за рівень

KID_DUEL_COOLDOWN = 6 * 3600
KID_DUEL_COINS, KID_DUEL_XP, KID_DUEL_KG = 20, 10, 3

SACRIFICE_COINS_MAX, SACRIFICE_XP_MAX = 200, 100

RARITY_KG = {'C': 0, 'R': 4, 'E': 8, 'L': 14, 'S': 20}
RARITY_POWER = {'C': 1, 'R': 1.2, 'E': 1.4, 'L': 1.7, 'S': 2}
RARITY_ORDER = 'CRELS'

NAMES = ("Пампух", "Сопілка", "Хрюндель", "Шкварка", "Бублик", "Кнур Малий", "П'ятачок", "Галушка", "Мамкин Борщ",
         "Тушонка", "Пиріжок", "Кабачок", "Рохля", "Хвостик", "Жопка", "Баняк", "Чіпс", "Зельц", "Ковбасик", "Сраколап",
         "Мудрагель", "Пузир", "Вареник", "Драник", "Смалець", "Гопник", "Картопля", "Сірник", "Нюня", "Бурмило",
         "Холодець", "Рюмсик", "Дзига", "Кавун", "Бздюх", "Шлунок", "Профітроль", "Царапко", "Огірок", "Мотузок")

RAID_TALES = (
    "Малі винесли з городу все, крім гною.",
    "Обчистили чужу комору й навіть не посварились.",
    "Видурили гроші в тітки на базарі, розплакались за командою.",
    "Вкрали велосипед, продали велосипед, купили пиріжків.",
    "Половину здобичі зжерли дорогою, решту чесно принесли.",
    "Одного забули в кущах, але потім згадали.",
    "Вдали з себе сиріт. Працює щоразу.",
    "Пограбували курник. Кури дали свідчення проти собаки.",
)

_bot = None
_get_hryak = None
_add_xp = None


# ---------------------------------------------------------------- база

_KID = 'id, user_id, chat_id, father_user_id, mother_user_id, name, weight, inherited_trait, born_at, gene_rarity, color_type, co_owner_id'


def init_tables():
    _db._ensure('kid_raids', '''CREATE TABLE IF NOT EXISTS kid_raids (
        chat_id BIGINT NOT NULL, user_id BIGINT NOT NULL, name TEXT, kind TEXT NOT NULL, reward INTEGER NOT NULL,
        kids INTEGER NOT NULL, ends_at BIGINT NOT NULL, topic BIGINT, done BOOLEAN NOT NULL DEFAULT FALSE,
        PRIMARY KEY (chat_id, user_id))''')


def _kid(row):
    if not row:
        return None
    k = dict(zip(_KID.split(', '), row))
    k['id'], k['user_id'], k['weight'] = int(k['id']), int(k['user_id']), int(k['weight'] or 1)
    k['born_at'] = int(k['born_at'] or 0)
    k['gene_rarity'] = k['gene_rarity'] if k['gene_rarity'] in RARITY_POWER else 'C'
    return k


def kids_of(user_id, chat_id):
    """Виводок гравця (і спільні онуки), найважчі перші."""
    rows = _db._q(f'''SELECT {_KID} FROM children WHERE chat_id = %s AND (user_id = %s OR co_owner_id = %s)
                      ORDER BY weight DESC, id''', (chat_id, user_id, user_id), fetch='all') or []
    return [_kid(r) for r in rows]


def kid_by_id(kid_id, user_id, chat_id):
    return next((k for k in kids_of(user_id, chat_id) if k['id'] == kid_id), None)


def add_kid(user_id, chat_id, father, mother, weight, rarity='C', color='normal', co_owner=None):
    """Новий малий або None, якщо в гравця вже MAX_KIDS."""
    row = _db._q(f'''INSERT INTO children (user_id, chat_id, father_user_id, mother_user_id, name, weight,
                                          inherited_trait, born_at, gene_rarity, color_type, co_owner_id)
                     SELECT %s, %s, %s, %s, %s, %s, '', %s, %s, %s, %s
                     WHERE (SELECT COUNT(*) FROM children WHERE user_id = %s AND chat_id = %s) < %s
                     RETURNING {_KID}''',
                 (user_id, chat_id, father, mother, random.choice(NAMES), int(weight), int(time.time()), rarity, color,
                  co_owner, user_id, chat_id, MAX_KIDS), fetch='one')
    return _kid(row)


# ---------------------------------------------------------------- гени й сила

def _pick(table, rng=random):
    keys = list(table)
    return rng.choices(keys, [table[k]['chance'] for k in keys])[0]


def birth_weight(w1, w2, rarity, rng=random):
    """10-30 кг і трохи більше від важких батьків: 26 тонн проти 26 кіло дають різницю кілограмів у 15."""
    return rng.randint(6, 13) + int(1.5 * math.log2(max(2, (w1 + w2) / 2))) + RARITY_KG[rarity]


def make_kid(owner, chat_id, father, mother, co_owner=None):
    """Народжує малого від двох гравців. father, mother: user_id."""
    weights = [int((_get_hryak(uid, chat_id) or {}).get('weight') or 10) for uid in (father, mother)]
    rarity = _pick(GENE_RARITIES)
    return add_kid(owner, chat_id, father, mother, birth_weight(*weights, rarity), rarity, _pick(COLOR_TYPES), co_owner)


def age_days(kid):
    return max(0, int((time.time() - kid['born_at']) / 86400))


def kid_power(kid):
    """Вага, +3% за кожен день віку (до 30 днів), і множник рідкості."""
    return kid['weight'] * (1 + 0.03 * min(30, age_days(kid))) * RARITY_POWER[kid['gene_rarity']]


def squad_level(user_id, chat_id):
    return max(1, min(SQUAD_MAX, int(_db.get_child_stamina(user_id, chat_id)['stamina_level'])))


def raid_value(user_id, chat_id, kids=None):
    """Скільки монет принесе рейд зараз (до випадковості)."""
    kids = kids_of(user_id, chat_id) if kids is None else kids
    base = min(RAID_CAP, sum(10 + kid_power(k) / 4 for k in kids))
    return int(base * (1 + 0.1 * (squad_level(user_id, chat_id) - 1)) * barn.raid_percent(chat_id) / 100)


def raid_food(value):
    """Харчами: вітаміни замість монет, від 1 до 3."""
    return max(1, min(3, value // 50))


# ---------------------------------------------------------------- тексти

def _face(kid):
    return COLOR_TYPES.get(kid['color_type'] or 'normal', {}).get('emoji', '🐷')


def _line(kid):
    return f"{_face(kid)} {safe(kid['name'])}, {kid['weight']} кг {GENE_RARITIES[kid['gene_rarity']]['color']}"


def raid_ready(user_id, chat_id):
    return bool(kids_of(user_id, chat_id)) and not _raid_left(user_id, chat_id)


def _raid_left(user_id, chat_id):
    return farm.cooldown_left(user_id, chat_id, 'kidraid', RAID_COOLDOWN)


def _raid_state(user_id, chat_id):
    init_tables()
    row = _db._q('SELECT ends_at FROM kid_raids WHERE chat_id = %s AND user_id = %s AND NOT done',
                 (chat_id, user_id), fetch='one')
    return int(row[0]) if row else None


def view(user_id, chat_id):
    kids = kids_of(user_id, chat_id)
    if not kids:
        return ("👶 Малих у тебе ще нема.\n\n/trachen: спарувати хряка, раз на 12 годин, як пощастить\n"
                f"/breed у відповідь на чиєсь повідомлення: малий напевно, {BREED_PRICE} монет"), None
    text = f"👶 <b>Твій виводок</b> ({len(kids)}/{MAX_KIDS})\n\n" + "\n".join(_line(k) for k in kids)
    value = raid_value(user_id, chat_id, kids)
    away, left = _raid_state(user_id, chat_id), _raid_left(user_id, chat_id)
    raid = None
    if away:
        text += f"\n\n🗡 Усі в рейді, вернуться через {farm.left_text(away - time.time())}."
    elif left:
        text += f"\n\n😴 Відсипаються після рейду ще {farm.left_text(left)}."
    else:
        text += f"\n\n🗡 Можна в рейд: принесуть десь {value} монет або 🍎 вітаміни ×{raid_food(value)}."
        raid = [("🗡 По монети", f"kid:raid:{user_id}:coins"), ("🍎 По харчі", f"kid:raid:{user_id}:food")]
    cards = [(f"{_face(k)} {i18n.no_translate(str(k['name'])[:20])}", f"kid:card:{user_id}:{k['id']}") for k in kids]
    rows = [cards[i:i + 2] for i in range(0, len(cards), 2)]
    return text, kb(*([raid] if raid else []), *rows)


def card(kid, user_id):
    rarity = GENE_RARITIES[kid['gene_rarity']]
    text = (f"{_face(kid)} <b>{safe(kid['name'])}</b>\n\n⚖️ Вага: {kid['weight']} кг\n🎂 Вік: {age_days(kid)} дн.\n"
            f"{rarity['color']} Рідкість: {rarity['name']}\n🗡 Сила: {round(kid_power(kid))}\n\n"
            f"Росте сам: щодня +3% сили, до місяця.\nПерейменувати: /renamechild {kid['id']} Ім'я")
    return text, kb([(f"💪 Тренувати, {TRAIN_PRICE} монет", f"kid:train:{user_id}:{kid['id']}")],
                    [("🔥 У казан", f"kid:sac:{user_id}:{kid['id']}"), ("◀️ Виводок", f"kid:list:{user_id}")])


# ---------------------------------------------------------------- пологи

_PREG = 'id, user_id, chat_id, father_user_id, father_hryak_name, children_count'


def child_birth(row):
    """Приймає пологи (вагітність уже закрита в базі). Повертає (текст, кнопки) або None, якщо матері нема."""
    _pid, user_id, chat_id, father, father_name, count = (*[int(x) for x in row[:4]], row[4], int(row[5] or 1))
    mother = _get_hryak(user_id, chat_id)
    if not mother:
        return None
    born = [k for k in (make_kid(user_id, chat_id, father, user_id) for _ in range(count)) if k]
    who = farm.mention(user_id, (mother.get('username') or 'Гравець'))
    if not born:
        return f"🐣 {who}, {pig_name(mother)} народжує, а місця нема: у тебе вже {MAX_KIDS} малих. Глянь /children", None
    coins = _db.add_coins(user_id, chat_id, BIRTH_COINS * len(born), apply_skin_bonus=False)
    _add_xp(user_id, chat_id, BIRTH_XP * len(born), apply_skin_bonus=False)
    text = (f"🐣 {who}, у твого хряка {pig_name(mother)} поповнення!\nТато: {safe(father_name)}\n\n"
            + "\n".join(_line(k) for k in born) + f"\n\n💰 +{coins} монет на пелюшки")
    return text, kb([("👶 До виводка", f"kid:list:{user_id}")])


def _due(now, user_id=None, chat_id=None):
    mine = ' AND user_id = %s AND chat_id = %s' if user_id else ''
    args = (now, user_id, chat_id) if user_id else (now,)
    return _db._q(f'''UPDATE pregnancies SET is_pregnant = FALSE, claimed = TRUE
                      WHERE is_pregnant AND due_date <= %s{mine} RETURNING {_PREG}''', args, fetch='all') or []


def _announce_birth(row):
    res = child_birth(row)
    chat_id = int(row[2])
    if res and _db.chat_setting(chat_id, 'autoposts'):
        _bot.send_message(chat_id, res[0], parse_mode="HTML", reply_markup=res[1])
        logger.info(f"🐣 Пологи в чаті {chat_id}: {row[5]}")


def tick():
    """Фонова справа: пологи й повернення з рейдів."""
    now = int(time.time())
    for row in _due(now):
        try:
            farm.in_lang(int(row[1]), _announce_birth, row)
        except Exception as e:
            logger.warning(f"⚠️ Пологи {row[0]}: {str(e)[:150]}")
    for row in _finish_raids(now):
        try:
            farm.in_lang(int(row[1]), _announce_raid, row)
        except Exception as e:
            logger.warning(f"⚠️ Рейд малих {row[0]}_{row[1]}: {str(e)[:150]}")


# ---------------------------------------------------------------- рейди

def start_raid(user, chat_id, kind, topic=None):
    """(вдалося, текст)."""
    kids = kids_of(user.id, chat_id)
    if not kids:
        return False, "👶 Нема кого слати. Малих заводять через /trachen або /breed"
    ends = _raid_state(user.id, chat_id)
    if ends:
        return False, f"🗡 Малі вже в рейді, вернуться через {farm.left_text(ends - time.time())}."
    now = int(time.time())
    ok, left = _db.claim_cooldown(user.id, chat_id, 'kidraid', RAID_COOLDOWN, now)
    if not ok:
        return False, f"😴 Малі відсипаються ще {farm.left_text(left)}."
    value = raid_value(user.id, chat_id, kids)
    reward = raid_food(value) if kind == 'food' else max(1, int(value * random.uniform(0.8, 1.2)))
    n = _db._q('''INSERT INTO kid_raids (chat_id, user_id, name, kind, reward, kids, ends_at, topic)
                  VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                  ON CONFLICT (chat_id, user_id) DO UPDATE SET name = EXCLUDED.name, kind = EXCLUDED.kind,
                      reward = EXCLUDED.reward, kids = EXCLUDED.kids, ends_at = EXCLUDED.ends_at,
                      topic = EXCLUDED.topic, done = FALSE
                  WHERE kid_raids.done''',
               (chat_id, user.id, farm.user_name(user), kind, reward, len(kids), now + RAID_SECONDS, topic), fetch='rowcount')
    if not n:
        _db.release_cooldown(user.id, chat_id, 'kidraid', now)
        return False, "❌ Рейд не склався, спробуй ще раз."
    return True, (f"🗡 Малі пішли в рейд, усього їх {len(kids)}.\n\n"
                  f"Вернуться через {farm.left_text(RAID_SECONDS)}, здобич принесуть самі.")


def _finish_raids(now, user_id=None, chat_id=None):
    init_tables()
    mine = ' AND user_id = %s AND chat_id = %s' if user_id else ''
    args = (now, user_id, chat_id) if user_id else (now,)
    return _db._q(f'''UPDATE kid_raids SET done = TRUE WHERE NOT done AND ends_at <= %s{mine}
                      RETURNING chat_id, user_id, name, kind, reward, kids, topic''', args, fetch='all') or []


def kid_raid_reward(row):
    """Видає здобич і повертає текст."""
    chat_id, user_id, name, kind, reward = int(row[0]), int(row[1]), row[2], row[3], int(row[4])
    if kind == 'food':
        _db.add_to_inventory(user_id, chat_id, 'vitamins', reward)
        loot = f"🍎 вітаміни ×{reward}"
    else:
        loot = f"💰 +{_db.add_coins(user_id, chat_id, reward, apply_skin_bonus=False)} монет"
    return f"🗡 {farm.mention(user_id, name)}, малі вернулися з рейду.\n\n{random.choice(RAID_TALES)}\n\n{loot}"


def _announce_raid(row):
    text = kid_raid_reward(row)
    kw = {'message_thread_id': row[6]} if row[6] else {}
    _bot.send_message(int(row[0]), text, parse_mode="HTML",
                      reply_markup=kb([("👶 До виводка", f"kid:list:{int(row[1])}")]), **kw)


# ---------------------------------------------------------------- тренування, казан, дуель

def child_train(user_id, chat_id, kid):
    """(вдалося, текст). Кулдаун лежить у hryak_genes.last_train: його знімає «Молочко пастора»."""
    now = int(time.time())
    row = _db._q('''INSERT INTO hryak_genes (user_id, chat_id, last_train) VALUES (%s, %s, %s)
                    ON CONFLICT (user_id, chat_id) DO UPDATE SET last_train = EXCLUDED.last_train
                    WHERE COALESCE(hryak_genes.last_train, 0) <= %s RETURNING last_train''',
                 (user_id, chat_id, now, now - TRAIN_COOLDOWN), fetch='one')
    if not row:
        last = _db._q('SELECT last_train FROM hryak_genes WHERE user_id = %s AND chat_id = %s', (user_id, chat_id), fetch='one')
        left = TRAIN_COOLDOWN - (now - int((last and last[0]) or 0))
        return False, f"⏳ Малий ще хекає. Тренувати можна через {farm.left_text(left)}."
    if _db.spend_coins(user_id, chat_id, TRAIN_PRICE) is None:
        _db._q('UPDATE hryak_genes SET last_train = 0 WHERE user_id = %s AND chat_id = %s AND last_train = %s',
               (user_id, chat_id, now))
        return False, f"💸 Не вистачає монет: тренування коштує {TRAIN_PRICE}."
    new = _db._q('UPDATE children SET weight = weight + %s WHERE id = %s RETURNING weight', (TRAIN_KG, kid['id']), fetch='one')
    kid['weight'] = int(new[0]) if new else kid['weight'] + TRAIN_KG
    return True, f"💪 +{TRAIN_KG} кг, тепер {kid['weight']} кг. Наступне тренування через 12 годин."


def child_sacrifice(user_id, chat_id, kid):
    """Текст або None, якщо малого вже нема."""
    if not _db._q('DELETE FROM children WHERE id = %s RETURNING id', (kid['id'],), fetch='one'):
        return None
    coins = _db.add_coins(user_id, chat_id, min(SACRIFICE_COINS_MAX, kid['weight'] * 2), apply_skin_bonus=False)
    xp = min(SACRIFICE_XP_MAX, kid['weight'])
    _add_xp(user_id, chat_id, xp, apply_skin_bonus=False)
    return f"🔥 {safe(kid['name'])} пішов у казан.\n\n💰 +{coins} монет, ⭐ +{xp} XP. Совість на твоєму боці? Навряд."


def _best(user_id, chat_id):
    kids = kids_of(user_id, chat_id)
    return max(kids, key=kid_power) if kids else None


def child_duel(me, my_kid, other, other_kid, chat_id):
    """Б'ються двоє малих. Повертає текст."""
    a, b = (kid_power(k) ** 0.5 * random.uniform(0.75, 1.25) for k in (my_kid, other_kid))
    (win_id, win), lose = ((me, my_kid), other_kid) if a >= b else ((other, other_kid), my_kid)
    _db._q('UPDATE children SET weight = weight + %s WHERE id = %s', (KID_DUEL_KG, win['id']))
    coins = _db.add_coins(win_id, chat_id, KID_DUEL_COINS, apply_skin_bonus=False)
    _add_xp(win_id, chat_id, KID_DUEL_XP, apply_skin_bonus=False)
    return (f"🥊 <b>Малі побились</b>\n\n{_line(my_kid)}\nпроти\n{_line(other_kid)}\n\n"
            f"Переміг {safe(win['name'])}: +{KID_DUEL_KG} кг, а господарю +{coins} монет. "
            f"{safe(lose['name'])} пішов плакати в сіно.")


# ---------------------------------------------------------------- команди

def _int_arg(message, n=1):
    parts = (message.text or '').split()
    try:
        return int(parts[n])
    except (IndexError, ValueError):
        return None


def setup(bot, get_hryak, add_xp):
    global _bot, _get_hryak, _add_xp
    _bot, _get_hryak, _add_xp = bot, get_hryak, add_xp
    farm.JOBS.append(tick)

    def html(message, text, markup=None):
        bot.reply_to(message, text, parse_mode="HTML", reply_markup=markup)

    def full(user_id, chat_id):
        return (f"👶 Місця нема, малих уже {MAX_KIDS}. Когось одружи (/childmarry) або відправ у казан: /children"
                if _db.get_children_count(user_id, chat_id) >= MAX_KIDS else None)

    def pick_kid(message):
        """Малий за ID з команди або найсильніший. Каже гравцю, якщо не знайшов."""
        me, chat_id = message.from_user.id, message.chat.id
        kid_id = _int_arg(message)
        kid = kid_by_id(kid_id, me, chat_id) if kid_id else _best(me, chat_id)
        if not kid:
            bot.reply_to(message, "👶 Такого малого в тебе нема. Весь виводок: /children")
        return kid

    @bot.message_handler(commands=['trachen'])
    def trachen_cmd(message):
        me, chat_id = message.from_user.id, message.chat.id
        hryak = get_hryak(me, chat_id)
        if not hryak:
            bot.reply_to(message, "❌ У тебе ще немає хряка! Введи /grow")
            return
        no_room = full(me, chat_id)
        if no_room:
            bot.reply_to(message, no_room)
            return
        left = TRACHEN_COOLDOWN - (int(time.time()) - (_db.get_last_trachen_time(me, chat_id) or 0))
        if left > 0:
            bot.reply_to(message, f"⏳ Хряк ще курить після минулого разу. Чекати {farm.left_text(left)}.")
            return
        reply = message.reply_to_message
        if reply and reply.from_user and not reply.from_user.is_bot:
            partner_id = reply.from_user.id
            if partner_id == me:
                bot.reply_to(message, "❌ Не можна з самим собою!")
                return
            if not get_hryak(partner_id, chat_id):
                bot.reply_to(message, "❌ У цього користувача немає хряка!")
                return
        else:
            others = [uid for uid, _n in _db.chat_players(chat_id) if uid != me]
            if not others:
                bot.reply_to(message, "❌ У чаті нема з ким: більше ні в кого немає хряка.")
                return
            partner_id = random.choice(others)
        partner = get_hryak(partner_id, chat_id) or {}
        change = random.randint(-15, 25)
        _db.add_trachen_record(me, chat_id, partner_id, partner.get('name') or '', change, 0)
        res = _db.add_hryak_weight(f"{chat_id}_{me}", change)
        real = res[1] - res[0] if res else 0
        text = (f"💕 <b>Трахензебітен відбувся</b>\n\n{pig_name(hryak)} ❤️ {pig_name(partner)}\n"
                f"⚖️ {real:+d} кг, тепер {res[1] if res else hryak['weight']} кг")
        if random.random() < PREGNANCY_CHANCE:
            mother, father = random.sample([(me, hryak), (partner_id, partner)], 2)
            _db.create_pregnancy(mother[0], chat_id, father[0], father[1].get('name') or 'Хряк',
                                 mother[1].get('name') or 'Хряк', random.randint(1, 3))
            text += f"\n\n🤰 {pig_name(mother[1])} при надії! Пологи за 10 хвилин, я покличу."
        html(message, text + "\n\nНаступний раз через 12 годин.")

    @bot.message_handler(commands=['breed'])
    def breed_cmd(message):
        me, chat_id = message.from_user.id, message.chat.id
        if not get_hryak(me, chat_id):
            bot.reply_to(message, "❌ У тебе ще немає хряка! Введи /grow")
            return
        reply = message.reply_to_message
        if not reply or not reply.from_user:
            bot.reply_to(message, "🧬 Пиши /breed у відповідь на повідомлення того, чий хряк тобі до вподоби.\n\n"
                                  f"Малий народиться одразу і напевно. Ціна {BREED_PRICE} монет, раз на 24 години.")
            return
        partner_id = reply.from_user.id
        if partner_id == me:
            bot.reply_to(message, "❌ Не можна схрещувати з самим собою!")
            return
        partner = get_hryak(partner_id, chat_id)
        if not partner:
            bot.reply_to(message, "❌ У цього користувача немає хряка!")
            return
        no_room = full(me, chat_id)
        if no_room:
            bot.reply_to(message, no_room)
            return
        left = BREED_COOLDOWN - (int(time.time()) - (_db.get_last_trachen_time(me, chat_id) or 0))
        if left > 0:
            bot.reply_to(message, f"⏳ Хряк ще не відійшов. Схрещувати можна через {farm.left_text(left)}.")
            return
        if _db.spend_coins(me, chat_id, BREED_PRICE) is None:
            bot.reply_to(message, f"💸 Не вистачає монет: треба {BREED_PRICE}.")
            return
        kid = make_kid(me, chat_id, me, partner_id)
        if not kid:
            _db.add_coins(me, chat_id, BREED_PRICE, apply_skin_bonus=False)
            bot.reply_to(message, "❌ Не вийшло схрестити, монети повернув. Спробуй ще раз.")
            return
        _db.add_trachen_record(me, chat_id, partner_id, partner.get('name') or '', 0, 0)
        html(message, f"🐣 Є новий малий!\n\n{_line(kid)}\nРідкість: {GENE_RARITIES[kid['gene_rarity']]['name']}\n\n"
                      f"💰 -{BREED_PRICE} монет", kb([("👶 До виводка", f"kid:list:{me}")]))

    @bot.message_handler(commands=['children'])
    def children_cmd(message):
        text, markup = view(message.from_user.id, message.chat.id)
        html(message, text, markup)

    @bot.message_handler(commands=['childinfo'])
    def childinfo_cmd(message):
        kid = pick_kid(message)
        if kid:
            html(message, *card(kid, message.from_user.id))

    @bot.message_handler(commands=['childtrain'])
    def childtrain_cmd(message):
        kid = pick_kid(message)
        if kid:
            _ok, text = child_train(message.from_user.id, message.chat.id, kid)
            html(message, f"{safe(kid['name'])}. {text}")

    @bot.message_handler(commands=['childraid'])
    def childraid_cmd(message):
        kind = 'food' if any(w in (message.text or '').lower() for w in ('items', 'food', 'харч', 'еда')) else 'coins'
        topic = message.message_thread_id if getattr(message, 'is_topic_message', None) else None
        _ok, text = start_raid(message.from_user, message.chat.id, kind, topic)
        bot.reply_to(message, text)

    @bot.message_handler(commands=['childclaim'])
    def childclaim_cmd(message):
        me, chat_id = message.from_user.id, message.chat.id
        rows = _finish_raids(int(time.time()), me, chat_id)
        if rows:
            html(message, kid_raid_reward(rows[0]))
            return
        ends = _raid_state(me, chat_id)
        if ends:
            bot.reply_to(message, f"🗡 Малі ще в рейді, вернуться через {farm.left_text(ends - time.time())}. Здобич принесуть самі.")
        else:
            bot.reply_to(message, "🗡 Забирати нічого не треба: здобич тепер приходить сама. Послати малих: /children")

    @bot.message_handler(commands=['childbonus'])
    def childbonus_cmd(message):
        me, chat_id = message.from_user.id, message.chat.id
        kids = kids_of(me, chat_id)
        if not kids:
            html(message, *view(me, chat_id))
            return
        lvl = squad_level(me, chat_id)
        text = (f"🗡 <b>Сила виводка</b>\n\nМалих: {len(kids)}, разом сила {round(sum(map(kid_power, kids)))}\n"
                f"Рейд зараз приносить десь {raid_value(me, chat_id, kids)} монет\n"
                f"Вишкіл: рівень {lvl}/{SQUAD_MAX}, +{(lvl - 1) * 10}% здобичі\n\n"
                "Сила росте від ваги, віку й рідкості. Вишкіл піднімає /childstamina_upgrade")
        html(message, text)

    @bot.message_handler(commands=['childstamina_upgrade'])
    def squad_cmd(message):
        me, chat_id = message.from_user.id, message.chat.id
        lvl = squad_level(me, chat_id)
        if lvl >= SQUAD_MAX:
            bot.reply_to(message, "🎖 Вишкіл уже на максимумі. Далі тільки спецназ.")
            return
        price = SQUAD_PRICE * lvl
        if _db.spend_coins(me, chat_id, price) is None:
            bot.reply_to(message, f"💸 Не вистачає монет: вишкіл до рівня {lvl + 1} коштує {price}.")
            return
        ok = _db._q('''UPDATE child_stamina SET stamina_level = %s WHERE user_id = %s AND chat_id = %s
                       AND stamina_level = %s RETURNING stamina_level''', (lvl + 1, me, chat_id, lvl), fetch='one')
        if not ok:
            _db.add_coins(me, chat_id, price, apply_skin_bonus=False)
            bot.reply_to(message, "❌ Не вийшло, монети повернув. Спробуй ще раз.")
            return
        bot.reply_to(message, f"🎖 Вишкіл малих: рівень {lvl + 1}, +{lvl * 10}% здобичі з рейдів.\n💰 -{price} монет")

    @bot.message_handler(commands=['childduel'])
    def childduel_cmd(message):
        me, chat_id = message.from_user.id, message.chat.id
        reply = message.reply_to_message
        if not reply or not reply.from_user or reply.from_user.id == me:
            bot.reply_to(message, "🥊 Пиши /childduel у відповідь тому, чий малий давно напрошується. "
                                  "Битися підуть найсильніші з обох виводків.")
            return
        kid = pick_kid(message)
        if not kid:
            return
        theirs = _best(reply.from_user.id, chat_id)
        if not theirs:
            bot.reply_to(message, "👶 У суперника ще нема малих.")
            return
        now = int(time.time())
        ok, left = _db.claim_cooldown(me, chat_id, 'kidduel', KID_DUEL_COOLDOWN, now)
        if not ok:
            bot.reply_to(message, f"⏳ Малі ще в синцях. Наступна бійка через {farm.left_text(left)}.")
            return
        html(message, child_duel(me, kid, reply.from_user.id, theirs, chat_id))

    @bot.message_handler(commands=['childmarry'])
    def childmarry_cmd(message):
        me, chat_id = message.from_user.id, message.chat.id
        first, second = (kid_by_id(_int_arg(message, n) or 0, me, chat_id) for n in (1, 2))
        if not first or not second or first['id'] == second['id']:
            ids = ", ".join(f"{safe(k['name'])} {k['id']}" for k in kids_of(me, chat_id)) or "нікого нема"
            html(message, f"💒 Напиши два номери з виводка: /childmarry 1 2\nВесілля коштує {MARRY_PRICE} монет.\n\nТвої малі: {ids}")
            return
        no_room = full(me, chat_id)
        if no_room:
            bot.reply_to(message, no_room)
            return
        if _db.spend_coins(me, chat_id, MARRY_PRICE) is None:
            bot.reply_to(message, f"💸 Не вистачає монет: треба {MARRY_PRICE}.")
            return
        best = max(first['gene_rarity'], second['gene_rarity'], key=RARITY_ORDER.index)
        rarity = max(best if random.random() < 0.5 else 'C', _pick(GENE_RARITIES), key=RARITY_ORDER.index)
        kid = add_kid(me, chat_id, me, me, birth_weight(first['weight'], second['weight'], rarity), rarity,
                      random.choice([first['color_type'], second['color_type']]) or 'normal')
        if not kid:
            _db.add_coins(me, chat_id, MARRY_PRICE, apply_skin_bonus=False)
            bot.reply_to(message, "❌ Весілля зірвалось, монети повернув.")
            return
        html(message, f"💒 {safe(first['name'])} ❤️ {safe(second['name'])}: побрались. За годину вже й онук:\n\n{_line(kid)}\n\n"
                      f"💰 -{MARRY_PRICE} монет", kb([("👶 До виводка", f"kid:list:{me}")]))

    @bot.message_handler(commands=['renamechild'])
    def renamechild_cmd(message):
        parts = (message.text or '').split(maxsplit=2)
        kid = kid_by_id(_int_arg(message) or 0, message.from_user.id, message.chat.id)
        if len(parts) < 3 or not kid:
            bot.reply_to(message, "✏️ Напиши номер і нове ім'я: /renamechild 1 Борис\nНомер видно в картці малого: /children")
            return
        name = parts[2].strip()[:32]
        _db._q('UPDATE children SET name = %s WHERE id = %s', (name, kid['id']))
        html(message, f"✏️ Тепер це {safe(name)}.")

    @bot.message_handler(commands=['childtop'])
    def childtop_cmd(message):
        rows = _db._q(f'SELECT {_KID} FROM children WHERE chat_id = %s ORDER BY weight DESC, id LIMIT 10',
                      (message.chat.id,), fetch='all') or []
        if not rows:
            bot.reply_to(message, "👶 У чаті ще нема малих. Стань першим: /breed у відповідь комусь")
            return
        names = dict(_db.chat_players(message.chat.id))
        lines = [f"{i}. {_line(k)}, господар {safe(names.get(k['user_id'], '?'))}" for i, k in enumerate(map(_kid, rows), 1)]
        html(message, "🏆 <b>Найважчі малі чату</b>\n\n" + "\n".join(lines))

    @bot.message_handler(commands=['sacrificechild'])
    def sacrifice_cmd(message):
        kid = kid_by_id(_int_arg(message) or 0, message.from_user.id, message.chat.id)
        if not kid:
            bot.reply_to(message, "🔥 Напиши номер малого: /sacrificechild 1\nНомер видно в його картці: /children")
            return
        html(message, child_sacrifice(message.from_user.id, message.chat.id, kid) or "🔥 Цього малого вже нема.")

    @bot.message_handler(commands=['pregnancies'])
    def pregnancies_cmd(message):
        rows = _db.get_all_pregnancies(message.chat.id)
        if not rows:
            bot.reply_to(message, "🤰 У чаті зараз ніхто не вагітний. Виправити це може /trachen")
            return
        now = int(time.time())
        lines = [f"🐷 {safe(p['mother_hryak_name'])}, тато {safe(p['father_hryak_name'])}: "
                 + (f"пологи через {farm.left_text(p['due_date'] - now)}" if p['due_date'] > now else "ось-ось") for p in rows]
        html(message, "🤰 <b>Хто при надії</b>\n\n" + "\n".join(lines) + "\n\nНародять, і я напишу сюди.")

    @bot.message_handler(commands=['claimchildren'])
    def claim_cmd(message):
        me, chat_id = message.from_user.id, message.chat.id
        rows = _due(int(time.time()), me, chat_id)
        if rows:
            for row in rows:
                res = child_birth(row)
                if res:
                    html(message, *res)
            return
        p = _db.get_pregnancy(me, chat_id)
        if p:
            bot.reply_to(message, f"⏳ Ще рано, пологи через {farm.left_text(p['due_date'] - time.time())}. Я сам покличу.")
        else:
            bot.reply_to(message, "👶 Забирати нікого не треба: малі народжуються самі, а я пишу в чат. Виводок: /children")

    @bot.callback_query_handler(func=lambda call: (call.data or '').startswith('kid:'))
    def kid_button(call):
        parts, me, chat_id = call.data.split(':'), call.from_user.id, call.message.chat.id
        act, owner = parts[1], int(parts[2])
        if owner != me:
            bot.answer_callback_query(call.id, "🐽 Чужих малих не чіпай. Свої в /children", show_alert=True)
            return

        def show(text, markup):
            bot.edit_message_text(text, chat_id, call.message.message_id, parse_mode="HTML", reply_markup=markup)

        if act == 'raid':
            topic = call.message.message_thread_id if getattr(call.message, 'is_topic_message', None) else None
            ok, text = start_raid(call.from_user, chat_id, 'food' if parts[3] == 'food' else 'coins', topic)
            bot.answer_callback_query(call.id, None if ok else text, show_alert=not ok)
            if ok:
                show(*view(me, chat_id))
            return
        if act == 'list':
            bot.answer_callback_query(call.id)
            show(*view(me, chat_id))
            return
        kid = kid_by_id(int(parts[3]), me, chat_id)
        if not kid:
            bot.answer_callback_query(call.id, "👶 Цього малого вже нема.", show_alert=True)
            show(*view(me, chat_id))
            return
        if act == 'card':
            bot.answer_callback_query(call.id)
            show(*card(kid, me))
        elif act == 'train':
            ok, text = child_train(me, chat_id, kid)
            bot.answer_callback_query(call.id, text, show_alert=True)
            if ok:
                show(*card(kid, me))
        elif act == 'sac':
            bot.answer_callback_query(call.id)
            coins = min(SACRIFICE_COINS_MAX, kid['weight'] * 2)
            show(f"🔥 {safe(kid['name'])} дивиться на казан і нічого не підозрює.\n\nДадуть {coins} монет. Назад дороги нема.",
                 kb([("🔥 У казан", f"kid:sacyes:{me}:{kid['id']}"), ("🐷 Хай живе", f"kid:card:{me}:{kid['id']}")]))
        elif act == 'sacyes':
            text = child_sacrifice(me, chat_id, kid)
            bot.answer_callback_query(call.id)
            if text:
                show(text, kb([("👶 До виводка", f"kid:list:{me}")]))
