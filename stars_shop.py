"""
⭐ Донат за Telegram Stars: монети, предмети, скіни й значки.

Як це працює:
- Гравець обирає товар у /stars (або в розділі «⭐ Донат» веб-застосунку).
- Бот створює замовлення в star_orders і надсилає рахунок у зірках
  (currency = XTR, provider_token порожній) або дає посилання на рахунок
  (createInvoiceLink) для веб-застосунку.
- pre_checkout_query: перевіряємо, що замовлення ще чекає оплати, що платить той самий
  гравець, сума збігається і скін/значок ще не куплений.
- successful_payment: позначаємо замовлення оплаченим (один раз на telegram_payment_charge_id)
  і лише тоді видаємо товар. Повторне повідомлення про ту саму оплату нічого не дає.
- Адмін бота може повернути зірки (/starrefund), тоді товар забирається.

Монети, предмети й скіни видаються в той чат, з якого купили (як і решта гри).
Значки — для гравця в усіх чатах.
"""
import html
import logging
import threading
import time

from telebot import types, apihelper

import db as _db
import i18n
import item_info

logger = logging.getLogger(__name__)

CURRENCY = 'XTR'
STARS_RARITY = 'stars'      # скіни лише за зірки: за монети не продаються
PAYLOAD_PREFIX = 'stars:'
TIP_MIN, TIP_MAX = 1, 10000

# Скіни лише за зірки: name, display_name, description, bonus_type, bonus_value, icon
STAR_SKINS = (
    ('star_hog', '⭐ Зоряний хряк', 'Лише за зірки Telegram', 'all_bonus', 15, '⭐'),
    ('phoenix_hog', '🔥 Фенікс', 'Лише за зірки Telegram', 'xp_bonus', 25, '🔥'),
    ('diamond_hog', '💎 Діамантовий хряк', 'Лише за зірки Telegram', 'coin_bonus', 25, '💎'),
    ('cosmo_hog', '🚀 Космохряк', 'Лише за зірки Telegram', 'all_bonus', 25, '🚀'),
)

# Значки біля імені (для гравця в усіх чатах). 💖 дається за будь-яку покупку.
BADGES = {
    'supporter': {'icon': '💖', 'name': 'Підтримав трешбот', 'rank': 1},
    'star': {'icon': '🌟', 'name': 'Зірка трешбота', 'rank': 2},
    'patron': {'icon': '💎', 'name': 'Меценат', 'rank': 3},
    'legend': {'icon': '👑', 'name': 'Легенда трешбота', 'rank': 4},
}

CATEGORIES = (
    ('coins', '💰 Монети'),
    ('items', '🎒 Предмети'),
    ('skins', '🎨 Скіни'),
    ('badges', '🏅 Значки'),
    ('tips', '💖 Підтримати'),
)

# id -> товар. title до 32 символів (вимога Telegram для рахунку).
PRODUCTS = {}


def _add(pid, cat, stars, title, desc, **give):
    PRODUCTS[pid] = dict(id=pid, cat=cat, stars=stars, title=title, desc=desc, **give)


# Пачки монет ростуть з рівнем гравця в чаті: новачку й досвідченому однаково відчутно.
# coins — скільки дає пачка на 1 рівні, далі +COIN_LEVEL_STEP за кожен рівень.
COIN_LEVEL_STEP = 0.05
_add('coins_1k', 'coins', 25, '💰 Мала пачка монет', 'Монети в цей чат, більше з кожним рівнем', coins=1000)
_add('coins_5k', 'coins', 100, '💰 Пачка монет', 'Монети в цей чат, більше з кожним рівнем (+25% вигоди)', coins=5000)
_add('coins_15k', 'coins', 250, '💰 Велика пачка монет', 'Монети в цей чат, більше з кожним рівнем (+50% вигоди)', coins=15000)
_add('pack_energy', 'items', 15, '⚡ Енергетик ×10', '10 енергетиків: кожен знімає кулдаун /feed',
     items=(('energy', 10),))
_add('pack_vitamins', 'items', 15, '🍎 Вітаміни ×10', '10 вітамінів: кожен дає +5 кг',
     items=(('vitamins', 10),))
_add('pack_shield', 'items', 20, '🛡️ Щит ×5', '5 щитів для дуелей', items=(('shield', 5),))
_add('pack_hog', 'items', 50, '🎁 Набір хряка',
     'Енергетик ×10, вітаміни ×10, щит ×3, підкова ×3, тренажер ×3',
     items=(('energy', 10), ('vitamins', 10), ('shield', 3), ('lucky_charm', 3), ('trainer', 3)))
for _name, _disp, _d, _bt, _bv, _icon in STAR_SKINS:
    _add('skin_' + _name, 'skins', {'star_hog': 75, 'phoenix_hog': 100, 'diamond_hog': 150, 'cosmo_hog': 250}[_name],
         _disp, 'Скін лише за зірки', skin=_name)
_add('badge_star', 'badges', 50, '🌟 Значок «Зірка трешбота»', 'Значок біля імені в усіх чатах', badge='star')
_add('badge_patron', 'badges', 250, '💎 Значок «Меценат»', 'Значок біля імені в усіх чатах', badge='patron')
_add('badge_legend', 'badges', 1000, '👑 Значок «Легенда»', 'Значок біля імені в усіх чатах', badge='legend')
_add('tip_10', 'tips', 10, '💖 Підтримка 10 ⭐', 'Просто подякувати трешботу')
_add('tip_50', 'tips', 50, '💖 Підтримка 50 ⭐', 'Просто подякувати трешботу')
_add('tip_100', 'tips', 100, '💖 Підтримка 100 ⭐', 'Просто подякувати трешботу')
# Підтримка на будь-яку суму: /donate 77
_add('tip', 'tips', 0, '💖 Підтримка трешбота', 'Просто подякувати трешботу')

SHOP_TEXT = ("⭐ <b>ДОНАТ ЗА ЗІРКИ TELEGRAM</b>\n\n"
             "Підтримай трешбот і отримай монети, предмети, скіни лише за зірки або значок біля імені.\n"
             "За будь-яку покупку дається значок 💖.\n\n"
             "Монети, предмети й скіни приходять у цей чат. Значки діють в усіх чатах.\n"
             "Підтримка з оплатою: /paysupport")

PAYSUPPORT_TEXT = ("🛟 <b>ПІДТРИМКА ОПЛАТ</b>\n\n"
                   "Оплата йде зірками Telegram, товар приходить одразу після оплати.\n"
                   "Якщо товар не прийшов або щось пішло не так, напиши адміну бота і додай номер замовлення з /mystars.\n"
                   "Повернення зірок можливе, поки товар не використано; тоді товар забирається.\n\n"
                   "Купуючи, ти погоджуєшся, що це добровільна підтримка гри, а товари діють лише в трешботі.")

_bot = None
_admin_id = 0
_badge_cache = {}
_BADGE_TTL = 60
_tables_ready = False
_tables_lock = threading.Lock()


# ---------------------------------------------------------------- база даних
def ensure_tables():
    """Таблиці замовлень і значків + скіни лише за зірки."""
    global _tables_ready
    with _tables_lock:
        if _tables_ready:
            return True
        conn = _db.get_connection()
        if not conn:
            return False
        cur = conn.cursor()
        try:
            cur.execute('''
                CREATE TABLE IF NOT EXISTS star_orders (
                    id BIGSERIAL PRIMARY KEY,
                    user_id BIGINT NOT NULL,
                    chat_id BIGINT NOT NULL,
                    product_id TEXT NOT NULL,
                    stars INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    charge_id TEXT UNIQUE,
                    delivered BOOLEAN NOT NULL DEFAULT FALSE,
                    source TEXT,
                    created_at BIGINT,
                    paid_at BIGINT,
                    refunded_at BIGINT
                )
            ''')
            cur.execute('CREATE INDEX IF NOT EXISTS star_orders_user ON star_orders (user_id, status)')
            cur.execute('ALTER TABLE star_orders ADD COLUMN IF NOT EXISTS coins INTEGER')
            cur.execute('''
                CREATE TABLE IF NOT EXISTS user_badges (
                    user_id BIGINT, badge_id TEXT, obtained_at BIGINT,
                    PRIMARY KEY (user_id, badge_id)
                )
            ''')
            cur.execute('''
                CREATE TABLE IF NOT EXISTS user_badge_shown (
                    user_id BIGINT PRIMARY KEY, badge_id TEXT
                )
            ''')
            for name, disp, desc, bt, bv, icon in STAR_SKINS:
                cur.execute('''
                    INSERT INTO skins (name, display_name, description, price, rarity, bonus_type, bonus_value, icon)
                    VALUES (%s, %s, %s, 0, %s, %s, %s, %s)
                    ON CONFLICT (name) DO NOTHING
                ''', (name, disp, desc, STARS_RARITY, bt, bv, icon))
            conn.commit()
            _tables_ready = True
            logger.info("✅ Таблиці донату за зірки готові")
            return True
        except Exception as e:
            conn.rollback()
            logger.error(f"❌ stars ensure_tables: {e}")
            return False
        finally:
            cur.close()
            conn.close()


def _q(sql, args=(), fetch=None):
    ensure_tables()
    return _db._q(sql, args, fetch)


def get_order(order_id):
    row = _q('SELECT id, user_id, chat_id, product_id, stars, status, charge_id, delivered, created_at, paid_at, coins '
             'FROM star_orders WHERE id = %s', (int(order_id),), 'one')
    if not row:
        return None
    keys = ('id', 'user_id', 'chat_id', 'product_id', 'stars', 'status', 'charge_id', 'delivered', 'created_at', 'paid_at',
            'coins')
    return dict(zip(keys, row))


def user_badges(user_id):
    rows = _q('SELECT badge_id FROM user_badges WHERE user_id = %s', (int(user_id),), 'all') or []
    return [r[0] for r in rows if r[0] in BADGES]


def give_badge(user_id, badge_id):
    _q('INSERT INTO user_badges (user_id, badge_id, obtained_at) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING',
       (int(user_id), badge_id, int(time.time())))
    _badge_cache.pop(int(user_id), None)


def set_shown_badge(user_id, badge_id):
    """badge_id = None/'' — не показувати значок."""
    _q('''INSERT INTO user_badge_shown (user_id, badge_id) VALUES (%s, %s)
          ON CONFLICT (user_id) DO UPDATE SET badge_id = EXCLUDED.badge_id''',
       (int(user_id), badge_id or 'off'))
    _badge_cache.pop(int(user_id), None)


def shown_badge_id(user_id):
    """Обраний значок або найвищий з наявних; None, якщо значка немає чи вимкнено."""
    owned = user_badges(user_id)
    row = _q('SELECT badge_id FROM user_badge_shown WHERE user_id = %s', (int(user_id),), 'one')
    choice = row[0] if row else None
    if choice == 'off':
        return None
    if choice in owned:
        return choice
    if not owned:
        return None
    return max(owned, key=lambda b: BADGES[b]['rank'])


def badge_icon(user_id):
    """Емодзі значка гравця ('' якщо немає). Кеш на хвилину, щоб топи не робили сотні запитів."""
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return ''
    hit = _badge_cache.get(uid)
    now = time.time()
    if hit and now - hit[1] < _BADGE_TTL:
        return hit[0]
    try:
        bid = shown_badge_id(uid)
        icon = BADGES[bid]['icon'] if bid else ''
    except Exception as e:
        logger.warning(f"⚠️ badge_icon {uid}: {e}")
        icon = ''
    _badge_cache[uid] = (icon, now)
    return icon


def total_stars(user_id):
    row = _q("SELECT COALESCE(SUM(stars), 0) FROM star_orders WHERE user_id = %s AND status = 'paid'",
             (int(user_id),), 'one')
    return int(row[0]) if row else 0


def user_orders(user_id, limit=10):
    rows = _q('''SELECT id, product_id, stars, status, paid_at, chat_id, coins FROM star_orders
                 WHERE user_id = %s AND status IN ('paid', 'refunded') ORDER BY id DESC LIMIT %s''',
              (int(user_id), int(limit)), 'all') or []
    return [dict(id=r[0], product_id=r[1], stars=r[2], status=r[3], paid_at=r[4], chat_id=r[5], coins=r[6]) for r in rows]


# ---------------------------------------------------------------- товари
def _fmt_num(n):
    return f"{int(n):,}".replace(',', ' ')


def player_level(user_id, chat_id):
    cur = _db.get_user_currency(user_id, chat_id) or {}
    try:
        return max(1, int(cur.get('level') or 1))
    except (TypeError, ValueError):
        return 1


def coins_for(product, level):
    """Скільки монет дає пачка гравцю цього рівня (кругло, до 50)."""
    raw = product['coins'] * (1 + COIN_LEVEL_STEP * (max(1, int(level)) - 1))
    return int(round(raw / 50.0) * 50)


def coins_title(amount):
    return f"💰 {_fmt_num(amount)} монет"


def product_title(pid, stars=None, coins=None):
    p = PRODUCTS.get(pid)
    if not p:
        return pid
    if pid == 'tip' and stars:
        return f"💖 Підтримка {stars} ⭐"
    if p.get('coins') and coins:
        return coins_title(coins)
    return p['title']


def owned(product, user_id, chat_id):
    """Скін або значок уже є — купувати вдруге не можна."""
    if product.get('skin'):
        skin = _db.get_skin_by_name(product['skin'])
        return bool(skin and _db.has_skin(user_id, chat_id, skin['id']))
    if product.get('badge'):
        return product['badge'] in user_badges(user_id)
    return False


def product_effects(product, level=1):
    """Рядки «що дає» для веб-застосунку та меню (пачки монет — для рівня гравця)."""
    if product.get('coins'):
        amount = coins_for(product, level)
        lines = [f"💰 +{_fmt_num(amount)} монет"]
        lines.append(f"📈 Твій рівень: {level}")
        lines.append("+5% монет за кожен рівень")
        return lines
    if product.get('items'):
        names = {i['item_id']: i['name'] for i in _db.get_shop_items()}
        return [f"{names.get(item, item)} ×{qty}" for item, qty in product['items']]
    if product.get('skin'):
        skin = _db.get_skin_by_name(product['skin'])
        return item_info.skin_effect_lines(skin) if skin else []
    if product.get('badge'):
        b = BADGES[product['badge']]
        return [f"{b['icon']} {b['name']} біля імені"]
    return ['💖 Значок «Підтримав трешбот»']


def create_order(user_id, chat_id, pid, source='bot', stars=None):
    """Нове замовлення. Повертає (order_id, None) або (None, текст помилки)."""
    p = PRODUCTS.get(pid)
    if not p:
        return None, "❌ Такого товару немає"
    if pid == 'tip':
        try:
            stars = int(stars)
        except (TypeError, ValueError):
            return None, f"❌ Вкажи суму: {TIP_MIN}–{TIP_MAX} ⭐"
        if not TIP_MIN <= stars <= TIP_MAX:
            return None, f"❌ Вкажи суму: {TIP_MIN}–{TIP_MAX} ⭐"
    else:
        stars = p['stars']
    if owned(p, user_id, chat_id):
        return None, "✅ У тебе вже є цей товар"
    # Сума монет фіксується в замовленні: що побачив у рахунку, те й отримаєш
    coins = coins_for(p, player_level(user_id, chat_id)) if p.get('coins') else None
    row = _q('''INSERT INTO star_orders (user_id, chat_id, product_id, stars, source, created_at, coins)
                VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id''',
             (int(user_id), int(chat_id), pid, stars, source, int(time.time()), coins), 'one')
    if not row:
        return None, "❌ Не вдалося створити замовлення, спробуй ще раз"
    return int(row[0]), None


def _invoice_texts(order, lang):
    title = product_title(order['product_id'], order['stars'], order.get('coins'))
    desc = PRODUCTS[order['product_id']]['desc'] + ". Замовлення №" + str(order['id'])
    title = i18n.translate(title, lang)[:32]
    desc = i18n.translate(desc, lang)[:255]
    return title, desc


def send_invoice(send_chat_id, user_id, order_id):
    order = get_order(order_id)
    lang = i18n.get_lang(user_id)
    title, desc = _invoice_texts(order, lang)
    prices = [types.LabeledPrice(label=title, amount=order['stars'])]
    return _bot.send_invoice(send_chat_id, title, desc, PAYLOAD_PREFIX + str(order_id), '', CURRENCY, prices)


def invoice_link(user_id, order_id):
    order = get_order(order_id)
    lang = i18n.get_lang(user_id)
    title, desc = _invoice_texts(order, lang)
    prices = [types.LabeledPrice(label=title, amount=order['stars'])]
    return _bot.create_invoice_link(title, desc, PAYLOAD_PREFIX + str(order_id), '', CURRENCY, prices)


def _order_id_from_payload(payload):
    if not payload or not str(payload).startswith(PAYLOAD_PREFIX):
        return None
    try:
        return int(str(payload)[len(PAYLOAD_PREFIX):])
    except ValueError:
        return None


def check_order(payload, user_id, currency, amount):
    """Перевірка перед оплатою. Повертає (True, None) або (False, причина для гравця)."""
    oid = _order_id_from_payload(payload)
    order = get_order(oid) if oid else None
    if not order:
        return False, "Замовлення не знайдено. Відкрий /stars і спробуй ще раз."
    if order['status'] != 'pending':
        return False, "Це замовлення вже оплачене. Відкрий /stars, щоб купити ще."
    if int(order['user_id']) != int(user_id):
        return False, "Цей рахунок для іншого гравця. Відкрий /stars сам."
    if currency != CURRENCY or int(amount) != int(order['stars']):
        return False, "Сума не збігається. Відкрий /stars і спробуй ще раз."
    p = PRODUCTS.get(order['product_id'])
    if not p:
        return False, "Цього товару більше немає."
    if owned(p, order['user_id'], order['chat_id']):
        return False, "У тебе вже є цей товар."
    return True, None


def claim_payment(payload, user_id, stars, charge_id):
    """Позначає оплату один раз. Повертає (order, is_new).
    order = None, якщо замовлення не знайдено (тоді оплату записано окремо)."""
    oid = _order_id_from_payload(payload)
    now = int(time.time())
    row = None
    if oid:
        row = _q('''UPDATE star_orders SET status = 'paid', charge_id = %s, paid_at = %s
                    WHERE id = %s AND status = 'pending' AND user_id = %s RETURNING id''',
                 (charge_id, now, oid, int(user_id)), 'one')
    if row:
        return get_order(row[0]), True
    dup = _q('SELECT id FROM star_orders WHERE charge_id = %s', (charge_id,), 'one')
    if dup:
        return get_order(dup[0]), False
    # Оплата без свого замовлення: записуємо, щоб адмін міг повернути зірки
    _q('''INSERT INTO star_orders (user_id, chat_id, product_id, stars, status, charge_id, delivered, source, created_at, paid_at)
          VALUES (%s, %s, %s, %s, 'paid', %s, TRUE, 'orphan', %s, %s) ON CONFLICT (charge_id) DO NOTHING''',
       (int(user_id), 0, 'unknown', int(stars), charge_id, now, now))
    return None, True


def deliver(order):
    """Видає товар замовлення. Повертає список рядків «що отримано»."""
    p = PRODUCTS[order['product_id']]
    uid, cid = int(order['user_id']), int(order['chat_id'])
    got = []
    if p.get('coins'):
        amount = int(order.get('coins') or p['coins'])
        _db.add_coins(uid, cid, amount, apply_skin_bonus=False)
        got.append(f"💰 +{_fmt_num(amount)} монет")
    if p.get('items'):
        names = {i['item_id']: i['name'] for i in _db.get_shop_items()}
        for item, qty in p['items']:
            _db.add_to_inventory(uid, cid, item, qty)
            got.append(f"{names.get(item, item)} ×{qty}")
    if p.get('skin'):
        skin = _db.get_skin_by_name(p['skin'])
        if not skin or not _db.buy_skin(uid, cid, skin['id']):
            raise RuntimeError(f"скін {p['skin']} не видано")
        got.append(f"{skin['icon']} Скін {skin['display_name']} (одягнути: /equipskin {skin['name']})")
    if p.get('badge'):
        give_badge(uid, p['badge'])
        b = BADGES[p['badge']]
        got.append(f"{b['icon']} Значок «{b['name']}»")
    if 'supporter' not in user_badges(uid):
        give_badge(uid, 'supporter')
        got.append("💖 Значок «Підтримав трешбот»")
    _q('UPDATE star_orders SET delivered = TRUE WHERE id = %s', (order['id'],))
    return got


def revoke(order):
    """Забирає товар після повернення зірок (наскільки можливо)."""
    p = PRODUCTS.get(order['product_id'])
    if not p:
        return
    uid, cid = int(order['user_id']), int(order['chat_id'])
    if p.get('coins'):
        _q('UPDATE user_currencies SET coins = GREATEST(0, coins - %s) WHERE user_id = %s AND chat_id = %s',
           (int(order.get('coins') or p['coins']), uid, cid))
    for item, qty in p.get('items') or ():
        row = _q('SELECT quantity FROM user_inventory WHERE user_id = %s AND chat_id = %s AND item_id = %s',
                 (uid, cid, item), 'one')
        have = int(row[0]) if row else 0
        if have:
            _db.remove_from_inventory(uid, cid, item, min(have, qty))
    if p.get('skin'):
        skin = _db.get_skin_by_name(p['skin'])
        if skin:
            _q('DELETE FROM user_skins WHERE user_id = %s AND chat_id = %s AND skin_id = %s', (uid, cid, skin['id']))
    if p.get('badge'):
        _q('DELETE FROM user_badges WHERE user_id = %s AND badge_id = %s', (uid, p['badge']))
        _badge_cache.pop(uid, None)


def refund(order_id):
    """Повертає зірки (Bot API refundStarPayment) і забирає товар. Повертає текст для адміна."""
    order = get_order(order_id)
    if not order:
        return "❌ Замовлення не знайдено"
    if order['status'] != 'paid' or not order['charge_id']:
        return f"❌ Замовлення №{order_id} не оплачене або вже повернене"
    try:
        apihelper._make_request(_bot.token, 'refundStarPayment', params={
            'user_id': int(order['user_id']), 'telegram_payment_charge_id': order['charge_id']}, method='post')
    except Exception as e:
        return f"❌ Telegram не повернув зірки: {html.escape(str(e))[:200]}"
    _q("UPDATE star_orders SET status = 'refunded', refunded_at = %s WHERE id = %s", (int(time.time()), order['id']))
    if order['delivered']:
        revoke(order)
    try:
        _bot.send_message(int(order['user_id']),
                          f"↩️ Тобі повернули {order['stars']} ⭐ за «{html.escape(product_title(order['product_id'], order['stars'], order.get('coins')))}». Товар забрано.",
                          parse_mode='HTML')
    except Exception:
        pass
    return f"✅ Повернено {order['stars']} ⭐ за замовлення №{order['id']}, товар забрано"


def sales_summary():
    rows = _q('''SELECT product_id, COUNT(*), COALESCE(SUM(stars), 0) FROM star_orders
                 WHERE status = 'paid' GROUP BY product_id ORDER BY 3 DESC''', (), 'all') or []
    week = _q("SELECT COALESCE(SUM(stars), 0) FROM star_orders WHERE status = 'paid' AND paid_at > %s",
              (int(time.time()) - 7 * 86400,), 'one')
    undelivered = _q("SELECT COUNT(*) FROM star_orders WHERE status = 'paid' AND delivered = FALSE", (), 'one')
    refunded = _q("SELECT COUNT(*), COALESCE(SUM(stars), 0) FROM star_orders WHERE status = 'refunded'", (), 'one')
    buyers = _q("SELECT COUNT(DISTINCT user_id) FROM star_orders WHERE status = 'paid'", (), 'one')
    return dict(rows=rows, week=int(week[0]) if week else 0, undelivered=int(undelivered[0]) if undelivered else 0,
                refunded=(int(refunded[0]), int(refunded[1])) if refunded else (0, 0),
                buyers=int(buyers[0]) if buyers else 0)


def retry_undelivered():
    rows = _q("SELECT id FROM star_orders WHERE status = 'paid' AND delivered = FALSE AND product_id <> 'unknown'",
              (), 'all') or []
    fixed = 0
    for (oid,) in rows:
        try:
            deliver(get_order(oid))
            fixed += 1
        except Exception as e:
            logger.error(f"❌ Повторна видача замовлення {oid}: {e}")
    return fixed, len(rows)


# ---------------------------------------------------------------- меню в боті
def _fmt_stars(n):
    return f"{n} ⭐"


def home_markup(private, webapp_url=None):
    m = types.InlineKeyboardMarkup(row_width=2)
    m.add(*[types.InlineKeyboardButton(label, callback_data=f"st:cat:{cat}") for cat, label in CATEGORIES])
    if private and webapp_url:
        m.add(types.InlineKeyboardButton("📱 Відкрити в застосунку",
                                         web_app=types.WebAppInfo(url=webapp_url + "?tab=stars")))
    return m


def category_view(cat, user_id, chat_id):
    label = dict(CATEGORIES).get(cat, '⭐')
    lines = [f"{label}\n"]
    m = types.InlineKeyboardMarkup(row_width=1)
    level = player_level(user_id, chat_id) if cat == 'coins' else 1
    for p in PRODUCTS.values():
        if p['cat'] != cat or p['id'] == 'tip':
            continue
        have = owned(p, user_id, chat_id)
        lines.append(f"<b>{html.escape(p['title'])}</b>: {_fmt_stars(p['stars'])}" + (" ✅" if have else ""))
        for e in product_effects(p, level):
            lines.append(f"   {html.escape(e)}")
        if not have:
            label = coins_title(coins_for(p, level)) if p.get('coins') else p['title']
            m.add(types.InlineKeyboardButton(f"{label} · {_fmt_stars(p['stars'])}",
                                             callback_data=f"st:buy:{p['id']}"))
    if cat == 'tips':
        lines.append("\nСвоя сума: <code>/donate 77</code>")
    if cat == 'badges':
        lines.append("\nОбрати, який значок показувати: /badge")
    m.add(types.InlineKeyboardButton("⬅️ Назад", callback_data="st:home"))
    return "\n".join(lines), m


def badge_view(user_id):
    have = user_badges(user_id)
    shown = shown_badge_id(user_id)
    lines = ["🏅 <b>ТВОЇ ЗНАЧКИ</b>\n"]
    m = types.InlineKeyboardMarkup(row_width=1)
    for bid, b in sorted(BADGES.items(), key=lambda x: x[1]['rank']):
        mark = "✅" if bid == shown else ("☑️" if bid in have else "🔒")
        lines.append(f"{mark} {b['icon']} {b['name']}")
        if bid in have and bid != shown:
            m.add(types.InlineKeyboardButton(f"Показувати {b['icon']} {b['name']}", callback_data=f"st:badge:{bid}"))
    if shown:
        m.add(types.InlineKeyboardButton("🚫 Не показувати значок", callback_data="st:badge:off"))
    if not have:
        lines.append("\nЗначків ще немає. Будь-яка покупка в /stars дає 💖.")
    m.add(types.InlineKeyboardButton("⭐ Магазин за зірки", callback_data="st:home"))
    return "\n".join(lines), m


def my_view(user_id):
    orders = user_orders(user_id)
    total = total_stars(user_id)
    icon = badge_icon(user_id)
    lines = ["⭐ <b>МОЇ ПОКУПКИ ЗА ЗІРКИ</b>\n", f"Усього підтримав: {total} ⭐"]
    if icon:
        lines.append(f"Значок: {icon}")
    if orders:
        lines.append("")
        for o in orders:
            when = time.strftime('%d.%m.%Y', time.localtime(o['paid_at'] or 0))
            st = " (повернено)" if o['status'] == 'refunded' else ""
            lines.append(f"№{o['id']} · {when} · {html.escape(product_title(o['product_id'], o['stars'], o['coins']))} · {o['stars']} ⭐{st}")
    else:
        lines.append("\nПокупок ще немає. Магазин: /stars")
    lines.append("\nПроблема з оплатою: /paysupport")
    return "\n".join(lines)


# ---------------------------------------------------------------- реєстрація в боті
def setup(bot, flask_app, webapp_user_id, admin_id, webapp_url=None, is_admin=None):
    """Реєструє команди, оплату і запити веб-застосунку."""
    global _bot, _admin_id
    _bot = bot
    _admin_id = int(admin_id or 0)
    _is_admin = is_admin or (lambda uid: int(uid) == _admin_id)
    try:
        ensure_tables()
    except Exception as e:
        logger.error(f"❌ stars setup: {e}")

    def _reply(message, text, markup=None):
        return bot.reply_to(message, text, parse_mode='HTML', reply_markup=markup)

    @bot.message_handler(commands=['stars', 'starshop', 'donate'])
    def stars_cmd(message):
        try:
            parts = (message.text or '').split()
            cmd = parts[0].lstrip('/').split('@')[0].lower() if parts else ''
            if cmd == 'donate' and len(parts) > 1:
                oid, err = create_order(message.from_user.id, message.chat.id, 'tip', 'bot', parts[1])
                if err:
                    _reply(message, err)
                    return
                send_invoice(message.chat.id, message.from_user.id, oid)
                return
            _reply(message, SHOP_TEXT, home_markup(message.chat.type == 'private', webapp_url))
        except Exception as e:
            logger.error(f"❌ /stars: {e}", exc_info=True)
            _reply(message, "❌ Магазин за зірки зараз не відкрився, спробуй за хвилину.")

    @bot.message_handler(commands=['mystars'])
    def mystars_cmd(message):
        try:
            _reply(message, my_view(message.from_user.id))
        except Exception as e:
            logger.error(f"❌ /mystars: {e}", exc_info=True)
            _reply(message, "❌ Не вдалося показати покупки, спробуй за хвилину.")

    @bot.message_handler(commands=['badge', 'badges'])
    def badge_cmd(message):
        try:
            parts = (message.text or '').split()
            if len(parts) > 1:
                arg = parts[1].lower()
                if arg in ('off', 'no', 'ні', 'нет'):
                    set_shown_badge(message.from_user.id, None)
                    _reply(message, "🚫 Значок більше не показується.")
                    return
                if arg in user_badges(message.from_user.id):
                    set_shown_badge(message.from_user.id, arg)
                    b = BADGES[arg]
                    _reply(message, f"✅ Тепер біля імені: {b['icon']} {b['name']}")
                    return
            text, m = badge_view(message.from_user.id)
            _reply(message, text, m)
        except Exception as e:
            logger.error(f"❌ /badge: {e}", exc_info=True)
            _reply(message, "❌ Не вдалося показати значки, спробуй за хвилину.")

    @bot.message_handler(commands=['paysupport'])
    def paysupport_cmd(message):
        _reply(message, PAYSUPPORT_TEXT)

    @bot.message_handler(commands=['starsales'])
    def starsales_cmd(message):
        if not _is_admin(message.from_user.id):
            _reply(message, "⛔ Лише для адміна бота.")
            return
        try:
            extra = ''
            if len((message.text or '').split()) > 1 and message.text.split()[1].lower() == 'fix':
                fixed, total = retry_undelivered()
                extra = f"\n🔧 Видано повторно: {fixed} з {total}"
            s = sales_summary()
            all_stars = sum(int(r[2]) for r in s['rows'])
            lines = ["⭐ <b>ПРОДАЖІ ЗА ЗІРКИ</b>\n", f"Усього: {all_stars} ⭐ від {s['buyers']} гравців",
                     f"За 7 днів: {s['week']} ⭐", f"Повернено: {s['refunded'][0]} ({s['refunded'][1]} ⭐)"]
            if s['undelivered']:
                lines.append(f"⚠️ Не видано: {s['undelivered']} (видати: <code>/starsales fix</code>)")
            if s['rows']:
                lines.append("")
                for pid, n, st in s['rows']:
                    lines.append(f"{html.escape(product_title(pid))}: {n} шт · {st} ⭐")
            lines.append("\nПовернути: <code>/starrefund номер</code>")
            _reply(message, "\n".join(lines) + extra)
        except Exception as e:
            logger.error(f"❌ /starsales: {e}", exc_info=True)
            _reply(message, "❌ Не вдалося порахувати продажі.")

    @bot.message_handler(commands=['starrefund'])
    def starrefund_cmd(message):
        if not _is_admin(message.from_user.id):
            _reply(message, "⛔ Лише для адміна бота.")
            return
        parts = (message.text or '').split()
        if len(parts) < 2 or not parts[1].lstrip('№#').isdigit():
            _reply(message, "Використання: <code>/starrefund номер_замовлення</code> (номери в /starsales і /mystars)")
            return
        _reply(message, refund(int(parts[1].lstrip('№#'))))

    @bot.callback_query_handler(func=lambda c: (c.data or '').startswith('st:'))
    def stars_callback(call):
        try:
            parts = call.data.split(':')
            action = parts[1] if len(parts) > 1 else ''
            uid = call.from_user.id
            chat_id = call.message.chat.id if call.message else uid
            if action == 'home':
                bot.answer_callback_query(call.id)
                private = bool(call.message and call.message.chat.type == 'private')
                bot.edit_message_text(SHOP_TEXT, chat_id, call.message.message_id, parse_mode='HTML',
                                      reply_markup=home_markup(private, webapp_url))
            elif action == 'cat' and len(parts) > 2:
                bot.answer_callback_query(call.id)
                text, m = category_view(parts[2], uid, chat_id)
                bot.edit_message_text(text, chat_id, call.message.message_id, parse_mode='HTML', reply_markup=m)
            elif action == 'buy' and len(parts) > 2:
                oid, err = create_order(uid, chat_id, parts[2], 'bot')
                if err:
                    bot.answer_callback_query(call.id, err, show_alert=True)
                    return
                bot.answer_callback_query(call.id, "⭐ Рахунок нижче")
                send_invoice(chat_id, uid, oid)
            elif action == 'badge' and len(parts) > 2:
                bid = parts[2]
                if bid == 'off':
                    set_shown_badge(uid, None)
                elif bid in user_badges(uid):
                    set_shown_badge(uid, bid)
                else:
                    bot.answer_callback_query(call.id, "🔒 Цього значка в тебе ще немає", show_alert=True)
                    return
                bot.answer_callback_query(call.id, "✅ Готово")
                text, m = badge_view(uid)
                bot.edit_message_text(text, chat_id, call.message.message_id, parse_mode='HTML', reply_markup=m)
            else:
                bot.answer_callback_query(call.id)
        except Exception as e:
            logger.error(f"❌ stars callback {call.data}: {e}", exc_info=True)
            try:
                bot.answer_callback_query(call.id, "❌ Не вийшло, спробуй ще раз", show_alert=True)
            except Exception:
                pass

    @bot.pre_checkout_query_handler(func=lambda q: True)
    def stars_pre_checkout(query):
        try:
            ok, why = check_order(query.invoice_payload, query.from_user.id, query.currency, query.total_amount)
        except Exception as e:
            logger.error(f"❌ pre_checkout: {e}", exc_info=True)
            ok, why = False, "Бот зараз не може прийняти оплату, спробуй за хвилину."
        lang = i18n.get_lang(query.from_user.id)
        try:
            if ok:
                bot.answer_pre_checkout_query(query.id, ok=True)
            else:
                bot.answer_pre_checkout_query(query.id, ok=False, error_message=i18n.translate(why, lang))
        except Exception as e:
            logger.error(f"❌ answer_pre_checkout_query: {e}")

    @bot.message_handler(content_types=['successful_payment'])
    def stars_paid(message):
        sp = message.successful_payment
        uid = message.from_user.id
        try:
            order, is_new = claim_payment(sp.invoice_payload, uid, sp.total_amount, sp.telegram_payment_charge_id)
        except Exception as e:
            logger.error(f"❌ claim_payment: {e}", exc_info=True)
            order, is_new = None, True
        if not is_new:
            logger.info(f"⭐ Повторне повідомлення про оплату {sp.telegram_payment_charge_id}, пропускаю")
            return
        if not order:
            _reply(message, "⭐ Дякуємо за оплату! Товар не знайшовся автоматично, адмін видасть його вручну. /paysupport")
            _notify_admin(f"⚠️ Оплата {sp.total_amount} ⭐ без замовлення від {uid}. Повернути: /starsales")
            return
        try:
            got = deliver(order)
        except Exception as e:
            logger.error(f"❌ Видача замовлення {order['id']}: {e}", exc_info=True)
            _reply(message, f"⭐ Дякуємо за оплату! Товар з замовлення №{order['id']} видам трохи пізніше. /paysupport")
            _notify_admin(f"⚠️ Не видано замовлення №{order['id']} ({order['stars']} ⭐). Видати: /starsales fix")
            return
        title = html.escape(product_title(order['product_id'], order['stars'], order.get('coins')))
        text = f"🎉 <b>Дякуємо за підтримку!</b>\n\nОплачено: {title} · {order['stars']} ⭐\n\n" + \
               "\n".join(html.escape(g) for g in got)
        if int(order['chat_id']) != int(message.chat.id) and PRODUCTS[order['product_id']]['cat'] in ('coins', 'items', 'skins'):
            text += "\n\nТовар прийшов у чат, з якого ти купував."
        _reply(message, text)
        who = f"@{message.from_user.username}" if message.from_user.username else str(uid)
        _notify_admin(f"⭐ Покупка №{order['id']}: {html.escape(who)} · {title} · {order['stars']} ⭐")

    # ------------------------------------------------------------ веб-застосунок
    from flask import request, jsonify

    def _chat_arg(value):
        try:
            cid = int(value or 0)
        except (TypeError, ValueError):
            cid = 0
        return cid or -1

    @flask_app.route('/api/webapp/stars', methods=['GET'])
    def api_stars():
        uid = webapp_user_id()
        if not uid:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401
        try:
            chat_id = _chat_arg(request.args.get('chat_id'))
            level = player_level(uid, chat_id)
            lang = i18n.get_lang(uid)
            cats = []
            for cat, label in CATEGORIES:
                items = []
                for p in PRODUCTS.values():
                    if p['cat'] != cat or p['id'] == 'tip':
                        continue
                    items.append({'id': p['id'], 'title': p['title'], 'desc': p['desc'], 'stars': p['stars'],
                                  'effects': [i18n.translate(x, lang) for x in product_effects(p, level)], 'owned': owned(p, uid, chat_id)})
                cats.append({'id': cat, 'title': label, 'items': items})
            have = user_badges(uid)
            shown = shown_badge_id(uid)
            badges = [{'id': bid, 'icon': b['icon'], 'name': b['name'], 'owned': bid in have, 'shown': bid == shown}
                      for bid, b in sorted(BADGES.items(), key=lambda x: x[1]['rank'])]
            history = [{'id': o['id'], 'title': product_title(o['product_id'], o['stars'], o['coins']), 'stars': o['stars'],
                        'status': o['status'], 'paid_at': o['paid_at']} for o in user_orders(uid)]
            return jsonify({'success': True, 'data': {
                'categories': cats, 'badges': badges, 'total_stars': total_stars(uid),
                'history': history, 'tip_min': TIP_MIN, 'tip_max': TIP_MAX}}), 200
        except Exception as e:
            logger.error(f"API /stars error: {e}", exc_info=True)
            return jsonify({'success': False, 'message': 'Магазин зараз не відкрився'}), 500

    @flask_app.route('/api/webapp/stars/invoice', methods=['POST'])
    def api_stars_invoice():
        uid = webapp_user_id()
        if not uid:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401
        try:
            data = request.get_json(silent=True) or {}
            oid, err = create_order(uid, _chat_arg(data.get('chat_id')), str(data.get('product_id') or ''),
                                    'webapp', data.get('stars'))
            if err:
                return jsonify({'success': False, 'message': err}), 400
            link = invoice_link(uid, oid)
            return jsonify({'success': True, 'link': link, 'order_id': oid}), 200
        except Exception as e:
            logger.error(f"API /stars/invoice error: {e}", exc_info=True)
            return jsonify({'success': False, 'message': 'Не вдалося створити рахунок'}), 500

    @flask_app.route('/api/webapp/stars/badge', methods=['POST'])
    def api_stars_badge():
        uid = webapp_user_id()
        if not uid:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401
        data = request.get_json(silent=True) or {}
        bid = data.get('badge_id') or None
        if bid and bid not in user_badges(uid):
            return jsonify({'success': False, 'message': 'Цього значка в тебе ще немає'}), 400
        set_shown_badge(uid, bid)
        return jsonify({'success': True}), 200

    logger.info("⭐ Донат за зірки підключено")


def _notify_admin(text):
    if not _admin_id or not _bot:
        return
    try:
        _bot.send_message(_admin_id, text, parse_mode='HTML')
    except Exception as e:
        logger.warning(f"⚠️ Не вдалося написати адміну про оплату: {e}")
