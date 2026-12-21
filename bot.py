import telebot
import html
import random
import time
import json
import os
import logging
from threading import Thread
from telebot import types
from dotenv import load_dotenv
from flask import Flask, request, jsonify
from quiz_questions import QUIZ_QUESTIONS
from quiz_questions_en import QUIZ_QUESTIONS_EN
from quiz_questions_ru import QUIZ_QUESTIONS_RU

# Окремий набір питань для кожної мови; id питання = зсув мови + номер у списку
QUIZ_SETS = {
    'uk': (0, QUIZ_QUESTIONS),
    'en': (100000, QUIZ_QUESTIONS_EN),
    'ru': (200000, QUIZ_QUESTIONS_RU),
}


def get_quiz_question(question_id):
    """Повертає питання квізу за його id (з будь-якого мовного набору)"""
    for offset, questions in QUIZ_SETS.values():
        if offset <= question_id < offset + len(questions):
            return questions[question_id - offset]
    return None
from db import (
    init_db, load_from_db, list_hryaky, spend_coins, ensure_big_update_tables,
    claim_cooldown, release_cooldown,
    set_buff, get_buff, take_buff, war_battle, get_expired_wars, get_war_top_contributors,
    claimed_event_tiers, claim_event_tier, mark_gift_sent, all_hryak_owners, save_hryak_to_db, save_stats_record, save_warns_record,
    save_spam_record, save_manual_users_to_db, get_hryak_from_db,
    get_user_currency, update_user_currency, add_coins, add_xp,
    get_daily_quests, update_daily_quest, reset_daily_quests, claim_daily_quest,
    get_lottery, update_lottery,
    get_connection, donate_coins_to_chest, update_child_genes,
    get_team_duel, create_team_duel, update_team_duel_status,
    get_daily_bonus, update_daily_bonus,
    get_user_stats, update_user_stats, increment_user_stat, update_casino_quest,
    get_shop_items, get_item, add_to_inventory, remove_from_inventory, has_item, get_item_effect,
    get_trachen_stats, get_last_trachen_time, add_trachen_record,
    get_pregnancy, create_pregnancy, claim_pregnancy,
    get_children, add_child, get_all_pregnancies, get_children_count,
    create_tournament, get_tournament, get_active_tournament, join_tournament,
    get_tournament_participants, update_tournament_status, eliminate_participant,
    get_user_tournament_stats,
    create_guild, get_guild, get_guild_by_name, get_user_guild, get_guild_members,
    join_guild, leave_guild, get_guild_rank, update_guild_xp, add_guild_contribution,
    get_all_guilds, get_user_guild_stats, transfer_guild_owner, delete_guild,
    promote_guild_member, demote_guild_member,
    get_all_skins, get_skin, get_skin_by_name, get_user_skins, get_user_equipped_skin, get_user_inventory,
    buy_skin, equip_skin, has_skin, get_skin_bonus,
    get_active_boss, spawn_boss, attack_boss, get_boss_participants, get_user_boss_stats, get_last_boss_attack_time, save_boss_attack_time, get_last_boss, get_boss_defeat_time, get_random_boss_variety,
    get_active_events, get_all_events, get_user_event_progress, update_event_progress, claim_event_reward, cleanup_duplicate_events, sync_seasonal_event_dates,
    rename_child, get_child, get_top_children, sacrifice_child, marry_children,
    get_crypto_balance, convert_game_to_crypto, get_conversion_info, CONVERSION_RATE, MIN_CONVERT, MAX_DAILY_WITHDRAW,
    record_crypto_transaction, update_transaction_status, get_user_transactions,
    create_trade, accept_trade, cancel_trade, get_pending_trades,
    get_user_quiz_progress, record_quiz_answer, get_quiz_stats,
    get_hryak_genes, create_hryak_genes, breed_hryaks, get_genetic_compatibility,
    get_children_bonuses, train_child, send_child_on_raid, get_child_power, get_active_child_raid, claim_child_raid, get_child_stamina, upgrade_child_stamina,
    # Guild wars functions
    create_territory, get_all_territories, get_territory, capture_territory, collect_territory_income,
    donate_to_chest, get_guild_chest, withdraw_from_chest,
    declare_war, join_war, add_war_contribution, end_war, get_active_wars,
    spawn_guild_boss, attack_guild_boss, get_guild_boss_participants, get_active_guild_boss,
    get_last_guild_boss_attack_time, save_guild_boss_attack_time,
    # Guild warriors and items
    buy_warrior, get_guild_warriors, get_total_warrior_power, station_warriors, get_territory_defense,
    remove_warriors_from_guild, record_territory_battle,
    WARRIOR_TYPES,
    # Items and trades
    add_item_to_user, get_user_items, get_user_total_bonuses, remove_user_item,
    create_item_trade, get_item_trade, accept_item_trade, cancel_item_trade, get_pending_trades,
    withdraw_guild_item_to_user, use_item,
    # Private casinos
    create_casino, get_casino, get_user_casino, deposit_to_casino, withdraw_from_casino,
    set_casino_limits, play_casino_game, get_casino_stats,
    get_all_casinos_in_chat, get_casino_by_id,
    ITEM_RARITIES, ITEM_TYPES,
    GENE_RARITIES, BONUS_TYPES, COLOR_TYPES, TERRITORY_TYPES
)

# Налаштування логгера (ПОВИННО БУТИ ПЕРШИМ!)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('bot.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Завантажуємо змінні середовища з .env файлу
load_dotenv()

# Отримуємо токен і ADMIN_ID
BOT_TOKEN = os.environ.get('BOT_TOKEN')
ADMIN_ID = int(os.environ.get('ADMIN_ID', 0))

# ПРИМУСОВО для terchizz
if ADMIN_ID == 0:
    ADMIN_ID = 1044325356
    logger.warning("⚠️ ADMIN_ID не знайдено в .env! Використовується: 1044325356")

logger.info(f"🔑 BOT_TOKEN: {'✅' if BOT_TOKEN else '❌'}")
logger.info(f"🛡️ ADMIN_ID: {ADMIN_ID}")
logger.info(f"👤 Твій user_id (terchizz): 1044325356")
logger.info(f"✅ Адмін-команди доступні: {ADMIN_ID == 1044325356}")

if not BOT_TOKEN:
    logger.error("❌ ПОМИЛКА: BOT_TOKEN не знайдено в змінних середовища!")
    logger.error("Додай змінну середовища BOT_TOKEN з токеном бота")
    exit(1)

if ADMIN_ID == 0:
    logger.warning("⚠️ ADMIN_ID не встановлено! Адмін-команди не працюватимуть.")
    logger.warning("Додай ADMIN_ID=1044325356 в .env файл")

# Функція перевірки адміна
def is_admin(user_id):
    """Перевірка чи користувач адмін"""
    return user_id == ADMIN_ID

# Декоратор для адмін команд
def admin_only(func):
    """Декоратор для перевірки адміна"""
    def wrapper(message, *args, **kwargs):
        if not is_admin(message.from_user.id):
            bot.reply_to(message, "❌ Доступ заборонено! Тільки адмін.")
            return None  # Додав повернення
        return func(message, *args, **kwargs)  # Додав повернення результату
    return wrapper

from html import escape as _html_escape


def wallet_line(result):
    """Рядок про бонус «Скарбнички» для повідомлення про годування (або порожній)."""
    n = (result or {}).get('bonus_coins') or 0
    return f"\n💰 Скарбничка: +{n} монет" if n else ""


def kyiv_now():
    """Поточний час за Києвом."""
    from datetime import datetime, timezone, timedelta
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo('Europe/Kiev'))
    except Exception:
        return datetime.now(timezone(timedelta(hours=2)))


def feed_cd_of(hryak):
    """Кулдаун годування хряка в секундах (12 год або менше з прокачаною «Годівницею»)."""
    try:
        return upgrades.feed_cooldown(hryak.get('user_id'), hryak.get('chat_id'))
    except Exception:
        return 43200


def escape_markdown(text):
    """Екранує спеціальні символи MarkdownV2 в тексті"""
    if not isinstance(text, str):
        text = str(text)
    text = text.replace('\\', '\\\\')
    text = text.replace('_', '\\_')
    text = text.replace('*', '\\*')
    text = text.replace('`', '\\`')
    text = text.replace('[', '\\[')
    text = text.replace(']', '\\]')
    text = text.replace('(', '\\(')
    text = text.replace(')', '\\)')
    text = text.replace('~', '\\~')
    text = text.replace('>', '\\>')
    text = text.replace('#', '\\#')
    text = text.replace('+', '\\+')
    text = text.replace('-', '\\-')
    text = text.replace('=', '\\=')
    text = text.replace('|', '\\|')
    text = text.replace('{', '\\{')
    text = text.replace('}', '\\}')
    text = text.replace('.', '\\.')
    text = text.replace('!', '\\!')
    return text


def escape_md_legacy(text):
    """Екранує символи звичайного Markdown (parse_mode="Markdown") у тексті від користувача"""
    if not isinstance(text, str):
        text = str(text)
    for ch in ('_', '*', '`', '['):
        text = text.replace(ch, '\\' + ch)
    return text

# Ініціалізація бази даних
init_db()
logger.info("✅ База даних підключена")
try:
    import pigs as _pigs_init
    _pigs_init.init_tables()  # таблиця pig_daily одразу, а не з фонового потоку (/pigtime на новій базі)
except Exception as _e:
    logger.error(f"❌ pig_daily init: {_e}")
try:
    _db_early = __import__('db')
    _db_early.ensure_update2_tables()
    _db_early.ensure_update3_tables()  # /settings, рівні, стрік, сніжки: таблиці одразу на старті
except Exception as _e:
    logger.error(f"❌ update3 tables: {_e}")

# Дублікати івентів більше не чистимо на кожному старті: init_db їх не створює,
# а видалення івенту стирало б прогрес гравців у ньому.

# Ставимо правильні дати сезонних івентів на цей рік
sync_seasonal_event_dates(force=True)

logger.info("=" * 50)
logger.info("🚀 ЗАПУСК БОТА...")
logger.info("=" * 50)

class _KeepPollingExceptionHandler(telebot.ExceptionHandler):
    """Не дає одній помилці в обробнику зупинити весь бот.

    Без цього будь-яка помилка коду (не від Telegram) в будь-якій команді
    зупиняла polling, а після 5 таких помилок процес завершувався, і бот
    лежав, поки Render його не перезапустить."""

    _QUIET = (
        'query is too old',            # натискання кнопок, поки бот перезапускався
        'message is not modified',
        'message to edit not found',
        'bot was blocked by the user',
    )

    _net_since = 0

    @staticmethod
    def _is_network(exception, text):
        import requests as _rq
        if isinstance(exception, (_rq.exceptions.ConnectionError, _rq.exceptions.Timeout)):
            return True
        return any(k in text for k in ('Error code: 502', 'Error code: 503', 'Error code: 504',
                                        'Bad Gateway', 'Read timed out', 'Connection aborted',
                                        'Max retries exceeded'))

    def handle(self, exception):
        text = str(exception)
        if not self._is_network(exception, text):
            self._net_since = 0
        if any(q in text for q in self._QUIET):
            logger.warning(f"⚠️ Пропущено: {text[:200]}")
        elif self._is_network(exception, text):
            # Збій мережі Telegram (502, таймаут): бот повторить сам, це не помилка коду
            now = time.time()
            if not self._net_since:
                self._net_since = now
            if now - self._net_since > 300:
                logger.error(f"❌ Telegram недоступний понад 5 хв: {text[:150]}")
                self._net_since = now
            else:
                logger.warning(f"⚠️ Telegram недоступний, повтор: {text[:150]}")
            time.sleep(3)
            return True
        elif 'terminated by other getUpdates request' in text:
            logger.warning("⚠️ Ще працює стара копія бота (під час оновлення), чекаємо, поки вона зупиниться")
            time.sleep(5)
        else:
            logger.error(f"❌ Помилка в обробнику, бот працює далі: {exception}", exc_info=exception)
        return True


bot = telebot.TeleBot(BOT_TOKEN, threaded=True, num_threads=4, exception_handler=_KeepPollingExceptionHandler())

# 🌐 Локалізація (uk / en / ru)
import i18n
import feed_reminders
import feed_events
import visuals
import referrals
import upgrades
from db import get_weight_history, get_pig_rank
import db as _db


# ============================================
# НАГОРОДИ ЗА РІВНІ (третє оновлення)
# ============================================
LEVEL_COINS_PER_LEVEL = 25   # за рівень N: 25×N монет...
LEVEL_COINS_CAP = 300        # ...але не більше 300 (з 12-го рівня).
# Чому стеля: рівень = 100 XP = 50 годувань = 50 енергетиків по 50 монет = 2500 монет.
# Навіть із максимальною «Скарбничкою» і найкращим скіном годування повертає ~1840 монет,
# тож нагорода за рівень має лишатися значно меншою за ~650, інакше
# «рівень → монети → енергетики → рівень» окупає себе і хряка качають без кінця.


def level_coins(level):
    """Монети за досягнення рівня level."""
    return min(LEVEL_COINS_PER_LEVEL * int(level), LEVEL_COINS_CAP)


def level_milestone_items(level):
    """Предмети на віхах: кожен 5-й рівень вітаміни, кожен 10-й ще енергетики й підкова."""
    items = []
    if level % 5 == 0:
        items.append(('vitamins', 2, "🍎 Вітаміни ×2"))
    if level % 10 == 0:
        items.append(('energy', 2, "⚡ Енергетик ×2"))
        items.append(('lucky_charm', 1, "🍀 Підкова ×1"))
    return items


def level_milestone_text(level):
    items = level_milestone_items(level)
    return (" і " + ", ".join(lbl for _, _, lbl in items)) if items else ""


def grant_level_rewards(user_id, chat_id):
    """Видає нагороди за нові рівні й пише про це в чат. Без винятків назовні."""
    try:
        got = _db.claim_level_rewards(user_id, chat_id)
        if not got:
            return
        lo, hi = got
        coins = sum(level_coins(lvl) for lvl in range(lo, hi + 1))
        _db.add_coins(user_id, chat_id, coins, apply_skin_bonus=False)
        labels = []
        for lvl in range(lo, hi + 1):
            for item, qty, lbl in level_milestone_items(lvl):
                _db.add_to_inventory(user_id, chat_id, item, qty)
                labels.append(lbl)
        if int(chat_id) == -1:
            return  # веб-застосунок без чату: нагорода вже на рахунку
        lvl_text = f"{hi}" if lo == hi else f"{lo}–{hi}"
        text = f"🎉 Новий рівень! Нагорода за рівні {lvl_text}: 💰 {coins} монет"
        if labels:
            text += "\n🎁 " + ", ".join(labels)
        try:
            h = get_hryak(user_id, chat_id)
            if h and h.get('name'):
                text = f"🐷 {escape_md_legacy(h['name'])}\n" + text
        except Exception:
            pass
        bot.send_message(chat_id, text)
    except Exception as e:
        logger.warning(f"⚠️ Нагорода за рівень: {e}")


def add_xp(user_id, chat_id, amount, apply_skin_bonus=True):
    """XP + нагорода за кожен новий рівень."""
    final = _db.add_xp(user_id, chat_id, amount, apply_skin_bonus)
    if final and final > 0:
        grant_level_rewards(user_id, chat_id)
    return final
from i18n import no_translate
import item_info
i18n.install(bot)

# Дозволити відповідати без повідомлення (уникає помилок 400)
bot.enable_save_next_step_handlers()

# ============================================
# ДОСЯГНЕННЯ
# ============================================
def _peak_weight(h):
    return max(h.get('max_weight') or 0, h.get('weight') or 0)

# Досягнення зберігаються в таблиці user_achievements і видаються один раз (з нагородою й рядком у чат).
# 'src' — звідки умова бере дані: h — хряк, t — турніри, g — гільдія, q — вікторина.
# Досягнення без 'src' видаються в момент події (check_achievements(..., events=[...])).
# 'reward' — (монети, XP).
ACHIEVEMENTS = {
    'oy': {'name': 'Ой... 😳', 'desc': 'Вперше схуднути', 'src': 'h', 'reward': (20, 10),
           'condition': lambda c: bool(c.h.get('has_lost_weight'))},
    'monster': {'name': 'MONSTER GROW 🦖🌱', 'desc': 'Отримати +20 кг за раз', 'src': 'h', 'reward': (30, 15),
                'condition': lambda c: (c.h.get('max_gain') or 0) >= 20},
    'kormilets': {'name': 'Кормилець року 🍽️🏆', 'desc': '5 разів по +20 кг', 'src': 'h', 'reward': (80, 30),
                  'condition': lambda c: (c.h.get('max_gains_20') or 0) >= 5},
    'nova_nadiya': {'name': 'Нова надія 🌅', 'desc': 'Погодувати хряка 1-го числа', 'src': 'h', 'reward': (30, 15),
                    'condition': lambda c: bool(c.h.get('fed_on_1st'))},
    'kamasutra': {'name': 'Камасутра 🧘‍♂️❤️', 'desc': 'Набрати 69 кг', 'src': 'h', 'reward': (30, 15),
                  'condition': lambda c: _peak_weight(c.h) >= 69},
    'sotochka': {'name': 'Соточка 💯', 'desc': 'Набрати 100+ кг', 'src': 'h', 'reward': (50, 20),
                 'condition': lambda c: _peak_weight(c.h) >= 100},
    'salo': {'name': '5 метрів сала 🥓📏', 'desc': 'Набрати 500+ кг', 'src': 'h', 'reward': (150, 50),
             'condition': lambda c: _peak_weight(c.h) >= 500},
    'jackpot': {'name': 'Джекпот 🎰💎', 'desc': 'Набрати 777 кг', 'src': 'h', 'reward': (200, 70),
                'condition': lambda c: _peak_weight(c.h) >= 777},
    'tonna': {'name': 'Хрякотонна 🐷⚖️', 'desc': 'Набрати 1000+ кг', 'src': 'h', 'reward': (300, 100),
              'condition': lambda c: _peak_weight(c.h) >= 1000},
    'champion': {'name': 'Чемпіон 🏆', 'desc': 'Виграти турнір', 'src': 't', 'reward': (150, 50),
                 'condition': lambda c: (c.t.get('tournaments_won') or 0) >= 1},
    'guild_leader': {'name': 'Лідер гільдії 👑', 'desc': 'Очолити гільдію', 'src': 'g', 'reward': (50, 20),
                     'condition': lambda c: bool(c.g.get('is_owner'))},
    'quiz_first': {'name': 'Перша п\'ятірка 🎓', 'desc': 'Правильно відповісти у вікторині', 'src': 'q', 'reward': (15, 5),
                   'condition': lambda c: (c.q.get('correct') or 0) >= 1},
    'erudite': {'name': 'Ерудит 🧠📚', 'desc': '100 правильних відповідей у вікторині', 'src': 'q', 'reward': (150, 50),
                'condition': lambda c: (c.q.get('correct') or 0) >= 100},
    'quiz_10_day': {'name': 'Відмінник дня 🧑‍🎓', 'desc': '10 правильних відповідей у вікторині за день', 'reward': (60, 25)},
    'streak_7': {'name': 'Тиждень з хряком 🔥', 'desc': 'Серія /daily 7 днів', 'reward': (50, 20)},
    'boss_first': {'name': 'Перший удар ⚔️', 'desc': 'Вдарити боса', 'reward': (20, 10)},
    'boss_finisher': {'name': 'Добивака 🗡️🐲', 'desc': 'Завдати босу останнього удару', 'reward': (100, 40)},
    'green': {'name': 'Зелене щастя 🍀', 'desc': 'Виграти на зеленому в /roulette', 'reward': (100, 30)},
    'first_pig': {'name': 'Перша свинка 🐖', 'desc': 'Подивитися свинку (/pig, /piglet або /svinki)', 'reward': (10, 5)},
}


class _AchCtx:
    """Дані для умов досягнень; кожне джерело читається з бази лише тоді, коли воно потрібне."""

    def __init__(self, user_id, chat_id, hryak=None):
        self.user_id, self.chat_id = user_id, chat_id
        self._h = hryak
        self._cache = {}

    @property
    def h(self):
        if self._h is None:
            self._h = get_hryak(self.user_id, self.chat_id) or {}
        return self._h

    def _get(self, key, fn):
        if key not in self._cache:
            try:
                self._cache[key] = fn() or {}
            except Exception as e:
                logger.warning(f"⚠️ Досягнення: не вдалося прочитати {key}: {e}")
                self._cache[key] = {}
        return self._cache[key]

    @property
    def t(self):
        return self._get('t', lambda: get_user_tournament_stats(self.user_id, self.chat_id))

    @property
    def g(self):
        def load():
            ug = get_user_guild(self.user_id, self.chat_id)
            return {'is_owner': bool(ug and ug.get('owner_user_id') == self.user_id)}
        return self._get('g', load)

    @property
    def q(self):
        return self._get('q', lambda: get_quiz_stats(self.user_id, self.chat_id))


def _ach_ok(ach, ctx):
    try:
        return bool(ach['condition'](ctx))
    except Exception as e:
        logger.debug(f"Досягнення: умова не перевірилась: {e}")
        return False


ACH_ALL_SRCS = ('h', 't', 'g', 'q')


def check_achievements(user_id, chat_id, srcs=(), events=(), hryak=None):
    """Видає нові досягнення: ті, чиї умови з джерел srcs уже виконані, і ті, що в events.
    Кожне видається один раз; повертає рядки для повідомлення.
    Перший раз для гравця в чаті все, що вже виконано, записується тихо (без нагород), щоб не засипати чат."""
    try:
        have = _db.get_achievements(user_id, chat_id)
        ctx = _AchCtx(user_id, chat_id, hryak)
        if '_seeded' not in have:
            for aid, ach in ACHIEVEMENTS.items():
                if ach.get('src') and aid not in have and _ach_ok(ach, ctx):
                    _db.unlock_achievement(user_id, chat_id, aid, 0)
                    have[aid] = 0
            _db.unlock_achievement(user_id, chat_id, '_seeded')
        lines = []
        for aid, ach in ACHIEVEMENTS.items():
            if aid in have:
                continue
            if aid in events or (ach.get('src') in srcs and _ach_ok(ach, ctx)):
                if not _db.unlock_achievement(user_id, chat_id, aid):
                    continue
                coins, xp = ach.get('reward', (0, 0))
                if coins:
                    add_coins(user_id, chat_id, coins, apply_skin_bonus=False)
                if xp:
                    add_xp(user_id, chat_id, xp, apply_skin_bonus=False)
                lines.append(f"🏆 Нове досягнення: {ach['name']} (+{coins} монет, +{xp} XP)")
                logger.info(f"🏆 Досягнення {aid}: user={user_id} chat={chat_id}")
        return lines
    except Exception as e:
        logger.error(f"❌ check_achievements: {e}")
        return []


def achievements_notify(message, user_id, chat_id, events=(), srcs=()):
    """Те саме, але сам відповідає в чат, якщо щось відкрилось."""
    lines = check_achievements(user_id, chat_id, srcs=srcs, events=events)
    if lines:
        try:
            bot.reply_to(message, "\n".join(lines))
        except Exception as e:
            logger.error(f"❌ achievements notify: {e}")
    return lines


def _ach_date(ts):
    if not ts:
        return ""
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        return " (" + datetime.fromtimestamp(ts, ZoneInfo('Europe/Kiev')).strftime('%d.%m.%Y') + ")"
    except Exception:
        return ""


def achievements_text(have, title="🏆 **Твої досягнення:**", new_lines=()):
    """Список досягнень: відкриті з датою, закриті з тим, що треба зробити."""
    opened = [(aid, a) for aid, a in ACHIEVEMENTS.items() if aid in have]
    closed = [(aid, a) for aid, a in ACHIEVEMENTS.items() if aid not in have]
    text = ""
    if new_lines:
        text += "\n".join(new_lines) + "\n\n"
    text += title + "\n\n"
    for aid, a in opened:
        text += f"✅ {a['name']}{_ach_date(have.get(aid))}\n"
    if opened and closed:
        text += "\n"
    for aid, a in closed:
        c, x = a.get('reward', (0, 0))
        text += f"🔒 {a['name']} — {a['desc']} (+{c} монет)\n"
    text += f"\n📊 Відкрито: {len(opened)}/{len(ACHIEVEMENTS)}"
    return text


# Відповіді тим, хто зараз у провині (жартівливі, без справжніх образ)
PROVIN_INSULTS = [
    "🐷 Хрюкни ще раз, і я подумаю.",
    "🙊 Ти в провині, тож поки що тільки хрюкання.",
    "🥕 Спочатку морквину з'їж, потім пиши.",
    "🐽 Твій хряк соромиться за тебе.",
    "⏳ Посидь тихенько, провина ще не минула.",
    "🧹 Іди прибери в свинарнику, тоді поговоримо.",
    "🐖 Поки провина не мине, твоя мова — «хрю».",
    "🙈 Ти зараз у кутку свинарника. Подумай над поведінкою.",
    "🥔 Почисть мішок картоплі — і, може, тебе пробачать.",
    "🐽 Хряки голосували: ти поки що мовчиш.",
    "⏰ Провина ще тикає. Тик-так, хрю-хрю.",
    "🧽 Помий корито, тоді й пиши.",
    "🐷 Твоє повідомлення переклали свинячою: «хрю».",
    "🚫 Чат відпочиває від тебе. Ще трохи.",
    "🪣 Тримай відро і йди по помиї для хряків.",
    "😴 Посиди, подрімай, провина сама мине.",
]

logger.info("✅ Бот ініціалізований")



# Кеш учасників чату
chat_members_cache = {}

# Кеш user_id для учасників чату {chat_id: {username: user_id}}
chat_member_ids = {}

# Ручний список юзернеймів для кожного чату (можна додавати командами)
manual_users = {}

# Стандартні юзернейми, які завжди додаються до списку учасників чату
DEFAULT_USERS = []

# Щоденні квести. Щодня в кожному чаті випадають 3 з цього списку (однакові для всіх
# у чаті), а нагорода приходить сама, щойно квест виконано.
# 'where': 'group' — лише в групах.
DAILY_QUESTS = {
    'feed_3_times': {'name': '🍽️ Годувальник', 'desc': 'Нагодуй хряка 2 рази за день', 'target': 2, 'reward_coins': 50, 'reward_xp': 20},
    'feed_1': {'name': '🥣 Сніданок', 'desc': 'Нагодуй хряка', 'target': 1, 'reward_coins': 30, 'reward_xp': 10},
    'gain_20kg': {'name': '💪 Набір маси', 'desc': 'Хряк набере 20 кг або більше за одне годування', 'target': 1, 'reward_coins': 75, 'reward_xp': 30},
    'lose_10kg': {'name': '🥗 Схуднення', 'desc': 'Хряк скине 10 кг або більше за одне годування', 'target': 1, 'reward_coins': 50, 'reward_xp': 20},
    'feed_friends': {'name': '🤝 Дружній', 'desc': 'Нагодуй хряка, коли в чаті 3+ гравців з хряками', 'target': 1, 'reward_coins': 50, 'reward_xp': 20, 'where': 'group'},
    'win_2_duels': {'name': '⚔️ Дуелянт', 'desc': 'Виграй 2 дуелі', 'target': 2, 'reward_coins': 100, 'reward_xp': 40, 'where': 'group'},
    'chat_active': {'name': '💬 Балакун', 'desc': 'Напиши 50 повідомлень у чаті', 'target': 50, 'reward_coins': 75, 'reward_xp': 30, 'where': 'group'},
    'roulette_3': {'name': '🎰 Гравець', 'desc': 'Зіграй у рулетку 3 рази', 'target': 3, 'reward_coins': 50, 'reward_xp': 20},
    'quiz_3': {'name': '🧠 Розумник', 'desc': 'Дай 3 правильні відповіді у квізі', 'target': 3, 'reward_coins': 50, 'reward_xp': 20},
    'boss_hit': {'name': '🐉 Мисливець', 'desc': 'Вдар боса', 'target': 1, 'reward_coins': 50, 'reward_xp': 20, 'where': 'group'},
    'pig_open': {'name': '🐽 Свинолюб', 'desc': 'Подивись свинку (/pig, /piglet або /svinki)', 'target': 1, 'reward_coins': 30, 'reward_xp': 10},
    'daily_claim': {'name': '🎁 Щоденний', 'desc': 'Забери щоденний бонус (/daily)', 'target': 1, 'reward_coins': 30, 'reward_xp': 10},
}
QUESTS_PER_DAY = 3
QUEST_ALL_BONUS = ('vitamins', 1)  # 🍎 за всі три квести дня


def todays_quests(chat_id):
    """3 квести на сьогодні для цього чату (за Києвом, однакові для всіх у чаті)."""
    day = kyiv_now().strftime('%Y-%m-%d')
    is_group = chat_id < 0
    pool = [qid for qid, q in DAILY_QUESTS.items() if is_group or q.get('where') != 'group']
    # Годувальник і Сніданок не випадають разом
    rng = random.Random(f"{day}:{chat_id}")
    rng.shuffle(pool)
    picked = []
    for qid in pool:
        if qid == 'feed_1' and 'feed_3_times' in picked:
            continue
        if qid == 'feed_3_times' and 'feed_1' in picked:
            continue
        picked.append(qid)
        if len(picked) == QUESTS_PER_DAY:
            break
    return picked


def quest_reward(user_id, chat_id, quest_id, festive=False):
    """Видає нагороду за виконаний квест (лише один раз). Повертає рядок або None."""
    q = DAILY_QUESTS.get(quest_id)
    if not q or not claim_daily_quest(user_id, chat_id, quest_id):
        return None
    coins = add_coins(user_id, chat_id, q['reward_coins'])
    add_xp(user_id, chat_id, q['reward_xp'])
    _db.add_user_stat(user_id, chat_id, 'quests_completed', 1)
    line = f"✅ Квест «{q['name']}» виконано: +{coins} монет, +{q['reward_xp']} XP"
    if festive and christmas_event():
        add_event_progress(user_id, chat_id, 'christmas', 1)
        line += ", +1 ❄️"
    return line


def quest_all_bonus(user_id, chat_id):
    """Бонус за всі 3 квести дня. Рядок або None."""
    try:
        today_ids = todays_quests(chat_id)
        done = {q['quest_id'] for q in get_daily_quests(user_id, chat_id) if q.get('claimed')}
        if all(qid in done for qid in today_ids) and _db.claim_all_quests_bonus(user_id, chat_id):
            item, n = QUEST_ALL_BONUS
            add_to_inventory(user_id, chat_id, item, n)
            return "🌟 Усі квести дня виконано! Бонус: 🍎 вітаміни ×1"
    except Exception as e:
        logger.error(f"❌ quest_all_bonus: {e}")
    return None


# 🎯 Тижнева мета: ціль -> (подія квесту, скільки треба, назва, (предмет, кількість, підпис))
WEEK_GOALS = {
    'feed': ('feed_1', 10, "🍽 Нагодувати хряка 10 разів", ('energy', 2, "⚡ енергетики ×2")),
    'duel': ('win_2_duels', 3, "⚔️ Виграти 3 дуелі", ('lucky_charm', 1, "🍀 підкова ×1")),
    'boss': ('boss_hit', 5, "🐲 Вдарити боса 5 разів", ('trainer', 1, "💪 тренажер ×1")),
}
WEEK_ALL_REWARD = "🛡️ щит ×1 і вітаміни ×5"


def week_event(user_id, chat_id, quest_id, inc=1):
    """Подія для тижневої мети. Повертає рядки про виконану ціль (і бонус за всі три)."""
    lines = []
    try:
        for goal, (qid, target, title, (item, qty, label)) in WEEK_GOALS.items():
            if qid != quest_id:
                continue
            if _db.week_add(user_id, chat_id, goal, inc, target):
                add_to_inventory(user_id, chat_id, item, qty)
                lines.append(f"🎯 Ціль тижня виконана: {title}! Нагорода: {label}")
                if _db.week_mark_all(user_id, chat_id, WEEK_GOALS.keys()):
                    add_to_inventory(user_id, chat_id, 'shield', 1)
                    add_to_inventory(user_id, chat_id, 'vitamins', 5)
                    lines.append(f"🏆 Усі цілі тижня виконані! Бонус: {WEEK_ALL_REWARD}")
    except Exception as e:
        logger.error(f"❌ week_event {quest_id}: {e}")
    return lines


def week_text(user_id, chat_id):
    prog = _db.week_progress(user_id, chat_id)
    lines = ["🎯 **Тижнева мета**", ""]
    for goal, (_qid, target, title, (_i, _q, label)) in WEEK_GOALS.items():
        p, done = prog.get(goal, (0, False))
        mark = "✅" if done else "⬜"
        lines.append(f"{mark} {title}: {min(p, target)}/{target}. Нагорода: {label}")
    all_done = prog.get('all', (0, False))[1]
    lines += ["", f"{'✅' if all_done else '🏆'} За всі три: {WEEK_ALL_REWARD}", "",
              "Нові цілі щопонеділка. Прогрес у кожному чаті свій."]
    return "\n".join(lines)


@bot.message_handler(commands=['week'])
def week_cmd(message):
    try:
        if not get_hryak(message.from_user.id, message.chat.id):
            bot.reply_to(message, "❌ Спочатку отримай хряка!")
            return
        bot.reply_to(message, week_text(message.from_user.id, message.chat.id), parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ /week: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося показати тижневу мету.")


def quest_event(user_id, chat_id, quest_id, inc=1):
    """Подія для квесту. Якщо квест сьогодні в чаті і щойно виконаний — нагорода приходить одразу.
    Повертає список рядків для повідомлення (порожній, якщо нічого не сталося)."""
    week_lines = week_event(user_id, chat_id, quest_id, inc)
    return week_lines + _quest_event_daily(user_id, chat_id, quest_id, inc)


def _quest_event_daily(user_id, chat_id, quest_id, inc=1):
    try:
        today_ids = todays_quests(chat_id)
        if quest_id not in today_ids:
            return []
        q = DAILY_QUESTS[quest_id]
        _progress, completed, claimed = _db.quest_add_progress(user_id, chat_id, quest_id, inc, q['target'])
        if not completed or claimed:
            return []
        festive = today_ids and today_ids[0] == quest_id
        line = quest_reward(user_id, chat_id, quest_id, festive=festive)
        if not line:
            return []
        lines = [line]
        bonus = quest_all_bonus(user_id, chat_id)
        if bonus:
            lines.append(bonus)
        return lines
    except Exception as e:
        logger.error(f"❌ quest_event {quest_id}: {e}")
        return []


def quest_event_notify(message, user_id, chat_id, quest_id, inc=1):
    """Те саме, але сам відповідає в чат рядком про виконаний квест."""
    lines = quest_event(user_id, chat_id, quest_id, inc)
    if lines:
        try:
            bot.reply_to(message, "\n".join(lines))
        except Exception as e:
            logger.error(f"❌ quest notify: {e}")
    return lines


# Замучені користувачі (реальний мут): {chat_id: {user_id: expire_time}}
muted_users = {}

# Провинні користувачі (образи у відповідь): {chat_id: {user_id: expire_time}}
provin_users = {}

# ============================================
# THREAD SAFETY LOCKS
# ============================================
import threading

stats_lock = threading.Lock()       # Для stats_data
warns_lock = threading.Lock()       # Для warns_data
spam_lock = threading.Lock()        # Для spam_data
hryak_lock = threading.Lock()       # Для hryaky_data
duel_lock = threading.Lock()        # Для duels_data
chat_lock = threading.Lock()        # Для chat_members_cache, chat_member_ids
manual_lock = threading.Lock()      # Для manual_users
muted_lock = threading.Lock()       # Для muted_users
provin_lock = threading.Lock()      # Для provin_users

# ============================================
# СТАТИСТИКА ЧАТУ - повідомлення (ТІЛЬКИ БД, JSON файли видалено)
# ============================================

# Порожні словники — дані завантажуються з БД при старті
stats_data = {}

def save_stats():
    """Зберігає статистику в БД (використовується при ініціалізації)"""
    try:
        from db import save_stats_batch
        save_stats_batch(stats_data)
    except Exception as e:
        logger.error(f"❌ Помилка збереження статистики: {e}")

def add_message(chat_id, user_id, username):
    """Додає повідомлення до статистики (зберігається в БД одразу)"""
    with stats_lock:
        key = f"{chat_id}_{user_id}"
        now = int(time.time())
        if key not in stats_data:
            stats_data[key] = {
                'user_id': user_id,
                'chat_id': chat_id,
                'username': username,
                'count': 0,
                'first_message': now,
                'last_message': now
            }
        stats_data[key]['count'] += 1
        stats_data[key]['last_message'] = now
        stats_data[key]['username'] = username
        # Зберігаємо в БД одразу
        save_stats_record(key, user_id, chat_id, username,
                         stats_data[key]['count'], stats_data[key]['first_message'], now)

def get_chat_stats(chat_id):
    """Отримує статистику чату"""
    chat_stats = []
    for key, data in stats_data.items():
        if data.get('chat_id') == chat_id:
            chat_stats.append(data)
    return sorted(chat_stats, key=lambda x: x['count'], reverse=True)

# ============================================
# ПОПЕРЕДЖЕННЯ - warn система (ТІЛЬКИ БД, JSON файли видалено)
# ============================================

# Порожні словники — дані завантажуються з БД при старті
warns_data = {}

def save_warns():
    """Зберігає попередження в БД (використовується при ініціалізації)"""
    try:
        from db import save_warns_batch
        save_warns_batch(warns_data)
    except Exception as e:
        logger.error(f"❌ Помилка збереження попереджень: {e}")

def add_warn(chat_id, user_id, username, reason):
    """Додає попередження (зберігається в БД одразу)"""
    with warns_lock:
        key = f"{chat_id}_{user_id}"
        if key not in warns_data:
            warns_data[key] = {
                'user_id': user_id,
                'chat_id': chat_id,
                'username': username,
                'warns': [],
                'banned': False
            }

        warns_data[key]['warns'].append({
            'reason': reason,
            'time': int(time.time()),
            'by': 'admin'
        })
        count = len(warns_data[key]['warns'])
        # Зберігаємо в БД одразу
        save_warns_record(key, user_id, chat_id, username,
                         warns_data[key]['warns'], warns_data[key]['banned'])
    return count

def get_warns(chat_id, user_id):
    """Отримує попередження користувача"""
    key = f"{chat_id}_{user_id}"
    if key not in warns_data:
        return []
    return warns_data[key]['warns']

def clear_warns(chat_id, user_id):
    """Очищає попередження (зберігається в БД одразу)"""
    with warns_lock:
        key = f"{chat_id}_{user_id}"
        if key in warns_data:
            warns_data[key]['warns'] = []
            save_warns_record(key, user_id, chat_id, warns_data[key]['username'],
                             [], warns_data[key]['banned'])

def is_banned(chat_id, user_id):
    """Перевіряє чи забанений"""
    key = f"{chat_id}_{user_id}"
    if key not in warns_data:
        return False
    return warns_data[key].get('banned', False)

def ban_user(chat_id, user_id):
    """Банить користувача (зберігається в БД одразу)"""
    with warns_lock:
        key = f"{chat_id}_{user_id}"
        if key not in warns_data:
            warns_data[key] = {'warns': [], 'banned': False, 'user_id': user_id, 'chat_id': chat_id, 'username': ''}
        warns_data[key]['banned'] = True
        save_warns_record(key, user_id, chat_id, warns_data[key].get('username', ''),
                         warns_data[key]['warns'], True)

def unban_user(chat_id, user_id):
    """Розбанює користувача (зберігається в БД одразу)"""
    with warns_lock:
        key = f"{chat_id}_{user_id}"
        if key in warns_data:
            warns_data[key]['banned'] = False
            save_warns_record(key, user_id, chat_id, warns_data[key].get('username', ''),
                             warns_data[key]['warns'], False)

# ============================================
# СПАМ КОНТРОЛЬ (ТІЛЬКИ БД, JSON файли видалено)
# ============================================

# Порожні словники — дані завантажуються з БД при старті
spam_data = {}

def save_spam():
    """Зберігає спам дані в БД (використовується при ініціалізації)"""
    try:
        from db import save_spam_batch
        save_spam_batch(spam_data)
    except Exception as e:
        logger.error(f"❌ Помилка збереження спаму: {e}")

def check_spam(chat_id, user_id):
    """Перевіряє на спам (5 повідомлень за 10 секунд)"""
    with spam_lock:
        key = f"{chat_id}_{user_id}"
        now = int(time.time())

        if key not in spam_data:
            spam_data[key] = {'messages': [], 'muted': False, 'mute_until': 0, 'notified': False}

        # Очищаємо старі повідомлення (старше 10 сек)
        spam_data[key]['messages'] = [t for t in spam_data[key]['messages'] if now - t < 10]
        spam_data[key]['messages'].append(now)

        # Якщо більше 5 повідомлень за 10 сек і ще не замучений
        if len(spam_data[key]['messages']) >= 5 and not spam_data[key].get('muted'):
            spam_data[key]['muted'] = True
            spam_data[key]['mute_until'] = now + 60  # Мут на 1 хвилину
            spam_data[key]['notified'] = False  # Скидаємо прапорець сповіщення
            # Зберігаємо в БД одразу
            save_spam_record(key, spam_data[key]['messages'], True, now + 60)
            return True

        # Періодичне збереження (кожні 10 повідомлень)
        if len(spam_data[key]['messages']) % 5 == 0:
            save_spam_record(key, spam_data[key]['messages'],
                           spam_data[key].get('muted', False),
                           spam_data[key].get('mute_until', 0))
    return False

def is_spam_muted(chat_id, user_id):
    """Перевіряє чи замучений за спам"""
    with spam_lock:
        key = f"{chat_id}_{user_id}"
        if key not in spam_data:
            return False, 0

        now = int(time.time())
        if spam_data[key].get('muted') and now < spam_data[key].get('mute_until', 0):
            return True, int(spam_data[key]['mute_until'] - now)

        # Знімаємо мут і зберігаємо в БД
        if spam_data[key].get('muted'):
            spam_data[key]['muted'] = False
            spam_data[key]['mute_until'] = 0
            save_spam_record(key, spam_data[key].get('messages', []), False, 0)

    return False, 0

# ============================================
# ДУЕЛІ ХРЯКІВ
# ============================================

# Дуелі тепер зберігаються тільки в БД (JSON файли видалено)
# Історія дуелей — у team_duels таблиці
duels_data = {}  # Тільки для короткочасних активних дуелей

# save_duels() видалено — дуелі зберігаються в БД автоматично

def create_duel(chat_id, challenger_id, challenger_hryak):
    """Створює дуель (зберігається тільки в пам'яті — короткочасні дані)"""
    duel_id = f"{chat_id}_{challenger_id}_{int(time.time())}"
    duels_data[duel_id] = {
        'chat_id': chat_id,
        'challenger_id': challenger_id,
        'challenger_hryak': challenger_hryak,
        'opponent_id': None,
        'opponent_hryak': None,
        'status': 'waiting',  # waiting, accepted, finished
        'message_id': None,
        'created_at': int(time.time())
    }
    # save_duels() видалено — дуелі короткочасні, зберігаються в team_duels таблиці БД
    return duel_id

def calculate_duel_result(hryak1, hryak2, user1_id=None, user2_id=None, chat_id=None):
    """Розраховує результат дуелі з урахуванням бонусів скінів"""
    # Масса впливає на силу (60%)
    mass_factor1 = hryak1['weight'] * 0.6
    mass_factor2 = hryak2['weight'] * 0.6

    # Проворність - рандом + досвід (40%)
    agility1 = random.randint(1, 20) + (hryak1['feed_count'] * 0.1)
    agility2 = random.randint(1, 20) + (hryak2['feed_count'] * 0.1)

    # 💪 Тренажер: +10% до проворності на 24 год
    if user1_id and chat_id:
        agility1 *= 1 + get_buff(user1_id, chat_id, 'agility') / 100
    if user2_id and chat_id:
        agility2 *= 1 + get_buff(user2_id, chat_id, 'agility') / 100

    power1 = mass_factor1 + agility1
    power2 = mass_factor2 + agility2

    # 💪 Прокачка «М'язи»: +3% сили за рівень
    if user1_id and chat_id:
        power1 *= upgrades.duel_multiplier(user1_id, chat_id)
    if user2_id and chat_id:
        power2 *= upgrades.duel_multiplier(user2_id, chat_id)

    # Отримуємо бонуси удачі від скінів (впливають на шанс крита)
    luck1 = 0
    luck2 = 0
    if user1_id and chat_id:
        luck1 = get_skin_bonus(user1_id, chat_id, 'luck_bonus')  # уже з all_bonus
    if user2_id and chat_id:
        luck2 = get_skin_bonus(user2_id, chat_id, 'luck_bonus')  # уже з all_bonus

    # Критичний удар (10% + бонус удачі, кожен % удачі = +0.5% крита)
    crit_chance1 = 0.1 + (luck1 * 0.5 / 100)
    crit_chance2 = 0.1 + (luck2 * 0.5 / 100)
    # 🍀 Підкова: +5% до шансу криту на 24 год
    if user1_id and chat_id:
        crit_chance1 += get_buff(user1_id, chat_id, 'luck') / 100
    if user2_id and chat_id:
        crit_chance2 += get_buff(user2_id, chat_id, 'luck') / 100
    
    crit1 = random.random() < crit_chance1
    crit2 = random.random() < crit_chance2

    if crit1:
        power1 *= 2
    if crit2:
        power2 *= 2

    # Нокаут (5% шанс для слабшого)
    knockout = False
    if random.random() < 0.05:
        knockout = True

    return {
        'power1': power1,
        'power2': power2,
        'crit1': crit1,
        'crit2': crit2,
        'knockout': knockout,
        'winner': 1 if power1 > power2 else (2 if power2 > power1 else 0)
    }
# ============================================
# ХРЯКИ (ТІЛЬКИ БД, JSON файли видалено)
# ============================================
# Предмети-бафи для дуелей: (баф, значення, тривалість, текст після /use)
BUFF_ITEMS = {
    'trainer': ('agility', 10, 86400, "💪 **Тренажер використано!**\n\nПроворність у дуелях +10% на 24 години."),
    'lucky_charm': ('luck', 5, 86400, "🍀 **Підкову використано!**\n\nШанс критичного удару в дуелях +5% на 24 години."),
    'shield': ('shield', 10, 30 * 86400, "🛡️ **Щит одягнено!**\n\nНаступна програна дуель забере на 10% ваги менше."),
}
EVENT_ONLY_RARITY = 'event'  # скіни за івент, у продаж не йдуть
STARS_ONLY_RARITY = 'stars'  # скіни лише за зірки Telegram (/stars)
NOT_FOR_COINS = (EVENT_ONLY_RARITY, STARS_ONLY_RARITY)


def skin_price_text(skin):
    """Ціна скіна для гравця: монети, івент або зірки."""
    if skin.get('rarity') == EVENT_ONLY_RARITY:
        return "лише за новорічний івент ❄️"
    if skin.get('rarity') == STARS_ONLY_RARITY:
        return "лише за зірки ⭐ (/stars)"
    return f"{skin['price']} монет"
hryaky_data = {}  # Порожній словник — дані завантажуються з БД при старті

def save_hryak(hryak):
    """Зберігає в БД лише цього хряка (а не всіх зі старого кешу)."""
    key = f"{hryak['chat_id']}_{hryak['user_id']}"
    try:
        with hryak_lock:
            hryaky_data[key] = hryak
        save_hryak_to_db(key, hryak)
    except Exception as e:
        logger.error(f"❌ Помилка збереження хряка {key}: {e}")

def get_hryak(user_id, chat_id):
    """Отримує хряка користувача"""
    key = f"{chat_id}_{user_id}"
    hryak = get_hryak_from_db(key)
    if hryak:
        logger.debug(f"🐗 Знайдено хряка для {key}: {hryak['name']}")
        # Зберігаємо в кеш
        hryaky_data[key] = hryak
    else:
        logger.debug(f"❌ Не знайдено хряка для {key}")
    return hryak

def create_hryak(user_id, chat_id, username):
    """Створює нового хряка"""
    key = f"{chat_id}_{user_id}"
    weight = random.randint(1, 20)
    hryak = {
        'user_id': user_id,
        'chat_id': chat_id,
        'username': username,
        'name': 'Безіменний Хряк',
        'weight': weight,
        'last_feed': 0,
        'feed_count': 0,
        'max_weight': weight,
        'created_at': int(time.time())
    }
    # Зберігаємо в БД
    save_hryak_to_db(key, hryak)
    # Додаємо в кеш
    hryaky_data[key] = hryak

    # Додаємо класичний скін (name='classic')
    try:
        # Get classic skin ID by name
        classic_skin = get_skin_by_name('classic')
        if classic_skin:
            buy_skin(user_id, chat_id, classic_skin['id'])
            logger.info(f"✅ Додано класичний скін (id={classic_skin['id']}) для {key}")
        else:
            logger.error(f"❌ Класичний скін не знайдений в базі!")
    except Exception as e:
        logger.error(f"❌ Помилка додавання скіну: {e}")

    # Створюємо базові гени для нового хряка
    try:
        # Визначаємо випадковий колір на основі ймовірностей
        rand = random.random() * 100
        cumulative = 0
        color_type = 'normal'
        for color, data in COLOR_TYPES.items():
            cumulative += data['chance']
            if rand <= cumulative:
                color_type = color
                break
        
        create_hryak_genes(user_id, chat_id, gene_rarity='C', bonus_type=None, bonus_value=0, color_type=color_type)
        logger.info(f"✅ Створено гени для {key}, колір={color_type}")
    except Exception as e:
        logger.error(f"❌ Помилка створення генів: {e}")

    logger.info(f"✅ Створено хряка: {key}, вага={weight}")
    return hryak

def grow_hryak(message):
    """Отримати хряка для вирощування"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    username = f"@{message.from_user.username}" if message.from_user.username else message.from_user.first_name

    logger.info(f"🐷 /grow: chat_id={chat_id}, user_id={user_id}, username={username}")

    try:
        hryak = get_hryak(user_id, chat_id)

        if hryak:
            # Екрануємо спеціальні символи в імені хряка
            hryak_name = escape_markdown(hryak['name'])
            text = f"""🐷 **Вже маєш хряка!**

Ім'я: {hryak_name}
Вага: {hryak['weight']} кг
Нагодовано: {hryak['feed_count']} разів

Використовуй /feed щоб нагодувати!"""
        else:
            # Створюємо нового хряка
            hryak = create_hryak(user_id, chat_id, username)
            # Екрануємо спеціальні символи в імені хряка
            hryak_name = escape_markdown(hryak['name'])
            text = f"""🎉 **Ти отримав хряка!**

🐷 {hryak_name}
⚖️ Вага: {hryak['weight']} кг

Тепер ти можеш його годувати раз на 12 годин командою /feed
Вирости найбільшого хряка в чаті!

🎁 Тобі додано класичний скін 🐷!"""

        bot.reply_to(message, text, parse_mode="Markdown")
        logger.info(f"✅ /grow успішно для {user_id}")
    except Exception as e:
        logger.error(f"❌ Помилка /grow: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")

def feed_hryak(user_id, chat_id):
    """Годує хряка (раз на 12 годин або рідше з «Годівницею»).

    Кулдаун забирається одним запитом до БД, тож два швидкі натискання
    не нагодують двічі, а вага змінюється відносно справжньої ваги в БД."""
    key = f"{chat_id}_{user_id}"
    now = int(time.time())

    up_levels = upgrades.get_levels(user_id, chat_id)
    cooldown = upgrades.feed_cooldown(user_id, chat_id, up_levels)

    claimed = _db.claim_feed(key, now, cooldown)
    if not claimed:
        hryak = get_hryak(user_id, chat_id)
        if not hryak:
            return None, "У тебе ще немає хряка! Введи /grow щоб отримати."
        left = feed_reminders.time_left_text(max(1, cooldown - (now - (hryak['last_feed'] or 0))))
        logger.info(f"⏳ Ще рано для {key}, залишилось {left}")
        if cooldown == 43200:
            return None, f"Ще рано! Годувати можна раз на 12 годин. Залишилось {left}."
        return None, f"Ще рано! З твоєю годівницею годувати можна раз на {cooldown // 3600} год. Залишилось {left}."

    weight_before, feed_count = claimed

    # Зміна ваги (від -10 до +30 кг), прокачка «Шлунок» і «Апетит» зсувають межі
    low, high = upgrades.feed_range(up_levels)
    change = random.randint(low, high)

    # Бонуси від скіну застосовуються до всіх змін ваги
    total_bonus = get_skin_bonus(user_id, chat_id, 'weight_bonus')  # уже з all_bonus
    if total_bonus > 0:
        bonus = int(abs(change) * total_bonus / 100)
        if change > 0:
            change += bonus
        else:
            change = min(0, change + bonus)

    # Баф для @terchizz - кращі шанси на набір ваги
    if user_id == 1044325356:  # terchizz user ID
        change = random.randint(max(-5, low), high + 5)

    res = _db.add_hryak_weight(key, change)
    if res:
        old_weight, new_weight = res
    else:
        old_weight, new_weight = weight_before, max(1, weight_before + change)

    hryak = get_hryak(user_id, chat_id) or {
        'user_id': user_id, 'chat_id': chat_id, 'name': 'Хряк', 'weight': new_weight,
        'max_weight': new_weight, 'feed_count': feed_count, 'last_feed': now,
    }

    referral_reward_after_feed(user_id, chat_id)
    bonus_coins = upgrades.feed_bonus_coins(up_levels)
    if bonus_coins:
        add_coins(user_id, chat_id, bonus_coins, apply_skin_bonus=False)

    result = {
        'old_weight': old_weight,
        'new_weight': new_weight,
        'change': new_weight - old_weight,
        'feed_count': feed_count,
        'hryak': hryak,
        'bonus_coins': bonus_coins,
        'up_levels': up_levels,
    }
    logger.info(f"✅ Нагодовано {key}: {old_weight} → {new_weight} кг ({change:+d})")
    return result, None


def chat_player_count(chat_id):
    """Скільки різних гравців з хряками в чаті (з кешу)."""
    with hryak_lock:
        return len({h.get('user_id') for h in hryaky_data.values() if h.get('chat_id') == chat_id})


CHAT_QUEST_KG_PER_PLAYER = 150
CHAT_QUEST_REWARD = "🍎 вітаміни ×3"


def chat_quest_target(chat_id):
    return CHAT_QUEST_KG_PER_PLAYER * max(2, chat_player_count(chat_id))


def chat_quest_after_feed(chat_id, gain):
    """Набрані кілограми йдуть у спільну ціль чату. Коли ціль досягнута, кожен гравець чату
    отримує нагороду один раз за тиждень. Повертає рядки для повідомлення."""
    if chat_id >= 0 or gain <= 0:
        return []
    try:
        if not _db.chat_week_add(chat_id, gain, chat_quest_target(chat_id)):
            return []
        players = _db.chat_players(chat_id)
        for uid, _name in players:
            add_to_inventory(uid, chat_id, 'vitamins', 3)
        return [f"🤝 Квест чату на тиждень виконано! Кожен з {len(players)} гравців отримав {CHAT_QUEST_REWARD}"]
    except Exception as e:
        logger.error(f"❌ chat_quest_after_feed: {e}")
        return []


@bot.message_handler(commands=['chatquest'])
def chat_quest_cmd(message):
    try:
        if message.chat.type not in ('group', 'supergroup'):
            bot.reply_to(message, "🤝 Квест чату працює в групі.")
            return
        kg, done = _db.chat_week_get(message.chat.id)
        target = chat_quest_target(message.chat.id)
        status = "✅ Виконано! Нагороду вже отримали всі гравці." if done else f"📊 {min(kg, target)}/{target} кг"
        bot.reply_to(message, "🤝 **Квест чату на тиждень**\n\n"
                     f"Разом наберіть хрякам {target} кг за тиждень ({CHAT_QUEST_KG_PER_PLAYER} кг на кожного гравця).\n"
                     f"Нагорода кожному: {CHAT_QUEST_REWARD}\n\n{status}\n\nНовий квест щопонеділка.",
                     parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ /chatquest: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося показати квест чату.")


def after_feed(user_id, chat_id, result):
    """Усе, що стається після будь-якого годування (у чаті, з меню, у веб-застосунку):
    досягнення, квести, сніжинки, пригода. Повертає рядки для повідомлення (Markdown)."""
    lines = []
    actual_change = result['new_weight'] - result['old_weight']
    lines += chat_quest_after_feed(chat_id, actual_change)
    season_after_feed(user_id, chat_id, actual_change)

    # Досягнення (кожне видається один раз)
    try:
        hryak = get_hryak(user_id, chat_id)
        if hryak:
            changed = False
            if actual_change < 0 and not hryak.get('has_lost_weight'):
                hryak['has_lost_weight'] = True
                changed = True
            if actual_change >= 20:
                hryak['max_gain'] = max(hryak.get('max_gain', 0) or 0, actual_change)
                hryak['max_gains_20'] = (hryak.get('max_gains_20', 0) or 0) + 1
                changed = True
            if kyiv_now().day == 1 and not hryak.get('fed_on_1st'):
                hryak['fed_on_1st'] = True
                changed = True
            if changed:
                save_hryak(hryak)
            lines += check_achievements(user_id, chat_id, srcs=('h',), hryak=hryak)
    except Exception as e:
        logger.error(f"❌ after_feed досягнення: {e}")

    # Квести
    try:
        q = []
        q += quest_event(user_id, chat_id, 'feed_3_times')
        q += quest_event(user_id, chat_id, 'feed_1')
        if actual_change >= 20:
            q += quest_event(user_id, chat_id, 'gain_20kg')
        if actual_change <= -10:
            q += quest_event(user_id, chat_id, 'lose_10kg')
        if chat_player_count(chat_id) >= 3:
            q += quest_event(user_id, chat_id, 'feed_friends')
        lines += q
    except Exception as e:
        logger.error(f"❌ after_feed квести: {e}")

    # 🐰 Великдень / 🎄 Різдво - годування дає яйця/сніжинки
    add_event_progress(user_id, chat_id, 'easter', 1)
    check_event_random_drop(user_id, chat_id, 'easter', 'годування хряка')
    add_event_progress(user_id, chat_id, 'christmas', 1)
    check_event_random_drop(user_id, chat_id, 'christmas', 'годування хряка')

    # 🎲 Випадкова пригода (~7%)
    adventure = feed_events.roll(chance=upgrades.adventure_chance(result.get('up_levels') or {}))
    if adventure:
        adv_text, adv_kg, adv_coins, adv_flakes = adventure
        effects = []
        if adv_kg:
            if _db.add_hryak_weight(f"{chat_id}_{user_id}", adv_kg):
                effects.append(f"{adv_kg:+d} кг")
        if adv_coins:
            add_coins(user_id, chat_id, adv_coins, apply_skin_bonus=False)
            effects.append(f"+{adv_coins} монет")
        if adv_flakes and christmas_event():
            add_event_progress(user_id, chat_id, 'christmas', adv_flakes)
            effects.append(f"+{adv_flakes} ❄️")
        lines.append(f"🎲 **Пригода!** {adv_text}" + (f" ({', '.join(effects)})" if effects else ""))
    return lines


def feed_full(user_id, chat_id):
    """Годування з нагородою і всім, що після нього. Повертає (text_markdown, error, result, extra_lines)."""
    result, error = feed_hryak(user_id, chat_id)
    if error:
        return None, error, None, []
    actual_change = result['new_weight'] - result['old_weight']
    add_coins(user_id, chat_id, 5)
    add_xp(user_id, chat_id, 2)
    if actual_change > 0:
        emoji, title, text_change = "📈", "**Хряк наївся!**", f"+{actual_change} кг"
    elif actual_change < 0:
        emoji, title, text_change = "📉", "**Хряк схуд!**", f"{actual_change} кг"
    else:
        emoji, title, text_change = "➡️", "**Вага не змінилась!**", "0 кг"
    hryak_name = escape_markdown(result['hryak'].get('name', 'Хряк'))
    text = f"""{emoji} {title}

Вага: {result['old_weight']} → {result['new_weight']} кг ({text_change})
Всього нагодовано: {result['feed_count']} разів
💰 Нагорода: +5 монет, +2 XP{wallet_line(result)}

🐷 {hryak_name}"""
    extra = after_feed(user_id, chat_id, result)
    if extra:
        text += "\n\n" + "\n\n".join(extra)
    if result.get('feed_count') in (1, 10):
        try:
            if referrals.stats(user_id)[0] == 0:
                text += "\n\n🎁 Запроси друга: коли він погодує свого хряка в 3 різні дні, ви обидва отримаєте вітаміни й монети. /invite"
        except Exception:
            pass
    return text, None, result, extra

# ============================================
# ⚡ КІЛЬКА ЕНЕРГЕТИКІВ / ГОДУВАНЬ ЗА РАЗ
# ============================================
# Енергетик знімає кулдаун годування. Тут n енергетиків = n годувань одразу,
# з тими самими правилами й нагородами, що й n годувань по одному (не більше).
ENERGY_ITEM = 'energy'
ENERGY_PACKS = (1, 5, 10, 25)
FEED_BULK_MAX = 1000
_bulk_feed_locks = {}
_bulk_feed_locks_guard = threading.Lock()


def _bulk_feed_lock(key):
    with _bulk_feed_locks_guard:
        if len(_bulk_feed_locks) > 5000:
            _bulk_feed_locks.clear()
        return _bulk_feed_locks.setdefault(key, threading.Lock())


def energy_count(user_id, chat_id):
    try:
        return _db.count_usable_item(user_id, chat_id, ENERGY_ITEM)
    except Exception as e:
        logger.error(f"❌ energy_count: {e}")
        return 0


def _feed_change(user_id, low, high, skin_bonus):
    """Зміна ваги за одне годування (та сама формула, що й у feed_hryak)."""
    change = random.randint(low, high)
    if skin_bonus > 0:
        bonus = int(abs(change) * skin_bonus / 100)
        change = change + bonus if change > 0 else min(0, change + bonus)
    if user_id == 1044325356:  # terchizz
        change = random.randint(max(-5, low), high + 5)
    return change


def _with_skin_bonus(amount, bonus):
    return amount + int(amount * bonus / 100) if bonus > 0 and amount > 0 else amount


def _event_drops(user_id, chat_id, event_type, n):
    """n разів шанс 10% знайти предмет івенту (як check_event_random_drop), одним записом.
    Повертає кількість знахідок."""
    try:
        now = int(time.time())
        for event in get_all_events():
            if event['is_active'] and event['start_date'] <= now <= event['end_date'] and event['event_type'] == event_type:
                found = sum(1 for _ in range(n) if random.random() < 0.10)
                if found:
                    update_event_progress(user_id, event['id'], chat_id, found)
                return found
    except Exception as e:
        logger.error(f"❌ _event_drops: {e}")
    return 0


def feed_bulk(user_id, chat_id, energy=None, times=None):
    """Кілька годувань за раз.
    times: скільки разів нагодувати (перше безкоштовне, якщо кулдаун уже минув, решта енергетиками);
    energy: скільки енергетиків використати (і безкоштовне годування зверху, якщо вже можна).
    Повертає (result, error). result: fed, free, energy_used, energy_left, old_weight, new_weight,
    best, worst, coins, xp, extra (рядки Markdown)."""
    key = f"{chat_id}_{user_id}"
    if not get_hryak(user_id, chat_id):
        return None, "У тебе ще немає хряка! Введи /grow щоб отримати."
    up_levels = upgrades.get_levels(user_id, chat_id)
    cooldown = upgrades.feed_cooldown(user_id, chat_id, up_levels)

    with _bulk_feed_lock(key):
        now = int(time.time())
        free = _db.claim_feed(key, now, cooldown) is not None
        if times is not None:
            want = int(times) - (1 if free else 0)
        else:
            want = int(energy or 0)
        want = max(0, min(want, FEED_BULK_MAX))
        used, left = _db.take_items(user_id, chat_id, ENERGY_ITEM, want) if want else (0, energy_count(user_id, chat_id))
        if used:
            if not _db.add_feeds(key, used, now):
                # хряка не стало між перевірками: повертаємо енергетики
                _db.add_to_inventory(user_id, chat_id, ENERGY_ITEM, used)
                return None, "У тебе ще немає хряка! Введи /grow щоб отримати."
    n = (1 if free else 0) + used
    if n == 0:
        hryak = get_hryak(user_id, chat_id) or {}
        wait = feed_reminders.time_left_text(max(1, cooldown - (now - (hryak.get('last_feed') or 0))))
        return None, f"Ще рано! Наступне годування через {wait}, а енергетиків у тебе немає. Купити: /buy energy 10"

    # Вага: кожне годування по черзі, пригоди (~7%) одразу після свого годування
    low, high = upgrades.feed_range(up_levels)
    w_bonus = get_skin_bonus(user_id, chat_id, 'weight_bonus')
    steps, is_feed = [], []
    adv_count, adv_coins, adv_flakes, adv_texts = 0, 0, 0, []
    xmas = christmas_event()
    for _ in range(n):
        steps.append(_feed_change(user_id, low, high, w_bonus))
        is_feed.append(True)
        adventure = feed_events.roll(chance=upgrades.adventure_chance(up_levels))
        if adventure:
            adv_text, adv_kg, a_coins, a_flakes = adventure
            adv_count += 1
            if len(adv_texts) < 3:
                adv_texts.append(adv_text)
            if adv_kg:
                steps.append(adv_kg)
                is_feed.append(False)
            adv_coins += a_coins or 0
            if a_flakes and xmas:
                adv_flakes += a_flakes
    res = _db.apply_weight_steps(key, steps)
    if not res:
        return None, "Не вдалося нагодувати, спробуй ще раз."
    old_weight, new_weight, actual = res
    feed_changes = [d for d, f in zip(actual, is_feed) if f]
    adv_kg_total = sum(d for d, f in zip(actual, is_feed) if not f)

    # Нагороди: як n разів по +5 монет і +2 XP (бонус скіна рахується на кожне годування окремо)
    coins = n * _with_skin_bonus(5, get_skin_bonus(user_id, chat_id, 'coin_bonus'))
    xp = n * _with_skin_bonus(2, get_skin_bonus(user_id, chat_id, 'xp_bonus'))
    wallet = n * (upgrades.feed_bonus_coins(up_levels) or 0)
    add_coins(user_id, chat_id, coins + wallet + adv_coins, apply_skin_bonus=False)
    add_xp(user_id, chat_id, xp, apply_skin_bonus=False)
    referral_reward_after_feed(user_id, chat_id)

    extra = []
    # Досягнення
    try:
        hryak = get_hryak(user_id, chat_id)
        if hryak:
            changed = False
            if min(feed_changes) < 0 and not hryak.get('has_lost_weight'):
                hryak['has_lost_weight'] = True
                changed = True
            big = [c for c in feed_changes if c >= 20]
            if big:
                hryak['max_gain'] = max(hryak.get('max_gain', 0) or 0, max(big))
                hryak['max_gains_20'] = (hryak.get('max_gains_20', 0) or 0) + len(big)
                changed = True
            if kyiv_now().day == 1 and not hryak.get('fed_on_1st'):
                hryak['fed_on_1st'] = True
                changed = True
            if changed:
                save_hryak(hryak)
            extra += check_achievements(user_id, chat_id, srcs=('h',), hryak=hryak)
    except Exception as e:
        logger.error(f"❌ feed_bulk досягнення: {e}")
    # Квести
    try:
        extra += quest_event(user_id, chat_id, 'feed_3_times', n)
        extra += quest_event(user_id, chat_id, 'feed_1', n)
        g20 = sum(1 for c in feed_changes if c >= 20)
        l10 = sum(1 for c in feed_changes if c <= -10)
        if g20:
            extra += quest_event(user_id, chat_id, 'gain_20kg', g20)
        if l10:
            extra += quest_event(user_id, chat_id, 'lose_10kg', l10)
        if chat_player_count(chat_id) >= 3:
            extra += quest_event(user_id, chat_id, 'feed_friends', n)
    except Exception as e:
        logger.error(f"❌ feed_bulk квести: {e}")
    # Івенти: сніжинки/яйця за кожне годування + випадкові знахідки
    add_event_progress(user_id, chat_id, 'easter', n)
    add_event_progress(user_id, chat_id, 'christmas', n)
    found = _event_drops(user_id, chat_id, 'christmas', n) + _event_drops(user_id, chat_id, 'easter', n)
    if adv_flakes:
        add_event_progress(user_id, chat_id, 'christmas', adv_flakes)
    if found:
        extra.append(f"🎁 Знахідки під час годування: +{found} до прогресу івенту")
    if adv_count:
        effects = []
        if adv_kg_total:
            effects.append(f"{adv_kg_total:+d} кг")
        if adv_coins:
            effects.append(f"+{adv_coins} монет")
        if adv_flakes:
            effects.append(f"+{adv_flakes} ❄️")
        line = f"🎲 **Пригоди: {adv_count}**" + (f" ({', '.join(effects)})" if effects else "")
        line += "".join(f"\n• {t}" for t in adv_texts)
        extra.append(line)

    result = {
        'fed': n, 'free': free, 'energy_used': used, 'energy_left': left,
        'old_weight': old_weight, 'new_weight': new_weight,
        'best': max(feed_changes), 'worst': min(feed_changes),
        'coins': coins, 'wallet': wallet, 'xp': xp, 'extra': extra,
        'feed_count': (get_hryak(user_id, chat_id) or {}).get('feed_count', 0),
    }
    logger.info(f"⚡ Годування пачкою {key}: {n} разів (енергетиків {used}, безкоштовне {free}), "
                f"{old_weight} → {new_weight} кг")
    return result, None


def feed_bulk_text(result, user_id, chat_id):
    """Текст (Markdown) про кілька годувань."""
    r = result
    diff = r['new_weight'] - r['old_weight']
    emoji = "📈" if diff > 0 else ("📉" if diff < 0 else "➡️")
    hryak = get_hryak(user_id, chat_id) or {}
    lines = [f"{emoji} **Хряка нагодовано {r['fed']} разів!**", ""]
    if r['energy_used']:
        used_line = f"⚡ Використано енергетиків: {r['energy_used']}"
        if r['free']:
            used_line += " (+1 звичайне годування)"
        lines.append(used_line + f". Залишилось: {r['energy_left']}")
    lines.append(f"Вага: {r['old_weight']} → {r['new_weight']} кг ({diff:+d} кг)")
    if r['fed'] > 1:
        lines.append(f"Найкраще годування: {r['best']:+d} кг, найгірше: {r['worst']:+d} кг")
    lines.append(f"Всього нагодовано: {r['feed_count']} разів")
    lines.append(f"💰 Нагорода: +{r['coins']} монет, +{r['xp']} XP")
    if r['wallet']:
        lines.append(f"💰 Скарбничка: +{r['wallet']} монет")
    lines += ["", f"🐷 {escape_md_legacy(hryak.get('name', 'Хряк'))}"]
    text = "\n".join(lines)
    if r['extra']:
        text += "\n\n" + "\n\n".join(r['extra'])
    return text


def energy_markup(user_id, have, remind=False):
    """Кнопки «⚡ ×1 / ×5 / ×10 / ×25 / Всі»: скільки енергетиків використати (кожен = годування)."""
    kb = types.InlineKeyboardMarkup(row_width=4)
    if have > 0:
        btns = [types.InlineKeyboardButton(f"⚡ ×{k}", callback_data=f"en:{user_id}:{k}") for k in ENERGY_PACKS if k <= have]
        kb.add(*btns)
        if have > 1 and have not in ENERGY_PACKS:
            kb.add(types.InlineKeyboardButton(f"⚡ Всі: ×{have}", callback_data=f"enall:{user_id}"))
    if remind:
        kb.add(types.InlineKeyboardButton(feed_reminders.BUTTON_TEXT, callback_data=feed_reminders.CALLBACK_DATA))
    return kb


def energy_prompt(have):
    return (f"⚡ У тебе енергетиків: {have}. Кожен одразу годує хряка ще раз.\n"
            f"Обери, скільки використати, або напиши /feed 10")


def parse_qty_arg(text, allow_all=True):
    """'/feed 10', '/feed x10', '/use energy 10', '/feed всі' -> число, 'all' або None."""
    for p in (text or '').split()[1:]:
        raw = p.lower().lstrip('x×х*')
        if raw.isdigit():
            return int(raw)
        if allow_all and raw in ('all', 'max', 'всі', 'все', 'усі', 'уся', 'вся', 'макс'):
            return 'all'
    return None


def run_energy(message_or_call, user_id, chat_id, qty, mode='energy'):
    """Спільне для /feed N, /use energy N і кнопок: годує пачкою й повертає (text, markup, ok)."""
    if qty == 'all':
        have = energy_count(user_id, chat_id)
        result, error = feed_bulk(user_id, chat_id, energy=have)
    elif mode == 'times':
        result, error = feed_bulk(user_id, chat_id, times=qty)
    else:
        result, error = feed_bulk(user_id, chat_id, energy=qty)
    if error:
        icon = "⏳" if error.startswith("Ще рано!") else "❌"
        remind = error.startswith("Ще рано!")
        return f"{icon} {error}", (feed_reminders.markup() if remind else None), False
    text = feed_bulk_text(result, user_id, chat_id)
    wanted = None
    if mode == 'times' and isinstance(qty, int):
        wanted = qty
    elif mode == 'energy' and isinstance(qty, int):
        wanted = qty + (1 if result['free'] else 0)
    if wanted and result['fed'] < wanted:
        text += f"\n\nℹ️ Хотів {wanted}, але енергетиків вистачило лише на {result['fed']}. Купити ще: /buy energy 10"
    kb = None
    if result['energy_left'] > 0:
        text += "\n\n" + energy_prompt(result['energy_left'])
        kb = energy_markup(user_id, result['energy_left'])
    return text, kb, True


# ============================================
# КАЗИНО - РУЛЕТКА
# ============================================
ROULETTE_HELP = """❌ Приклад: /roulette 10 red
Варіанти:
• red / black — x2
• green — x14 (лише число 0)
• even / odd — x2
• over / under — x2 (більше чи менше за 7)
• number 0-14 — x14, наприклад /roulette 10 number 7"""

ROULETTE_ALIASES = {
    'червоне': 'red', 'червоний': 'red', 'красное': 'red', 'красный': 'red', 'r': 'red',
    'чорне': 'black', 'чорний': 'black', 'черное': 'black', 'черный': 'black', 'b': 'black',
    'зелене': 'green', 'зелений': 'green', 'зеленое': 'green', 'зеленый': 'green', 'g': 'green', 'zero': 'green',
}

ROULETTE_NUMBERS = {
    0: 'green',
    1: 'red', 2: 'black', 3: 'red', 4: 'black', 5: 'red', 6: 'black',
    7: 'red', 8: 'black', 9: 'red', 10: 'black', 11: 'red', 12: 'black',
    13: 'red', 14: 'black'
}


# Відповіді для !такні
TAKNI_ANSWERS = [
    "Так",
    "Ні",
    "Звісно так",
    "Звісно ні",
    "Можливо",
    "Навряд чи",
    "Без сумніву так",
    "Ніколи в житті",
    "Швидше так",
    "Швидше ні",
    "Так, бля, сто відсотків",
    "Ні, і не питай більше",
    "Хуй його знає",
    "Зірки кажуть так",
    "Зірки кажуть ні",
    "Хряк хрюкнув двічі, значить так",
    "Хряк відвернувся, значить ні",
    "Так, але ти пошкодуєш",
    "Ні, але ти все одно зробиш",
    "Абсолютно так",
    "Нахуй ні",
    "Спитай пізніше, я їм",
    "Так, якщо заплатиш 100 монет",
    "Ні, бо понеділок",
    "Скоріше так, ніж ні",
    "Скоріше ні, ніж так",
    "Так. Без питань",
    "Ні. Без шансів",
    "Монетка впала ребром, перекидай",
    "Так, і це пиздато",
    "Ні, і це пиздець",
    "Відповідь у твоєму серці. Там написано ні",
    "Подумай ще раз. Так",
    "Мама сказала ні",
    "Без сумніву ні",
]


# ============================================
# КОМАНДИ ГРИ "ВИРОСТИ ХРЯКА"
# ============================================

def grow_reply(user, chat_id):
    """Текст (HTML) і кнопки для /grow: показати наявного хряка або створити нового."""
    user_id = user.id
    username = f"@{user.username}" if user.username else user.first_name
    hryak = get_hryak(user_id, chat_id)
    if hryak:
        text = ("🐷 <b>Твій хряк:</b>\n\n"
                f"Ім'я: {_html_escape(hryak['name'])}\n"
                f"Вага: {hryak['weight']} кг\n"
                f"Максимальна вага: {hryak['max_weight']} кг\n"
                f"Нагодовано разів: {hryak['feed_count']}\n\n"
                "Використовуй /feed щоб нагодувати!")
        return text, None
    hryak = create_hryak(user_id, chat_id, username)
    text = ("🎉 <b>Ти отримав хряка!</b>\n\n"
            f"🐷 {_html_escape(hryak['name'])}\n"
            f"⚖️ Вага: {hryak['weight']} кг\n\n"
            "<b>Що далі:</b>\n"
            "1. Нагодуй його просто зараз: /feed\n"
            "2. Повертайся через 12 годин, бот може нагадати.\n"
            "3. Дай хряку ім'я: /name\n"
            "4. Подивись, хто найважчий у чаті: /hryaketop")
    return text, None


@bot.message_handler(commands=['grow'])
def grow_hryak(message):
    """Отримати хряка для вирощування"""
    logger.info(f"🐷 /grow: chat_id={message.chat.id}, user_id={message.from_user.id}")
    try:
        text, markup = grow_reply(message.from_user, message.chat.id)
        bot.reply_to(message, text, parse_mode="HTML", reply_markup=markup)
        logger.info(f"✅ /grow успішно для {message.from_user.id}")
    except Exception as e:
        logger.error(f"❌ Помилка /grow: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося отримати хряка, спробуй ще раз пізніше.")


@bot.message_handler(commands=['feed'])
def feed_hryak_cmd(message):
    """Нагодувати хряка"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    logger.info(f"🐷 /feed: chat_id={chat_id}, user_id={user_id}")

    try:
        # /feed 10 або /feed всі: кілька годувань за раз (енергетиками)
        qty = parse_qty_arg(message.text)
        if qty == 'all' or (isinstance(qty, int) and qty > 1):
            if isinstance(qty, int) and qty > FEED_BULK_MAX:
                bot.reply_to(message, f"❌ За раз можна нагодувати до {FEED_BULK_MAX} разів.")
                return
            text, kb, _ok = run_energy(message, user_id, chat_id, qty, mode='times')
            bot.reply_to(message, text, parse_mode="Markdown", reply_markup=kb)
            return

        text, error, result, _extra = feed_full(user_id, chat_id)

        if error:
            if error.startswith("Ще рано!"):
                # Не помилка, а звичайний кулдаун: пропонуємо нагадати або використати енергетики
                have = energy_count(user_id, chat_id)
                if have > 0:
                    bot.reply_to(message, f"⏳ {error}\n\n{energy_prompt(have)}",
                                 reply_markup=energy_markup(user_id, have, remind=True))
                else:
                    bot.reply_to(message, f"⏳ {error}", reply_markup=feed_reminders.markup())
            else:
                bot.reply_to(message, f"❌ {error}")
            return

        have = energy_count(user_id, chat_id)
        if have > 0:
            bot.reply_to(message, text + "\n\n" + energy_prompt(have), parse_mode="Markdown",
                         reply_markup=energy_markup(user_id, have))
        else:
            bot.reply_to(message, text, parse_mode="Markdown")
        logger.info(f"✅ /feed успішно для {user_id}")
    except Exception as e:
        logger.error(f"❌ Помилка /feed: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['my'])
def my_hryak(message):
    """Показати свого хряка"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    logger.info(f"🐷 /my: chat_id={chat_id}, user_id={user_id}")

    try:
        hryak = get_hryak(user_id, chat_id)

        if not hryak:
            bot.reply_to(message, "❌ У тебе ще немає хряка! Введи /grow")
            return

        # Час до наступного годування
        now = time.time()
        # Якщо last_feed = 0, значить ще не годував
        if hryak['last_feed'] == 0:
            feed_status = "✅ Можна годувати!"
        else:
            time_left = feed_cd_of(hryak) - (now - hryak['last_feed'])
            if time_left <= 0:
                feed_status = "✅ Можна годувати!"
            else:
                hours = int(time_left / 3600)
                minutes = int((time_left % 3600) / 60)
                feed_status = f"⏳ Ще {hours} год {minutes} хв"

        hryak_name = no_translate(hryak['name'])
        _badge = stars_shop.badge_icon(user_id)
        if _badge:
            hryak_name = f"{hryak_name} {_badge}"

        text = f"""🐷 {hryak_name}

⚖️ Вага: {hryak['weight']} кг
🏆 Максимальна: {hryak['max_weight']} кг
🍽️ Нагодовано: {hryak['feed_count']} разів
🕐 Годування: {feed_status}

/feed - нагодувати (раз на 12 год)
/feed 10 - нагодувати 10 разів енергетиками
/name - змінити ім'я"""

        # 🖼 Картка хряка картинкою; якщо не вийде, шлемо текст як раніше
        if send_pig_card(message, hryak, feed_status):
            return
        bot.reply_to(message, text)
    except Exception as e:
        logger.error(f"❌ Помилка /my: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


def _owner_label(user):
    if getattr(user, 'username', None):
        return f"@{user.username}"
    return ' '.join(x for x in (user.first_name, user.last_name) if x) or ''


def send_pig_card(message, hryak, feed_status):
    """🖼 Картка хряка для /my. True, якщо картинку відправлено."""
    chat_id = message.chat.id
    user_id = message.from_user.id
    try:
        key = f"{chat_id}_{user_id}"
        stats = get_user_stats(user_id, chat_id) or {}
        skin = get_user_equipped_skin(user_id, chat_id)
        rank, total = get_pig_rank(chat_id, hryak['weight'])
        history = get_weight_history(key)
        if not history or history[-1] != int(hryak['weight']):
            history = (history or []) + [int(hryak['weight'])]
        feed_ready = feed_status.startswith('✅')
        data = dict(
            name=hryak['name'], owner=_owner_label(message.from_user),
            chat=message.chat.title if message.chat.type != 'private' else '',
            rank=rank if total and total > 1 else None, total=total,
            weight=int(hryak['weight']), max_weight=int(hryak['max_weight']), feed_count=int(hryak['feed_count']),
            duels_won=int(stats.get('duels_won', 0)), duels_lost=int(stats.get('duels_lost', 0)),
            skin_key=skin['name'] if skin else None, skin_name=skin['display_name'] if skin else None,
            skin_icon=skin['icon'] if skin else None,
            feed_ready=feed_ready, feed_left=feed_status.replace('⏳ Ще ', ''),
            history=history,
        )
        _badge = stars_shop.badge_icon(user_id)
        caption = (f"🐷 {no_translate(hryak['name'])}{' ' + _badge if _badge else ''}\n"
                   f"⚖️ {hryak['weight']} кг · 🕐 {feed_status}\n\n"
                   "/feed - нагодувати (раз на 12 год)\n/feed 10 - нагодувати 10 разів енергетиками\n/name - змінити ім'я")
        markup = None if feed_ready else feed_reminders.markup()
        return visuals.send_card(bot, message, 'pig', data, caption, markup) is not None
    except Exception as e:
        logger.error(f"❌ Картка хряка не вдалася: {e}", exc_info=True)
        return False


@bot.message_handler(commands=['name'])
def name_hryak(message):
    """Змінити ім'я хряка"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    logger.info(f"🐷 /name: chat_id={chat_id}, user_id={user_id}")
    
    try:
        hryak = get_hryak(user_id, chat_id)
        
        if not hryak:
            bot.reply_to(message, "❌ У тебе ще немає хряка! Введи /grow")
            return
        
        # Отримуємо нове ім'я
        parts = message.text.split(maxsplit=1)
        if len(parts) < 2:
            bot.reply_to(message, f"❌ Потрібно ім'я!\nПриклад: /name {hryak['name']}")
            return
        
        new_name = parts[1][:64]  # Макс 64 символи
        hryak['name'] = new_name
        save_hryak(hryak)
        
        bot.reply_to(message, f"✅ Хряка перейменовано на **{escape_md_legacy(new_name)}**", parse_mode="Markdown")
        logger.info(f"✅ /name успішно: {new_name}")
    except Exception as e:
        logger.error(f"❌ Помилка /name: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['hryaketop'])
def top_hryaky(message):
    """Топ хряків чату"""
    chat_id = message.chat.id

    logger.info(f"🐷 /hryaketop: chat_id={chat_id}")

    try:
        # Отримуємо всіх хряків з БД і фільтруємо по chat_id
        chat_hryaky = []
        for key, hryak in hryaky_data.items():
            if hryak.get('chat_id') == chat_id:
                chat_hryaky.append(hryak)

        # Якщо в кеші немає, пробуємо завантажити з БД
        if not chat_hryaky:
            # Завантажуємо всі хряки з БД і фільтруємо
            from db import get_connection
            conn = get_connection()
            if conn:
                cursor = conn.cursor()
                cursor.execute('SELECT key FROM hryaky WHERE chat_id = %s', (chat_id,))
                rows = cursor.fetchall()
                for row in rows:
                    key = row[0]
                    hryak = get_hryak_from_db(key)
                    if hryak:
                        chat_hryaky.append(hryak)
                        hryaky_data[key] = hryak  # Додаємо в кеш
                cursor.close()
                conn.close()

        if not chat_hryaky:
            bot.reply_to(message, "📭 У цьому чаті ще немає хряків!")
            return

        # Сортуємо за вагою
        chat_hryaky.sort(key=lambda x: x['weight'], reverse=True)

        # Беремо топ 10
        top_count = min(10, len(chat_hryaky))

        text = "🏆 ТОП ХРЯКІВ ЧАТУ\n\n"
        emojis = ["🥇", "🥈", "🥉"]

        for i, hryak in enumerate(chat_hryaky[:top_count]):
            if i < 3:
                emoji = emojis[i]
            else:
                emoji = f"{i+1}."

            # Екрануємо спеціальні символи в імені
            name = hryak['name'][:20].replace('_', '\\_').replace('*', '\\*').replace('`', '\\`')
            badge = stars_shop.badge_icon(hryak.get('user_id'))
            text += f"{emoji} {name}{' ' + badge if badge else ''} - {hryak['weight']} кг\n"

        bot.reply_to(message, text)
    except Exception as e:
        logger.error(f"❌ Помилка /hryaketop: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['globaltop'])
def global_top_hryaky(message):
    """Глобальний топ хряків (всі чати)"""
    chat_id = message.chat.id

    logger.info(f"🌍 /globaltop: chat_id={chat_id}")

    try:
        # Завантажуємо всіх хряків з БД
        all_hryaky = []
        from db import get_connection
        conn = get_connection()
        if conn:
            cursor = conn.cursor()
            cursor.execute('SELECT key FROM hryaky')
            rows = cursor.fetchall()
            for row in rows:
                key = row[0]
                hryak = get_hryak_from_db(key)
                if hryak:
                    all_hryaky.append(hryak)
                    hryaky_data[key] = hryak  # Додаємо в кеш
            cursor.close()
            conn.close()

        if not all_hryaky:
            bot.reply_to(message, "📭 Ще немає хряків ніде!")
            return

        # Сортуємо за вагою
        all_hryaky.sort(key=lambda x: x['weight'], reverse=True)

        # Беремо топ 10
        top_count = min(10, len(all_hryaky))

        text = "🌍 **ГЛОБАЛЬНИЙ ТОП ХРЯКІВ**\n\n"
        emojis = ["🥇", "🥈", "🥉"]

        for i, hryak in enumerate(all_hryaky[:top_count]):
            if i < 3:
                emoji = emojis[i]
            else:
                emoji = f"{i+1}."

            name = hryak['name'][:20]
            chat_info = f"(чат {hryak.get('chat_id', '???')})"
            text += f"{emoji} {name} - {hryak['weight']} кг {chat_info}\n"

        bot.reply_to(message, text, parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ Помилка /globaltop: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['achievements'])
def achievements_cmd(message):
    """Показати досягнення (з датою відкриття). Заодно видає ті, що вже виконані, але ще не видані."""
    chat_id = message.chat.id
    user_id = message.from_user.id

    logger.info(f"🏆 /achievements: chat_id={chat_id}, user_id={user_id}")

    try:
        if not get_hryak(user_id, chat_id):
            bot.reply_to(message, "❌ У тебе ще немає хряка! Введи /grow")
            return
        new_lines = check_achievements(user_id, chat_id, srcs=ACH_ALL_SRCS)
        have = _db.get_achievements(user_id, chat_id)
        bot.reply_to(message, achievements_text(have, new_lines=new_lines), parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ Помилка /achievements: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося показати досягнення, спробуй ще раз.")


def reply_target(message):
    """Кого стосується команда: автор повідомлення, на яке відповіли, або @нік із тексту.
    Повертає (user_id, ім'я) або (None, None)."""
    try:
        r = message.reply_to_message
        if r and r.from_user and not r.from_user.is_bot:
            u = r.from_user
            return u.id, (u.first_name or (f"@{u.username}" if u.username else "Гравець"))
        words = (message.text or '').split()
        if len(words) > 1 and words[1].startswith('@'):
            nick = words[1][1:].lower()
            for key, h in list(hryaky_data.items()):
                if str(key).startswith(f"{message.chat.id}_") and (h.get('username') or '').lower().lstrip('@') == nick:
                    return int(str(key).split('_', 1)[1]), words[1]
            uid, name = get_user_from_text(message)
            if uid:
                return uid, name
    except Exception as e:
        logger.warning(f"⚠️ reply_target: {e}")
    return None, None


def send_duel_challenge(chat_id, challenger_id, hryak, target_id=None, target_name=None, reply_to=None):
    markup = types.InlineKeyboardMarkup()
    data = f"duel_accept_{challenger_id}_{hryak['weight']}" + (f"_{target_id}" if target_id else "")
    markup.add(types.InlineKeyboardButton(
        text=f"🐗 {hryak['name']} ({hryak['weight']} кг) - Прийняти виклик!", callback_data=data))
    who = f"\n🎯 Виклик для: {escape_md_legacy(target_name)}" if target_id else "\nХто прийме виклик?"
    bot.send_message(
        chat_id,
        f'🥊 **ВИКЛИК НА ДУЕЛЬ!**\n\n'
        f'🐗 {escape_md_legacy(hryak["name"])} ({hryak["weight"]} кг) викликає на дуель!{who}\n\n'
        f'⚔️ На кону: 10-50% маси програвшого!',
        parse_mode="Markdown", reply_markup=markup, reply_to_message_id=reply_to)


@bot.message_handler(commands=['duel'])
def duel_cmd(message):
    """Виклик на дуель через inline. Відповіддю на повідомлення або з @ніком: виклик конкретній людині."""
    target_id, target_name = reply_target(message)
    if target_id and target_id != message.from_user.id:
        hryak = get_hryak(message.from_user.id, message.chat.id)
        if not hryak:
            bot.reply_to(message, "❌ Спочатку отримай хряка (/grow)!")
            return
        if not get_hryak(target_id, message.chat.id):
            bot.reply_to(message, "❌ Цей гравець ще не має хряка в цьому чаті.")
            return
        send_duel_challenge(message.chat.id, message.from_user.id, hryak, target_id, target_name,
                            reply_to=message.message_id)
        return

    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("⚔️ Виклик на дуель", callback_data="duel_start"),
        types.InlineKeyboardButton("📜 Правила", callback_data="duel_rules")
    )

    bot.reply_to(message,
        f"🥊 **ДУЕЛІ ХРЯКІВ**\n\n"
        f"Натисни кнопку щоб почати!\n"
        f"Щоб викликати конкретну людину: відповідай їй командою /duel або напиши /duel @нік",
        parse_mode="Markdown",
        reply_markup=markup
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith('duel_rematch_'))
def duel_rematch_callback(call):
    """🔁 Реванш: новий виклик тому самому суперникові."""
    try:
        chat_id = call.message.chat.id
        a, b = (int(x) for x in call.data.split('_')[2:4])
        me = call.from_user.id
        if me not in (a, b):
            bot.answer_callback_query(call.id, "❌ Реванш можуть почати лише учасники цієї дуелі.", show_alert=True)
            return
        other = b if me == a else a
        hryak = get_hryak(me, chat_id)
        if not hryak or not get_hryak(other, chat_id):
            bot.answer_callback_query(call.id, "❌ Хряка вже немає.", show_alert=True)
            return
        stats = get_user_stats(me, chat_id) or {}
        left = 7200 - (int(time.time()) - int(stats.get('last_duel') or 0))
        if left > 0:
            bot.answer_callback_query(call.id, f"⏳ Реванш можна через {left // 3600} год {(left % 3600) // 60} хв.", show_alert=True)
            return
        if not mark_gift_sent(f"rematch:{chat_id}:{call.message.message_id}"):
            bot.answer_callback_query(call.id, "🔁 Реванш уже запропоновано.", show_alert=True)
            return
        other_h = hryaky_data.get(f"{chat_id}_{other}") or get_hryak(other, chat_id) or {}
        bot.answer_callback_query(call.id)
        send_duel_challenge(chat_id, me, hryak, other, other_h.get('name') or "суперник")
    except Exception as e:
        logger.error(f"❌ duel_rematch: {e}", exc_info=True)


@bot.callback_query_handler(func=lambda call: call.data in ['duel_start', 'duel_rules', 'duel_create'])
def duel_menu_callback(call):
    """Обробка кнопок меню дуелей"""
    chat_id = call.message.chat.id
    user_id = call.from_user.id

    if call.data in ['duel_start', 'duel_create']:
        bot.answer_callback_query(call.id)
        hryak = get_hryak(user_id, chat_id)
        if not hryak:
            bot.send_message(chat_id, "❌ Спочатку отримай хряка (/grow)!", parse_mode="Markdown")
            return

        send_duel_challenge(chat_id, user_id, hryak)

    elif call.data == 'duel_rules':
        bot.answer_callback_query(call.id)
        text = """⚔️ **ПРАВИЛА ДУЕЛЕЙ**

• Маса хряка = 60% сили
• Проворність = 40% сили
• 10% шанс на крит (x2 сила)
• 5% шанс на нокаут
• Програвший втрачає 10-50% маси
• Переможець отримує 50% від втраченого

🏆 Натисни "Виклик на дуель" щоб почати!"""
        bot.send_message(chat_id, text, parse_mode="Markdown")


@bot.callback_query_handler(func=lambda call: call.data.startswith('duel_accept_'))
def duel_accept_callback(call):
    """Прийняття дуелі"""
    chat_id = call.message.chat.id
    opponent_id = call.from_user.id
    opponent_name = call.from_user.first_name

    # Парсим дані з callback_data
    try:
        parts = call.data.split('_')
        challenger_id = int(parts[2])
        challenger_weight = int(parts[3])
        target_id = int(parts[4]) if len(parts) > 4 else 0
    except:
        bot.answer_callback_query(call.id, "❌ Помилка дуелі!", show_alert=True)
        return

    if target_id and opponent_id != target_id:
        bot.answer_callback_query(call.id, "🎯 Цей виклик для іншого гравця. Створи свій: /duel", show_alert=True)
        return

    # Перевіряємо що це не той самий гравець
    if opponent_id == challenger_id:
        bot.answer_callback_query(call.id, "❌ Не можна битися з самим собою!", show_alert=True)
        return

    # Отримуємо хряків
    challenger_hryak = get_hryak(challenger_id, chat_id)
    opponent_hryak = get_hryak(opponent_id, chat_id)

    if not opponent_hryak:
        bot.answer_callback_query(call.id, "❌ У тебе немає хряка! Напиши /grow", show_alert=True)
        return

    if not challenger_hryak:
        bot.answer_callback_query(call.id, "❌ Хряк викликача зник!", show_alert=True)
        return

    # Перевіряємо кулдаун дуелі (2 години для обох учасників)
    DUEL_COOLDOWN = 7200  # 2 години в секундах
    now = int(time.time())

    challenger_stats = get_user_stats(challenger_id, chat_id)
    opponent_stats = get_user_stats(opponent_id, chat_id)

    challenger_last_duel = challenger_stats.get('last_duel', 0) if challenger_stats else 0
    opponent_last_duel = opponent_stats.get('last_duel', 0) if opponent_stats else 0

    challenger_cooldown_left = DUEL_COOLDOWN - (now - challenger_last_duel) if challenger_last_duel > 0 else 0
    opponent_cooldown_left = DUEL_COOLDOWN - (now - opponent_last_duel) if opponent_last_duel > 0 else 0

    if challenger_cooldown_left > 0:
        hours_left = int(challenger_cooldown_left / 3600)
        minutes_left = int((challenger_cooldown_left % 3600) / 60)
        bot.answer_callback_query(call.id, f"⏳ Викликач ще в кулдауні! Залишилось: {hours_left} год {minutes_left} хв", show_alert=True)
        return

    if opponent_cooldown_left > 0:
        hours_left = int(opponent_cooldown_left / 3600)
        minutes_left = int((opponent_cooldown_left % 3600) / 60)
        bot.answer_callback_query(call.id, f"⏳ Ти ще в кулдауні! Залишилось: {hours_left} год {minutes_left} хв", show_alert=True)
        return

    # Кулдаун обох гравців «займається» одним запитом: два різні виклики за секунду не дадуть двох дуелей
    ok_c, _ = claim_cooldown(challenger_id, chat_id, 'duel', DUEL_COOLDOWN, now)
    if not ok_c:
        bot.answer_callback_query(call.id, "⏳ Викликач ще в кулдауні!", show_alert=True)
        return
    ok_o, _ = claim_cooldown(opponent_id, chat_id, 'duel', DUEL_COOLDOWN, now)
    if not ok_o:
        release_cooldown(challenger_id, chat_id, 'duel', now)
        bot.answer_callback_query(call.id, "⏳ Ти ще в кулдауні!", show_alert=True)
        return

    # Один виклик — одна дуель: два швидкі натискання «Прийняти» не зіграють її двічі
    if not mark_gift_sent(f"duel:{chat_id}:{call.message.message_id}"):
        release_cooldown(challenger_id, chat_id, 'duel', now)
        release_cooldown(opponent_id, chat_id, 'duel', now)
        bot.answer_callback_query(call.id, "⚔️ Цю дуель уже прийнято.", show_alert=True)
        return

    # Розраховуємо результат з урахуванням бонусів скінів
    result = calculate_duel_result(
        challenger_hryak, 
        opponent_hryak,
        user1_id=challenger_id,
        user2_id=opponent_id,
        chat_id=chat_id
    )

    # Визначаємо переможця
    if result['knockout']:
        winner = 2 if result['winner'] == 1 else 1
        knockout_text = "🥊 НОКАУТ!"
    else:
        winner = result['winner']
        knockout_text = ""

    loss_percent = random.randint(10, 50) / 100

    if winner == 1:
        winner_hryak = challenger_hryak
        loser_hryak = opponent_hryak
        winner_name = challenger_hryak['name']
        loser_name = opponent_hryak['name']
    elif winner == 2:
        winner_hryak = opponent_hryak
        loser_hryak = challenger_hryak
        winner_name = opponent_hryak['name']
        loser_name = challenger_hryak['name']
    else:
        winner_name = "Нічия"
        loser_name = ""

    shield_text = ""
    if winner != 0:
        # 🛡️ Щит програвшого: втрата на 10% ваги менша (одноразово)
        loser_id = opponent_id if winner == 1 else challenger_id
        shield = take_buff(loser_id, chat_id, 'shield')
        if shield:
            loss_percent = max(0, loss_percent - shield / 100)
            shield_text = "🛡️ Щит зменшив втрату!\n"
        loss = int(loser_hryak['weight'] * loss_percent)
        gain = int(loss * 0.5)

        loser_hryak['weight'] = max(1, loser_hryak['weight'] - loss)
        winner_hryak['weight'] += gain

        save_hryak(winner_hryak); save_hryak(loser_hryak)

        result_text = f"""
🥊 **РЕЗУЛЬТАТИ ДУЕЛІ!** {knockout_text}

🏆 Переможець: {winner_name}
💀 Програвший: {loser_name}

{shield_text}📉 {loser_name} втратив {loss} кг ({int(loss_percent*100)}%)
📈 {winner_name} отримав {gain} кг

💪 Сила переможця: {result['power1'] if winner == 1 else result['power2']:.1f}
💪 Сила програвшого: {result['power1'] if winner == 2 else result['power2']:.1f}
{"⚡️ КРИТИЧНИЙ УДАР!" if result["crit1"] or result["crit2"] else ""}
"""
    else:
        result_text = f"""
🤝 **НІЧИЯ!**

Обидва хряки показали однакову силу!

💪 Сила challenger: {result['power1']:.1f}
💪 Сила opponent: {result['power2']:.1f}
"""

    bot.answer_callback_query(call.id, "⚔️ Дуель завершена!")

    # Оновлюємо кулдаун дуелі для обох учасників
    duel_time = int(time.time())

    # Оновлюємо статистику дуелей для обох учасників
    if winner == 1:
        # Переможець - challenger
        challenger_stats = get_user_stats(challenger_id, chat_id) or {'duels_won': 0, 'duels_lost': 0, 'quests_completed': 0, 'total_weight_gained': 0, 'casino_wins': 0, 'casino_losses': 0, 'last_duel': 0}
        opponent_stats = get_user_stats(opponent_id, chat_id) or {'duels_won': 0, 'duels_lost': 0, 'quests_completed': 0, 'total_weight_gained': 0, 'casino_wins': 0, 'casino_losses': 0, 'last_duel': 0}
        challenger_stats['duels_won'] += 1
        opponent_stats['duels_lost'] += 1
        challenger_stats['last_duel'] = duel_time
        opponent_stats['last_duel'] = duel_time
        update_user_stats(challenger_id, chat_id, challenger_stats)
        update_user_stats(opponent_id, chat_id, opponent_stats)
    elif winner == 2:
        # Переможець - opponent
        challenger_stats = get_user_stats(challenger_id, chat_id) or {'duels_won': 0, 'duels_lost': 0, 'quests_completed': 0, 'total_weight_gained': 0, 'casino_wins': 0, 'casino_losses': 0, 'last_duel': 0}
        opponent_stats = get_user_stats(opponent_id, chat_id) or {'duels_won': 0, 'duels_lost': 0, 'quests_completed': 0, 'total_weight_gained': 0, 'casino_wins': 0, 'casino_losses': 0, 'last_duel': 0}
        challenger_stats['duels_lost'] += 1
        opponent_stats['duels_won'] += 1
        challenger_stats['last_duel'] = duel_time
        opponent_stats['last_duel'] = duel_time
        update_user_stats(challenger_id, chat_id, challenger_stats)
        update_user_stats(opponent_id, chat_id, opponent_stats)
    else:
        # Нічия
        challenger_stats = get_user_stats(challenger_id, chat_id) or {'duels_won': 0, 'duels_lost': 0, 'quests_completed': 0, 'total_weight_gained': 0, 'casino_wins': 0, 'casino_losses': 0, 'last_duel': 0}
        opponent_stats = get_user_stats(opponent_id, chat_id) or {'duels_won': 0, 'duels_lost': 0, 'quests_completed': 0, 'total_weight_gained': 0, 'casino_wins': 0, 'casino_losses': 0, 'last_duel': 0}
        challenger_stats['duels_lost'] += 1
        opponent_stats['duels_lost'] += 1
        challenger_stats['last_duel'] = duel_time
        opponent_stats['last_duel'] = duel_time
        update_user_stats(challenger_id, chat_id, challenger_stats)
        update_user_stats(opponent_id, chat_id, opponent_stats)

    # Оновлюємо квести за перемогу в дуелі
    if winner == 1:
        winner_user_id = challenger_id
    elif winner == 2:
        winner_user_id = opponent_id
    else:
        winner_user_id = None
    
    quest_lines = []
    if winner_user_id:
        quest_lines = quest_event(winner_user_id, chat_id, 'win_2_duels')

        # 🐰 ІВЕНТ: Великдень - перемога в дуелі = прогрес
        add_event_progress(winner_user_id, chat_id, 'easter', 1)
        check_event_random_drop(winner_user_id, chat_id, 'easter', 'дуелі хряків')
        # 🎄 ІВЕНТ: Різдво - ті самі дії дають сніжинки
        add_event_progress(winner_user_id, chat_id, 'christmas', 1)
        check_event_random_drop(winner_user_id, chat_id, 'christmas', 'дуелі хряків')

    rematch_kb = types.InlineKeyboardMarkup()
    rematch_kb.add(types.InlineKeyboardButton("🔁 Реванш", callback_data=f"duel_rematch_{challenger_id}_{opponent_id}"))

    # Редагуємо повідомлення з дуеллю
    bot.edit_message_text(
        chat_id=chat_id,
        message_id=call.message.message_id,
        text=f"🥊 **ВИКЛИК НА ДУЕЛЬ!**\n\nПрийняв: {escape_md_legacy(opponent_name or '')}\n\n{result_text}" + ("\n\n" + "\n".join(quest_lines) if quest_lines else ""),
        parse_mode="Markdown",
        reply_markup=rematch_kb
    )


# ============================================
# КОМАНДИ ЩОДЕННИХ КВЕСТІВ
# ============================================

def quests_text(user_id, chat_id):
    """Текст /quests і кнопка «Забрати все», якщо щось лишилось незабраним."""
    quest_progress = {q['quest_id']: q for q in get_daily_quests(user_id, chat_id)}
    today_ids = todays_quests(chat_id)
    text = "📋 **КВЕСТИ НА СЬОГОДНІ**\n\n"
    leftover = False
    for i, quest_id in enumerate(today_ids):
        q = DAILY_QUESTS[quest_id]
        pd = quest_progress.get(quest_id, {'progress': 0, 'completed': False, 'claimed': False})
        if pd['claimed']:
            status = "✅ Виконано, нагороду отримано"
        elif pd['completed']:
            status = "🎁 Готово, нагорода чекає"
            leftover = True
        else:
            status = f"📊 {pd['progress']}/{q['target']}"
        festive = " 🎄" if i == 0 and christmas_event() else ""
        text += f"**{q['name']}**{festive} - {q['desc']}\n"
        text += f"  _Нагорода: {q['reward_coins']} монет, {q['reward_xp']} XP_\n"
        text += f"  {status}\n\n"
    # Виконані, але незабрані квести не з сьогоднішньої трійки (наприклад, з до оновлення)
    for quest_id, pd in quest_progress.items():
        if quest_id in DAILY_QUESTS and quest_id not in today_ids and pd['completed'] and not pd['claimed']:
            leftover = True
    text += "💡 Нагорода приходить сама, щойно квест виконано."
    if christmas_event():
        text += " Святковий квест 🎄 дає ще +1 ❄️."
    text += "\n🌟 За всі три квести дня: 🍎 вітаміни ×1.\n🔄 Нові квести щодня опівночі за Києвом."
    markup = None
    if leftover:
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("🎁 Забрати все", callback_data=f"qclaimall_{user_id}"))
    return text, markup


def claim_leftover_quests(user_id, chat_id):
    """Забирає всі виконані, але не забрані сьогоднішні квести. Повертає рядки."""
    lines = []
    for q in get_daily_quests(user_id, chat_id):
        if q['quest_id'] in DAILY_QUESTS and q['completed'] and not q['claimed']:
            line = quest_reward(user_id, chat_id, q['quest_id'])
            if line:
                lines.append(line)
    if lines:
        bonus = quest_all_bonus(user_id, chat_id)
        if bonus:
            lines.append(bonus)
    return lines


@bot.message_handler(commands=['quests'])
def quests_cmd(message):
    """Показати квести на сьогодні"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    try:
        text, markup = quests_text(user_id, chat_id)
        bot.reply_to(message, text, parse_mode="Markdown", reply_markup=markup)
    except Exception as e:
        logger.error(f"❌ Помилка /quests: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося показати квести, спробуй ще раз.")


@bot.callback_query_handler(func=lambda call: call.data.startswith('qclaimall_'))
def quests_claim_all_callback(call):
    """Кнопка «Забрати все» під /quests."""
    try:
        owner = int(call.data.split('_', 1)[1])
        if call.from_user.id != owner:
            bot.answer_callback_query(call.id, "Це квести іншого гравця. Напиши /quests", show_alert=True)
            return
        chat_id = call.message.chat.id
        lines = claim_leftover_quests(owner, chat_id)
        bot.answer_callback_query(call.id, "Готово!" if lines else "Нема що забирати")
        text, markup = quests_text(owner, chat_id)
        if lines:
            text = "\n".join(lines) + "\n\n" + text
        try:
            bot.edit_message_text(text, chat_id, call.message.message_id, parse_mode="Markdown", reply_markup=markup)
        except Exception:
            pass
    except Exception as e:
        logger.error(f"❌ qclaimall: {e}", exc_info=True)


@bot.message_handler(commands=['questclaim'])
def questclaim_cmd(message):
    """Забрати нагороди за виконані квести (тепер вони приходять самі, це на всяк випадок)."""
    chat_id = message.chat.id
    user_id = message.from_user.id
    try:
        lines = claim_leftover_quests(user_id, chat_id)
        if lines:
            bot.reply_to(message, "🎉 НАГОРОДА ОТРИМАНА!\n\n" + "\n".join(lines))
        else:
            bot.reply_to(message, "✅ Незабраних нагород нема. Нагорода за квест приходить сама, щойно квест виконано. Подивитись квести: /quests")
    except Exception as e:
        logger.error(f"❌ Помилка /questclaim: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося забрати нагороду, спробуй ще раз.")


# ============================================
# КОМАНДИ КАЗИНО
# ============================================

@bot.message_handler(commands=['roulette'])
def roulette_cmd(message):
    """Рулетка - ставки на вагу"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, ROULETTE_HELP)
            return

        try:
            amount = int(parts[1])
        except ValueError:
            bot.reply_to(message, "❌ Сума має бути числом!")
            return

        choice = ROULETTE_ALIASES.get(parts[2].lower(), parts[2].lower())
        # "/roulette 10 5" це те саме, що "/roulette 10 number 5"
        if choice.isdigit():
            parts = parts[:2] + ['number', choice] + parts[3:]
            choice = 'number'
        if choice not in ('red', 'black', 'green', 'even', 'odd', 'number', 'over', 'under'):
            bot.reply_to(message, ROULETTE_HELP)
            return
        if choice == 'number':
            if len(parts) < 4 or not parts[3].isdigit() or not 0 <= int(parts[3]) <= 14:
                bot.reply_to(message, "❌ Вкажи число від 0 до 14, наприклад: /roulette 10 number 7")
                return

        if amount <= 0:
            bot.reply_to(message, "❌ Сума має бути додатною!")
            return

        # Перевіряємо вагу хряка
        hryak = get_hryak(user_id, chat_id)
        if not hryak:
            bot.reply_to(message, "❌ Спочатку отримай хряка (/grow)!")
            return

        if hryak['weight'] < amount:
            bot.reply_to(message, f"❌ Недостатньо ваги! У тебе {hryak['weight']} кг")
            return

        # Крутимо рулетку
        result_number = random.randint(0, 14)
        result_color = ROULETTE_NUMBERS[result_number]

        win = False
        refund = False
        win_amount = 0

        # Перевіряємо виграш ЗАЛЕЖНО ВІД РЕЗУЛЬТАТУ
        if choice in ['red', 'black']:
            if result_color == choice:
                win = True
                win_amount = amount * 2
        elif choice == 'green':
            # Зелене тільки одне число (0) з 15, тому платить x14
            if result_color == 'green':
                win = True
                win_amount = amount * 14
        elif choice in ['even', 'odd']:
            if result_number == 0:
                win = False  # 0 програш для парне/непарне
            elif (choice == 'even' and result_number % 2 == 0) or (choice == 'odd' and result_number % 2 == 1):
                win = True
                win_amount = amount * 2
        elif choice == 'number':
            if len(parts) > 3:
                try:
                    num = int(parts[3])
                    if num == result_number:
                        win = True
                        win_amount = amount * 14
                except:
                    pass
        elif choice in ['over', 'under']:
            if result_number == 0:
                win = False  # 0 програш для більше/менше
            elif (choice == 'over' and result_number > 7) or (choice == 'under' and result_number < 7):
                win = True
                win_amount = amount * 2
            elif result_number == 7:
                refund = True  # Повернення ставки при 7

        # Оновлюємо вагу одним запитом до БД: ставка діє, лише якщо вага ще є
        key = f"{chat_id}_{user_id}"
        if refund:
            result_text = "↩️ Випало 7, ставку повернуто"
            new_weight = hryak['weight']
        else:
            delta = (win_amount - amount) if win else -amount
            res = _db.add_hryak_weight(key, delta, need=amount)
            if not res:
                bot.reply_to(message, "❌ Недостатньо ваги для цієї ставки!")
                return
            new_weight = res[1]
            if win:
                result_text = "✅ ВИГРАШ!"
                _db.add_user_stat(user_id, chat_id, 'casino_wins', 1)
                update_casino_quest(user_id, chat_id, True)
            else:
                result_text = "❌ ПРОГРАШ!"
                if new_weight == 1 and amount >= hryak['weight']:
                    result_text += " Хряк лишився з 1 кг, але живий."
                _db.add_user_stat(user_id, chat_id, 'casino_losses', 1)
                update_casino_quest(user_id, chat_id, False)

        text = f"""🎰 РУЛЕТКА

Випало: {result_color.upper()} {result_number}
Твій вибір: {choice}
Ставка: {amount} кг
{result_text}

Нова вага: {new_weight} кг"""
        q_lines = quest_event(user_id, chat_id, 'roulette_3')
        if win and choice == 'green':
            q_lines += check_achievements(user_id, chat_id, events=('green',))
        if q_lines:
            text += "\n\n" + "\n".join(q_lines)

        bot.reply_to(message, text)
    except Exception as e:
        logger.error(f"❌ Помилка /roulette: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# Шанси лотереї у відсотках (решта, 0.1%, це джекпот).
# Квиток 5 кг, середній виграш близько 4.85 кг, тож лотерея трохи забирає вагу, як і має бути.
LOTTERY_CHANCES = {
    'nothing': 73.9,  # нічого
    'refund': 15,     # повернення 5 кг
    'small': 8,       # +20 кг
    'medium': 3,      # +50 кг
}


@bot.message_handler(commands=['lottery'])
def lottery_cmd(message):
    """Лотерея - квиток за 5 кг"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        hryak = get_hryak(user_id, chat_id)
        if not hryak:
            bot.reply_to(message, "❌ Спочатку отримай хряка (/grow)!")
            return
        
        ticket_cost = 5
        if hryak['weight'] < ticket_cost:
            bot.reply_to(message, f"❌ Недостатньо ваги! Потрібно {ticket_cost} кг")
            return
        
        # Отримуємо лотерею (якщо база недоступна, граємо з джекпотом за замовчуванням)
        lottery = get_lottery(chat_id) or {'jackpot': 1000, 'last_draw': 0, 'participants': []}

        # Додаємо до джекпоту 10%
        jackpot_contribution = max(1, int(ticket_cost * 0.1))  # хоча б 1 кг, інакше джекпот не росте
        lottery['jackpot'] += jackpot_contribution
        
        # Визначаємо виграш
        rand = random.random() * 100
        win_amount = 0
        win_type = ""
        
        if rand < LOTTERY_CHANCES['nothing']:
            win_type = "nothing"
            win_amount = 0
        elif rand < LOTTERY_CHANCES['nothing'] + LOTTERY_CHANCES['refund']:
            win_type = "refund"
            win_amount = ticket_cost
        elif rand < LOTTERY_CHANCES['nothing'] + LOTTERY_CHANCES['refund'] + LOTTERY_CHANCES['small']:
            win_type = "small"
            win_amount = 20
        elif rand < LOTTERY_CHANCES['nothing'] + LOTTERY_CHANCES['refund'] + LOTTERY_CHANCES['small'] + LOTTERY_CHANCES['medium']:
            win_type = "medium"
            win_amount = 50
        else:
            win_type = "jackpot"
            win_amount = lottery['jackpot']
            lottery['jackpot'] = 1000  # Скидаємо джекпот
        
        # Квиток і виграш одним запитом до БД
        res = _db.add_hryak_weight(f"{chat_id}_{user_id}", win_amount - ticket_cost, need=ticket_cost)
        if not res:
            bot.reply_to(message, f"❌ Недостатньо ваги! Потрібно {ticket_cost} кг")
            return
        hryak['weight'] = res[1]

        # Оновлюємо лотерею
        update_lottery(chat_id, lottery['jackpot'], int(time.time()), lottery['participants'])
        
        win_texts = {
            'nothing': "❌ Нічого",
            'refund': "🔄 Повернення",
            'small': "✅ Малий виграш",
            'medium': "🎉 Середній виграш",
            'jackpot': "🎰🎉 ДЖЕКПОТ!"
        }
        
        text = f"""🎰 **ЛОТЕРЕЯ**

Квиток: {ticket_cost} кг
{win_texts[win_type]}!
Виграш: +{win_amount} кг

Джекпот: {lottery['jackpot']} кг
Нова вага: {hryak['weight']} кг"""
        
        bot.reply_to(message, text, parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ Помилка /lottery: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# КОМАНДНІ ДУЕЛІ (2v2, 3v3)
# ============================================

@bot.message_handler(commands=['duelteambattle'])
def duelteambattle_cmd(message):
    """Створити командну дуель"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        hryak = get_hryak(user_id, chat_id)
        if not hryak:
            bot.reply_to(message, "❌ Спочатку отримай хряка (/grow)!")
            return
        
        text = f"""⚔️ **КОМАНДНА ДУЕЛЬ**

🐗 {escape_md_legacy(hryak['name'])} ({hryak['weight']} кг) створює команду!

Щоб приєднатися, натисни кнопку нижче.
Перший до 3 гравців формує команду 1.
"""
        
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("🔥 Приєднатися до команди 1", callback_data=f"team1_join_{user_id}"))
        
        msg = bot.reply_to(message, text, parse_mode="Markdown", reply_markup=markup)
        
        # Зберігаємо дуель
        duel_id = f"team_{chat_id}_{int(time.time())}"
        create_team_duel(duel_id, chat_id, [{'user_id': user_id, 'hryak': hryak}], [], status='waiting')
        
    except Exception as e:
        logger.error(f"❌ Помилка /duelteambattle: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.callback_query_handler(func=lambda call: call.data.startswith('team1_join_'))
def team1_join_callback(call):
    """Приєднання до команди 1"""
    chat_id = call.message.chat.id
    user_id = call.from_user.id
    
    try:
        hryak = get_hryak(user_id, chat_id)
        if not hryak:
            bot.answer_callback_query(call.id, "❌ У тебе немає хряка!", show_alert=True)
            return
        
        # Знаходимо дуель
        duel_id = f"team_{chat_id}_{call.message.message_id}"
        duel = get_team_duel(duel_id)
        
        if not duel:
            bot.answer_callback_query(call.id, "❌ Дуель не знайдено!", show_alert=True)
            return
        
        if len(duel['team1']) >= 3:
            bot.answer_callback_query(call.id, "❌ Команда 1 повна!", show_alert=True)
            return
        
        # Додаємо до команди
        duel['team1'].append({'user_id': user_id, 'hryak': hryak})
        
        text = f"""⚔️ **КОМАНДНА ДУЕЛЬ**

Команда 1 ({len(duel['team1'])}/3):
"""
        for player in duel['team1']:
            text += f"🐗 {player['hryak']['name']} ({player['hryak']['weight']} кг)\n"
        
        text += "\nКоманда 2 (0/3):\n"
        text += "Натисни кнопку щоб приєднатися!\n"
        
        markup = types.InlineKeyboardMarkup()
        if len(duel['team1']) < 3:
            markup.add(types.InlineKeyboardButton("🔥 Приєднатися до команди 1", callback_data=f"team1_join_{user_id}"))
        markup.add(types.InlineKeyboardButton("⚔️ Створити команду 2", callback_data=f"team2_create_{call.message.message_id}"))
        
        bot.edit_message_text(text, chat_id=chat_id, message_id=call.message.message_id, parse_mode="Markdown", reply_markup=markup)
        bot.answer_callback_query(call.id, "✅ Приєднано до команди 1!")
        
    except Exception as e:
        logger.error(f"❌ Помилка team1_join: {e}", exc_info=True)
        bot.answer_callback_query(call.id, "❌ Помилка!", show_alert=True)


@bot.callback_query_handler(func=lambda call: call.data.startswith('team2_create_'))
def team2_create_callback(call):
    """Створення команди 2"""
    chat_id = call.message.chat.id
    user_id = call.from_user.id
    
    try:
        hryak = get_hryak(user_id, chat_id)
        if not hryak:
            bot.answer_callback_query(call.id, "❌ У тебе немає хряка!", show_alert=True)
            return
        
        msg_id = call.data.split('_')[-1]
        duel_id = f"team_{chat_id}_{msg_id}"
        duel = get_team_duel(duel_id)
        
        if not duel:
            bot.answer_callback_query(call.id, "❌ Дуель не знайдено!", show_alert=True)
            return
        
        if len(duel['team1']) < 2:
            bot.answer_callback_query(call.id, "❌ Потрібно мінімум 2 гравці в команді 1!", show_alert=True)
            return
        
        # Додаємо до команди 2
        duel['team2'].append({'user_id': user_id, 'hryak': hryak})
        
        text = f"""⚔️ **КОМАНДНА ДУЕЛЬ**

Команда 1 ({len(duel['team1'])}):
"""
        for player in duel['team1']:
            text += f"🐗 {player['hryak']['name']} ({player['hryak']['weight']} кг)\n"
        
        text += f"\nКоманда 2 ({len(duel['team2'])}/3):\n"
        text += f"🐗 {hryak['name']} ({hryak['weight']} кг)\n"
        text += "\nНатисни кнопку щоб приєднатися до команди 2!\n"
        
        markup = types.InlineKeyboardMarkup()
        if len(duel['team2']) < 3:
            markup.add(types.InlineKeyboardButton("🔥 Приєднатися до команди 2", callback_data=f"team2_join_{user_id}"))
        markup.add(types.InlineKeyboardButton("⚔️ ПОЧАТИ БИТВУ!", callback_data=f"team_battle_start_{msg_id}"))
        
        bot.edit_message_text(text, chat_id=chat_id, message_id=call.message.message_id, parse_mode="Markdown", reply_markup=markup)
        bot.answer_callback_query(call.id, "✅ Команду 2 створено!")
        
    except Exception as e:
        logger.error(f"❌ Помилка team2_create: {e}", exc_info=True)
        bot.answer_callback_query(call.id, "❌ Помилка!", show_alert=True)


@bot.callback_query_handler(func=lambda call: call.data.startswith('team2_join_'))
def team2_join_callback(call):
    """Приєднання до команди 2"""
    chat_id = call.message.chat.id
    user_id = call.from_user.id
    
    try:
        hryak = get_hryak(user_id, chat_id)
        if not hryak:
            bot.answer_callback_query(call.id, "❌ У тебе немає хряка!", show_alert=True)
            return
        
        msg_id = call.data.split('_')[-1]
        duel_id = f"team_{chat_id}_{msg_id}"
        duel = get_team_duel(duel_id)
        
        if not duel:
            bot.answer_callback_query(call.id, "❌ Дуель не знайдено!", show_alert=True)
            return
        
        if len(duel['team2']) >= 3:
            bot.answer_callback_query(call.id, "❌ Команда 2 повна!", show_alert=True)
            return
        
        duel['team2'].append({'user_id': user_id, 'hryak': hryak})
        
        text = f"""⚔️ **КОМАНДНА ДУЕЛЬ**

Команда 1 ({len(duel['team1'])}):
"""
        for player in duel['team1']:
            text += f"🐗 {player['hryak']['name']} ({player['hryak']['weight']} кг)\n"
        
        text += f"\nКоманда 2 ({len(duel['team2'])}/3):\n"
        for player in duel['team2']:
            text += f"🐗 {player['hryak']['name']} ({player['hryak']['weight']} кг)\n"
        
        markup = types.InlineKeyboardMarkup()
        if len(duel['team2']) < 3:
            markup.add(types.InlineKeyboardButton("🔥 Приєднатися до команди 2", callback_data=f"team2_join_{user_id}"))
        if len(duel['team2']) >= 2:
            markup.add(types.InlineKeyboardButton("⚔️ ПОЧАТИ БИТВУ!", callback_data=f"team_battle_start_{msg_id}"))
        
        bot.edit_message_text(text, chat_id=chat_id, message_id=call.message.message_id, parse_mode="Markdown", reply_markup=markup)
        bot.answer_callback_query(call.id, "✅ Приєднано до команди 2!")
        
    except Exception as e:
        logger.error(f"❌ Помилка team2_join: {e}", exc_info=True)
        bot.answer_callback_query(call.id, "❌ Помилка!", show_alert=True)


@bot.callback_query_handler(func=lambda call: call.data.startswith('team_battle_start_'))
def team_battle_start_callback(call):
    """Початок командної битви"""
    chat_id = call.message.chat.id
    user_id = call.from_user.id
    
    try:
        msg_id = call.data.split('_')[-1]
        duel_id = f"team_{chat_id}_{msg_id}"
        duel = get_team_duel(duel_id)
        
        if not duel:
            bot.answer_callback_query(call.id, "❌ Дуель не знайдено!", show_alert=True)
            return
        
        if len(duel['team1']) < 2 or len(duel['team2']) < 2:
            bot.answer_callback_query(call.id, "❌ Потрібно мінімум 2 гравці в кожній команді!", show_alert=True)
            return
        
        # Розраховуємо силу команд
        team1_weight = sum(p['hryak']['weight'] for p in duel['team1'])
        team2_weight = sum(p['hryak']['weight'] for p in duel['team2'])
        team1_agility = sum(p['hryak'].get('feed_count', 0) for p in duel['team1']) / len(duel['team1'])
        team2_agility = sum(p['hryak'].get('feed_count', 0) for p in duel['team2']) / len(duel['team2'])

        team1_power = team1_weight * 0.6 + team1_agility * 0.4 + random.randint(0, 50)
        team2_power = team2_weight * 0.6 + team2_agility * 0.4 + random.randint(0, 50)

        # Бонуси удачі від скінів (середній по команді)
        # luck_bonus уже включає all_bonus
        team1_luck = sum(get_skin_bonus(p['user_id'], chat_id, 'luck_bonus')
                         for p in duel['team1']) / len(duel['team1'])
        team2_luck = sum(get_skin_bonus(p['user_id'], chat_id, 'luck_bonus')
                         for p in duel['team2']) / len(duel['team2'])

        # Критичний удар (15% + бонус удачі, кожен % = +0.5% крита)
        team1_crit_chance = 0.15 + (team1_luck * 0.5 / 100)
        team2_crit_chance = 0.15 + (team2_luck * 0.5 / 100)
        
        team1_crit = random.random() < team1_crit_chance
        team2_crit = random.random() < team2_crit_chance
        if team1_crit:
            team1_power *= 1.5
        if team2_crit:
            team2_power *= 1.5
        
        # Визначаємо переможця
        if team1_power > team2_power:
            winner = 1
            winner_text = "Команда 1"
            loser_team = duel['team2']
            winner_team = duel['team1']
        elif team2_power > team1_power:
            winner = 2
            winner_text = "Команда 2"
            loser_team = duel['team1']
            winner_team = duel['team2']
        else:
            winner = 0
            winner_text = "Нічия"
        
        # Оновлюємо вагу
        for player in winner_team:
            player['hryak']['weight'] = int(player['hryak']['weight'] * 1.1)  # +10%
            save_hryak_to_db(f"{chat_id}_{player['user_id']}", player['hryak'])
        
        for player in loser_team:
            player['hryak']['weight'] = int(player['hryak']['weight'] * 0.95)  # -5%
            save_hryak_to_db(f"{chat_id}_{player['user_id']}", player['hryak'])
        
        # Оновлюємо квести за перемогу в дуелі
        for player in winner_team:
            quest_event(player['user_id'], chat_id, 'win_2_duels')
        
        text = f"""⚔️ **РЕЗУЛЬТАТИ КОМАНДНОЇ БИТВИ!**

{winner_text} перемогла!

💪 Сила Команди 1: {team1_power:.1f}
💪 Сила Команди 2: {team2_power:.1f}
{"⚡️ КРИТИЧНИЙ УДАР Команди 1!" if team1_crit else ""}
{"⚡️ КРИТИЧНИЙ УДАР Команди 2!" if team2_crit else ""}

🏆 Переможці отримали +10% до ваги!
💀 Програвші втратили -5% ваги!
"""
        
        bot.edit_message_text(text, chat_id=chat_id, message_id=call.message.message_id, parse_mode="Markdown")
        bot.answer_callback_query(call.id, f"⚔️ {winner_text} перемогла!")
        
    except Exception as e:
        logger.error(f"❌ Помилка team_battle: {e}", exc_info=True)
        bot.answer_callback_query(call.id, "❌ Помилка!", show_alert=True)


@bot.message_handler(commands=['menu'])
def menu_cmd(message):
    """Одне меню: ті самі розділи, що й у /help, плюс вибір мови.
    Старі кнопки submenu_* у давніх повідомленнях і далі працюють."""
    text, markup = _help_main()
    markup.add(types.InlineKeyboardButton(no_translate(i18n.LANG_BUTTON_TEXT), callback_data="langmenu"))
    bot.reply_to(message, text, parse_mode="HTML", reply_markup=markup)


@bot.message_handler(commands=['language', 'lang', 'mova'])
def language_cmd(message):
    """Вибір мови бота"""
    lang = i18n.get_lang(message.from_user.id)
    bot.reply_to(message, "🌐 **Обери мову бота:**", parse_mode="Markdown",
                 reply_markup=i18n.language_keyboard(lang))


@bot.callback_query_handler(func=lambda call: call.data == feed_reminders.CALLBACK_DATA)
def feed_remind_callback(call):
    """🔔 Кнопка «Нагадати, коли можна годувати»"""
    chat_id = call.message.chat.id
    user_id = call.from_user.id
    try:
        hryak = get_hryak(user_id, chat_id)
        if not hryak:
            bot.answer_callback_query(call.id, "❌ У тебе ще немає хряка! Введи /grow щоб отримати.", show_alert=True)
            return
        left = feed_cd_of(hryak) - (time.time() - (hryak.get('last_feed') or 0))
        if not hryak.get('last_feed') or left <= 0:
            bot.answer_callback_query(call.id, "🍽️ Хряка вже можна годувати! Пиши /feed", show_alert=True)
            return
        name = call.from_user.first_name or (f"@{call.from_user.username}" if call.from_user.username else "Гравець")
        if feed_reminders.set_reminder(chat_id, user_id, hryak['last_feed'] + feed_cd_of(hryak), name) is None:
            bot.answer_callback_query(call.id, "❌ Не вдалося зберегти нагадування, спробуй пізніше.", show_alert=True)
            return
        left_text = feed_reminders.time_left_text(left)
        bot.answer_callback_query(call.id, f"🔔 Нагадаю тут, коли можна буде годувати (через {left_text})", show_alert=True)
        logger.info(f"🔔 Нагадування встановлено: {chat_id}_{user_id} через {left_text}")
    except Exception as e:
        logger.error(f"❌ Помилка нагадування про годування: {e}", exc_info=True)
        bot.answer_callback_query(call.id, "❌ Не вдалося зберегти нагадування, спробуй пізніше.", show_alert=True)


def _edit_or_send_md(call, text, kb=None):
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, parse_mode="Markdown", reply_markup=kb)
    except Exception as e:
        if 'message is not modified' not in str(e):
            bot.send_message(call.message.chat.id, text, parse_mode="Markdown", reply_markup=kb)


@bot.callback_query_handler(func=lambda call: (call.data or '').startswith(('en:', 'enall:', 'enok:', 'enno:')))
def energy_feed_callback(call):
    """⚡ Кнопки «використати N енергетиків»: кожен енергетик одразу годує хряка."""
    try:
        chat_id = call.message.chat.id
        me = call.from_user.id
        parts = call.data.split(':')
        kind = parts[0]
        owner = int(parts[1])
        if owner != me:
            bot.answer_callback_query(call.id, "❌ Це кнопки іншого гравця. Свої: /feed", show_alert=True)
            return

        if kind == 'enno':
            bot.answer_callback_query(call.id)
            try:
                bot.edit_message_reply_markup(chat_id, call.message.message_id, reply_markup=None)
            except Exception:
                pass
            return

        if kind == 'enall':
            have = energy_count(me, chat_id)
            if have <= 0:
                bot.answer_callback_query(call.id, "❌ У тебе немає енергетиків. Купити: /buy energy 10", show_alert=True)
                return
            if have > ENERGY_PACKS[-1]:
                # Багато за раз: спершу питаємо
                nonce = os.urandom(4).hex()
                kb = types.InlineKeyboardMarkup(row_width=1)
                kb.add(types.InlineKeyboardButton(f"✅ Так, використати ×{have}", callback_data=f"enok:{me}:{have}:{nonce}"),
                       types.InlineKeyboardButton("✖️ Скасувати", callback_data=f"enno:{me}"))
                bot.answer_callback_query(call.id)
                _edit_or_send_md(call, f"⚡ Використати всі енергетики ({have}) і нагодувати хряка {have} разів?", kb)
                return
            qty = have
        elif kind == 'enok':
            if not mark_gift_sent(f"enok:{chat_id}:{parts[3]}"):
                bot.answer_callback_query(call.id, "✅ Вже зроблено.")
                return
            qty = int(parts[2])
        else:
            qty = int(parts[2])
            if _shop_too_fast(me):
                bot.answer_callback_query(call.id, "⏳ Зачекай секунду.")
                return
        qty = max(1, min(qty, FEED_BULK_MAX))

        text, kb, ok = run_energy(call, me, chat_id, qty, mode='energy')
        if not ok:
            bot.answer_callback_query(call.id, text.replace('**', ''), show_alert=True)
            return
        bot.answer_callback_query(call.id, "⚡ Нагодовано!")
        _edit_or_send_md(call, text, kb)
    except Exception as e:
        logger.error(f"❌ energy_feed_callback: {e}", exc_info=True)
        try:
            bot.answer_callback_query(call.id, "❌ Не вдалося, спробуй ще раз.", show_alert=True)
        except Exception:
            pass


@bot.callback_query_handler(func=lambda call: call.data == 'langmenu')
def language_menu_callback(call):
    """Кнопка мови в меню"""
    lang = i18n.get_lang(call.from_user.id)
    bot.answer_callback_query(call.id)
    markup = i18n.language_keyboard(lang)
    markup.add(types.InlineKeyboardButton("\u25c0\ufe0f Назад", callback_data="submenu_back"))
    bot.edit_message_text("🌐 **Обери мову бота:**", call.message.chat.id, call.message.message_id,
                          parse_mode="Markdown", reply_markup=markup)


@bot.callback_query_handler(func=lambda call: call.data.startswith('setlang_'))
def set_language_callback(call):
    """Збереження обраної мови"""
    lang = call.data.split('_', 1)[1]
    if lang not in i18n.LANGS:
        bot.answer_callback_query(call.id, "❌ Невідома мова")
        return
    i18n.set_lang(call.from_user.id, lang, call.from_user.username)
    bot.answer_callback_query(call.id, "✅ Мову змінено!")
    markup = i18n.language_keyboard(lang)
    markup.add(types.InlineKeyboardButton("\U0001f4cb Меню", callback_data="submenu_back"))
    bot.edit_message_text("✅ **Мову змінено!**\n\nТепер я відповідатиму тобі українською.",
                          call.message.chat.id, call.message.message_id,
                          parse_mode="Markdown", reply_markup=markup)


@bot.callback_query_handler(func=lambda call: call.data.startswith('submenu_'))
def submenu_callback(call):
    """Обробка підменю"""
    submenu = call.data.split('_')[1]
    chat_id = call.message.chat.id
    bot.answer_callback_query(call.id)

    if submenu == 'hryak':
        markup = types.InlineKeyboardMarkup(row_width=3)
        markup.add(
            types.InlineKeyboardButton("\U0001f437 Отримати", callback_data="menu_grow"),
            types.InlineKeyboardButton("\U0001f37d\ufe0f Годувати", callback_data="menu_feed"),
            types.InlineKeyboardButton("\U0001f4ca Мій", callback_data="menu_my"),
            types.InlineKeyboardButton("\u270f\ufe0f Ім'я", callback_data="menu_name"),
            types.InlineKeyboardButton("\U0001f3c6 Топ чату", callback_data="menu_top"),
            types.InlineKeyboardButton("\U0001f30d Глоб топ", callback_data="menu_globaltop"),
            types.InlineKeyboardButton("\U0001f3c5 Досягнення", callback_data="menu_achievements")
        )
        markup.add(types.InlineKeyboardButton("\u25c0\ufe0f Назад", callback_data="menu_back"))
        bot.edit_message_text("\U0001f437 **ХРЯК ТА РЕЙТИНГ**\n\nОбери дію:", chat_id, call.message.message_id, parse_mode="Markdown", reply_markup=markup)

    elif submenu == 'battles':
        markup = types.InlineKeyboardMarkup(row_width=3)
        markup.add(
            types.InlineKeyboardButton("\u2694\ufe0f Дуель", callback_data="duel_create"),
            types.InlineKeyboardButton("\U0001f465 Командна", callback_data="menu_teambattle"),
            types.InlineKeyboardButton("\U0001f432 Бос", callback_data="menu_boss"),
            types.InlineKeyboardButton("\U0001f3f0 Гільдія", callback_data="menu_guild"),
            types.InlineKeyboardButton("\u2694\ufe0f Бос гільдії", callback_data="menu_guild_boss"),
            types.InlineKeyboardButton("\U0001f6e1\ufe0f Війни", callback_data="menu_guild_wars")
        )
        markup.add(types.InlineKeyboardButton("\u25c0\ufe0f Назад", callback_data="menu_back"))
        bot.edit_message_text("\u2694\ufe0f **БИТВИ ТА ГІЛЬДІЇ**\n\nОбери дію:", chat_id, call.message.message_id, parse_mode="Markdown", reply_markup=markup)

    elif submenu == 'fun':
        markup = types.InlineKeyboardMarkup(row_width=3)
        markup.add(
            types.InlineKeyboardButton("\U0001f4b0 Баланс", callback_data="menu_balance"),
            types.InlineKeyboardButton("\U0001f4ca Статистика", callback_data="menu_mystats"),
            types.InlineKeyboardButton("\U0001f381 Daily", callback_data="menu_daily"),
            types.InlineKeyboardButton("\U0001f4cb Квести", callback_data="menu_quests"),
            types.InlineKeyboardButton("\U0001f3b0 Рулетка", callback_data="menu_roulette"),
            types.InlineKeyboardButton("\U0001f3af Лотерея", callback_data="menu_lottery"),
            types.InlineKeyboardButton("\U0001f3af Квіз", callback_data="menu_quiz"),
            types.InlineKeyboardButton("\U0001f3ea Магазин", callback_data="menu_shop"),
            types.InlineKeyboardButton("\U0001f392 Інвентар", callback_data="menu_inventory"),
            types.InlineKeyboardButton("\U0001f495 Трахен", callback_data="menu_trachen"),
            types.InlineKeyboardButton("\U0001f476 Діти", callback_data="menu_children"),
            types.InlineKeyboardButton("\U0001f3c6 Турнір", callback_data="menu_tournament"),
            types.InlineKeyboardButton("\U0001f4b1 Трейд", callback_data="menu_trade")
        )
        markup.add(types.InlineKeyboardButton("\u25c0\ufe0f Назад", callback_data="menu_back"))
        bot.edit_message_text("\U0001f3b0 **РОЗВАГИ ТА ЕКОНОМІКА**\n\nОбери дію:", chat_id, call.message.message_id, parse_mode="Markdown", reply_markup=markup)

    elif submenu == 'back':
        markup = types.InlineKeyboardMarkup(row_width=1)
        markup.add(
            types.InlineKeyboardButton("\U0001f437 Хряк та Рейтинг", callback_data="submenu_hryak"),
            types.InlineKeyboardButton("\u2694\ufe0f Битви та Гільдії", callback_data="submenu_battles"),
            types.InlineKeyboardButton("\U0001f3b0 Розваги та Економіка", callback_data="submenu_fun"),
            types.InlineKeyboardButton("\U0001f3af Підор", callback_data="menu_pidor"),
            types.InlineKeyboardButton("\U0001f525 Roast", callback_data="menu_roast"),
            types.InlineKeyboardButton("\U0001f52e Fortune", callback_data="menu_fortune"),
            types.InlineKeyboardButton("\u2b50 Оцінка", callback_data="menu_rate"),
            types.InlineKeyboardButton(no_translate(i18n.LANG_BUTTON_TEXT), callback_data="langmenu")
        )
        bot.edit_message_text("\U0001f4cb **МЕНЮ КОМАНД**\n\nОбери категорію:", chat_id, call.message.message_id, parse_mode="Markdown", reply_markup=markup)


@bot.callback_query_handler(func=lambda call: call.data.startswith('menu_'))
def menu_callback(call):
    """Обробка кнопок меню"""
    chat_id = call.message.chat.id
    user_id = call.from_user.id
    command = call.data.split('_')[1]
    menu_markup = None  # кнопки під відповіддю (напр. нагадування про годування)
    
    # Відповідаємо на callback
    bot.answer_callback_query(call.id)
    
    if command == 'grow':
        hryak = get_hryak(user_id, chat_id)
        if hryak:
            text = f"""🐷 **Вже маєш хряка!**

Ім'я: {hryak['name']}
Вага: {hryak['weight']} кг
Нагодовано: {hryak['feed_count']} разів"""
        else:
            text = """🎉 **Отримай хряка!**

Напиши /grow в чаті!"""
    
    elif command == 'feed':
        hryak = get_hryak(user_id, chat_id)
        if not hryak:
            text = "❌ Спочатку отримай хряка (/grow)!"
        else:
            now = time.time()

            ftext, ferror, _fres, _fx = feed_full(user_id, chat_id)
            if ferror:
                if ferror.startswith("Ще рано!"):
                    hryak_name = escape_markdown(hryak['name'])
                    text = f"⏳ {ferror}\n\n🐷 {hryak_name}"
                    menu_markup = feed_reminders.markup()
                else:
                    text = f"❌ {ferror}"
            else:
                text = ftext

    elif command == 'my':
        hryak = get_hryak(user_id, chat_id)
        if not hryak:
            text = "❌ У тебе немає хряка! Напиши /grow"
        else:
            now = time.time()
            # Якщо last_feed = 0, значить ще не годував
            if hryak['last_feed'] == 0:
                feed_status = "✅ Можна годувати!"
            else:
                time_left = feed_cd_of(hryak) - (now - hryak['last_feed'])
                if time_left <= 0:
                    feed_status = "✅ Можна годувати!"
                else:
                    hours = int(time_left / 3600)
                    minutes = int((time_left % 3600) / 60)
                    feed_status = f"⏳ Ще {hours} год {minutes} хв"

            # Екрануємо спеціальні символи в імені хряка
            hryak_name = escape_markdown(hryak['name'])
            text = f"""🐷 **{hryak_name}**

⚖️ Вага: {hryak['weight']} кг
🏆 Максимальна: {hryak['max_weight']} кг
🍽️ Нагодовано: {hryak['feed_count']} разів
🕐 Годування: {feed_status}

/feed - нагодувати (раз на 12 год)
/name - змінити ім'я"""
    
    elif command == 'top':
        # Отримуємо хряків тільки з поточного чату
        chat_hryaky = []
        from db import get_connection
        conn = get_connection()
        if conn:
            cursor = conn.cursor()
            cursor.execute('SELECT key FROM hryaky')
            rows = cursor.fetchall()
            for row in rows:
                key = row[0]
                hryak = get_hryak_from_db(key)
                if hryak and hryak.get('chat_id') == chat_id:
                    chat_hryaky.append(hryak)
            cursor.close()
            conn.close()

        chat_hryaky.sort(key=lambda x: x['weight'], reverse=True)
        top_hryaky = chat_hryaky[:5]

        if not top_hryaky:
            text = "📭 Ще немає хряків у цьому чаті!"
        else:
            text = "🏆 **ТОП ХРЯКІВ ЧАТУ**\n\n"
            for i, h in enumerate(top_hryaky):
                hryak_name = escape_markdown(h['name'])
                text += f"{i+1}. {hryak_name} - {h['weight']} кг\n"

    elif command == 'globaltop':
        # Завантажуємо всіх хряків з БД
        all_hryaky = []
        from db import get_connection
        conn = get_connection()
        if conn:
            cursor = conn.cursor()
            cursor.execute('SELECT key FROM hryaky')
            rows = cursor.fetchall()
            for row in rows:
                key = row[0]
                hryak = get_hryak_from_db(key)
                if hryak:
                    all_hryaky.append(hryak)
            cursor.close()
            conn.close()

        all_hryaky.sort(key=lambda x: x['weight'], reverse=True)
        top_count = min(5, len(all_hryaky))

        if not all_hryaky:
            text = "📭 Ще немає хряків ніде!"
        else:
            text = "🌍 **ГЛОБАЛЬНИЙ ТОП ХРЯКІВ**\n\n"
            for i, h in enumerate(all_hryaky[:top_count]):
                hryak_name = escape_markdown(h['name'])
                text += f"{i+1}. {hryak_name} - {h['weight']} кг\n"

    elif command == 'name':
        hryak = get_hryak(user_id, chat_id)
        if not hryak:
            text = "❌ У тебе немає хряка! Напиши /grow"
        else:
            text = f"""✏️ **Змінити ім'я хряка**

Поточне ім'я: {hryak['name']}

Напиши /name НовеІм'я
Приклад: /name СуперХряк"""

    elif command == 'duel':
        text = "⚔️ **Дуелі**\n\nНатисни /duel або /menu щоб створити дуель!"

    elif command == 'achievements':
        if not get_hryak(user_id, chat_id):
            text = "❌ Спочатку отримай хряка!"
        else:
            new_lines = check_achievements(user_id, chat_id, srcs=ACH_ALL_SRCS)
            text = achievements_text(_db.get_achievements(user_id, chat_id), title="🏆 **Досягнення:**",
                                     new_lines=new_lines)
    
    elif command == 'pidor':
        text = "🎯 **Підор**\n\nНапиши /pidor в чаті!"
    
    elif command == 'roast':
        text = "🔥 **Roast**\n\nНапиши /roast в чаті!"
    
    elif command == 'fortune':
        text = "🔮 **Fortune**\n\nНапиши /fortune в чаті!"
    
    elif command == 'rate':
        text = "⭐ **Rate**\n\nНапиши /rate в чаті!"

    elif command == 'quests':
        text = "📋 **Квести**\n\nНапиши /quests щоб побачити доступні квести!"

    elif command == 'balance':
        currency = get_user_currency(user_id, chat_id)
        if currency:
            text = f"""💰 **БАЛАНС**

💵 Монети: {currency['coins']}
⭐ XP: {currency['xp']}/{100}
🏆 Рівень: {currency['level']}"""
        else:
            text = "💰 **БАЛАНС**\n\n💵 Монети: 0\n⭐ XP: 0/100\n🏆 Рівень: 1"

    elif command == 'roulette':
        text = "🎰 **Рулетка**\n\nНапиши /roulette <сума> <вибір>\nПриклад: /roulette 10 red\nВибір: red, black, green, even, odd, over, under, number 0-14"

    elif command == 'lottery':
        text = "🎯 **Лотерея**\n\nНапиши /lottery щоб спробувати удачу за 5 кг!"

    elif command == 'trachen':
        text = "💕 **Трахензебітен**\n\nНапиши /trachen щоб спарувати хряка!\nКулдаун: 12 годин\nШанс вагітності: 10%"

    elif command == 'children':
        text = "👶 **Діти**\n\nНапиши /children щоб побачити своїх дітей!"

    elif command == 'pregnancies':
        text = "🤰 **Вагітності**\n\nНапиши /pregnancies щоб побачити вагітних хряків!"

    elif command == 'tournament':
        text = "🏆 **Турніри**\n\nНапиши /tournament щоб створити або приєднатися!"

    elif command == 'trade':
        text = "💱 **Трейд**\n\nНапиши /trade щоб створити трейд!"

    elif command == 'quiz':
        text = "🎯 **Квіз**\n\nНапиши /quiz щоб почати вікторину!"

    elif command == 'boss':
        text = "🐲 **Бос**\n\nНапиши /boss щоб побачити боса!"

    elif command == 'teambattle':
        text = "👥 **Командна дуель**\n\nНапиши /duelteambattle щоб створити командну битву!"

    elif command == 'shop':
        text = "🏪 **Магазин**\n\nНапиши /shop щоб побачити товари!"

    elif command == 'inventory':
        text = "🎒 **Інвентар**\n\nНапиши /inventory щоб побачити свої предмети!"

    elif command == 'daily':
        text = "🎁 **Щоденний бонус**\n\nНапиши /daily щоб отримати нагороду!"

    elif command == 'mystats':
        text = "📊 **Статистика**\n\nНапиши /mystats щоб побачити свою статистику!"

    elif command == 'guild':
        text = "🏰 **ГІЛЬДІЯ**\n\n"
        text += "/guild_create <назва> - створити гільдію\n"
        text += "/guild_join <назва> - приєднатися\n"
        text += "/guild_info - інформація\n"
        text += "/guild_members - учасники\n"
        text += "/guild_spawn <ім'я> <рівень> - спавн боса\n"
        text += "/guild_attack - атакувати боса\n"
        text += "/guild_warriors - воїни гільдії\n"
        text += "/guild_territories - території"

    elif command == 'guild_boss':
        text = "⚔️ **БОС ГІЛЬДІЇ**\n\n"
        text += "/guild_boss_spawn <ім'я> <рівень> - спавнити боса\n"
        text += "/guild_boss_attack - атакувати боса\n"
        text += "/guild_boss_info - статус боса"

    elif command == 'guild_wars':
        text = "🛡️ **ВІЙНИ ГІЛЬДІЙ**\n\n"
        text += "/guild_war_declare <гільдія> - оголосити війну\n"
        text += "/guild_war_join - приєднатися до війни\n"
        text += "/guild_war_battle - битися (щодня)\n"
        text += "/guild_war_status - статус воєн"

    elif command == 'back':
        # Повернутися до головного меню
        markup = types.InlineKeyboardMarkup(row_width=1)
        markup.add(
            types.InlineKeyboardButton("🐷 Хряк та Рейтинг", callback_data="submenu_hryak"),
            types.InlineKeyboardButton("⚔️ Битви та Гільдії", callback_data="submenu_battles"),
            types.InlineKeyboardButton("🎰 Розваги та Економіка", callback_data="submenu_fun"),
            types.InlineKeyboardButton("🎯 Підор", callback_data="menu_pidor"),
            types.InlineKeyboardButton("🔥 Roast", callback_data="menu_roast"),
            types.InlineKeyboardButton("🔮 Fortune", callback_data="menu_fortune"),
            types.InlineKeyboardButton("⭐ Оцінка", callback_data="menu_rate")
        )
        bot.edit_message_text("📋 **МЕНЮ КОМАНД**\n\nОбери категорію:", chat_id, call.message.message_id, parse_mode="Markdown", reply_markup=markup)
        return  # Не надсилаємо текст нижче

    else:
        text = "❌ Невідома команда"

    # Відправляємо повідомлення
    if menu_markup is not None:
        bot.send_message(chat_id, text, parse_mode="Markdown", reply_markup=menu_markup)
    else:
        bot.send_message(chat_id, text, parse_mode="Markdown")


def is_chat_admin(chat_id, user_id):
    """Перевіряє чи користувач є адміном чату"""
    try:
        admins = bot.get_chat_administrators(chat_id)
        for admin in admins:
            if admin.user.id == user_id:
                return True
        return False
    except:
        return False


def is_group_admin(chat_id, user_id):
    """Адмін цього чату або власник бота"""
    return is_admin(user_id) or is_chat_admin(chat_id, user_id)


def get_user_from_text(message):
    """Отримує юзернейм або user_id з тексту або reply"""
    if message.reply_to_message:
        user = message.reply_to_message.from_user
        return user.id, f"@{user.username}" if user.username else user.first_name

    if message.text and len(message.text.split()) > 1:
        text = message.text.split()[1]
        if text.startswith('@'):
            # Шукаємо серед адміністраторів
            try:
                members = bot.get_chat_administrators(message.chat.id)
                for member in members:
                    if member.user.username and f"@{member.user.username}" == text:
                        return member.user.id, text
            except:
                pass
            
            # Шукаємо в кеші учасників
            chat_id = message.chat.id
            if chat_id in chat_members_cache:
                for i, u in enumerate(chat_members_cache[chat_id]):
                    if u == text:
                        # Не маємо user_id для юзернеймів, повертаємо тільки ім'я
                        return None, text
            
            return None, text
        return None, text

    return None, None


def get_chat_members(message):
    """Отримує всіх учасників чату"""
    chat_id = message.chat.id

    # Перевіряємо кеш
    if chat_id in chat_members_cache and chat_members_cache[chat_id]:
        return chat_members_cache[chat_id]

    users = []
    try:
        if message.chat.type in ['group', 'supergroup']:
            # Отримуємо адміністраторів
            admins = bot.get_chat_administrators(chat_id)
            for admin in admins:
                user = admin.user
                if not user.is_bot:
                    if user.username:
                        users.append(f"@{user.username}")
                    else:
                        users.append(f"{user.first_name}")

            # Додаємо стандартних юзернеймів з коду
            for u in DEFAULT_USERS:
                if u not in users:
                    users.append(u)

            # Додаємо ручних юзернеймів для цього чату
            if chat_id in manual_users:
                for u in manual_users[chat_id]:
                    if u not in users:
                        users.append(u)

            # Додаємо того хто написав команду (якщо не бот)
            current_user = message.from_user
            if not current_user.is_bot:
                current_name = f"@{current_user.username}" if current_user.username else current_user.first_name
                if current_name not in users:
                    users.append(current_name)

            # Зберігаємо в кеш
            chat_members_cache[chat_id] = users
            print(f"✅ Завантажено {len(users)} учасників для чату {chat_id}")
            return users
    except Exception as e:
        print(f"❌ Помилка отримання учасників: {e}")

    # Додаємо стандартних юзернеймів навіть якщо адміністраторів не вдалося отримати
    users.extend(DEFAULT_USERS)

    # Додаємо ручних юзернеймів навіть якщо адміністраторів не вдалося отримати
    if chat_id in manual_users:
        users.extend(manual_users[chat_id])

    # Якщо не вдалося - повертаємо дефолтний список
    if not users:
        print(f"⚠️ Не вдалося отримати учасників, використовую дефолт")
        return ["@default_user"]
    return users


def fetch_all_chat_members(message, progress_callback=None):
    """
    Автоматично додає всіх учасників чату в кеш.
    Отримує адміністраторів та зберігає їхні user_id.
    
    Args:
        message: повідомлення з чату
        progress_callback: функція для відображення прогресу (optional)
    
    Returns:
        list: список всіх учасників
    """
    chat_id = message.chat.id
    chat_title = message.chat.title
    
    users = set()
    user_ids = {}  # Додатково зберігаємо user_id для адміністраторів
    
    try:
        # Отримуємо адміністраторів - це єдині кого можемо отримати через API
        admins = bot.get_chat_administrators(chat_id)
        for admin in admins:
            user = admin.user
            if not user.is_bot:
                if user.username:
                    username = f"@{user.username}"
                    users.add(username)
                    user_ids[username.lower()] = user.id  # Зберігаємо user_id
                else:
                    username = f"{user.first_name}"
                    users.add(username)
        
        # Додаємо стандартних юзернеймів
        for u in DEFAULT_USERS:
            users.add(u)
        
        # Додаємо ручних юзернеймів
        if chat_id in manual_users:
            for u in manual_users[chat_id]:
                users.add(u)
        
        # Додаємо того хто написав команду
        current_user = message.from_user
        if not current_user.is_bot:
            current_name = f"@{current_user.username}" if current_user.username else current_user.first_name
            users.add(current_name)
            if current_user.username:
                user_ids[f"@{current_user.username}".lower()] = current_user.id
        
        # Зберігаємо в кеш
        users_list = list(users)
        chat_members_cache[chat_id] = users_list
        
        # Зберігаємо user_id в окремий кеш для швидкого доступу
        if chat_id not in chat_member_ids:
            chat_member_ids[chat_id] = {}
        chat_member_ids[chat_id].update(user_ids)
        
        print(f"✅ Завантажено {len(users_list)} учасників для чату {chat_title}")
        print(f"   Збережено {len(user_ids)} user_id: {list(user_ids.items())[:5]}...")
        return users_list
        
    except Exception as e:
        print(f"❌ Помилка отримання учасників: {e}")
        return list(users) if users else ["@default_user"]


@bot.message_handler(commands=['fetch_all_members'])
def fetch_all_members_cmd(message):
    """
    Команда для автоматичного додавання всіх учасників чату.
    Доступна тільки адмінам.
    """
    # Перевірка адміна
    if not is_admin(message.from_user.id):
        bot.reply_to(message, "❌ Доступ заборонено! Тільки адмін.")
        return
    
    chat_id = message.chat.id
    chat_title = message.chat.title
    
    # Надсилаємо повідомлення про початок процесу
    status_msg = bot.reply_to(message, f"⏳ Завантажую учасників чату '{chat_title}'...\n\nЦе може зайняти деякий час.")
    
    try:
        # Отримуємо всіх учасників
        users = fetch_all_chat_members(message)
        
        # Оновлюємо повідомлення з результатом
        bot.edit_message_text(
            f"✅ Учасників завантажено!\n\n"
            f"Чат: {chat_title}\n"
            f"Всього учасників: {len(users)}\n\n"
            f"📋 Перші 20 учасників:\n" + 
            "\n".join(f"  • {u}" for u in users[:20]) +
            (f"\n  ... і ще {len(users) - 20}" if len(users) > 20 else ""),
            chat_id=status_msg.chat.id,
            message_id=status_msg.message_id
        )
        
    except Exception as e:
        bot.edit_message_text(
            f"❌ Помилка завантаження учасників: {e}",
            chat_id=status_msg.chat.id,
            message_id=status_msg.message_id
        )


def get_random_user(message, exclude_bot=True):
    """Отримує випадкового користувача з чату"""
    users = get_chat_members(message)

    # Виключаємо тільки бота
    if exclude_bot:
        bot_name = f"@{bot.get_me().username}"
        if bot_name in users and len(users) > 1:
            users = [u for u in users if u != bot_name]

    if users:
        return random.choice(users)
    return "@unknown"


def get_user_from_message(message):
    """Отримує юзернейм з повідомлення (reply) або випадкового"""
    # Якщо є reply на повідомлення
    if message.reply_to_message:
        user = message.reply_to_message.from_user
        if user.username:
            return f"@{user.username}"
        else:
            return f"{user.first_name}"
    
    # Якщо згадали когось в тексті (@username)
    if message.text and '@' in message.text:
        words = message.text.split()
        for word in words:
            if word.startswith('@') and len(word) > 1:
                return word.split('?')[0].split(',')[0].split('!')[0]
    
    # Випадковий з чату
    return get_random_user(message)


# Причини для /pidor
PIDOR_REASONS = [
    "бо він сам так сказав",
    "бо сьогодні його день",
    "бо він перший попався",
    "бо він це заслужив",
    "бо так вирішила доля",
    "бо він вчора щось зробив",
    "бо він дивно подивився",
    "бо він занадто голосно дихав",
    "бо він не відповів вчасно",
    "бо він неправильно народився",
    "бо він їсть борщ без сала",
    "бо він ходить в взутті вдома",
    "бо він лайкає пости в 3 ранку",
    "бо він пише 'спс' замість 'дякую'",
    "бо він носить штани завеликі",
    "бо він сміється як гієна",
    "бо він вкрав чужий стікер",
    "бо він пише з помилками",
    "бо він читає чужі повідомлення",
    "бо він заходить в чат і мовчить",
    "бо він відправляє голосові",
    "бо він не дивиться повідомлення",
]

# Жорсткі образи
HARD_INSULTS = [
    "ти гнида",
    "ти мразота",
    "ти відмудок",
    "ти виродок",
    "ти недоносок",
    "ти сміття",
    "ти покидьок",
    "ти гандон",
    "ти чмо",
    "ти шавка",
    "ти шакал",
    "ти падло",
    "ти стерво",
    "ти гадина",
    "ти зрада",
    "ти бидло",
    "ти бичара",
    "ти гопнік",
    "ти алкаш",
    "ти наркоман",
    "ти псих",
    "ти ідіот",
    "ти дебіл",
    "ти тупий",
    "ти кретин",
    "ти імбецил",
    "ти недоумок",
    "ти виродок природи",
    "ти помилка еволюції",
    "ти генетичний брак",
    "ти соціальне дно",
    "ти людський відстій",
    "ти розумом обділений",
    "ти совісті не маєш",
    "ти честь загубив",
    "ти гідність просрав",
    "ти совість пропив",
    "ти мізки проїв",
    "ти життя злив",
    "ти все просрав",
    "ти син шлюхи",
    "ти хуєсос",
    "ти хуйло з вайфаєм",
    "ти уїбок рідкісної породи",
    "ти довбойоб, і це ще комплімент",
    "ти мудило з ліцензією",
    "ти пиздабол і всі це знають",
    "ти єблан преміум-класу",
    "ти гівнюк із сертифікатом якості",
    "ти засранець на повну ставку",
    "ти ушльопок без гарантії",
    "ти чмошник рівня бог",
    "ти ссикло, навіть тінь свою боїшся",
    "ти обсос з району",
    "ти пизданутий на всю голову",
    "ти хуєплет, від твоїх історій вуха в'януть",
    "ти єбанат, але дуже старанний",
    "ти лошара, якого обманув навіть банкомат",
    "ти шматок гівна в людській подобі",
    "ти мудак, і мама теж так думає",
    "ти ходяча срака",
    "ти вилупок курячий",
    "ти хуй моржовий",
    "ти пизда з вухами",
    "ти задрот, що ніколи не бачив сонця",
    "ти гівно на палиці",
    "ти ніхуя не вмієш, але дуже впевнено",
    "ти такий тупий, що аж охуїти можна",
    "ти єбучий пиздець ходячий",
    "ти розумний, як залупа коня",
    "ти прикол, з якого ніхто не сміється, сука",
    "ти сраний шашлик без маринаду",
    "ти гандон штопаний",
    "ти мудозвон",
    "ти хуєсос міжгалактичний",
    "ти килимок під дверима смітника",
    "ти таке гівно, що мухи пишуть на тебе скарги",
    "ти дятел, який довбе бетон",
    "ти скотина безрога",
    "ти паскуда з усмішкою",
    "ти херня на постному маслі",
    "ти ходячий пиздець з поганим інтернетом",
    "ти так заїбав чат, що навіть бот втомився",
    "ти хуйовий навіть у тому, в чому хуйовий",
    "ти злиденний гнидник",
    "ти поскудь цифрова",
    "ти кончений, без варіантів",
    "ти якби був супом, то з волоссям",
    "ти як гівно в ополонці: плаваєш і нікуди не дінешся",
    "ти рідкісний мудак, тебе треба в Червону книгу",
    "ти довбаний недоробок",
    "ти пердун старого розливу",
    "ти ніщо, і звати тебе ніяк, бля",
    "ти виродок свинарника, навіть хряки соромляться",
    "ти шмаркач, якого виховав YouTube",
    "ти мудак у квадраті і в кубі",
    "ти такий нудний, що навіть мухи від тебе дохнуть, бля",
]

# Ображання для /insult
INSULTS = [
    "ти виглядаєш як недосмажений беляш",
    "твій IQ впав нижче за твій зріст",
    "ти як та вічка — всім заважаєш і ніхто не знає навіщо ти тут",
    "ти розумний як пробка, гострий як м'ячик",
    "твоя голова пустіша за гаманець після п'ятниці",
    "ти як оновлення Windows — ніхто тебе не чекав",
    "ти виглядаєш як скріншот з чужого життя",
    "твій мозьк зараз курить в сторонці",
    "ти як та кнопочка 'Esc' — нікому не потрібен",
    "ти розумом не вийшов, зате вийшов із чату",
    "ти як та папка 'Інше' — незрозуміло і не потрібно",
    "твоя думка важлива, але ніхто не питає",
    "ти як той Wi-Fi — то є, то немає",
    "ти виглядаєш як помилка 404",
    "ти як та сіль — без тебе краще",
    "ти як той додаток — постійно висиш",
    "ти як та реклама — дратуєш всіх",
    "ти як той спам — ніхто не просив",
    "ти як той вірус — тебе б видалити",
    "ти як той смітник — повний відходів",
    "ти як та пліснява — розповсюджуєшся",
    "ти як той запах — неприємний",
    "ти як та пляма — не відмиваєшся",
    "ти як той шум — дратуєш",
    "ти як той біль — постійно нагадуєш",
    "ти як понеділок, тільки гірший",
    "ти як зарядка на 1% — ніхто тобі не радіє",
    "твоє фото можна вішати на город замість опудала",
    "ти як шкарпетка без пари — є, але нахуя",
    "ти настільки повільний, що равлик тебе обганяє з посмішкою",
    "ти як капча — бісиш і ніхто тебе не розуміє",
    "твої жарти смердять гірше за свинарник",
    "ти як оновлення драйверів — після тебе все гірше працює",
    "ти як турнікет у метро — завжди заважаєш",
    "ти як холодний чай у термосі — розчарування",
    "ти мислиш, як чайник без води",
    "твоя аватарка тупіша за тебе, а це рекорд",
    "ти як голосове на 5 хвилин — ніхто тебе не слухає",
    "ти як картопля фрі, що впала під стіл — сумна і нікому не потрібна",
    "ти лох, але з претензією",
    "ти як принтер — працюєш, тільки коли нікому не треба",
    "ти як пароль від Wi-Fi у гостях — ніхто тебе не пам'ятає",
    "ти дурний, як пробка від шампанського, тільки без свята",
    "ти як кіт на клавіатурі — тільки шкода від тебе",
    "ти телепень, якого не взяли навіть у телепні",
    "ти бовдур із дипломом",
    "ти йолоп, але харизматичний",
    "ти як кнопка ліфта, яку тиснуть сто разів — і нуль толку",
    "ти як гречка без солі — ні смаку, ні радості",
    "ти такий нудний, що в тебе навіть тінь позіхає",
    "ти як прогноз погоди — завжди помиляєшся",
    "ти як навушник, що випав — тільки бісиш",
    "ти дурень, але стабільний",
    "ти як пакет із пакетами — нахуй нікому не здався",
    "ти як сусід з перфоратором — від тебе болить голова",
    "ти як мем 2012 року — давно не смішний",
    "ти як хрін без холодцю — гіркий і самотній",
    "ти розумний, як табуретка, тільки табуретка корисніша",
    "ти як світлофор, що зламався — всі через тебе стоять",
    "ти як сир з дірками — в голові теж дірки",
    "ти дратуєш, як пісок у трусах",
    "ти як диван з IKEA — без інструкції ні на що не здатен",
    "ти як ліхтарик на телефоні — світиш, але тупо",
    "ти такий незграбний, що спіткнувся б і на Wi-Fi",
    "ти як засохла жуйка під партою — прилип і не відірвеш",
    "ти як пердіж у ліфті — всі знають, що це ти",
    "ти як 5 відсотків знижки — нікого не вражаєш",
    "ти як хряк без корита — розгублений і голодний",
    "ти як кавоварка без кави — гудиш, а толку нуль",
    "ти як ремонт у сусідів — нескінченний і бісиш",
    "ти лузер, якому програв навіть тамагочі",
    "ти як смс від банку — завжди не вчасно",
    "ти як хліб учорашній — черствий і нікому не треба",
    "ти як ялинка в лютому — всі хочуть тебе викинути",
    "ти як олів'є на третій день — краще не чіпати",
]

# Приниження для /roast
ROASTS = [
    "ти як та кавова гуща — ніхто не знає що з тобою робити",
    "ти настільки тупий, що коли побачив 'хмару' подумав що це iCloud",
    "ти як та кнопка 'Any' — завжди не там де треба",
    "ти настільки страшний, що коли ти народився — лікарі плакали",
    "ти як та флешка на 128GB — повний, але ніхто не відкриває",
    "ти настільки бідний, що навіть думки бідні",
    "ти як той додаток — всі видаляють",
    "ти настільки самотній, що навіть твій телефон в режимі польоту",
    "ти як та піца без сиру — нікому не потрібен",
    "ти настільки тупий, що думаєш що Netflix це пральний порошок",
    "ти як той мем — смішно тільки перший раз",
    "ти настільки огидний, що навіть комарі тебе кусають з відстані",
    "ти як та кнопка 'Прийняти всі' — ніхто не читає",
    "ти настільки слабкий, що навіть твій пароль '123456'",
    "ти настільки тупий, що думаєш що Amazon це річка",
    "ти настільки страшний, що дзеркало відвертається",
    "ти настільки дурний, що думаєш що LinkedIn це соцмережа для бідних",
    "ти настільки бідний, що навіть тінь від тебе відійшла",
    "ти настільки огидний, що навіть тінь твоя смердить",
    "ти настільки тупий, що думаєш що Tesla це просто машина",
    "ти настільки тупий, що думаєш, ніби Wi-Fi передається через дроти в повітрі",
    "ти настільки лінивий, що твій хряк ходить у спортзал замість тебе",
    "ти настільки бідний, що навіть твій хряк на дієті не з власної волі",
    "ти настільки нудний, що твій телефон сам вмикає режим сну",
    "ти настільки страшний, що камера на телефоні вмикає фільтр сама",
    "ти настільки тупий, що шукаєш у гуглі, як користуватися гуглом",
    "ти настільки невдаха, що програєш у рулетку навіть на зеро",
    "ти настільки смердиш, що свині в чаті просять тебе помитися",
    "ти настільки повільний, що отримуєш вчорашні новини завтра",
    "ти настільки скупий, що навіть спасибі кажеш у кредит",
    "ти настільки тупий, що вчив таблицю множення на калькуляторі і все одно завалив",
    "ти настільки нікому не потрібен, що тебе блокують навіть спамери",
    "ти настільки невезучий, що якби продавав труни, люди перестали б помирати",
    "ти настільки лох, що тебе розвели на гроші в безкоштовній грі",
    "ти настільки тупий, що твій хряк розумніший за тебе, і він про це знає",
    "ти настільки поганий у дуелях, що програв би й опудалу",
    "ти настільки зануда, що навіть зануди від тебе тікають",
    "ти настільки впертий, що сперечаєшся навіть з навігатором і губишся",
    "ти настільки криворукий, що зламав навіть безкоштовну пробну версію",
    "ти настільки ніякий, що тебе на фото плутають із фоном",
    "ти настільки тупий, що поставив пароль «пароль» і забув його",
    "ти настільки страшний, що коли ти дивишся в дзеркало, воно ставить дизлайк",
    "ти настільки самотній, що тобі пише лише податкова і цей бот",
    "ти настільки лінивий, що чекаєш, поки хряк сам себе нагодує",
    "ти настільки бідний, що на тебе дивляться з жалем навіть безкоштовні Wi-Fi",
    "ти настільки тупий, що думаєш, ніби «скріншот» — це постріл з лука",
    "ти настільки безнадійний, що навіть гороскоп на тебе забив",
    "ти настільки погано співаєш, що в караоке вимикають світло",
    "ти настільки тупий, що в тебе в голові тільки звук модему",
    "ти настільки слабкий, що програв армрестлінг тісту",
    "ти настільки нецікавий, що твоя біографія вміщається в один стікер",
    "ти настільки тупий, що намагався зарядити телефон від картоплі і подзвонити нею",
    "ти настільки пофігіст, що навіть твій пофігізм тобі пофіг",
    "ти настільки затупив, що тебе можна використовувати як гальма",
    "ти настільки стрьомний, що навіть сусідський пес вдає, що тебе не бачить",
    "ти настільки хуйово граєш, що твій хряк просить нового власника",
    "ти настільки довбаний невдаха, що виграв у лотерею борг",
    "ти настільки тупий, що навіть ШІ відмовився тобі пояснювати",
    "ти настільки ніякий, що твоя тінь пішла шукати іншого власника",
    "ти настільки страшний, що Хелловін святкує тебе",
    "ти настільки впевнений у собі, що аж шкода, що без причини",
    "ти настільки тупий, що коли тобі кажуть «подумай», в тебе вентилятор вмикається",
    "ти настільки нахабний, що просиш здачу в безкоштовному туалеті",
    "ти настільки рідко правий, що в календарі це позначають святом",
    "ти настільки тупий, що програв дуель і досі думаєш, що виграв",
]

# Передбачення для /fortune
FORTUNES = [
    "Сьогодні тобі пощастить, але не сильно.",
    "Хтось сцить на тебе згори. Тримай парасольку.",
    "Не їж сьогодні жовте — погана прикмета.",
    "Твій день буде нормальним, на відміну від тебе.",
    "Зараз би пива, але тобі не можна.",
    "Сьогодні ідеальний день щоб нічого не робити.",
    "Хтось думає про тебе. Сподіваємось це не податкова.",
    "Твоя удача сьогодні як твій баланс — на нулі.",
    "Зірки кажуть: ляж і леж.",
    "Сьогодні день великих можливостей. Але не для тебе.",
    "Твоє щастя вже близько. Але ще не сьогодні.",
    "Якщо сьогодні п'ятниця — тобі пощастить. Якщо ні — сци.",
    "Тобі сьогодні пощастить знайти проблеми.",
    "Хтось хоче тебе побити. Тримайся подалі.",
    "Сьогодні не твій день. Завтра теж ні.",
    "Сьогодні ти знайдеш гроші. Чужі. Віддай.",
    "Твій хряк сьогодні набере вагу, а ти — проблеми.",
    "Зірки кажуть: не пиши колишнім. Особливо о третій ночі.",
    "Сьогодні вдалий день, щоб програти в рулетку ще раз.",
    "На тебе чекає несподіванка. Скоріш за все, хуйова.",
    "Сьогодні хтось назве тебе генієм. Іронічно.",
    "Твій день почнеться з кави і закінчиться бажанням все нахуй кинути.",
    "Удача поруч. Але вона дивиться на іншого.",
    "Сьогодні не варто брати кредит. І позичати теж. І взагалі вставати.",
    "Тобі пощастить у коханні. Жартую, у дуелі.",
    "Стережись людей зі словами «є одна тема».",
    "Сьогодні холодильник тебе зрадить: там нічого не буде.",
    "Твій баланс сьогодні зросте. На одну монету. Не витрачай одразу.",
    "Всесвіт готує тобі подарунок. Доставка — ніколи.",
    "Сьогодні ти нарешті зрозумієш, у чому сенс життя. А потім забудеш.",
    "Кидай усе і йди годувати хряка. Це знак.",
    "Будь обережний із дзеркалами: вони сьогодні чесні.",
    "Сьогодні тобі напише людина, якої ти не чекав. Це буде спам.",
    "Твоя пиздата ідея сьогодні виявиться просто ідеєю.",
    "Зірки радять: менше пиздіти, більше хрюкати.",
    "Сьогодні ти будеш правий. Один раз. Не проґав.",
    "Тебе чекає далека дорога. До магазину й назад.",
    "Гороскоп на сьогодні: та ну його нахуй.",
    "Сьогодні з тобою станеться диво: ти прочитаєш правила гри.",
    "Твій хряк бачив вві сні твоє майбутнє і плакав.",
    "Удачний день для нових починань. Почни з того, що помийся.",
    "Сьогодні Меркурій ретроградний. Тобі просто не пощастило.",
    "Колесо фортуни крутиться. Ти під ним.",
    "Тобі сьогодні пощастить знайти зарядку. Не ту.",
    "Сьогодні ідеальний день, щоб нарешті відповісти на всі повідомлення. Але ти не будеш.",
    "Попереду великі гроші. Їх везе інкасатор повз тебе.",
    "Будь сміливим сьогодні: з'їж шаурму з вокзалу. Або ні.",
    "Сьогодні ти зустрінеш свою долю. Вона скаже «ти хто, бля?».",
    "Твоя карма сьогодні в мінусі, як твій рахунок.",
    "Зірки кажуть, що сьогодні все вийде. Зірки брешуть.",
    "Сьогодні краще не ставити все на червоне. Хоча кого я обманюю.",
    "Твій найкращий друг сьогодні — диван.",
    "Сьогодні ти будеш смішним. Випадково.",
    "Пиздець наближається, але повільно. Встигнеш попити чаю.",
    "Сьогодні тобі пощастить, якщо нічого не робитимеш.",
    "Новий рік принесе тобі нові проблеми. Старі теж лишаться.",
    "Твоя удача сьогодні на зарядці. Повернись пізніше.",
    "Сьогодні все буде заебісь. Ну, майже.",
    "Тебе сьогодні похвалять. Мама. За те, що поїв.",
    "Монетка каже: решка. Але ти все одно програв.",
]

# Оцінки для /rate
RATE_COMMENTS = {
    1: [
        "1/10. Ти як та пляма — ніхто не знає звідки ти взявся.",
        "1/10. Навіть хряк на тебе подивився і відвернувся.",
        "1/10. Пиздець, а не людина.",
        "1/10. Одиниця тільки тому, що нуля немає.",
    ],
    2: [
        "2/10. Навіть двійка — це занадто багато для тебе.",
        "2/10. Ти як вчорашній борщ, тільки без смаку.",
        "2/10. Старайся більше. Хоча ні, не треба.",
        "2/10. Бот зітхнув і поставив двійку.",
    ],
    3: [
        "3/10. Ти старався, але не дуже.",
        "3/10. Трійка з мінусом і плювком.",
        "3/10. Хуйово, але не безнадійно.",
        "3/10. Як шаурма з вокзалу: їсти можна, але ризиковано.",
    ],
    4: [
        "4/10. Хоча б не одиниця, вже добре.",
        "4/10. Майже середняк, але ні.",
        "4/10. Ти як Wi-Fi у кафе: ловить, але погано.",
        "4/10. Твій хряк виглядає краще.",
    ],
    5: [
        "5/10. Золота середина для сірої мишки.",
        "5/10. Ні риба ні м'ясо. Ні хряк ні порося.",
        "5/10. Рівно посередині, як завжди.",
        "5/10. Норм. Просто норм. Не більше.",
    ],
    6: [
        "6/10. Нормально, але могло б бути гірше.",
        "6/10. Непогано, як на тебе.",
        "6/10. Шістка, бо сьогодні бот добрий.",
        "6/10. Трохи краще за середнє, не задирай носа.",
    ],
    7: [
        "7/10. Ого, ти майже людина!",
        "7/10. Ого, а ти нічого так.",
        "7/10. Сімка. Можеш похвалитися мамі.",
        "7/10. Хряк схвально хрюкнув.",
    ],
    8: [
        "8/10. Ти сьогодні виглядаєш як людина, а не як помилка.",
        "8/10. Пиздато! Хто ти і куди подів справжнього тебе?",
        "8/10. Майже легенда чату.",
        "8/10. Вісімка, бо на дев'ятку ще не заробив.",
    ],
    9: [
        "9/10. Майже ідеал, але до ідеалу ще далеко.",
        "9/10. Ти сьогодні в ударі, бля!",
        "9/10. Ще трохи, і я почну тебе поважати.",
        "9/10. Дев'ятка. Десятку я даю лише хрякам.",
    ],
    10: [
        "10/10. Ти сьогодні виглядаєш краще ніж зазвичай. Не звикай.",
        "10/10. Заебісь! Сьогодні ти король свинарника.",
        "10/10. Ідеал. Скріншоть, поки бот не передумав.",
        "10/10. Навіть я, бот, в захваті.",
    ],
}

# Команда /whosgay
GAY_REASONS = [
    "бо він носить рожеві шкарпетки",
    "бо він слухає Брітні Спірс",
    "бо він вміє готувати",
    "бо він ходить в душ щодня",
    "бо він знає що таке skincare",
    "бо він не пахне як підвал",
    "бо він вміє одягатися",
    "бо він не ходить в майці-алкоголичці",
    "бо він дивиться російські серіали",
    "бо він любить піци з ананасами",
    "бо він пише з великої літери",
    "бо він ходить в спортзал",
]


# Команда /kickme
KICKME_PHRASES = [
    "Якби я міг, я б тебе вже вигнав з цього чату.",
    "Ти серйозно хочеш щоб тебе вигнали? Ну тримайся.",
    "Я б вигнав, але мені ліньки. Сам йди.",
    "Вигнати? Та ти ж тут найсмачніший!",
    "Я не виганяю, я просто ігнорую.",
    "Вигнати тебе? Та ти сам себе давно вигнав з нормального життя.",
    "Я б тебе вигнав, але тоді в чаті стане занадто розумно.",
    "Двері там. Не забудь свого хряка.",
    "Заявку на вигнання прийнято. Розгляд — 300 робочих років.",
    "Ні, страждай тут разом з усіма.",
    "Хочеш піти? Спочатку поверни всі мемні борги.",
    "Вигнання — це занадто легко. Краще я тебе ігноруватиму.",
    "Я не викидайло, я бот. Іди нахуй сам, своїми ногами.",
    "Тебе вигнати? А хто тоді буде лохом чату?",
    "Хрюкни тричі, і, може, я подумаю.",
    "Я тебе не вижену. Ти тут як попередження іншим.",
    "Вигнати? Адмін сказав, що ти частина інтер'єру.",
    "Ти просиш, щоб тебе вигнали? Оце вперше ти щось розумне сказав.",
    "Кнопка «вигнати» зламалася від твоєї кількості запитів.",
    "Не можу. У тебе ще хряк не догодований.",
    "Іди, але повертайся з пивом.",
    "Вигнати тебе? Тільки за 1000 монет. Платиш?",
    "Заспокойся, ніхто тебе не тримає. Хоча й не відпускає.",
    "Я б вигнав, але ти смішно страждаєш.",
    "Пробач, у мене обідня перерва від виганянь.",
]

# Команда /slap
SLAP_PHRASES = [
    "отримай ляпаса і не сци!",
    "ось тобі по пиці!",
    "тримай стусана!",
    "на тобі копняка!",
    "ось тобі піджопника!",
    "тримай ляща!",
    "на тобі стусана по пиці!",
    "ось тобі доброго ранку в пицю!",
    "тримай мокрим рушником по сраці!",
    "лови тапком по голові!",
    "ось тобі ляпас від усього чату!",
    "отримай оселедцем по пиці!",
    "лови щиглика в лоба!",
    "ось тобі подушкою, щоб прокинувся!",
    "тримай віником по дупі!",
    "на тобі батоном по потилиці!",
    "отримай хвостом хряка по морді!",
    "лови сніжкою в лоба!",
    "ось тобі капцем по сраці, щоб не розслаблявся!",
    "тримай ляща з розвороту!",
    "на тобі газетою по носі, як цуценяті!",
    "отримай свинячою ратицею по лобі!",
    "ось тобі гумовою куркою по голові!",
    "лови пенделя, щоб летів до самого вечора!",
    "тримай ляпаса за всі свої тупі жарти!",
    "ось тобі мокрою шкарпеткою по пиці!",
    "лови ковбасою по вухах!",
    "на тобі піджопника з ноги чемпіона!",
    "отримай ляща, бо заслужив, бля!",
    "тримай качалкою по лобі, як від бабусі!",
    "лови подзатильника!",
    "ось тобі ялинковою гілкою по сраці!",
    "на тобі ляща так, що аж хряк здригнувся!",
]

# Команда /fact
FACTS = [
    "ти коли-небудь замислювався що ти ніхто?",
    "ти знаєш що ніхто не читає ці факти?",
    "ти розумієш що це просто текст?",
    "ти усвідомлюєш що ти витрачаєш час?",
    "ти знаєш що це нічого не змінить?",
    "У восьминога три серця і блакитна кров.",
    "Мед майже не псується: археологи знаходили їстівний мед у давньоєгипетських гробницях.",
    "З погляду ботаніки банан — ягода, а полуниця — ні.",
    "Свині майже не потіють, тому валяються в болоті, щоб охолонути.",
    "Свині можуть навчитися відгукуватися на своє ім'я.",
    "Свиней одомашнили понад 9000 років тому.",
    "У свиней смакових рецепторів більше, ніж у людей.",
    "Свиня може бігти зі швидкістю близько 17 км/год.",
    "Вомбати какають кубиками.",
    "Доба на Венері довша за її рік: планета обертається дуже повільно і в зворотний бік.",
    "Влітку Ейфелева вежа стає вищою до 15 см, бо метал розширюється від тепла.",
    "Доросла людина має 206 кісток, а немовля — близько 300.",
    "Акули існують довше, ніж дерева.",
    "Оксфордський університет старший за державу ацтеків.",
    "Клеопатра жила ближче до висадки на Місяць, ніж до будівництва піраміди Хеопса.",
    "Блискавка нагріває повітря приблизно до 30 000 °C — це гарячіше за поверхню Сонця.",
    "Коали сплять до 20 годин на добу.",
    "Фламінго рожеві через свою їжу: рачки й водорості містять пігменти.",
    "Слони — одні з небагатьох ссавців, які не вміють стрибати.",
    "Калани сплять на воді, тримаючись за лапи, щоб їх не рознесло течією.",
    "Звичайна купчаста хмара може важити сотні тонн.",
    "Дерев на Землі (близько 3 трильйонів) більше, ніж зірок у Чумацькому Шляху.",
    "Густина Сатурна менша за густину води.",
    "Сонячне світло летить до Землі приблизно 8 хвилин 20 секунд.",
    "Еверест щороку стає вищим на кілька міліметрів.",
    "Мурахи можуть піднімати вагу в десятки разів більшу за власну.",
    "Колосальний кальмар має найбільші очі серед тварин — близько 27 см.",
    "У жирафа стільки ж шийних хребців, скільки в людини, — сім.",
    "Колібрі вміють літати задом наперед.",
    "У пінгвінів є коліна, просто їх не видно під пір'ям.",
    "Першим комп'ютерним «багом» була справжня міль, яку 1947 року знайшли в комп'ютері Harvard Mark II.",
    "Перше SMS «Merry Christmas» надіслали в грудні 1992 року.",
    "Перший домен .com — symbolics.com — зареєстрували 1985 року.",
    "Мову програмування Python назвали на честь шоу «Монті Пайтон», а не змії.",
    "Перше відео на YouTube «Me at the zoo» завантажили у квітні 2005 року.",
    "Розкладку QWERTY придумали для друкарських машинок у 1870-х.",
    "Україна — найбільша за площею країна, яка повністю лежить у Європі.",
    "Станція «Арсенальна» в Києві — одна з найглибших станцій метро у світі, понад 100 метрів.",
    "Ан-225 «Мрія» був найважчим літаком у світі; його знищили 2022 року в Гостомелі.",
    "«Щедрик» Миколи Леонтовича світ знає як «Carol of the Bells».",
    "2022 року ЮНЕСКО внесла культуру приготування українського борщу до списку нематеріальної спадщини.",
    "Мозок людини споживає близько 20% енергії всього тіла.",
    "Нігті на руках ростуть швидше, ніж на ногах.",
    "У воді звук поширюється приблизно вчетверо швидше, ніж у повітрі.",
    "Шоколад отруйний для собак і котів через теобромін.",
    "Риби-клоуни народжуються самцями, а найбільша в групі може стати самкою.",
    "У морських зірок немає мозку.",
    "Медузи живуть на Землі понад 500 мільйонів років.",
    "Тихоходи пережили перебування у відкритому космосі.",
    "Англо-занзібарська війна 1896 року тривала менше години.",
    "Наполеон не був коротуном: його зріст близько 168 см, звичайний для того часу.",
    "Вікінги не носили рогатих шоломів — це вигадка XIX століття.",
    "Статуя Свободи спершу була мідно-рудою, а зеленою стала від патини.",
    "Перші паперові гроші з'явилися в Китаї.",
    "Земля не ідеальна куля: вона трохи сплюснута біля полюсів.",
    "На Місяці немає вітру, тож сліди астронавтів можуть лишатися там мільйони років.",
    "Місяць щороку віддаляється від Землі приблизно на 3,8 см.",
    "Нептун спершу знайшли на папері: 1846 року його положення обчислили математично.",
    "Плутон менший за наш Місяць.",
    "Сонце становить приблизно 99,8% маси всієї Сонячної системи.",
    "Алмаз і графіт у олівці складаються з одного й того самого — вуглецю.",
    "Кавові зерна — це насіння ягід кавового дерева.",
    "Арахіс — не горіх, а бобова рослина, родич гороху.",
    "Помідор з погляду ботаніки — ягода.",
    "Картопля потрапила до Європи з Південної Америки в XVI столітті.",
    "Морква не завжди була помаранчевою: перші сорти були фіолетові й жовті.",
    "Ворони запам'ятовують обличчя людей і можуть роками на них ображатися.",
    "Сови не можуть рухати очима, тому повертають голову приблизно на 270°.",
    "Коти не відчувають солодкого смаку.",
    "Нюх собаки в десятки тисяч разів чутливіший за людський.",
    "ДНК людини і шимпанзе збігається приблизно на 98–99%.",
    "Всесвітню павутину (WWW) придумав Тім Бернерс-Лі 1989 року; інтернет існував і до неї.",
    "Перший iPhone вийшов 2007 року.",
    "Слово «робот» з'явилося 1920 року в п'єсі Карела Чапека «R.U.R.».",
    "2010 року програміст купив дві піци за 10 000 біткоїнів — це перша відома покупка за біткоїни.",
    "Вени здаються синіми через те, як шкіра розсіює світло; кров у них темно-червона.",
    "Вода може одночасно кипіти й замерзати — у так званій потрійній точці.",
    "Атоми майже повністю складаються з порожнечі.",
    "Кенгуру майже не здатні рухатися задом наперед.",
    "Восьминоги можуть змінювати і колір, і текстуру шкіри за частку секунди.",
    "Серце синього кита важить сотні кілограмів.",
    "Синій кит — найбільша тварина, яка будь-коли жила на Землі.",
    "Гриби генетично ближчі до тварин, ніж до рослин.",
    "Найглибша точка океану — Маріанська западина, майже 11 км.",
    "Шахова дошка має 64 клітинки, а можливих партій більше, ніж атомів у видимому Всесвіті.",
    "Олімпійські золоті медалі здебільшого зроблені зі срібла з позолотою.",
    "Ялинку на Новий рік почали прикрашати в Німеччині.",
    "Найдовше слово в українських словниках — «дихлордифенілтрихлорметилметан», 30 літер.",
]

# Команда /top
TOP_CATEGORIES = [
    "найбільший підор",
    "найбільший гей",
    "найбільший лох",
    "найбільший бич",
    "найбільший алкаш",
    "найбільший наркоман",
    "найбільший псих",
    "найбільший ідіот",
    "найбільший дебіл",
    "найбільший чмошник",
    "найбільший лошара",
    "найбільший мудак",
    "найбільший пиздабол",
    "найбільший довбойоб",
    "найбільший засранець",
    "найбільший лінивець",
    "найбільший жмот",
    "найбільший зануда",
    "найбільший невдаха в рулетці",
    "найгірший власник хряка",
    "найголодніший хряк чату",
    "найбільший спамер стікерами",
    "найбільший любитель голосових",
    "найбільший тормоз",
    "найбільший брехун",
    "найбільший хуєплет",
    "найбільший гівнюк",
    "найбільший шмаркач",
    "найбільший соня",
    "найбільший обжора",
    "найсмердючіший у чаті",
    "найбільший задрот",
    "найбільший нитик",
    "найбільший підлиза",
    "найбільший позер",
    "найкращий у дуелях (жартую)",
    "найбільший бовдур",
    "найбільший телепень",
    "найбільший пофігіст",
    "найбільший ссикло",
    "найбільший мовчун",
    "найбільший срач-майстер",
    "найбільш ображений",
    "головний чмошник чату",
    "найбільший олень",
]


# Команда /compliment
COMPLIMENTS = [
    "ти сьогодні виглядаєш як людина, яка точно нагодувала хряка",
    "з тобою навіть понеділок не такий хуйовий",
    "ти як зарядка на 100% — всі тобі раді",
    "твої меми — найкраще, що є в цьому чаті",
    "ти пиздатий, і це науковий факт",
    "твій хряк пишається тобою",
    "ти розумніший, ніж здаєшся. А здаєшся ти теж нормально",
    "ти як гарячий борщ узимку — без тебе ніяк",
    "ти той, хто тримає цей чат живим",
    "з таким, як ти, і в дуель не страшно",
    "ти як Wi-Fi з повними паличками — всі хочуть до тебе підключитися",
    "твій сміх заразніший за позіхання",
    "ти заебісь, просто прийми це",
    "якби доброта була монетами, ти б уже купив усе в /shop",
    "ти як вихідний посеред тижня — несподівано і приємно",
    "ти даєш найкращі поради в цьому чаті, навіть коли ніхто не просить",
    "у тебе стиль, якому заздрять навіть хряки в скінах",
    "ти той друг, з яким не соромно і в шаурмичну о третій ночі",
    "ти сильніший за будь-якого боса",
    "ти рідкісний скін у колекції цього чату",
    "ти як новорічна коробка — завжди приємний сюрприз",
    "ти виглядаєш так, ніби вже виграв у рулетку",
    "бот рідко це каже, але ти охуєнний",
    "з тобою навіть тиша в чаті цікава",
    "ти як кава зранку — без тебе день не починається",
    "ти найкращий власник хряка, якого я знаю",
    "твоя впертість колись зробить тебе легендою",
    "ти той, кого хочеться мати в команді гільдії",
    "ти вмієш підняти настрій навіть без мемів",
    "ти — причина, чому цей бот ще не вимкнувся від нудьги",
]

# Команда /excuse
EXCUSES = [
    "Я не спізнився, це час поспішав.",
    "Вибач, хряк з'їв мою домашку.",
    "Не відповідав, бо був у режимі економії енергії.",
    "Це не я, це автозаміна.",
    "У мене був інтернет, але не було сил.",
    "Я б прийшов, але диван мене не відпустив.",
    "Не встиг, бо в мене була важлива нарада з подушкою.",
    "Ретроградний Меркурій, що ти хочеш.",
    "Я не лінивий, я в режимі енергозбереження.",
    "Будильник дзвонив, але я з ним не погодився.",
    "Я все зробив, просто воно не зберіглося.",
    "Вибач, читав твоє повідомлення в голові і думав, що відповів.",
    "Пробки. Ну, в мене вдома, між кімнатою і кухнею.",
    "У мене світло вимикали. Ну, в голові.",
    "Я не забув, я стратегічно відклав.",
    "Кіт ліг на клавіатуру і все відправив.",
    "Я тренував силу волі. Програв.",
    "Мені сказали, що це завтра. Хто сказав? Я сам.",
    "Я був зайнятий: дивився в стелю, це важливо.",
    "Не моя вина, так розклалися зірки і хуй знає що ще.",
    "Телефон сів. Морально.",
    "Я годував хряка, це святе.",
    "Вибач, у мене дедлайн по нічогонеробленню.",
    "Я вже майже вийшов. Ну, думав про це.",
    "Мене викрали інопланетяни, повернули, але без мотивації.",
    "Оновлення Windows. Дві години. Без коментарів.",
    "Я думав, це було риторичне питання.",
    "Бабця покликала їсти. Ти ж розумієш, це надовго.",
    "Я все зробив би, але мені ліньки, а лінь — це теж почуття.",
    "Хряк захворів, я сидів поруч і тримав його за ратицю.",
]

# Команда /8ball
BALL8_ANSWERS = [
    "Безперечно так.",
    "Навіть не сумнівайся.",
    "Так, бля, звісно.",
    "Знаки кажуть так.",
    "Скоріше за все.",
    "Перспективи гарні.",
    "Запитай пізніше, я зайнята.",
    "Краще тобі не знати.",
    "Зараз не можу передбачити.",
    "Зосередься і спитай знову.",
    "Навіть не думай.",
    "Моя відповідь — ні.",
    "За моїми даними — ні.",
    "Перспективи хуйові.",
    "Дуже сумнівно.",
    "Нахуй таке питання.",
    "Хряк каже так, а я ні.",
    "Так, але не сьогодні.",
    "Ні, і ти сам це знаєш.",
    "Куля в шоці від такого питання.",
    "Сто відсотків. Ну, сімдесят.",
    "Я б на твоєму місці не ризикував.",
    "Ризикни, що тобі втрачати.",
    "Хуй його знає, я ж просто куля.",
    "Так. І купи собі щось смачне.",
]

# Команда /horoscope (одне передбачення на людину на день)
HOROSCOPES = [
    "Зірки радять сьогодні не сперечатися. Особливо з хряком.",
    "День для сміливих рішень: спробуй нарешті прочитати правила.",
    "Удача на твоєму боці до обіду. Після обіду — на боці холодильника.",
    "Сьогодні ти зустрінеш когось важливого. Ймовірно, кур'єра.",
    "Фінанси: не чіпай рулетку. Ну хоча б до вечора.",
    "Любов: твій хряк любить тебе. Цього досить.",
    "Здоров'я: випий води. Ні, пиво не рахується.",
    "Робота: зроби вигляд, що зайнятий. Ти це вмієш.",
    "Сьогодні вдалий день для дуелі. Для чужої — дивитися.",
    "Твоє щасливе число сьогодні — 12. Саме стільки годин чекати годування.",
    "Твій щасливий колір — рожевий. Як хряк.",
    "Сьогодні все піде по пизді, але красиво.",
    "Тобі напише давній друг. Попросить позичити.",
    "Зірки кажуть: сьогодні ти правий. Інші з зірками не згодні.",
    "День спокою. Вимкни сповіщення і живи.",
    "Будь обережний зі словом «легко». Сьогодні воно бреше.",
    "Сьогодні ти знайдеш те, що давно загубив. Друга шкарпетка, привіт.",
    "Енергія на максимумі. Не витрать її на срач у чаті.",
    "Сьогодні краще мовчати й загадково всміхатися.",
    "Зірки бачать у тебе великий потенціал. І великий апетит.",
    "Удачний день, щоб нагодувати хряка вчасно. Не проґав.",
    "Сьогодні Всесвіт на твоєму боці. Але він ледачий.",
    "Тебе чекає приємна несподіванка. Або неприємна. П'ятдесят на п'ятдесят.",
    "Сьогодні твоя суперсила — спати де завгодно.",
    "Зірки радять: менше пиздіти, більше робити. Або хоча б менше пиздіти.",
    "День ідеальний для смачної їжі. Він для цього і створений.",
    "Сьогодні хтось у чаті тобою захоплюється. Мовчки. Дуже мовчки.",
    "Не плануй нічого великого. Ну, крім обіду.",
    "Твій день почнеться складно, а закінчиться мемом.",
    "Сьогодні ти будеш героєм. Для свого хряка точно.",
]

# Герой дня (/today)
HERO_REASONS = [
    "бо нагодував хряка вчасно",
    "бо сьогодні він тримає цей чат на собі",
    "бо зірки так вирішили",
    "бо його хряк найщасливіший",
    "бо він заслужив, і крапка",
    "бо без нього тут було б нудно",
    "бо він єдиний, хто читає правила",
    "бо його меми сьогодні найкращі",
    "бо хряки проголосували одноголосно",
    "бо він сьогодні пиздатий",
    "бо він не спамив голосовими",
    "бо так сказав бот, а бот не помиляється",
]

# Лох дня (/today)
LOSER_REASONS = [
    "бо знову програв у рулетку",
    "бо його хряк голодний",
    "бо він перший попався",
    "бо доля — сука",
    "бо він сьогодні затупив по-чорному",
    "бо лох — це не діагноз, це стан душі",
    "бо він знову спізнився",
    "бо він хуйово грає в дуелі",
    "бо так випало, бля",
    "бо навіть хряк від нього відвернувся",
    "бо він натиснув не ту кнопку",
    "бо він заслужив, і ніхто не сперечається",
]

# Валентинки (/valentine)
VALENTINES = [
    "ти мені подобаєшся більше, ніж хряку подобається корито",
    "без тебе цей чат — як борщ без сала",
    "ти — мій улюблений скін",
    "ти краща за повний заряд батареї",
    "я б віддав тобі останній енергетик",
    "з тобою навіть понеділок — свято",
    "ти моя легендарна знахідка",
    "якби ти був босом, я б бив тебе лише ніжно",
    "ти мій джекпот без рулетки",
    "моє серце набирає вагу, коли ти пишеш у чат",
    "ти найкращий, що траплялося в цьому свинарнику",
    "хрю-хрю, що означає: ти мені дуже подобаєшся",
    "ти як Wi-Fi: я завжди шукаю тебе поруч",
    "ти — причина, чому я не вийшов з чату",
    "давай разом годувати хряків до старості",
    "ти мій щоденний бонус",
    "моє серце б'ється, як крит у дуелі",
    "ти рідкісніша за підкову в магазині",
    "ти бісиш, але я тебе люблю",
    "будь моїм валентином, бо інших варіантів я не розглядаю",
]

_recent_picks = {}


def pick_fresh(chat_id, name, items):
    """Випадкова фраза, але без повторів: останні до 15 фраз цього списку в чаті не випадають."""
    import collections
    n = max(1, min(15, len(items) // 2))
    key = (chat_id, name)
    dq = _recent_picks.get(key)
    if dq is None or dq.maxlen != n:
        dq = _recent_picks[key] = collections.deque(maxlen=n)
    pool = [i for i in range(len(items)) if i not in dq] or list(range(len(items)))
    i = random.choice(pool)
    dq.append(i)
    return items[i]


_BOT_USERNAME = None


def bot_username():
    """Ім'я бота без @ (кешується після першого запиту)."""
    global _BOT_USERNAME
    if not _BOT_USERNAME:
        _BOT_USERNAME = bot.get_me().username
    return _BOT_USERNAME


def _webapp_url():
    render_url = os.environ.get('RENDER_EXTERNAL_URL', 'https://trashbot-n0nd.onrender.com')
    return f"{render_url}/webapp"


def _auto_language(user):
    """Новому гравцю без обраної мови ставимо мову з Telegram (en/ru), інакше лишаємо українську."""
    try:
        code = (user.language_code or '').lower()
        lang = 'ru' if code.startswith(('ru', 'be', 'kk')) else 'en' if code and not code.startswith('uk') else None
        if not lang or referrals.get_language_row(user.id) is not None:
            return
        if referrals.has_any_pig(user.id) is not False:
            return  # уже грає (або БД недоступна): мову не чіпаємо
        i18n.set_lang(user.id, lang, user.username)
        logger.info(f"🌐 Мова з Telegram для {user.id}: {lang}")
    except Exception as e:
        logger.warning(f"⚠️ Не вдалося підібрати мову: {e}")


def _start_markup(private):
    markup = types.InlineKeyboardMarkup(row_width=2)
    if private:
        markup.add(types.InlineKeyboardButton("➕ Додати в групу", url=f"https://t.me/{bot_username()}?startgroup=true"))
        markup.add(types.InlineKeyboardButton("🐷 Отримати хряка", callback_data="startgrow"),
                   types.InlineKeyboardButton("🎮 Відкрити Web App", web_app=types.WebAppInfo(_webapp_url())))
        markup.add(types.InlineKeyboardButton("📜 Усі команди", callback_data="helpsec_main"),
                   types.InlineKeyboardButton("🎁 Запросити друга", callback_data="invitelink"))
    else:
        markup.add(types.InlineKeyboardButton("🐷 Отримати хряка", callback_data="startgrow"),
                   types.InlineKeyboardButton("📜 Усі команди", callback_data="helpsec_main"))
    markup.add(types.InlineKeyboardButton(no_translate(i18n.LANG_BUTTON_TEXT), callback_data="langmenu"))
    return markup


_REF_REPLIES = {
    'ok': ("🎁 Тебе запросив друг! Погодуй свого хряка в 3 різні дні, "
           "і ви обидва отримаєте 🍎 вітаміни ×5 і 💰 100 монет, а поки йде новорічний івент, ще й 10 ❄️ сніжинок."),
    'not_new': "ℹ️ Ти вже граєш, тож бонус за запрошення не нараховується.",
    'already': "ℹ️ Тебе вже запросили раніше, бонус за запрошення вже чекає на тебе.",
    'self': "ℹ️ Це твоє власне посилання. Надішли його другові!",
}


@bot.message_handler(commands=['start'])
def start(message):
    logger.info(f"📍 /start отримано від {message.from_user.id}")
    private = message.chat.type == 'private'
    arg = ((message.text or '').split()[1:2] or [''])[0]
    # Перехід з групи за кнопкою Web App: t.me/<бот>?start=webapp
    if private and arg == 'webapp':
        return webapp_cmd(message)

    ref_note = ''
    if private:
        _auto_language(message.from_user)
        if arg.startswith('ref_') and arg[4:].isdigit():
            code = referrals.register(message.from_user.id, int(arg[4:]))
            logger.info(f"🎁 Запрошення {arg} для {message.from_user.id}: {code}")
            if code in _REF_REPLIES:
                ref_note = "\n\n" + _REF_REPLIES[code]

    if private:
        text = ("🐷 <b>Привіт! Я TrashBot.</b>\n\n"
                "У кожному чаті кожен вирощує свого хряка: годуй його раз на 12 годин, "
                "змагайся з друзями в дуелях і в топі, грай у казино, вступай у гільдії.\n\n"
                "Найцікавіше в групі: додай мене туди й напиши /grow.")
    else:
        text = ("🐷 <b>Я TrashBot.</b>\n\n"
                "Кожен тут може завести свого хряка й годувати його раз на 12 годин. "
                "Натисни кнопку нижче або напиши /grow.")
    bot.reply_to(message, text + ref_note, parse_mode="HTML", reply_markup=_start_markup(private))


@bot.callback_query_handler(func=lambda call: call.data == 'startgrow')
def start_grow_callback(call):
    """Кнопка «Отримати хряка» з /start: хряк для того, хто натиснув, у цьому чаті."""
    try:
        text, markup = grow_reply(call.from_user, call.message.chat.id)
        bot.answer_callback_query(call.id)
        mention = f'<a href="tg://user?id={call.from_user.id}">{_html_escape(call.from_user.first_name or "")}</a>'
        bot.send_message(call.message.chat.id, f"{mention}\n\n{text}", parse_mode="HTML", reply_markup=markup)
    except Exception as e:
        logger.error(f"❌ Кнопка startgrow: {e}", exc_info=True)
        bot.answer_callback_query(call.id, "❌ Не вдалося, спробуй /grow", show_alert=True)


def _invite_text(user_id):
    link = f"https://t.me/{bot_username()}?start=ref_{user_id}"
    invited, rewarded = referrals.stats(user_id)
    return ("🎁 <b>Запроси друга в TrashBot</b>\n\n"
            "Твоє посилання:\n" + no_translate(link) + "\n\n"
            "Коли друг уперше відкриє бота за цим посиланням і погодує свого хряка в 3 різні дні, "
            "ви обидва отримаєте 🍎 вітаміни ×5 і 💰 100 монет, а поки йде новорічний івент, ще й 10 ❄️ сніжинок.\n\n"
            f"👥 Запрошено: {invited}\n"
            f"✅ З нагородою: {rewarded}")


# ---------- ⬆️ Прокачка хряка (/upgrade) ----------

UPG_MAX_TOTAL = sum(u['max'] for u in upgrades.UPGRADES.values())


def upgrade_menu(user_id, chat_id):
    """Текст (HTML) і кнопки меню прокачки. (None, None), якщо хряка в цьому чаті немає."""
    hryak = get_hryak(user_id, chat_id)
    if not hryak:
        return None, None
    levels = upgrades.get_levels(user_id, chat_id)
    total, title = upgrades.tier_of(levels)
    cur = get_user_currency(user_id, chat_id)
    coins = cur['coins'] if cur else 0
    name = no_translate(_html_escape(str(hryak.get('name') or '')))
    lines = [
        f"⬆️ <b>Прокачка хряка</b> {name}",
        f"{title} · рівнів: {total}/{UPG_MAX_TOTAL}",
        f"💰 Баланс: {coins} монет",
        "",
    ]
    markup = types.InlineKeyboardMarkup(row_width=2)
    buttons = []
    for uid in upgrades.ORDER:
        u = upgrades.UPGRADES[uid]
        lv = levels.get(uid, 0)
        price = upgrades.next_price(uid, lv)
        lines.append(f"{u['emoji']} <b>{u['name']}</b> {lv}/{u['max']}: {upgrades.effect_text(uid, lv)}")
        if price is None:
            lines.append("      ✅ максимум")
        else:
            mark = "" if coins >= price else " 🔒"
            lines.append(f"      ➡️ {upgrades.effect_text(uid, lv + 1)} · {price} 💰{mark}")
            buttons.append(types.InlineKeyboardButton(
                f"{u['emoji']} {u['name']} · {price}", callback_data=f"upg_{uid}_{user_id}"))
    lines += ["", "Тисни кнопку, щоб купити рівень. Прокачка своя для хряка в кожному чаті."]
    if buttons:
        markup.add(*buttons)
    return "\n".join(lines), markup


UPG_RESULT = {
    'max': "✅ Це вже максимальний рівень.",
    'no_coins': "💸 Не вистачає монет.",
    'error': "❌ Не вийшло, монети повернуто. Спробуй ще раз.",
}


def _buy_upgrade(user_id, chat_id, upg_id):
    """Купує рівень. Повертає (код, текст для гравця)."""
    code, level, price = upgrades.buy(
        user_id, chat_id, upg_id, spend_coins,
        lambda u, c, p: add_coins(u, c, p, apply_skin_bonus=False))
    if code == 'ok':
        u = upgrades.UPGRADES[upg_id]
        return code, f"⬆️ {u['emoji']} {u['name']} → рівень {level}: {upgrades.effect_text(upg_id, level)} (-{price} 💰)"
    if code == 'no_coins':
        return code, f"💸 Не вистачає монет: треба {price}."
    return code, UPG_RESULT.get(code, UPG_RESULT['error'])


@bot.message_handler(commands=['upgrade'])
def upgrade_cmd(message):
    try:
        user_id = message.from_user.id
        chat_id = message.chat.id
        parts = (message.text or '').split(maxsplit=1)
        if len(parts) > 1:
            upg_id = upgrades.ALIASES.get(parts[1].strip().lower())
            if not upg_id:
                bot.reply_to(message, "🤔 Такої прокачки немає. Напиши /upgrade, щоб побачити список.")
                return
            if not get_hryak(user_id, chat_id):
                bot.reply_to(message, "🐷 У тебе ще немає хряка в цьому чаті. Напиши /grow!")
                return
            _, msg = _buy_upgrade(user_id, chat_id, upg_id)
            bot.reply_to(message, msg)
        text, markup = upgrade_menu(user_id, chat_id)
        if text is None:
            bot.reply_to(message, "🐷 У тебе ще немає хряка в цьому чаті. Напиши /grow!")
            return
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=markup)
    except Exception as e:
        logger.error(f"❌ /upgrade: {e}", exc_info=True)
        bot.reply_to(message, "❌ Прокачка зараз недоступна, спробуй пізніше.")


@bot.callback_query_handler(func=lambda call: (call.data or '').startswith('upg_'))
def upgrade_callback(call):
    try:
        _, upg_id, owner = call.data.rsplit('_', 2)
        owner = int(owner)
    except (ValueError, AttributeError):
        bot.answer_callback_query(call.id)
        return
    if call.from_user.id != owner:
        bot.answer_callback_query(call.id, "🐷 Це не твій хряк. Напиши /upgrade, щоб прокачати свого.",
                                  show_alert=True)
        return
    if upg_id not in upgrades.UPGRADES:
        bot.answer_callback_query(call.id)
        return
    chat_id = call.message.chat.id
    try:
        code, msg = _buy_upgrade(owner, chat_id, upg_id)
        bot.answer_callback_query(call.id, msg, show_alert=(code != 'ok'))
        if code == 'ok':
            text, markup = upgrade_menu(owner, chat_id)
            if text:
                try:
                    bot.edit_message_text(text, chat_id, call.message.message_id,
                                          parse_mode="HTML", reply_markup=markup)
                except Exception as e:
                    logger.warning(f"⚠️ /upgrade: не вдалося оновити меню: {str(e)[:120]}")
    except Exception as e:
        logger.error(f"❌ upgrade_callback: {e}", exc_info=True)
        try:
            bot.answer_callback_query(call.id, "❌ Не вийшло, спробуй ще раз.")
        except Exception:
            pass


@bot.message_handler(commands=['invite'])
def invite_cmd(message):
    try:
        if not referrals.has_any_pig(message.from_user.id):
            bot.reply_to(message, "🐷 Спершу заведи хряка (/grow), а потім запрошуй друзів.")
            return
        bot.reply_to(message, _invite_text(message.from_user.id), parse_mode="HTML",
                     disable_web_page_preview=True)
    except Exception as e:
        logger.error(f"❌ /invite: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося зробити посилання, спробуй пізніше.")


@bot.callback_query_handler(func=lambda call: call.data == 'invitelink')
def invite_callback(call):
    bot.answer_callback_query(call.id)
    if not referrals.has_any_pig(call.from_user.id):
        bot.send_message(call.message.chat.id, "🐷 Спершу заведи хряка (/grow), а потім запрошуй друзів.")
        return
    bot.send_message(call.message.chat.id, _invite_text(call.from_user.id), parse_mode="HTML",
                     disable_web_page_preview=True)


REF_VITAMINS = 5
REF_COINS = 100
REF_FLAKES = 10


def referral_reward_after_feed(user_id, chat_id):
    """Після годування: якщо новачок погодував у 3-й різний день, нагороджуємо обох."""
    try:
        res = referrals.note_feed(user_id)
        if not res:
            return
        inviter_id, inviter_ok = res
        flakes = REF_FLAKES if christmas_event() else 0
        add_to_inventory(user_id, chat_id, 'vitamins', REF_VITAMINS)
        add_coins(user_id, chat_id, REF_COINS, apply_skin_bonus=False)
        if flakes:
            add_event_progress(user_id, chat_id, 'christmas', flakes)
        gift = "🍎 вітаміни ×5, 💰 100 монет і 10 ❄️ сніжинок" if flakes else "🍎 вітаміни ×5 і 💰 100 монет"
        try:
            bot.send_message(user_id, f"🎁 Ти погодував хряка 3 різні дні! Бонус за запрошення: {gift}.")
        except Exception as e:
            logger.info(f"ℹ️ Новачку {user_id} не надіслано: {e}")
        if inviter_ok:
            inv_chat = referrals.best_pig_chat(inviter_id) or inviter_id
            add_to_inventory(inviter_id, inv_chat, 'vitamins', REF_VITAMINS)
            add_coins(inviter_id, inv_chat, REF_COINS, apply_skin_bonus=False)
            if flakes:
                add_event_progress(inviter_id, inv_chat, 'christmas', flakes)
            try:
                bot.send_message(inviter_id, f"🎁 Твій друг погодував хряка 3 різні дні! Тобі: {gift}.")
            except Exception as e:
                logger.info(f"ℹ️ Запрошувачу {inviter_id} не надіслано: {e}")
        logger.info(f"🎁 Нагорода за запрошення: новачок {user_id}, запрошувач {inviter_id} ({inviter_ok})")
    except Exception as e:
        logger.error(f"❌ Нагорода за запрошення: {e}", exc_info=True)


# ============================================
# 📜 /help: розділи кнопками, редагує те саме повідомлення
# ============================================
# Описи команд ті самі, що в підказках Telegram, тож переклад en/ru уже є.
HELP_SECTIONS = [
    ('pig', "🐷 Хряк", [
        ('grow', "Отримати хряка"), ('feed', "Нагодувати хряка (/feed 10 — 10 разів енергетиками)"),
        ('my', "Мій хряк"), ('name', "Перейменувати хряка"),
        ('hryaketop', "Топ хряків чату"), ('globaltop', "Глобальний топ хряків"),
        ('achievements', "Досягнення"), ('mystats', "Моя статистика"),
        ('duel', "Дуель хряків"), ('duelteambattle', "Командна дуель"),
        ('upgrade', "Прокачка хряка"),
    ]),
    ('eco', "💰 Економіка", [
        ('balance', "Баланс монет і XP"), ('daily', "Щоденний бонус"),
        ('quests', "3 квести на сьогодні (нагорода сама)"), ('questclaim', "Забрати незабрані нагороди"),
        ('shop', "Магазин"), ('buy', "Купити предмет"),
        ('inventory', "Інвентар"), ('use', "Використати предмет (/use energy 10 — 10 енергетиків)"),
        ('skins', "Мої скіни"), ('buyskin', "Купити скін"), ('equipskin', "Одягнути скін"),
        ('iteminfo', "Що дає кожен скін і предмет"),
        ('trade', "Обмін монетами"), ('trades', "Активні трейди"),
        ('item_trade', "Обмін предметами"), ('skintrade', "Обмін скінами"),
        ('convert', "Обміняти монети на CRYPTO"), ('crypto', "Крипто-баланс"),
    ]),
    ('games', "🎰 Казино та ігри", [
        ('roulette', "Рулетка"), ('lottery', "Лотерея"),
        ('casino', "Приватне казино"), ('casino_play', "Грати в казино"),
        ('casino_create', "Створити казино"),
        ('quiz', "Вікторина"), ('quizstats', "Статистика вікторини"),
        ('boss', "Бос-дуелі"), ('tournament', "Турніри"),
    ]),
    ('events', "🎄 Івенти", [
        ('events', "Сезонні івенти"), ('advent', "Адвент-календар (14.12–14.01)"), ('snowball', "Кинути сніжку (до 14 січня)"),
        ('eventjoin', "Приєднатися до івенту"),
        ('eventprogress', "Мій прогрес в івентах"), ('eventsclaim', "Забрати нагороду за івент"),
    ]),
    ('family', "💕 Генетика й діти", [
        ('trachen', "Трахензебітен (спарювання)"), ('pregnancies', "Вагітні хряки"),
        ('claimchildren', "Забрати дітей після пологів"), ('breed', "Схрестити хряків"),
        ('genes', "Гени хряка"), ('children', "Мої діти"),
        ('childinfo', "Інформація про дитину"), ('childtrain', "Тренувати дитину"),
        ('childduel', "Дуель дитини"), ('childraid', "Відправити дитину в рейд"),
        ('childclaim', "Нагорода за рейд"), ('childmarry', "Одружити дітей"),
        ('childbonus', "Бонуси від дітей"), ('childtop', "Топ дітей"),
        ('renamechild', "Перейменувати дитину"), ('genetics_menu', "Меню генетики"),
    ]),
    ('guild', "🏰 Гільдії", [
        ('guild', "Моя гільдія"), ('guild_menu', "Меню гільдії"),
        ('createguild', "Створити гільдію"), ('guildjoin', "Вступити в гільдію"),
        ('guildleave', "Вийти з гільдії"), ('guildtop', "Топ гільдій"),
        ('contribute', "Внесок у гільдію"),
    ]),
    ('war', "⚔️ Війни гільдій", [
        ('guild_territories', "Карта територій"), ('guild_capture', "Захопити територію"),
        ('guild_warriors', "Армія гільдії"), ('warriors_menu', "Меню армії"),
        ('guild_war_declare', "Оголосити війну"), ('guild_war_status', "Стан війни"),
        ('guild_war_battle', "Бій у війні (раз на добу)"),
        ('guild_boss_attack', "Атакувати боса гільдії"), ('items_menu', "Меню предметів"),
    ]),
    ('pigs', "🐽 Свині", [
        ('pig', "Випадкова гіфка зі свинею"), ('piglet', "Гіфка з поросятами"),
        ('svinki', "Відео зі свинячих каналів"), ('pigtime', "Щоденна свиня в обраний час"),
    ]),
    ('fun', "😈 Треш", [
        ('pidor', "Хто сьогодні підор"), ('roast', "Жорстке приниження"),
        ('insult', "Образливе слово"), ('hardinsult', "Дуже жорсткі образи"),
        ('slap', "Дати ляпаса"), ('rate', "Оцінка людини"),
        ('fortune', "Передбачення"), ('whosgay', "Хто гей сьогодні"),
        ('fact', "Випадковий факт"), ('choose', "Обрати когось"),
        ('random', "Випадковий учасник"), ('kickme', "Вигнати себе"),
        ('compliment', "Комплімент"), ('excuse', "Відмазка дня"),
        ('8ball', "Магічна куля"), ('horoscope', "Гороскоп на день"),
        ('today', "Герой і лох дня"), ('titles', "Титули чату за весь час"),
        ('hallofshame', "Хто найчастіше в /top"), ('week', "Тижнева мета з нагородами"),
        ('chatquest', "Спільний квест чату на тиждень"),
        ('valentine', "Валентинка людині (у лютому дає сердечка)"), ('quizparty', "Вікторина на весь чат"),
        ('race', "Перегони хряків за енергетики"), ('season', "Сезон чату: місячний рейтинг"),
        ('addphrase', "Додати свою фразу (схвалює адмін)"),
    ]),
    ('chat', "📊 Чат і адміни", [
        ('top', "Рейтинг чату"), ('stats', "Статистика чату"),
        ('leaderboard', "Топ за тиждень"), ('activity', "Активність чату"),
        ('members', "Учасники чату"), ('id', "Дізнатися ID"),
        ('mute', "Замутити (адміни)"), ('ban', "Забанити (адміни)"),
        ('warn', "Попередження (адміни)"), ('provin', "Дати провину (адміни)"),
    ]),
    ('stars', "⭐ Донат", [
        ('stars', "Донат за зірки: монети, скіни, значки"), ('donate', "Підтримати на свою суму (/donate 50)"),
        ('mystars', "Мої покупки за зірки"), ('badge', "Обрати значок біля імені"),
        ('paysupport', "Підтримка оплат і повернення"),
    ]),
    ('settings', "⚙️ Налаштування", [
        ('start', "Запустити бота"), ('menu', "Меню команд"),
        ('language', "Змінити мову / Language / Язык"), ('webapp', "Відкрити Web App"),
        ('invite', "Запросити друга"), ('settings', "Налаштування чату (адміни)"),
    ]),
]
_HELP_BY_KEY = {key: (title, cmds) for key, title, cmds in HELP_SECTIONS}


def _help_commands_url():
    return os.environ.get('COMMANDS_URL', 'https://trashbot-commands.onrender.com')


def _help_main():
    import html as _html
    text = ("📜 <b>Допомога TrashBot</b>\n\n"
            "Обери розділ, і я покажу його команди з поясненнями.")
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(*[types.InlineKeyboardButton(title, callback_data=f"helpsec_{key}")
                 for key, title, _ in HELP_SECTIONS])
    markup.add(types.InlineKeyboardButton("📋 Відкрити всі команди", url=_help_commands_url()))
    return text, markup


def _help_section(key):
    import html as _html
    title, cmds = _HELP_BY_KEY[key]
    lines = [f"<b>{_html.escape(title)}</b>", ""]
    for cmd, desc in cmds:
        lines.append(f"/{cmd} — {_html.escape(desc)}")
    text = "\n".join(lines)
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(types.InlineKeyboardButton("◀️ Назад", callback_data="helpsec_main"),
               types.InlineKeyboardButton("📋 Відкрити всі команди", url=_help_commands_url()))
    return text, markup


@bot.message_handler(commands=['help'])
def help_cmd(message):
    text, markup = _help_main()
    bot.reply_to(message, text, parse_mode="HTML", reply_markup=markup)


@bot.callback_query_handler(func=lambda call: call.data.startswith('helpsec_'))
def help_section_callback(call):
    key = call.data[len('helpsec_'):]
    if key == 'main':
        text, markup = _help_main()
    elif key in _HELP_BY_KEY:
        text, markup = _help_section(key)
    else:
        bot.answer_callback_query(call.id)
        return
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id,
                              parse_mode="HTML", reply_markup=markup)
    finally:
        bot.answer_callback_query(call.id)


@bot.message_handler(commands=['members'])
def show_members(message):
    """Показати всіх учасників чату"""
    users = get_chat_members(message)
    if len(users) <= 20:
        text = "👥 Учасники чату:\n" + "\n".join(users)
    else:
        text = f"👥 Учасники чату ({len(users)} осіб):\n" + "\n".join(users[:20]) + f"\n... і ще {len(users) - 20}"
    bot.reply_to(message, text)


@bot.message_handler(commands=['userinfo'])
def userinfo_cmd(message):
    """Отримати інформацію про користувача за ID"""
    global stats_data, chat_members_cache

    try:
        parts = message.text.split()

        if len(parts) < 2:
            bot.reply_to(message, """ℹ️ **ІНФОРМАЦІЯ ПРО КОРИСТУВАЧА**

Використання: /userinfo <ID>

Де знайти ID:
1. /members - показати всіх учасників
2. Знайти ID потрібного користувача
3. /userinfo <ID> - отримати інформацію

Приклад: /userinfo 123456789""")
            return

        user_id = int(parts[1])
        chat_id = message.chat.id

        # Шукаємо користувача в статистиці
        user_info = None
        for key, data in stats_data.items():
            # Перевіряємо чи це словник
            if isinstance(data, dict):
                if data.get('user_id') == user_id and data.get('chat_id') == chat_id:
                    user_info = data
                    break

        if not user_info:
            # Шукаємо в кеші учасників
            if chat_id in chat_members_cache:
                for member in chat_members_cache[chat_id]:
                    if isinstance(member, dict) and member.get('user_id') == user_id:
                        user_info = member
                        break

        if not user_info:
            bot.reply_to(message, f"❌ Користувача з ID {user_id} не знайдено в цьому чаті!")
            return

        username = user_info.get('username', 'Немає')
        first_name = user_info.get('first_name', user_info.get('username', 'Невідомо'))
        count = user_info.get('count', 0)
        first_message = user_info.get('first_message', 0)

        # Форматуємо дату
        if first_message and first_message > 0:
            first_msg_date = time.strftime('%d.%m.%Y %H:%M', time.localtime(first_message))
        else:
            first_msg_date = 'Невідомо'

        text = f"""👤 **ІНФОРМАЦІЯ ПРО КОРИСТУВАЧА**

**ID:** `{user_id}`
**Юзернейм:** {escape_md_legacy(username) if username != 'Немає' else 'Не вказано'}
**Ім'я:** {escape_md_legacy(first_name)}

**Статистика в чаті:**
📝 Повідомлень: {count}
📅 Перше повідомлення: {first_msg_date}

**Команди:**
/userinfo <ID> - інформація про користувача
/members - список усіх учасників"""

        bot.reply_to(message, text, parse_mode="Markdown")

    except ValueError:
        bot.reply_to(message, "❌ Невірний формат ID! ID має бути числом.")
    except Exception as e:
        logger.error(f"❌ Помилка /userinfo: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['id'])
def get_id_cmd(message):
    """Отримати ID користувача"""
    try:
        user_id = message.from_user.id
        username = escape_md_legacy(f"@{message.from_user.username}" if message.from_user.username else message.from_user.first_name)
        
        # Якщо є reply - показуємо ID іншого користувача
        if message.reply_to_message:
            reply_user = message.reply_to_message.from_user
            reply_id = reply_user.id
            reply_username = escape_md_legacy(f"@{reply_user.username}" if reply_user.username else reply_user.first_name)
            
            text = f"""🆔 ID КОРИСТУВАЧІВ

**Ваш ID:**
ID: `{user_id}`
Юзернейм: {username}

**ID користувача з reply:**
ID: `{reply_id}`
Юзернейм: {reply_username}

**Команди:**
/id - дізнатися свій ID
/id (у відповідь) - дізнатися ID іншого"""
        else:
            text = f"""🆔 ВАШ ID

**ID:** `{user_id}`
**Юзернейм:** {username}

**Команди:**
/id - дізнатися свій ID
/id (у відповідь) - дізнатися ID іншого
/userinfo <ID> - інформація про користувача"""
        
        bot.reply_to(message, text, parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ Помилка /id: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['clearcache'])
def clear_cache(message):
    """Очистити кеш учасників і завантажити наново"""
    chat_id = message.chat.id
    if chat_id in chat_members_cache:
        del chat_members_cache[chat_id]
        if chat_id in chat_member_ids:
            del chat_member_ids[chat_id]
        bot.reply_to(message, "✅ Кеш учасників очищено! Тепер я завантажу новий список.")
    else:
        bot.reply_to(message, "✅ Кеш і так чистий. Завантажую свіжий список учасників...")

    # Завантажуємо всіх учасників автоматично
    try:
        fetch_all_chat_members(message)
        print(f"✅ Оновлено кеш учасників для чату {chat_id}")
    except Exception as e:
        print(f"❌ Помилка завантаження учасників: {e}")


@bot.message_handler(commands=['debug_cache'])
def debug_cache_cmd(message):
    """Показати вміст кешу для діагностики (адмін)"""
    if not is_admin(message.from_user.id):
        bot.reply_to(message, "❌ Доступ заборонено! Тільки адмін.")
        return
    
    chat_id = message.chat.id
    
    text = f"🔍 **Кеш для чату {chat_id}**:\n\n"
    
    # Показуємо chat_members_cache
    if chat_id in chat_members_cache:
        members = chat_members_cache[chat_id]
        text += f"👥 Учасники ({len(members)}):\n"
        for m in members[:10]:
            text += f"  • {m}\n"
        if len(members) > 10:
            text += f"  ... і ще {len(members) - 10}\n"
    else:
        text += "❌ Учасники не завантажені\n"
    
    text += "\n"
    
    # Показуємо chat_member_ids
    if chat_id in chat_member_ids:
        ids = chat_member_ids[chat_id]
        text += f"🆔 User IDs ({len(ids)}):\n"
        for username, uid in list(ids.items())[:10]:
            text += f"  • {username}: `{uid}`\n"
        if len(ids) > 10:
            text += f"  ... і ще {len(ids) - 10}\n"
    else:
        text += "❌ User IDs не збережені\n"
    
    bot.reply_to(message, text, parse_mode="Markdown")


@bot.message_handler(commands=['adduser'])
def add_user(message):
    """Додати юзернейма в список чату"""
    chat_id = message.chat.id
    
    # Отримуємо юзернейм з reply або з тексту
    if message.reply_to_message:
        user = message.reply_to_message.from_user
        if user.username:
            username = f"@{user.username}"
        else:
            username = user.first_name
    elif message.text and len(message.text.split()) > 1:
        username = message.text.split()[1]
        if not username.startswith('@'):
            username = f"@{username}"
    else:
        bot.reply_to(message, "❌ Використовуй: /adduser @username або відповідай на повідомлення")
        return
    
    # Ініціалізуємо список якщо немає
    if chat_id not in manual_users:
        manual_users[chat_id] = []
    
    # Додаємо якщо ще немає
    if username not in manual_users[chat_id]:
        manual_users[chat_id].append(username)
        bot.reply_to(message, f"✅ {username} додано в список чату!")
        
        # Зберігаємо в БД
        save_manual_users_to_db(manual_users)
        
        # Оновлюємо кеш
        if chat_id in chat_members_cache:
            if username not in chat_members_cache[chat_id]:
                chat_members_cache[chat_id].append(username)
    else:
        bot.reply_to(message, f"⚠️ {username} вже в списку")


@bot.message_handler(commands=['removeuser'])
def remove_user(message):
    """Видалити юзернейма зі списку чату"""
    chat_id = message.chat.id
    
    if message.text and len(message.text.split()) > 1:
        username = message.text.split()[1]
        if not username.startswith('@'):
            username = f"@{username}"
    else:
        bot.reply_to(message, "❌ Використовуй: /removeuser @username")
        return
    
    if chat_id in manual_users and username in manual_users[chat_id]:
        manual_users[chat_id].remove(username)
        bot.reply_to(message, f"✅ {username} видалено зі списку!")
        
        # Зберігаємо в БД
        save_manual_users_to_db(manual_users)
        
        # Оновлюємо кеш
        if chat_id in chat_members_cache and username in chat_members_cache[chat_id]:
            chat_members_cache[chat_id].remove(username)
    else:
        bot.reply_to(message, f"⚠️ {username} не знайдено в списку")


@bot.message_handler(commands=['mute'])
def mute_user(message):
    """Замутити користувача (реальний мут, тільки для адмінів)"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    # Перевіряємо чи адмін
    if not is_group_admin(chat_id, user_id):
        bot.reply_to(message, "❌ Ця команда тільки для адміністраторів!")
        return

    # Отримуємо користувача з reply
    if message.reply_to_message:
        user = message.reply_to_message.from_user
        target_id = user.id
        target_name = f"@{user.username}" if user.username else user.first_name
    else:
        bot.reply_to(message, "❌ Відповідай на повідомлення з командою /mute!\n\nПриклад:\n/mute 10 (відповідь на повідомлення)")
        return

    # Не можна замутити самого себе або бота
    if target_id == user_id:
        bot.reply_to(message, "❌ Не можна замутити самого себе!")
        return

    bot_me = bot.get_me()
    if target_id == bot_me.id:
        bot.reply_to(message, "❌ Не можна замутити бота!")
        return

    # Отримуємо час муту з тексту (друге слово після команди)
    try:
        parts = message.text.split()
        if len(parts) > 1 and parts[1].isdigit():
            minutes = int(parts[1])
        else:
            minutes = 10  # За замовчуванням 10 хв
    except (ValueError, IndexError):
        minutes = 10

    # Реальний мут через Telegram API
    try:
        bot.restrict_chat_member(
            chat_id,
            target_id,
            until_date=int(time.time() + (minutes * 60)),
            can_send_messages=False,
            can_send_media_messages=False,
            can_send_other_messages=False,
            can_add_web_page_previews=False
        )
        bot.reply_to(message, f"🔇 {target_name} замучено на {minutes} хв! Тепер не може писати в чаті!")
    except Exception as e:
        bot.reply_to(message, f"❌ Не вдалося замутити: {e}")


@bot.message_handler(commands=['unmute'])
def unmute_user(message):
    """Розмутити користувача (реальний мут, тільки для адмінів)"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    # Перевіряємо чи адмін
    if not is_group_admin(chat_id, user_id):
        bot.reply_to(message, "❌ Ця команда тільки для адміністраторів!")
        return

    # Отримуємо користувача з reply
    if message.reply_to_message:
        user = message.reply_to_message.from_user
        target_id = user.id
        target_name = f"@{user.username}" if user.username else user.first_name
    else:
        bot.reply_to(message, "❌ Відповідай на повідомлення з командою /unmute!")
        return

    # Не можна розмутити самого себе або бота
    if target_id == user_id:
        bot.reply_to(message, "❌ Не можна розмутити самого себе!")
        return

    bot_me = bot.get_me()
    if target_id == bot_me.id:
        bot.reply_to(message, "❌ Не можна розмутити бота!")
        return

    # Знімаємо мут через API
    try:
        bot.restrict_chat_member(
            chat_id,
            target_id,
            can_send_messages=True,
            can_send_media_messages=True,
            can_send_other_messages=True,
            can_add_web_page_previews=True
        )
        bot.reply_to(message, f"✅ {target_name} розмучено! Тепер може писати (але краще б подумав)")
    except Exception as e:
        bot.reply_to(message, f"❌ Не вдалося розмутити: {e}")


@bot.message_handler(commands=['provin'])
def provin_user(message):
    """Провина - бот відповідає образою на кожне повідомлення (тільки для адмінів)"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    # Перевіряємо чи адмін
    if not is_group_admin(chat_id, user_id):
        bot.reply_to(message, "❌ Ця команда тільки для адміністраторів!")
        return

    # Отримуємо користувача з reply
    if message.reply_to_message:
        user = message.reply_to_message.from_user
        target_id = user.id
        target_name = f"@{user.username}" if user.username else user.first_name
    else:
        bot.reply_to(message, "❌ Відповідай на повідомлення з командою /provin!\n\nПриклад:\n/provin 10 (відповідь на повідомлення)")
        return

    # Не можна дати провину самому собі або боту
    if target_id == user_id:
        bot.reply_to(message, "❌ Не можна дати провину самому собі!")
        return

    bot_me = bot.get_me()
    if target_id == bot_me.id:
        bot.reply_to(message, "❌ Не можна дати провину боту!")
        return

    # Отримуємо час провини з тексту (друге слово після команди)
    try:
        parts = message.text.split()
        if len(parts) > 1 and parts[1].isdigit():
            minutes = int(parts[1])
        else:
            minutes = 10  # За замовчуванням 10 хв
    except (ValueError, IndexError):
        minutes = 10

    # Встановлюємо провину
    if chat_id not in provin_users:
        provin_users[chat_id] = {}

    expire_time = time.time() + (minutes * 60)
    provin_users[chat_id][target_id] = expire_time

    bot.reply_to(message, f"😈 {target_name} отримав провину на {minutes} хв! Тепер кожне його повідомлення буде образою!")


@bot.message_handler(commands=['unprovin'])
def unprovin_user(message):
    """Зняти провину (тільки для адмінів)"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    # Перевіряємо чи адмін
    if not is_group_admin(chat_id, user_id):
        bot.reply_to(message, "❌ Ця команда тільки для адміністраторів!")
        return

    # Отримуємо користувача з reply
    if message.reply_to_message:
        user = message.reply_to_message.from_user
        target_id = user.id
        target_name = f"@{user.username}" if user.username else user.first_name
    else:
        bot.reply_to(message, "❌ Відповідай на повідомлення з командою /unprovin!")
        return

    # Знімаємо провину
    if chat_id in provin_users and target_id in provin_users[chat_id]:
        del provin_users[chat_id][target_id]
        bot.reply_to(message, f"✅ {target_name} знято провину! Радій бо ти вільний")
    else:
        bot.reply_to(message, f"⚠️ {target_name} не має провини")


@bot.message_handler(commands=['provinlist'])
def list_provin(message):
    """Показати список провинних"""
    chat_id = message.chat.id

    if chat_id not in provin_users or not provin_users[chat_id]:
        bot.reply_to(message, "📭 Немає провинних в цьому чаті")
        return

    text = "😈 Провинні:\n"
    current_time = time.time()

    for uid, expire_time in list(provin_users[chat_id].items()):
        if expire_time > current_time:
            remaining = int((expire_time - current_time) / 60)
            text += f"• {uid} (ще {remaining} хв)\n"
        else:
            del provin_users[chat_id][uid]

    bot.reply_to(message, text)


def offensive_fun_off(message):
    """Адмін групи вимкнув образливі розваги в /settings."""
    try:
        if message.chat.type in ('group', 'supergroup') and not _db.chat_setting(message.chat.id, 'offensive'):
            bot.reply_to(message, "🙅 Адмін вимкнув образливі розваги в цьому чаті (/settings).")
            return True
    except Exception as e:
        logger.warning(f"⚠️ chat_setting: {e}")
    return False


@bot.message_handler(commands=['pidor'])
def pidor(message):
    if offensive_fun_off(message):
        return
    who = get_user_from_message(message)
    reason = pick_fresh(message.chat.id, 'pidor', PIDOR_REASONS)
    bot.reply_to(message, f"🎯 Сьогодні підор — {who} {reason} 🎉")


@bot.message_handler(commands=['roast'])
def roast(message):
    if offensive_fun_off(message):
        return
    who = get_user_from_message(message)
    roast_text = pick_fresh(message.chat.id, 'roast', fun_pool(message.chat.id, 'roast', ROASTS))
    bot.reply_to(message, f"🔥 {who}, {roast_text} 🔥")


@bot.message_handler(commands=['insult'])
def insult(message):
    if offensive_fun_off(message):
        return
    who = get_user_from_message(message)
    insult_text = pick_fresh(message.chat.id, 'insult', fun_pool(message.chat.id, 'insult', INSULTS))
    bot.reply_to(message, f"💢 {who}, {insult_text} 💢")


@bot.message_handler(commands=['hardinsult'])
def hard_insult(message):
    if offensive_fun_off(message):
        return
    who = get_user_from_message(message)
    insult_text = pick_fresh(message.chat.id, 'hardinsult', fun_pool(message.chat.id, 'hardinsult', HARD_INSULTS))
    bot.reply_to(message, f"🖕 {who}, {insult_text} 🖕")


@bot.message_handler(commands=['rate'])
def rate(message):
    rating = random.randint(1, 10)
    comment = random.choice(RATE_COMMENTS[rating])
    who = get_user_from_message(message)
    bot.reply_to(message, f"⭐ {who}: {comment}")


@bot.message_handler(commands=['fortune'])
def fortune(message):
    who = get_user_from_message(message)
    bot.reply_to(message, f"🔮 {who}, {pick_fresh(message.chat.id, 'fortune', fun_pool(message.chat.id, 'fortune', FORTUNES))}")


@bot.message_handler(commands=['whosgay'])
def whosgay(message):
    if offensive_fun_off(message):
        return
    who = get_user_from_message(message)
    reason = pick_fresh(message.chat.id, 'whosgay', GAY_REASONS)
    bot.reply_to(message, f"🏳️‍🌈 {who} — гей сьогодні, {reason} 🏳️‍🌈")


@bot.message_handler(commands=['random'])
def random_user(message):
    user = get_random_user(message)
    bot.reply_to(message, f"🎲 Випадковий юзер: {user}")


@bot.message_handler(commands=['kickme'])
def kickme(message):
    bot.reply_to(message, pick_fresh(message.chat.id, 'kickme', KICKME_PHRASES))


@bot.message_handler(commands=['slap'])
def slap(message):
    if offensive_fun_off(message):
        return
    who = get_user_from_message(message)
    bot.reply_to(message, f"👋 {who}, {pick_fresh(message.chat.id, 'slap', fun_pool(message.chat.id, 'slap', SLAP_PHRASES))}")


# Теми для /fact <тема>: перша тема, чиє слово є у факті (свині перш за все)
FACT_TOPIC_WORDS = [
    ('свині', ('Свин', 'свин')),
    ('Україна', ('Україн', 'Київ', 'Києв', 'Мрія', 'Щедрик', 'борщ', 'українськ')),
    ('техніка', ("комп'ютер", 'SMS', 'домен', 'Python', 'YouTube', 'QWERTY', 'WWW', 'iPhone', 'робот', 'біткоїн')),
    ('тварини', ('осьминог', 'Восьминог', 'Акул', 'Коал', 'Фламінго', 'Слон', 'Калан', 'Мурах', 'кальмар',
                 'жираф', 'Колібрі', 'пінгвін', 'Вомбат', 'Риби', 'морських зір', 'Медуз', 'Тихоход', 'Ворон',
                 'Сови', 'Коти', 'собак', 'кит', 'Кенгуру', 'Гриби')),
    ('історія', ('Клеопатр', 'Оксфорд', 'Наполеон', 'Вікінг', 'війна', 'Статуя', 'паперові гроші', 'ялинку', 'Ялинку')),
    ('космос', ('Венер', 'Сатурн', 'Сонц', 'Сонячн', 'Місяц', 'Нептун', 'Плутон', 'Чумацьк', 'Всесвіт', 'Земля не')),
    ('їжа', ('Мед ', 'банан', 'Кавов', 'Арахіс', 'Помідор', 'Картопл', 'Морква', 'Шоколад')),
    ('людина', ('Мозок', 'кісток', 'Нігті', 'Вени', 'ДНК людини')),
]
FACT_TOPIC_ALIASES = {
    'свині': 'свині', 'свиня': 'свині', 'pigs': 'свині', 'pig': 'свині', 'свиньи': 'свині',
    'тварини': 'тварини', 'animals': 'тварини', 'животные': 'тварини',
    'космос': 'космос', 'space': 'космос',
    'історія': 'історія', 'history': 'історія', 'история': 'історія',
    'техніка': 'техніка', 'tech': 'техніка', 'техника': 'техніка',
    'україна': 'Україна', 'ukraine': 'Україна', 'украина': 'Україна',
    'їжа': 'їжа', 'food': 'їжа', 'еда': 'їжа',
    'людина': 'людина', 'human': 'людина', 'человек': 'людина', 'тіло': 'людина',
}


def _fact_topic(text):
    for topic, words in FACT_TOPIC_WORDS:
        if any(w in text for w in words):
            return topic
    return None


FACTS_BY_TOPIC = {}
for _f in FACTS:
    _t = _fact_topic(_f)
    if _t:
        FACTS_BY_TOPIC.setdefault(_t, []).append(_f)


@bot.message_handler(commands=['fact'])
def fact(message):
    parts = (message.text or '').split(maxsplit=1)
    if len(parts) > 1 and parts[1].strip():
        topic = FACT_TOPIC_ALIASES.get(parts[1].strip().lower())
        if not topic or topic not in FACTS_BY_TOPIC:
            names = ", ".join(t for t, _w in FACT_TOPIC_WORDS if t in FACTS_BY_TOPIC)
            bot.reply_to(message, f"📚 Теми фактів: {names}\nНапиши, наприклад: /fact свині")
            return
        bot.reply_to(message, f"📌 {pick_fresh(message.chat.id, 'fact_' + topic, FACTS_BY_TOPIC[topic])}")
        return
    bot.reply_to(message, f"📌 {pick_fresh(message.chat.id, 'fact', FACTS)}")


@bot.message_handler(commands=['choose'])
def choose(message):
    who = get_random_user(message)
    bot.reply_to(message, f"🎲 Я обираю {who}!")


@bot.message_handler(commands=['такні'])
def takni(message):
    """Команда !такні - бот обирає випадкового юзера і каже Так чи Ні"""
    who = get_random_user(message)
    answer = pick_fresh(message.chat.id, 'takni', TAKNI_ANSWERS)
    bot.reply_to(message, f"🎲 {who}: {answer}")


@bot.message_handler(commands=['top'])
def top(message):
    """Створює рейтинг чату"""
    users = get_chat_members(message)
    if len(users) < 2:
        bot.reply_to(message, "😕 В чаті замало людей для рейтингу")
        return
    
    category = pick_fresh(message.chat.id, 'top', TOP_CATEGORIES)
    top3 = random.sample(users, min(3, len(users)))
    
    text = f"🏆 **ТОП: {category}**\n\n"
    emojis = ["🥇", "🥈", "🥉"]
    for i, user in enumerate(top3):
        text += f"{emojis[i]} {user}\n"
    
    bot.reply_to(message, text, parse_mode="Markdown")
    try:
        _db.top_save(message.chat.id, category, top3)
    except Exception as e:
        logger.warning(f"⚠️ top_save: {e}")


@bot.message_handler(commands=['hallofshame'])
def hall_of_shame(message):
    try:
        rows = _db.top_hall(message.chat.id)
        if not rows:
            bot.reply_to(message, "🏆 Ще ніхто не потрапляв у /top.")
            return
        lines = [f"{no_translate(escape_markdown(n))}: 🥇 {g} разів першим, у трійці {c}" for n, g, c in rows]
        bot.reply_to(message, "🏆 **Зала ганьби**\n\n" + "\n".join(lines), parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ /hallofshame: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося показати.")


@bot.message_handler(commands=['compliment'])
def compliment(message):
    who = get_user_from_message(message)
    bot.reply_to(message, f"💐 {who}, {pick_fresh(message.chat.id, 'compliment', fun_pool(message.chat.id, 'compliment', COMPLIMENTS))} 💐")


@bot.message_handler(commands=['excuse'])
def excuse(message):
    bot.reply_to(message, f"🙄 Відмазка дня: {pick_fresh(message.chat.id, 'excuse', fun_pool(message.chat.id, 'excuse', EXCUSES))}")


@bot.message_handler(commands=['8ball'])
def ball8(message):
    parts = (message.text or '').split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        bot.reply_to(message, "🎱 Спитай щось, наприклад: /8ball Чи виграю я дуель?")
        return
    bot.reply_to(message, f"🎱 Магічна куля каже: {pick_fresh(message.chat.id, '8ball', BALL8_ANSWERS)}")


@bot.message_handler(commands=['horoscope'])
def horoscope(message):
    import hashlib
    if message.reply_to_message:
        target = message.reply_to_message.from_user
    else:
        target = message.from_user
    who = f"@{target.username}" if target.username else (target.first_name or "тебе")
    seed = hashlib.md5(f"{target.id}:{_db._kyiv_day()}".encode()).hexdigest()
    text = HOROSCOPES[int(seed, 16) % len(HOROSCOPES)]
    bot.reply_to(message, f"✨ Гороскоп на сьогодні для {no_translate(who)}:\n{text}")


@bot.message_handler(commands=['today'])
def today_titles(message):
    """Герой і лох дня: обираються один раз на добу серед гравців з хряками в чаті."""
    try:
        if message.chat.type not in ('group', 'supergroup'):
            bot.reply_to(message, "🏅 Герой і лох дня обираються в групі.")
            return
        if offensive_fun_off(message):
            return
        chat_id = message.chat.id
        players = []

        def pick():
            if len(players) < 2:
                return None
            hero, loser = random.sample(players, 2)
            return hero, loser, random.choice(HERO_REASONS), random.choice(LOSER_REASONS)

        row = _db.day_titles(chat_id, _db._kyiv_day())
        if not row:
            players.extend(_db.chat_players(chat_id))
            if len(players) < 2:
                bot.reply_to(message, "😕 У чаті замало гравців з хряками (треба хоча б двоє).")
                return
            row = _db.day_titles(chat_id, _db._kyiv_day(), pick=pick)
        if not row:
            bot.reply_to(message, "❌ Не вдалося обрати, спробуй ще раз.")
            return
        hero, hero_reason, loser, loser_reason = row
        text = (f"🏅 **Герой дня**: {no_translate(escape_markdown(hero))} {hero_reason}\n"
                f"🤡 **Лох дня**: {no_translate(escape_markdown(loser))} {loser_reason}\n\n"
                "Обрано на сьогодні. Завтра — нові титули.")
        bot.reply_to(message, text, parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ /today: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося обрати, спробуй ще раз.")


@bot.message_handler(commands=['titles'])
def titles_cmd(message):
    try:
        rows = _db.title_counts(message.chat.id)
        if not rows:
            bot.reply_to(message, "🏅 Ще ніхто не отримував титулів. Напиши /today")
            return
        lines = [f"{no_translate(escape_markdown(name))}: 🏅 {h} разів герой, 🤡 {l} разів лох" for name, h, l in rows]
        bot.reply_to(message, "🏅 **Титули чату**\n\nХто скільки разів:\n" + "\n".join(lines), parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ /titles: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося показати титули.")


@bot.message_handler(commands=['valentine'])
def valentine_cmd(message):
    try:
        sender = message.from_user
        sender_name = f"@{sender.username}" if sender.username else (sender.first_name or "хтось")
        target_id, target = None, None
        if message.reply_to_message and message.reply_to_message.from_user:
            t = message.reply_to_message.from_user
            target_id = t.id
            target = f"@{t.username}" if t.username else (t.first_name or "")
        else:
            for word in (message.text or '').split()[1:]:
                if word.startswith('@') and len(word) > 1:
                    target = word.split('?')[0].split(',')[0].split('!')[0]
                    break
        if not target:
            bot.reply_to(message, "💌 Кому валентинку? Відповідай на повідомлення людини або напиши /valentine @нік")
            return
        if target_id == sender.id or (sender.username and target.lower() == f"@{sender.username}".lower()):
            bot.reply_to(message, "💌 Собі валентинку не можна. Хоча ти заслуговуєш.")
            return
        phrase = pick_fresh(message.chat.id, 'valentine', VALENTINES)
        text = f"💌 Валентинка від {no_translate(sender_name)} → {no_translate(target)}:\n{phrase} 💘"
        if valentine_event():
            key = f"val_{target_id or target.lower()}"[:60]
            ok, _left = _db.claim_cooldown(sender.id, message.chat.id, key, 86400)
            if ok:
                add_event_progress(sender.id, message.chat.id, 'valentine', 1)
                text += "\n\n💘 Сердечко до івенту: +1"
        bot.reply_to(message, text)
    except Exception as e:
        logger.error(f"❌ /valentine: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося надіслати валентинку.")


QP_QUESTIONS = 5
QP_SECONDS = 20
QP_COINS = 20
QP_COOLDOWN = 3600
_qp_correct = {}   # (chat_id, round_id, q_index) -> індекс правильної відповіді
_qp_wrong = {}     # (chat_id, round_id, q_index) -> {user_id}
_qp_names = {}     # (chat_id, round_id, user_id) -> ім'я


@bot.message_handler(commands=['quizparty'])
def quizparty_cmd(message):
    try:
        if message.chat.type not in ('group', 'supergroup'):
            bot.reply_to(message, "🧠 Вікторина чату працює в групі.")
            return
        chat_id = message.chat.id
        st = _db.quiz_party_state(chat_id)
        if st and st[3]:
            if any(t.name == f"quizparty-{chat_id}" and t.is_alive() for t in threading.enumerate()):
                bot.reply_to(message, "🧠 Вікторина вже йде в цьому чаті.")
                return
            _db.quiz_party_end(chat_id, st[0])  # раунд обірвався перезапуском бота
        now = int(time.time())
        ok, left = _db.claim_cooldown(0, chat_id, 'quizparty', QP_COOLDOWN, now)
        if not ok:
            bot.reply_to(message, f"⏳ Наступна вікторина в цьому чаті через {left // 60 + 1} хв")
            return
        round_id = int(time.time() * 1000)
        if not _db.quiz_party_start(chat_id, round_id):
            _db.release_cooldown(0, chat_id, 'quizparty', now)
            bot.reply_to(message, "🧠 Вікторина вже йде в цьому чаті.")
            return
        offset, qs = QUIZ_SETS.get(i18n.current_lang(), QUIZ_SETS['uk'])
        picks = random.sample(range(len(qs)), min(QP_QUESTIONS, len(qs)))
        bot.reply_to(message, f"🧠 Вікторина чату! {len(picks)} питань, на кожне {QP_SECONDS} секунд. "
                              f"Хто перший відповість правильно, отримає {QP_COINS} монет.")
        threading.Thread(target=_quizparty_run, args=(chat_id, round_id, picks, qs, offset),
                         name=f"quizparty-{chat_id}", daemon=True).start()
    except Exception as e:
        logger.error(f"❌ /quizparty: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося почати вікторину.")


def _quizparty_run(chat_id, round_id, picks, qs, offset):
    scores = {}
    try:
        for qi, idx in enumerate(picks):
            q = qs[idx]
            key = (chat_id, round_id, qi)
            _qp_correct[key] = int(q['correct'])
            _db.quiz_party_set_question(chat_id, round_id, qi, offset + idx)
            markup = types.InlineKeyboardMarkup(row_width=1)
            for oi, opt in enumerate(q['options']):
                markup.add(types.InlineKeyboardButton(no_translate(str(opt)), callback_data=f"qp_{round_id}_{qi}_{oi}"))
            text = f"🧠 Питання {qi + 1}/{len(picks)}\n\n{no_translate(q['question'])}"
            msg = bot.send_message(chat_id, text, reply_markup=markup)
            winner = None
            deadline = time.time() + QP_SECONDS
            while time.time() < deadline:
                time.sleep(1)
                st = _db.quiz_party_state(chat_id)
                if not st or st[0] != round_id or not st[3]:
                    return
                if st[1] == qi and st[2]:
                    winner = int(st[2])
                    break
            correct = no_translate(str(q['options'][q['correct']]))
            if winner:
                scores[winner] = scores.get(winner, 0) + 1
                name = no_translate(_qp_names.get((chat_id, round_id, winner), str(winner)))
                result = f"✅ Правильно відповів {name}: {correct}"
            else:
                result = f"⌛ Ніхто не встиг. Правильна відповідь: {correct}"
            try:
                bot.edit_message_text(text + "\n\n" + result, chat_id, getattr(msg, 'message_id', 0))
            except Exception:
                bot.send_message(chat_id, result)
            _qp_correct.pop(key, None)
            _qp_wrong.pop(key, None)
            time.sleep(2)
        if scores:
            lines = [f"{no_translate(_qp_names.get((chat_id, round_id, u), str(u)))}: {n} × {QP_COINS} монет"
                     for u, n in sorted(scores.items(), key=lambda x: -x[1])]
            bot.send_message(chat_id, "🏁 Вікторину закінчено!\n\n" + "\n".join(lines))
        else:
            bot.send_message(chat_id, "🏁 Вікторину закінчено! Ніхто не відповів правильно.")
    except Exception as e:
        logger.error(f"❌ quizparty {chat_id}: {e}", exc_info=True)
    finally:
        _db.quiz_party_end(chat_id, round_id)
        for k in [k for k in _qp_names if k[0] == chat_id and k[1] == round_id]:
            _qp_names.pop(k, None)


@bot.callback_query_handler(func=lambda call: (call.data or '').startswith('qp_'))
def quizparty_answer(call):
    try:
        _p, rid, qi, oi = call.data.split('_')
        chat_id, user_id = call.message.chat.id, call.from_user.id
        key = (chat_id, int(rid), int(qi))
        correct = _qp_correct.get(key)
        if correct is None:
            bot.answer_callback_query(call.id, "Це питання вже закрите.")
            return
        wrong = _qp_wrong.setdefault(key, set())
        if user_id in wrong:
            bot.answer_callback_query(call.id, "Ти вже відповідав на це питання.")
            return
        if int(oi) != correct:
            wrong.add(user_id)
            bot.answer_callback_query(call.id, "❌ Неправильно!")
            return
        if _db.quiz_party_answer(chat_id, int(rid), int(qi), user_id):
            u = call.from_user
            _qp_names[(chat_id, int(rid), user_id)] = f"@{u.username}" if u.username else (u.first_name or str(user_id))
            add_coins(user_id, chat_id, QP_COINS, apply_skin_bonus=False)
            bot.answer_callback_query(call.id, f"✅ Правильно! +{QP_COINS} монет")
        else:
            bot.answer_callback_query(call.id, "Це питання вже закрите.")
    except Exception as e:
        logger.error(f"❌ quizparty answer: {e}", exc_info=True)
        try:
            bot.answer_callback_query(call.id)
        except Exception:
            pass


# ✍️ Фрази гравців: /addphrase <вид> текст, адмін чату схвалює кнопкою
PHRASE_KINDS = {
    'insult': "/insult", 'hardinsult': "/hardinsult", 'roast': "/roast", 'fortune': "/fortune",
    'slap': "/slap", 'compliment': "/compliment", 'excuse': "/excuse",
}
PHRASE_MAX_LEN = 200
_custom_cache = {}


def fun_pool(chat_id, kind, base):
    """Вбудовані фрази плюс схвалені фрази гравців цього чату (кеш 5 хв)."""
    try:
        hit = _custom_cache.get(chat_id)
        if not hit or time.time() - hit[1] > 300:
            hit = (_db.phrases_approved(chat_id), time.time())
            _custom_cache[chat_id] = hit
        extra = hit[0].get(kind) or []
        return list(base) + [no_translate(t) for t in extra] if extra else base
    except Exception as e:
        logger.warning(f"⚠️ fun_pool: {e}")
        return base


@bot.message_handler(commands=['addphrase'])
def addphrase_cmd(message):
    try:
        if message.chat.type not in ('group', 'supergroup'):
            bot.reply_to(message, "✍️ Свої фрази додаються в групі, і їх схвалює адмін чату.")
            return
        parts = (message.text or '').split(maxsplit=2)
        kinds = ", ".join(PHRASE_KINDS)
        if len(parts) < 3 or parts[1].lower().lstrip('/') not in PHRASE_KINDS:
            bot.reply_to(message, f"✍️ Напиши: /addphrase вид текст\nВиди: {no_translate(kinds)}\n"
                                  "Наприклад: /addphrase insult ти як шкарпетка без пари")
            return
        kind = parts[1].lower().lstrip('/')
        text = parts[2].strip()
        if len(text) > PHRASE_MAX_LEN:
            bot.reply_to(message, f"✍️ Задовга фраза: до {PHRASE_MAX_LEN} знаків.")
            return
        pid = _db.phrase_add(message.chat.id, kind, text, message.from_user.id)
        if not pid:
            bot.reply_to(message, "✍️ У тебе вже 5 фраз чекають на перевірку. Хай адмін спершу їх подивиться.")
            return
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("✅ Схвалити", callback_data=f"cp_ok_{pid}"),
                   types.InlineKeyboardButton("❌ Відхилити", callback_data=f"cp_no_{pid}"))
        bot.reply_to(message, f"✍️ Нова фраза для {PHRASE_KINDS[kind]}:\n«{no_translate(text)}»\n\n"
                              "Адмін чату, схвалиш?", reply_markup=markup)
    except Exception as e:
        logger.error(f"❌ /addphrase: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося додати фразу.")


@bot.callback_query_handler(func=lambda call: (call.data or '').startswith(('cp_ok_', 'cp_no_')))
def addphrase_decide(call):
    try:
        chat_id = call.message.chat.id
        if not is_group_admin(chat_id, call.from_user.id):
            bot.answer_callback_query(call.id, "Це вирішує адмін чату.")
            return
        approve = call.data.startswith('cp_ok_')
        pid = int(call.data.rsplit('_', 1)[1])
        res = _db.phrase_decide(pid, chat_id, approve)
        if not res:
            bot.answer_callback_query(call.id, "Цю фразу вже розглянули.")
            return
        _custom_cache.pop(chat_id, None)
        kind, text = res
        verdict = "✅ Схвалено" if approve else "❌ Відхилено"
        bot.edit_message_text(f"✍️ {PHRASE_KINDS.get(kind, kind)}: «{no_translate(text)}»\n\n{verdict}",
                              chat_id, call.message.message_id)
        bot.answer_callback_query(call.id, verdict)
    except Exception as e:
        logger.error(f"❌ addphrase decide: {e}", exc_info=True)
        try:
            bot.answer_callback_query(call.id)
        except Exception:
            pass


# 🏆 Сезон чату: хто більше набрав кілограмів хряку за місяць, отримує скін «Чемпіон сезону»
def season_after_feed(user_id, chat_id, gain):
    if chat_id >= 0 or gain <= 0:
        return
    try:
        h = get_hryak(user_id, chat_id) or {}
        _db.season_add(chat_id, user_id, h.get('username') or None, gain)
    except Exception as e:
        logger.warning(f"⚠️ season_after_feed: {e}")


@bot.message_handler(commands=['season'])
def season_cmd(message):
    try:
        if message.chat.type not in ('group', 'supergroup'):
            bot.reply_to(message, "🏆 Сезон чату працює в групі.")
            return
        chat_id = message.chat.id
        top = _db.season_top(chat_id)
        lines = ["🏆 **Сезон чату**", "", "Хто за місяць набере хряку найбільше кілограмів, отримає скін «Чемпіон сезону».", ""]
        medals = ["🥇", "🥈", "🥉"]
        if top:
            for i, (_uid, name, kg) in enumerate(top):
                lines.append(f"{medals[i] if i < 3 else str(i + 1) + '.'} {no_translate(escape_markdown(name))}: +{kg} кг")
        else:
            lines.append("Цього місяця ще ніхто не набрав ваги.")
        champ = _db.season_champion(chat_id, _db._month_key(1))
        if champ:
            lines += ["", f"👑 Чемпіон минулого місяця: {no_translate(escape_markdown(champ[1]))} (+{champ[2]} кг)"]
        bot.reply_to(message, "\n".join(lines), parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ /season: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося показати сезон.")


def season_job():
    """Фонова задача: на початку місяця нагороджує переможців минулого місяця (раз на чат)."""
    month = _db._month_key(1)
    skin = get_skin_by_name('season_champ')
    for chat_id, uid, name, kg in _db.season_close_month(month):
        if skin:
            buy_skin(uid, chat_id, skin['id'])
        try:
            if _db.chat_setting(chat_id, 'autoposts'):
                bot.send_message(chat_id, f"🏆 Сезон чату закінчився ({month})! Чемпіон: {no_translate(name)} (+{kg} кг). "
                                          "Нагорода: скін «Чемпіон сезону» (/equipskin season_champ). Новий сезон уже йде: /season")
        except Exception as e:
            logger.warning(f"⚠️ season_job {chat_id}: {e}")


# 🏁 Перегони хряків: вхід 1 ⚡ енергетик, переможець забирає всі
RACE_JOIN_SECONDS = 60
RACE_COOLDOWN = 1800
RACE_MAX = 8


def _race_refund(chat_id, players):
    for uid, _name in players:
        add_to_inventory(int(uid), chat_id, 'energy', 1)


def _race_join_markup(race_id):
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("🏁 Вступити (1 ⚡)", callback_data=f"race_join_{race_id}"))
    return markup


def _race_try_join(chat_id, race_id, user):
    """Забирає 1 енергетик і записує гравця. Повертає (ok, текст)."""
    if not get_hryak(user.id, chat_id):
        return False, "Спочатку отримай хряка: /grow"
    taken, _left = _db.take_items(user.id, chat_id, 'energy', 1)
    if not taken:
        return False, "Потрібен 1 ⚡ енергетик (/shop)."
    name = f"@{user.username}" if user.username else (user.first_name or str(user.id))
    n = _db.race_join(chat_id, race_id, user.id, name, RACE_MAX)
    if n is None:
        add_to_inventory(user.id, chat_id, 'energy', 1)
        return False, "Запис закрито, ти вже в перегонах або місць немає."
    return True, f"Ти в перегонах! Учасників: {n}"


@bot.message_handler(commands=['race'])
def race_cmd(message):
    try:
        if message.chat.type not in ('group', 'supergroup'):
            bot.reply_to(message, "🏁 Перегони працюють у групі.")
            return
        chat_id = message.chat.id
        cur = _db.race_get(chat_id)
        if cur and cur[1] != 'done':
            alive = any(t.name == f"race-{chat_id}" and t.is_alive() for t in threading.enumerate())
            if alive:
                bot.reply_to(message, "🏁 Перегони вже йдуть у цьому чаті.")
                return
            # перегони обірвались перезапуском бота: повертаємо енергетики
            if _db.race_set_status(chat_id, cur[0], 'done', from_status=cur[1]):
                _race_refund(chat_id, cur[2])
        now = int(time.time())
        ok, left = _db.claim_cooldown(0, chat_id, 'race', RACE_COOLDOWN, now)
        if not ok:
            bot.reply_to(message, f"⏳ Наступні перегони в цьому чаті через {left // 60 + 1} хв")
            return
        race_id = int(time.time() * 1000)
        if not _db.race_open(chat_id, race_id):
            _db.release_cooldown(0, chat_id, 'race', now)
            bot.reply_to(message, "🏁 Перегони вже йдуть у цьому чаті.")
            return
        joined, note = _race_try_join(chat_id, race_id, message.from_user)
        text = (f"🏁 **Перегони хряків!**\n\nВхід: 1 ⚡ енергетик. Переможець забирає всі енергетики.\n"
                f"Запис на перегони: {RACE_JOIN_SECONDS} с, від 2 до {RACE_MAX} учасників.")
        if joined:
            text += f"\n\n{no_translate(escape_markdown(_db.race_get(chat_id)[2][0][1]))} уже на старті."
        else:
            text += f"\n\n{note}"
        msg = bot.reply_to(message, text, parse_mode="Markdown", reply_markup=_race_join_markup(race_id))
        threading.Thread(target=_race_run, args=(chat_id, race_id, getattr(msg, 'message_id', 0)),
                         name=f"race-{chat_id}", daemon=True).start()
    except Exception as e:
        logger.error(f"❌ /race: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося почати перегони.")


@bot.callback_query_handler(func=lambda call: (call.data or '').startswith('race_join_'))
def race_join_cb(call):
    try:
        race_id = int(call.data.rsplit('_', 1)[1])
        ok, note = _race_try_join(call.message.chat.id, race_id, call.from_user)
        bot.answer_callback_query(call.id, ("✅ " if ok else "❌ ") + note)
    except Exception as e:
        logger.error(f"❌ race join: {e}", exc_info=True)
        try:
            bot.answer_callback_query(call.id)
        except Exception:
            pass


def _race_run(chat_id, race_id, msg_id):
    try:
        time.sleep(RACE_JOIN_SECONDS)
        if not _db.race_set_status(chat_id, race_id, 'run', from_status='join'):
            return
        cur = _db.race_get(chat_id)
        players = cur[2] if cur else []
        if len(players) < 2:
            _db.race_set_status(chat_id, race_id, 'done')
            _race_refund(chat_id, players)
            bot.send_message(chat_id, "🏁 Замало учасників, перегони скасовано. Енергетики повернуто.")
            return
        track = 12
        pos = {int(u): 0 for u, _n in players}
        names = {int(u): n for u, n in players}
        winner = None
        lap_msg = None
        for _lap in range(8):
            for u in pos:
                pos[u] = min(track, pos[u] + random.randint(0, 3))
            leaders = [u for u in pos if pos[u] >= track]
            lines = [f"{'🏁' if pos[u] >= track else '🐖'} " + "·" * pos[u] + "🐷" + "·" * (track - pos[u]) +
                     f" {no_translate(names[u])}" for u in pos]
            text = "🏁 Перегони!\n\n" + "\n".join(lines)
            try:
                if lap_msg is None:
                    lap_msg = bot.send_message(chat_id, text)
                else:
                    bot.edit_message_text(text, chat_id, getattr(lap_msg, 'message_id', 0))
            except Exception:
                pass
            if leaders:
                winner = random.choice(leaders)
                break
            time.sleep(2)
        if winner is None:
            winner = max(pos, key=lambda u: (pos[u], random.random()))
        pot = len(players)
        add_to_inventory(winner, chat_id, 'energy', pot)
        _db.race_set_status(chat_id, race_id, 'done')
        bot.send_message(chat_id, f"🏆 Переможець перегонів: {no_translate(names[winner])}. Нагорода: ⚡ енергетики ×{pot}")
    except Exception as e:
        logger.error(f"❌ race {chat_id}: {e}", exc_info=True)
        try:
            cur = _db.race_get(chat_id)
            if cur and cur[0] == race_id and _db.race_set_status(chat_id, race_id, 'done', from_status=cur[1]):
                _race_refund(chat_id, cur[2])
        except Exception:
            pass


# Обробник додавання бота в чат
@bot.my_chat_member_handler()
def on_chat_member_update(message):
    """Привітання коли бота додають в новий чат"""
    if message.new_chat_member.status in ['member', 'administrator', 'creator']:
        chat_id = message.chat.id
        # Очищаємо кеш для цього чату
        if chat_id in chat_members_cache:
            del chat_members_cache[chat_id]

        # Завантажуємо всіх учасників автоматично
        try:
            fetch_all_chat_members(message)
            print(f"✅ Автоматично завантажено учасників для чату {chat_id}")
        except Exception as e:
            print(f"❌ Помилка завантаження учасників: {e}")

        # Привітальне повідомлення
        welcome_text = """🐷 **TRASH BOT** тепер у цьому чаті!

Тут кожен може виростити свого хряка і змагатися з чатом.

**З чого почати:**
/grow — отримати хряка
/feed — нагодувати (раз на 12 год)
/quests — 3 квести на сьогодні, нагорода приходить сама
/daily — щоденний бонус
/boss — бити боса разом з іншими чатами
/duel — дуель хряків

🎄 Новорічний івент: /events і /advent

Усі команди: /help"""

        bot.send_message(chat_id, welcome_text, parse_mode="Markdown")


logger.info("=" * 50)
logger.info("🚀 TRASH BOT ЗАПУЩЕНИЙ...")
logger.info("=" * 50)
logger.info("💡 Додай бота в чат і зроби адміном для повного функціоналу!")
logger.info("📝 Назва: TRASH BOT")
logger.info("📄 Опис: Бот для розваг в чатах.")
logger.info("=" * 50)

# ============================================
# СТАТИСТИКА ЧАТУ
# ============================================

# ============================================
# МАГАЗИН ТА ІНВЕНТАР
# ============================================

SHOP_PACKS = (1, 5, 10, 25)
_shop_click_at = {}
_shop_click_lock = threading.Lock()


def _shop_too_fast(user_id, gap=1.2):
    """Захист від подвійного натискання кнопки купівлі."""
    now = time.time()
    with _shop_click_lock:
        if now - _shop_click_at.get(user_id, 0) < gap:
            return True
        _shop_click_at[user_id] = now
        if len(_shop_click_at) > 5000:
            _shop_click_at.clear()
    return False


def _shop_cur_word(currency):
    return "XP" if currency == 'xp' else "монет"


def _parse_buy_args(text):
    """'/buy vitamins 10', '/buy 10 vitamins', '/buy vitamins x10' -> (item_id, qty або None, помилка)"""
    parts = (text or '').split()[1:]
    item_id, qty = None, None
    for p in parts:
        raw = p.lower().lstrip('x×х*')
        if raw.isdigit() and qty is None:
            qty = int(raw)
        elif item_id is None:
            item_id = p.lower()
    return item_id, qty


def _shop_picker(user_id, chat_id, item, note=None):
    """Текст і кнопки вибору кількості для одного предмета."""
    cur = get_user_currency(user_id, chat_id) or {'coins': 0, 'xp': 0}
    currency = 'xp' if item.get('price_currency') == 'xp' else 'coins'
    balance = int(cur.get(currency) or 0)
    price = int(item['price'])
    word = _shop_cur_word(currency)
    text = ""
    if note:
        text += note + "\n\n"
    text += (f"🛒 <b>{html.escape(item['name'])}</b>\n"
             f"{html.escape(item_info.item_effect_line(item))}\n\n"
             f"Ціна: {price} {word} за штуку\n"
             f"Твій баланс: {balance} {word}\n\n"
             f"Обери, скільки купити:")
    kb = types.InlineKeyboardMarkup(row_width=2)
    buttons = [types.InlineKeyboardButton(f"×{q} · {q * price} 💰", callback_data=f"buyq:{user_id}:{item['item_id']}:{q}")
               for q in SHOP_PACKS]
    kb.add(*buttons)
    can = min(balance // price, _db.SHOP_MAX_QUANTITY) if price > 0 else 0
    if can > 1 and can not in SHOP_PACKS:
        kb.add(types.InlineKeyboardButton(f"На всі: ×{can} · {can * price} 💰", callback_data=f"buyq:{user_id}:{item['item_id']}:{can}"))
    kb.add(types.InlineKeyboardButton("✏️ Інша кількість", callback_data=f"buyhelp:{item['item_id']}"),
           types.InlineKeyboardButton("✖️ Закрити", callback_data=f"buyno:{user_id}"))
    return text, kb


def _buy_error_text(res, item_id):
    err = res.get('error')
    if err == 'bad_quantity':
        return f"❌ Кількість має бути від 1 до {_db.SHOP_MAX_QUANTITY}."
    if err == 'no_item':
        return f"❌ Предмет '{item_id}' не знайдено! Список: /shop"
    if err == 'not_enough':
        word = _shop_cur_word(res.get('currency'))
        return f"❌ Недостатньо {'XP' if res.get('currency') == 'xp' else 'монет'}! Потрібно {res['total']}, у тебе {res['balance']} {word}."
    return "❌ Не вдалося купити, спробуй ще раз."


def _buy_done_text(res):
    word = _shop_cur_word(res['currency'])
    return (f"✅ Куплено: {res['quantity']} × {html.escape(res['item']['name'])}\n"
            f"Витрачено: {res['total']} {word}. Залишок: {res['balance']} {word}")


@bot.message_handler(commands=['shop'])
def shop_cmd(message):
    """Показати магазин"""
    try:
        items = get_shop_items()
        
        text = "🏪 **МАГАЗИН**\n\n"
        for item in items:
            text += f"`{item['item_id']}` - {item['name']}\n"
            text += f"  {item_info.item_effect_line(item)}\n"
            text += f"  _Ціна: {item['price']} {item['price_currency']}_\n\n"

        text += "**Команди:**\n"
        text += "/buy <item_id> - купити предмет\n"
        text += f"/buy <item\\_id> <кількість> - купити пачкою (до {_db.SHOP_MAX_QUANTITY} шт.)\n"
        text += "/inventory - твій інвентар\n"
        text += "/use <item_id> - використати предмет\n"
        text += "/use energy 10 - 10 енергетиків одразу, кожен годує хряка\n"
        text += "/iteminfo - що дає кожен скін і предмет\n\n"
        text += "**Приклад:** `/buy vitamins 10`\n"
        text += "Або натисни на предмет нижче й обери кількість 👇"

        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(*[types.InlineKeyboardButton(f"🛒 {it['name']}", callback_data=f"buyitem:{it['item_id']}") for it in items])
        bot.reply_to(message, text, parse_mode="Markdown", reply_markup=kb)
    except Exception as e:
        logger.error(f"❌ Помилка /shop: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['buy'])
def buy_cmd(message):
    """Купити предмет: /buy <item_id> [кількість]"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        item_id, qty = _parse_buy_args(message.text)
        if not item_id:
            items = get_shop_items()
            kb = types.InlineKeyboardMarkup(row_width=2)
            kb.add(*[types.InlineKeyboardButton(f"🛒 {it['name']}", callback_data=f"buyitem:{it['item_id']}") for it in items])
            bot.reply_to(message, "❌ Вкажіть предмет!\nПриклад: /buy vitamins або /buy vitamins 10\n\nАбо обери предмет кнопкою:",
                         reply_markup=kb)
            return

        item = get_item(item_id)
        if not item:
            bot.reply_to(message, f"❌ Предмет '{item_id}' не знайдено!\nСписок предметів: /shop")
            return

        if qty is not None and (qty < 1 or qty > _db.SHOP_MAX_QUANTITY):
            bot.reply_to(message, f"❌ Кількість має бути від 1 до {_db.SHOP_MAX_QUANTITY}.")
            return

        if qty and qty > 1:
            # Пачка: спершу показуємо загальну ціну й просимо підтвердити
            cur = get_user_currency(user_id, chat_id) or {'coins': 0, 'xp': 0}
            currency = 'xp' if item.get('price_currency') == 'xp' else 'coins'
            word = _shop_cur_word(currency)
            total = int(item['price']) * qty
            balance = int(cur.get(currency) or 0)
            text = (f"🛒 Купити <b>{qty} × {html.escape(item['name'])}</b>?\n\n"
                    f"Ціна: {item['price']} × {qty} = <b>{total} {word}</b>\n"
                    f"Твій баланс: {balance} {word}")
            kb = types.InlineKeyboardMarkup(row_width=1)
            if balance >= total:
                nonce = os.urandom(4).hex()
                kb.add(types.InlineKeyboardButton(f"✅ Купити: {total} 💰", callback_data=f"buyok:{user_id}:{item['item_id']}:{qty}:{nonce}"))
            else:
                text += f"\n\n❌ Не вистачає: {total - balance} {word}"
            kb.add(types.InlineKeyboardButton("🔢 Інша кількість", callback_data=f"buypick:{user_id}:{item['item_id']}"),
                   types.InlineKeyboardButton("✖️ Скасувати", callback_data=f"buyno:{user_id}"))
            bot.reply_to(message, text, parse_mode="HTML", reply_markup=kb)
            return

        res = _db.buy_shop_item_bulk(user_id, chat_id, item['item_id'], 1)
        if not res.get('success'):
            bot.reply_to(message, _buy_error_text(res, item_id))
            return
        text, kb = _shop_picker(user_id, chat_id, item, note=_buy_done_text(res) + "\n\nКупити ще:")
        bot.reply_to(message, text, parse_mode="HTML", reply_markup=kb)
    except Exception as e:
        logger.error(f"❌ Помилка /buy: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


def _edit_or_send(call, text, kb=None):
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, parse_mode="HTML", reply_markup=kb)
    except Exception as e:
        if 'message is not modified' not in str(e):
            bot.send_message(call.message.chat.id, text, parse_mode="HTML", reply_markup=kb)


@bot.callback_query_handler(func=lambda call: (call.data or '').startswith(('buyitem:', 'buypick:', 'buyq:', 'buyok:', 'buyno:', 'buyhelp:')))
def shop_buy_callback(call):
    """Кнопки купівлі пачками: вибір предмета, кількості, підтвердження."""
    try:
        chat_id = call.message.chat.id
        me = call.from_user.id
        parts = call.data.split(':')
        kind = parts[0]

        if kind == 'buyhelp':
            item_id = parts[1]
            bot.answer_callback_query(call.id, f"Інша кількість (від 1 до {_db.SHOP_MAX_QUANTITY}) — командою: /buy {item_id} 37", show_alert=True)
            return

        if kind == 'buyitem':
            item = get_item(parts[1])
            if not item:
                bot.answer_callback_query(call.id, "❌ Предмет не знайдено!", show_alert=True)
                return
            text, kb = _shop_picker(me, chat_id, item)
            bot.answer_callback_query(call.id)
            bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)
            return

        owner = int(parts[1])
        if owner != me:
            bot.answer_callback_query(call.id, "❌ Це меню іншого гравця. Відкрий своє: /shop", show_alert=True)
            return

        if kind == 'buypick':
            item = get_item(parts[2])
            if not item:
                bot.answer_callback_query(call.id, "❌ Предмет не знайдено!", show_alert=True)
                return
            text, kb = _shop_picker(me, chat_id, item)
            bot.answer_callback_query(call.id)
            _edit_or_send(call, text, kb)
            return

        if kind == 'buyno':
            bot.answer_callback_query(call.id)
            try:
                bot.edit_message_reply_markup(chat_id, call.message.message_id, reply_markup=None)
            except Exception:
                pass
            return

        item_id, qty = parts[2], int(parts[3])
        if kind == 'buyok':
            if not mark_gift_sent(f"buyok:{chat_id}:{parts[4]}"):
                bot.answer_callback_query(call.id, "✅ Цю покупку вже зроблено.")
                return
        elif _shop_too_fast(me):
            bot.answer_callback_query(call.id, "⏳ Зачекай секунду.")
            return

        res = _db.buy_shop_item_bulk(me, chat_id, item_id, qty)
        if not res.get('success'):
            bot.answer_callback_query(call.id, _buy_error_text(res, item_id), show_alert=True)
            return
        word = _shop_cur_word(res['currency'])
        bot.answer_callback_query(call.id, f"✅ Куплено ×{res['quantity']}. Витрачено: {res['total']} {word}")
        text, kb = _shop_picker(me, chat_id, res['item'], note=_buy_done_text(res) + "\n\nКупити ще:")
        _edit_or_send(call, text, kb)
    except Exception as e:
        logger.error(f"❌ shop_buy_callback: {e}", exc_info=True)
        try:
            bot.answer_callback_query(call.id, "❌ Не вдалося купити, спробуй ще раз.", show_alert=True)
        except Exception:
            pass


@bot.message_handler(commands=['inventory'])
def inventory_cmd(message):
    """Показати інвентар"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        # Отримуємо предмети з обох систем
        inventory = get_user_inventory(user_id, chat_id)  # Shop items
        user_items = get_user_items(user_id, chat_id)  # Loot/traded items
        items = get_shop_items()
        items_dict = {i['item_id']: i for i in items}

        # Get user's skins
        skins = get_user_skins(user_id, chat_id)

        if not inventory and not user_items and not skins:
            bot.reply_to(message, "🎒 ІНВЕНТАР\n\nПорожньо!")
            return

        text = "🎒 *ІНВЕНТАР*\n\n"

        # Show user_items (loot/traded items)
        if user_items:
            text += "\\*Предмети:\\*\n"
            rarity_emojis = {'mythic': '🔴', 'legendary': '🟡', 'epic': '🟣', 'rare': '🔵', 'common': '⚪'}
            type_names = {'weapon': 'Зброя', 'armor': 'Броня', 'accessory': 'Аксесуар', 'consumable': 'Споживне', 'special': 'Особливе', 'item': 'Предмет'}

            for item in user_items[:20]:
                rarity_emoji = rarity_emojis.get(item['rarity'], '⚪')
                type_name = type_names.get(item['item_type'], 'Предмет')
                item_name_safe = escape_markdown(item['item_name'])
                type_name_safe = escape_markdown(type_name)
                item_id_safe = escape_markdown(str(item['id']))

                text += "{} \\*{}\\* \\({}\\) x{} `\\(ID: {}\\)`\n".format(rarity_emoji, item_name_safe, type_name_safe, item['quantity'], item_id_safe)
                if item.get('bonus_type'):
                    bonus_text = "\\+{} {}".format(item['bonus_value'], item['bonus_type'])
                    text += "   {}\n".format(escape_markdown(bonus_text))
            text += "\n"

        # Show shop items
        if inventory:
            text += "\\*Предмети з магазину:\\*\n"
            for inv_item in inventory:
                item = items_dict.get(inv_item['item_id'])
                if item:
                    item_id_safe = escape_markdown(inv_item['item_id'])
                    item_name_safe = escape_markdown(item['name'])
                    text += "\\- {} x{} `\\(ID: {}\\)`\n".format(item_name_safe, inv_item['quantity'], item_id_safe)
                    text += "  {}\n".format(escape_markdown(item_info.item_effect_line(item)))
                    if inv_item['expires_at']:
                        expires = inv_item['expires_at'] - int(time.time())
                        hours = expires // 3600
                        text += "  \\(Ще {} год\\)\n".format(hours)
                    text += "\n"

        # Show skins
        if skins:
            text += "\\*Скіни:\\*\n"
            for skin in skins:
                equipped = "\\(Одягнуто\\)" if skin['equipped'] else ""
                display_name = escape_markdown(skin['display_name'])
                skin_name_safe = escape_markdown(skin['name'])
                text += "{} {} {} \\/{}\n".format(skin['icon'], display_name, equipped, skin_name_safe)
                text += "  {}\n".format(escape_markdown(item_info.skin_short(skin)))
            text += "\n"

        text += "\\*Команди:\\*\n"
        text += "/use \\<item_id\\> \\- використати предмет\n"
        text += "/use energy 10 \\- 10 енергетиків одразу, кожен годує хряка\n"
        text += "/equipskin \\<назва\\> \\- одягнути скін\n"
        text += "/iteminfo \\- що дає кожен скін і предмет\n"
        text += "/item_trade \\<предмет\\> \\<кількість\\> \\- трейд предметом\n\n"
        text += "Приклад: `/equipskin classic`"

        bot.reply_to(message, text, parse_mode="MarkdownV2")
    except Exception as e:
        logger.error(f"❌ Помилка /inventory: {e}", exc_info=True)
        bot.reply_to(message, "❌ Помилка: {}".format(escape_markdown(str(e))), parse_mode="MarkdownV2")


@bot.message_handler(commands=['use'])
def use_cmd(message):
    """Використати предмет"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split(maxsplit=1)
        if len(parts) < 2:
            bot.reply_to(message, "❌ Вкажіть предмет!\nПриклад: /use vitamins")
            return
        
        item_id = parts[1].split()[0]

        # ⚡ /use energy 10: кілька енергетиків одразу, кожен годує хряка
        if item_id.lower() == ENERGY_ITEM:
            qty = parse_qty_arg(message.text) or 1
            if isinstance(qty, int) and (qty < 1 or qty > FEED_BULK_MAX):
                bot.reply_to(message, f"❌ Кількість має бути від 1 до {FEED_BULK_MAX}.")
                return
            text, kb, _ok = run_energy(message, user_id, chat_id, qty, mode='energy')
            bot.reply_to(message, text, parse_mode="Markdown", reply_markup=kb)
            return

        if not has_item(user_id, chat_id, item_id):
            # Перевіряємо також user_items (предмети з трейдів)
            user_items = get_user_items(user_id, chat_id)
            has_in_user_items = any(item['item_name'].lower() == item_id.lower() and item['quantity'] > 0 for item in user_items)
            if not has_in_user_items:
                bot.reply_to(message, "❌ У тебе немає цього предмету!")
                return

        item = get_item(item_id)
        if not item:
            bot.reply_to(message, "❌ Предмет не знайдено!")
            return
        
        # Використовуємо предмет
        if item_id == 'energy':
            # Зняти кулдаун з годування
            hryak = get_hryak(user_id, chat_id)
            if hryak:
                hryak['last_feed'] = 0
                save_hryak_to_db(f"{chat_id}_{user_id}", hryak)
                text = "⚡ **Енергетик використано!**\n\nТепер можна годувати хряка!"
            else:
                text = "❌ У тебе немає хряка!"
        elif item_id == 'vitamins':
            # Бонус до ваги
            hryak = get_hryak(user_id, chat_id)
            if hryak:
                hryak['weight'] += item['effect_value']
                save_hryak_to_db(f"{chat_id}_{user_id}", hryak)
                text = f"🍎 **Вітаміни використано!**\n\nВага збільшена на +{item['effect_value']} кг!"
            else:
                text = "❌ У тебе немає хряка!"
        elif item_id == 'spermobak':
            # Зняти кулдаун з трахену/breed
            from db import get_connection
            import time as time_module
            conn = get_connection()
            if conn:
                cursor = conn.cursor()
                old_time = int(time_module.time()) - 86400
                cursor.execute('''
                    UPDATE trachenzebiten
                    SET created_at = %s
                    WHERE user_id = %s AND chat_id = %s
                    AND id = (
                        SELECT id FROM trachenzebiten
                        WHERE user_id = %s AND chat_id = %s
                        ORDER BY id DESC LIMIT 1
                    )
                ''', (old_time, user_id, chat_id, user_id, chat_id))
                affected = cursor.rowcount
                conn.commit()
                cursor.close()
                conn.close()
                if affected > 0:
                    text = f"🧪 **{item['name']} використано!**\n\nТепер можна /trachen та /breed!"
                else:
                    text = f"🧪 **{item['name']} використано!**\n\nНемає активного кулдауну."
            else:
                text = "❌ Помилка БД!"
        elif item_id == 'pastors_milk':
            # Зняти кулдаун з тренування дітей
            from db import get_connection
            import time as time_module
            conn = get_connection()
            if conn:
                cursor = conn.cursor()
                old_time = int(time_module.time()) - 86400
                cursor.execute('''
                    UPDATE hryak_genes
                    SET last_train = %s
                    WHERE user_id = %s
                ''', (old_time, user_id))
                affected = cursor.rowcount
                conn.commit()
                cursor.close()
                conn.close()
                if affected > 0:
                    text = f"🥛 **{item['name']} використано!**\n\nТепер можна тренувати дітей!"
                else:
                    text = f"🥛 **{item['name']} використано!**\n\nНемає активного кулдауну."
            else:
                text = "❌ Помилка БД!"
        elif item_id in BUFF_ITEMS:
            buff, value, duration, text = BUFF_ITEMS[item_id]
            set_buff(user_id, chat_id, buff, value, duration)
        else:
            text = f"✅ **{item['name']} використано!**\n\nЕфект: {item['description']}"

        # Видаляємо предмет
        # Видаляємо предмет з тієї системи де він був
        if has_item(user_id, chat_id, item_id):
            remove_from_inventory(user_id, chat_id, item_id, 1)
        else:
            remove_user_item(user_id, chat_id, item_id, 1, item_type='item')
        
        bot.reply_to(message, text, parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ Помилка /use: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# ОСОБИСТА СТАТИСТИКА
# ============================================

@bot.message_handler(commands=['mystats'])
def mystats_cmd(message):
    """Особиста статистика"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        stats = get_user_stats(user_id, chat_id)
        currency = get_user_currency(user_id, chat_id)
        hryak = get_hryak(user_id, chat_id)
        trachen_stats = get_trachen_stats(user_id, chat_id)
        tournament_stats = get_user_tournament_stats(user_id, chat_id)
        guild_stats = get_user_guild_stats(user_id, chat_id)
        user_guild = get_user_guild(user_id, chat_id)
        boss_stats = get_user_boss_stats(user_id, chat_id)
        
        # Get equipped skin
        equipped_skin = get_user_equipped_skin(user_id, chat_id)
        skin_text = equipped_skin['display_name'] if equipped_skin else "Немає"
        
        # Calculate level bonuses
        level = currency['level'] if currency else 1
        level_bonus_coins = 25 * (level + 1)  # нагорода за наступний рівень
        level_bonus_xp = level_milestone_text(level + 1)
        level_bonus_power = ""

        text = """📊 ТВОЯ СТАТИСТИКА

💰 Економіка:
  Монети: {}
  XP: {}/{}
  Рівень: {} (за наступний: +{} монет{}{})

⚔️ Дуелі:
  Перемог: {}
  Поразок: {}
  Всього ігор: {}

📋 Квести:
  Виконано: {}

🎰 Казино:
  Виграшів: {}
  Програшів: {}

💕 Трахензебітен:
  Разів: {}
  Унікальних партнерів: {}
  Зміна ваги: {} кг

🏆 Турніри:
  Участь: {}
  Перемоги: {}

🏰 Гільдії:
  Внесок: {}
  Гільдія: {}

🐲 Бос-дуелі:
  Битв: {}
  Всього шкоди: {}
  Вбито босів: {}

🎨 Скін: {}

🐷 Хряк:""".format(
            currency['coins'] if currency else 0,
            currency['xp'] if currency else 0,
            100,
            currency['level'] if currency else 1,
            level_bonus_coins,
            level_bonus_xp,
            level_bonus_power,
            stats['duels_won'],
            stats['duels_lost'],
            stats['duels_won'] + stats['duels_lost'],
            stats['quests_completed'],
            stats['casino_wins'],
            stats['casino_losses'],
            trachen_stats['total_times'] if trachen_stats else 0,
            trachen_stats['unique_partners'] if trachen_stats else 0,
            trachen_stats['total_weight_change'] if trachen_stats else 0,
            tournament_stats['tournaments_joined'] if tournament_stats else 0,
            tournament_stats['tournaments_won'] if tournament_stats else 0,
            guild_stats['total_contribution'] if guild_stats else 0,
            user_guild['name'] if user_guild else "Немає",
            boss_stats['bosses_fought'] if boss_stats else 0,
            boss_stats['total_damage'] if boss_stats else 0,
            boss_stats['bosses_defeated'] if boss_stats else 0,
            skin_text
        )

        if hryak:
            text += """
  Ім'я: {}
  Вага: {} кг
  Нагодовано: {} разів
  Набрано всього: {} кг""".format(
                hryak['name'],
                hryak['weight'],
                hryak['feed_count'],
                stats['total_weight_gained']
            )
        else:
            text += "\n  Немає хряка! Введи /grow"

        bot.reply_to(message, text)
    except Exception as e:
        logger.error(f"❌ Помилка /mystats: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# ЩОДЕННИЙ БОНУС
# ============================================

DAILY_MILESTONES = {
    3: (30, [('vitamins', 1, "🍎 Вітаміни ×1")]),
    7: (70, [('energy', 2, "⚡ Енергетик ×2")]),
    14: (150, [('lucky_charm', 1, "🍀 Підкова ×1")]),
    30: (300, [('trainer', 1, "💪 Тренажер ×1"), ('energy', 3, "⚡ Енергетик ×3")]),
}


def daily_streak_milestone(user_id, chat_id, streak):
    """Нагорода за віху стріку (3/7/14/30 днів). Видається один раз на кожне досягнення віхи."""
    m = DAILY_MILESTONES.get(int(streak))
    if not m:
        return ""
    coins, items = m
    add_coins(user_id, chat_id, coins, apply_skin_bonus=False)
    for item, qty, _ in items:
        add_to_inventory(user_id, chat_id, item, qty)
    return f"🏅 Віха {streak} днів: +{coins} монет, " + ", ".join(lbl for _, _, lbl in items) + "\n"


def daily_next_milestone_text(streak):
    nxt = next((d for d in sorted(DAILY_MILESTONES) if d > streak), None)
    if nxt is None:
        return "Продовжуй заходити щодня! Пропуск одного дня раз на тиждень не зламає стрік."
    return f"Наступна віха: {nxt} днів. Пропуск одного дня раз на тиждень не зламає стрік."


@bot.message_handler(commands=['daily'])
def daily_cmd(message):
    """Щоденний бонус"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        ok, value, froze = _db.claim_daily_bonus(user_id, chat_id, with_freeze=True)
        markup = None
        if advent_active():
            markup = types.InlineKeyboardMarkup()
            markup.add(types.InlineKeyboardButton("🎄 Адвент-календар", callback_data=f"advent_{user_id}"))
        if not ok:
            left = value
            text = f"⏳ **Ще рано!**\n\nЗалишилось: {left // 3600} год {(left % 3600) // 60} хв"
        else:
            new_streak = value
            # Нагорода збільшується зі стріком (кап на 50 монет)
            coins = min(50, 10 + (new_streak * 2))
            xp = 5 + (new_streak // 3)
            coins = add_coins(user_id, chat_id, coins)
            add_xp(user_id, chat_id, xp)
            flake_line = ""
            if christmas_event():
                add_event_progress(user_id, chat_id, 'christmas', 1)
                flake_line = "❄️ Сніжинка: +1\n"
            freeze_line = "🧊 Ти пропустив день, але вихідний урятував стрік (наступний через тиждень).\n" if froze else ""
            milestone_line = daily_streak_milestone(user_id, chat_id, new_streak)

            text = f"""🎁 **ЩОДЕННИЙ БОНУС!**

💵 Монет: +{coins}
⭐ XP: +{xp}
{flake_line}🔥 Стрік: {new_streak} днів поспіль!
{freeze_line}{milestone_line}
{daily_next_milestone_text(new_streak)}"""
            q_lines = quest_event(user_id, chat_id, 'daily_claim')
            if new_streak >= 7:
                q_lines += check_achievements(user_id, chat_id, events=('streak_7',))
            if q_lines:
                text += "\n\n" + "\n".join(q_lines)

        bot.reply_to(message, text, parse_mode="Markdown", reply_markup=markup)
    except Exception as e:
        logger.error(f"❌ Помилка /daily: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося видати бонус, спробуй ще раз.")


@bot.message_handler(commands=['balance'])
def balance_cmd(message):
    """Показати баланс монет та XP"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        currency = get_user_currency(user_id, chat_id)

        if not currency:
            bot.reply_to(message, "❌ Помилка отримання балансу!")
            return

        text = """💰 **БАЛАНС**

💵 Монети: {}
⭐ XP: {}/100
🏆 Рівень: {}

**Як отримати:**
• /feed - +5 монет, +2 XP
• /quests - до 50 монет, 12 XP
• /boss attack - до 500 монет, 250 XP
• /roulette - ризикни!
• /lottery - спробуй удачу!
• /daily - щоденний бонус""".format(
            currency['coins'],
            currency['xp'],
            currency['level']
        )

        bot.reply_to(message, text)
    except Exception as e:
        logger.error(f"❌ Помилка /balance: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['convert'])
def convert_cmd(message):
    """Конвертувати ігрові монети в CRYPTO"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()
        
        if len(parts) < 2:
            bot.reply_to(message, f"""💱 **КОНВЕРТАЦІЯ**

Використання: /convert <сума>

Приклад: /convert 10000

**Інформація:**
Курс: {CONVERSION_RATE} монет = 1 CRYPTO
Мінімум: {MIN_CONVERT} монет ({MIN_CONVERT // CONVERSION_RATE} CRYPTO)
Ліміт: {MAX_DAILY_WITHDRAW} монет/день

Твій баланс: /balance""")
            return
        
        try:
            amount = int(parts[1])
        except ValueError:
            bot.reply_to(message, "❌ Сума має бути числом!")
            return
        
        if amount < MIN_CONVERT:
            bot.reply_to(message, f"❌ Мінімум для конвертації: {MIN_CONVERT} монет ({MIN_CONVERT // CONVERSION_RATE} CRYPTO)")
            return
        
        # Конвертуємо
        result = convert_game_to_crypto(user_id, chat_id, amount)
        
        if result['success']:
            bot.reply_to(message, f"""✅ **КОНВЕРТАЦІЯ УСПІШНА!**

Списано: {result['game_coins_deducted']} монет
Отримано: {result['crypto_received']} CRYPTO
Новий баланс: {result['new_crypto_balance']} CRYPTO

Contract: `kQDlcflos1dKSPfhw17NoyUvwPrI_V-mLFG3wr3Xn2zPk0Yq`
Blockchain: TON Testnet""")
        else:
            bot.reply_to(message, f"❌ {result['message']}")
    except Exception as e:
        logger.error(f"❌ Помилка /convert: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['crypto'])
def crypto_cmd(message):
    """Інформація про крипто-монету"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        crypto_info = get_conversion_info(user_id, chat_id)
        
        if not crypto_info:
            bot.reply_to(message, "❌ Помилка отримання інформації!")
            return
        
        text = f"""🪙 **CRYPTO (TON Testnet)**

**Твій прогрес:**
💰 Ігрові монети: {crypto_info['game_coins']}
🪙 Crypto баланс: {crypto_info['crypto_coins']} CRYPTO
📊 Всього конвертовано: {crypto_info['total_converted']} монет

**Інформація про токен:**
Blockchain: TON Testnet
Contract: `kQDlcflos1dKSPfhw17NoyUvwPrI_V-mLFG3wr3Xn2zPk0Yq`
Supply: 1,000,000 CRYPTO
Decimals: 9

**Конвертація:**
Курс: {CONVERSION_RATE} монет = 1 CRYPTO
Мінімум: {MIN_CONVERT} монет
Ліміт: {MAX_DAILY_WITHDRAW} монет/день

**Команди:**
/convert <сума> - конвертувати монети
/balance - показати баланс

⚠️ **Увага:** Це тестова монета на TON Testnet!"""

        bot.reply_to(message, text)
    except Exception as e:
        logger.error(f"❌ Помилка /crypto: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['resetdb', 'setwipedb'])
def reset_db_cmd(message):
    """Колись обіцяли «скинути базу», але насправді нічого не видаляли. Тепер кажемо чесно."""
    bot.reply_to(message, "ℹ️ Цієї команди більше нема. Вона ніколи нічого не видаляла, лише писала, що видалила.\n\nДані гравців (хряки, монети, XP) зберігаються, автоматичного вайпу нема.")


@bot.message_handler(commands=['cleanevents'])
def clean_events_cmd(message):
    """Очистити дублікати івентів (адмін команда)"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        # Перевіряємо чи адмін (тільки для власника)
        if user_id != message.from_user.id:  # Завжди true, можна змінити на перевірку по ID
            bot.reply_to(message, "❌ Ця команда доступна тільки власнику бота!")
            return

        deleted = cleanup_duplicate_events()

        if deleted:
            bot.reply_to(message, "✅ Дублікати івентів видалено!")
        else:
            bot.reply_to(message, "❌ Помилка видалення дублікатів або їх немає!")
    except Exception as e:
        logger.error(f"❌ Помилка /cleanevents: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['dbstatus'])
def db_status_cmd(message):
    """Перевірити статус бази даних"""
    try:
        from db import get_connection

        conn = get_connection()
        if not conn:
            bot.reply_to(message, "❌ Помилка підключення до БД!")
            return
        
        cursor = conn.cursor()

        # Перевірка кількості записів в таблицях
        tables = {
            'hryaky': 'Хряки',
            'user_currencies': 'Баланси',
            'guilds': 'Гільдії',
            'seasonal_events': 'Івенти'
        }

        text = "📊 **Статус бази даних:**\n\n"

        for table, name in tables.items():
            cursor.execute(f'SELECT COUNT(*) FROM {table}')
            count = cursor.fetchone()[0]
            text += f"{name}: {count} записів\n"

        cursor.close()
        conn.close()

        bot.reply_to(message, text)
    except Exception as e:
        logger.error(f"❌ Помилка /dbstatus: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['trade'])
def trade_cmd(message):
    """Створити трейд з іншим гравцем"""
    chat_id = message.chat.id
    sender_id = message.from_user.id

    try:
        parts = message.text.split()

        if len(parts) < 3:
            bot.reply_to(message, """💱 ТРЕЙД

Використання: /trade @username <сума>

Приклад: /trade @skyfidon79 100

Команди:
/trade @username <сума> - створити трейд
/trades - показати активні трейди
/accept <id> - прийняти трейд
/cancel <id> - скасувати трейд""")
            return

        # Отримуємо отримувача
        receiver_username = parts[1].lower()  # Normalize username
        if not receiver_username.startswith('@'):
            bot.reply_to(message, "❌ Username має починатися з @")
            return

        try:
            amount = int(parts[2])
        except ValueError:
            bot.reply_to(message, "❌ Сума має бути числом!")
            return

        if amount <= 0:
            bot.reply_to(message, "❌ Сума має бути додатною!")
            return

        # Перевіряємо баланс
        currency = get_user_currency(sender_id, chat_id)
        if currency['coins'] < amount:
            bot.reply_to(message, f"❌ Недостатньо монет! У тебе: {currency['coins']}")
            return

        # DEBUG: Логуємо пошук користувача
        print(f"🔍 Пошук користувача {receiver_username} в чаті {chat_id}")
        print(f"   chat_members_cache: {chat_id in chat_members_cache}")
        print(f"   chat_member_ids: {chat_id in chat_member_ids}")
        if chat_id in chat_member_ids:
            print(f"   Доступні user_id: {list(chat_member_ids[chat_id].keys())}")

        # Знаходимо отримувача по username в статистиці
        receiver_id = None

        # Спочатку шукаємо в stats_data
        for key, data in stats_data.items():
            if data.get('username', '').lower() == receiver_username and data.get('chat_id') == chat_id:
                receiver_id = data.get('user_id')
                break

        # Якщо не знайшли в stats_data, шукаємо в chat_member_ids (зберігається при fetch_all_members)
        if not receiver_id and chat_id in chat_member_ids:
            receiver_id = chat_member_ids[chat_id].get(receiver_username)
            if receiver_id:
                print(f"✅ Знайдено користувача {receiver_username} в chat_member_ids, ID: {receiver_id}")

        # Якщо не знайшли, шукаємо в chat_members_cache і тоді в stats_data
        if not receiver_id and chat_id in chat_members_cache:
            for member in chat_members_cache[chat_id]:
                member_username = f"{member}".lower()
                if member_username == receiver_username:
                    # Отримуємо user_id з stats_data по username
                    for key, data in stats_data.items():
                        if data.get('username', '').lower() == member_username:
                            receiver_id = data.get('user_id')
                            break
                    if receiver_id:
                        break

        # Якщо все ще не знайшли, пробуємо знайти серед адміністраторів (тільки для них працює)
        if not receiver_id:
            try:
                admins = bot.get_chat_administrators(chat_id)
                for admin in admins:
                    user = admin.user
                    admin_username = f"@{user.username}".lower() if user.username else None
                    if admin_username == receiver_username:
                        receiver_id = user.id
                        print(f"✅ Знайдено адміна {receiver_username} через API, ID: {receiver_id}")
                        # Зберігаємо в кеш для майбутнього
                        if chat_id not in chat_member_ids:
                            chat_member_ids[chat_id] = {}
                        chat_member_ids[chat_id][receiver_username] = receiver_id
                        break
            except Exception as e:
                print(f"⚠️ Не вдалося знайти користувача {receiver_username} серед адміністраторів: {e}")

        # Якщо все ще не знайшли, шукаємо в manual_users
        if not receiver_id:
            manual_key = f"{chat_id}"
            if manual_key in manual_users:
                for username, uid in manual_users[manual_key].items():
                    if username.lower() == receiver_username:
                        receiver_id = uid
                        break

        if not receiver_id:
            bot.reply_to(message, f"""❌ Користувач {receiver_username} не знайдений в чаті!

**Можливі причини:**
• Користувач ще не писав в чат
• Бот не бачить цього користувача

**Рішення:**
1. Нехай користувач напише повідомлення
2. Додайте бота в друзі
3. Спробуйте /members щоб побачити список""")
            return

        if receiver_id == sender_id:
            bot.reply_to(message, "❌ Не можна торгувати з самим собою!")
            return

        bot.reply_to(message, f"""💱 ТРЕЙД СТВОРЕНО!

Отримувач: {receiver_username}
Сума: {amount} монет

{receiver_username} має написати /accept <id> щоб прийняти трейд.

⏰ Трейд дійсний 24 години.""")

        # Створюємо трейд з правильним receiver_id
        trade_id = create_trade(sender_id, receiver_id, chat_id, amount)

        if trade_id:
            bot.reply_to(message, f"ID трейду: `{trade_id}`", parse_mode="Markdown")
        else:
            bot.reply_to(message, "❌ Помилка створення трейду!")
    except Exception as e:
        logger.error(f"❌ Помилка /trade: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['trades'])
def trades_cmd(message):
    """Показати активні трейди"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        # Отримуємо звичайні трейди (монетами)
        from db import get_pending_trades as get_pending_coin_trades
        trades = get_pending_coin_trades(user_id, chat_id)

        if not trades:
            bot.reply_to(message, "📭 Немає активних трейдів!")
            return

        text = "💱 **Активні трейди:**\n\n"

        for trade in trades:
            text += f"ID: `{trade['id']}`\n"
            text += f"Від: ID {trade['sender_id']}\n"
            text += f"Сума: {trade['coins_offered']} монет\n\n"

        text += "Використовуй /accept <id> щоб прийняти"

        bot.reply_to(message, text, parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ Помилка /trades: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['accept'])
def accept_trade_cmd(message):
    """Прийняти трейд"""
    chat_id = message.chat.id
    receiver_id = message.from_user.id

    try:
        parts = message.text.split()
        
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /accept <trade_id>")
            return
        
        try:
            trade_id = int(parts[1])
        except ValueError:
            bot.reply_to(message, "❌ ID має бути числом!")
            return
        
        # Отримуємо трейд
        trades = get_pending_trades(receiver_id, chat_id)
        trade = next((t for t in trades if t['id'] == trade_id), None)
        
        if not trade:
            bot.reply_to(message, "❌ Трейд не знайдено!")
            return
        
        # Приймаємо трейд
        if accept_trade(trade_id, trade['sender_id'], receiver_id, chat_id):
            bot.reply_to(message, f"""✅ **ТРЕЙД ПРИЙНЯТО!**

Отримано: {trade['coins_offered']} монет
Від: ID {trade['sender_id']}""")
            
            # 🐰 ІВЕНТ: Великдень - прийняття трейду = прогрес
            add_event_progress(receiver_id, chat_id, 'easter', 2)
            check_event_random_drop(receiver_id, chat_id, 'easter', 'трейду')
            # 🎄 ІВЕНТ: Різдво - ті самі дії дають сніжинки
            add_event_progress(receiver_id, chat_id, 'christmas', 2)
            check_event_random_drop(receiver_id, chat_id, 'christmas', 'трейду')
        else:
            bot.reply_to(message, "❌ Помилка прийняття трейду! Перевірте баланс.")
    except Exception as e:
        logger.error(f"❌ Помилка /accept: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['cancel'])
def cancel_trade_cmd(message):
    """Скасувати трейд"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()
        
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /cancel <trade_id>")
            return
        
        try:
            trade_id = int(parts[1])
        except ValueError:
            bot.reply_to(message, "❌ ID має бути числом!")
            return
        
        # Скасовуємо трейд
        if cancel_trade(trade_id):
            bot.reply_to(message, "✅ Трейд скасовано!")
        else:
            bot.reply_to(message, "❌ Помилка скасування трейду!")
    except Exception as e:
        logger.error(f"❌ Помилка /cancel: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# КВІЗ - УКРАЇНСЬКА ВІКТОРИНА
# ============================================

@bot.message_handler(commands=['quiz'])
def quiz_cmd(message):
    """Почати квіз"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        # Перевіряємо скільки вже відповів сьогодні
        progress = get_user_quiz_progress(user_id, chat_id)
        today_count = len(progress)
        
        if today_count >= 10:
            bot.reply_to(message, """🎯 **КВІЗ**

Ти вже відповів на 10 питань сьогодні!
Повертайся завтра за новими питаннями.

📊 Статистика: /quizstats""")
            return
        
        # Спершу питання, яких гравець ще не бачив, потім ті, де помилився,
        # потім «друге коло» (за пів нагороди). Сьогоднішні не повторюються.
        answered_today = {p['question_id'] for p in progress}
        history = _db.get_quiz_history(user_id, chat_id)
        quiz_offset, quiz_questions = QUIZ_SETS.get(i18n.current_lang(), QUIZ_SETS['uk'])
        fresh, wrong, second = [], [], []
        for i, q in enumerate(quiz_questions):
            qid = quiz_offset + i
            if qid in answered_today:
                continue
            past = history.get(qid)
            if past is None:
                fresh.append((qid, q))
            elif not past[0]:
                wrong.append((qid, q))
            else:
                second.append((qid, q))
        available_questions = fresh or wrong or second
        round_note = "\n🔁 Друге коло: за правильну відповідь пів нагороди." if not fresh and not wrong else ""

        if not available_questions:
            bot.reply_to(message, """🎯 КВІЗ

Сьогодні питань більше немає, повертайся завтра!

📊 Статистика: /quizstats""")
            return

        question_id, question = random.choice(available_questions)

        # Створюємо клавіатуру
        markup = types.InlineKeyboardMarkup(row_width=2)
        for i, option in enumerate(question['options']):
            # Додаємо user_id до callback_data для перевірки хто відповідає
            markup.add(types.InlineKeyboardButton(
                f"{i+1}. {no_translate(option)}",
                callback_data=f"quiz_{user_id}_{question_id}_{i}"
            ))

        text = f"""🎯 **КВІЗ - Питання #{today_count + 1}/10**

{no_translate(question['question'])}
{round_note}
Обери правильну відповідь:"""
        
        bot.send_message(chat_id, text, reply_markup=markup, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"❌ Помилка /quiz: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.callback_query_handler(func=lambda call: call.data.startswith('quiz_'))
def quiz_callback(call):
    """Обробка відповіді на квіз"""
    chat_id = call.message.chat.id
    user_id = call.from_user.id

    try:
        # Парсимо дані
        parts = call.data.split('_')
        if len(parts) != 4:
            bot.answer_callback_query(call.id, "❌ Помилка формату питання!", show_alert=True)
            return
        
        quiz_user_id = int(parts[1])  # Хто отримав питання
        question_id = int(parts[2])
        answer_id = int(parts[3])

        # Перевіряємо чи це той самий користувач який отримав питання
        if quiz_user_id != user_id:
            bot.answer_callback_query(call.id, "❌ Це не твоє питання! Створи своє /quiz", show_alert=True)
            return

        # Перевіряємо скільки вже відповів сьогодні
        progress = get_user_quiz_progress(user_id, chat_id)
        today_count = len(progress)

        if today_count >= 10:
            bot.answer_callback_query(call.id, "❌ Ти вже відповів на 10 питань сьогодні!", show_alert=True)
            return

        # Перевіряємо чи вже відповідав на це питання
        answered_ids = [p['question_id'] for p in progress]
        if question_id in answered_ids:
            bot.answer_callback_query(call.id, "❌ Ти вже відповідав на це питання!", show_alert=True)
            return

        question = get_quiz_question(question_id)
        if question is None:
            bot.answer_callback_query(call.id, "❌ Помилка формату питання!", show_alert=True)
            return
        is_correct = (answer_id == question['correct'])
        # Питання, на яке гравець уже колись правильно відповів: «друге коло», пів нагороди
        past = _db.get_quiz_history(user_id, chat_id).get(question_id)
        second_round = bool(past and past[0])
        quiz_coins, quiz_xp = (3, 2) if second_round else (5, 3)

        # Записуємо відповідь
        record_quiz_answer(user_id, chat_id, question_id, is_correct)

        # Нагорода за правильну відповідь
        if is_correct:
            add_coins(user_id, chat_id, quiz_coins)
            add_xp(user_id, chat_id, quiz_xp)

            # 🐰 ІВЕНТ: Великдень - правильна відповідь = прогрес
            add_event_progress(user_id, chat_id, 'easter', 1)
            check_event_random_drop(user_id, chat_id, 'easter', 'відповіді на квіз')
            # 🎄 ІВЕНТ: Різдво - ті самі дії дають сніжинки
            add_event_progress(user_id, chat_id, 'christmas', 1)
            check_event_random_drop(user_id, chat_id, 'christmas', 'відповіді на квіз')

            text = f"""✅ **ПРАВИЛЬНО!**

+{quiz_coins} монет
+{quiz_xp} XP

Правильна відповідь: {no_translate(question['options'][question['correct']])}

Натисни /quiz для наступного питання"""
            q_lines = quest_event(user_id, chat_id, 'quiz_3')
            correct_today = sum(1 for p in progress if p.get('correct')) + 1
            q_lines += check_achievements(user_id, chat_id, srcs=('q',),
                                          events=('quiz_10_day',) if correct_today >= 10 else ())
            if q_lines:
                text += "\n\n" + "\n".join(q_lines)
        else:
            text = f"""❌ **НЕПРАВИЛЬНО!**

Правильна відповідь: {no_translate(question['options'][question['correct']])}

Натисни /quiz для наступного питання"""

        bot.answer_callback_query(call.id)
        bot.edit_message_text(text, chat_id, call.message.message_id, parse_mode="Markdown")

    except Exception as e:
        if 'query is too old' in str(e):
            # Кнопку натиснули, поки бот перезапускався: відповідати вже пізно
            logger.warning("⚠️ quiz_callback: застаріле натискання, пропущено")
            return
        logger.error(f"❌ Помилка quiz_callback: {e}", exc_info=True)
        try:
            bot.answer_callback_query(call.id, "Помилка!")
        except Exception:
            pass


@bot.message_handler(commands=['quizstats'])
def quiz_stats_cmd(message):
    """Статистика квізу"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        stats = get_quiz_stats(user_id, chat_id)
        
        total = stats['total']
        correct = stats['correct']
        today = stats['today']
        
        accuracy = (correct / total * 100) if total > 0 else 0
        
        text = f"""📊 **СТАТИСТИКА КВІЗУ**

📅 Сьогодні: {today}/10 питань

📈 Загалом:
• Всього відповідей: {total}
• Правильних: {correct}
• Неправильних: {total - correct}
• Точність: {accuracy:.1f}%

💰 Нагорода: 5 монет + 3 XP за правильну відповідь

Натисни /quiz щоб продовжити!"""
        
        bot.reply_to(message, text, parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ Помилка /quizstats: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['stats'])
def stats_cmd(message):
    """Статистика чату"""
    chat_id = message.chat.id
    
    chat_stats = get_chat_stats(chat_id)
    
    if not chat_stats:
        bot.reply_to(message, "📭 Ще немає статистики в цьому чаті!")
        return
    
    total_messages = sum(s['count'] for s in chat_stats)
    top_count = min(10, len(chat_stats))
    
    text = f"📊 **Статистика чату**\n\n"
    text += f"Всього повідомлень: {total_messages}\n"
    text += f"Активних користувачів: {len(chat_stats)}\n\n"
    text += f"**Топ балакунів:**\n"
    
    emojis = ["🥇", "🥈", "🥉"]
    for i, stat in enumerate(chat_stats[:top_count]):
        if i < 3:
            emoji = emojis[i]
        else:
            emoji = f"{i+1}."
        
        username = stat.get('username', 'Unknown')
        if not username.startswith('@'):
            username = f"@{username}" if username else "Анонім"
        
        text += f"{emoji} {username} - {stat['count']} повід.\n"
    
    bot.reply_to(message, text, parse_mode="Markdown")


@bot.message_handler(commands=['leaderboard'])
def leaderboard_cmd(message):
    """Топ балакунів за тиждень"""
    chat_id = message.chat.id
    
    chat_stats = get_chat_stats(chat_id)
    
    if not chat_stats:
        bot.reply_to(message, "📭 Ще немає статистики в цьому чаті!")
        return
    
    # Фільтруємо за тиждень (7 днів = 604800 сек)
    week_ago = time.time() - 604800
    week_stats = [s for s in chat_stats if s.get('last_message', 0) > week_ago]
    week_stats.sort(key=lambda x: x['count'], reverse=True)
    
    if not week_stats:
        bot.reply_to(message, "📭 За тиждень ніхто не писав!")
        return
    
    text = "🏆 **Лідерборд за тиждень**\n\n"
    
    emojis = ["🥇", "🥈", "🥉"]
    for i, stat in enumerate(week_stats[:10]):
        if i < 3:
            emoji = emojis[i]
        else:
            emoji = f"{i+1}."
        
        username = stat.get('username', 'Unknown')
        if not username.startswith('@'):
            username = f"@{username}" if username else "Анонім"
        
        text += f"{emoji} {username} - {stat['count']} повід.\n"
    
    bot.reply_to(message, text, parse_mode="Markdown")


@bot.message_handler(commands=['activity'])
def activity_cmd(message):
    """Активність користувачів"""
    chat_id = message.chat.id
    
    chat_stats = get_chat_stats(chat_id)
    
    if not chat_stats:
        bot.reply_to(message, "📭 Ще немає статистики в цьому чаті!")
        return
    
    now = time.time()
    day_ago = now - 86400
    week_ago = now - 604800
    
    today_active = len([s for s in chat_stats if s.get('last_message', 0) > day_ago])
    week_active = len([s for s in chat_stats if s.get('last_message', 0) > week_ago])
    
    text = f"""📈 **Активність чату**

👥 Всього користувачів: {len(chat_stats)}
📍 Активні сьогодні: {today_active}
📍 Активні за тиждень: {week_active}

"""
    
    # Хто онлайн зараз (писав за останні 5 хв)
    five_min_ago = now - 300
    online = [s for s in chat_stats if s.get('last_message', 0) > five_min_ago]
    
    if online:
        text += "**Зараз онлайн:**\n"
        for stat in online[:5]:
            username = stat.get('username', 'Unknown')
            if not username.startswith('@'):
                username = f"@{username}" if username else "Анонім"
            text += f"• {username}\n"
    
    bot.reply_to(message, text, parse_mode="Markdown")


# ============================================
# АДМІНСЬКІ КОМАНДИ
# ============================================

@bot.message_handler(commands=['ban'])
def ban_cmd(message):
    """Забанити користувача (тільки адміни)"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    logger.info(f"🚫 /ban: chat_id={chat_id}, user_id={user_id}")

    if not is_group_admin(chat_id, user_id):
        logger.warning(f"❌ /ban: користувач {user_id} не адмін")
        bot.reply_to(message, "❌ Ця команда тільки для адміністраторів!")
        return

    if message.reply_to_message:
        target = message.reply_to_message.from_user
    else:
        bot.reply_to(message, "❌ Відповідай на повідомлення щоб забанити!")
        return

    if target.id == user_id:
        bot.reply_to(message, "❌ Не можна забанити самого себе!")
        return

    if target.is_bot:
        bot.reply_to(message, "❌ Не можна забанити бота!")
        return

    logger.info(f"🚫 Бан: {target.id} ({target.first_name})")
    ban_user(chat_id, target.id)

    try:
        bot.kick_chat_member(chat_id, target.id)
        bot.reply_to(message, f"✅ {target.first_name} забанено назавжди!")
        logger.info(f"✅ {target.first_name} забанено")
    except Exception as e:
        logger.error(f"❌ Помилка бану: {e}")
        bot.reply_to(message, f"❌ Не вдалося забанити: {e}")


@bot.message_handler(commands=['unban'])
def unban_cmd(message):
    """Розбанити користувача (тільки адміни)"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    if not is_group_admin(chat_id, user_id):
        bot.reply_to(message, "❌ Ця команда тільки для адміністраторів!")
        return
    
    if message.reply_to_message:
        target = message.reply_to_message.from_user
    else:
        bot.reply_to(message, "❌ Відповідай на повідомлення щоб розбанити!")
        return
    
    unban_user(chat_id, target.id)
    bot.reply_to(message, f"✅ {target.first_name} розбанено!")


@bot.message_handler(commands=['warn'])
def warn_cmd(message):
    """Попередження (тільки адміни)"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    logger.info(f"⚠️ /warn: chat_id={chat_id}, user_id={user_id}")

    if not is_group_admin(chat_id, user_id):
        logger.warning(f"❌ /warn: користувач {user_id} не адмін")
        bot.reply_to(message, "❌ Ця команда тільки для адміністраторів!")
        return

    if message.reply_to_message:
        target = message.reply_to_message.from_user
    else:
        bot.reply_to(message, "❌ Відповідай на повідомлення щоб видати попередження!")
        return

    if target.id == user_id:
        bot.reply_to(message, "❌ Не можна видати попередження самому собі!")
        return

    if target.is_bot:
        bot.reply_to(message, "❌ Не можна видати попередження боту!")
        return

    # Отримуємо причину
    parts = message.text.split(maxsplit=1)
    reason = parts[1] if len(parts) > 1 else "Без причини"

    warn_count = add_warn(chat_id, target.id, target.username or target.first_name, reason)
    logger.info(f"⚠️ Попередження: {target.first_name} ({warn_count}/3)")

    if warn_count >= 3:
        # Автоматичний бан після 3 попереджень
        ban_user(chat_id, target.id)
        try:
            bot.kick_chat_member(chat_id, target.id)
            bot.reply_to(message, f"⚠️ {target.first_name} отримав 3 попередження і забанено!")
            logger.info(f"✅ {target.first_name} забанено після 3 попереджень")
        except:
            bot.reply_to(message, f"⚠️ {target.first_name} отримав 3 попередження! (не вдалося забанити)")
            logger.warning(f"⚠️ Не вдалося забанити {target.first_name}")
    else:
        bot.reply_to(message, f"⚠️ {target.first_name} отримав попередження ({warn_count}/3)!\nПричина: {reason}")


@bot.message_handler(commands=['warnings'])
def warnings_cmd(message):
    """Показати попередження користувача"""
    chat_id = message.chat.id
    
    if message.reply_to_message:
        target = message.reply_to_message.from_user
    else:
        target = message.from_user
    
    warns = get_warns(chat_id, target.id)
    
    if not warns:
        bot.reply_to(message, f"✅ У {target.first_name} немає попереджень!")
        return
    
    text = f"⚠️ **Попередження {target.first_name}:**\n\n"
    for i, warn in enumerate(warns, 1):
        warn_time = time.strftime('%Y-%m-%d %H:%M', time.localtime(warn['time']))
        text += f"{i}. {warn['reason']} ({warn_time})\n"
    
    bot.reply_to(message, text, parse_mode="Markdown")


@bot.message_handler(commands=['clearwarns'])
def clearwarns_cmd(message):
    """Очистити попередження (тільки адміни)"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    if not is_group_admin(chat_id, user_id):
        bot.reply_to(message, "❌ Ця команда тільки для адміністраторів!")
        return
    
    if message.reply_to_message:
        target = message.reply_to_message.from_user
    else:
        bot.reply_to(message, "❌ Відповідай на повідомлення щоб очистити попередження!")
        return
    
    clear_warns(chat_id, target.id)
    bot.reply_to(message, f"✅ Попередження {target.first_name} очищено!")


@bot.message_handler(commands=['del'])
def del_cmd(message):
    """Видалити повідомлення (тільки адміни)"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    if not is_group_admin(chat_id, user_id):
        bot.reply_to(message, "❌ Ця команда тільки для адміністраторів!")
        return
    
    if message.reply_to_message:
        try:
            bot.delete_message(chat_id, message.reply_to_message.message_id)
            bot.delete_message(chat_id, message.message_id)  # Видаляємо і команду
        except Exception as e:
            bot.reply_to(message, f"❌ Не вдалося видалити: {e}")
    else:
        bot.reply_to(message, "❌ Відповідай на повідомлення щоб видалити!")


@bot.message_handler(commands=['pin'])
def pin_cmd(message):
    """Закріпити повідомлення (тільки адміни)"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    if not is_group_admin(chat_id, user_id):
        bot.reply_to(message, "❌ Ця команда тільки для адміністраторів!")
        return
    
    if message.reply_to_message:
        try:
            bot.pin_chat_message(chat_id, message.reply_to_message.message_id)
            bot.reply_to(message, "✅ Повідомлення закріплено!")
        except Exception as e:
            bot.reply_to(message, f"❌ Не вдалося закріпити: {e}")
    else:
        bot.reply_to(message, "❌ Відповідай на повідомлення щоб закріпити!")


@bot.message_handler(commands=['unpin'])
def unpin_cmd(message):
    """Відкріпити повідомлення (тільки адміни)"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    if not is_group_admin(chat_id, user_id):
        bot.reply_to(message, "❌ Ця команда тільки для адміністраторів!")
        return
    
    try:
        bot.unpin_chat_message(chat_id)
        bot.reply_to(message, "✅ Повідомлення відкріплено!")
    except Exception as e:
        bot.reply_to(message, f"❌ Не вдалося відкріпити: {e}")


@bot.message_handler(commands=['spam'])
def spam_cmd(message):
    """Увімкнути/вимкнути спам контроль (тільки адміни)"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    if not is_group_admin(chat_id, user_id):
        bot.reply_to(message, "❌ Ця команда тільки для адміністраторів!")
        return

    bot.reply_to(message, "📍 Спам контроль: 5 повідомлень за 10 секунд = мут на 1 хвилину\n\nБот автоматично мутить спаммерів!")


# ============================================
# ТРАХЕНЗЕБІТЕН - СПАРЮВАННЯ ХРЯКІВ
# ============================================

TRACHEN_COOLDOWN = 43200  # 12 годин в секундах
TRACHEN_ENERGY_COST = 10
TRACHEN_PREGNANCY_CHANCE = 0.1  # 10% шанс вагітності

@bot.message_handler(commands=['trachen'])
def trachen_cmd(message):
    """Трахензебітен - спарювання хряків"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        # Перевіряємо чи є хряк
        hryak = get_hryak(user_id, chat_id)
        if not hryak:
            bot.reply_to(message, "❌ У тебе ще немає хряка! Введи /grow")
            return

        # Перевірка ліміту дітей (максимум 10)
        children_count = get_children_count(user_id, chat_id)
        if children_count >= 10:
            bot.reply_to(message, f"""❌ **ДОСЯГНУТО ЛІМІТ ДІТЕЙ!**

У тебе вже {children_count}/10 дітей.

**Що робити:**
• /sacrificechild - жертва дитини
• /childmarry - одружити дітей (створення онуків)

Після звільнення місця зможеш знову мати дітей!""")
            return

        # Перевіряємо кулдаун
        last_trachen_time = get_last_trachen_time(user_id, chat_id)
        now = int(time.time())
        time_since_last = now - last_trachen_time

        if last_trachen_time > 0 and time_since_last < TRACHEN_COOLDOWN:
            hours_left = int((TRACHEN_COOLDOWN - time_since_last) / 3600)
            minutes_left = int(((TRACHEN_COOLDOWN - time_since_last) % 3600) / 60)
            bot.reply_to(message, f"⏳ Ще рано! Трахензебітен доступний раз на 12 годин.\n\nЗалишилось: {hours_left} год {minutes_left} хв")
            return
        
        # Витрачаємо енергію
        energy = TRACHEN_ENERGY_COST
        
        # Перевіряємо чи є партнер
        partner_id = None
        partner_hryak = None
        
        # Якщо є згадка користувача
        if message.reply_to_message and message.reply_to_message.from_user:
            partner_id = message.reply_to_message.from_user.id
            partner_hryak = get_hryak(partner_id, chat_id)
            if not partner_hryak:
                bot.reply_to(message, "❌ У цього користувача немає хряка!")
                return
            if partner_id == user_id:
                bot.reply_to(message, "❌ Не можна з самим собою!")
                return
        
        # Якщо немає партнера - вибираємо випадкового
        if not partner_id:
            # Отримуємо всіх гравців з хряками
            all_hryaky = []
            for key, h in hryaky_data.items():
                if h.get('chat_id') == chat_id and h.get('user_id') != user_id:
                    all_hryaky.append(h)
            
            if not all_hryaky:
                bot.reply_to(message, "❌ Немає інших гравців з хряками в чаті!")
                return
            
            partner_hryak = random.choice(all_hryaky)
            partner_id = partner_hryak['user_id']
        
        # Розраховуємо зміну ваги (від -15 до +25 кг)
        weight_change = random.randint(-15, 25)
        
        # Шанс вагітності (10%)
        is_pregnant = random.random() < TRACHEN_PREGNANCY_CHANCE
        children_count = 0
        
        if is_pregnant:
            # Вагітність може настати у будь-якого з партнерів (50/50)
            pregnant_user = user_id if random.random() < 0.5 else partner_id
            pregnant_hryak_name = hryak['name'] if pregnant_user == user_id else partner_hryak['name']
            other_user = partner_id if pregnant_user == user_id else user_id
            other_hryak_name = partner_hryak['name'] if pregnant_user == user_id else hryak['name']
            
            # Кількість дітей (1-3)
            children_count = random.randint(1, 3)
            
            # Створюємо вагітність
            create_pregnancy(
                pregnant_user, chat_id,
                other_user, other_hryak_name,
                pregnant_hryak_name, children_count
            )
        
        # Записуємо трахензебітен
        add_trachen_record(user_id, chat_id, partner_id, partner_hryak['name'], weight_change, energy)
        
        # Оновлюємо вагу хряка
        old_weight = hryak['weight']
        hryak['weight'] = max(1, hryak['weight'] + weight_change)
        if hryak['weight'] > hryak['max_weight']:
            hryak['max_weight'] = hryak['weight']
        save_hryak_to_db(f"{chat_id}_{user_id}", hryak)

        # Формуємо повідомлення
        emoji = "💕" if weight_change > 0 else "😔"
        pregnancy_emoji = "🤰" if is_pregnant else ""

        # Екрануємо спеціальні символи в іменах хряків
        hryak_name = escape_markdown(hryak['name'])
        partner_name = escape_markdown(partner_hryak['name'])

        text = f"""{emoji} **Трахензебітен відбувся!**

🐷 Твій хряк: {hryak_name}
💑 Партнер: {partner_name}
⚖️ Зміна ваги: {weight_change:+d} кг ({old_weight} → {hryak['weight']})
💪 Витрачено енергії: {energy}

{pregnancy_emoji}{"🎉 Вітаємо! Хтось вагітний!" if is_pregnant else ""}"""
        
        if is_pregnant:
            text += f"\n👶 Кількість дітей: {children_count}"
            text += f"\n⏳ Час до пологів: 10 хвилин"
        
        text += f"\n\n⏰ Наступний трахензебітен через 12 годин"
        
        bot.reply_to(message, text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"❌ Помилка /trachen: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['breed'])
def breed_cmd(message):
    """Схрещування хряків - створення потомства з генетикою"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()

        # Перевіряємо чи є хряк у користувача
        father_hryak = get_hryak(user_id, chat_id)
        if not father_hryak:
            bot.reply_to(message, "❌ У тебе ще немає хряка! Введи /grow")
            return

        # Перевірка ліміту дітей (максимум 10)
        children_count = get_children_count(user_id, chat_id)
        if children_count >= 10:
            bot.reply_to(message, f"""❌ **ДОСЯГНУТО ЛІМІТ ДІТЕЙ!**

У тебе вже {children_count}/10 дітей.

**Що робити:**
• /sacrificechild - жертва дитини
• /childmarry - одружити дітей (створення онуків)

Після звільнення місця зможеш знову мати дітей!""")
            return

        # Перевіряємо кулдаун (24 години)
        BREED_COOLDOWN = 86400
        last_breed_time = get_last_trachen_time(user_id, chat_id)  # Використовуємо той самий кулдаун
        now = int(time.time())
        time_since_last = now - last_breed_time

        if last_breed_time > 0 and time_since_last < BREED_COOLDOWN:
            hours_left = int((BREED_COOLDOWN - time_since_last) / 3600)
            minutes_left = int(((BREED_COOLDOWN - time_since_last) % 3600) / 60)
            bot.reply_to(message, f"⏳ Ще рано! Схрещування доступне раз на 24 години.\n\nЗалишилось: {hours_left} год {minutes_left} хв")
            return

        # Перевіряємо чи є партнер (reply на повідомлення)
        if not message.reply_to_message:
            bot.reply_to(message, """❌ Використання: /breed (у відповідь на повідомлення партнера)

**Схрещування** - це просунута версія /trachen:
• Потомство успадковує гени батьків
• Можливі рідкісні комбінації
• Шанс на мутації
• Дитина народжується відразу

⚠️ Вартість: 100 монет""")
            return

        # Отримуємо партнера
        partner_id = message.reply_to_message.from_user.id
        if partner_id == user_id:
            bot.reply_to(message, "❌ Не можна схрещувати з самим собою!")
            return

        mother_hryak = get_hryak(partner_id, chat_id)
        if not mother_hryak:
            bot.reply_to(message, "❌ У цього користувача немає хряка!")
            return

        # Перевіряємо чи вистачає монет
        user_currency = get_user_currency(user_id, chat_id)
        if not user_currency or user_currency.get('coins', 0) < 100:
            bot.reply_to(message, "❌ Недостатньо монет! Потрібно 100 монет.")
            return

        # Списуємо монети
        if spend_coins(user_id, chat_id, 100) is None:
            bot.reply_to(message, "❌ Недостатньо монет! Потрібно 100 монет.")
            return

        # Схрещуємо
        result = breed_hryaks(user_id, partner_id, chat_id, father_hryak, mother_hryak)

        if not result.get('success'):
            bot.reply_to(message, f"❌ Помилка схрещування: {result.get('error', 'Невідома помилка')}")
            return

        child = result.get('child')

        # Отримуємо генетичну сумісність
        compatibility = get_genetic_compatibility(user_id, partner_id, chat_id)

        # Формуємо повідомлення
        rarity_emoji = GENE_RARITIES.get(child['gene_rarity'], {}).get('color', '⚪')
        color_emoji = COLOR_TYPES.get(child['color_type'], {}).get('emoji', '🐷')

        # Екрануємо всі динамічні тексти для Markdown
        child_name_safe = escape_markdown(child['name'])
        father_name_safe = escape_markdown(father_hryak['name'])
        mother_name_safe = escape_markdown(mother_hryak['name'])
        inherited_trait_safe = escape_markdown(child.get('inherited_trait') or '')
        rarity_name_safe = escape_markdown(GENE_RARITIES.get(child['gene_rarity'], {}).get('name', 'Звичайний'))
        if compatibility.get('compatibility') == 'unknown':
            compatibility_text = "Н/Д (гени не знайдено)"
        else:
            compatibility_text = compatibility['compatibility']
        compatibility_safe = escape_markdown(compatibility_text)

        text = "🎉 \\*ПОТОМСТВО СТВОРЕНО\\!\\*\n\n"
        text += f"👨 Батько: {father_name_safe} \\(ID: {user_id}\\)\n"
        text += f"👩 Мати: {mother_name_safe} \\(ID: {partner_id}\\)\n\n"
        text += "👶 \\*Дитина:\\*\n"
        text += f"{color_emoji} Ім'я: {child_name_safe}\n"
        text += f"⚖️ Вага: {child['weight']} кг\n"
        text += f"{rarity_emoji} Рідкість: {rarity_name_safe}\n\n"
        text += "🧬 \\*Особливості:\\*"

        if child['has_mutation']:
            text += "\n🔴 \\*МУТАЦІЯ\\!\\* Унікальна здібність\\!"
        elif child.get('inherited_trait'):
            text += f"\n✨ {inherited_trait_safe}"
        else:
            text += "\n⚪ Без особливих ознак"

        text += f"\n\n💞 Сумісність генів: {compatibility_safe}"
        text += "\n💰 Витрачено: 100 монет"
        text += "\n\n⏰ Наступне схрещування через 24 години"

        # Зберігаємо гени дитини
        try:
            # Отримуємо ID останньої дитини
            children = get_children(user_id, chat_id)
            if children:
                latest_child = children[0]
                update_child_genes(
                    latest_child['id'],
                    child['gene_rarity'],
                    child['bonus_type'],
                    child['bonus_value'],
                    child['color_type']
                )
        except Exception as e:
            logger.error(f"❌ Помилка збереження генів дитини: {e}")

        # Встановлюємо кулдаун 24 години (той самий як і /trachen)
        add_trachen_record(user_id, chat_id, partner_id, mother_hryak['name'], 0, 0)

        bot.reply_to(message, text, parse_mode="MarkdownV2")

    except Exception as e:
        logger.error(f"❌ Помилка /breed: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['genes'])
def genes_cmd(message):
    """Показати гени хряка користувача"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        hryak = get_hryak(user_id, chat_id)
        if not hryak:
            bot.reply_to(message, "❌ У тебе ще немає хряка! Введи /grow")
            return

        genes = get_hryak_genes(user_id, chat_id)

        rarity_emoji = GENE_RARITIES.get(genes['gene_rarity'] if genes else 'C', {}).get('color', '⚪')
        color_emoji = COLOR_TYPES.get(genes['color_type'] if genes else 'normal', {}).get('emoji', '🐷')

        text = f"""🧬 **ГЕНИ ХРЯКА**

🐷 {escape_md_legacy(hryak['name'])}
{color_emoji} Колір: {COLOR_TYPES.get(genes['color_type'] if genes else 'normal', {}).get('name', 'Звичайний')}
{rarity_emoji} Рідкість: {GENE_RARITIES.get(genes['gene_rarity'] if genes else 'C', {}).get('name', 'Звичайний')}

"""

        if genes and genes.get('bonus_type'):
            bonus_name = BONUS_TYPES.get(genes['bonus_type'], {}).get('name', 'Бонус')
            text += f"✨ Бонус: +{genes['bonus_value']}% {bonus_name}\n"
        else:
            text += "✨ Бонус: Відсутній\n"

        if genes:
            text += f"🔮 Шанс мутації: {genes.get('mutation_chance', 0.05) * 100:.1f}%\n"

        text += f"""
**Команди:**
/breed - схрещування з іншим гравцем
/children - перегляд дітей
/childtop - топ дітей за вагою

**Як працює генетика:**
• Рідкість: C ⚪ → R 🔵 → E 🟣 → L 🟡 → S 🔴
• Колір успадковується від батьків
• Бонуси можуть комбінуватися
• Мутації дають унікальні здібності"""

        bot.reply_to(message, text, parse_mode="Markdown")

    except Exception as e:
        logger.error(f"❌ Помилка /genes: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['childmarry'])
def child_marry_cmd(message):
    """Одружити дітей (створити онуків)"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()
        
        if len(parts) < 3:
            bot.reply_to(message, """💕 **ОДРУЖЕННЯ ДІТЕЙ**

Використання: /childmarry <child1_id> <child2_id>

Приклад: /childmarry 1 2

**Вимоги:**
• Обидві дитини мають належати тобі
• Мінімум 100 монет за весілля
• Створюється онук зі змішаними характеристиками""")
            return
        
        try:
            child1_id = int(parts[1])
            child2_id = int(parts[2])
        except ValueError:
            bot.reply_to(message, "❌ ID мають бути числами!")
            return
        
        if child1_id == child2_id:
            bot.reply_to(message, "❌ Не можна одружити з самим собою!")
            return
        
        # Перевіряємо чи є діти
        children = get_children(user_id, chat_id)
        child1 = next((c for c in children if c['id'] == child1_id), None)
        child2 = next((c for c in children if c['id'] == child2_id), None)
        
        if not child1 or not child2:
            bot.reply_to(message, "❌ Діти не знайдені!")
            return
        
        # Списуємо 100 монет одним запитом (подвійне натискання не спише двічі)
        if spend_coins(user_id, chat_id, 100) is None:
            bot.reply_to(message, f"❌ Недостатньо монет! Потрібно 100")
            return
        
        # Створюємо онука
        grandchild_weight = max(1, int((child1['weight'] + child2['weight']) / 2) + random.randint(-5, 5))
        grandchild_name = f"{child1['name'][:2]}-{child2['name'][:2]}-G1"
        
        # Визначаємо спадкову ознаку
        traits = ['Швидкий', 'Сильний', 'Розумний', 'Хитрий', 'Великий', 'Малий']
        inherited_trait = random.choice(traits)
        
        add_child(user_id, chat_id, user_id, user_id, grandchild_name, grandchild_weight, inherited_trait)
        
        bot.reply_to(message, f"""💕 **ВЕСІЛЛЯ ВІДБУЛОСЯ!**

{child1['name']} + {child2['name']}

👶 Народився онук: {grandchild_name}
⚖️ Вага: {grandchild_weight} кг
🧬 Особливість: {inherited_trait}

💰 Витрачено: 100 монет""")
    except Exception as e:
        logger.error(f"❌ Помилка /childmarry: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['childtrain'])
def child_train_cmd(message):
    """Тренувати дитину"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()

        if len(parts) < 2:
            bot.reply_to(message, """💪 **ТРЕНУВАННЯ ДИТИНИ**

Використання: /childtrain <child_id>

Вартість: 50 монет
Ефект: +5 до ваги дитини
Кулдаун: 12 годин""")
            return

        try:
            child_id = int(parts[1])
        except ValueError:
            bot.reply_to(message, "❌ ID має бути числом!")
            return

        # Перевіряємо чи є дитина
        children = get_children(user_id, chat_id)
        child = next((c for c in children if c['id'] == child_id), None)

        if not child:
            bot.reply_to(message, "❌ Дитину не знайдено!")
            return

        # Перевіряємо кулдаун тренування
        from db import get_connection
        conn = get_connection()
        if conn:
            cursor = conn.cursor()
            cursor.execute('SELECT last_train FROM hryak_genes WHERE user_id = %s AND chat_id = %s', (user_id, chat_id))
            row = cursor.fetchone()
            last_train = int(row[0]) if row and row[0] else 0
            cursor.close()
            conn.close()

            CHILD_TRAIN_COOLDOWN = 43200  # 12 годин
            now = int(time.time())
            time_since_last = now - last_train if last_train > 0 else CHILD_TRAIN_COOLDOWN

            if last_train > 0 and time_since_last < CHILD_TRAIN_COOLDOWN:
                hours_left = int((CHILD_TRAIN_COOLDOWN - time_since_last) / 3600)
                minutes_left = int(((CHILD_TRAIN_COOLDOWN - time_since_last) % 3600) / 60)
                bot.reply_to(message, "⏳ **Ще рано!**\n\nЗалишилось: {} год {} хв".format(hours_left, minutes_left))
                return

        # Перевіряємо баланс
        currency = get_user_currency(user_id, chat_id)
        if currency['coins'] < 50:
            bot.reply_to(message, f"❌ Недостатньо монет! Потрібно 50")
            return

        # Знімаємо монети
        if spend_coins(user_id, chat_id, 50) is None:  # одним запитом, без подвійного списання
            bot.reply_to(message, "❌ Недостатньо монет!")
            return

        # Збільшуємо вагу
        new_weight = child['weight'] + 5

        # Оновлюємо дитину і last_train
        conn = get_connection()
        if conn:
            cursor = conn.cursor()
            cursor.execute('UPDATE children SET weight = %s WHERE id = %s', (new_weight, child_id))
            # Оновлюємо last_train
            cursor.execute('''
                INSERT INTO hryak_genes (user_id, chat_id, last_train)
                VALUES (%s, %s, %s)
                ON CONFLICT (user_id, chat_id) DO UPDATE SET last_train = %s
            ''', (user_id, chat_id, int(time.time()), int(time.time())))
            conn.commit()
            cursor.close()
            conn.close()

        # Екрануємо ім'я дитини
        child_name_safe = child['name'].replace('_', '\\_').replace('*', '\\*').replace('`', '\\`')

        bot.reply_to(message, f"""💪 **ТРЕНУВАННЯ ВІДБУЛОСЯ!**

Дитина: {child_name_safe}
Вага: {child['weight']} → {new_weight} кг (+5)

💰 Витрачено: 50 монет
⏰ Наступне тренування через 12 годин""")
    except Exception as e:
        logger.error(f"❌ Помилка /childtrain: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['childbonus'])
def child_bonus_cmd(message):
    """Показати бонуси від дітей"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        bonuses = get_children_bonuses(user_id, chat_id)

        if not bonuses.get('bonuses') or bonuses['children_count'] == 0:
            bot.reply_to(message, "👶 У тебе ще немає дітей!\n\nДіти дають бонуси до сили хряка!")
            return

        total_bonus = bonuses['total_bonus']

        text = f"""🎯 **БОНУСИ ВІД ДІТЕЙ**

👨‍👩‍👧‍👦 Всього дітей: {bonuses['children_count']}
✨ Загальний бонус: +{total_bonus:.1f}%

**Діти:**
"""
        for i, child_bonus in enumerate(bonuses['bonuses'][:10], 1):
            type_emoji = {'mutation': '🧬', 'legendary': '⭐', 'rare': '🔵', 'normal': '⚪'}.get(child_bonus['bonus_type'], '⚪')
            text += f"{i}. **{child_bonus['name']}** {type_emoji}\n"
            text += f"   ⚖️ Вага: {child_bonus['weight']} кг | Вік: {child_bonus['age_days']} дн.\n"
            text += f"   ✨ Бонус: +{child_bonus['bonus']:.1f}%\n\n"

        if len(bonuses['bonuses']) > 10:
            text += f"... і ще {len(bonuses['bonuses']) - 10} дітей\n"

        text += f"""
**Як працюють бонуси:**
• Бонус додається до сили твого хряка
• Діти з мутаціями дають 2x бонус
• Старші діти дають +10% за кожен день
• Максимальний вік для бонусу: 30 днів"""

        bot.reply_to(message, text, parse_mode="Markdown")

    except Exception as e:
        logger.error(f"❌ Помилка /childbonus: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['childraid'])
def child_raid_cmd(message):
    """Відправити дитину в рейд"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()

        if len(parts) < 2:
            bot.reply_to(message, """❌ **Використання:** /childraid <ID дитини> [тип]

**Типи рейдів:**
• coins - по монети (за замовчуванням)
• xp - по досвід
• items - по предмети

**Приклад:** `/childraid 123 coins`""")
            return

        child_id = int(parts[1])
        raid_type = parts[2].lower() if len(parts) > 2 else 'coins'

        if raid_type not in ['coins', 'xp', 'items']:
            bot.reply_to(message, "❌ Невірний тип рейду! Обирай: coins, xp, items")
            return

        # Отримуємо дитину
        children = get_children(user_id, chat_id)
        child = None
        for c in children:
            if c['id'] == child_id:
                child = c
                break

        if not child:
            bot.reply_to(message, "❌ Ця дитина не знайдена!")
            return

        # Перевіряємо чи є активний рейд
        active_raid = get_active_child_raid(child_id, chat_id)
        if active_raid:
            end_time = active_raid['end_time']
            now = int(time.time())
            if now < end_time:
                time_left = end_time - now
                minutes_left = int(time_left / 60)
                bot.reply_to(message, f"⏰ **Дитина вже в рейді!**\n\nЗалишилося: {minutes_left} хв.\n\nОтримати нагороду: /childclaim {active_raid['id']}")
                return

        # Відправляємо в рейд
        result = send_child_on_raid(child_id, user_id, chat_id, raid_type)

        if not result:
            bot.reply_to(message, "❌ Помилка відправки в рейд!")
            return

        # Перевіряємо чи не повернуто помилку
        if result.get('error') == 'cooldown':
            cooldown_left = int(result.get('cooldown_left', 0) / 60)
            bot.reply_to(message, f"⏰ **Зачекайте!**\n\nМинуло занадто мало часу з останнього рейду.\n\nЗалишилося: {cooldown_left} хв.")
            return

        if 'raid_time' not in result:
            bot.reply_to(message, "❌ Помилка: рейд не вдалося створити. Перевірте витривалість дитини.")
            return

        raid_time_minutes = int(result['raid_time'] / 60)
        reward_type = {'coins': '💰 монет', 'xp': '⭐ XP', 'items': '🎁 предметів'}.get(raid_type, '💰 монет')
        
        # Застосовуємо бонус від дітей
        bonuses = get_children_bonuses(user_id, chat_id)
        bonus_mult = 1 + (bonuses.get('total_bonus', 0) / 100)
        final_reward = int(result['reward'] * bonus_mult)

        # Екрануємо ім'я дитини
        child_name_safe = child['name'].replace('_', '\\_').replace('*', '\\*').replace('`', '\\`')

        text = f"""🗡️ **РЕЙД ВІДПРАВЛЕНО!**

Дитина: {child_name_safe}
Тип рейду: {raid_type.upper()}
Очікувана нагорода: {final_reward} {reward_type}
(Бонус: +{bonuses.get('total_bonus', 0):.1f}%)
Час рейду: {raid_time_minutes} хв.

**ID рейду:** `{result['raid_id']}`
**По завершенню:**
Введи /childclaim {result['raid_id']} щоб отримати нагороду!"""

        bot.reply_to(message, text, parse_mode="Markdown")

    except ValueError:
        bot.reply_to(message, "❌ Невірний ID дитини!")
    except Exception as e:
        logger.error(f"❌ Помилка /childraid: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['childclaim'])
def child_claim_cmd(message):
    """Отримати нагороду за рейд"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()

        if len(parts) < 2:
            bot.reply_to(message, """❌ **Використання:** /childclaim <ID рейду>

**Перевірити активні рейди:**
/children - показує всіх дітей
Якщо дитина в рейді, буде індикатор

**Приклад:** `/childclaim 123`""")
            return

        raid_id = int(parts[1])

        # Отримуємо нагороду
        result = claim_child_raid(raid_id, user_id, chat_id)

        if not result:
            bot.reply_to(message, "❌ Рейд не знайдено або ви не маєте прав!")
            return

        if result.get('error'):
            if 'ще не завершився' in result['error']:
                end_time = result.get('end_time', 0)
                now = int(time.time())
                time_left = end_time - now
                minutes_left = int(time_left / 60)
                bot.reply_to(message, f"⏰ **Рейд ще не завершився!**\n\nЗалишилося: {minutes_left} хв.\n\nСпробуйте пізніше.")
                return
            bot.reply_to(message, f"❌ Помилка: {result['error']}")
            return

        # Отримуємо нагороду
        reward = result['reward']
        raid_type = result['raid_type']
        child_id = result['child_id']

        # Застосовуємо бонус від дітей
        bonuses = get_children_bonuses(user_id, chat_id)
        bonus_mult = 1 + (bonuses.get('total_bonus', 0) / 100)
        final_reward = int(reward * bonus_mult)

        # Видаємо нагороду
        if raid_type == 'coins':
            add_coins(user_id, chat_id, final_reward)
            reward_text = f"💰 {final_reward} монет"
        elif raid_type == 'xp':
            add_xp(user_id, chat_id, final_reward)
            reward_text = f"⭐ {final_reward} XP"
        elif raid_type == 'items':
            # TODO: Реалізувати предмети
            add_coins(user_id, chat_id, final_reward)
            reward_text = f"💰 {final_reward} монет (предмети незабаром)"

        # Отримуємо дитину
        children = get_children(user_id, chat_id)
        child = next((c for c in children if c['id'] == child_id), None)
        child_name = child['name'].replace('_', '\\_').replace('*', '\\*').replace('`', '\\`') if child else f"ID {child_id}"

        bot.reply_to(message, f"""✅ **РЕЙД ЗАВЕРШЕНО!**

Дитина: {child_name}
Нагорода: {reward_text}
Бонус: +{bonuses.get('total_bonus', 0):.1f}%

Дитина тепер може знову відправитись в рейд!
/childraid {child_id}""")

    except ValueError:
        bot.reply_to(message, "❌ Невірний ID рейду!")
    except Exception as e:
        logger.error(f"❌ Помилка /childclaim: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['childstamina_upgrade'])
def child_stamina_upgrade_cmd(message):
    """Покращити витривалість дітей"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        # Отримуємо поточну витривалість
        stamina = get_child_stamina(user_id, chat_id)
        current_level = stamina['stamina_level']
        
        # Розрахунок вартості
        upgrade_cost = int(100 * (2 ** (current_level - 1)))
        new_max_time = min(120, (current_level + 1) * 5)
        
        # Перевірка балансу
        currency = get_user_currency(user_id, chat_id)
        if currency['coins'] < upgrade_cost:
            bot.reply_to(message, f"""❌ **Недостатньо монет!**

Вартість покращення: {upgrade_cost} монет
У вас: {currency['coins']} монет

Заробіть більше монет в рейдах!""")
            return
        
        # Списуємо монети
        if spend_coins(user_id, chat_id, upgrade_cost) is None:  # одним запитом, без подвійного списання
            bot.reply_to(message, "❌ Недостатньо монет!")
            return
        
        # Покращуємо витривалість
        result = upgrade_child_stamina(user_id, chat_id)
        
        if not result:
            bot.reply_to(message, "❌ Помилка покращення!")
            return
        
        bot.reply_to(message, f"""✅ **ВИТРИВАЛІСТЬ ПОКРАЩЕНО!**

Рівень: {current_level} → {result['new_level']}
Макс. час рейду: {min(120, current_level * 5)} → {new_max_time} хв
Вартість: {upgrade_cost} монет

Наступне покращення: {int(100 * (2 ** (result['new_level'] - 1)))} монет""")

    except Exception as e:
        logger.error(f"❌ Помилка /childstamina_upgrade: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['childduel'])
def child_duel_cmd(message):
    """Дуель дітей"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()

        if len(parts) < 2 or not message.reply_to_message:
            bot.reply_to(message, """❌ **Використання:** /childduel <ID твоєї дитини>
(У відповідь на повідомлення суперника з його дитиною)

**Дуель дітей:**
• Переможець отримує 50% ваги дитини суперника
• Батьки отримують монети та XP
• Кулдаун: 6 годин""")
            return

        my_child_id = int(parts[1])
        opponent_id = message.reply_to_message.from_user.id

        # Отримуємо свою дитину
        my_children = get_children(user_id, chat_id)
        my_child = None
        for c in my_children:
            if c['id'] == my_child_id:
                my_child = c
                break

        if not my_child:
            bot.reply_to(message, "❌ Ця дитина не знайдена!")
            return

        # Отримуємо дитину суперника
        opponent_children = get_children(opponent_id, chat_id)
        if not opponent_children:
            bot.reply_to(message, "❌ У суперника немає дітей!")
            return

        # Беремо першу дитину суперника (або можна додати вибір)
        opponent_child = opponent_children[0]

        # Розраховуємо силу
        my_power = get_child_power(my_child_id, chat_id)
        opponent_power = get_child_power(opponent_child['id'], chat_id)

        if not my_power or not opponent_power:
            bot.reply_to(message, "❌ Помилка розрахунку сили!")
            return

        # Визначаємо переможця
        my_roll = random.uniform(0.8, 1.2) * my_power['power']
        opponent_roll = random.uniform(0.8, 1.2) * opponent_power['power']

        if my_roll > opponent_roll:
            winner = user_id
            weight_gain = int(opponent_child['weight'] * 0.5)
            coins_reward = 100
            xp_reward = 50
            # Екрануємо імена дітей
            my_child_name = my_child['name'].replace('_', '\\_').replace('*', '\\*').replace('`', '\\`')
            opponent_child_name = opponent_child['name'].replace('_', '\\_').replace('*', '\\*').replace('`', '\\`')
            text = f"""🏆 **ПЕРЕМОГА!**

Твоя дитина **{my_child_name}** перемогла!
⚖️ +{weight_gain} кг до ваги
💰 +{coins_reward} монет
⭐ +{xp_reward} XP"""

            # Оновлюємо вагу
            from db import get_connection, add_coins, add_xp
            conn = get_connection()
            if conn:
                cursor = conn.cursor()
                cursor.execute('UPDATE children SET weight = %s WHERE id = %s', 
                              (my_child['weight'] + weight_gain, my_child_id))
                conn.commit()
                cursor.close()
                conn.close()
            add_coins(user_id, chat_id, coins_reward)
            add_xp(user_id, chat_id, xp_reward)

        else:
            # Екрануємо імена дітей
            my_child_name = my_child['name'].replace('_', '\\_').replace('*', '\\*').replace('`', '\\`')
            opponent_child_name = opponent_child['name'].replace('_', '\\_').replace('*', '\\*').replace('`', '\\`')
            text = f"""💀 **ПОРАЗКА!**

Твоя дитина **{my_child_name}** програла дитині **{opponent_child_name}**.
Наступного разу пощастить!"""

        bot.reply_to(message, text, parse_mode="Markdown")

    except ValueError:
        bot.reply_to(message, "❌ Невірний ID дитини!")
    except Exception as e:
        logger.error(f"❌ Помилка /childduel: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['children'])
def children_cmd(message):
    """Показати дітей користувача"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        children_list = get_children(user_id, chat_id)
        children_count = get_children_count(user_id, chat_id)

        if not children_list:
            bot.reply_to(message, "👶 У тебе ще немає дітей\\!\n\nЗаведи дітей через /trachen або /breed\n\n📊 Ліміт: {}/10".format(children_count), parse_mode="MarkdownV2")
            return

        text = "👶 *Твої діти:* \\({}/10\\)\n\n".format(children_count)

        for i, child in enumerate(children_list, 1):
            born_date = time.strftime('%d.%m.%Y', time.localtime(child['born_at']))
            # Екрануємо крапки в даті
            born_date = born_date.replace('.', '\\.')

            # Отримуємо гени дитини
            child_genes = get_hryak_genes(child['user_id'], chat_id)
            rarity_emoji = "⚪"
            if child_genes:
                rarity_emoji = GENE_RARITIES.get(child_genes.get('gene_rarity', 'C'), {}).get('color', '⚪')

            # Перевіряємо чи є співвласником
            ownership = ""
            if child.get('co_owner_id'):
                ownership = " 🤝 Спільно"
            elif child.get('user_id') != user_id:
                ownership = " 👥 Ви співвласник"

            # Перевіряємо чи дитина в рейді
            raid_status = ""
            active_raid = get_active_child_raid(child['id'], chat_id)
            if active_raid and not active_raid.get('claimed', True):
                now = int(time.time())
                if now < active_raid['end_time']:
                    time_left = active_raid['end_time'] - now
                    minutes_left = int(time_left / 60)
                    raid_status = " 🗡️ В рейді \\({} хв\\)".format(minutes_left)
                else:
                    raid_status = " ✅ Готовий до claim\\! \\(/childclaim {}\\)".format(active_raid['id'])

            # Екрануємо спеціальні символи в тексті
            child_name = escape_markdown(child['name'])
            inherited_trait = escape_markdown(child['inherited_trait'] or 'Немає')

            text += "{}\\. `{}` \\- *{}* {}{}{}\n".format(i, child['id'], child_name, rarity_emoji, ownership, raid_status)
            text += "   ⚖️ Вага: {} кг\n".format(child['weight'])
            text += "   🎂 Народжений: {}\n".format(born_date)
            text += "   🧬 Особливість: {}\n\n".format(inherited_trait)

        text += "\n*Команди:*\n"
        text += "/childinfo \\<ID\\> \\- інформація\n"
        text += "/renamechild \\<ID\\> \\<ім'я\\> \\- перейменувати\n"
        text += "/sacrificechild \\<ID\\> \\- жертва\n"
        text += "/childmarry \\<ID1\\> \\<ID2\\> \\- одружити\n"
        text += "/childtrain \\<ID\\> \\- тренувати\n"
        text += "/childraid \\<ID\\> \\[тип\\] \\- рейд\n"
        text += "/childclaim \\<ID рейду\\> \\- отримати нагороду\n"
        text += "/childstamina\\_upgrade \\- покращити витривалість\n"
        text += "/genes \\- гени твого хряка\n\n"
        text += "*Приклад:* `/childinfo 123`"

        bot.reply_to(message, text, parse_mode="MarkdownV2")

    except Exception as e:
        logger.error(f"❌ Помилка /children: {e}", exc_info=True)
        bot.reply_to(message, "❌ Помилка: {}".format(escape_markdown(str(e))), parse_mode="MarkdownV2")


@bot.message_handler(commands=['childinfo'])
def child_info_cmd(message):
    """Інформація про дитину"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()

        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /childinfo <ID дитини>\n\nДізнайся ID командою /children")
            return

        child_id = int(parts[1])
        child = get_child(child_id, chat_id)

        if not child:
            bot.reply_to(message, "❌ Дитину не знайдено!")
            return

        # Перевіряємо чи це дитина користувача
        if child['user_id'] != user_id:
            bot.reply_to(message, "❌ Це не твоя дитина!")
            return

        born_date_raw = time.strftime('%d.%m.%Y %H:%M', time.localtime(child['born_at']))
        born_date = escape_markdown(born_date_raw)

        # Отримуємо гени дитини
        child_genes = get_hryak_genes(child['user_id'], chat_id)
        rarity_emoji = "⚪"
        color_emoji = "🐷"

        if child_genes:
            rarity_emoji = GENE_RARITIES.get(child_genes.get('gene_rarity', 'C'), {}).get('color', '⚪')
            color_emoji = COLOR_TYPES.get(child_genes.get('color_type', 'normal'), {}).get('emoji', '🐷')

        # Екрануємо спеціальні символи
        child_name = escape_markdown(child['name'])
        inherited_trait = escape_markdown(child['inherited_trait'] or 'Немає')

        weight_text = escape_markdown(str(child['weight']))
        age_days = int((time.time() - child['born_at']) / 86400)
        father_id = escape_markdown(str(child['father_user_id']))
        mother_id = escape_markdown(str(child['mother_user_id']))

        text = "👶 \\*ІНФОРМАЦІЯ ПРО ДИТИНУ\\* {rarity_emoji}\n\n".format(rarity_emoji=rarity_emoji)
        text += "{color_emoji} \\*Ім'я:\\* {child_name}\n".format(color_emoji=color_emoji, child_name=child_name)
        text += "⚖️ \\*Вага:\\* {weight} кг\n".format(weight=weight_text)
        text += "🧬 \\*Особливість:\\* {trait}\n\n".format(trait=inherited_trait)
        text += "\\*Батьки:\\*\n"
        text += "👨 Батько: ID {fid}\n".format(fid=father_id)
        text += "👩 Мати: ID {mid}\n\n".format(mid=mother_id)
        text += "\\*Народжений:\\* {born}\n".format(born=born_date)
        text += "\\*Вік:\\* {age} дн\\.\n".format(age=age_days)

        if child_genes:
            rarity_name = escape_markdown(GENE_RARITIES.get(child_genes.get('gene_rarity', 'C'), {}).get('name', 'Звичайний'))
            color_name = escape_markdown(COLOR_TYPES.get(child_genes.get('color_type', 'normal'), {}).get('name', 'Звичайний'))
            text += "\n\\*Гени:\\*\n"
            text += "• Рідкість: {rarity} {emoji}\n".format(rarity=rarity_name, emoji=rarity_emoji)
            text += "• Колір: {color} {emoji}\n".format(color=color_name, emoji=color_emoji)

            if child_genes.get('bonus_type'):
                bonus_name = escape_markdown(BONUS_TYPES.get(child_genes['bonus_type'], {}).get('name', 'Бонус'))
                bonus_val = escape_markdown(str(child_genes['bonus_value']))
                text += "• Бонус: \\+{val}% {name}\n".format(val=bonus_val, name=bonus_name)

            mut_chance = escape_markdown("{:.1f}".format(child_genes.get('mutation_chance', 0.05) * 100))
            text += "• Шанс мутації: {val}%\n".format(val=mut_chance)

        child_id_text = escape_markdown(str(child_id))
        text += "\n\\*Команди:\\*\n"
        text += "/renamechild {id} \\<нове ім'я\\> \\- перейменувати\n".format(id=child_id_text)
        text += "/sacrificechild {id} \\- жертва \\(монети \\+ XP\\)".format(id=child_id_text)

        bot.reply_to(message, text, parse_mode="MarkdownV2")

    except ValueError:
        bot.reply_to(message, "❌ Невірний ID дитини!")
    except Exception as e:
        logger.error(f"❌ Помилка /childinfo: {e}", exc_info=True)
        bot.reply_to(message, "❌ Помилка: {}".format(escape_markdown(str(e))), parse_mode="MarkdownV2")


@bot.message_handler(commands=['renamechild'])
def rename_child_cmd(message):
    """Перейменувати дитину"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split(maxsplit=2)
        
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /renamechild <ID> <нове ім'я>")
            return
        
        child_id = int(parts[1])
        new_name = parts[2][:32]  # Макс 32 символи
        
        # Перевіряємо чи це дитина користувача
        child = get_child(child_id, chat_id)
        if not child or child['user_id'] != user_id:
            bot.reply_to(message, "❌ Це не твоя дитина!")
            return
        
        # Перейменовуємо
        if rename_child(child_id, user_id, chat_id, new_name):
            bot.reply_to(message, f"✅ Дитину перейменовано на **{new_name}**!", parse_mode="Markdown")
        else:
            bot.reply_to(message, "❌ Помилка перейменування!")
    
    except ValueError:
        bot.reply_to(message, "❌ Невірний ID дитини!")
    except Exception as e:
        logger.error(f"❌ Помилка /renamechild: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['childtop'])
def child_top_cmd(message):
    """Топ дітей за вагою"""
    chat_id = message.chat.id

    try:
        children = get_top_children(chat_id, limit=10)

        if not children:
            bot.reply_to(message, "👶 ТОП ДІТЕЙ\n\nВ чаті ще немає дітей!")
            return

        text = "🏆 ТОП ДІТЕЙ ЗА ВАГОЮ\n\n"

        for i, child in enumerate(children, 1):
            medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
            
            # Екрануємо спеціальні символи в імені
            child_name = child['name'].replace('_', '\\_').replace('*', '\\*').replace('`', '\\`')
            
            # Екрануємо спеціальні символи в особливості
            trait_text = ""
            if child['inherited_trait']:
                trait = child['inherited_trait'].replace('_', '\\_').replace('*', '\\*').replace('`', '\\`')
                trait_text = f" ({trait})"
            
            # Обрізаємо імена батьків і екрануємо
            father_name = child['father_name'][:15].replace('_', '\\_').replace('*', '\\*') if child.get('father_name') else "Unknown"
            mother_name = child['mother_name'][:15].replace('_', '\\_').replace('*', '\\*') if child.get('mother_name') else "Unknown"
            
            text += f"{medal} {child_name} - {child['weight']} кг{trait_text}\n"
            text += f"   Батьки: {father_name} + {mother_name}\n\n"

        bot.reply_to(message, text)

    except Exception as e:
        logger.error(f"❌ Помилка /childtop: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['sacrificechild'])
def sacrifice_child_cmd(message):
    """Жертва дитини для бонусів"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /sacrificechild <ID дитини>")
            return
        
        child_id = int(parts[1])
        
        # Перевіряємо чи це дитина користувача
        child = get_child(child_id, chat_id)
        if not child or child['user_id'] != user_id:
            bot.reply_to(message, "❌ Це не твоя дитина!")
            return
        
        # Жертвуємо
        result = sacrifice_child(child_id, user_id, chat_id)
        
        if result:
            add_coins(user_id, chat_id, result['coins'])
            add_xp(user_id, chat_id, result['xp'])

            # Екрануємо ім'я дитини
            child_name_safe = child['name'].replace('_', '\\_').replace('*', '\\*').replace('`', '\\`')

            bot.reply_to(message, f"""🔥 **ЖЕРТВА ПРИЙНЯТА!**

Дитина **{child_name_safe}** пожертвована!

💰 Отримано: +{result['coins']} монет
⭐ Отримано: +{result['xp']} XP

Вага дитини: {result['weight']} кг""", parse_mode="Markdown")
        else:
            bot.reply_to(message, "❌ Помилка жертви!")
    
    except ValueError:
        bot.reply_to(message, "❌ Невірний ID дитини!")
    except Exception as e:
        logger.error(f"❌ Помилка /sacrificechild: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['pregnancies'])
def pregnancies_cmd(message):
    """Показати вагітності в чаті"""
    chat_id = message.chat.id
    
    try:
        pregnancies_list = get_all_pregnancies(chat_id)
        
        if not pregnancies_list:
            bot.reply_to(message, "🤰 Наразі немає вагітних хряків в чаті!")
            return
        
        text = "🤰 **Вагітні хряки:**\n\n"
        now = int(time.time())
        
        for i, preg in enumerate(pregnancies_list, 1):
            time_left = preg['due_date'] - now
            if time_left > 0:
                minutes_left = int(time_left / 60)
                hours_left = int(minutes_left / 60)
                mins = minutes_left % 60
                time_str = f"{hours_left} год {mins} хв" if hours_left > 0 else f"{mins} хв"
            else:
                time_str = "Готовий до пологів!"
            
            text += f"{i}. 🐷 {preg['mother_hryak_name']}\n"
            text += f"   👨 Батько: {preg['father_hryak_name']}\n"
            text += f"   👶 Дітей: {preg['children_count']}\n"
            text += f"   ⏳ Час до пологів: {time_str}\n\n"
        
        bot.reply_to(message, text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"❌ Помилка /pregnancies: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['claimchildren'])
def claim_children_cmd(message):
    """Забрати дітей після пологів"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        pregnancy = get_pregnancy(user_id, chat_id)
        
        if not pregnancy:
            bot.reply_to(message, "❌ У тебе немає активної вагітності!")
            return
        
        if pregnancy.get('claimed', False):
            bot.reply_to(message, "❌ Ти вже забрав дітей!")
            return
        
        now = int(time.time())
        if now < pregnancy['due_date']:
            time_left = int((pregnancy['due_date'] - now) / 60)
            bot.reply_to(message, f"⏳ Ще рано! До пологів залишилось {time_left} хвилин.")
            return
        
        # Народжуємо дітей
        hryak = get_hryak(user_id, chat_id)
        if not hryak:
            bot.reply_to(message, "❌ У тебе немає хряка!")
            return
        
        father_hryak = get_hryak(pregnancy['father_user_id'], chat_id)
        father_name = father_hryak['name'] if father_hryak else "Невідомий"

        children_names = []
        for i in range(pregnancy['children_count']):
            # Генеруємо ім'я дитини
            child_name = f"{hryak['name'][:3]}-{father_name[:3]}-{i+1}"
            # Екрануємо спеціальні символи
            child_name = child_name.replace('_', '\\_').replace('*', '\\*').replace('`', '\\`')
            # Вага дитини (середнє між батьками + рандом)
            father_weight = father_hryak['weight'] if father_hryak else 10
            child_weight = max(1, int((hryak['weight'] + father_weight) / 2) + random.randint(-5, 5))

            # Спадкова ознака
            traits = ['Швидкий', 'Сильний', 'Розумний', 'Хитрий', 'Великий', 'Малий']
            inherited_trait = random.choice(traits) if random.random() < 0.3 else ''

            # Додаємо дитину
            add_child(
                user_id, chat_id,
                pregnancy['father_user_id'], user_id,
                child_name, child_weight, inherited_trait
            )
            children_names.append(child_name)
        
        # Позначаємо вагітність як виконану
        claim_pregnancy(pregnancy['id'])
        
        # Нагорода за дітей
        reward_coins = pregnancy['children_count'] * 50
        reward_xp = pregnancy['children_count'] * 25
        add_coins(user_id, chat_id, reward_coins)
        add_xp(user_id, chat_id, reward_xp)
        
        text = f"""🎉 **Пологи відбулися!**

🐷 {hryak['name']} народив {pregnancy['children_count']} дітей:
{', '.join(children_names)}

💰 Нагорода: +{reward_coins} монет, +{reward_xp} XP

Використовуй /children щоб побачити дітей!"""
        
        bot.reply_to(message, text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"❌ Помилка /claimchildren: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# ТУРНІРИ
# ============================================

@bot.message_handler(commands=['tournament'])
def tournament_cmd(message):
    """Турніри - створити або приєднатися"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()

        # Якщо немає аргументів - показуємо інфо
        if len(parts) < 2:
            active_tournament = get_active_tournament(chat_id)

            if not active_tournament:
                text = """🏆 **ТУРНІРИ**

Вхідний внесок: 10 монет
Призовий фонд: 70% від збору
Друге місце: 20% від збору
Організатор: 10%

**Команди:**
/tournament create <назва> - створити турнір
/tournament join - приєднатися до турніру
/tournament start - почати турнір (адмін)
/tournament info - інформація про активний турнір

**Формат:** Олімпійська система (на вибування)
Переможець визначається за вагою хряка!"""
            else:
                participants = get_tournament_participants(active_tournament['id'])
                text = f"""🏆 **ТУРНІР: {active_tournament['name']}**

Вхідний внесок: {active_tournament['entry_fee']} монет
Призовий фонд: {active_tournament['prize_pool']} монет
Учасників: {len(participants)}
Статус: {active_tournament['status']}

**Учасники:**
"""
                for i, p in enumerate(participants, 1):
                    hryak = get_hryak(p['user_id'], chat_id)
                    name = hryak['name'] if hryak else "Невідомо"
                    text += f"{i}. {name} - {p['hryak_weight']} кг\n"

                text += "\n**Команди:**\n/tournament join - приєднатися\n/tournament start - почати (адмін)"

            bot.reply_to(message, text, parse_mode="Markdown")
            return

        action = parts[1].lower()

        # Створення турніру
        if action == 'create':
            # Перевіряємо чи вже є активний турнір
            active_tournament = get_active_tournament(chat_id)
            if active_tournament:
                bot.reply_to(message, "❌ Вже є активний турнір! Зачекайте завершення.")
                return

            # Отримуємо назву турніру
            tournament_name = ' '.join(parts[2:]) if len(parts) > 2 else f"Турнір #{int(time.time()) % 10000}"

            # Створюємо турнір
            tournament_id = create_tournament(chat_id, tournament_name, entry_fee=10)

            if tournament_id:
                text = f"""🏆 **ТУРНІР СТВОРЕНО!**

Назва: {tournament_name}
Вхідний внесок: 10 монет
ID турніру: {tournament_id}

Напиши /tournament join щоб приєднатися!
Мінімум 4 учасники для старту."""
                bot.reply_to(message, text, parse_mode="Markdown")
            else:
                bot.reply_to(message, "❌ Помилка створення турніру!")

        # Приєднання до турніру
        elif action == 'join':
            active_tournament = get_active_tournament(chat_id)

            if not active_tournament:
                bot.reply_to(message, "❌ Немає активного турніру!")
                return

            if active_tournament['status'] != 'waiting':
                bot.reply_to(message, "❌ Турнір вже почався!")
                return

            # Перевіряємо чи вже в турнірі
            participants = get_tournament_participants(active_tournament['id'])
            for p in participants:
                if p['user_id'] == user_id:
                    bot.reply_to(message, "✅ Ти вже в турнірі!")
                    return

            # Перевіряємо чи є хряк
            hryak = get_hryak(user_id, chat_id)
            if not hryak:
                bot.reply_to(message, "❌ У тебе немає хряка! Введи /grow")
                return

            # Перевіряємо баланс
            currency = get_user_currency(user_id, chat_id)
            if currency['coins'] < active_tournament['entry_fee']:
                bot.reply_to(message, f"❌ Недостатньо монет! Потрібно {active_tournament['entry_fee']} монет")
                return

            # Знімаємо вхідний внесок
            if spend_coins(user_id, chat_id, active_tournament['entry_fee']) is None:  # одним запитом, без подвійного списання
                bot.reply_to(message, "❌ Недостатньо монет!")
                return

            # Приєднуємо до турніру
            if join_tournament(active_tournament['id'], user_id, chat_id, hryak['weight']):
                bot.reply_to(message, f"✅ Ти приєднався до турніру!\nХряк: {hryak['name']} ({hryak['weight']} кг)\nВнесок: {active_tournament['entry_fee']} монет")
            else:
                bot.reply_to(message, "❌ Помилка приєднання!")
        
        # Початок турніру
        elif action == 'start':
            active_tournament = get_active_tournament(chat_id)
            
            if not active_tournament:
                bot.reply_to(message, "❌ Немає активного турніру!")
                return
            
            # Перевіряємо чи адмін
            if not is_group_admin(chat_id, user_id):
                bot.reply_to(message, "❌ Тільки адміни можуть почати турнір!")
                return
            
            participants = get_tournament_participants(active_tournament['id'])
            
            if len(participants) < 2:
                bot.reply_to(message, "❌ Потрібно мінімум 2 учасники!")
                return
            
            # Починаємо турнір
            update_tournament_status(active_tournament['id'], 'in_progress')
            
            # Визначаємо переможця (найбільша вага)
            winner = max(participants, key=lambda x: x['hryak_weight'])
            
            # Розподіл призу
            prize_pool = active_tournament['prize_pool']
            winner_prize = int(prize_pool * 0.7)
            second_prize = int(prize_pool * 0.2) if len(participants) > 1 else 0
            
            # Нагороджуємо переможця
            add_coins(winner['user_id'], chat_id, winner_prize)
            add_xp(winner['user_id'], chat_id, 50)
            
            # Нагороджуємо другого (якщо є)
            if second_prize > 0 and len(participants) > 1:
                participants.remove(winner)
                second = max(participants, key=lambda x: x['hryak_weight'])
                add_coins(second['user_id'], chat_id, second_prize)
                add_xp(second['user_id'], chat_id, 25)
            
            # Завершуємо турнір
            update_tournament_status(active_tournament['id'], 'finished', winner['user_id'])
            
            winner_hryak = get_hryak(winner['user_id'], chat_id)
            
            text = f"""🏆 **ТУРНІР ЗАВЕРШЕНО!**

🥇 Переможець: <a href="tg://user?id={winner['user_id']}">{winner_hryak['name'] if winner_hryak else 'Unknown'}</a>
💰 Нагорода: +{winner_prize} монет, +50 XP

🥈 Друге місце: +{second_prize} монет, +25 XP

Всього учасників: {len(participants)}
Призовий фонд: {prize_pool} кг"""
            
            bot.reply_to(message, text, parse_mode="HTML")
        
        # Інформація про турнір
        elif action == 'info':
            active_tournament = get_active_tournament(chat_id)
            
            if not active_tournament:
                bot.reply_to(message, "❌ Немає активного турніру!")
                return
            
            participants = get_tournament_participants(active_tournament['id'])
            
            text = f"""🏆 **ІНФОРМАЦІЯ ПРО ТУРНІР**

Назва: {active_tournament['name']}
Вхідний внесок: {active_tournament['entry_fee']} кг
Призовий фонд: {active_tournament['prize_pool']} кг
Статус: {active_tournament['status']}
Учасників: {len(participants)}

**Учасники:**
"""
            for i, p in enumerate(participants, 1):
                hryak = get_hryak(p['user_id'], chat_id)
                name = hryak['name'] if hryak else "Невідомо"
                text += f"{i}. {name} - {p['hryak_weight']} кг\n"
            
            bot.reply_to(message, text, parse_mode="Markdown")
        
        else:
            bot.reply_to(message, "❌ Невідома дія! Використовуй /tournament для інфо.")
    
    except Exception as e:
        logger.error(f"❌ Помилка /tournament: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# ГІЛЬДІЇ ХРЯКІВ
# ============================================

GUILD_CREATE_COST = 100  # Вартість створення гільдії

@bot.message_handler(commands=['createguild'])
def create_guild_cmd(message):
    """Створити гільдію"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split(maxsplit=2)
        
        if len(parts) < 2:
            bot.reply_to(message, """🏰 **СТВОРЕННЯ ГІЛЬДІЇ**

Вартість: 100 монет
Використання: /createguild <назва> [опис]

Приклад: /createguild Сильні Хряки Найкраща гільдія""", parse_mode="Markdown")
            return
        
        guild_name = parts[1]
        description = parts[2] if len(parts) > 2 else ""
        
        # Перевіряємо довжину назви
        if len(guild_name) < 3 or len(guild_name) > 32:
            bot.reply_to(message, "❌ Назва має бути від 3 до 32 символів!")
            return
        
        # Перевіряємо чи вже в гільдії
        user_guild = get_user_guild(user_id, chat_id)
        if user_guild:
            bot.reply_to(message, f"❌ Ти вже в гільдії \"{user_guild['name']}\"!")
            return
        
        # Перевіряємо баланс
        currency = get_user_currency(user_id, chat_id)
        if currency['coins'] < GUILD_CREATE_COST:
            bot.reply_to(message, f"❌ Недостатньо монет! Потрібно {GUILD_CREATE_COST} монет")
            return
        
        # Перевіряємо чи існує гільдія з такою назвою
        existing_guild = get_guild_by_name(guild_name)
        if existing_guild:
            bot.reply_to(message, "❌ Гільдія з такою назвою вже існує!")
            return
        
        # Знімаємо кошти
        if spend_coins(user_id, chat_id, GUILD_CREATE_COST) is None:  # одним запитом, без подвійного списання
            bot.reply_to(message, "❌ Недостатньо монет!")
            return
        
        # Створюємо гільдію
        guild_id = create_guild(chat_id, guild_name, user_id, description)
        
        if guild_id:
            bot.reply_to(message, f"""🏰 **ГІЛЬДІЯ СТВОРЕНА!**

Назва: {guild_name}
Опис: {description or "Не вказано"}
Власник: <a href="tg://user?id={user_id}">{message.from_user.first_name}</a>

Використовуй /guild щоб побачити інформацію про гільдію!
Запроси друзів командою /guildjoin""", parse_mode="HTML")
        else:
            bot.reply_to(message, "❌ Помилка створення гільдії!")
    
    except Exception as e:
        logger.error(f"❌ Помилка /createguild: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild'])
def guild_cmd(message):
    """Інформація про гільдію"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        
        # Якщо є назва гільдії - показуємо інформацію про неї
        if len(parts) > 1:
            guild_name = parts[1]
            guild = get_guild_by_name(guild_name)
            
            if not guild:
                bot.reply_to(message, "❌ Гільдію не знайдено!")
                return
            
            members = get_guild_members(guild['id'])
            
            text = f"""🏰 **{guild['name']}**

📝 Опис: {guild['description'] or "Не вказано"}
👑 Власник: ID {guild['owner_user_id']}
📊 Рівень: {guild['level']}
⭐ XP: {guild['xp']}
💰 Скарбниця: {guild['coins']} монет
👥 Учасників: {guild['member_count']}

**Топ учасників:**
"""
            for i, member in enumerate(members[:5], 1):
                role_emoji = "👑" if member['role'] == 'owner' else "🔷" if member['role'] == 'officer' else "▫️"
                text += f"{i}. {role_emoji} ID {member['user_id']} - {member['contribution']} внеску\n"
            
            bot.reply_to(message, text, parse_mode="Markdown")
            return
        
        # Показуємо гільдію користувача
        user_guild = get_user_guild(user_id, chat_id)
        
        if not user_guild:
            bot.reply_to(message, """🏰 **ГІЛЬДІЇ**

Ти не в гільдії!

**Команди:**
/createguild <назва> [опис] - створити гільдію (100 монет)
/guildjoin <назва> - приєднатися до гільдії
/guildtop - рейтинг гільдій

**Переваги гільдій:**
- Спільна скарбниця
- Бонуси до XP (+10% за рівень гільдії)
- Гільдійні війни (в розробці)
- Рейтинг гільдій""", parse_mode="Markdown")
            return
        
        members = get_guild_members(user_guild['id'])
        user_rank = get_guild_rank(user_guild['id'], user_id)
        
        text = f"""🏰 **{user_guild['name']}**

📝 Опис: {user_guild['description'] or "Не вказано"}
👑 Власник: ID {user_guild['owner_user_id']}
📊 Рівень: {user_guild['level']}
⭐ XP: {user_guild['xp']}
💰 Скарбниця: {user_guild['coins']} монет
👥 Учасників: {user_guild['member_count']}

**Твоя роль:** {user_rank['role'].upper()}
**Твій внесок:** {user_rank['contribution']}

**Учасники:**
"""
        for i, member in enumerate(members, 1):
            role_emoji = "👑" if member['role'] == 'owner' else "⭐" if member['role'] == 'officer' else "▫️"
            text += f"{i}. {role_emoji} ID {member['user_id']} - {member['contribution']} внеску\n"
        
        bot.reply_to(message, text, parse_mode="Markdown")
    
    except Exception as e:
        logger.error(f"❌ Помилка /guild: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guildjoin'])
def guild_join_cmd(message):
    """Приєднатися до гільдії"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /guildjoin <назва гільдії>")
            return
        
        guild_name = parts[1]
        guild = get_guild_by_name(guild_name)
        
        if not guild:
            bot.reply_to(message, "❌ Гільдію не знайдено!")
            return
        
        # Перевіряємо чи вже в гільдії
        user_guild = get_user_guild(user_id, chat_id)
        if user_guild:
            bot.reply_to(message, f"❌ Ти вже в гільдії \"{user_guild['name']}\"!")
            return
        
        # Приєднуємося
        if join_guild(guild['id'], user_id, chat_id):
            bot.reply_to(message, f"""✅ Ти приєднався до гільдії "{guild['name']}"!

Використовуй /guild щоб побачити інформацію.""")
        else:
            bot.reply_to(message, "❌ Помилка вступу до гільдії!")
    
    except Exception as e:
        logger.error(f"❌ Помилка /guildjoin: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guildleave'])
def guild_leave_cmd(message):
    """Вийти з гільдії"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        user_guild = get_user_guild(user_id, chat_id)
        
        if not user_guild:
            bot.reply_to(message, "❌ Ти не в гільдії!")
            return
        
        # Перевіряємо чи не власник
        if user_guild['owner_user_id'] == user_id:
            bot.reply_to(message, """❌ Власник не може вийти з гільдії!

**Команди:**
/transferguild <user_id> - передати володіння
/deleteguild - видалити гільдію""")
            return
        
        # Виходимо
        if leave_guild(user_guild['id'], user_id):
            bot.reply_to(message, f"✅ Ти вийшов з гільдії \"{user_guild['name']}\"!")
        else:
            bot.reply_to(message, "❌ Помилка виходу з гільдії!")
    
    except Exception as e:
        logger.error(f"❌ Помилка /guildleave: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['promote'])
def promote_cmd(message):
    """Підвищити члена гільдії до офіцера"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()

        if len(parts) < 2:
            bot.reply_to(message, """🎖️ **ПІДВИЩЕННЯ**

Використання: /promote <user_id>

Приклад: /promote 123456789

**Обмеження:**
• Максимум 5 офіцерів в гільдії
• Тільки власник або офіцер може підвищувати
• Власник може знижувати: /demote <user_id>""")
            return

        target_user_id = int(parts[1])

        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ти не в гільдії!")
            return

        # Перевіряємо права
        members = get_guild_members(user_guild['id'])
        user_role = None
        for m in members:
            if m['user_id'] == user_id:
                user_role = m['role']
                break

        if not user_role or user_role not in ['owner', 'officer']:
            bot.reply_to(message, "❌ Тільки власник або офіцер може підвищувати!")
            return

        # Перевіряємо чи не власник
        if target_user_id == user_guild['owner_user_id']:
            bot.reply_to(message, "❌ Не можна підвищити власника!")
            return

        # Підвищуємо
        result = promote_guild_member(user_guild['id'], target_user_id, user_id)

        if result.get('success'):
            bot.reply_to(message, f"""🎉 **ПІДВИЩЕННЯ!**

Користувача ID {target_user_id} підвищено до офіцера!

👥 Офіцерів: {result.get('officer_count')}/5

**Команди:**
/demote <user_id> - знизити (тільки власник)""")
        else:
            error = result.get('error', 'Невідома помилка')
            bot.reply_to(message, f"❌ Помилка: {error}")

    except ValueError:
        bot.reply_to(message, "❌ Невірний формат ID!")
    except Exception as e:
        logger.error(f"❌ Помилка /promote: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['demote'])
def demote_cmd(message):
    """Знизити офіцера до члена"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()

        if len(parts) < 2:
            bot.reply_to(message, """👎 **ЗНИЖЕННЯ**

Використання: /demote <user_id>

Приклад: /demote 123456789

**Обмеження:**
• Тільки власник може знижувати
• Можна знизити тільки офіцера""")
            return

        target_user_id = int(parts[1])

        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ти не в гільдії!")
            return

        # Перевіряємо чи власник
        if user_guild['owner_user_id'] != user_id:
            bot.reply_to(message, "❌ Тільки власник може знижувати офіцерів!")
            return

        # Знижуємо
        result = demote_guild_member(user_guild['id'], target_user_id, user_id)

        if result.get('success'):
            bot.reply_to(message, f"""✅ **ЗНИЖЕННЯ!**

Користувача ID {target_user_id} знижено до члена гільдії.""")
        else:
            error = result.get('error', 'Невідома помилка')
            bot.reply_to(message, f"❌ Помилка: {error}")

    except ValueError:
        bot.reply_to(message, "❌ Невірний формат ID!")
    except Exception as e:
        logger.error(f"❌ Помилка /demote: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guildtop'])
def guild_top_cmd(message):
    """Рейтинг гільдій"""
    chat_id = message.chat.id
    
    try:
        guilds = get_all_guilds(chat_id)
        
        if not guilds:
            bot.reply_to(message, "🏰 **ГІЛЬДІЇ**\n\nВ чаті ще немає гільдій!\n\nСтвори свою: /createguild <назва>")
            return
        
        text = "🏆 **ТОП ГІЛЬДІЙ**\n\n"
        
        for i, guild in enumerate(guilds[:10], 1):
            medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
            text += f"{medal} **{guild['name']}** - {guild['level']} рівень, {guild['xp']} XP, {guild['member_count']} учасників\n"
        
        bot.reply_to(message, text, parse_mode="Markdown")
    
    except Exception as e:
        logger.error(f"❌ Помилка /guildtop: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['transferguild'])
def transfer_guild_cmd(message):
    """Передати володіння гільдією"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /transferguild <user_id>")
            return
        
        user_guild = get_user_guild(user_id, chat_id)
        
        if not user_guild:
            bot.reply_to(message, "❌ Ти не в гільдії!")
            return
        
        if user_guild['owner_user_id'] != user_id:
            bot.reply_to(message, "❌ Тільки власник може передати володіння!")
            return
        
        new_owner_id = int(parts[1])
        
        # Перевіряємо чи є новий власник в гільдії
        members = get_guild_members(user_guild['id'])
        member_ids = [m['user_id'] for m in members]
        
        if new_owner_id not in member_ids:
            bot.reply_to(message, "❌ Цей користувач не в гільдії!")
            return
        
        if new_owner_id == user_id:
            bot.reply_to(message, "❌ Ти вже власник!")
            return
        
        # Передаємо володіння
        if transfer_guild_owner(user_guild['id'], new_owner_id):
            bot.reply_to(message, f"✅ Ти передав володіння гільдією \"{user_guild['name']}\" користувачу ID {new_owner_id}!")
        else:
            bot.reply_to(message, "❌ Помилка передачі володіння!")
    
    except Exception as e:
        logger.error(f"❌ Помилка /transferguild: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['deleteguild'])
def delete_guild_cmd(message):
    """Видалити гільдію"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        user_guild = get_user_guild(user_id, chat_id)
        
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return
        
        if user_guild['owner_user_id'] != user_id:
            bot.reply_to(message, "❌ Тільки власник може видалити гільдію!")
            return
        
        # Видаляємо гільдію
        if delete_guild(user_guild['id']):
            bot.reply_to(message, f"✅ Гільдія \"{user_guild['name']}\" видалена!")
        else:
            bot.reply_to(message, "❌ Помилка видалення гільдії!")
    
    except Exception as e:
        logger.error(f"❌ Помилка /deleteguild: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['contribute'])
def contribute_cmd(message):
    """Внести внесок до гільдії"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /contribute <сума>")
            return
        
        user_guild = get_user_guild(user_id, chat_id)
        
        if not user_guild:
            bot.reply_to(message, "❌ Ти не в гільдії!")
            return
        
        amount = int(parts[1])
        
        if amount <= 0:
            bot.reply_to(message, "❌ Сума має бути додатною!")
            return
        
        # Перевіряємо баланс
        currency = get_user_currency(user_id, chat_id)
        if currency['coins'] < amount:
            bot.reply_to(message, "❌ Недостатньо монет!")
            return
        
        # Знімаємо кошти і додаємо до гільдії
        if spend_coins(user_id, chat_id, amount) is None:  # одним запитом, без подвійного списання
            bot.reply_to(message, "❌ Недостатньо монет!")
            return
        
        # Додаємо до скарбниці гільдії (тут поки просто оновлюємо XP)
        update_guild_xp(user_guild['id'], amount)
        add_guild_contribution(user_guild['id'], user_id, amount)
        
        bot.reply_to(message, f"""✅ Внесок: {amount} монет
Твій загальний внесок: {get_guild_rank(user_guild['id'], user_id)['contribution']}
XP гільдії: +{amount}""")
    
    except ValueError:
        bot.reply_to(message, "❌ Невірна сума!")
    except Exception as e:
        logger.error(f"❌ Помилка /contribute: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# ГІЛЬДІЙНІ ВІЙНИ - КОМАНДИ
# ============================================

def send_territory_map(message, territories):
    """🖼 Карта територій картинкою для /guild_territories. True, якщо відправлено."""
    try:
        wars = []
        for w in get_active_wars() or []:
            if w.get('territory_id'):
                wars.append((w['territory_id'], int(w.get('attacker_score') or 0), int(w.get('defender_score') or 0)))
        points, hidden = visuals.map_layout(territories, wars)
        data = dict(points=points, wars=wars, hidden=hidden)
        caption = ("🗺️ Карта територій\n\n"
                   "/guild_capture <назва> - захопити територію\n"
                   "/guild_income - зібрати дохід\n"
                   "/guild_war_status - війни гільдії")
        return visuals.send_card(bot, message, 'map', data, caption) is not None
    except Exception as e:
        logger.error(f"❌ Карта територій не вдалася: {e}", exc_info=True)
        return False


@bot.message_handler(commands=['guild_territories'])
def guild_territories_cmd(message):
    """Показати всі території"""
    try:
        territories = get_all_territories()

        # 🖼 Карта картинкою; якщо не вийде, нижче — текст як раніше
        if send_territory_map(message, territories):
            return

        if not territories:
            bot.reply_to(message, "🗺️ **КАРТА ТЕРИТОРІЙ**\n\nНемає захоплених територій!\n\nЗахопи першу територію: /guild_capture <назва>")
            return
        
        text = "🗺️ **КАРТА ТЕРИТОРІЙ**\n\n"
        
        territory_emojis = {'mine': '🏭', 'forest': '🌲', 'castle': '🏰', 'temple': '⛩️', 'market': '🏪', 'fortress': '🏯'}
        
        for t in territories:
            owner = t['guild_name'] if t['guild_name'] else "🔳 Вільна"
            emoji = territory_emojis.get(t.get('bonus_type', ''), '📍')
            
            text += f"{emoji} **{t['name']}** ({owner})\n"
            text += f"   Бонус: +{t['bonus_value']} {t['bonus_type']}\n"
            text += f"   Дохід: {t['income_per_hour']}/год\n\n"
        
        text += "\n**Команди:**\n"
        text += "/guild_capture <назва> - захопити територію\n"
        text += "/guild_income - зібрати дохід"
        
        bot.reply_to(message, text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"❌ Помилка /guild_territories: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_capture'])
def guild_capture_cmd(message):
    """Захопити територію"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /guild_capture <назва території>")
            return
        
        # Перевірка гільдії
        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return
        
        # Перевірка рівня гільдії (потрібно 5 рівень)
        if user_guild.get('level', 1) < 5:
            bot.reply_to(message, "❌ Гільдія має бути 5+ рівня для захоплення територій!")
            return

        # Перевірка кількості членів гільдії (потрібно мінімум 5)
        members = get_guild_members(user_guild['id'])
        if len(members) < 5:
            bot.reply_to(message, f"❌ Для захоплення територій потрібно мінімум 5 членів гільдії! Зараз: {len(members)}")
            return
        
        # Знаходимо територію
        territories = get_all_territories()
        territory = None
        for t in territories:
            if t['name'].lower() == parts[1].lower():
                territory = t
                break
        
        if not territory:
            # Створюємо нову територію
            territory_name = parts[1]
            territory_type = 'mine'  # За замовчуванням
            
            # Визначаємо тип за назвою
            if 'ліс' in territory_name.lower() or 'forest' in territory_name.lower():
                territory_type = 'forest'
            elif 'замок' in territory_name.lower() or 'castle' in territory_name.lower():
                territory_type = 'castle'
            elif 'ринок' in territory_name.lower() or 'market' in territory_name.lower():
                territory_type = 'market'
            elif 'фортец' in territory_name.lower() or 'fortress' in territory_name.lower():
                territory_type = 'fortress'
            elif 'храм' in territory_name.lower() or 'temple' in territory_name.lower():
                territory_type = 'temple'
            
            territory_id = create_territory(territory_name, territory_type)
            if territory_id:
                territory = get_territory(territory_id)
        
        if not territory:
            bot.reply_to(message, "❌ Помилка створення території!")
            return
        
        # Захоплення
        if capture_territory(territory['id'], user_guild['id']):
            bot.reply_to(message, f"✅ {territory['name']} захоплено гільдією {user_guild['name']}!")
        else:
            bot.reply_to(message, "❌ Помилка захоплення!")
            
    except Exception as e:
        logger.error(f"❌ Помилка /guild_capture: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_income'])
def guild_income_cmd(message):
    """Зібрати дохід з територій"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return

        income = collect_territory_income(user_guild['id'])

        # Додаємо до скарбниці гільдії
        from db import get_connection
        conn = get_connection()
        if conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE guilds SET coins = coins + %s WHERE id = %s
            ''', (income['coins'], user_guild['id']))
            conn.commit()
            cursor.close()
            conn.close()

        text = f"💰 **ДОХІД ЗБРАНО!**\n\n"
        text += f"🪙 Монети: +{income['coins']} (в скарбницю гільдії)\n"
        text += f"⭐ XP: +{income['xp']} (власнику)\n"

        if income['coins'] > 0 or income['xp'] > 0:
            # XP йде власнику хто зібрав
            from db import update_user_currency
            current_currency = get_user_currency(user_id, chat_id)
            new_xp = current_currency.get('xp', 0) + income['xp']
            update_user_currency(user_id, chat_id, xp=new_xp)

            text += f"\n💰 Скарбниця гільдії: +{income['coins']}\n⭐ Твій XP: +{income['xp']}"

        bot.reply_to(message, text, parse_mode="Markdown")

    except Exception as e:
        logger.error(f"❌ Помилка /guild_income: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_withdraw_coins'])
def guild_withdraw_coins_cmd(message):
    """Вивести монети зі скарбниці гільдії"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /guild_withdraw_coins <сума>")
            return

        amount = int(parts[1])
        if amount <= 0:
            bot.reply_to(message, "❌ Сума має бути додатною!")
            return

        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return

        # Перевірка прав (тільки owner/officer)
        from db import get_guild_members
        members = get_guild_members(user_guild['id'])
        user_role = None
        for m in members:
            if m['user_id'] == user_id:
                user_role = m['role']
                break

        if user_role not in ['owner', 'officer']:
            bot.reply_to(message, "❌ Тільки owner або officer можуть виводити монети!")
            return

        # Перевірка скарбниці
        from db import get_connection
        conn = get_connection()
        if not conn:
            bot.reply_to(message, "❌ Помилка БД!")
            return

        cursor = conn.cursor()
        cursor.execute('SELECT coins FROM guilds WHERE id = %s', (user_guild['id'],))
        row = cursor.fetchone()
        guild_coins = int(row[0]) if row else 0

        if guild_coins < amount:
            bot.reply_to(message, f"❌ Недостатньо монет в скарбниці! Є: {guild_coins}")
            cursor.close()
            conn.close()
            return

        # Виводимо монети одним запитом: лише якщо в скарбниці досі вистачає
        cursor.execute('''
            UPDATE guilds SET coins = coins - %s WHERE id = %s AND coins >= %s RETURNING coins
        ''', (amount, user_guild['id'], amount))
        left = cursor.fetchone()
        conn.commit()
        cursor.close()
        conn.close()
        if not left:
            bot.reply_to(message, "❌ Недостатньо монет в скарбниці!")
            return
        guild_coins = int(left[0]) + amount

        # Додаємо гравцю
        add_coins(user_id, chat_id, amount, apply_skin_bonus=False)

        bot.reply_to(message, f"""✅ **ВИВЕДЕНО МОНЕТИ!**

💰 Виведено: {amount} монет
💵 Скарбниця гільдії: {guild_coins - amount} монет
💰 Твій баланс: +{amount} монет""")

    except ValueError:
        bot.reply_to(message, "❌ Невірна сума!")
    except Exception as e:
        logger.error(f"❌ Помилка /guild_withdraw_coins: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_chest'])
def guild_chest_cmd(message):
    """Показати вміст гільдійної скриньки"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return
        
        items = get_guild_chest(user_guild['id'])
        
        if not items:
            bot.reply_to(message, "📦 **СКРИНЬКА ГІЛЬДІЇ**\n\nСкринька пуста!\n\nВнеси предмети: /guild_donate")
            return
        
        text = f"📦 **СКРИНЬКА ГІЛЬДІЇ** {user_guild['name']}\n\n"
        
        for item in items[:20]:
            text += f"• {item['item_name']} x{item['quantity']}\n"
            text += f"  Вніс: {item['donor_name'] or 'Невідомо'}\n\n"
        
        if len(items) > 20:
            text += f"... і ще {len(items) - 20} предметів\n"
        
        text += "\n**Команди:**\n"
        text += "/guild_donate <предмет> <кількість> - внести\n"
        text += "/guild_withdraw <ID> <кількість> - вивести"
        
        bot.reply_to(message, text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"❌ Помилка /guild_chest: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_items'])
def guild_items_cmd(message):
    """Показати предмети гільдії"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        # Оновлюємо username користувача
        username = message.from_user.username or message.from_user.first_name or str(user_id)
        from db import update_user_username
        update_user_username(user_id, username)

        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return

        # Отримуємо предмети з нової таблиці guild_items
        from db import get_connection
        conn = get_connection()
        if not conn:
            bot.reply_to(message, "❌ Помилка БД!")
            return

        cursor = conn.cursor()
        # Тепер JOIN працює оскільки додано колонку username в user_languages
        cursor.execute('''
            SELECT gi.id, gi.guild_id, gi.item_type, gi.item_name, gi.rarity,
                   gi.bonus_type, gi.bonus_value, gi.quantity,
                   gi.donated_by_user_id, gi.donated_at,
                   u.username as donor_name
            FROM guild_items gi
            LEFT JOIN user_languages u ON gi.donated_by_user_id = u.user_id
            WHERE gi.guild_id = %s
            ORDER BY
                CASE gi.rarity
                    WHEN 'mythic' THEN 1
                    WHEN 'legendary' THEN 2
                    WHEN 'epic' THEN 3
                    WHEN 'rare' THEN 4
                    ELSE 5
                END,
                gi.bonus_value DESC
        ''', (user_guild['id'],))
        rows = cursor.fetchall()
        cursor.close()
        conn.close()

        if not rows:
            bot.reply_to(message, "🎒 ПРЕДМЕТИ ГІЛЬДІЇ\n\nНемає предметів!\n\nВнеси предмети: /guild_donate_item")
            return

        text = f"🎒 ПРЕДМЕТИ ГІЛЬДІЇ {user_guild['name']}\n\n"

        rarity_emojis = {'mythic': '🔴', 'legendary': '🟡', 'epic': '🟣', 'rare': '🔵', 'common': '⚪'}
        type_names = {'weapon': 'Зброя', 'armor': 'Броня', 'accessory': 'Аксесуар', 'consumable': 'Споживне', 'special': 'Особливе'}

        for i, row in enumerate(rows[:20], 1):
            item_id = int(row[0])
            item_name = row[3]
            rarity = row[4]
            bonus_type = row[5]
            bonus_value = int(row[6]) if row[6] else 0
            quantity = int(row[7]) if row[7] else 0
            donor_id = row[8]
            donor_name = row[10] or f"ID {donor_id}"

            emoji = rarity_emojis.get(rarity, '⚪')
            type_name = type_names.get(row[2], row[2])
            bonus_text = f"+{bonus_value} {bonus_type}" if bonus_type else ""

            text += f"{i}. {emoji} **{item_name}** ({type_name}) x{quantity}\n"
            text += f"   ID: `{item_id}` | Вніс: {donor_name}\n"
            if bonus_text:
                text += f"   {bonus_text}\n"
            text += "\n"

        if len(rows) > 20:
            text += f"... і ще {len(rows) - 20} предметів\n"

        text += "\nКоманди:\n"
        text += "/guild_claim_item <ID> <кількість> - вивести в інвентар\n"
        text += "/guild_donate_item <предмет> <кількість> - внести"

        bot.reply_to(message, text)

    except Exception as e:
        logger.error(f"❌ Помилка /guild_items: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_claim_item'])
def guild_claim_item_cmd(message):
    """Вивести предмет з гільдійної скриньки в особистий інвентар"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /guild_claim_item <ID предмета> [кількість]")
            return
        
        item_id = int(parts[1])
        quantity = int(parts[2]) if len(parts) > 2 else 1
        
        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return
        
        # Виводимо предмет
        result = withdraw_guild_item_to_user(user_guild['id'], user_id, chat_id, item_id, quantity)
        
        if result.get('success'):
            item = result.get('item', {})
            rarity_emoji = ITEM_RARITIES.get(item.get('rarity'), {}).get('color', '⚪')
            
            text = f"✅ **ПРЕДМЕТ ОТРИМАНО!**\n\n"
            text += f"{rarity_emoji} {item.get('name')}\n"
            text += f"Тип: {item.get('type')}\n"
            text += f"Рідкість: {item.get('rarity')}\n"
            if item.get('bonus_type'):
                text += f"Бонус: +{item.get('bonus_value')} {item.get('bonus_type')}\n"
            text += f"Кількість: x{quantity}\n\n"
            text += f"Предмет додано до твого інвентарю!\n"
            text += f"Використай /inventory для перегляду"
            
            bot.reply_to(message, text, parse_mode="Markdown")
        else:
            bot.reply_to(message, f"❌ Помилка: {result.get('error', 'Невідома помилка')}")
            
    except ValueError:
        bot.reply_to(message, "❌ Невірний ID або кількість!")
    except Exception as e:
        logger.error(f"❌ Помилка /guild_claim_item: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['use_item'])
def use_item_cmd(message):
    """Використати предмет для бафу"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /use_item <ID предмета>")
            return

        item_id = parts[1]

        # ⚡ /use_item energy 10 — те саме, що /use energy 10
        if item_id.lower() == ENERGY_ITEM:
            qty = parse_qty_arg(message.text) or 1
            if isinstance(qty, int) and (qty < 1 or qty > FEED_BULK_MAX):
                bot.reply_to(message, f"❌ Кількість має бути від 1 до {FEED_BULK_MAX}.")
                return
            text, kb, _ok = run_energy(message, user_id, chat_id, qty, mode='energy')
            bot.reply_to(message, text, parse_mode="Markdown", reply_markup=kb)
            return

        # Спочатку пробуємо знайти предмет в shop інвентарі (user_inventory)
        inventory = get_user_inventory(user_id, chat_id)
        inv_item = None
        for inv in inventory:
            if inv['item_id'] == item_id and inv['quantity'] > 0:
                inv_item = inv
                break

        if inv_item:
            # Це shop предмет — обробляємо вручну
            item = get_item(item_id)
            if not item:
                bot.reply_to(message, "❌ Предмет не знайдено!")
                return

            # Видаляємо з інвентарю
            remove_from_inventory(user_id, chat_id, item_id, 1)

            # Обробка ефекту предмета
            if item_id == 'energy':
                # Знімаємо кулдаун з годування
                hryak = get_hryak(user_id, chat_id)
                if hryak:
                    hryak['last_feed'] = 0
                    save_hryak_to_db(f"{chat_id}_{user_id}", hryak)
                    text = f"⚡ **{item['name']} використано!**\n\nТепер можна годувати хряка!"
                else:
                    text = "❌ У тебе немає хряка!"
            elif item_id == 'spermobak':
                # Знімаємо кулдаун з трахену
                from db import get_connection
                import time as time_module
                conn = get_connection()
                if conn:
                    cursor = conn.cursor()
                    old_time = int(time_module.time()) - 86400
                    cursor.execute('''
                        UPDATE trachenzebiten
                        SET created_at = %s
                        WHERE user_id = %s AND chat_id = %s
                        AND id = (
                            SELECT id FROM trachenzebiten
                            WHERE user_id = %s AND chat_id = %s
                            ORDER BY id DESC LIMIT 1
                        )
                    ''', (old_time, user_id, chat_id, user_id, chat_id))
                    affected = cursor.rowcount
                    conn.commit()
                    cursor.close()
                    conn.close()
                    if affected > 0:
                        text = f"🧪 **{item['name']} використано!**\n\nТепер можна використовувати /trachen та /breed!"
                    else:
                        text = f"🧪 **{item['name']} використано!**\n\nУ вас немає активного кулдауну."
                else:
                    text = "❌ Помилка БД!"
            elif item_id == 'pastors_milk':
                # Знімаємо кулдаун з тренування дітей
                from db import get_connection
                import time as time_module
                conn = get_connection()
                if conn:
                    cursor = conn.cursor()
                    old_time = int(time_module.time()) - 86400
                    cursor.execute('''
                        UPDATE hryak_genes
                        SET last_train = %s
                        WHERE user_id = %s
                    ''', (old_time, user_id))
                    affected = cursor.rowcount
                    conn.commit()
                    cursor.close()
                    conn.close()
                    if affected > 0:
                        text = f"🥛 **{item['name']} використано!**\n\nТепер можна тренувати дітей!"
                    else:
                        text = f"🥛 **{item['name']} використано!**\n\nУ вас немає активного кулдауну."
                else:
                    text = "❌ Помилка БД!"
            else:
                # Стандартний баф
                text = f"✅ **{item['name']} використано!**\n\n"
                text += f"✨ Ефект: {item['description']}"

            bot.reply_to(message, text, parse_mode="Markdown")

        else:
            # Пробуємо як user_items (loot/traded items)
            try:
                numeric_item_id = int(item_id)
            except ValueError:
                bot.reply_to(message, f"❌ Предмет '{item_id}' не знайдено в інвентарі!")
                return

            result = use_item(user_id, chat_id, numeric_item_id)

            if result.get('success'):
                bonus_type = result.get('bonus_type', '')
                item_name = result.get('item_name', '')

                if bonus_type == 'remove_cooldown':
                    hryak = get_hryak(user_id, chat_id)
                    if hryak:
                        hryak['last_feed'] = 0
                        save_hryak_to_db(f"{chat_id}_{user_id}", hryak)
                        text = f"⚡ **{item_name} використано!**\n\nТепер можна годувати хряка!"
                    else:
                        text = "❌ У тебе немає хряка!"
                elif bonus_type == 'remove_trachen_cooldown':
                    from db import get_connection
                    import time as time_module
                    conn = get_connection()
                    if conn:
                        cursor = conn.cursor()
                        old_time = int(time_module.time()) - 86400
                        cursor.execute('''
                            UPDATE trachenzebiten
                            SET created_at = %s
                            WHERE user_id = %s AND chat_id = %s
                            AND id = (
                                SELECT id FROM trachenzebiten
                                WHERE user_id = %s AND chat_id = %s
                                ORDER BY id DESC LIMIT 1
                            )
                        ''', (old_time, user_id, chat_id, user_id, chat_id))
                        affected = cursor.rowcount
                        conn.commit()
                        cursor.close()
                        conn.close()
                        if affected > 0:
                            text = f"🧪 **{item_name} використано!**\n\nТепер можна /trachen та /breed!"
                        else:
                            text = f"🧪 **{item_name} використано!**\n\nНемає активного кулдауну."
                    else:
                        text = "❌ Помилка БД!"
                elif bonus_type == 'remove_child_train_cooldown':
                    from db import get_connection
                    import time as time_module
                    conn = get_connection()
                    if conn:
                        cursor = conn.cursor()
                        old_time = int(time_module.time()) - 86400
                        cursor.execute('''
                            UPDATE hryak_genes
                            SET last_train = %s
                            WHERE user_id = %s
                        ''', (old_time, user_id))
                        affected = cursor.rowcount
                        conn.commit()
                        cursor.close()
                        conn.close()
                        if affected > 0:
                            text = f"🥛 **{item_name} використано!**\n\nТепер можна тренувати дітей!"
                        else:
                            text = f"🥛 **{item_name} використано!**\n\nНемає активного кулдауну."
                    else:
                        text = "❌ Помилка БД!"
                else:
                    duration_hours = result.get('duration', 3600) / 3600
                    text = f"✅ **ПРЕДМЕТ ВИКОРИСТАНО!**\n\n"
                    text += f"🎒 {item_name}\n"
                    text += f"✨ Ефект: {result.get('effect')}\n"
                    text += f"⏰ Тривалість: {duration_hours:.1f} год"

                bot.reply_to(message, text, parse_mode="Markdown")
            else:
                bot.reply_to(message, f"❌ Помилка: {result.get('error', 'Предмет не знайдено')}")

    except Exception as e:
        logger.error(f"❌ Помилка /use_item: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_donate'])
def guild_donate_cmd(message):
    """Внести предмет до скриньки"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /guild_donate <предмет> <кількість>")
            return

        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return

        item_name = parts[1]
        quantity = int(parts[2])

        if quantity <= 0:
            bot.reply_to(message, "❌ Кількість має бути додатною!")
            return

        username = message.from_user.username or message.from_user.first_name or str(user_id)
        if donate_to_chest(user_guild['id'], user_id, 'item', item_name, quantity, username):
            # Перевіряємо вартість предмета для бонусу
            item = get_item(item_name)
            item_value = item['price'] if item else 0
            total_value = item_value * quantity

            # Бонус тільки якщо предмет коштує 30+ монет
            if total_value >= 30:
                members = get_guild_members(user_guild['id'])
                bonus_members = 0
                for m in members:
                    if m['user_id'] != user_id:
                        add_coins(m['user_id'], chat_id, 5)
                        add_xp(m['user_id'], chat_id, 2)
                        bonus_members += 1

                text = f"✅ Внесено {item_name} x{quantity} до скриньки!"
                if bonus_members > 0:
                    text += f"\n\n🎁 Бонус гільдії: +5 монет, +2 XP для {bonus_members} учасників!\n(Вартість внеску: {total_value} монет)"
                bot.reply_to(message, text)
            else:
                bot.reply_to(message, f"✅ Внесено {item_name} x{quantity} до скриньки!\n\n💡 _Бонус гільдії дається при внеску предметів від 30 монет._")
        else:
            bot.reply_to(message, "❌ Помилка внеску!")

    except ValueError:
        bot.reply_to(message, "❌ Невірна кількість!")
    except Exception as e:
        logger.error(f"❌ Помилка /guild_donate: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_donatecoins'])
def guild_donate_coins_cmd(message):
    """Внести монети до гільдійної скриньки"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /guild_donatecoins <кількість>")
            return

        coins = int(parts[1])

        if coins <= 0:
            bot.reply_to(message, "❌ Кількість має бути додатною!")
            return

        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return

        # Перевіряємо баланс
        currency = get_user_currency(user_id, chat_id)
        if currency['coins'] < coins:
            bot.reply_to(message, f"❌ Недостатньо монет! У вас: {currency['coins']}")
            return

        # Списуємо монети
        if spend_coins(user_id, chat_id, coins) is None:  # одним запитом, без подвійного списання
            bot.reply_to(message, "❌ Недостатньо монет!")
            return

        username = message.from_user.username or message.from_user.first_name or str(user_id)
        if donate_coins_to_chest(user_guild['id'], user_id, coins, username):
            # Бонус тільки якщо внесок 50+ монет
            if coins >= 50:
                members = get_guild_members(user_guild['id'])
                bonus_members = 0
                for m in members:
                    if m['user_id'] != user_id:
                        add_coins(m['user_id'], chat_id, 5)
                        add_xp(m['user_id'], chat_id, 2)
                        bonus_members += 1

                text = f"✅ Внесено {coins} монет до скриньки!"
                if bonus_members > 0:
                    text += f"\n\n🎁 Бонус гільдії: +5 монет, +2 XP для {bonus_members} учасників!"
                bot.reply_to(message, text)
            else:
                bot.reply_to(message, f"✅ Внесено {coins} монет до скриньки!\n\n💡 _Бонус гільдії дається при внеску від 50 монет._")
        else:
            bot.reply_to(message, "❌ Помилка внеску!")

    except ValueError:
        bot.reply_to(message, "❌ Невірна кількість!")
    except Exception as e:
        logger.error(f"❌ Помилка /guild_donatecoins: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_withdraw'])
def guild_withdraw_cmd(message):
    """Вивести предмет з гільдійної скриньки"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /guild_withdraw <ID предмета> <кількість>")
            return
        
        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return
        
        # Перевірка прав
        members = get_guild_members(user_guild['id'])
        is_leader = False
        for m in members:
            if m['user_id'] == user_id and m['role'] in ['owner', 'officer']:
                is_leader = True
                break
        
        if not is_leader:
            bot.reply_to(message, "❌ Тільки лідер або офіцер може виводити предмети!")
            return
        
        item_id = int(parts[1])
        quantity = int(parts[2])
        
        if withdraw_from_chest(user_guild['id'], item_id, quantity):
            bot.reply_to(message, f"✅ Виведено {quantity} предметів зі скриньки!")
        else:
            bot.reply_to(message, "❌ Помилка виводу або недостатньо предметів!")
            
    except ValueError:
        bot.reply_to(message, "❌ Невірний ID або кількість!")
    except Exception as e:
        logger.error(f"❌ Помилка /guild_withdraw: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# ГІЛЬДІЙНІ ВІЙНИ - КОМАНДИ ВІЙН
# ============================================

@bot.message_handler(commands=['guild_war_declare'])
def guild_war_declare_cmd(message):
    """Оголосити війну"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /guild_war_declare <гільдія>")
            return
        
        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return
        
        # Перевірка що це лідер або офіцер
        members = get_guild_members(user_guild['id'])
        is_leader = False
        for m in members:
            if m['user_id'] == user_id and m['role'] in ['owner', 'officer']:
                is_leader = True
                break
        
        if not is_leader:
            bot.reply_to(message, "❌ Тільки лідер або офіцер може оголосити війну!")
            return
        
        # Знаходимо гільдію суперника
        enemy_guild = get_guild_by_name(parts[1])
        if not enemy_guild:
            bot.reply_to(message, "❌ Гільдію не знайдено!")
            return
        
        if enemy_guild['id'] == user_guild['id']:
            bot.reply_to(message, "❌ Не можна оголосити війну собі!")
            return
        
        # Перевірка на вже активну війну
        active_wars = get_active_wars(user_guild['id'])
        if len(active_wars) >= 3:
            bot.reply_to(message, "❌ Максимум 3 активні війни!")
            return
        
        # Оголошуємо війну
        war_id = declare_war(user_guild['id'], enemy_guild['id'])
        
        if war_id:
            text = f"⚔️ **ВІЙНА ОГОЛОШЕНА!**\n\n"
            text += f"🔴 {user_guild['name']} проти 🔵 {enemy_guild['name']}\n\n"
            text += f"ID війни: {war_id}\n"
            text += f"Тривалість: 7 днів\n\n"
            text += "Використовуйте /guild_war_join для приєднання!\n"
            text += "/guild_war_battle для битви!"
            
            bot.reply_to(message, text, parse_mode="Markdown")
        else:
            bot.reply_to(message, "❌ Помилка оголошення війни!")
            
    except Exception as e:
        logger.error(f"❌ Помилка /guild_war_declare: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_war_join'])
def guild_war_join_cmd(message):
    """Приєднатися до війни"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return
        
        wars = get_active_wars(user_guild['id'])
        
        if not wars:
            bot.reply_to(message, "⚔️ Немає активних воєн!")
            return
        
        text = "⚔️ **АКТИВНІ ВІЙНИ**\n\n"
        
        for war in wars:
            text += f"ID: {war['id']}\n"
            text += f"{war['attacker_name']} 🔴 vs 🔵 {war['defender_name']}\n"
            text += f"Рахунок: {war['attacker_score']} - {war['defender_score']}\n\n"
        
        # Автоматично приєднуємо до всіх воєн
        joined_count = 0
        for war in wars:
            if join_war(war['id'], user_id, user_guild['id']):
                joined_count += 1
        
        text += f"\n✅ Ви приєдналися до {joined_count} воєн!"
        
        bot.reply_to(message, text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"❌ Помилка /guild_war_join: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_war_battle'])
def guild_war_battle_cmd(message):
    """Битися у війні"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return
        
        wars = get_active_wars(user_guild['id'])
        
        if not wars:
            bot.reply_to(message, "⚔️ Немає активних воєн!")
            return
        
        # Отримуємо хряка для розрахунку внеску
        hryak = get_hryak(user_id, chat_id)
        
        if not hryak:
            bot.reply_to(message, "❌ У тебе немає хряка!")
            return
        
        # Битва в кожній війні: раз на 24 год, лише для тих, хто приєднався (/guild_war_join)
        total_contribution = 0
        cooldown_left = 0
        not_joined = 0

        for war in wars:
            # Розрахунок внеску (вага хряка * 2)
            contribution = hryak['weight'] * 2
            status, left = war_battle(war['id'], user_id, user_guild['id'], contribution)
            if status == 'ok':
                total_contribution += contribution
            elif status == 'cooldown':
                cooldown_left = max(cooldown_left, left)
            elif status == 'not_joined':
                not_joined += 1

        if total_contribution == 0:
            if cooldown_left > 0:
                hours, minutes = cooldown_left // 3600, (cooldown_left % 3600) // 60
                bot.reply_to(message, f"⏳ Ти вже бився сьогодні. Наступна битва через {hours} год {minutes} хв.")
            elif not_joined:
                bot.reply_to(message, "❌ Спершу приєднайся до війни: /guild_war_join")
            else:
                bot.reply_to(message, "❌ Не вдалося провести битву, спробуй пізніше.")
            return

        text = f"⚔️ **БИТВА ВІДБУЛАСЯ!**\n\n"
        text += f"Ваш внесок: {total_contribution} очок\n"
        add_coins(user_id, chat_id, 50)
        add_xp(user_id, chat_id, 25)
        text += "💰 +50 монет\n"
        text += "⭐ +25 XP\n"
        text += "\nНаступна битва: через 24 години"
        
        bot.reply_to(message, text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"❌ Помилка /guild_war_battle: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_war_status'])
def guild_war_status_cmd(message):
    """Показати статус воєн"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return
        
        wars = get_active_wars(user_guild['id'])
        
        if not wars:
            bot.reply_to(message, "⚔️ Немає активних воєн!")
            return
        
        text = "⚔️ **ВІЙНИ ГІЛЬДІЇ**\n\n"
        
        for war in wars:
            text += f"ID: {war['id']}\n"
            text += f"{war['attacker_name']} 🔴 vs 🔵 {war['defender_name']}\n"
            text += f"Рахунок: {war['attacker_score']} - {war['defender_score']}\n"
            
            # Рахуємо днів до кінця
            days_left = 7 - int((time.time() - war['started_at']) / 86400)
            text += f"Залишилось днів: {max(0, days_left)}\n\n"
        
        text += "\n**Команди:**\n"
        text += "/guild_war_battle - битися (щодня)\n"
        text += "/guild_war_join - приєднатися"
        
        bot.reply_to(message, text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"❌ Помилка /guild_war_status: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# ГІЛЬДІЙНІ БОСИ - КОМАНДИ
# ============================================

@bot.message_handler(commands=['guild_boss_spawn'])
def guild_boss_spawn_cmd(message):
    """Спавнити боса гільдії"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /guild_boss_spawn <ім'я> <рівень>")
            return
        
        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return
        
        # Перевірка прав
        members = get_guild_members(user_guild['id'])
        is_leader = False
        for m in members:
            if m['user_id'] == user_id and m['role'] in ['owner', 'officer']:
                is_leader = True
                break
        
        if not is_leader:
            bot.reply_to(message, "❌ Тільки лідер або офіцер може спавнити боса!")
            return
        
        boss_name = parts[1]
        boss_level = int(parts[2])
        
        if boss_level < 1 or boss_level > 100:
            bot.reply_to(message, "❌ Рівень має бути від 1 до 100!")
            return
        
        # Розрахунок статів
        health = boss_level * 1000
        damage = boss_level * 50
        reward_coins = boss_level * 500
        reward_xp = boss_level * 250
        
        # Перевірка вартості (1000 монет за спавн)
        currency = get_user_currency(user_id, chat_id)
        if currency.get('coins', 0) < 1000:
            bot.reply_to(message, "❌ Недостатньо монет! Потрібно 1000 монет.")
            return
        
        # Списуємо монети
        if spend_coins(user_id, chat_id, 1000) is None:  # одним запитом, без подвійного списання
            bot.reply_to(message, "❌ Недостатньо монет!")
            return
        
        boss_id = spawn_guild_boss(boss_name, boss_level, health, damage, reward_coins, reward_xp, user_guild['id'])
        
        if boss_id:
            text = f"🐲 **БОС СПАВНЕНИЙ!**\n\n"
            text += f"Ім'я: {boss_name}\n"
            text += f"⭐ Рівень: {boss_level}\n"
            text += f"❤️ Здоров'я: {health}\n"
            text += f"⚔️ Шкода: {damage}\n"
            text += f"💰 Нагорода: {reward_coins} монет + {reward_xp} XP\n\n"
            text += "Атакуйте: /guild_boss_attack"
            
            bot.reply_to(message, text, parse_mode="Markdown")
        else:
            bot.reply_to(message, "❌ Помилка спавну!")
            
    except ValueError:
        bot.reply_to(message, "❌ Невірний рівень!")
    except Exception as e:
        logger.error(f"❌ Помилка /guild_boss_spawn: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_boss_attack'])
def guild_boss_attack_cmd(message):
    """Атакувати боса гільдії"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return

        # Отримуємо хряка
        hryak = get_hryak(user_id, chat_id)

        if not hryak:
            bot.reply_to(message, "❌ У тебе немає хряка!")
            return

        # Знаходимо активного боса гільдії
        boss = get_active_guild_boss(user_guild['id'])

        if not boss:
            bot.reply_to(message, """🐲 **НЕМАЄ АКТИВНОГО БОСА**

Ваша гільдія ще не має активного боса.

**Спавнити боса:**
/guild_boss_spawn <ім'я> <рівень>

**Вартість:** 1000 монет""")
            return

        # Перевіряємо кулдаун (2 години між атаками)
        last_attack = get_last_guild_boss_attack_time(user_id, boss['id'])
        now = int(time.time())

        if last_attack and (now - last_attack) < 7200:
            hours_left = int((7200 - (now - last_attack)) / 3600)
            minutes_left = int((7200 - (now - last_attack)) / 60) % 60
            bot.reply_to(message, f"⏰ **КУЛДАУН**\n\nВи вже атакували цього боса!\n\nЗалишилося: {hours_left} год {minutes_left} хв")
            return

        # Розрахунок шкоди
        damage = hryak['weight'] * 2

        # Атакуємо боса
        result = attack_guild_boss(boss['id'], user_id, user_guild['id'], damage)

        if not result:
            bot.reply_to(message, "❌ Помилка атаки!")
            return

        # Зберігаємо час атаки
        save_guild_boss_attack_time(user_id, boss['id'], now)

        if result.get('defeated'):
            # Бос переможений - видаємо нагороди
            participants = get_guild_boss_participants(boss['id'])
            total_damage = sum(p['damage_dealt'] for p in participants)

            # Знаходимо хто завдав останнього удару
            top_participant = max(participants, key=lambda x: x['damage_dealt'])

            text = f"""🎉 **БОСА ПЕРЕМОЖЕНО!**

{boss['name']} загинув від рук героїв гільдії!
Останній удар: {top_participant.get('username', f'ID {top_participant["user_id"]}')}

🏆 **Топ гравців:**
"""
            sorted_participants = sorted(participants, key=lambda x: x['damage_dealt'], reverse=True)[:5]
            for i, p in enumerate(sorted_participants, 1):
                medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else "•"
                damage_percent = (p['damage_dealt'] / total_damage * 100) if total_damage > 0 else 0
                username = p.get('username', 'ID {}'.format(p['user_id']))
                text += "{} {}. {} - {:.1f}% ({} шкоди)\n".format(medal, i, username, damage_percent, p['damage_dealt'])

            # Видаємо нагороди
            for p in participants:
                if p['damage_dealt'] > 0:
                    reward_share = p['damage_dealt'] / total_damage
                    coins_reward = int(boss['reward_coins'] * reward_share)
                    xp_reward = int(boss['reward_xp'] * reward_share)

                    if coins_reward > 0:
                        add_coins(p['user_id'], chat_id, coins_reward)
                    if xp_reward > 0:
                        add_xp(p['user_id'], chat_id, xp_reward)

            text += f"""

💰 **Нагороди розподілено!**
Кожен отримав монети та XP за % урону.

🐲 **Новий бос:**
Спавніть нового боса: /guild_boss_spawn"""

            bot.reply_to(message, text, parse_mode="Markdown")

        else:
            # Бос ще живий
            remaining = result.get('remaining_health', boss['health'])
            max_health = result.get('max_health', boss['max_health'])
            hp_percent = int((remaining / max_health) * 100)
            hp_bar = "🟩" * (hp_percent // 10) + "🟥" * (10 - hp_percent // 10)

            bot.reply_to(message, f"""⚔️ **АТАКА!**

Твій хряк {hryak['name']} завдав {damage} шкоди!

🐲 {boss['name']}
❤️ {remaining}/{max_health} ({hp_percent}%)
{hp_bar}

⏰ Наступна атака через 2 години!

Продовжуй атакувати: /guild_boss_attack""")

    except Exception as e:
        logger.error(f"❌ Помилка /guild_boss_attack: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_boss_info'])
def guild_boss_info_cmd(message):
    """Інформація про боса гільдії"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return

        boss = get_active_guild_boss(user_guild['id'])

        if not boss:
            bot.reply_to(message, """🐲 **НЕМАЄ АКТИВНОГО БОСА**

Ваша гільдія ще не має активного боса.

**Спавнити боса:**
/guild_boss_spawn <ім'я> <рівень>

**Вартість:** 1000 монет""")
            return

        hp_percent = int((boss['health'] / boss['max_health']) * 100)
        hp_bar = "🟩" * (hp_percent // 10) + "🟥" * (10 - hp_percent // 10)

        participants = get_guild_boss_participants(boss['id'])

        text = f"""🐲 {boss['name']}

⭐ Рівень: {boss['level']}
🏆 Перемог: {boss.get('defeat_count', 0)}
❤️ Здоров'я: {boss['health']}/{boss['max_health']}
{hp_bar} {hp_percent}%
⚔️ Шкода: {boss['damage']}
💰 Нагорода: {boss['reward_coins']} монет + {boss['reward_xp']} XP

**Топ гравців:**
"""
        for i, p in enumerate(participants[:5], 1):
            medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else "•"
            username = p.get('username', 'ID {}'.format(p['user_id']))
            text += "{} {}. {} - {} шкоди\n".format(medal, i, username, p['damage_dealt'])

        text += f"""

**Команди:**
/guild_boss_attack - атакувати боса
/guild_boss_info - інформація про боса

**Як це працює:**
1. Кожен гравець може атакувати боса
2. Шкода = вага хряка × 2
3. Кулдаун між атаками: 2 години
4. Нагороди розподіляються за % урону
5. Після перемоги можна спавнити нового боса"""

        bot.reply_to(message, text, parse_mode="Markdown")

    except Exception as e:
        logger.error(f"❌ Помилка /guild_boss_info: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# ГІЛЬДІЙНІ ВОЇНИ - КОМАНДИ
# ============================================

@bot.message_handler(commands=['guild_warriors'])
def guild_warriors_cmd(message):
    """Показати всіх воїнів гільдії"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return
        
        warriors = get_guild_warriors(user_guild['id'])
        total = get_total_warrior_power(user_guild['id'])
        
        if not warriors:
            bot.reply_to(message, "🪖 **АРМІЯ ГІЛЬДІЇ**\n\nУ вас ще немає воїнів!\n\nКупіть воїнів: /guild_buy_warrior")
            return
        
        text = f"🪖 **АРМІЯ ГІЛЬДІЇ** {user_guild['name']}\n\n"
        text += f"💪 Загальна сила: {total['total_power']}\n"
        text += f"👥 Всього воїнів: {total['total_quantity']}\n\n"
        
        warrior_emojis = {'regular': '🐷', 'matochnik': '🐗', 'elite': '⚔️', 'legendary': '👑'}
        
        for w in warriors:
            emoji = warrior_emojis.get(w['warrior_type'], '🐷')
            name = WARRIOR_TYPES.get(w['warrior_type'], {}).get('name', 'Свинар')
            text += f"{emoji} **{name}** x{w['quantity']}\n"
            text += f"   Сила: {w['power']} ({w['power'] // w['quantity']} на воїна)\n\n"
        
        text += "\n**Команди:**\n"
        text += "/guild_buy_warrior <тип> <кількість> - купити\n"
        text += "/guild_defend <територія> <тип> <кількість> - захист"
        
        bot.reply_to(message, text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"❌ Помилка /guild_warriors: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_buy_warrior'])
def guild_buy_warrior_cmd(message):
    """Купити воїнів"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /guild_buy_warrior <тип> <кількість>\n\nТипи: regular, matochnik, elite, legendary")
            return

        warrior_type = parts[1].lower()
        quantity = int(parts[2])

        if warrior_type not in WARRIOR_TYPES:
            bot.reply_to(message, f"❌ Невірний тип! Доступні: {', '.join(WARRIOR_TYPES.keys())}")
            return

        if quantity <= 0 or quantity > 1000:
            bot.reply_to(message, "❌ Кількість має бути від 1 до 1000!")
            return

        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return

        # Перевірка прав (тільки owner/officer)
        from db import get_guild_members
        members = get_guild_members(user_guild['id'])
        user_role = None
        for m in members:
            if m['user_id'] == user_id:
                user_role = m['role']
                break

        if user_role not in ['owner', 'officer']:
            bot.reply_to(message, "❌ Тільки власник або офіцер можуть купувати воїнів!")
            return

        # Розрахунок вартості
        warrior_data = WARRIOR_TYPES.get(warrior_type, {})
        total_cost = warrior_data.get('cost', 100) * quantity

        # Перевірка балансу гільдії
        from db import get_connection
        conn = get_connection()
        if not conn:
            bot.reply_to(message, "❌ Помилка БД!")
            return
        
        cursor = conn.cursor()
        cursor.execute('SELECT coins FROM guilds WHERE id = %s', (user_guild['id'],))
        row = cursor.fetchone()
        guild_coins = int(row[0]) if row else 0

        if guild_coins < total_cost:
            bot.reply_to(message, f"❌ Недостатньо монет в гільдії! Потрібно {total_cost} монет.\nВ гільдії: {guild_coins} монет")
            cursor.close()
            conn.close()
            return

        # Списуємо монети з гільдії одним запитом (лише якщо досі вистачає)
        cursor.execute('''
            UPDATE guilds SET coins = coins - %s WHERE id = %s AND coins >= %s RETURNING coins
        ''', (total_cost, user_guild['id'], total_cost))
        paid = cursor.fetchone()
        conn.commit()
        cursor.close()
        conn.close()
        if not paid:
            bot.reply_to(message, "❌ Недостатньо монет в гільдії!")
            return

        # Купуємо воїнів
        if buy_warrior(user_guild['id'], warrior_type, quantity):
            emoji = warrior_data.get('emoji', '🐷')
            name = warrior_data.get('name', 'Свинар')
            bot.reply_to(message, f"""✅ Куплено воїнів!

{quantity} x {emoji} {name}
💰 Витрачено: {total_cost} монет (з гільдії)
💵 Залишок гільдії: {guild_coins - total_cost} монет""")
        else:
            bot.reply_to(message, "❌ Помилка купівлі!")

    except ValueError:
        bot.reply_to(message, "❌ Невірна кількість!")
    except Exception as e:
        logger.error(f"❌ Помилка /guild_buy_warrior: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_defend'])
def guild_defend_cmd(message):
    """Розмістити воїнів на захист території"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        if len(parts) < 4:
            bot.reply_to(message, "❌ Використання: /guild_defend <територія> <тип> <кількість>")
            return
        
        territory_name = parts[1]
        warrior_type = parts[2].lower()
        warrior_count = int(parts[3])
        
        if warrior_type not in WARRIOR_TYPES:
            bot.reply_to(message, f"❌ Невірний тип! Доступні: {', '.join(WARRIOR_TYPES.keys())}")
            return
        
        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return
        
        # Перевірка що воїни є
        warriors = get_guild_warriors(user_guild['id'])
        has_warriors = False
        for w in warriors:
            if w['warrior_type'] == warrior_type and w['quantity'] >= warrior_count:
                has_warriors = True
                break
        
        if not has_warriors:
            bot.reply_to(message, "❌ У вас немає стільки воїнів цього типу!")
            return
        
        # Знаходимо територію
        territories = get_all_territories()
        territory = None
        for t in territories:
            if t['name'].lower() == territory_name.lower():
                territory = t
                break
        
        if not territory:
            bot.reply_to(message, "❌ Територію не знайдено!")
            return
        
        # Перевірка що територія належить гільдії
        if territory.get('owner_guild_id') != user_guild['id']:
            bot.reply_to(message, "❌ Ця територія не належить вашій гільдії!")
            return
        
        # Розміщуємо воїнів
        if station_warriors(territory['id'], user_guild['id'], warrior_type, warrior_count):
            # Видаляємо воїнів з гільдії
            remove_warriors_from_guild(user_guild['id'], warrior_type, warrior_count)
            
            emoji = WARRIOR_TYPES.get(warrior_type, {}).get('emoji', '🐷')
            name = WARRIOR_TYPES.get(warrior_type, {}).get('name', 'Свинар')
            bot.reply_to(message, f"✅ {warrior_count} x {emoji} {name} розміщено на захист {territory_name}!")
        else:
            bot.reply_to(message, "❌ Помилка розміщення!")
            
    except ValueError:
        bot.reply_to(message, "❌ Невірна кількість!")
    except Exception as e:
        logger.error(f"❌ Помилка /guild_defend: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_defense_info'])
def guild_defense_info_cmd(message):
    """Показати інформацію про захист території"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /guild_defense_info <територія>")
            return
        
        territory_name = parts[1]
        
        # Знаходимо територію
        territories = get_all_territories()
        territory = None
        for t in territories:
            if t['name'].lower() == territory_name.lower():
                territory = t
                break
        
        if not territory:
            bot.reply_to(message, "❌ Територію не знайдено!")
            return
        
        defense = get_territory_defense(territory['id'])
        
        text = f"🏰 **ЗАХИТ ТЕРИТОРІЇ** {territory['name']}\n\n"
        text += f"💪 Загальна сила захисту: {defense['total_power']}\n\n"
        
        if not defense['defense']:
            text += "⚠️ Територія не захищена!"
        else:
            warrior_emojis = {'regular': '🐷', 'matochnik': '🐗', 'elite': '⚔️', 'legendary': '👑'}
            
            for d in defense['defense']:
                emoji = warrior_emojis.get(d['warrior_type'], '🐷')
                text += f"{emoji} {d['guild_name']}: {d['warrior_count']} воїнів (сила: {d['defense_power']})\n"
        
        bot.reply_to(message, text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"❌ Помилка /guild_defense_info: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['guild_attack'])
def guild_attack_cmd(message):
    """Атакувати територію"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /guild_attack <територія>")
            return
        
        territory_name = parts[1]
        
        user_guild = get_user_guild(user_id, chat_id)
        if not user_guild:
            bot.reply_to(message, "❌ Ви не в гільдії!")
            return
        
        # Перевірка що є воїни
        attackers = get_total_warrior_power(user_guild['id'])
        if attackers['total_power'] <= 0:
            bot.reply_to(message, "❌ У вас немає воїнів для атаки!")
            return
        
        # Знаходимо територію
        territories = get_all_territories()
        territory = None
        for t in territories:
            if t['name'].lower() == territory_name.lower():
                territory = t
                break
        
        if not territory:
            bot.reply_to(message, "❌ Територію не знайдено!")
            return
        
        # Перевірка що це не своя територія
        if territory.get('owner_guild_id') == user_guild['id']:
            bot.reply_to(message, "❌ Не можна атакувати свою територію!")
            return
        
        # Отримуємо захист
        defense = get_territory_defense(territory['id'])
        defender_power = defense['total_power']
        
        # Розрахунок битви
        attacker_power = attackers['total_power']
        
        # Якщо атакуючих більше - перемога
        if attacker_power > defender_power:
            # Втрачаємо частину воїнів (пропорційно до захисту)
            loss_percent = defender_power / attacker_power if attacker_power > 0 else 0
            warriors_lost = int(attackers['total_quantity'] * loss_percent * 0.5)  # 50% від пропорції
            
            # Захоплюємо територію
            capture_territory(territory['id'], user_guild['id'])
            
            # Записуємо битву
            record_territory_battle(
                territory['id'], user_guild['id'], territory.get('owner_guild_id', 0),
                attackers['total_quantity'], defense.get('total_quantity', 0),
                warriors_lost, 0, user_guild['id']
            )
            
            text = f"🎉 **ПЕРЕМОГА!**\n\n"
            text += f"Територія {territory['name']} захоплена!\n"
            text += f"💪 Сила атаки: {attacker_power}\n"
            text += f"🛡️ Сила захисту: {defender_power}\n"
            text += f"💀 Втрачено воїнів: {warriors_lost}\n\n"
            text += "Територія тепер належить вашій гільдії!"
            
            bot.reply_to(message, text, parse_mode="Markdown")
        else:
            # Поразка - втрачаємо всіх воїнів
            text = f"💀 **ПОРАЗКА!**\n\n"
            text += f"Атака відбита!\n"
            text += f"💪 Сила атаки: {attacker_power}\n"
            text += f"🛡️ Сила захисту: {defender_power}\n\n"
            text += "Всі ваші воїни загинули в бою!"
            
            bot.reply_to(message, text, parse_mode="Markdown")
            
    except Exception as e:
        logger.error(f"❌ Помилка /guild_attack: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# ПРЕДМЕТИ ТА ІНВЕНТАР - КОМАНДИ
# ============================================

@bot.message_handler(commands=['item_trade'])
def item_trade_cmd(message):
    """Створити трейд предметами"""
    chat_id = message.chat.id
    sender_id = message.from_user.id

    try:
        parts = message.text.split()

        if len(parts) < 3 or not message.reply_to_message:
            bot.reply_to(message, """💱 ТРЕЙД ПРЕДМЕТАМИ

Використання: /item_trade <предмет> <кількість> (у відповідь на повідомлення)

Приклад:
1. Відповідь на повідомлення отримувача
2. /item_trade vitamins 5

Команди:
/item_trade <предмет> <кількість> - створити трейд
/item_trades - показати активні трейди
/item_accept <id> - прийняти
/item_cancel <id> - скасувати

Примітка: Скіни не можна трейдити через цю команду!""")
            return

        item_name = parts[1]
        quantity = int(parts[2]) if len(parts) > 2 else 1

        # Отримуємо отримувача
        receiver_id = message.reply_to_message.from_user.id

        if receiver_id == sender_id:
            bot.reply_to(message, "❌ Не можна торгувати з самим собою!")
            return

        # Перевіряємо чи є предмет в user_items (предмети з івентів/рейду)
        items = get_user_items(sender_id, chat_id)
        total_quantity = 0
        for item in items:
            if item['item_name'].lower() == item_name.lower():
                total_quantity += item['quantity']
        
        # Перевіряємо чи є предмет в user_inventory (предмети з магазину)
        inventory = get_user_inventory(sender_id, chat_id)
        for inv_item in inventory:
            # Перевіряємо за item_id та name
            if inv_item['item_id'].lower() == item_name.lower() or inv_item['name'].lower() == item_name.lower():
                total_quantity += inv_item['quantity']
        
        has_the_item = total_quantity >= quantity

        # Перевіряємо чи є предмет (скіни) - але скіни не можна трейдити
        if not has_the_item:
            # Перевіряємо чи це скін
            from db import get_user_skins
            skins = get_user_skins(sender_id, chat_id)
            for skin in skins:
                if skin['name'].lower() == item_name.lower():
                    bot.reply_to(message, f"""❌ Скіни не можна трейдити через /item_trade!

Для скінів використовуйте:
/equipskin {skin['name']} - одягнути
/buyskin {skin['name']} - купити іншому""")
                    return

        if not has_the_item:
            bot.reply_to(message, f"❌ У тебе немає предмета '{item_name}' в такій кількості!")
            return

        # Створюємо трейд
        sender_items = [{'name': item_name, 'quantity': quantity}]
        trade_id = create_item_trade(sender_id, receiver_id, chat_id, sender_items=sender_items)

        if trade_id:
            bot.reply_to(message, f"""💱 ТРЕЙД СТВОРЕНО!

Отримувач: ID {receiver_id}
Предмет: {item_name} x{quantity}

Отримувач має написати /item_accept {trade_id} щоб прийняти трейд.

⏰ Трейд дійсний 24 години.""")
        else:
            bot.reply_to(message, "❌ Помилка створення трейду!")

    except ValueError:
        bot.reply_to(message, "❌ Невірна кількість!")
    except Exception as e:
        logger.error(f"❌ Помилка /item_trade: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['skintrade'])
def skin_trade_cmd(message):
    """Створити трейд скінами"""
    chat_id = message.chat.id
    sender_id = message.from_user.id

    try:
        parts = message.text.split()

        if len(parts) < 2 or not message.reply_to_message:
            bot.reply_to(message, """💱 ТРЕЙД СКІНАМИ

Використання: /skintrade <скін> (у відповідь на повідомлення)

Приклад:
1. Відповідь на повідомлення отримувача
2. /skintrade wild

Команди:
/skintrade <скін> - створити трейд скіном
/skintrades - показати активні трейди скінів
/skinaccept <id> - прийняти трейд скіном
/skincancel <id> - скасувати трейд скіном""")
            return

        skin_name = parts[1].lower()
        quantity = 1  # Скіни трейдяться по 1

        # Отримуємо отримувача
        receiver_id = message.reply_to_message.from_user.id

        if receiver_id == sender_id:
            bot.reply_to(message, "❌ Не можна торгувати з самим собою!")
            return

        # Перевіряємо чи є скін
        from db import get_user_skins
        skins = get_user_skins(sender_id, chat_id)
        has_skin = False
        skin_to_trade = None
        
        for skin in skins:
            if skin['name'].lower() == skin_name and not skin['equipped']:
                has_skin = True
                skin_to_trade = skin
                break
        
        if not has_skin:
            if skin_to_trade is None:
                skin_list = '\n'.join([f"{s['icon']} {s['display_name']} (/{s['name']})" for s in skins])
                bot.reply_to(message, f"""❌ У тебе немає скіну '{skin_name}'!

Твої скіни:
{skin_list}

Примітка: Не можна трейдити одягнутий скін!""")
            else:
                bot.reply_to(message, "❌ Цей скін одягнутий! Зніми його перед трейдом:\n/equipskin classic")
            return

        # Створюємо трейд
        sender_skins = [{'name': skin_name, 'quantity': 1, 'skin_id': skin_to_trade['id']}]
        
        # Імпортуємо функцію для трейду скінів
        from db import create_skin_trade
        trade_id = create_skin_trade(sender_id, receiver_id, chat_id, sender_skins=sender_skins)

        if trade_id:
            bot.reply_to(message, f"""💱 ТРЕЙД СКІНОМ СТВОРЕНО!

Отримувач: ID {receiver_id}
Скін: {skin_to_trade['icon']} {skin_to_trade['display_name']}

Отримувач має написати /skinaccept {trade_id} щоб прийняти трейд.

⏰ Трейд дійсний 24 години.""")
        else:
            bot.reply_to(message, "❌ Помилка створення трейду!")

    except ValueError:
        bot.reply_to(message, "❌ Невірна кількість!")
    except Exception as e:
        logger.error(f"❌ Помилка /skintrade: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['skintrades'])
def skin_trades_cmd(message):
    """Показати активні трейди скінами"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        from db import get_pending_skin_trades
        trades = get_pending_skin_trades(user_id)

        if not trades:
            bot.reply_to(message, "📭 Немає активних трейдів скінами!")
            return

        text = "💱 Активні трейди скінами:\n\n"

        for trade in trades:
            sender = "Ви" if trade['sender_id'] == user_id else f"ID {trade['sender_id']}"
            receiver = "Ви" if trade['receiver_id'] == user_id else f"ID {trade['receiver_id']}"
            
            text += f"ID: `{trade['id']}`\n"
            text += f"Від: {sender} → До: {receiver}\n"
            text += f"Створено: {time.strftime('%d.%m %H:%M', time.localtime(trade['created_at']))}\n\n"

        text += "Команди:\n"
        text += "/skinaccept <id> - прийняти\n"
        text += "/skincancel <id> - скасувати"

        bot.reply_to(message, text, parse_mode="Markdown")

    except Exception as e:
        logger.error(f"❌ Помилка /skintrades: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['skinaccept'])
def skin_accept_cmd(message):
    """Прийняти трейд скінами"""
    chat_id = message.chat.id
    receiver_id = message.from_user.id

    try:
        parts = message.text.split()

        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /skinaccept <ID трейду>")
            return

        trade_id = int(parts[1])

        from db import get_skin_trade, accept_skin_trade
        trade = get_skin_trade(trade_id)

        if not trade:
            bot.reply_to(message, "❌ Трейд не знайдено!")
            return

        # Перевіряємо чи це отримувач
        if trade['receiver_id'] != receiver_id:
            bot.reply_to(message, "❌ Це не ваш трейд!")
            return

        if trade['status'] != 'pending':
            bot.reply_to(message, "❌ Трейд вже оброблено!")
            return

        # Приймаємо трейд
        if accept_skin_trade(trade_id):
            # Передаємо скіни
            transferred_skins = []
            for skin_data in trade.get('sender_skins', []):
                skin_name = skin_data.get('name')  # Наприклад 'wild'
                
                # Знаходимо ID скіну в таблиці skins
                from db import get_skin_by_name
                skin = get_skin_by_name(skin_name)
                if not skin:
                    logger.error(f"❌ Скін '{skin_name}' не знайдено!")
                    continue
                
                skin_def_id = skin['id']  # ID з таблиці skins
                
                # Знаходимо запис в user_skins
                from db import get_connection
                conn = get_connection()
                cursor = conn.cursor()
                
                # Шукаємо скін у відправника (не одягнутий)
                cursor.execute('''
                    SELECT id FROM user_skins
                    WHERE user_id = %s AND chat_id = %s AND skin_id = %s AND equipped = FALSE
                    ORDER BY id DESC LIMIT 1
                ''', (trade['sender_id'], chat_id, skin_def_id))
                user_skin_row = cursor.fetchone()
                
                if user_skin_row:
                    user_skin_id = int(user_skin_row[0])
                    # Змінюємо власника
                    cursor.execute('''
                        UPDATE user_skins SET user_id = %s, equipped = FALSE
                        WHERE id = %s
                    ''', (receiver_id, user_skin_id))
                    conn.commit()
                    transferred_skins.append(skin_name)
                    logger.info(f"✅ Скін {skin_name} (ID: {user_skin_id}) передано!")
                else:
                    logger.error(f"❌ Скін {skin_name} не знайдено у відправника!")
                
                cursor.close()
                conn.close()

            if transferred_skins:
                bot.reply_to(message, f"✅ Трейд {trade_id} прийнято!\n\nОтримано скіни: {', '.join(transferred_skins)}")
            else:
                bot.reply_to(message, f"❌ Трейд {trade_id} прийнято, але скіни не передано!")
        else:
            bot.reply_to(message, "❌ Помилка прийняття трейду!")

    except ValueError:
        bot.reply_to(message, "❌ Невірний ID!")
    except Exception as e:
        logger.error(f"❌ Помилка /skinaccept: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['skincancel'])
def skin_cancel_cmd(message):
    """Скасувати трейд скінами"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()

        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /skincancel <ID трейду>")
            return

        trade_id = int(parts[1])

        from db import get_skin_trade, cancel_skin_trade
        trade = get_skin_trade(trade_id)

        if not trade:
            bot.reply_to(message, "❌ Трейд не знайдено!")
            return

        # Перевіряємо чи це відправник
        if trade['sender_id'] != user_id:
            bot.reply_to(message, "❌ Це не ваш трейд!")
            return

        if trade['status'] != 'pending':
            bot.reply_to(message, "❌ Трейд вже оброблено!")
            return

        # Скасовуємо трейд
        if cancel_skin_trade(trade_id):
            bot.reply_to(message, f"✅ Трейд {trade_id} скасовано!")
        else:
            bot.reply_to(message, "❌ Помилка скасування трейду!")

    except ValueError:
        bot.reply_to(message, "❌ Невірний ID!")
    except Exception as e:
        logger.error(f"❌ Помилка /skincancel: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['item_trades'])
def item_trades_cmd(message):
    """Показати активні трейди предметами"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        from db import get_pending_item_trades
        trades = get_pending_item_trades(user_id)
        
        if not trades:
            bot.reply_to(message, "📭 Немає активних трейдів предметами!")
            return
        
        text = "💱 **Активні трейди предметами:**\n\n"
        
        for trade in trades:
            sender = "Ви" if trade['sender_id'] == user_id else f"ID {trade['sender_id']}"
            receiver = "Ви" if trade['receiver_id'] == user_id else f"ID {trade['receiver_id']}"
            
            text += f"ID: `{trade['id']}`\n"
            text += f"Від: {sender} → До: {receiver}\n"
            text += f"Створено: {time.strftime('%d.%m %H:%M', time.localtime(trade['created_at']))}\n\n"
        
        text += "**Команди:**\n"
        text += "/item_accept <id> - прийняти\n"
        text += "/item_cancel <id> - скасувати"
        
        bot.reply_to(message, text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"❌ Помилка /item_trades: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['item_accept'])
def item_accept_cmd(message):
    """Прийняти трейд предметами"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /item_accept <ID трейду>")
            return
        
        trade_id = int(parts[1])
        trade = get_item_trade(trade_id)
        
        if not trade:
            bot.reply_to(message, "❌ Трейд не знайдено!")
            return
        
        # Перевіряємо чи це отримувач
        if trade['receiver_id'] != user_id:
            bot.reply_to(message, "❌ Це не ваш трейд!")
            return
        
        if trade['status'] != 'pending':
            bot.reply_to(message, "❌ Трейд вже оброблено!")
            return
        
        # Приймаємо трейд
        if accept_item_trade(trade_id):
            # Передаємо предмети
            for item in trade.get('sender_items', []):
                item_name = item['name']
                item_quantity = item.get('quantity', 1)
                
                # Додаємо предмети отримувачу (в user_items)
                add_item_to_user(
                    user_id, chat_id,
                    'item', item_name,
                    rarity='common',
                    quantity=item_quantity
                )
                
                # Видаляємо предмети у відправника
                # Спочатку пробуємо видалити з user_items
                removed = remove_user_item(
                    trade['sender_id'], chat_id,
                    item_name,
                    quantity=item_quantity,
                    item_type='item'
                )
                
                # Якщо не видалено, пробуємо з user_inventory
                if not removed:
                    remove_from_inventory(
                        trade['sender_id'], chat_id,
                        item_name,
                        quantity=item_quantity
                    )

            bot.reply_to(message, f"✅ Трейд {trade_id} прийнято!\n\nПредмети додано до інвентарю!")
        else:
            bot.reply_to(message, "❌ Помилка прийняття трейду!")
            
    except ValueError:
        bot.reply_to(message, "❌ Невірний ID!")
    except Exception as e:
        logger.error(f"❌ Помилка /item_accept: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['item_cancel'])
def item_cancel_cmd(message):
    """Скасувати трейд предметами"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /item_cancel <ID трейду>")
            return
        
        trade_id = int(parts[1])
        trade = get_item_trade(trade_id)
        
        if not trade:
            bot.reply_to(message, "❌ Трейд не знайдено!")
            return
        
        # Перевіряємо чи це відправник
        if trade['sender_id'] != user_id:
            bot.reply_to(message, "❌ Це не ваш трейд!")
            return
        
        if trade['status'] != 'pending':
            bot.reply_to(message, "❌ Трейд вже оброблено!")
            return
        
        # Скасовуємо трейд
        if cancel_item_trade(trade_id):
            bot.reply_to(message, f"✅ Трейд {trade_id} скасовано!")
        else:
            bot.reply_to(message, "❌ Помилка скасування!")
            
    except ValueError:
        bot.reply_to(message, "❌ Невірний ID!")
    except Exception as e:
        logger.error(f"❌ Помилка /item_cancel: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# ПРИВАТНІ КАЗИНО - КОМАНДИ
# ============================================

@bot.message_handler(commands=['casino_create'])
def casino_create_cmd(message):
    """Створити власне казино"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        
        if len(parts) < 2:
            bot.reply_to(message, """🎰 **СТВОРЕННЯ КАЗИНО**

Використання: /casino_create <назва> [початкові монети]

Приклад: /casino_create Моє Казино 5000

**Вимоги:**
• Початкові монети: мінімум 1000
• Вартість створення: 500 монет""")
            return
        
        casino_name = parts[1]
        initial_coins = int(parts[2]) if len(parts) > 2 else 1000
        
        if initial_coins < 1000:
            bot.reply_to(message, "❌ Мінімальна кількість монет: 1000!")
            return
        
        # Перевірка балансу
        currency = get_user_currency(user_id, chat_id)
        if currency.get('coins', 0) < 500:
            bot.reply_to(message, "❌ Недостатньо монет! Потрібно 500 монет.")
            return
        
        # Перевірка чи вже є казино
        existing_casino = get_user_casino(user_id, chat_id)
        if existing_casino:
            bot.reply_to(message, "❌ У тебе вже є казино!")
            return
        
        # Списуємо монети за створення
        if spend_coins(user_id, chat_id, 500) is None:  # одним запитом, без подвійного списання
            bot.reply_to(message, "❌ Недостатньо монет!")
            return
        
        # Створюємо казино
        casino_id = create_casino(user_id, chat_id, casino_name, initial_coins)
        
        if casino_id:
            bot.reply_to(message, f"""🎉 **КАЗИНО СТВОРЕНО!**

🎰 Назва: {casino_name}
💰 Початкові монети: {initial_coins}
🎲 Вартість створення: 500 монет

**Команди:**
/casino - інформація про казино
/casino_deposit <сума> - внести монети
/casino_withdraw <сума> - вивести монети
/casino_limits - налаштувати обмеження
/casino_play <сума> - грати
/casino_stats - статистика""")
        else:
            bot.reply_to(message, "❌ Помилка створення казино!")
            
    except ValueError:
        bot.reply_to(message, "❌ Невірна кількість монет!")
    except Exception as e:
        logger.error(f"❌ Помилка /casino_create: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['casino'])
def casino_cmd(message):
    """Інформація про казино"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        casino = get_user_casino(user_id, chat_id)

        if not casino:
            bot.reply_to(message, "🎰 КАЗИНО\n\nУ тебе ще немає казино!\n\nСтвори: /casino_create <назва>")
            return

        # Екрануємо спеціальні символи в назві
        casino_name = casino['name'].replace('_', '\\_').replace('*', '\\*').replace('`', '\\`')

        text = f"""🎰 КАЗИНО: {casino_name}

💰 Монети в казино: {casino['casino_coins']}
🎲 Ставки:
   Мін: {casino['min_bet']} монет
   Макс: {casino['max_bet']} монет
🎯 Шанс виграшу: {casino['win_chance'] * 100:.1f}%

Команди:
/casino_deposit <сума> - внести монети
/casino_withdraw <сума> - вивести монети
/casino_limits - налаштувати
/casino_play <сума> - грати
/casino_stats - статистика"""

        bot.reply_to(message, text)

    except Exception as e:
        logger.error(f"❌ Помилка /casino: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['casino_deposit'])
def casino_deposit_cmd(message):
    """Внести монети до казино"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /casino_deposit <сума>")
            return
        
        amount = int(parts[1])
        
        if amount <= 0:
            bot.reply_to(message, "❌ Сума має бути додатною!")
            return
        
        casino = get_user_casino(user_id, chat_id)
        if not casino:
            bot.reply_to(message, "❌ У тебе немає казино!")
            return
        
        # Перевірка балансу
        currency = get_user_currency(user_id, chat_id)
        if currency.get('coins', 0) < amount:
            bot.reply_to(message, "❌ Недостатньо монет!")
            return
        
        # Списуємо монети
        if spend_coins(user_id, chat_id, amount) is None:  # одним запитом, без подвійного списання
            bot.reply_to(message, "❌ Недостатньо монет!")
            return
        
        # Вносимо до казино
        if deposit_to_casino(casino['id'], amount):
            bot.reply_to(message, f"""✅ **ВНЕСЕНО ДО КАЗИНО!**

💰 Внесено: {amount} монет
💵 Баланс казино: {casino['casino_coins'] + amount} монет""")
        else:
            bot.reply_to(message, "❌ Помилка внесення!")
            
    except ValueError:
        bot.reply_to(message, "❌ Невірна сума!")
    except Exception as e:
        logger.error(f"❌ Помилка /casino_deposit: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['casino_withdraw'])
def casino_withdraw_cmd(message):
    """Вивести монети з казино"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /casino_withdraw <сума>")
            return
        
        amount = int(parts[1])
        
        if amount <= 0:
            bot.reply_to(message, "❌ Сума має бути додатною!")
            return
        
        casino = get_user_casino(user_id, chat_id)
        if not casino:
            bot.reply_to(message, "❌ У тебе немає казино!")
            return
        
        if casino['casino_coins'] < amount:
            bot.reply_to(message, "❌ Недостатньо монет в казино!")
            return
        
        # Виводимо з казино
        if withdraw_from_casino(casino['id'], amount):
            # Додаємо монети гравцю (одним запитом; казино списане атомарно)
            add_coins(user_id, chat_id, amount, apply_skin_bonus=False)
            
            bot.reply_to(message, f"""✅ **ВИВЕДЕНО З КАЗИНО!**

💰 Виведено: {amount} монет
💵 Баланс казино: {casino['casino_coins'] - amount} монет""")
        else:
            bot.reply_to(message, "❌ Помилка виводу!")
            
    except ValueError:
        bot.reply_to(message, "❌ Невірна сума!")
    except Exception as e:
        logger.error(f"❌ Помилка /casino_withdraw: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['casino_limits'])
def casino_limits_cmd(message):
    """Налаштувати обмеження казино"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        casino = get_user_casino(user_id, chat_id)
        
        if not casino:
            bot.reply_to(message, "❌ У тебе немає казино!")
            return
        
        parts = message.text.split()
        
        if len(parts) < 2:
            bot.reply_to(message, f"""⚙️ **ОБМЕЖЕННЯ КАЗИНО**

Поточні обмеження:
• Мін ставка: {casino['min_bet']} монет
• Макс ставка: {casino['max_bet']} монет
• Шанс виграшу: {casino['win_chance'] * 100:.1f}%

**Використання:**
/casino_limits min <сума> - мін ставка
/casino_limits max <сума> - макс ставка
/casino_limits chance <відсоток> - шанс виграшу

Приклад: /casino_limits min 50""")
            return
        
        setting = parts[1].lower()
        value = int(parts[2]) if len(parts) > 2 else 0
        
        if setting == 'min':
            if value < 1:
                bot.reply_to(message, "❌ Мін ставка має бути >= 1!")
                return
            set_casino_limits(casino['id'], min_bet=value)
            bot.reply_to(message, f"✅ Встановлено мін ставку: {value} монет")
            
        elif setting == 'max':
            if value < 1:
                bot.reply_to(message, "❌ Макс ставка має бути >= 1!")
                return
            set_casino_limits(casino['id'], max_bet=value)
            bot.reply_to(message, f"✅ Встановлено макс ставку: {value} монет")
            
        elif setting == 'chance':
            if value < 1 or value > 100:
                bot.reply_to(message, "❌ Шанс має бути від 1 до 100!")
                return
            set_casino_limits(casino['id'], win_chance=value / 100)
            bot.reply_to(message, f"✅ Встановлено шанс виграшу: {value}%")
            
        else:
            bot.reply_to(message, "❌ Невірна команда! Використовуй min, max або chance")
            
    except ValueError:
        bot.reply_to(message, "❌ Невірне значення!")
    except Exception as e:
        logger.error(f"❌ Помилка /casino_limits: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['casino_play'])
def casino_play_cmd(message):
    """Грати в казино"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split(maxsplit=2)

        if len(parts) < 2:
            bot.reply_to(message, """🎰 **КАЗИНО**

Використання: /casino_play <сума> [ID казино]

**Доступні казино в чаті:**""")
            # Показуємо доступні казино
            casinos = get_all_casinos_in_chat(chat_id)
            if casinos:
                text = ""
                for casino in casinos:
                    owner_name = f"ID {casino['owner_user_id']}"
                    text += f"\n🏦 **{casino['name']}** (ID: {casino['id']})"
                    text += f"\n  Власник: {owner_name}"
                    text += f"\n  Баланс: {casino['casino_coins']} монет"
                    text += f"\n  Мін/Макс: {casino['min_bet']}-{casino['max_bet']} монет"
                    text += f"\n  Шанс виграшу: {int(casino['win_chance'] * 100)}%"
                text += "\n\n**Приклад:** `/casino_play 100 5` - грати 100 монет в казино ID 5"
                bot.reply_to(message, text, parse_mode="Markdown")
            else:
                bot.reply_to(message, "❌ В цьому чаті ще немає казино!\nСтвори своє: /casino_create")
            return

        # Парсимо ставку та опціонально ID казино
        try:
            bet_amount = int(parts[1])
        except ValueError:
            bot.reply_to(message, "❌ Ставка має бути числом!")
            return

        if bet_amount <= 0:
            bot.reply_to(message, "❌ Ставка має бути додатною!")
            return

        # Визначаємо в якому казино грати
        casino = None
        if len(parts) > 2:
            # Гравець вказав ID казино
            try:
                casino_id = int(parts[2])
                casino = get_casino_by_id(casino_id)
                if not casino or casino['chat_id'] != chat_id:
                    bot.reply_to(message, f"❌ Казино з ID {casino_id} не знайдено в цьому чаті!")
                    return
            except ValueError:
                bot.reply_to(message, "❌ Невірний ID казино!")
                return
        else:
            # Гравець не вказав ID - шукаємо його власне казино
            casino = get_user_casino(user_id, chat_id)
            if not casino:
                # Якщо немає власного казино, пропонуємо вибрати з доступних
                casinos = get_all_casinos_in_chat(chat_id)
                if not casinos:
                    bot.reply_to(message, "❌ У тебе немає казино і в чаті немає інших казино!\nСтвори: /casino_create")
                    return
                else:
                    # Автоматично обираємо казино з найбільшим балансом
                    casino = casinos[0]
                    bot.reply_to(message, f"ℹ️ У тебе немає казино. Граєш в казино '{casino['name']}' (найбільший джекпот)")

        # Перевірка обмежень казино
        if bet_amount < casino['min_bet']:
            bot.reply_to(message, f"❌ Мінімальна ставка: {casino['min_bet']} монет")
            return

        if bet_amount > casino['max_bet']:
            bot.reply_to(message, f"❌ Максимальна ставка: {casino['max_bet']} монет")
            return

        # Ставка списується одразу одним запитом (ставки не обмежуються, лише без подвійного списання)
        currency = get_user_currency(user_id, chat_id)
        if spend_coins(user_id, chat_id, bet_amount) is None:
            bot.reply_to(message, "❌ Недостатньо монет!")
            return

        # Отримуємо бонус удачі від скіну (впливає на шанс виграшу)
        # Удача від скіна: luck_bonus уже включає all_bonus
        total_luck = get_skin_bonus(user_id, chat_id, 'luck_bonus')

        # Граємо
        logger.info(f"🎰 Casino play: user={user_id}, casino_id={casino['id']}, bet={bet_amount}, luck_bonus={total_luck}%")

        result = play_casino_game(casino['id'], user_id, bet_amount, total_luck)
        logger.info(f"🎰 Casino result: {result}")

        if not result:
            logger.error(f"❌ play_casino_game returned None for user {user_id}, casino {casino['id']}")
            add_coins(user_id, chat_id, bet_amount, apply_skin_bonus=False)  # повертаємо ставку
            bot.reply_to(message, "❌ Помилка гри! Перевірте логи.")
            return

        if result.get('result') == 'Недостатньо монет в казино':
            add_coins(user_id, chat_id, bet_amount, apply_skin_bonus=False)  # повертаємо ставку
            bot.reply_to(message, "❌ В казино недостатньо монет для виплати!\nПоповни казино: /casino_deposit")
            return

        # Оновлюємо баланс гравця
        if result.get('win'):
            add_coins(user_id, chat_id, result['amount'], apply_skin_bonus=False)
            new_coins = currency['coins'] - bet_amount + result['amount']

            text = f"""🎰 ГРА В КАЗИНО

🏦 Казино: {casino['name']}
Ставка: {bet_amount} монет
{result['result']}
💰 Виграш: +{result['amount']} монет!
🍀 Бонус удачі: +{total_luck}%"""

            # Власник казино отримує прибуток (якщо гравець програв - казино забирає)
            # Але тут гравець виграв, тому казино виплачує
            owner_id = casino['owner_user_id']
            if owner_id != user_id:  # Якщо гравець не власник
                # Власник нічого не отримує, гравець виграв з казино
                pass
        else:
            new_coins = currency['coins'] - bet_amount

            text = f"""🎰 ГРА В КАЗИНО

🏦 Казино: {casino['name']}
Ставка: {bet_amount} монет
{result['result']}
💸 Програш: -{bet_amount} монет
🍀 Бонус удачі: +{total_luck}%"""

            # Якщо гравець програв і він не власник - власник отримує прибуток
            owner_id = casino['owner_user_id']
            if owner_id != user_id:
                # Казино вже отримало монети в play_casino_game
                pass

        bot.reply_to(message, text)

    except ValueError:
        bot.reply_to(message, "❌ Невірна ставка!")
    except Exception as e:
        logger.error(f"❌ Помилка /casino_play: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['casino_stats'])
def casino_stats_cmd(message):
    """Статистика казино"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        casino = get_user_casino(user_id, chat_id)
        
        if not casino:
            bot.reply_to(message, "❌ У тебе немає казино!")
            return
        
        stats = get_casino_stats(casino['id'])
        
        if not stats:
            bot.reply_to(message, "❌ Помилка отримання статистики!")
            return
        
        win_rate = (stats['wins_count'] / stats['total_games'] * 100) if stats['total_games'] > 0 else 0
        profit = stats['total_bets'] - stats['total_wins']
        
        text = f"""📊 **СТАТИСТИКА КАЗИНО** {casino['name']}

🎮 Всього ігор: {stats['total_games']}
💰 Всього ставок: {stats['total_bets']} монет
🏆 Виплачено: {stats['total_wins']} монет
💵 Прибуток: {profit} монет

**Перемоги:**
• Всього перемог: {stats['wins_count']}
• Відсоток перемог: {win_rate:.1f}%

**Порада:**
Чим більше грають - тим більший прибуток!"""
        
        bot.reply_to(message, text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"❌ Помилка /casino_stats: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# МЕНЮ КОМАНД - ЗРУЧНИЙ ДОСТУП
# ============================================

@bot.message_handler(commands=['guild_menu'])
def guild_menu_cmd(message):
    """Головне меню гільдії"""
    try:
        text = """🏰 МЕНЮ ГІЛЬДІЇ

📊 Інформація:
/guild - інформація про гільдію
/guildtop - топ гільдій
/guild_chest - скринька гільдії

🗺️ Території:
/guild_territories - карта
/guild_capture - захопити
/guild_income - дохід
/guild_defense_info - захист

🪖 Армія:
/guild_warriors - воїни
/guild_buy_warrior - купити
/guild_defend - захист
/guild_attack - атака

⚔️ Війни:
/guild_war_declare - війна
/guild_war_battle - битва
/guild_war_status - статус

🐲 Боси:
/guild_boss_spawn - спавн
/guild_boss_attack - атака

🎒 Предмети:
/guild_items - предмети гільдії
/guild_claim_item - вивести предмет

Швидкі команди:
/warriors_menu - меню армії
/items_menu - меню предметів
/genetics_menu - генетика
/trade_menu - трейди"""

        bot.reply_to(message, text)

    except Exception as e:
        logger.error(f"❌ Помилка /guild_menu: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['warriors_menu'])
def warriors_menu_cmd(message):
    """Меню воїнів"""
    try:
        text = """🪖 МЕНЮ ВОЇНІВ

Інформація:
/guild_warriors - список армії

Купівля:
/guild_buy_warrior regular 10 - 10 звичайних (100💰)
/guild_buy_warrior matochnik 5 - 5 маточників (2500💰)
/guild_buy_warrior elite 2 - 2 елітних (2000💰)
/guild_buy_warrior legendary 1 - 1 легендарний (5000💰)

Управління:
/guild_defend territory type count - на захист
/guild_attack territory - атака

Типи воїнів:
🐷 Свинар - 100💰, сила 10
🐗 Маточник - 500💰, сила 60
⚔️ Елітний - 1000💰, сила 150
👑 Легендарний - 5000💰, сила 1000"""

        bot.reply_to(message, text)

    except Exception as e:
        logger.error(f"❌ Помилка /warriors_menu: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['items_menu'])
def items_menu_cmd(message):
    """Меню предметів"""
    try:
        text = """🎒 МЕНЮ ПРЕДМЕТІВ

Інформація:
/inventory - твій інвентар
/guild_items - предмети гільдії

Трейд:
/item_trade предмет - створити трейд
/item_trades - активні трейди
/item_accept id - прийняти
/item_cancel id - скасувати

Вивід з гільдії:
/guild_claim_item ID count - вивести

Використання:
/use_item ID - використати предмет

Рідкості:
⚪ Common - 1x бонус
🔵 Rare - 2x бонус
🟣 Epic - 3x бонус
🟡 Legendary - 5x бонус
🔴 Mythic - 10x бонус

Типи:
⚔️ Зброя - сила
🛡️ Броня - захист
🍀 Аксесуар - удача"""

        bot.reply_to(message, text)

    except Exception as e:
        logger.error(f"❌ Помилка /items_menu: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['genetics_menu'])
def genetics_menu_cmd(message):
    """Меню генетики"""
    try:
        text = """🧬 МЕНЮ ГЕНЕТИКИ

Основні команди:
/genes - гени твого хряка
/breed - схрещування (100💰)
/children - діти
/childinfo ID - інфо дитини

Бонуси дітей:
/childbonus - бонуси від дітей
/childraid ID - рейд
/childduel ID - дуель
/childtrain ID - тренування (50💰)

Рідкості генів:
⚪ C (Common) - 70%
🔵 R (Rare) - 20%
🟣 E (Epic) - 7%
🟡 L (Legendary) - 2.5%
🔴 S (Special) - 0.5%

Кольори:
🐷 Звичайний - 60%
🐗 Дикий - 20%
✨ Золотий - 10%
🌈 Веселка - 5%
🤖 Кібер - 3%
👑 Королівський - 1.5%
🌑 Порожнеча - 0.5%"""

        bot.reply_to(message, text)

    except Exception as e:
        logger.error(f"❌ Помилка /genetics_menu: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['trade_menu'])
def trade_menu_cmd(message):
    """Меню трейдів"""
    try:
        text = """💱 МЕНЮ ТРЕЙДІВ

Монети:
/trade @user сума - створити трейд
/trades - активні трейди
/accept id - прийняти
/cancel id - скасувати

Предмети:
/item_trade предмет count - трейд
/item_trades - активні трейди
/item_accept id - прийняти
/item_cancel id - скасувати

Поради:
1. Завжди перевіряй ID трейду
2. Не приймай трейди від незнайомців
3. Перевіряй предмети перед прийняттям
4. Скасовуй підозрілі трейди

Безпека:
• Трейд діє 24 години
• Можна скасувати до прийняття
• Предмети перевіряються автоматично"""

        bot.reply_to(message, text)

    except Exception as e:
        logger.error(f"❌ Помилка /trade_menu: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# СКІНИ ДЛЯ ХРЯКІВ
# ============================================

@bot.message_handler(commands=['skins'])
def skins_cmd(message):
    """Показати скіни"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        
        # Якщо є аргумент - показуємо інформацію про скін
        if len(parts) > 1:
            skin_name = parts[1]
            skin = get_skin_by_name(skin_name)
            
            if not skin:
                # Спробуємо за ID
                try:
                    skin_id = int(skin_name)
                    skin = get_skin(skin_id)
                except:
                    pass
            
            if not skin:
                bot.reply_to(message, "❌ Скін не знайдено!")
                return
            
            rarity_emoji = "⚪" if skin['rarity'] == 'common' else "🟢" if skin['rarity'] == 'rare' else "🔵" if skin['rarity'] == 'epic' else "🟣" if skin['rarity'] == 'legendary' else "🟡"
            
            text = f"""{skin['icon']} **{skin['display_name']}**

{skin['description']}
💰 Ціна: {skin_price_text(skin)}
⭐ Рідкість: {skin['rarity'].upper()} {rarity_emoji}"""
            
            text += "\n\n🎁 *Що дає (коли одягнений):*\n" + "\n".join(item_info.skin_effect_lines(skin))
            
            # Перевіряємо чи має користувач цей скін
            user_has = has_skin(user_id, chat_id, skin['id'])
            if user_has:
                text += "\n\n✅ У тебе є цей скін!"
            
            bot.reply_to(message, text, parse_mode="Markdown")
            return
        
        # Показуємо всі скіни або скіни користувача
        action = parts[1] if len(parts) > 1 else 'all'
        
        if action == 'me':
            user_skins = get_user_skins(user_id, chat_id)
            
            if not user_skins:
                bot.reply_to(message, "🎨 **ТВОЇ СКІНИ**\n\nУ тебе ще немає скінів!\n\nКупи в /shop або використай /skins <назва>")
                return
            
            text = "🎨 **ТВОЇ СКІНИ**\n\n"
            for skin in user_skins:
                equipped = "✅ " if skin['equipped'] else ""
                text += f"{equipped}{skin['icon']} **{skin['display_name']}** - {skin['description']}\n"
                text += "  " + "\n  ".join(item_info.skin_effect_lines(skin)) + "\n"
            
            text += "\n**Використання:**\n/equipskin <назва> - одягнути скін"
            bot.reply_to(message, text, parse_mode="Markdown")
        else:
            all_skins = get_all_skins()
            
            text = "🎨 **МАГАЗИН СКІНІВ**\n\n"
            for skin in all_skins:
                rarity_emoji = "⚪" if skin['rarity'] == 'common' else "🟢" if skin['rarity'] == 'rare' else "🔵" if skin['rarity'] == 'epic' else "🟣" if skin['rarity'] == 'legendary' else "🟡"
                price_text = skin_price_text(skin)
                text += f"{skin['icon']} **{skin['display_name']}** - {price_text} {rarity_emoji}\n"
                text += f"  _{skin['description']}_\n"
                text += "  " + "\n  ".join(item_info.skin_effect_lines(skin)) + "\n\n"
            
            text += "**Купити:** /buyskin <назва>\n**Одягнути:** /equipskin <назва>\n**Що дають предмети:** /iteminfo"
            bot.reply_to(message, text, parse_mode="Markdown")
    
    except Exception as e:
        logger.error(f"❌ Помилка /skins: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['iteminfo', 'skininfo'])
def item_info_cmd(message):
    """Що дає кожен скін і предмет (або один, якщо вказано назву)"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    try:
        parts = message.text.split(maxsplit=1)
        query = parts[1].strip().lower().lstrip('/') if len(parts) > 1 else ''
        skins = get_all_skins()
        items = get_shop_items()

        if query:
            skin = next((s for s in skins if s['name'].lower() == query), None)
            item = next((i for i in items if i['item_id'].lower() == query), None)
            if skin:
                price = skin_price_text(skin)
                text = f"*{escape_md_legacy(skin['display_name'])}*\n💰 {price}\n\n"
                text += "🎁 *Що дає (коли одягнений):*\n" + "\n".join(item_info.skin_effect_lines(skin))
                if has_skin(user_id, chat_id, skin['id']):
                    text += f"\n\n✅ У тебе є цей скін: `/equipskin {skin['name']}`"
                elif skin['rarity'] not in NOT_FOR_COINS:
                    text += f"\n\nКупити: `/buyskin {skin['name']}`"
            elif item:
                text = f"{escape_md_legacy(item['name'])}\n💰 {item['price']} монет\n\n"
                text += "🎁 *Що дає:*\n" + item_info.item_effect_line(item)
                text += f"\n\nКупити: `/buy {item['item_id']}`\nВикористати: `/use {item['item_id']}`"
            else:
                text = "❌ Не знайдено такого скіна чи предмета. Список усіх: /iteminfo"
            bot.reply_to(message, text, parse_mode="Markdown")
            return

        text = "🎨 *ЩО ДАЮТЬ СКІНИ* (діє лише одягнений)\n\n"
        for skin in skins:
            text += f"*{escape_md_legacy(skin['display_name'])}*\n"
            text += "  " + "\n  ".join(item_info.skin_effect_lines(skin)) + "\n"
        text += "\n🏪 *ЩО ДАЮТЬ ПРЕДМЕТИ* (/use)\n\n"
        for item in items:
            text += f"`{item['item_id']}` {item_info.item_effect_line(item)}\n"
        text += "\nОдин скін чи предмет: `/iteminfo royal`, `/iteminfo shield`"
        bot.reply_to(message, text, parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ Помилка /iteminfo: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['buyskin'])
def buy_skin_cmd(message):
    """Купити скін"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /buyskin <назва скіну>")
            return
        
        skin_name = parts[1]
        skin = get_skin_by_name(skin_name)
        
        if not skin:
            bot.reply_to(message, "❌ Скін не знайдено!")
            return

        if skin.get('rarity') == EVENT_ONLY_RARITY:
            bot.reply_to(message, "🎄 Цей скін не продається: його можна отримати лише за новорічний івент (/events).")
            return
        if skin.get('rarity') == STARS_ONLY_RARITY:
            bot.reply_to(message, "⭐ Цей скін продається лише за зірки Telegram: /stars")
            return
        
        # Перевіряємо чи вже має
        if has_skin(user_id, chat_id, skin['id']):
            bot.reply_to(message, "✅ У тебе вже є цей скін!")
            return
        
        # Перевіряємо баланс
        currency = get_user_currency(user_id, chat_id)
        if currency['coins'] < skin['price']:
            bot.reply_to(message, f"❌ Недостатньо монет! Потрібно {skin['price']}")
            return
        
        # Купуємо (атомарне списання)
        if spend_coins(user_id, chat_id, skin['price']) is None:
            bot.reply_to(message, f"❌ Недостатньо монет! Потрібно {skin['price']}")
            return
        if buy_skin(user_id, chat_id, skin['id']):
            bot.reply_to(message, f"✅ Куплено скін: {skin['display_name']}!\n\nОдягни: /equipskin {skin['name']}")
        else:
            bot.reply_to(message, "❌ Помилка купівлі!")
    
    except Exception as e:
        logger.error(f"❌ Помилка /buyskin: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['equipskin'])
def equip_skin_cmd(message):
    """Одягнути скін"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        parts = message.text.split()
        
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /equipskin <назва скіну>")
            return
        
        skin_name = parts[1]
        skin = get_skin_by_name(skin_name)
        
        if not skin:
            bot.reply_to(message, "❌ Скін не знайдено!")
            return
        
        # Перевіряємо чи має скін
        if not has_skin(user_id, chat_id, skin['id']):
            bot.reply_to(message, "❌ У тебе немає цього скіну!")
            return
        
        # Одягаємо
        if equip_skin(user_id, chat_id, skin['id']):
            bot.reply_to(message, f"✅ Одягнуто скін: {skin['display_name']}!\n\nТвій хряк тепер виглядає як {skin['icon']}\n\n🎁 Що дає:\n" + "\n".join(item_info.skin_effect_lines(skin)))
        else:
            bot.reply_to(message, "❌ Помилка одягання!")
    
    except Exception as e:
        logger.error(f"❌ Помилка /equipskin: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# БОС-ДУЕЛІ (PvE)
# ============================================

BOSS_COOLDOWN = 7200      # 2 години між атаками, один кулдаун на всі чати
BOSS_MAX_HIT_SHARE = 0.4  # один удар знімає не більше 40% здоров'я боса
BOSS_NY_FLAKES = 3        # у новорічний івент: кожному учаснику перемоги
BOSS_NY_FINISHER = 2      # і ще стільки за останній удар


def boss_damage(user_id, chat_id, hryak, boss, username=''):
    """Шкода по босу: 40 × √ваги + рандом, не менше 30, не більше 40% здоров'я боса."""
    import math
    base = max(30, int(40 * math.sqrt(max(1, hryak['weight']))))
    dmg = base + random.randint(-10, 20)
    skin_bonus = get_skin_bonus(user_id, chat_id, 'weight_bonus')
    terchizz_bonus = 1.1 if username == 'terchizz' else 1.0
    dmg = int(dmg * (1 + skin_bonus / 100) * terchizz_bonus)
    cap = max(1, int(boss.get('max_health', 1000) * BOSS_MAX_HIT_SHARE))
    return max(1, min(dmg, cap))


def boss_player_name(p):
    """Ім'я хряка учасника (а не голий ID)."""
    key = f"{p.get('chat_id')}_{p['user_id']}"
    h = hryaky_data.get(key)
    if not h:
        try:
            h = get_hryak(p['user_id'], p.get('chat_id'))
        except Exception:
            h = None
    return (h or {}).get('name') or (h or {}).get('username') or "Гравець"


def boss_chats_line(participants, chat_id):
    """Рядок про внесок цього чату (без нагороди, просто для інтересу). Назви інших чатів не показуємо."""
    total = sum((p['damage_dealt'] or 0) for p in participants)
    mine = sum((p['damage_dealt'] or 0) for p in participants if p.get('chat_id') == chat_id)
    chats = {p.get('chat_id') for p in participants}
    if len(chats) < 2 or total <= 0:
        return ""
    return f"🏘 Шкода цього чату: {mine}/{total} ({mine * 100 // total}%), чатів у бою: {len(chats)}"


BOSS_BASE_HP = 900         # здоров'я на одного активного гравця (мінімум рахуємо як двох)
BOSS_NY_NAMES = ("🐗 Крампус-Кабан", "☃️ Злий Сніговик", "🦌 Олень-Розбійник")
BOSS_NY_EXTRA_FLAKE = 1    # новорічний бос: ще +1 ❄️ кожному учаснику


def boss_next_stats(level):
    """Здоров'я й нагорода нового боса: від кількості гравців, що реально били босів за тиждень."""
    try:
        raiders = _db.boss_active_raiders(7)
    except Exception:
        raiders = 0
    level = max(1, int(level))
    mult = min(2.0, 1 + 0.1 * (level - 1))
    health = int(round(BOSS_BASE_HP * max(2, raiders) * mult, -2))
    coins = min(1500, 500 + 100 * (level - 1))
    return {
        'level': level,
        'health': max(1000, health),
        'damage': 50 + 25 * (level - 1),
        'reward_coins': coins,
        'reward_xp': coins // 2,
    }


def boss_spawn_next(prev_boss=None):
    """Створює наступного боса. Під час новорічного івенту боси святкові."""
    level = (int(prev_boss.get('level') or 1) + 1) if prev_boss else 1
    st = boss_next_stats(level)
    if christmas_event():
        name = random.choice(BOSS_NY_NAMES)
    else:
        variety_name, _ = get_random_boss_variety(level)
        name = f"🐲 {variety_name}"
    if spawn_boss(name, st['level'], st['health'], st['damage'], st['reward_coins'], st['reward_xp']):
        return get_active_boss()
    return None


def boss_reward_line(boss):
    coins = int(boss.get('reward_coins') or 500)
    xp = int(boss.get('reward_xp') or 250)
    return f"💰 Нагорода: {coins} монет + {xp} XP (розподіл за % урону)"


def boss_kb():
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("⚔️ Атакувати", callback_data="boss_attack"))
    return kb


def boss_hp_bar(health, max_health):
    hp_percent = int((health / max_health) * 100) if max_health else 0
    return hp_percent, "🟩" * (hp_percent // 10) + "🟥" * (10 - hp_percent // 10)


def _boss_broadcast(chat_ids, text):
    """Одне повідомлення в кожен чат, звідки били боса (якщо адмін не вимкнув повідомлення бота)."""
    for c in chat_ids:
        try:
            if not _db.chat_setting(c, 'autoposts'):
                continue
            bot.send_message(c, text, reply_markup=boss_kb())
        except Exception as e:
            logger.warning(f"⚠️ Бос: не вдалося написати в чат {c}: {e}")


def boss_announce(boss_id, skip_chat, text):
    try:
        chats = [c for c in _db.boss_participant_chats(boss_id) if c != skip_chat]
    except Exception:
        chats = []
    if chats:
        threading.Thread(target=_boss_broadcast, args=(chats, text), daemon=True).start()


def boss_attack_flow(user_id, chat_id, username=''):
    """Один удар по босу. Повертає (текст, успіх). Якщо успіх False, кнопка показує текст спливаючим вікном."""
    boss = get_active_boss()
    if not boss:
        boss = boss_spawn_next(get_last_boss())
    if not boss:
        return "🐲 Зараз немає боса. Спробуй трохи пізніше.", False

    hryak = get_hryak(user_id, chat_id)
    if not hryak:
        return "❌ У тебе немає хряка! Введи /grow", False

    now = int(time.time())
    # Кулдаун один на гравця в усіх чатах; займається одним запитом (подвійне натискання не пройде)
    last_attack = get_last_boss_attack_time(user_id, chat_id)
    if last_attack and (now - last_attack) < BOSS_COOLDOWN:
        left = BOSS_COOLDOWN - (now - last_attack)
    else:
        ok, left = _db.claim_cooldown(user_id, 0, 'boss', BOSS_COOLDOWN, now)
        if ok:
            left = 0
    if left:
        return (f"⏳ Ще рано! Атакувати боса можна раз на {BOSS_COOLDOWN // 3600} години (один кулдаун на всі чати).\n\n"
                f"Залишилось: {left // 3600} год {(left % 3600) // 60} хв."), False

    total_damage = boss_damage(user_id, chat_id, hryak, boss, username or '')
    try:
        result = attack_boss(boss['id'], user_id, chat_id, total_damage)
    except Exception as e:
        logger.error(f"❌ Exception during attack_boss: {e}", exc_info=True)
        result = None
    if not result or result.get('error'):
        _db.release_cooldown(user_id, 0, 'boss', now)
        logger.error(f"❌ attack_boss: {result}")
        return "❌ Не вдалося атакувати боса, спробуй ще раз.", False
    if result.get('already_defeated') or result.get('was_bugged'):
        _db.release_cooldown(user_id, 0, 'boss', now)
        if not get_active_boss():
            boss_spawn_next(boss)
        return "🐲 Цього боса вже переможено, новий уже тут. Тисни ще раз!", False

    # 🎃 Хелловін / 🎄 Новорічний івент: кожна атака боса дає прогрес
    add_event_progress(user_id, chat_id, 'halloween', 1)
    add_event_progress(user_id, chat_id, 'christmas', 1)
    q_lines = quest_event(user_id, chat_id, 'boss_hit')
    ach_events = ['boss_first']
    if result.get('defeated') and (result.get('defeated_by_user_id') or user_id) == user_id:
        ach_events.append('boss_finisher')
    q_lines += check_achievements(user_id, chat_id, events=ach_events)
    q_text = ("\n\n" + "\n".join(q_lines)) if q_lines else ""

    if not result.get('defeated'):
        updated_boss = get_active_boss()
        if updated_boss and updated_boss['id'] == boss['id']:
            remaining = updated_boss['health']
            max_health = updated_boss['max_health']
        else:
            remaining = result.get('remaining_health', boss['health'])
            max_health = result.get('max_health', boss['max_health'])
        hp_percent, hp_bar = boss_hp_bar(remaining, max_health)
        if max_health and remaining * 4 < max_health and _db.mark_gift_sent(f"boss-{boss['id']}-low"):
            boss_announce(boss['id'], chat_id,
                          f"🐲 {boss['name']} ледь живий!\n\n❤️ {remaining}/{max_health} ({hp_percent}%)\n{hp_bar}\n\n"
                          f"Ще кілька ударів, і нагороду розділять усі, хто бив.")
        return (f"""⚔️ АТАКА!

Твій хряк {escape_md_legacy(hryak['name'])} завдав {total_damage} шкоди!

🐲 {boss['name']}
❤️ {remaining}/{max_health} ({hp_percent}%)
{hp_bar}

⏰ Наступна атака через {BOSS_COOLDOWN // 3600} години.{q_text}"""), True

    # Бос переможений!
    participants = get_boss_participants(boss['id'])
    coins_pool = int(boss.get('reward_coins') or 500)
    xp_pool = int(boss.get('reward_xp') or 250)
    total_all = sum(p['damage_dealt'] for p in participants)
    defeated_by = result.get('defeated_by_user_id') or user_id
    festive = christmas_event()
    ny_boss = boss['name'] in BOSS_NY_NAMES
    for p in participants:
        share = p['damage_dealt'] / total_all if total_all > 0 else 0
        coins_reward = int(coins_pool * share)
        xp_reward = int(xp_pool * share)
        if p['user_id'] == 1044325356:  # terchizz user ID
            coins_reward = int(coins_reward * 1.2)
            xp_reward = int(xp_reward * 1.2)
        if p['damage_dealt'] > 0:
            coins_reward = max(1, coins_reward)
            xp_reward = max(1, xp_reward)
        p_chat = p.get('chat_id') or chat_id  # нагорода в тому чаті, де гравець бив
        if coins_reward > 0:
            add_coins(p['user_id'], p_chat, coins_reward)
        if xp_reward > 0:
            add_xp(p['user_id'], p_chat, xp_reward)
        if festive and p['damage_dealt'] > 0:
            bonus = BOSS_NY_FLAKES + (BOSS_NY_FINISHER if p['user_id'] == defeated_by else 0)
            if ny_boss:
                bonus += BOSS_NY_EXTRA_FLAKE
            update_event_progress(p['user_id'], festive['id'], p_chat, bonus)

    winner_hryak = get_hryak(defeated_by, chat_id)
    winner_name = escape_md_legacy(winner_hryak['name']) if winner_hryak else "Невідомо"
    top_text = ""
    for i, p in enumerate(sorted(participants, key=lambda x: x['damage_dealt'], reverse=True)[:3], 1):
        medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉"
        pct = (p['damage_dealt'] / total_all * 100) if total_all > 0 else 0
        top_text += f"{medal} {escape_md_legacy(boss_player_name(p))}: {pct:.1f}% урону\n"
    chats_line = boss_chats_line(participants, chat_id)

    new_boss = boss_spawn_next(boss)
    per_flakes = BOSS_NY_FLAKES + (BOSS_NY_EXTRA_FLAKE if ny_boss else 0)
    flakes_line = (f"\n❄️ Кожен учасник: +{per_flakes} сніжинки, останній удар: ще +{BOSS_NY_FINISHER}" if festive else "")
    new_line = (f"\n\n🐲 НОВИЙ БОС уже тут: {new_boss['name']}\nРівень: {new_boss['level']}\n"
                f"Здоров'я: {new_boss['max_health']}\n{boss_reward_line(new_boss)}") if new_boss else ""

    boss_announce(boss['id'], chat_id,
                  f"🎉 {boss['name']} переможено!\n\nОстанній удар: {winner_name}\n"
                  f"Нагороди нараховано кожному за % урону, у тому чаті, де він бив.{flakes_line}{new_line}")

    return (f"""🎉 БОСА ПЕРЕМОЖЕНО!

{boss['name']} загинув від рук героїв!
Останній удар: {winner_name}

🏆 Топ гравців за уроном:
{top_text}{(chats_line + chr(10)) if chats_line else ''}
💰 Загальний пул: {coins_pool} монет, {xp_pool} XP
📊 Нагороди розподілено за % урону, кожному в його чаті!{flakes_line}{new_line}{q_text}"""), True


def boss_info_text(boss, chat_id, detailed=False):
    hp_percent, hp_bar = boss_hp_bar(boss['health'], boss['max_health'])
    cd = BOSS_COOLDOWN // 3600
    text = f"""🐲 {boss['name']}

⭐ Рівень: {boss['level']}
❤️ Здоров'я: {boss['health']}/{boss['max_health']}
{hp_bar} {hp_percent}%
⚔️ Шкода: {boss['damage']}
{boss_reward_line(boss)}
"""
    if detailed:
        participants = get_boss_participants(boss['id'])
        if participants:
            text += "\n🏆 Топ гравців:\n"
            for i, p in enumerate(participants[:5], 1):
                text += f"{i}. {escape_md_legacy(boss_player_name(p))} - {p['damage_dealt']} шкоди\n"
        chats_line = boss_chats_line(participants, chat_id)
        if chats_line:
            text += f"\n{chats_line}\n"
    text += f"""
Команди:
/boss attack - атакувати боса (кулдаун {cd} год)
/boss info - топ гравців

Як це працює:
1. Бити боса може кожен, з будь-якого чату
2. Шкода = 40 × корінь з ваги хряка + рандом (не більше 40% здоров'я боса за удар)
3. Кулдаун між атаками: {cd} години (один на всі чати)
4. Нагорода ділиться за % урону, кожному в тому чаті, де він бив
5. Після перемоги одразу з'являється новий бос: сильніший і з більшою нагородою
6. Здоров'я боса залежить від того, скільки гравців б'ють босів"""
    return text


@bot.message_handler(commands=['boss'])
def boss_cmd(message):
    """Бос-дуель"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    try:
        parts = (message.text or '').split()
        action = parts[1].lower() if len(parts) > 1 else ''
        if action == 'attack':
            text, _ok = boss_attack_flow(user_id, chat_id, message.from_user.username or '')
            bot.reply_to(message, text, reply_markup=boss_kb())
            return
        boss = get_active_boss() or boss_spawn_next(get_last_boss())
        if not boss:
            bot.reply_to(message, "🐲 Зараз немає боса. Спробуй трохи пізніше.")
            return
        bot.reply_to(message, boss_info_text(boss, chat_id, detailed=(action == 'info')), reply_markup=boss_kb())
    except Exception as e:
        logger.error(f"❌ Помилка /boss: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.callback_query_handler(func=lambda call: call.data == 'boss_attack')
def boss_attack_callback(call):
    try:
        chat_id = call.message.chat.id
        user = call.from_user
        text, ok = boss_attack_flow(user.id, chat_id, user.username or '')
        if not ok:
            bot.answer_callback_query(call.id, text[:190], show_alert=True)
            return
        bot.answer_callback_query(call.id)
        name = escape_md_legacy(user.first_name or user.username or "Гравець")
        bot.send_message(chat_id, f"👤 {name}\n{text}", reply_markup=boss_kb())
    except Exception as e:
        logger.error(f"❌ boss_attack_callback: {e}", exc_info=True)
        try:
            bot.answer_callback_query(call.id, "❌ Не вдалося атакувати, спробуй /boss attack")
        except Exception:
            pass


SMOKE_BUTTONS = ['en:111:1', 'en:111:5', 'enall:111', 'enno:111', 'buyitem:vitamins', 'buyq:111:vitamins:5', 'buyhelp:vitamins', 'boss_attack', 'chatset:autoposts', 'chatset:offensive', 'chatset:autoposts', 'chatset:offensive']


# ============================================
# /settings: вимикачі для адміна групи
# ============================================

CHAT_SETTINGS = (
    ('autoposts', "📣 Повідомлення бота в чат (бос, свята)"),
    ('offensive', "🌶 Образливі розваги (/pidor, /roast, /insult...)"),
)


def settings_view(chat_id):
    lines = ["⚙️ Налаштування чату\n"]
    kb = types.InlineKeyboardMarkup()
    for key, label in CHAT_SETTINGS:
        on = _db.chat_setting(chat_id, key)
        lines.append(f"{'✅' if on else '🚫'} {label}")
        kb.add(types.InlineKeyboardButton(f"{'✅' if on else '🚫'} {label}", callback_data=f"chatset:{key}"))
    lines.append("\nЗмінювати може лише адмін чату. Натисни кнопку, щоб увімкнути або вимкнути.")
    return "\n".join(lines), kb


@bot.message_handler(commands=['settings'])
def settings_cmd(message):
    try:
        if message.chat.type not in ('group', 'supergroup'):
            bot.reply_to(message, "⚙️ Налаштування є лише в групах: там адмін може вимкнути повідомлення бота або образливі розваги.")
            return
        text, kb = settings_view(message.chat.id)
        bot.reply_to(message, text, reply_markup=kb)
    except Exception as e:
        logger.error(f"❌ Помилка /settings: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.callback_query_handler(func=lambda call: (call.data or '').startswith('chatset:'))
def settings_callback(call):
    try:
        chat_id = call.message.chat.id
        key = call.data.split(':', 1)[1]
        if key not in dict(CHAT_SETTINGS):
            bot.answer_callback_query(call.id)
            return
        if call.message.chat.type in ('group', 'supergroup') and not is_group_admin(chat_id, call.from_user.id):
            bot.answer_callback_query(call.id, "⛔ Змінювати налаштування може лише адмін чату.", show_alert=True)
            return
        _db.set_chat_setting(chat_id, key, not _db.chat_setting(chat_id, key))
        text, kb = settings_view(chat_id)
        bot.answer_callback_query(call.id, "✅ Збережено")
        bot.edit_message_text(text, chat_id, call.message.message_id, reply_markup=kb)
    except Exception as e:
        logger.error(f"❌ settings_callback: {e}", exc_info=True)


# ============================================
# СЕЗОННІ ІВЕНТИ
# ============================================

@bot.message_handler(commands=['events'])
def events_cmd(message):
    """Показати сезонні івенти"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        events = get_all_events()

        if not events:
            bot.reply_to(message, "❌ Зараз немає активних івентів")
            return

        now = int(time.time())

        # Розбиваємо на частини щоб уникнути помилки 431
        parts_text = []
        current_text = "🎉 **СЕЗОННІ ІВЕНТИ**\n\n"

        for i, event in enumerate(events):
            status_emoji = "✅" if event['is_active'] and event['start_date'] <= now <= event['end_date'] else "⏳" if event['start_date'] > now else "❌"

            # Прогрес користувача
            progress = get_user_event_progress(user_id, event['id'])
            progress_text = f" (Твій прогрес: {progress['progress']})" if progress else ""

            time_left = event['end_date'] - now if event['end_date'] > now else 0
            days_left = time_left // 86400 if time_left > 0 else 0

            event_text = f"""{status_emoji} **{event['name']}** (ID: `{event['id']}`)
{event['description']}{progress_text}
🎁 Нагорода: {event['special_reward_coins']} монет, {event['special_reward_xp']} XP
⏳ Закінчується через: {days_left} дн.

"""
            if event['event_type'] == 'christmas':
                event_text = f"""{status_emoji} **{event['name']}** (ID: `{event['id']}`)
Драбина нагород за сніжинки:
{ny_ladder_text(user_id, event)}
Забрати: /eventsclaim {event['id']}
⏳ Закінчується через: {days_left} дн.

"""

            # Якщо текст занадто великий, розбиваємо
            if len(current_text) + len(event_text) > 3000:
                parts_text.append(current_text)
                current_text = event_text
            else:
                current_text += event_text

        # Додаємо останню частину
        if current_text:
            parts_text.append(current_text)

        # Додаємо команди до останньої частини
        if parts_text:
            parts_text[-1] += """**Команди:**
/eventjoin <event_id> - приєднатися до івенту
/eventprogress - перевірити прогрес
/eventsclaim <event_id> - забрати нагороду"""

        # Надсилаємо частинами
        for i, part in enumerate(parts_text):
            if i == 0:
                bot.reply_to(message, part, parse_mode="Markdown")
            else:
                bot.send_message(chat_id, part, parse_mode="Markdown")

    except Exception as e:
        logger.error(f"❌ Помилка /events: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['eventsclaim'])
def claim_events_cmd(message):
    """Забрати нагороду за івент"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()

        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /eventsclaim <event_id>")
            return

        event_id = int(parts[1])

        # Перевіряємо івент
        events = get_all_events()
        event = next((e for e in events if e['id'] == event_id), None)

        if not event:
            bot.reply_to(message, "❌ Івент не знайдено!")
            return

        # 🎄 Новорічний івент: драбина з кількох сходинок
        if event['event_type'] == 'christmas':
            got = ny_claim(user_id, chat_id, event)
            if got:
                bot.reply_to(message, "🎉 Нагороди отримано:\n" + '\n'.join(f"• {g}" for g in got) +
                             "\n\nСкін одягнути: /equipskin santa_hog або /equipskin snow_boar\n\n" + ny_ladder_text(user_id, event))
            else:
                bot.reply_to(message, "❄️ Поки нічого забрати.\n\n" + ny_ladder_text(user_id, event))
            return

        # Перевіряємо прогрес
        progress = get_user_event_progress(user_id, event_id)

        if not progress:
            bot.reply_to(message, "❌ Ти не брав участі в цьому івенті!")
            return

        if progress['reward_claimed']:
            bot.reply_to(message, "❌ Ти вже забрав нагороду!")
            return

        # Перевіряємо чи завершено івент
        target = 20  # За замовчуванням
        if 'easter' in event['event_type']:
            target = 20  # Знайди 20 яєць
        elif 'christmas' in event['event_type']:
            target = 10  # Збері 10 сніжинок
        elif 'halloween' in event['event_type']:
            target = 5  # Переможи 5 босів
        elif 'valentine' in event['event_type']:
            target = 14  # Збери 14 сердечок

        if progress['progress'] < target:
            bot.reply_to(message, f"❌ Івент ще не завершено! Твій прогрес: {progress['progress']}/{target}")
            return

        # Забираємо нагороду (один раз, навіть при подвійному натисканні)
        if not claim_event_reward(user_id, event_id):
            bot.reply_to(message, "❌ Ти вже забрав нагороду!")
            return
        add_coins(user_id, chat_id, event['special_reward_coins'])
        add_xp(user_id, chat_id, event['special_reward_xp'])
        skin_line = ""
        if event['event_type'] == 'valentine':
            skin = get_skin_by_name('cupid_hog')
            if skin:
                for cid in ny_skin_chats(user_id, chat_id):
                    buy_skin(user_id, cid, skin['id'])
                skin_line = "\n💘 Нагорода: скін «Купідон»\nСкін одягнути: /equipskin cupid_hog"

        bot.reply_to(message, f"""🎉 **Нагороду отримано!**

+{event['special_reward_coins']} монет
+{event['special_reward_xp']} XP{skin_line}

Дякуємо за участь в {event['name']}!""")

    except Exception as e:
        logger.error(f"❌ Помилка /eventsclaim: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['eventjoin'])
def event_join_cmd(message):
    """Приєднатися до івенту"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        parts = message.text.split()

        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /eventjoin <event_id>")
            return

        event_id = int(parts[1])

        # Перевіряємо івент
        events = get_all_events()
        event = next((e for e in events if e['id'] == event_id), None)

        if not event:
            bot.reply_to(message, "❌ Івент не знайдено!")
            return

        now = int(time.time())
        if not event['is_active'] or not (event['start_date'] <= now <= event['end_date']):
            bot.reply_to(message, "❌ Цей івент ще не активний або вже завершився!")
            return

        # Перевіряємо чи вже бере участь
        progress = get_user_event_progress(user_id, event_id)
        if progress:
            bot.reply_to(message, f"✅ Ти вже береш участь в {event['name']}!")
            return

        # Додаємо участь
        update_event_progress(user_id, event_id, chat_id, 0)

        bot.reply_to(message, f"""🎉 **Ти приєднався до {event['name']}!**

{event['description']}

🎁 Нагорода: {event['special_reward_coins']} монет, {event['special_reward_xp']} XP

Використовуй /events щоб перевірити прогрес.""")

    except Exception as e:
        logger.error(f"❌ Помилка /eventjoin: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['eventprogress'])
def event_progress_cmd(message):
    """Перевірити прогрес в івентах"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        # 🎄 Новорічний івент — картинкою з драбиною нагород
        event = christmas_event()
        if event and send_ny_card(message, event):
            return

        events = get_all_events()
        now = int(time.time())

        text = "📊 **Твій прогрес в івентах:**\n\n"
        found = False

        for event in events:
            if event['is_active'] and event['start_date'] <= now <= event['end_date']:
                progress = get_user_event_progress(user_id, event['id'])
                if progress:
                    found = True
                    status_emoji = "✅" if progress['completed'] else "⏳"
                    claimed_emoji = "💰" if progress['reward_claimed'] else ""
                    
                    # Визначаємо ціль івенту
                    target = 20  # За замовчуванням
                    if 'easter' in event['event_type']:
                        target = 20  # Знайди 20 яєць
                    elif 'christmas' in event['event_type']:
                        target = 10  # Збері 10 сніжинок
                    elif 'halloween' in event['event_type']:
                        target = 5  # Переможи 5 босів
                    
                    text += f"{status_emoji} **{event['name']}**{claimed_emoji}\n"
                    text += f"Прогрес: {progress['progress']}/{target}\n"
                    text += f"Завершено: {'Так' if progress['completed'] else 'Ні'}\n"
                    text += f"Нагорода отримана: {'Так' if progress['reward_claimed'] else 'Ні'}\n\n"

        if not found:
            text = "📭 Ти ще не береш участь в активних івентах.\n\nВикористовуй /events щоб побачити доступні івенти та /eventjoin <id> щоб приєднатися."

        bot.reply_to(message, text, parse_mode="Markdown")

    except Exception as e:
        logger.error(f"❌ Помилка /eventprogress: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# 🎄 НОВОРІЧНА ДРАБИНА (пропозиція 5.1)
# ============================================
# (сніжинки, тип, значення, текст нагороди)
NY_LADDER = [
    (10, 'coins', 100, '💰 100 монет'),
    (25, 'item', ('vitamins', 3), '🍎 Вітаміни ×3'),
    (50, 'skin', 'santa_hog', '🎅 скін «Дід Хряк»'),
    (100, 'skin', 'snow_boar', '☃️ скін «Сніговий кабан»'),
    (150, 'item', ('energy', 5), '⚡ Енергетик ×5'),
]
NY_BOX_START = 150   # після останньої сходинки: 🎁 коробка за кожні 25 сніжинок
NY_BOX_STEP = 25
NY_BOX_TIER = 100    # номери коробок у event_rewards_claimed: 101, 102, ...
NY_GIFT_DAYS = {'12-19': '🎁 День святого Миколая!', '12-31': '🎆 Новий рік!'}
NY_GIFT_FLAKES = 5


def christmas_event():
    """Активний новорічний івент або None."""
    try:
        now = int(time.time())
        for event in get_all_events():
            if event['event_type'] == 'christmas' and event['is_active'] and event['start_date'] <= now <= event['end_date']:
                return event
    except Exception as e:
        logger.error(f"❌ christmas_event: {e}")
    return None


# ============================================
# 🎄 АДВЕНТ-КАЛЕНДАР (14 грудня – 14 січня, раз на день за Києвом)
# ============================================
ADVENT_BIG_DAYS = {'12-24': '🎄 Святвечір', '12-31': '🎆 Новий рік', '01-06': '⭐ Святвечір перед Різдвом'}
ADVENT_BIG_FLAKES = 5
ADVENT_STREAK = 20  # за 20 відкритих віконець — ⚡ Енергетик ×3


def advent_season(now=None):
    """(початок, кінець) сезону адвенту як рядки YYYY-MM-DD або None, якщо не сезон."""
    now = now or kyiv_now()
    md = now.strftime('%m-%d')
    if md >= '12-14':
        return f"{now.year}-12-14", f"{now.year + 1}-01-14"
    if md <= '01-14':
        return f"{now.year - 1}-12-14", f"{now.year}-01-14"
    return None


def advent_active():
    return advent_season() is not None


def advent_open(user_id, chat_id):
    """Відкриває віконце на сьогодні. Повертає текст."""
    now = kyiv_now()
    season = advent_season(now)
    if not season:
        return "🎄 Адвент-календар відкритий з 14 грудня по 14 січня."
    day = now.strftime('%Y-%m-%d')
    md = now.strftime('%m-%d')
    already = _db.advent_opened_today(user_id, day)
    if already:
        return f"🎄 Сьогоднішнє віконце вже відкрито ({already}).\nНаступне — завтра після опівночі за Києвом."
    event = christmas_event()
    if md in ADVENT_BIG_DAYS:
        kind, label = 'flakes', f"{ADVENT_BIG_DAYS[md]}: +{ADVENT_BIG_FLAKES} ❄️"
        amount = ADVENT_BIG_FLAKES
    else:
        roll = random.random()
        if roll < 0.6:
            amount = random.randint(1, 3)
            kind, label = 'flakes', f"+{amount} ❄️"
        elif roll < 0.8:
            kind, label, amount = 'vitamins', "🍎 Вітаміни ×1", 1
        else:
            kind, label, amount = 'energy', "⚡ Енергетик ×1", 1
    if kind == 'flakes' and not event:
        kind, label, amount = 'coins', "💰 30 монет", 30
    if not _db.open_advent(user_id, day, chat_id, label):
        return "🎄 Сьогоднішнє віконце вже відкрито. Наступне — завтра."
    if kind == 'flakes':
        update_event_progress(user_id, event['id'], chat_id, amount)
    elif kind == 'coins':
        add_coins(user_id, chat_id, amount, apply_skin_bonus=False)
    else:
        add_to_inventory(user_id, chat_id, kind, amount)
    opened = _db.advent_count(user_id, season[0], season[1])
    text = f"🎄 **Адвент-календар, віконце {opened}**\n\nУсередині: {label}"
    if opened >= ADVENT_STREAK and _db.open_advent(user_id, f"{season[0]}-bonus20", chat_id, 'bonus20'):
        add_to_inventory(user_id, chat_id, 'energy', 3)
        text += f"\n\n🌟 {ADVENT_STREAK} віконець відкрито! Бонус: ⚡ Енергетик ×3"
    else:
        text += f"\n\nВідкривай щодня: за {ADVENT_STREAK} віконець буде ⚡ Енергетик ×3. Великі дні: 24.12, 31.12, 06.01."
    return text


@bot.message_handler(commands=['advent'])
def advent_cmd(message):
    """🎄 Адвент-календар: одне віконце на день."""
    try:
        bot.reply_to(message, advent_open(message.from_user.id, message.chat.id), parse_mode="Markdown")
    except Exception as e:
        logger.error(f"❌ /advent: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося відкрити віконце, спробуй ще раз.")


@bot.callback_query_handler(func=lambda call: call.data.startswith('advent_'))
def advent_callback(call):
    """Кнопка «Адвент-календар» під /daily: відкриває віконце того, хто натиснув."""
    try:
        text = advent_open(call.from_user.id, call.message.chat.id)
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, text, parse_mode="Markdown",
                         reply_to_message_id=call.message.message_id)
    except Exception as e:
        logger.error(f"❌ advent callback: {e}", exc_info=True)
        try:
            bot.answer_callback_query(call.id, "❌ Не вдалося, спробуй /advent", show_alert=True)
        except Exception:
            pass


# ============================================
# ❄️ СНІЖКИ (до 14 січня)
# ============================================
SNOWBALL_THROWS = 3
SNOWBALL_HITS = 2
SNOWBALL_MISSES = (
    "пролетіла повз і влучила в сусіднього кабана",
    "розсипалась у повітрі",
    "впала в калюжу",
    "влучила в ялинку, з неї посипались іграшки",
    "влучила у вікно сусідів",
    "розтанула ще в руці",
    "прилетіла назад кидаючому в пику",
    "влучила в хряка, і той образився",
    "застрягла в гілках ялинки",
    "впала за комір самому кидаючому",
    "перетворилась на калюжу на підлозі",
    "збила шапку з Діда Хряка",
)


@bot.message_handler(commands=['snowball'])
def snowball_cmd(message):
    """❄️ Кинути сніжку: відповіддю на повідомлення, з @ніком або в випадкового гравця чату."""
    try:
        chat_id = message.chat.id
        user_id = message.from_user.id
        if not advent_active():
            bot.reply_to(message, "❄️ Сніжки можна кидати з 14 грудня по 14 січня.")
            return
        target_id, target_name = reply_target(message)
        if not target_id:
            others = [(int(str(k).split('_', 1)[1]), h) for k, h in list(hryaky_data.items())
                      if str(k).startswith(f"{chat_id}_") and str(k).split('_', 1)[1] != str(user_id)]
            if not others:
                bot.reply_to(message, "❄️ Кинути нема в кого. Відповідай командою /snowball на чиєсь повідомлення.")
                return
            target_id, h = random.choice(others)
            target_name = h.get('name') or "Гравець"
        if target_id == user_id:
            bot.reply_to(message, "❄️ У себе сніжкою кидати не можна.")
            return
        hit = random.random() < 0.6
        day = kyiv_now().strftime('%Y-%m-%d')
        res = _db.snowball_throw(user_id, day, hit, SNOWBALL_THROWS, SNOWBALL_HITS)
        if res is None:
            bot.reply_to(message, f"❄️ Сьогодні вже {SNOWBALL_THROWS} кидки. Нові сніжки завтра після опівночі за Києвом.")
            return
        throws, counted = res
        thrower = escape_md_legacy(message.from_user.first_name or "Гравець")
        target = escape_md_legacy(target_name)
        if hit:
            text = f"❄️ {thrower} влучив сніжкою в {target}! 🎯"
            event = christmas_event()
            if counted and event:
                update_event_progress(user_id, event['id'], chat_id, 1)
                text += "\n+1 ❄️ сніжинка в новорічний івент"
            elif counted:
                add_coins(user_id, chat_id, 10, apply_skin_bonus=False)
                text += "\n+10 монет"
        else:
            text = f"❄️ {thrower} кинув сніжку в {target}, але вона {random.choice(SNOWBALL_MISSES)}."
        text += f"\n\nКидків сьогодні: {throws}/{SNOWBALL_THROWS} (сніжинки за перші {SNOWBALL_HITS} влучання)"
        bot.reply_to(message, text)
    except Exception as e:
        logger.error(f"❌ /snowball: {e}", exc_info=True)
        bot.reply_to(message, "❌ Сніжка не полетіла, спробуй ще раз.")


def ny_boxes(flakes, claimed):
    """(відкрито, готово відкрити, скільки сніжинок до наступної коробки)."""
    earned = max(0, (int(flakes) - NY_BOX_START) // NY_BOX_STEP)
    opened = sum(1 for t in claimed if t > NY_BOX_TIER)
    ready = max(0, earned - opened)
    next_need = NY_BOX_START + (earned + 1) * NY_BOX_STEP
    return opened, ready, next_need


def ny_open_box(user_id, chat_id):
    """Вміст новорічної коробки: монети або предмети (не сніжинки)."""
    roll = random.random()
    if roll < 0.5:
        amount = random.randint(80, 200)
        add_coins(user_id, chat_id, amount, apply_skin_bonus=False)
        return f"🎁 Коробка: 💰 {amount} монет"
    if roll < 0.75:
        add_to_inventory(user_id, chat_id, 'vitamins', 2)
        return "🎁 Коробка: 🍎 Вітаміни ×2"
    add_to_inventory(user_id, chat_id, 'energy', 2)
    return "🎁 Коробка: ⚡ Енергетик ×2"


def ny_ladder_text(user_id, event):
    """Сходинки драбини з позначками для гравця."""
    progress = get_user_event_progress(user_id, event['id'])
    flakes = progress['progress'] if progress else 0
    claimed = ny_claimed_tiers(user_id, event, progress)
    lines = [f"❄️ Твої сніжинки: {flakes}"]
    for i, (need, _, _, label) in enumerate(NY_LADDER):
        mark = '✅' if i in claimed else ('🎁' if flakes >= need else '🔒')
        lines.append(f"{mark} {need} ❄️ → {label}")
    opened, ready, next_need = ny_boxes(flakes, claimed)
    box_line = f"🎁 Далі коробка за кожні {NY_BOX_STEP} ❄️ (монети або предмети), наступна на {next_need} ❄️"
    if ready:
        box_line += f". Готово відкрити: {ready}"
    elif opened:
        box_line += f". Відкрито: {opened}"
    lines.append(box_line)
    lines.append("Сніжинки дають: /feed, /daily, /advent, вікторина, атака на боса, святковий квест, подарунки.")
    lines.append("Скіни 🎅 і ☃️ не продаються, лише за івент.")
    return '\n'.join(lines)


def ny_claimed_tiers(user_id, event, progress=None):
    claimed = set(claimed_event_tiers(user_id, event['id']))
    # Хто вже забрав стару нагороду за 10 сніжинок, той має першу сходинку
    if progress is None:
        progress = get_user_event_progress(user_id, event['id'])
    if progress and progress.get('reward_claimed'):
        claimed.add(0)
    return claimed


def ny_claim(user_id, chat_id, event):
    """Видає всі досягнуті й ще не забрані сходинки. Повертає список текстів нагород."""
    progress = get_user_event_progress(user_id, event['id'])
    flakes = progress['progress'] if progress else 0
    claimed = ny_claimed_tiers(user_id, event, progress)
    got = []
    for i, (need, kind, value, label) in enumerate(NY_LADDER):
        if flakes < need or i in claimed:
            continue
        if not claim_event_tier(user_id, event['id'], i):
            continue  # уже забрано (подвійне натискання)
        if kind == 'coins':
            add_coins(user_id, chat_id, value, apply_skin_bonus=False)
            if progress and not progress.get('reward_claimed'):
                claim_event_reward(user_id, event['id'])
        elif kind == 'item':
            add_to_inventory(user_id, chat_id, value[0], value[1])
        elif kind == 'skin':
            skin = get_skin_by_name(value)
            if skin:
                # Сніжинки спільні для всіх чатів, тож і скін видаємо в усі чати з хряком
                # (і в той, де забрали, зокрема веб-застосунок без чату, chat_id -1)
                for cid in ny_skin_chats(user_id, chat_id):
                    buy_skin(user_id, cid, skin['id'])
        got.append(label)
    _, ready, _ = ny_boxes(flakes, claimed)
    k = sum(1 for t in claimed if t > NY_BOX_TIER)
    for _ in range(min(ready, 40)):
        k += 1
        if claim_event_tier(user_id, event['id'], NY_BOX_TIER + k):
            got.append(ny_open_box(user_id, chat_id))
    return got


def ny_skin_chats(user_id, chat_id):
    chats = {int(chat_id)}
    try:
        chats.update(_db.user_hryak_chats(user_id))
    except Exception as e:
        logger.error(f"❌ ny_skin_chats: {e}")
    return chats


def ny_ladder_state(user_id, event):
    """Сніжинки гравця і стан кожної сходинки (для веб-застосунку)."""
    progress = get_user_event_progress(user_id, event['id'])
    flakes = int(progress['progress']) if progress else 0
    claimed = ny_claimed_tiers(user_id, event, progress)
    tiers = []
    for i, (need, kind, value, label) in enumerate(NY_LADDER):
        state = 'claimed' if i in claimed else ('ready' if flakes >= need else 'locked')
        tiers.append({'need': need, 'label': label, 'state': state,
                      'skin': value if kind == 'skin' else None})
    opened, ready, next_need = ny_boxes(flakes, claimed)
    box_label = f"🎁 Коробка кожні {NY_BOX_STEP} ❄️" + (f" ×{ready}" if ready > 1 else "")
    tiers.append({'need': next_need - NY_BOX_STEP if ready else next_need, 'label': box_label,
                  'state': 'ready' if ready else 'locked', 'skin': None})
    return flakes, tiers


def _ny_card_data(user_id, chat, player, event):
    progress = get_user_event_progress(user_id, event['id'])
    flakes = int(progress['progress']) if progress else 0
    claimed = ny_claimed_tiers(user_id, event, progress)
    tiers = []
    for i, (need, _, _, label) in enumerate(NY_LADDER):
        state = 'claimed' if i in claimed else ('ready' if flakes >= need else 'locked')
        tiers.append((need, label, state))
    from datetime import datetime
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo('Europe/Kiev')
    except Exception:
        tz = None
    period = (f"{datetime.fromtimestamp(event['start_date'], tz):%d.%m} – "
              f"{datetime.fromtimestamp(event['end_date'], tz):%d.%m}")
    days_left = max(0, -(-(int(event['end_date']) - int(time.time())) // 86400))
    return dict(player=player, chat=chat, flakes=flakes, days_left=days_left, period=period, tiers=tiers)


def send_ny_card(message, event):
    """🖼 Новорічна драбина картинкою для /eventprogress. True, якщо відправлено."""
    try:
        user = message.from_user
        name = ' '.join(x for x in (user.first_name, user.last_name) if x) or (f"@{user.username}" if user.username else '')
        hryak = get_hryak(user.id, message.chat.id)
        player = hryak['name'] if hryak else name
        chat = message.chat.title if message.chat.type != 'private' else name if hryak else ''
        data = _ny_card_data(user.id, chat, player, event)
        ready = any(s == 'ready' for _, _, s in data['tiers'])
        if not ready:
            prog = get_user_event_progress(user.id, event['id'])
            ready = ny_boxes(data['flakes'], ny_claimed_tiers(user.id, event, prog))[1] > 0
        caption = (f"❄️ Твої сніжинки: {data['flakes']}\n"
                   "Сніжинки дають: /feed, /daily, /advent, вікторина, атака на боса, святковий квест, подарунки.\n"
                   f"Забрати: /eventsclaim {event['id']}")
        markup = None
        if ready:
            markup = types.InlineKeyboardMarkup()
            markup.add(types.InlineKeyboardButton("🎁 Забрати мої нагороди", callback_data="nyclaim"))
        return visuals.send_card(bot, message, 'ny', data, caption, markup) is not None
    except Exception as e:
        logger.error(f"❌ Картка івенту не вдалася: {e}", exc_info=True)
        return False


@bot.callback_query_handler(func=lambda call: call.data == 'nyclaim')
def ny_claim_callback(call):
    """🎁 Кнопка «Забрати мої нагороди» під картинкою івенту — забирає нагороди того, хто натиснув."""
    try:
        event = christmas_event()
        if not event:
            bot.answer_callback_query(call.id, "❄️ Новорічний івент уже закінчився.", show_alert=True)
            return
        got = ny_claim(call.from_user.id, call.message.chat.id, event)
        if got:
            bot.answer_callback_query(call.id, "🎉 Нагороди отримано:\n" + '\n'.join(f"• {g}" for g in got), show_alert=True)
        else:
            bot.answer_callback_query(call.id, "❄️ Поки нічого забрати.", show_alert=True)
    except Exception as e:
        logger.error(f"❌ nyclaim: {e}", exc_info=True)
        bot.answer_callback_query(call.id, "❌ Не вдалося, спробуй /eventsclaim", show_alert=True)


def ny_gift_job():
    """19 і 31 грудня (за Києвом, з 10:00): +5 сніжинок усім гравцям і листівка в чати з хряками."""
    from datetime import datetime
    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo('Europe/Kiev'))
    except Exception:
        now = datetime.utcfromtimestamp(time.time() + 7200)
    day = now.strftime('%m-%d')
    if day not in NY_GIFT_DAYS or now.hour < 10:
        return
    event = christmas_event()
    if not event:
        return
    gift_key = f"ny-{now.year}-{day}"
    if _db.gift_already_sent(gift_key) or _db.gift_already_sent(f"{gift_key}:done"):
        return  # уже роздано (старий запис або новий)
    # Кожному гравцю окремо: позначка й сніжинки разом, тож перезапуск посеред роздачі нічого не губить
    owners = all_hryak_owners()
    users_done = set()
    given = 0
    chats = set()
    for user_id, chat_id in owners:
        chats.add(chat_id)
        if user_id in users_done:
            continue
        users_done.add(user_id)
        if _db.give_gift_flakes(gift_key, user_id, event['id'], chat_id, NY_GIFT_FLAKES):
            given += 1
    logger.info(f"🎁 Новорічний подарунок: +{given} гравців, {len(chats)} чатів")
    caption = f"{NY_GIFT_DAYS[day]}\n\nКожен гравець отримав +{NY_GIFT_FLAKES} ❄️ сніжинок у новорічний івент.\nПеревір драбину нагород: /events"
    for chat_id in chats:
        if not _db.chat_setting(chat_id, 'autoposts'):
            continue  # адмін вимкнув повідомлення бота в чат (/settings); сніжинки все одно нараховано
        if not mark_gift_sent(f"{gift_key}:c:{chat_id}"):
            continue  # листівку в цей чат уже надіслано
        try:
            lang = i18n.get_lang(int(chat_id)) if int(chat_id) > 0 else i18n.DEFAULT_LANG
            text = i18n.translate(caption, lang)
            if not pigs.send_random(bot, chat_id, caption=text):
                bot.send_message(chat_id, caption)
        except Exception as e:
            logger.warning(f"⚠️ Подарунок у чат {chat_id} не надіслано: {e}")
        time.sleep(2)  # повільно, щоб не впертися в ліміт Telegram
    mark_gift_sent(f"{gift_key}:done")


def end_wars_job():
    """Війни, що тривають 7 днів, закінчуються: більше очок — перемога (нічия — оборонець тримає територію)."""
    for war_id, att_id, def_id, att_score, def_score, att_name, def_name, att_chat, def_chat in get_expired_wars():
        winner_id = att_id if (att_score or 0) > (def_score or 0) else def_id
        winner_name = att_name if winner_id == att_id else def_name
        if not end_war(war_id, winner_id):
            continue
        # Топ-3 бійців переможця отримують 🍎 вітаміни ×2
        top = get_war_top_contributors(war_id, winner_id)
        chat_for_prize = att_chat if winner_id == att_id else def_chat
        for uid, _ in top:
            add_to_inventory(uid, chat_for_prize, 'vitamins', 2)
        text = (f"🏁 Війна закінчилась!\n\n{att_name} {att_score or 0} : {def_score or 0} {def_name}\n"
                f"🏆 Переможець: {winner_name}\n🍎 Топ-бійці переможця отримали вітаміни ×2.")
        for chat in {att_chat, def_chat}:
            if chat:
                try:
                    bot.send_message(chat, text)
                except Exception as e:
                    logger.warning(f"⚠️ Підсумок війни в чат {chat} не надіслано: {e}")
        logger.info(f"🏁 Війна {war_id} завершена, переможець {winner_id}")


def _event_aliases(event_type):
    """Ті самі дії, що дають сніжинки новорічного івенту, у лютому дають сердечка Дня закоханих
    (івенти не перетинаються в часі)."""
    return {event_type, 'valentine'} if event_type == 'christmas' else {event_type}


def valentine_event():
    """Активний івент Дня закоханих або None."""
    try:
        now = int(time.time())
        for event in get_all_events():
            if event['event_type'] == 'valentine' and event['is_active'] and event['start_date'] <= now <= event['end_date']:
                return event
    except Exception as e:
        logger.error(f"❌ valentine_event: {e}")
    return None


def add_event_progress(user_id, chat_id, event_type, progress_amount=1):
    """Додає прогрес до активних івентів типу"""
    try:
        events = get_all_events()
        now = int(time.time())
        
        for event in events:
            # Перевіряємо чи івент активний і відповідає типу
            if event['is_active'] and event['start_date'] <= now <= event['end_date']:
                if event['event_type'] in _event_aliases(event_type):
                    # Додаємо прогрес
                    update_event_progress(user_id, event['id'], chat_id, progress_amount)
                    logger.info(f"✅ Додано прогрес до івенту {event['name']}: +{progress_amount}")
    except Exception as e:
        logger.error(f"❌ Помилка додавання прогресу івенту: {e}")


def check_event_random_drop(user_id, chat_id, event_type, action_name):
    """Перевіряє випадковий дроп предметів івенту (10% шанс)"""
    try:
        events = get_all_events()
        now = int(time.time())
        
        for event in events:
            if event['is_active'] and event['start_date'] <= now <= event['end_date']:
                if event['event_type'] in _event_aliases(event_type):
                    # 10% шанс знайти предмет івенту
                    if random.random() < 0.10:
                        # Додаємо бонусний прогрес
                        update_event_progress(user_id, event['id'], chat_id, 1)
                        
                        # Повідомлення про знахідку
                        if event_type == 'easter':
                            items = ['🥚 Великоднє яйце', '🐰 Золоте яйце', '🌷 Квітку', '🍫 Шоколадного зайця']
                            item = random.choice(items)
                            bot.send_message(chat_id, f"""🎁 **ТИ ЗНАЙШОВ {item.upper()}!**

Під час {action_name} ти помітив щось блискуче...
Це виявився {item}!

+1 до прогресу івенту "{event['name']}"!""", parse_mode="Markdown")
                        elif event['event_type'] == 'valentine':
                            items = ['💘 Сердечко', '🌹 Троянду', '💌 Листівку', '🍫 Шоколадку']
                            item = random.choice(items)
                            bot.send_message(chat_id, f"""🎁 **ТИ ЗНАЙШОВ {item.upper()}!**

Під час {action_name} ти помітив щось романтичне...
Це виявилось {item}!

+1 до прогресу івенту "{event['name']}"!""", parse_mode="Markdown")
                        elif event_type == 'christmas':
                            items = ['❄️ Сніжинку', '🎄 Ялинкову іграшку', '🎅 Різдвяну шкарпетку', '🌟 Вифлеємську зірку']
                            item = random.choice(items)
                            bot.send_message(chat_id, f"""🎁 **ТИ ЗНАЙШОВ {item.upper()}!**

Під час {action_name} ти помітив щось святкове...
Це виявилась {item}!

+1 до прогресу івенту "{event['name']}"!""", parse_mode="Markdown")
                        elif event_type == 'halloween':
                            items = ['🎃 Гарбуз', '👻 Привид', '🍬 Цукерку', '🦇 Казана']
                            item = random.choice(items)
                            bot.send_message(chat_id, f"""🎁 **ТИ ЗНАЙШОВ {item.upper()}!**

Під час {action_name} ти помітив щось моторошне...
Це виявився {item}!

+1 до прогресу івенту "{event['name']}"!""", parse_mode="Markdown")
                        
                        return True
    except Exception as e:
        logger.error(f"❌ Помилка check_event_random_drop: {e}")
    return False


@bot.message_handler(commands=['webapp'])
def webapp_cmd(message):
    """Відкрити Web App"""
    chat_id = message.chat.id

    # Отримуємо Render URL
    render_url = os.environ.get('RENDER_EXTERNAL_URL', 'https://trashbot-n0nd.onrender.com')
    webapp_url = f"{render_url}/webapp"
    
    # Створюємо inline кнопку. Кнопки web_app Telegram дозволяє лише в особистому чаті,
    # тому в групі кнопка веде в особисті повідомлення з ботом, а там відкривається Web App.
    markup = types.InlineKeyboardMarkup()
    if message.chat.type == 'private':
        markup.add(types.InlineKeyboardButton("🎮 Відкрити Web App", web_app=types.WebAppInfo(webapp_url)))
    else:
        bot_username = bot.get_me().username
        markup.add(types.InlineKeyboardButton("🎮 Відкрити Web App", url=f"https://t.me/{bot_username}?start=webapp"))
    
    bot.send_message(chat_id, f"""🎮 **Web App готовий!**

Відкрий сучасний інтерфейс бота:
- 🐷 Профіль хряка
- 🏪 Магазин скінів
- 🎒 Інвентар
- 🏆 Лідерборди

Натисни кнопку нижче 👇""", 
    reply_markup=markup, parse_mode="Markdown")


# ============================================
# WEB APP DATA HANDLER
# ============================================

@bot.message_handler(content_types=['web_app_data'])
def webapp_data_handler(message):
    """Обробка даних з Web App"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    try:
        # Отримуємо дані з Web App
        data = json.loads(message.web_app_data.data)
        
        if data.get('type') == 'command':
            command = data.get('command')
            
            # Імітуємо виконання команди
            if command == 'grow':
                grow_hryak(message)
            elif command == 'daily':
                daily_cmd(message)
            elif command == 'quests':
                quests_cmd(message)
            elif command == 'achievements':
                achievements_cmd(message)
            elif command == 'menu':
                menu_cmd(message)
            elif command == 'help':
                help_cmd(message)
            elif command == 'boss':
                boss_cmd(message)
    except Exception as e:
        logger.error(f"❌ Помилка web_app_data: {e}")


# Обробник спам контролю - ТІЛЬКИ для повідомлень (НЕ для команд!)
@bot.message_handler(func=lambda m: m.text and not m.text.startswith('/'))
def spam_handler(message):
    """Перевірка на спам (ігнорує команди)"""
    chat_id = message.chat.id
    user_id = message.from_user.id

    logger.debug(f"📨 Повідомлення: {message.text[:50] if message.text else 'no text'}")

    # Перевіряємо чи користувач в провині (образи у відповідь)
    if chat_id in provin_users and user_id in provin_users[chat_id]:
        expire_time = provin_users[chat_id][user_id]
        if time.time() < expire_time:
            logger.info(f"😈 Провина для {user_id}")
            bot.reply_to(message, random.choice(PROVIN_INSULTS))
            return
        else:
            del provin_users[chat_id][user_id]

    # Перевіряємо чи не адмін
    if is_chat_admin(chat_id, user_id):
        return

    # Перевіряємо на спам
    if check_spam(chat_id, user_id):
        try:
            bot.restrict_chat_member(
                chat_id,
                user_id,
                until_date=int(time.time() + 60),
                can_send_messages=False
            )
            spam_key = f"{chat_id}_{user_id}"
            with spam_lock:
                if not spam_data.get(spam_key, {}).get('notified'):
                    bot.reply_to(message, f"⚠️ {message.from_user.first_name} отримав мут за спам (1 хв)!")
                    spam_data[spam_key]['notified'] = True
                    # Зберігаємо в БД
                    save_spam_record(spam_key, spam_data[spam_key].get('messages', []),
                                   spam_data[spam_key].get('muted', False),
                                   spam_data[spam_key].get('mute_until', 0))
        except:
            pass

    # Перевіряємо чи не замучений за спам
    is_muted, time_left = is_spam_muted(chat_id, user_id)
    if is_muted:
        try:
            bot.delete_message(chat_id, message.message_id)
        except:
            pass
        return

    # Додаємо повідомлення до статистики
    username = f"@{message.from_user.username}" if message.from_user.username else message.from_user.first_name
    add_message(chat_id, user_id, username)

    # Квест «Балакун» (50 повідомлень): нагорода приходить сама, коротким рядком
    if chat_id < 0:
        quest_event_notify(message, user_id, chat_id, 'chat_active')


logger.info("=" * 50)
logger.info("🚀 ПОЧАТОК POLLING...")
logger.info("=" * 50)

# Таблиці вже створено вище (init_db на старті), тут лише додаткові
ensure_big_update_tables()
_db.ensure_update2_tables()
_db.ensure_update3_tables()
referrals.init_table()
upgrades.init_table()
load_from_db(hryaky_data, stats_data, warns_data, spam_data, manual_users)

# Встановлюємо кнопку меню для всіх нових чатів
try:
    bot.set_chat_menu_button(
        menu_button=types.MenuButtonWebApp(
            type="web_app",
            text="📋 Меню",
            web_app=types.WebAppInfo(url=f"{os.environ.get('RENDER_EXTERNAL_URL', 'https://trashbot-n0nd.onrender.com')}/webapp")
        )
    )
    logger.info("✅ Кнопку меню встановлено")
except Exception as e:
    logger.warning(f"⚠️ Не вдалося встановити кнопку меню: {e}")

# АБО простіший варіант - Commands Menu (вбудоване меню Telegram)
try:
    # Встановлюємо список команд для BotFather
    _base_commands = [
        types.BotCommand("start", "Запустити бота"),
        types.BotCommand("settings", "Налаштування чату (адміни)"),
        types.BotCommand("help", "Допомога і всі команди"),
        types.BotCommand("language", "Змінити мову / Language / Язык"),
        types.BotCommand("snowball", "Кинути сніжку (до 14 січня)"),
        types.BotCommand("grow", "Отримати хряка"),
        types.BotCommand("feed", "Нагодувати хряка (/feed 10 — 10 разів енергетиками)"),
        types.BotCommand("my", "Мій хряк"),
        types.BotCommand("name", "Перейменувати хряка"),
        types.BotCommand("hryaketop", "Топ хряків чату"),
        types.BotCommand("globaltop", "Глобальний топ хряків"),
        types.BotCommand("achievements", "Досягнення"),
        types.BotCommand("duel", "Дуель хряків"),
        types.BotCommand("duelteambattle", "Командна дуель"),
        types.BotCommand("mystats", "Моя статистика"),
        types.BotCommand("balance", "Баланс монет і XP"),
        types.BotCommand("daily", "Щоденний бонус"),
        types.BotCommand("quests", "3 квести на сьогодні"),
        types.BotCommand("questclaim", "Забрати нагороду за квест"),
        types.BotCommand("shop", "Магазин"),
        types.BotCommand("stars", "Донат за зірки: монети, скіни, значки"),
        types.BotCommand("buy", "Купити предмет"),
        types.BotCommand("inventory", "Інвентар"),
        types.BotCommand("use", "Використати предмет (/use energy 10 — 10 енергетиків)"),
        types.BotCommand("skins", "Мої скіни"),
        types.BotCommand("buyskin", "Купити скін"),
        types.BotCommand("equipskin", "Одягнути скін"),
        types.BotCommand("roulette", "Рулетка"),
        types.BotCommand("lottery", "Лотерея"),
        types.BotCommand("casino", "Приватне казино"),
        types.BotCommand("casino_play", "Грати в казино"),
        types.BotCommand("casino_create", "Створити казино"),
        types.BotCommand("quiz", "Вікторина"),
        types.BotCommand("quizstats", "Статистика вікторини"),
        types.BotCommand("boss", "Бос-дуелі"),
        types.BotCommand("events", "Сезонні івенти"),
        types.BotCommand("advent", "Адвент-календар (грудень–січень)"),
        types.BotCommand("eventjoin", "Приєднатися до івенту"),
        types.BotCommand("eventprogress", "Мій прогрес в івентах"),
        types.BotCommand("eventsclaim", "Забрати нагороду за івент"),
        types.BotCommand("tournament", "Турніри"),
        types.BotCommand("trachen", "Трахензебітен (спарювання)"),
        types.BotCommand("pregnancies", "Вагітні хряки"),
        types.BotCommand("claimchildren", "Забрати дітей після пологів"),
        types.BotCommand("breed", "Схрестити хряків"),
        types.BotCommand("genes", "Гени хряка"),
        types.BotCommand("children", "Мої діти"),
        types.BotCommand("childinfo", "Інформація про дитину"),
        types.BotCommand("childtrain", "Тренувати дитину"),
        types.BotCommand("childduel", "Дуель дитини"),
        types.BotCommand("childraid", "Відправити дитину в рейд"),
        types.BotCommand("childclaim", "Нагорода за рейд"),
        types.BotCommand("childmarry", "Одружити дітей"),
        types.BotCommand("childbonus", "Бонуси від дітей"),
        types.BotCommand("childtop", "Топ дітей"),
        types.BotCommand("renamechild", "Перейменувати дитину"),
        types.BotCommand("guild", "Моя гільдія"),
        types.BotCommand("guild_menu", "Меню гільдії"),
        types.BotCommand("createguild", "Створити гільдію"),
        types.BotCommand("guildjoin", "Вступити в гільдію"),
        types.BotCommand("guildtop", "Топ гільдій"),
        types.BotCommand("contribute", "Внесок у гільдію"),
        types.BotCommand("guild_territories", "Карта територій"),
        types.BotCommand("guild_capture", "Захопити територію"),
        types.BotCommand("guild_war_declare", "Оголосити війну"),
        types.BotCommand("guild_boss_attack", "Атакувати боса гільдії"),
        types.BotCommand("warriors_menu", "Меню армії"),
        types.BotCommand("items_menu", "Меню предметів"),
        types.BotCommand("genetics_menu", "Меню генетики"),
        types.BotCommand("trade_menu", "Меню трейдів"),
        types.BotCommand("trade", "Обмін монетами"),
        types.BotCommand("trades", "Активні трейди"),
        types.BotCommand("item_trade", "Обмін предметами"),
        types.BotCommand("skintrade", "Обмін скінами"),
        types.BotCommand("convert", "Обміняти монети на CRYPTO"),
        types.BotCommand("crypto", "Крипто-баланс"),
        types.BotCommand("pidor", "Хто сьогодні підор"),
        types.BotCommand("roast", "Жорстке приниження"),
        types.BotCommand("insult", "Образливе слово"),
        types.BotCommand("hardinsult", "Дуже жорсткі образи"),
        types.BotCommand("slap", "Дати ляпаса"),
        types.BotCommand("rate", "Оцінка людини"),
        types.BotCommand("fortune", "Передбачення"),
        types.BotCommand("whosgay", "Хто гей сьогодні"),
        types.BotCommand("fact", "Випадковий факт"),
        types.BotCommand("pig", "Випадкова гіфка зі свинею"),
        types.BotCommand("pigtime", "Щоденна свиня в обраний час"),
        types.BotCommand("choose", "Обрати когось"),
        types.BotCommand("random", "Випадковий учасник"),
        types.BotCommand("kickme", "Вигнати себе"),
        types.BotCommand("top", "Рейтинг чату"),
        types.BotCommand("stats", "Статистика чату"),
        types.BotCommand("leaderboard", "Топ за тиждень"),
        types.BotCommand("activity", "Активність чату"),
        types.BotCommand("members", "Учасники чату"),
        types.BotCommand("id", "Дізнатися ID"),
        types.BotCommand("mute", "Замутити (адміни)"),
        types.BotCommand("ban", "Забанити (адміни)"),
        types.BotCommand("warn", "Попередження (адміни)"),
        types.BotCommand("provin", "Дати провину (адміни)"),
    ]
    bot.set_my_commands(_base_commands)
    logger.info("✅ Команди встановлено")
    # Ті самі команди з описами англійською та російською
    for _code in ('en', 'ru'):
        _cmds = [types.BotCommand(c.command, i18n.translate(c.description, _code)) for c in _base_commands]
        bot.set_my_commands(_cmds, language_code=_code)
    bot.set_my_commands(_base_commands, language_code='uk')
    logger.info("✅ Команди для en/ru встановлено")
except Exception as e:
    logger.warning(f"⚠️ Не вдалося встановити команди: {e}")

# ============================================
# FLASK SERVER для Render (порт 10000)
# ============================================
flask_app = Flask(__name__)

@flask_app.route('/')
def health():
    """Головна сторінка"""
    return """
    <html>
        <head><title>TRASH BOT</title></head>
        <body>
            <h1>🤖 TRASH BOT is running!</h1>
            <p>Bot status: <strong>Online</strong></p>
            <p>Uptime: <span id="uptime"></span></p>
            <script>
                document.getElementById('uptime').innerText = new Date().toLocaleString();
            </script>
        </body>
    </html>
    """, 200

@flask_app.route('/health')
def health_check():
    """Health check для UptimeRobot: 503, якщо база даних недоступна"""
    from db import get_connection
    conn = get_connection()
    if not conn:
        return {"status": "db_down", "timestamp": time.time()}, 503
    conn.close()
    return {"status": "ok", "timestamp": time.time()}, 200

@flask_app.route('/api/status')
def bot_status():
    """Статус бота"""
    return {
        "bot": "running",
        "flask": "ok",
        "polling": "active"
    }, 200

@flask_app.route('/ping')
def ping():
    """Ping для keep-alive"""
    return "pong", 200


# ============================================
# WEB APP ROUTES
# ============================================

@flask_app.route('/webapp')
@flask_app.route('/webapp/')
def webapp_index():
    """Головна сторінка Web App"""
    return flask_app.send_static_file('webapp/index.html')

@flask_app.route('/static/webapp/style.css')
def webapp_style():
    """CSS для Web App"""
    return flask_app.send_static_file('webapp/style.css'), {'Content-Type': 'text/css'}

@flask_app.route('/static/webapp/app.js')
def webapp_app():
    """JS для Web App"""
    return flask_app.send_static_file('webapp/app.js'), {'Content-Type': 'application/javascript'}

# Додамо також простіші routes
@flask_app.route('/webapp/style.css')
def webapp_style_alt():
    """CSS для Web App (альтернативний route)"""
    return flask_app.send_static_file('webapp/style.css'), {'Content-Type': 'text/css'}

@flask_app.route('/webapp/app.js')
def webapp_app_alt():
    """JS для Web App (альтернативний route)"""
    return flask_app.send_static_file('webapp/app.js'), {'Content-Type': 'application/javascript'}


# ============================================
# WEB APP API ENDPOINTS
# ============================================

import hashlib
import hmac

def validate_telegram_init_data(init_data: str) -> dict | None:
    """
    Валідує Telegram WebApp initData.
    Повертає дані користувача якщо валідні, або None якщо невалідні.
    """
    if not init_data or not BOT_TOKEN:
        return None

    try:
        from urllib.parse import unquote, parse_qsl
        # Клієнт шле initData через encodeURIComponent, тому спершу розкодовуємо
        if '=' not in init_data:
            init_data = unquote(init_data)
        # Telegram рахує hash по розкодованих значеннях
        params = dict(parse_qsl(init_data, keep_blank_values=True))

        received_hash = params.get('hash')
        if not received_hash:
            return None

        params_for_check = {k: v for k, v in params.items() if k != 'hash'}
        data_check_string = '\n'.join(
            f'{k}={v}' for k, v in sorted(params_for_check.items())
        )

        secret_key = hmac.new(
            b'WebAppData',
            BOT_TOKEN.encode('utf-8'),
            hashlib.sha256
        ).digest()

        computed_hash = hmac.new(
            secret_key,
            data_check_string.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(computed_hash, received_hash):
            return None

        # Відкидаємо дуже старі initData (старші за добу)
        try:
            if time.time() - int(params.get('auth_date', '0')) > 86400:
                return None
        except ValueError:
            return None

        import json
        user_data = json.loads(params.get('user', '{}'))
        return user_data

    except Exception as e:
        logger.error(f"❌ Помилка валідації initData: {e}")
        return None


@flask_app.route('/webapp/i18n.js')
@flask_app.route('/static/webapp/i18n.js')
def webapp_i18n_js():
    """Скрипт локалізації Web App"""
    return flask_app.send_static_file('webapp/i18n.js'), {'Content-Type': 'application/javascript'}


_webapp_i18n_cache = {}


def _webapp_i18n_table(lang):
    """Словник для Web App: тексти сторінки + короткі фрази бота (предмети, скіни, помилки API)."""
    if lang in _webapp_i18n_cache:
        return _webapp_i18n_cache[lang]
    table = {}
    try:
        for k, v in (i18n._tables.get(lang) or {}).items():
            if len(k) <= 80:
                table[k] = v
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'locales', 'webapp.json')
        with open(path, encoding='utf-8') as f:
            table.update(json.load(f).get(lang, {}))
    except Exception as e:
        logger.error(f"❌ Не вдалося зібрати словник Web App ({lang}): {e}")
    _webapp_i18n_cache[lang] = table
    return table


@flask_app.route('/api/webapp/i18n', methods=['GET'])
def api_webapp_i18n():
    """Мова користувача і словник для перекладу Web App"""
    lang = None
    user = validate_telegram_init_data(request.headers.get('X-Telegram-Init-Data', ''))
    if user and user.get('id'):
        try:
            from db import get_user_language
            lang = get_user_language(int(user['id']))
        except Exception as e:
            logger.warning(f"⚠️ Мова для Web App не отримана: {e}")
    if not lang:
        hint = (request.args.get('hint') or '').lower()[:2]
        lang = {'en': 'en', 'ru': 'ru', 'uk': 'uk'}.get(hint, 'uk')
    if lang not in i18n.LANGS:
        lang = 'uk'
    table = {} if lang == 'uk' else _webapp_i18n_table(lang)
    return jsonify({'lang': lang, 'table': table})


def webapp_user_id():
    """id гравця лише з підписаних Telegram initData (без ?user_id= з адреси)."""
    init_data = request.headers.get('X-Telegram-Init-Data', '') or request.args.get('initData', '')
    user_data = validate_telegram_init_data(init_data)
    return user_data.get('id') if user_data else None



# ⭐ Донат за Telegram Stars: /stars, /mystars, /badge, /paysupport і розділ у веб-застосунку
import stars_shop
stars_shop.setup(bot, flask_app, webapp_user_id, ADMIN_ID,
                 webapp_url=f"{os.environ.get('RENDER_EXTERNAL_URL', 'https://trashbot-n0nd.onrender.com')}/webapp",
                 is_admin=is_admin)


@flask_app.route('/api/webapp/user', methods=['GET'])
def api_get_user():
    """Отримати дані користувача"""
    try:
        user_id = webapp_user_id()
        if not user_id:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401

        chat_id = int(request.args.get('chat_id', 0))

        if not user_id:
            return jsonify({'success': False, 'message': 'User ID required'}), 400
        
        # Get user data
        currency = get_user_currency(user_id, chat_id or -1)
        hryak = get_hryak(user_id, chat_id or -1)
        stats = get_user_stats(user_id, chat_id or -1)
        trachen_stats = get_trachen_stats(user_id, chat_id or -1)
        tournament_stats = get_user_tournament_stats(user_id, chat_id or -1)
        guild_stats = get_user_guild_stats(user_id, chat_id or -1)
        boss_stats = get_user_boss_stats(user_id, chat_id or -1)
        user_guild = get_user_guild(user_id, chat_id or -1)
        equipped_skin = get_user_equipped_skin(user_id, chat_id or -1)
        
        # Get children count
        from db import get_children_count
        children_count = get_children_count(user_id, chat_id or -1)

        # Check if can feed
        can_feed = False
        next_feed_at = 0
        if hryak:
            now = time.time()
            if hryak['last_feed'] == 0 or (now - hryak['last_feed']) >= feed_cd_of(hryak):
                can_feed = True
            else:
                next_feed_at = int(hryak['last_feed'] + feed_cd_of(hryak))

        return jsonify({
            'success': True,
            'data': {
                'coins': currency['coins'] if currency else 0,
                'xp': currency['xp'] if currency else 0,
                'level': currency['level'] if currency else 1,
                'hryak': {
                    'name': hryak['name'],
                    'weight': hryak['weight'],
                    'max_weight': hryak['max_weight'],
                    'feed_count': hryak['feed_count'],
                    'can_feed': can_feed,
                    'next_feed_at': next_feed_at
                } if hryak else None,
                'energy': energy_count(user_id, chat_id or -1),
                'server_time': int(time.time()),
                'skin': equipped_skin,
                'stats': stats,
                'trachen_stats': trachen_stats,
                'tournament_stats': tournament_stats,
                'guild_stats': guild_stats,
                'boss_stats': boss_stats,
                'user_guild': user_guild,
                'children_count': children_count,
                'badge': stars_shop.badge_icon(user_id)
            }
        }), 200
    except Exception as e:
        logger.error(f"API /user error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@flask_app.route('/api/webapp/today', methods=['GET'])
def api_webapp_today():
    """Вкладка «Сьогодні»: денний бонус, квести, тижнева мета, бос і титули дня одним запитом."""
    try:
        user_id = webapp_user_id()
        if not user_id:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401
        chat_id = int(request.args.get('chat_id', 0)) or -1
        lang = i18n.get_lang(user_id)
        tr = lambda t: i18n.translate(t, lang) if t else t
        now = int(time.time())

        daily = None
        db_daily = _db.get_daily_bonus(user_id, chat_id)
        if db_daily is not None:
            left = max(0, 86400 - (now - int(db_daily.get('last_claim') or 0)))
            daily = {'ready': left == 0, 'left': left, 'streak': int(db_daily.get('streak') or 0)}

        quests = []
        progress = {q['quest_id']: q for q in get_daily_quests(user_id, chat_id)}
        for quest_id in todays_quests(chat_id):
            q = DAILY_QUESTS[quest_id]
            pd = progress.get(quest_id, {'progress': 0, 'completed': False, 'claimed': False})
            quests.append({'name': tr(q['name']), 'desc': tr(q['desc']), 'target': q['target'],
                           'progress': min(int(pd['progress'] or 0), q['target']),
                           'state': 'claimed' if pd['claimed'] else 'ready' if pd['completed'] else 'open'})

        week = []
        wp = _db.week_progress(user_id, chat_id)
        for goal, (_qid, target, title, (_i, _q, label)) in WEEK_GOALS.items():
            p_, done = wp.get(goal, (0, False))
            week.append({'title': tr(title), 'progress': min(p_, target), 'target': target, 'done': done,
                         'reward': tr(label)})

        boss = None
        b = get_active_boss()
        if b:
            last = get_last_boss_attack_time(user_id, chat_id) or 0
            b_left = max(0, BOSS_COOLDOWN - (now - int(last))) if last else 0
            boss = {'name': tr(b['name']), 'health': b['health'], 'max_health': b['max_health'],
                    'level': b['level'], 'ready': b_left == 0, 'left': b_left}

        titles = None
        if chat_id < 0:
            row = _db.day_titles(chat_id, _db._kyiv_day())
            if row:
                titles = {'hero': row[0], 'hero_reason': tr(row[1]), 'loser': row[2], 'loser_reason': tr(row[3])}

        return jsonify({'success': True, 'data': {
            'daily': daily, 'quests': quests, 'week': week,
            'week_all_done': wp.get('all', (0, False))[1], 'week_all_reward': tr(WEEK_ALL_REWARD),
            'boss': boss, 'titles': titles, 'server_time': now}}), 200
    except Exception as e:
        logger.error(f"API /today error: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


def boss_attack_webapp(message):
    """Удар по босу з веб-застосунку (відповідь перехоплюється й показується в застосунку)."""
    text, _ok = boss_attack_flow(message.from_user.id, message.chat.id,
                                 getattr(message.from_user, 'username', '') or '')
    bot.reply_to(message, text, parse_mode="Markdown")


@flask_app.route('/api/webapp/user-chats', methods=['GET'])
def api_get_user_chats():
    """Отримати чати користувача"""
    try:
        user_id = webapp_user_id()
        if not user_id:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401

        # Хряки гравця з БД (кеш після перезапуску може бути неповним)
        chats = {}
        for h in list_hryaky(user_id=user_id):
            if True:
                chat_id = h.get('chat_id')
                if chat_id and chat_id not in chats:
                    chats[chat_id] = {
                        'chat_id': chat_id,
                        'chat_name': f'Чат {chat_id}',
                        'hryak_name': h.get('name', 'Безіменний')
                    }
        
        return jsonify({
            'success': True,
            'data': list(chats.values())
        }), 200
    except Exception as e:
        logger.error(f"API /user-chats error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@flask_app.route('/api/webapp/shop', methods=['GET'])
def api_get_shop():
    """Отримати магазин"""
    try:
        items = get_shop_items()
        for item in items:
            item['effects'] = [item_info.item_effect_line(item)]
        return jsonify({'success': True, 'data': items}), 200
    except Exception as e:
        logger.error(f"API /shop error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@flask_app.route('/api/webapp/skins', methods=['GET'])
def api_get_skins():
    """Отримати всі скіни"""
    try:
        skins = get_all_skins()
        for skin in skins:
            skin['effects'] = item_info.skin_effect_lines(skin)
        return jsonify({'success': True, 'data': skins}), 200
    except Exception as e:
        logger.error(f"API /skins error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@flask_app.route('/api/webapp/inventory', methods=['GET'])
def api_get_inventory():
    """Отримати інвентар"""
    try:
        user_id = webapp_user_id()
        if not user_id:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401
        chat_id = int(request.args.get('chat_id', 0))

        inventory = get_user_inventory(user_id, chat_id or -1)
        shop = {i['item_id']: i for i in get_shop_items()}
        for inv in inventory:
            src = shop.get(inv['item_id'])
            inv['effects'] = [item_info.item_effect_line(src)] if src else []

        # Also get user_items (loot/traded items)
        user_items_list = get_user_items(user_id, chat_id or -1)

        # Add item_id as integer ID for loot items
        for item in user_items_list:
            item['is_loot'] = True

        return jsonify({
            'success': True,
            'data': inventory,
            'loot_items': user_items_list
        }), 200
    except Exception as e:
        logger.error(f"API /inventory error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@flask_app.route('/api/webapp/my-skins', methods=['GET'])
def api_get_my_skins():
    """Отримати скіни користувача"""
    try:
        user_id = webapp_user_id()
        if not user_id:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401
        chat_id = int(request.args.get('chat_id', 0))

        skins = get_user_skins(user_id, chat_id or -1)
        for skin in skins:
            skin['effects'] = item_info.skin_effect_lines(skin)
        return jsonify({'success': True, 'data': skins}), 200
    except Exception as e:
        logger.error(f"API /my-skins error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@flask_app.route('/api/webapp/leaderboard/chat', methods=['GET'])
def api_get_chat_leaderboard():
    """Топ хряків чату"""
    try:
        chat_id = int(request.args.get('chat_id', 0))
        
        logger.info(f"Leaderboard chat request: chat_id={chat_id}")

        # Топ чату з БД
        chat_hryaky = list_hryaky(chat_id=chat_id, limit=10) if chat_id else []
        for h in chat_hryaky:
            equipped_skin = get_user_equipped_skin(h.get('user_id'), h.get('chat_id'))
            h['skin_icon'] = equipped_skin['icon'] if equipped_skin else '🐷'
            h['badge'] = stars_shop.badge_icon(h.get('user_id'))
        
        logger.info(f"Leaderboard chat result: {len(chat_hryaky)} players")

        return jsonify({'success': True, 'data': chat_hryaky}), 200
    except Exception as e:
        logger.error(f"API /leaderboard/chat error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@flask_app.route('/api/webapp/leaderboard/global', methods=['GET'])
def api_get_global_leaderboard():
    """Глобальний топ хряків"""
    try:
        # Глобальний топ з БД
        all_hryaky = list_hryaky(limit=10)
        for h in all_hryaky:
            equipped_skin = get_user_equipped_skin(h.get('user_id'), h.get('chat_id'))
            h['skin_icon'] = equipped_skin['icon'] if equipped_skin else '🐷'
            h['badge'] = stars_shop.badge_icon(h.get('user_id'))

        return jsonify({'success': True, 'data': all_hryaky}), 200
    except Exception as e:
        logger.error(f"API /leaderboard/global error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@flask_app.route('/api/webapp/feed', methods=['POST'])
def api_feed_hryak():
    """Нагодувати хряка"""
    try:
        # ВАЛІДАЦІЯ
        init_data = request.headers.get('X-Telegram-Init-Data', '')
        if not init_data:
            init_data = request.args.get('initData', '')
        user_data = validate_telegram_init_data(init_data)

        data = request.get_json()
        if not user_data:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401
        user_id = user_data.get('id')
        # Як і решта веб-застосунку: без вибраного чату — хряк веб-застосунку (chat_id -1)
        chat_id = int((data or {}).get('chat_id') or -1)

        if not user_id:
            return jsonify({'success': False, 'message': 'User ID required'}), 400

        lang = i18n.get_lang(user_id)

        # ⚡ Кілька енергетиків одразу: {"energy": 10} або {"energy": "all"}
        raw_energy = (data or {}).get('energy')
        if raw_energy not in (None, '', 0, '0'):
            if raw_energy == 'all':
                qty = energy_count(user_id, chat_id)
            else:
                try:
                    qty = int(raw_energy)
                except (TypeError, ValueError):
                    qty = 0
            if qty < 1 or qty > FEED_BULK_MAX:
                return jsonify({'success': False, 'message': i18n.translate(
                    "Немає енергетиків" if raw_energy == 'all' else f"Кількість має бути від 1 до {FEED_BULK_MAX}", lang)}), 400
            request_id = str((data or {}).get('request_id') or '')[:64]
            if request_id and not _webapp_buy_once(user_id, 'feed:' + request_id):
                return jsonify({'success': False, 'duplicate': True, 'message': 'Вже зроблено'}), 409
            bres, berror = feed_bulk(user_id, chat_id, energy=qty)
            if berror:
                return jsonify({'success': False, 'message': i18n.translate(berror, lang)}), 400
            return jsonify({
                'success': True,
                'data': {
                    'old_weight': bres['old_weight'],
                    'new_weight': bres['new_weight'],
                    'change': bres['new_weight'] - bres['old_weight'],
                    'feed_count': bres['feed_count'],
                    'fed': bres['fed'],
                    'energy_used': bres['energy_used'],
                    'energy_left': bres['energy_left'],
                    'free': bres['free'],
                    'best': bres['best'],
                    'worst': bres['worst'],
                    'coins': bres['coins'] + bres['wallet'],
                    'xp': bres['xp'],
                    'extra': [i18n.translate(x.replace('**', ''), lang) for x in bres['extra']],
                }
            }), 200

        _text, error, result, extra = feed_full(user_id, chat_id)
        if error:
            return jsonify({'success': False, 'message': i18n.translate(error, lang)}), 400

        # Квести, сніжинки й пригоди тепер і з веб-застосунку
        extra_plain = [i18n.translate(x.replace('**', ''), lang) for x in extra]
        return jsonify({
            'success': True,
            'data': {
                'old_weight': result['old_weight'],
                'new_weight': result['new_weight'],
                'change': result['change'],
                'feed_count': result['feed_count'],
                'extra': extra_plain,
            }
        }), 200
    except Exception as e:
        logger.error(f"API /feed error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@flask_app.route('/api/webapp/buy-item', methods=['POST'])
def api_buy_item():
    """Купити предмет"""
    try:
        # ВАЛІДАЦІЯ
        init_data = request.headers.get('X-Telegram-Init-Data', '')
        if not init_data:
            init_data = request.args.get('initData', '')
        user_data = validate_telegram_init_data(init_data)

        data = request.get_json()
        if not user_data:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401
        user_id = user_data.get('id')
        item_id = data.get('item_id')
        chat_id = data.get('chat_id')

        # Fix chat_id - use -1 if 0, None, or missing
        if not chat_id or chat_id == 0:
            chat_id = -1

        try:
            raw_qty = data.get('quantity')
            quantity = 1 if raw_qty is None or raw_qty == '' else int(raw_qty)
        except (TypeError, ValueError):
            quantity = 0
        if quantity < 1 or quantity > _db.SHOP_MAX_QUANTITY:
            return jsonify({'success': False, 'message': f'Кількість має бути від 1 до {_db.SHOP_MAX_QUANTITY}'}), 400

        logger.info(f"Buy item: user_id={user_id}, chat_id={chat_id}, item_id={item_id}, qty={quantity}")

        if not user_id or not item_id:
            return jsonify({'success': False, 'message': 'Missing parameters'}), 400

        # Той самий запит (подвійне натискання, повтор мережі) не купує вдруге
        request_id = str(data.get('request_id') or '')[:64]
        if request_id and not _webapp_buy_once(user_id, request_id):
            return jsonify({'success': False, 'duplicate': True, 'message': 'Цю покупку вже зроблено'}), 409

        res = _db.buy_shop_item_bulk(user_id, chat_id, item_id, quantity)
        if not res.get('success'):
            err = res.get('error')
            if err == 'no_item':
                return jsonify({'success': False, 'message': 'Предмет не знайдено'}), 404
            if err == 'not_enough':
                return jsonify({'success': False, 'message': f"Недостатньо монет: потрібно {res['total']}, у тебе {res['balance']}",
                                'total': res['total'], 'balance': res['balance']}), 400
            return jsonify({'success': False, 'message': 'Не вдалося купити, спробуй ще раз'}), 500

        logger.info(f"Item purchased: {item_id} x{quantity}")
        return jsonify({'success': True, 'quantity': res['quantity'], 'total': res['total'],
                        'balance': res['balance'], 'item_name': res['item']['name']}), 200
    except Exception as e:
        logger.error(f"API /buy-item error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


_webapp_buy_ids = {}
_webapp_buy_lock = threading.Lock()


def _webapp_buy_once(user_id, request_id):
    """True лише для першого запиту з цим request_id (у межах 10 хв)."""
    now = time.time()
    key = (user_id, request_id)
    with _webapp_buy_lock:
        if len(_webapp_buy_ids) > 2000:
            for k in [k for k, t in _webapp_buy_ids.items() if now - t > 600]:
                _webapp_buy_ids.pop(k, None)
        if key in _webapp_buy_ids:
            return False
        _webapp_buy_ids[key] = now
    return True

@flask_app.route('/api/webapp/buy-skin', methods=['POST'])
def api_buy_skin():
    """Купити скін"""
    try:
        # ВАЛІДАЦІЯ
        init_data = request.headers.get('X-Telegram-Init-Data', '')
        if not init_data:
            init_data = request.args.get('initData', '')
        user_data = validate_telegram_init_data(init_data)

        data = request.get_json()
        if not user_data:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401
        user_id = user_data.get('id')
        skin_name = data.get('skin_name')
        chat_id = data.get('chat_id')

        # Fix chat_id - use -1 if 0, None, or missing
        if not chat_id or chat_id == 0:
            chat_id = -1

        logger.info(f"Buy skin: user_id={user_id}, chat_id={chat_id}, skin_name={skin_name}")

        if not user_id or not skin_name:
            return jsonify({'success': False, 'message': 'Missing parameters'}), 400

        # Get skin
        skin = get_skin_by_name(skin_name)

        if not skin:
            logger.error(f"Skin not found: {skin_name}")
            return jsonify({'success': False, 'message': 'Skin not found'}), 404

        if skin.get('rarity') == EVENT_ONLY_RARITY:
            return jsonify({'success': False, 'message': 'Цей скін можна отримати лише за івент'}), 400
        if skin.get('rarity') == STARS_ONLY_RARITY:
            return jsonify({'success': False, 'message': 'Цей скін продається лише за зірки ⭐'}), 400

        # Check balance
        currency = get_user_currency(user_id, chat_id)
        logger.info(f"User coins: {currency['coins']}, skin price: {skin['price']}")
        
        if currency['coins'] < skin['price']:
            return jsonify({'success': False, 'message': 'Not enough coins'}), 400

        # Check if already has - use correct chat_id
        has = has_skin(user_id, chat_id, skin['id'])
        logger.info(f"Has skin {skin_name}: {has} (user_id={user_id}, chat_id={chat_id}, skin_id={skin['id']})")
        
        if has:
            return jsonify({'success': False, 'message': 'Already owned'}), 400

        # Buy skin (атомарне списання)
        if spend_coins(user_id, chat_id, skin['price']) is None:
            return jsonify({'success': False, 'message': 'Not enough coins'}), 400
        bought = buy_skin(user_id, chat_id, skin['id'])
        logger.info(f"Buy skin result: {bought}")
        
        # Verify the skin was added
        has_after = has_skin(user_id, chat_id, skin['id'])
        logger.info(f"Has skin after purchase: {has_after}")
        
        logger.info(f"Skin purchased: {skin_name}")

        return jsonify({'success': True}), 200
    except Exception as e:
        logger.error(f"API /buy-skin error: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500

@flask_app.route('/api/webapp/ny-event', methods=['GET'])
def api_ny_event():
    """🎄 Новорічна драбина для веб-застосунку: сніжинки і стан сходинок."""
    try:
        user_id = webapp_user_id()
        if not user_id:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401
        event = christmas_event()
        if not event:
            return jsonify({'success': True, 'data': {'active': False}}), 200
        flakes, tiers = ny_ladder_state(user_id, event)
        lang = i18n.get_lang(user_id)
        for t in tiers:
            t['label'] = i18n.translate(t['label'], lang)
        return jsonify({'success': True, 'data': {'active': True, 'flakes': flakes, 'tiers': tiers}}), 200
    except Exception as e:
        logger.error(f"API /ny-event error: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@flask_app.route('/api/webapp/ny-claim', methods=['POST'])
def api_ny_claim():
    """🎁 Забрати всі досягнуті сходинки новорічної драбини (скіни, монети, предмети)."""
    try:
        user_id = webapp_user_id()
        if not user_id:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401
        data = request.get_json(silent=True) or {}
        chat_id = int(data.get('chat_id') or -1)
        event = christmas_event()
        if not event:
            return jsonify({'success': False, 'message': '❄️ Новорічний івент уже закінчився.'}), 400
        got = ny_claim(user_id, chat_id, event)
        lang = i18n.get_lang(user_id)
        logger.info(f"WebApp ny-claim: user_id={user_id}, chat_id={chat_id}, got={got}")
        return jsonify({'success': True, 'got': [i18n.translate(g, lang) for g in got]}), 200
    except Exception as e:
        logger.error(f"API /ny-claim error: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@flask_app.route('/api/webapp/equip-skin', methods=['POST'])
def api_equip_skin():
    """Одягнути скін"""
    try:
        # ВАЛІДАЦІЯ
        init_data = request.headers.get('X-Telegram-Init-Data', '')
        if not init_data:
            init_data = request.args.get('initData', '')
        user_data = validate_telegram_init_data(init_data)

        data = request.get_json()
        if not user_data:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401
        user_id = user_data.get('id')
        skin_name = data.get('skin_name')
        chat_id = data.get('chat_id')

        # Fix chat_id - use -1 if 0, None, or missing
        if not chat_id or chat_id == 0:
            chat_id = -1
        
        logger.info(f"Equip skin: user_id={user_id}, chat_id={chat_id}, skin_name={skin_name}")

        if not user_id or not skin_name:
            return jsonify({'success': False, 'message': 'Missing parameters'}), 400

        # Get skin
        skin = get_skin_by_name(skin_name)

        if not skin:
            return jsonify({'success': False, 'message': 'Skin not found'}), 404

        # Check if has - use correct chat_id
        has = has_skin(user_id, chat_id, skin['id'])
        logger.info(f"Has skin {skin_name}: {has}")
        
        if not has:
            return jsonify({'success': False, 'message': 'You do not own this skin'}), 400

        # Equip
        equip_skin(user_id, chat_id, skin['id'])
        logger.info(f"Skin equipped: {skin_name}")

        return jsonify({'success': True}), 200
    except Exception as e:
        logger.error(f"API /equip-skin error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


# ============================================
# CRYPTO API ENDPOINTS
# ============================================

@flask_app.route('/api/webapp/crypto-info', methods=['GET'])
def api_crypto_info():
    """Get crypto balance and info"""
    try:
        user_id = int(request.args.get('user_id', 0))
        chat_id = int(request.args.get('chat_id', 0))
        
        if not user_id:
            return jsonify({'success': False, 'message': 'User ID required'}), 400
        
        crypto_info = get_conversion_info(user_id, chat_id)
        
        return jsonify({
            'success': True,
            'data': crypto_info or {
                'game_coins': 0,
                'crypto_coins': 0,
                'total_converted': 0,
                'last_withdrawal': 0
            }
        }), 200
    except Exception as e:
        logger.error(f"API /crypto-info error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@flask_app.route('/api/webapp/convert', methods=['POST'])
def api_convert():
    """Convert game coins to crypto"""
    try:
        # ВАЛІДАЦІЯ
        init_data = request.headers.get('X-Telegram-Init-Data', '')
        if not init_data:
            init_data = request.args.get('initData', '')
        user_data = validate_telegram_init_data(init_data)

        data = request.get_json()
        if not user_data:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401
        user_id = user_data.get('id')
        chat_id = data.get('chat_id', 0)
        amount = int(data.get('amount', 0))
        
        if not user_id or not amount:
            return jsonify({'success': False, 'message': 'Missing parameters'}), 400
        
        # Fix chat_id
        if not chat_id or chat_id == 0:
            chat_id = -1
        
        logger.info(f"Convert request: user_id={user_id}, amount={amount}")
        
        # Convert
        result = convert_game_to_crypto(user_id, chat_id, amount)
        
        if result['success']:
            logger.info(f"Conversion successful: {amount} → {result['crypto_received']} CRYPTO")
            return jsonify({'success': True, 'data': result}), 200
        else:
            return jsonify({'success': False, 'message': result['message']}), 400
    except Exception as e:
        logger.error(f"API /convert error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@flask_app.route('/api/webapp/withdraw', methods=['POST'])
def api_withdraw():
    """Create withdrawal request"""
    try:
        # ВАЛІДАЦІЯ
        init_data = request.headers.get('X-Telegram-Init-Data', '')
        if not init_data:
            init_data = request.args.get('initData', '')
        user_data = validate_telegram_init_data(init_data)

        data = request.get_json()
        if not user_data:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401
        user_id = user_data.get('id')
        chat_id = data.get('chat_id', 0)
        amount = int(data.get('amount', 0))
        wallet_address = data.get('wallet_address', '')
        
        if not user_id or not amount or not wallet_address:
            return jsonify({'success': False, 'message': 'Missing parameters'}), 400
        
        # Fix chat_id
        if not chat_id or chat_id == 0:
            chat_id = -1
        
        # Check crypto balance
        crypto_balance = get_crypto_balance(user_id, chat_id)
        
        if crypto_balance < amount:
            return jsonify({'success': False, 'message': f'Недостатньо CRYPTO. Баланс: {crypto_balance}'}), 400
        
        # Record transaction in database
        record_crypto_transaction(
            user_id=user_id,
            chat_id=chat_id,
            tx_type='withdraw',
            amount=amount,
            wallet_address=wallet_address
        )
        
        logger.info(f"Withdrawal request recorded: user_id={user_id}, amount={amount}, wallet={wallet_address}")
        
        # Deduct from balance
        conn = get_connection()
        if conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE user_currencies 
                SET crypto_coins = crypto_coins - %s, last_withdrawal = %s
                WHERE user_id = %s AND chat_id = %s
            ''', (amount, int(time.time()), user_id, chat_id))
            conn.commit()
            cursor.close()
            conn.close()
        
        # TODO: In Phase 3, integrate with TON SDK to actually send tokens
        # For now, withdrawal is recorded and will be processed manually
        
        return jsonify({
            'success': True,
            'message': 'Withdrawal request created',
            'data': {
                'amount': amount,
                'wallet': wallet_address,
                'status': 'pending',
                'note': 'Withdrawal will be processed within 24 hours'
            }
        }), 200
    except Exception as e:
        logger.error(f"API /withdraw error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@flask_app.route('/api/webapp/transactions', methods=['GET'])
def api_get_transactions():
    """Get user transaction history"""
    try:
        user_id = int(request.args.get('user_id', 0))
        chat_id = int(request.args.get('chat_id', 0))
        limit = int(request.args.get('limit', 20))
        
        if not user_id:
            return jsonify({'success': False, 'message': 'User ID required'}), 400
        
        transactions = get_user_transactions(user_id, chat_id, limit)
        
        return jsonify({
            'success': True,
            'data': transactions
        }), 200
    except Exception as e:
        logger.error(f"API /transactions error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@flask_app.route('/api/webapp/use-item', methods=['POST'])
def api_use_item():
    """Використати предмет"""
    try:
        # ВАЛІДАЦІЯ
        init_data = request.headers.get('X-Telegram-Init-Data', '')
        if not init_data:
            init_data = request.args.get('initData', '')
        user_data = validate_telegram_init_data(init_data)

        data = request.get_json()
        if not user_data:
            return jsonify({'success': False, 'message': 'Відкрий застосунок через Telegram'}), 401
        user_id = user_data.get('id')
        item_id = data.get('item_id')
        chat_id = data.get('chat_id')

        # Fix chat_id - use -1 if 0, None, or missing
        if not chat_id or chat_id == 0:
            chat_id = -1

        logger.info(f"Use item: user_id={user_id}, chat_id={chat_id}, item_id={item_id}")

        if not user_id or not item_id:
            return jsonify({'success': False, 'message': 'Missing parameters'}), 400

        # ⚡ Енергетик: кожен одразу годує хряка (кількість — quantity)
        if str(item_id).lower() == ENERGY_ITEM:
            try:
                qty = int(data.get('quantity') or 1)
            except (TypeError, ValueError):
                qty = 0
            if qty < 1 or qty > FEED_BULK_MAX:
                return jsonify({'success': False, 'message': f'Кількість має бути від 1 до {FEED_BULK_MAX}'}), 400
            bres, berror = feed_bulk(user_id, chat_id, energy=qty)
            if berror:
                return jsonify({'success': False, 'message': i18n.translate(berror, i18n.get_lang(user_id))}), 400
            return jsonify({'success': True, 'fed': bres['fed'], 'energy_used': bres['energy_used'],
                            'energy_left': bres['energy_left'],
                            'change': bres['new_weight'] - bres['old_weight']}), 200

        # Check if user has the item
        if not has_item(user_id, chat_id, item_id):
            return jsonify({'success': False, 'message': 'Item not found in inventory'}), 400

        # Get item
        item = get_item(item_id)
        if not item:
            return jsonify({'success': False, 'message': 'Item not found'}), 404

        # Use item - handle each type
        if item_id == 'energy':
            # Remove feed cooldown
            hryak = get_hryak(user_id, chat_id)
            if hryak:
                hryak['last_feed'] = 0
                save_hryak_to_db(f"{chat_id}_{user_id}", hryak)
                logger.info(f"Energy used: removed feed cooldown")
            else:
                return jsonify({'success': False, 'message': 'No hryak'}), 400
        elif item_id == 'spermobak':
            # Remove trachen/breed cooldown
            from db import get_connection
            import time as time_module
            conn = get_connection()
            if conn:
                cursor = conn.cursor()
                old_time = int(time_module.time()) - 86400
                cursor.execute('''
                    UPDATE trachenzebiten
                    SET created_at = %s
                    WHERE user_id = %s AND chat_id = %s
                    AND id = (
                        SELECT id FROM trachenzebiten
                        WHERE user_id = %s AND chat_id = %s
                        ORDER BY id DESC LIMIT 1
                    )
                ''', (old_time, user_id, chat_id, user_id, chat_id))
                affected = cursor.rowcount
                conn.commit()
                cursor.close()
                conn.close()
                logger.info(f"Spermobak used: affected {affected} rows")
            else:
                return jsonify({'success': False, 'message': 'DB error'}), 500
        elif item_id == 'pastors_milk':
            # Remove child train cooldown
            from db import get_connection
            import time as time_module
            conn = get_connection()
            if conn:
                cursor = conn.cursor()
                old_time = int(time_module.time()) - 86400
                cursor.execute('''
                    UPDATE hryak_genes
                    SET last_train = %s
                    WHERE user_id = %s
                ''', (old_time, user_id))
                affected = cursor.rowcount
                conn.commit()
                cursor.close()
                conn.close()
                logger.info(f"Pastors milk used: affected {affected} rows")
            else:
                return jsonify({'success': False, 'message': 'DB error'}), 500
        elif item_id == 'vitamins':
            # Weight bonus
            hryak = get_hryak(user_id, chat_id)
            if hryak:
                hryak['weight'] += item['effect_value']
                save_hryak_to_db(f"{chat_id}_{user_id}", hryak)
            else:
                return jsonify({'success': False, 'message': 'No hryak'}), 400
        elif item_id in BUFF_ITEMS:
            buff, value, duration, _ = BUFF_ITEMS[item_id]
            set_buff(user_id, chat_id, buff, value, duration)

        # Remove item
        remove_from_inventory(user_id, chat_id, item_id, 1)
        logger.info(f"Item used: {item_id}")

        return jsonify({'success': True}), 200
    except Exception as e:
        logger.error(f"API /use-item error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@flask_app.route('/api/webapp/execute', methods=['POST'])
def api_execute_command():
    """Виконати команду з Web App"""
    try:
        # ВАЛІДАЦІЯ — ВИМАГАЄМО initData для execute!
        init_data = request.headers.get('X-Telegram-Init-Data', '')
        if not init_data:
            init_data = request.args.get('initData', '')
        user_data = validate_telegram_init_data(init_data)

        if not user_data:
            return jsonify({'success': False, 'message': 'Invalid or missing Telegram initData'}), 401

        data = request.get_json()
        user_id = user_data.get('id')
        chat_id = data.get('chat_id')
        command = data.get('command')
        
        logger.info(f"WebApp execute: user_id={user_id}, chat_id={chat_id}, command={command}")
        
        if not user_id or not command:
            return jsonify({'success': False, 'message': 'Missing user_id or command'}), 400
        
        # Create a fake message object for command handlers
        class FakeMessage:
            def __init__(self, user_id, chat_id, text):
                self.from_user = type('obj', (object,), {'id': user_id, 'username': 'webapp'})
                self.chat = type('obj', (object,), {'id': chat_id})
                self.text = text
                self.message_id = 0
            
            def reply_to(self, text, **kwargs):
                # Just log the response
                logger.info(f"WebApp command response: {text}")
                return text
        
        fake_message = FakeMessage(user_id, chat_id, f'/{command}')

        handlers = {
            'grow': grow_hryak, 'daily': daily_cmd, 'quests': quests_cmd,
            'achievements': achievements_cmd, 'menu': menu_cmd, 'help': help_cmd,
            'boss': boss_cmd, 'boss_attack': boss_attack_webapp, 'week': week_cmd,
        }
        handler = handlers.get(command)
        if not handler:
            return jsonify({'success': False, 'message': f'Команда не підтримується: {command}'}), 400

        # Виконуємо команду й забираємо її відповідь, щоб показати у веб-застосунку
        _webapp_capture.buf = []
        _webapp_capture.chat_id = chat_id
        try:
            handler(fake_message)
            replies = list(_webapp_capture.buf)
        finally:
            _webapp_capture.buf = None
        lang = i18n.get_lang(user_id)
        text = '\n\n'.join(i18n.translate(r, lang) for r in replies if r)
        import re as _re
        text = _re.sub(r'\*\*|`|__', '', text).replace('\\_', '_').strip()
        return jsonify({'success': True, 'message': text or 'Готово'})
            
    except Exception as e:
        logger.error(f"API /execute error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

# Перехоплення відповідей команд, запущених з веб-застосунку (лише в потоці запиту)
_webapp_capture = threading.local()
_send_message_before_capture = bot.send_message


def _send_message_with_capture(chat_id, text, *args, **kwargs):
    buf = getattr(_webapp_capture, 'buf', None)
    # Перехоплюємо лише відповідь у той самий чат; оголошення в інші чати (бос тощо) йдуть як звичайно
    if buf is not None and str(chat_id) == str(getattr(_webapp_capture, 'chat_id', chat_id)):
        buf.append(str(text))
        from types import SimpleNamespace
        return SimpleNamespace(message_id=0, chat=SimpleNamespace(id=chat_id), text=text)
    return _send_message_before_capture(chat_id, text, *args, **kwargs)


bot.send_message = _send_message_with_capture


def run_flask():
    """Запускає Flask сервер на порту Render"""
    port = int(os.environ.get('PORT', 10000))
    flask_app.run(host='0.0.0.0', port=port, debug=False, threaded=True)

# Запускаємо Flask в окремому потоці
flask_thread = Thread(target=run_flask, daemon=True)
flask_thread.start()
logger.info(f"✅ Flask сервер запущено на порту {os.environ.get('PORT', 10000)}")

# ============================================
# KEEP-ALIVE: Періодичний ping для Render
# ============================================
def keep_alive():
    """Періодично робить запити щоб Render не присипав бота"""
    import urllib.request
    import urllib.error
    
    # Отримуємо URL з Render (пріоритети)
    render_url = os.environ.get('RENDER_EXTERNAL_URL', '')
    
    # Якщо не знайдено, пробуємо сформувати з INTERNAL_PORT
    if not render_url:
        port = os.environ.get('PORT', '10000')
        render_url = f'http://0.0.0.0:{port}'
    
    logger.info(f"🌍 Render URL: {render_url}")
    logger.info(f"🔄 Keep-alive увімкнено (інтервал 2 хв)")
    
    ping_count = 0
    while True:
        try:
            # Робимо запит кожні 2 хвилини (менше ніж 5 хв таймаут Render)
            time.sleep(120)  # 2 хвилини
            ping_count += 1
            
            # Пробуємо різні ендпоінти
            endpoints = ['/ping', '/health', '/api/status']
            for endpoint in endpoints:
                try:
                    url = f"{render_url}{endpoint}"
                    req = urllib.request.Request(url, headers={'User-Agent': 'Render-KeepAlive/1.0'})
                    response = urllib.request.urlopen(req, timeout=5)
                    logger.info(f"💓 Keep-alive #{ping_count}: {endpoint} ✓ ({response.status})")
                    break
                except Exception as e:
                    logger.debug(f"⚠️ {endpoint} помилка: {e}")
                    continue
                    
        except Exception as e:
            logger.error(f"❌ Keep-alive помилка: {e}")

# Запускаємо keep-alive в окремому потоці
keep_alive_thread = Thread(target=keep_alive, daemon=True)
keep_alive_thread.start()

# ============================================
# АДМІН ПАНЕЛЬ - ТІЛЬКИ ДЛЯ ТЕБЕ
# ============================================

# Тестова команда для перевірки чи працюють команди
@bot.message_handler(commands=['test_admin'])
def test_admin_cmd(message):
    """Тест адмін команди"""
    logger.info(f"🧪 TEST ADMIN COMMAND called by {message.from_user.id}")
    logger.info(f"ADMIN_ID={ADMIN_ID}, is_admin={is_admin(message.from_user.id)}")
    
    if not is_admin(message.from_user.id):
        bot.reply_to(message, "❌ Доступ заборонено! Тільки адмін.")
        return
    
    bot.reply_to(message, f"✅ TEST OK!\nADMIN_ID={ADMIN_ID}\nYour ID={message.from_user.id}\nIs Admin={is_admin(message.from_user.id)}")


@bot.message_handler(commands=['admin_weight'])
def admin_set_weight(message):
    """Змінити вагу хряка користувача"""
    try:
        # Перевірка адміна
        if not is_admin(message.from_user.id):
            bot.reply_to(message, "❌ Доступ заборонено! Тільки адмін.")
            return
        
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /admin_weight <user_id> <вага>")
            return
        
        user_id = int(parts[1])
        new_weight = int(round(float(parts[2].replace(',', '.'))))
        
        hryak = get_hryak(user_id, message.chat.id)
        if not hryak:
            bot.reply_to(message, f"❌ У користувача {user_id} немає хряка!")
            return
        
        old_weight = hryak['weight']
        hryak['weight'] = new_weight
        save_hryak(hryak)
        
        bot.reply_to(message, f"""✅ Вагу змінено!

Користувач: {user_id}
Стара вага: {old_weight} кг
Нова вага: {new_weight} кг""")
    except Exception as e:
        logger.error(f"❌ Помилка /admin_weight: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['admin_addweight'])
def admin_add_weight(message):
    """Додати вагу хряку"""
    try:
        if not is_admin(message.from_user.id):
            bot.reply_to(message, "❌ Доступ заборонено! Тільки адмін.")
            return
        
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /admin_addweight <user_id> <кг>")
            return
        
        user_id = int(parts[1])
        # Вага зберігається цілими кг, тож 14.88 округлюємо до 15
        add_kg = int(round(float(parts[2].replace(',', '.'))))
        
        hryak = get_hryak(user_id, message.chat.id)
        if not hryak:
            bot.reply_to(message, f"❌ У користувача {user_id} немає хряка!")
            return
        
        old_weight = hryak['weight']
        hryak['weight'] += add_kg
        save_hryak(hryak)
        
        bot.reply_to(message, f"""✅ Додано вагу!

Користувач: {user_id}
Було: {old_weight} кг
Додано: +{add_kg} кг
Стало: {hryak['weight']} кг""")
    except Exception as e:
        logger.error(f"❌ Помилка /admin_addweight: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['admin_addcoins'])
def admin_add_coins(message):
    """Додати монети користувачу"""
    try:
        if not is_admin(message.from_user.id):
            bot.reply_to(message, "❌ Доступ заборонено! Тільки адмін.")
            return
        
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /admin_addcoins <user_id> <сума>")
            return
        
        user_id = int(parts[1])
        amount = int(parts[2])
        
        currency = get_user_currency(user_id, message.chat.id)
        old_coins = currency.get('coins', 0)
        
        update_user_currency(user_id, message.chat.id, coins=old_coins + amount)
        
        bot.reply_to(message, f"""✅ Додано монети!

Користувач: {user_id}
Було: {old_coins} монет
Додано: +{amount} монет
Стало: {old_coins + amount} монет""")
    except Exception as e:
        logger.error(f"❌ Помилка /admin_addcoins: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['admin_addxp'])
def admin_add_xp(message):
    """Додати XP користувачу"""
    try:
        if not is_admin(message.from_user.id):
            bot.reply_to(message, "❌ Доступ заборонено! Тільки адмін.")
            return
        
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /admin_addxp <user_id> <сума>")
            return
        
        user_id = int(parts[1])
        amount = int(parts[2])
        
        currency = get_user_currency(user_id, message.chat.id)
        old_xp = currency.get('xp', 0)
        
        update_user_currency(user_id, message.chat.id, xp=old_xp + amount)
        
        bot.reply_to(message, f"""✅ Додано XP!

Користувач: {user_id}
Було: {old_xp} XP
Додано: +{amount} XP
Стало: {old_xp + amount} XP""")
    except Exception as e:
        logger.error(f"❌ Помилка /admin_addxp: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['admin_additem'])
def admin_add_item(message):
    """Додати предмет користувачу"""
    try:
        if not is_admin(message.from_user.id):
            bot.reply_to(message, "❌ Доступ заборонено! Тільки адмін.")
            return
        
        parts = message.text.split()
        if len(parts) < 4:
            bot.reply_to(message, "❌ Використання: /admin_additem <user_id> <предмет> <кількість>")
            return
        
        user_id = int(parts[1])
        item_name = parts[2]
        quantity = int(parts[3])
        
        add_item_to_user(user_id, message.chat.id, 'item', item_name, 'legendary', 'power', 100, quantity)
        
        bot.reply_to(message, f"""✅ Додано предмет!

Користувач: {user_id}
Предмет: {item_name}
Кількість: x{quantity}""")
    except Exception as e:
        logger.error(f"❌ Помилка /admin_additem: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")



@bot.message_handler(commands=['economy'])
def economy_cmd(message):
    """Звіт для адміна бота: звідки монети приходять і куди йдуть."""
    try:
        if not is_admin(message.from_user.id):
            bot.reply_to(message, "❌ Лише для адміна бота.")
            return
        day_rows, week_rows, (held, wallets) = _db.coin_flow_report(7)
        if not week_rows:
            bot.reply_to(message, "📊 Ще немає даних: облік почався з цього оновлення.")
            return

        def block(rows):
            out, ti, ts = [], 0, 0
            for src_name, issued, spent, n in rows[:12]:
                issued, spent = int(issued or 0), int(spent or 0)
                ti += issued
                ts += spent
                out.append(f"{no_translate(src_name)}: +{issued} / -{spent} ({n})")
            return out, ti, ts

        d_lines, d_in, d_out = block(day_rows)
        w_lines, w_in, w_out = block(week_rows)
        text = (f"📊 Економіка за сьогодні: видано {d_in}, витрачено {d_out}\n" + "\n".join(d_lines) +
                f"\n\n📅 За 7 днів: видано {w_in}, витрачено {w_out}\n" + "\n".join(w_lines) +
                f"\n\n💰 Монет у гравців зараз: {held} ({wallets})")
        bot.reply_to(message, text)
    except Exception as e:
        logger.error(f"❌ /economy: {e}", exc_info=True)
        bot.reply_to(message, "❌ Не вдалося зібрати звіт.")


@bot.message_handler(commands=['admin_stats'])
def admin_stats(message):
    """Статистика бота"""
    try:
        if not is_admin(message.from_user.id):
            bot.reply_to(message, "❌ Доступ заборонено! Тільки адмін.")
            return
        
        # Рахуємо користувачів
        total_users = len(stats_data)
        total_hryaky = len(hryaky_data)
        
        text = f"""📊 СТАТИСТИКА БОТА

👥 Всього користувачів: {total_users}
🐷 Всього хряків: {total_hryaky}

**Адмін:**
Твій ID: {message.from_user.id}
ADMIN_ID: {ADMIN_ID}"""
        
        bot.reply_to(message, text)
    except Exception as e:
        logger.error(f"❌ Помилка /admin_stats: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@bot.message_handler(commands=['admin_help'])
def admin_help(message):
    """Допомога по адмін командам"""
    try:
        # Детальне логування
        user_id = message.from_user.id
        admin_id = ADMIN_ID
        
        logger.info(f"🛡️ Admin command: user_id={user_id}, ADMIN_ID={admin_id}")
        logger.info(f"is_admin check: {user_id} == {admin_id} = {user_id == admin_id}")
        
        # Перевірка адміна всередині функції
        if user_id != admin_id:
            logger.warning(f"❌ ACCESS DENIED: user {user_id} != admin {admin_id}")
            bot.reply_to(message, f"❌ Доступ заборонено! Тільки адмін.\n\nВаш ID: {user_id}\nAdmin ID: {admin_id}")
            return
        
        logger.info(f"✅ ACCESS GRANTED: user {user_id} == admin {admin_id}")
        
        text = f"""🛡️ АДМІН КОМАНДИ

**Хряки:**
/admin_weight <user_id> <вага> - змінити вагу
/admin_addweight <user_id> <кг> - додати вагу

**Валюта:**
/admin_addcoins <user_id> <сума> - додати монети
/admin_addxp <user_id> <сума> - додати XP

**Предмети:**
/admin_additem <user_id> <предмет> <кількість> - додати предмет

**Інше:**
/admin_stats - статистика бота
/admin_help - ця довідка

**Твій ID:** {user_id}
**ADMIN_ID:** {admin_id}"""
        
        bot.reply_to(message, text)
    except Exception as e:
        logger.error(f"❌ Помилка /admin_help: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# ============================================
# НОВІ АДМІН КОМАНДИ - РОЗШИРЕНІ
# ============================================

@admin_only
@bot.message_handler(commands=['admin_removecoins'])
def admin_remove_coins(message):
    """Відняти монети у гравця"""
    try:
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /admin_removecoins <user_id> <сума>")
            return
        
        user_id = int(parts[1])
        amount = int(parts[2])
        
        if amount <= 0:
            bot.reply_to(message, "❌ Сума має бути додатною!")
            return
        
        currency = get_user_currency(user_id, message.chat.id)
        old_coins = currency.get('coins', 0)
        
        if old_coins < amount:
            bot.reply_to(message, f"❌ У гравця недостатньо монет! Є: {old_coins}")
            return
        
        new_coins = old_coins - amount
        update_user_currency(user_id, message.chat.id, coins=new_coins)
        
        bot.reply_to(message, f"""✅ Віднято монети!

Гравець: {user_id}
Було: {old_coins} монет
Віднято: -{amount} монет
Стало: {new_coins} монет""")
    except Exception as e:
        logger.error(f"❌ Помилка /admin_removecoins: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@admin_only
@bot.message_handler(commands=['admin_removexp'])
def admin_remove_xp(message):
    """Відняти XP у гравця"""
    try:
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /admin_removexp <user_id> <сума>")
            return
        
        user_id = int(parts[1])
        amount = int(parts[2])
        
        if amount <= 0:
            bot.reply_to(message, "❌ Сума має бути додатною!")
            return
        
        currency = get_user_currency(user_id, message.chat.id)
        old_xp = currency.get('xp', 0)
        
        if old_xp < amount:
            bot.reply_to(message, f"❌ У гравця недостатньо XP! Є: {old_xp}")
            return
        
        new_xp = old_xp - amount
        update_user_currency(user_id, message.chat.id, xp=new_xp)
        
        bot.reply_to(message, f"""✅ Віднято XP!

Гравець: {user_id}
Було: {old_xp} XP
Віднято: -{amount} XP
Стало: {new_xp} XP""")
    except Exception as e:
        logger.error(f"❌ Помилка /admin_removexp: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@admin_only
@bot.message_handler(commands=['admin_removeweight'])
def admin_remove_weight(message):
    """Відняти вагу хряка"""
    try:
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /admin_removeweight <user_id> <кг>")
            return
        
        user_id = int(parts[1])
        # Вага зберігається цілими кг, тож 14.88 округлюємо до 15
        remove_kg = int(round(float(parts[2].replace(',', '.'))))
        
        if remove_kg <= 0:
            bot.reply_to(message, "❌ Кількість має бути додатною!")
            return
        
        hryak = get_hryak(user_id, message.chat.id)
        if not hryak:
            bot.reply_to(message, f"❌ У гравця {user_id} немає хряка!")
            return
        
        old_weight = hryak['weight']
        new_weight = max(1, old_weight - remove_kg)
        hryak['weight'] = new_weight
        save_hryak(hryak)
        
        bot.reply_to(message, f"""✅ Віднято вагу!

Гравець: {user_id}
Було: {old_weight} кг
Віднято: -{remove_kg} кг
Стало: {new_weight} кг""")
    except Exception as e:
        logger.error(f"❌ Помилка /admin_removeweight: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@admin_only
@bot.message_handler(commands=['admin_removeitem'])
def admin_remove_item(message):
    """Видалити предмет у гравця"""
    try:
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /admin_removeitem <user_id> <предмет> [кількість]")
            return
        
        user_id = int(parts[1])
        item_name = parts[2]
        quantity = int(parts[3]) if len(parts) > 3 else 1
        
        if quantity <= 0:
            bot.reply_to(message, "❌ Кількість має бути додатною!")
            return
        
        chat_id = message.chat.id
        from db import remove_user_item
        if remove_user_item(user_id, chat_id, item_name, quantity):
            bot.reply_to(message, f"""✅ Видалено предмет!

Гравець: {user_id}
Предмет: {item_name}
Кількість: -{quantity}""")
        else:
            bot.reply_to(message, f"❌ У гравця немає предмета '{item_name}'!")
    except Exception as e:
        logger.error(f"❌ Помилка /admin_removeitem: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@admin_only
@bot.message_handler(commands=['admin_clearinventory'])
def admin_clear_inventory(message):
    """Очистити інвентар гравця"""
    try:
        parts = message.text.split()
        if len(parts) < 2:
            bot.reply_to(message, "❌ Використання: /admin_clearinventory <user_id>")
            return
        
        user_id = int(parts[1])
        chat_id = message.chat.id
        
        from db import get_user_items, remove_user_item
        items = get_user_items(user_id, chat_id)
        
        if not items:
            bot.reply_to(message, f"✅ Інвентар гравця {user_id} і так пустий!")
            return
        
        removed_count = 0
        for item in items:
            if remove_user_item(user_id, chat_id, item['item_name'], item['quantity']):
                removed_count += 1
        
        bot.reply_to(message, f"""✅ Інвентар очищено!

Гравець: {user_id}
Видалено предметів: {removed_count}""")
    except Exception as e:
        logger.error(f"❌ Помилка /admin_clearinventory: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@admin_only
@bot.message_handler(commands=['admin_addskin'])
def admin_add_skin(message):
    """Додати скін гравцю"""
    try:
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /admin_addskin <user_id> <скін>")
            return
        
        user_id = int(parts[1])
        skin_name = parts[2]
        chat_id = message.chat.id
        
        from db import get_skin_by_name, buy_skin
        skin = get_skin_by_name(skin_name)
        
        if not skin:
            bot.reply_to(message, f"❌ Скін '{skin_name}' не знайдено!")
            return
        
        if buy_skin(user_id, chat_id, skin['id']):
            bot.reply_to(message, f"""✅ Додано скін!

Гравець: {user_id}
Скін: {skin['display_name']}
ID скіну: {skin['id']}""")
        else:
            bot.reply_to(message, "❌ Помилка додавання скіну!")
    except Exception as e:
        logger.error(f"❌ Помилка /admin_addskin: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@admin_only
@bot.message_handler(commands=['admin_removeskin'])
def admin_remove_skin(message):
    """Видалити скін у гравця"""
    try:
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /admin_removeskin <user_id> <скін>")
            return
        
        user_id = int(parts[1])
        skin_name = parts[2]
        chat_id = message.chat.id
        
        from db import get_skin_by_name, get_connection
        skin = get_skin_by_name(skin_name)
        
        if not skin:
            bot.reply_to(message, f"❌ Скін '{skin_name}' не знайдено!")
            return
        
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            DELETE FROM user_skins
            WHERE user_id = %s AND chat_id = %s AND skin_id = %s
        ''', (user_id, chat_id, skin['id']))
        conn.commit()
        cursor.close()
        conn.close()
        
        bot.reply_to(message, f"""✅ Видалено скін!

Гравець: {user_id}
Скін: {skin['display_name']}""")
    except Exception as e:
        logger.error(f"❌ Помилка /admin_removeskin: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@admin_only
@bot.message_handler(commands=['admin_addguildcoins'])
def admin_add_guild_coins(message):
    """Додати монети гільдії"""
    try:
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /admin_addguildcoins <guild_id> <сума>")
            return
        
        guild_id = int(parts[1])
        amount = int(parts[2])
        
        if amount <= 0:
            bot.reply_to(message, "❌ Сума має бути додатною!")
            return
        
        from db import get_guild, get_connection
        guild = get_guild(guild_id)
        
        if not guild:
            bot.reply_to(message, f"❌ Гільдія {guild_id} не знайдена!")
            return
        
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE guilds SET coins = coins + %s WHERE id = %s
        ''', (amount, guild_id))
        conn.commit()
        cursor.close()
        conn.close()
        
        bot.reply_to(message, f"""✅ Додано монети гільдії!

Гільдія: {guild['name']} (ID: {guild_id})
Додано: +{amount} монет
Було: {guild['coins']} монет
Стало: {guild['coins'] + amount} монет""")
    except Exception as e:
        logger.error(f"❌ Помилка /admin_addguildcoins: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@admin_only
@bot.message_handler(commands=['admin_removeguildcoins'])
def admin_remove_guild_coins(message):
    """Відняти монети гільдії"""
    try:
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /admin_removeguildcoins <guild_id> <сума>")
            return
        
        guild_id = int(parts[1])
        amount = int(parts[2])
        
        if amount <= 0:
            bot.reply_to(message, "❌ Сума має бути додатною!")
            return
        
        from db import get_guild, get_connection
        guild = get_guild(guild_id)
        
        if not guild:
            bot.reply_to(message, f"❌ Гільдія {guild_id} не знайдена!")
            return
        
        if guild['coins'] < amount:
            bot.reply_to(message, f"❌ У гільдії недостатньо монет! Є: {guild['coins']}")
            return
        
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE guilds SET coins = coins - %s WHERE id = %s
        ''', (amount, guild_id))
        conn.commit()
        cursor.close()
        conn.close()
        
        bot.reply_to(message, f"""✅ Віднято монети гільдії!

Гільдія: {guild['name']} (ID: {guild_id})
Віднято: -{amount} монет
Було: {guild['coins']} монет
Стало: {guild['coins'] - amount} монет""")
    except Exception as e:
        logger.error(f"❌ Помилка /admin_removeguildcoins: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


@admin_only
@bot.message_handler(commands=['admin_addguildxp'])
def admin_add_guild_xp(message):
    """Додати XP гільдії"""
    try:
        parts = message.text.split()
        if len(parts) < 3:
            bot.reply_to(message, "❌ Використання: /admin_addguildxp <guild_id> <сума>")
            return
        
        guild_id = int(parts[1])
        amount = int(parts[2])
        
        if amount <= 0:
            bot.reply_to(message, "❌ Сума має бути додатною!")
            return
        
        from db import get_guild, update_guild_xp
        guild = get_guild(guild_id)
        
        if not guild:
            bot.reply_to(message, f"❌ Гільдія {guild_id} не знайдена!")
            return
        
        update_guild_xp(guild_id, amount)
        
        bot.reply_to(message, f"""✅ Додано XP гільдії!

Гільдія: {guild['name']} (ID: {guild_id})
Додано: +{amount} XP
Було: {guild['xp']} XP
Стало: {guild['xp'] + amount} XP""")
    except Exception as e:
        logger.error(f"❌ Помилка /admin_addguildxp: {e}", exc_info=True)
        bot.reply_to(message, f"❌ Помилка: {e}")


# Реєстрація handler'ів (всі залишаються в bot.py)
logger.info("📦 Handler'и зареєстровано в bot.py")

# ============================================
# ФОНОВІ ЗАДАЧІ (війни гільдій, новорічний івент)
# ============================================
import backup as _backup
BACKGROUND_JOBS = [end_wars_job, ny_gift_job, _backup.backup_job, season_job]  # викликаються раз на 10 хвилин


def start_background_jobs():
    """Один спільний планувальник на всі фонові задачі (замість окремих потоків)."""
    def loop():
        time.sleep(60)
        while True:
            for job in list(BACKGROUND_JOBS):
                try:
                    job()
                except Exception as e:
                    logger.error(f"❌ Фонова задача {getattr(job, '__name__', job)}: {e}", exc_info=True)
            time.sleep(600)

    Thread(target=loop, daemon=True).start()
    logger.info(f"✅ Фонові задачі запущено: {len(BACKGROUND_JOBS)}")


# Запускаємо бота з retry logic
# Які оновлення бот отримує від Telegram. pre_checkout_query потрібен для оплати зірками:
# без явного списку Telegram пам'ятає старий набір і може не слати його.
ALLOWED_UPDATES = ['message', 'edited_message', 'callback_query', 'inline_query', 'my_chat_member',
                   'pre_checkout_query']


def run_bot_with_retry():
    """Запускає бота з автоматичним перезапуском при помилках"""
    # 🐷 Свинячі гіфки: перевірка джерел і щоденна свиня
    pigs.start(bot, _pig_translate)
    Thread(target=visuals.warmup, daemon=True).start()  # 🖼 прогрів картинок + час малювання в лог

    # 🔔 Нагадування про годування хряка
    feed_reminders.start(bot, get_hryak, _set_thread_lang, cooldown=feed_cd_of)

    # ⚔️ Війни гільдій закінчуються самі; 🎄 подарунки новорічного івенту
    start_background_jobs()

    # Під час деплою Render шле SIGTERM старій копії: одразу зупиняємо polling,
    # щоб дві копії не забирали оновлення одна в одної (409) і натискання не губились.
    import signal

    def _on_sigterm(signum, frame):
        logger.info("🛑 SIGTERM: зупиняю polling перед вимкненням")
        try:
            bot.stop_polling()
        except Exception:
            pass
        os._exit(0)

    try:
        signal.signal(signal.SIGTERM, _on_sigterm)
    except Exception as e:
        logger.warning(f"⚠️ Не вдалося підписатися на SIGTERM: {e}")

    attempt = 0
    while True:
        attempt += 1
        try:
            logger.info(f"🤖 Запуск бота (спроба {attempt})...")
            # Polling не працює, поки в Telegram висить webhook (помилка 409), тому знімаємо його
            try:
                bot.remove_webhook()
                logger.info("✅ Webhook знято, працюємо через polling")
            except Exception as e:
                logger.warning(f"⚠️ Не вдалося зняти webhook: {e}")
            bot.polling(non_stop=True, interval=1, timeout=60, long_polling_timeout=50,
                        allowed_updates=ALLOWED_UPDATES)
            logger.warning("⚠️ Polling зупинився, перезапускаємо")
        except Exception as e:
            logger.error(f"❌ Помилка бота: {e}", exc_info=e)
        # Ніколи не виходимо з процесу: інакше Flask живий, а бот мовчить,
        # або процес падає і Render перезапускає його кілька хвилин.
        delay = min(60, 5 * attempt)
        logger.info(f"⏳ Перезапуск через {delay} сек...")
        time.sleep(delay)

# run_bot_with_retry() викликається в кінці файлу, щоб усі handler'и встигли зареєструватися


# ============================================
# INLINE МЕНЮ
# ============================================

@bot.inline_handler(lambda query: query.query.lower().strip() == '')
def query_main_menu(inline_query):
    """Головне inline меню - показує хряка користувача"""
    user_id = inline_query.from_user.id
    chat_type = inline_query.from_user.id

    hryak = get_hryak(user_id, chat_type)

    # Створюємо inline кнопки
    markup = types.InlineKeyboardMarkup(row_width=3)

    # Кнопки гри
    btn_grow = types.InlineKeyboardButton("🐷 Отримати хряка", switch_inline_query="grow")
    btn_feed = types.InlineKeyboardButton("🍽️ Нагодувати", switch_inline_query="feed")
    btn_my = types.InlineKeyboardButton("📊 Мій хряк", switch_inline_query="my")
    btn_name = types.InlineKeyboardButton("✏️ Ім'я", switch_inline_query="name")
    btn_top = types.InlineKeyboardButton("🏆 Топ чату", switch_inline_query="top")
    btn_globaltop = types.InlineKeyboardButton("🌍 Глоб топ", switch_inline_query="globaltop")

    # Кнопки дуелей
    btn_duel = types.InlineKeyboardButton("⚔️ Дуель", switch_inline_query="duel")
    btn_achievements = types.InlineKeyboardButton("🏅 Досягнення", switch_inline_query="achievements")

    # Кнопки розваг
    btn_pidor = types.InlineKeyboardButton("🎯 Підор", switch_inline_query="pidor")
    btn_roast = types.InlineKeyboardButton("🔥 Roast", switch_inline_query="roast")
    btn_fortune = types.InlineKeyboardButton("🔮 Передбачення", switch_inline_query="fortune")
    btn_rate = types.InlineKeyboardButton("⭐ Оцінка", switch_inline_query="rate")

    markup.add(btn_grow, btn_feed, btn_my)
    markup.add(btn_name, btn_top, btn_globaltop)
    markup.add(btn_duel, btn_achievements)
    markup.add(btn_pidor, btn_roast)
    markup.add(btn_fortune, btn_rate)

    if hryak:
        header = f"🐷 Твій хряк: {hryak['name']} ({hryak['weight']} кг)\n\n"
    else:
        header = "❌ У тебе немає хряка! Отримай командою /grow\n\n"

    # Головна кнопка з хряком
    results = []

    if hryak:
        # Додаємо хряка як перший результат
        hryak_markup = types.InlineKeyboardMarkup()
        hryak_markup.add(types.InlineKeyboardButton("⚔️ Виклик на дуель", callback_data=f"duel_accept_{user_id}_{hryak['weight']}"))

        results.append(
            types.InlineQueryResultArticle(
                id='hryak',
                title=f'🐗 {hryak["name"]} ({hryak["weight"]} кг)',
                description='Натисни щоб відправити в чат',
                thumbnail_url='https://cdn-icons-png.flaticon.com/512/1998/1998610.png',
                input_message_content=types.InputTextMessageContent(
                    f"""🐷 **{hryak['name']}**

⚖️ Вага: {hryak['weight']} кг
🏆 Максимальна: {hryak['max_weight']} кг
🍽️ Нагодовано: {hryak['feed_count']} разів

⚔️ Натисни кнопку щоб викликати на дуель!""",
                    parse_mode="Markdown"
                ),
                reply_markup=hryak_markup
            )
        )

    results.append(
        types.InlineQueryResultArticle(
            id='1',
            title='📜 Головне меню TRASH BOT',
            description='Всі основні команди бота',
            thumbnail_url='https://cdn-icons-png.flaticon.com/512/1998/1998610.png',
            input_message_content=types.InputTextMessageContent(
                f"{header}📋 **МЕНЮ КОМАНД:**\n\n"
                "Обери команду нижче 👇",
                parse_mode="Markdown"
            ),
            reply_markup=markup
        )
    )

    bot.answer_inline_query(inline_query.id, results, cache_time=30)


@bot.inline_handler(lambda query: query.query.lower().strip() == 'grow')
def query_grow_inline(inline_query):
    """Inline для /grow"""
    user_id = inline_query.from_user.id
    chat_type = inline_query.from_user.id
    
    hryak = get_hryak(user_id, chat_type)
    
    markup = types.InlineKeyboardMarkup()
    btn = types.InlineKeyboardButton("🔄 Оновити", switch_inline_query="my")
    markup.add(btn)
    
    if hryak:
        text = f"""🐷 **Вже маєш хряка!**

Ім'я: {hryak['name']}
Вага: {hryak['weight']} кг
Нагодовано: {hryak['feed_count']} разів

⏰ Годування доступне раз на 12 годин"""
    else:
        text = """🎉 **Отримай свого хряка!**

Напиши /grow в чаті щоб отримати першого хряка!

🐷 Вага: 1-20 кг (випадково)
🍽️ Годування: раз на 12 годин
⚔️ Дуелі: бийся з іншими!"""
    
    bot.answer_inline_query(inline_query.id, [
        types.InlineQueryResultArticle(
            id='1',
            title='🐷 Отримати хряка',
            description='Створити свого першого хряка',
            input_message_content=types.InputTextMessageContent(text, parse_mode="Markdown"),
            reply_markup=markup
        )
    ])


@bot.inline_handler(lambda query: query.query.lower().strip() == 'feed')
def query_feed_inline(inline_query):
    """Inline для /feed"""
    user_id = inline_query.from_user.id
    chat_type = inline_query.from_user.id
    
    hryak = get_hryak(user_id, chat_type)
    
    markup = types.InlineKeyboardMarkup()
    btn = types.InlineKeyboardButton("🔄 Оновити", switch_inline_query="feed")
    markup.add(btn)
    
    if not hryak:
        text = "❌ Спочатку отримай хряка командою /grow!"
    else:
        now = time.time()
        time_left = feed_cd_of(hryak) - (now - hryak['last_feed'])
        if time_left <= 0:
            text = f"""🍽️ **Можна годувати!**

Напиши /feed в чаті щоб нагодувати хряка!

🐷 {hryak['name']}
⚖️ Поточна вага: {hryak['weight']} кг"""
        else:
            hours = int(time_left / 3600)
            minutes = int((time_left % 3600) / 60)
            text = f"""⏳ **Ще рано!**

Залишилось: {hours} год {minutes} хв

🐷 {hryak['name']}
⚖️ Поточна вага: {hryak['weight']} кг"""
    
    bot.answer_inline_query(inline_query.id, [
        types.InlineQueryResultArticle(
            id='1',
            title='🍽️ Нагодувати хряка',
            description='Годування раз на 12 годин',
            input_message_content=types.InputTextMessageContent(text, parse_mode="Markdown"),
            reply_markup=markup
        )
    ])


@bot.inline_handler(lambda query: query.query.lower().strip() == 'my')
def query_my_inline(inline_query):
    """Inline для /my"""
    user_id = inline_query.from_user.id
    chat_type = inline_query.from_user.id
    
    hryak = get_hryak(user_id, chat_type)
    
    markup = types.InlineKeyboardMarkup()
    btn_duel = types.InlineKeyboardButton("⚔️ Виклик на дуель", switch_inline_query="duel")
    btn_name = types.InlineKeyboardButton("✏️ Змінити ім'я", switch_inline_query="name")
    markup.add(btn_duel, btn_name)
    
    if not hryak:
        text = "❌ У тебе немає хряка! Напиши /grow"
    else:
        now = time.time()
        time_left = feed_cd_of(hryak) - (now - hryak['last_feed'])
        if time_left <= 0:
            feed_status = "✅ Можна годувати!"
        else:
            hours = int(time_left / 3600)
            minutes = int((time_left % 3600) / 60)
            feed_status = f"⏳ Ще {hours} год {minutes} хв"
        
        text = f"""🐷 **{hryak['name']}**

⚖️ Вага: {hryak['weight']} кг
🏆 Максимальна: {hryak['max_weight']} кг
🍽️ Нагодовано: {hryak['feed_count']} разів
🕐 Годування: {feed_status}

⚔️ Натисни "Виклик на дуель" щоб створити виклик!"""
    
    bot.answer_inline_query(inline_query.id, [
        types.InlineQueryResultArticle(
            id='1',
            title='📊 Мій хряк',
            description='Інформація про твого хряка',
            input_message_content=types.InputTextMessageContent(text, parse_mode="Markdown"),
            reply_markup=markup
        )
    ])


@bot.inline_handler(lambda query: query.query.lower().strip() == 'top')
def query_top_inline(inline_query):
    """Inline для /hryaketop"""
    # Отримуємо з останнього чату де писав користувач
    chat_hryaky = []
    for key, hryak in hryaky_data.items():
        chat_hryaky.append(hryak)

    chat_hryaky.sort(key=lambda x: x['weight'], reverse=True)
    top_count = min(5, len(chat_hryaky))

    if not chat_hryaky:
        text = "📭 У цьому чаті ще немає хряків!"
    else:
        text = "🏆 **ТОП ХРЯКІВ ЧАТУ**\n\n"
        emojis = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"]
        for i, hryak in enumerate(chat_hryaky[:top_count]):
            emoji = emojis[i] if i < 5 else f"{i+1}."
            text += f"{emoji} {hryak['name']} - {hryak['weight']} кг\n"

    markup = types.InlineKeyboardMarkup()
    btn = types.InlineKeyboardButton("🔄 Оновити", switch_inline_query="top")
    markup.add(btn)

    bot.answer_inline_query(inline_query.id, [
        types.InlineQueryResultArticle(
            id='1',
            title='🏆 Топ хряків чату',
            description='Рейтинг хряків за вагою',
            input_message_content=types.InputTextMessageContent(text, parse_mode="Markdown"),
            reply_markup=markup
        )
    ])


@bot.inline_handler(lambda query: query.query.lower().strip() == 'globaltop')
def query_globaltop_inline(inline_query):
    """Inline для /globaltop"""
    # Отримуємо всіх хряків з БД
    all_hryaky = []
    from db import get_connection
    conn = get_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute('SELECT key FROM hryaky')
        rows = cursor.fetchall()
        for row in rows:
            key = row[0]
            hryak = get_hryak_from_db(key)
            if hryak:
                all_hryaky.append(hryak)
        cursor.close()
        conn.close()

    all_hryaky.sort(key=lambda x: x['weight'], reverse=True)
    top_count = min(5, len(all_hryaky))

    if not all_hryaky:
        text = "📭 Ще немає хряків ніде!"
    else:
        text = "🌍 **ГЛОБАЛЬНИЙ ТОП ХРЯКІВ**\n\n"
        emojis = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"]
        for i, hryak in enumerate(all_hryaky[:top_count]):
            emoji = emojis[i] if i < 5 else f"{i+1}."
            text += f"{emoji} {hryak['name']} - {hryak['weight']} кг\n"

    markup = types.InlineKeyboardMarkup()
    btn = types.InlineKeyboardButton("🔄 Оновити", switch_inline_query="globaltop")
    markup.add(btn)

    bot.answer_inline_query(inline_query.id, [
        types.InlineQueryResultArticle(
            id='1',
            title='🌍 Глобальний топ',
            description='Рейтинг хряків всіх чатів',
            input_message_content=types.InputTextMessageContent(text, parse_mode="Markdown"),
            reply_markup=markup
        )
    ])


@bot.inline_handler(lambda query: query.query.lower().strip() == 'achievements')
def query_achievements_inline(inline_query):
    """Inline для /achievements: чат тут невідомий, тож показуємо відкрите в будь-якому чаті."""
    user_id = inline_query.from_user.id
    try:
        if not _db.user_hryak_chats(user_id):
            text = "❌ Спочатку отримай хряка!"
        else:
            text = achievements_text(_db.get_achievements_all_chats(user_id))
    except Exception as e:
        logger.error(f"❌ inline achievements: {e}")
        text = "❌ Не вдалося показати досягнення, спробуй ще раз."

    bot.answer_inline_query(inline_query.id, [
        types.InlineQueryResultArticle(
            id='1',
            title='🏅 Досягнення',
            description='Твої відкриті досягнення',
            input_message_content=types.InputTextMessageContent(text, parse_mode="Markdown")
        )
    ], cache_time=5, is_personal=True)


@bot.inline_handler(lambda query: query.query.lower().strip() == 'pidor')
def query_pidor_inline(inline_query):
    """Inline для /pidor"""
    text = "🎯 **ХТО СЬОГОДНІ ПІДОР?**\n\nНапиши /pidor в чаті щоб дізнатися!"
    
    bot.answer_inline_query(inline_query.id, [
        types.InlineQueryResultArticle(
            id='1',
            title='🎯 Підор',
            description='Дізнатися хто сьогодні підор',
            input_message_content=types.InputTextMessageContent(text, parse_mode="Markdown")
        )
    ])


@bot.inline_handler(lambda query: query.query.lower().strip() == 'roast')
def query_roast_inline(inline_query):
    """Inline для /roast"""
    text = "🔥 **ЖОРСТКЕ ПРИНИЖЕННЯ**\n\nНапиши /roast в чаті!"
    
    bot.answer_inline_query(inline_query.id, [
        types.InlineQueryResultArticle(
            id='1',
            title='🔥 Roast',
            description='Жорстке приниження',
            input_message_content=types.InputTextMessageContent(text, parse_mode="Markdown")
        )
    ])


@bot.inline_handler(lambda query: query.query.lower().strip() == 'fortune')
def query_fortune_inline(inline_query):
    """Inline для /fortune"""
    text = "🔮 **ПЕРЕДБАЧЕННЯ**\n\nНапиши /fortune в чаті!"
    
    bot.answer_inline_query(inline_query.id, [
        types.InlineQueryResultArticle(
            id='1',
            title='🔮 Передбачення',
            description='Передбачення на день',
            input_message_content=types.InputTextMessageContent(text, parse_mode="Markdown")
        )
    ])


@bot.inline_handler(lambda query: query.query.lower().strip() == 'rate')
def query_rate_inline(inline_query):
    """Inline для /rate"""
    text = "⭐ **ОЦІНКА**\n\nНапиши /rate в чаті щоб отримати оцінку!"
    
    bot.answer_inline_query(inline_query.id, [
        types.InlineQueryResultArticle(
            id='1',
            title='⭐ Оцінка',
            description='Оцінка від бота',
            input_message_content=types.InputTextMessageContent(text, parse_mode="Markdown")
        )
    ])


@bot.inline_handler(lambda query: query.query.lower().strip() == 'name')
def query_name_inline(inline_query):
    """Inline для зміни імені"""
    text = "✏️ **ЗМІНИТИ ІМ'Я ХРЯКА**\n\nНапиши /name НовеІм'я в чаті!"
    
    bot.answer_inline_query(inline_query.id, [
        types.InlineQueryResultArticle(
            id='1',
            title='✏️ Змінити ім\'я',
            description='Змінити ім\'я хряка',
            input_message_content=types.InputTextMessageContent(text, parse_mode="Markdown")
        )
    ])

@bot.inline_handler(lambda query: query.query.lower().strip() == 'duel')
def query_duel(inline_query):
    """Inline запит на дуель"""
    user_id = inline_query.from_user.id
    chat_type = inline_query.from_user.id
    
    hryak = get_hryak(user_id, chat_type)
    
    if not hryak:
        bot.answer_inline_query(inline_query.id, [
            types.InlineQueryResultArticle(
                id='1',
                title='❌ Немає хряка',
                description='Спочатку отримай хряка командою /grow',
                input_message_content=types.InputTextMessageContent(
                    '❌ У тебе немає хряка! Напиши /grow в чаті щоб отримати.'
                )
            )
        ])
        return
    
    # Створюємо inline кнопку з дуеллю
    markup = types.InlineKeyboardMarkup()
    btn = types.InlineKeyboardButton(
        text=f"🐗 {hryak['name']} ({hryak['weight']} кг) - Виклик на дуель!",
        callback_data=f"duel_{user_id}_{hryak['weight']}"
    )
    markup.add(btn)
    
    bot.answer_inline_query(inline_query.id, [
        types.InlineQueryResultArticle(
                                            id='1',
            title=f'🐗 {hryak["name"]} ({hryak["weight"]} кг)',
            description='Натисни щоб викликати на дуель!',
            input_message_content=types.InputTextMessageContent(
                f'🥊 **ВИКЛИК НА ДУЕЛЬ!**\n\n'
                f'🐗 {hryak["name"]} ({hryak["weight"]} кг) викликає на дуель!\n'
                f'Хто прийме виклик?\n\n'
                f'⚔️ На кону: 10-50% маси програвшого!',
                parse_mode="Markdown"
            ),
            reply_markup=markup
        )
    ])


# ============================================
# 🐷 СВИНЯЧІ ГІФКИ: /pig /piglet /svinki /pigtime
# ============================================
import re
import pigs

_PIG_EMPTY = "🐷 Свині ще збираються, спробуй за хвилинку."


def _pig_count(message):
    parts = (message.text or '').split()
    if len(parts) > 1 and parts[1].isdigit():
        return max(1, min(5, int(parts[1])))
    return 1


def _send_pigs(message, kind):
    if pigs.too_fast(message.chat.id):
        return
    sent = 0
    for _ in range(_pig_count(message)):
        try:
            if pigs.send_random(bot, message.chat.id, kind):
                sent += 1
        except Exception as e:
            logger.warning(f"⚠️ /pig у {message.chat.id}: {str(e)[:150]}")
            return
    if not sent:
        bot.reply_to(message, _PIG_EMPTY)
        return
    if message.from_user:
        quest_event_notify(message, message.from_user.id, message.chat.id, 'pig_open')
        achievements_notify(message, message.from_user.id, message.chat.id, events=('first_pig',))


@bot.message_handler(commands=['pig', 'svynia', 'hryu'])
def pig_cmd(message):
    """Випадкова гіфка зі свинею. /pig 3 надішле три."""
    _send_pigs(message, 'any')


@bot.message_handler(commands=['piglet', 'porosia'])
def piglet_cmd(message):
    """Милі поросята."""
    _send_pigs(message, 'cute')


@bot.message_handler(commands=['svinki'])
def svinki_cmd(message):
    """Гіфка з каналів свинок."""
    _send_pigs(message, 'channel')


_PIGTIME_HELP = (
    "🐷 Щоденна свиня\n\n"
    "/pigtime 09:00 — щодня о 09:00 (за Києвом) бот кине гіфку зі свинею в цей чат\n"
    "/pigtime off — вимкнути\n"
    "/pigtime — показати, що зараз налаштовано\n\n"
    "Інші свинячі команди: /pig (можна /pig 3), /piglet, /svinki"
)

_TIME_RE = re.compile(r'^(\d{1,2})(?:[:.\-](\d{2}))?$')


@bot.message_handler(commands=['pigtime', 'pigdaily'])
def pigtime_cmd(message):
    chat_id = message.chat.id
    args = (message.text or '').split()[1:]

    if not args:
        sched = pigs.get_schedule(chat_id)
        if sched and sched['enabled']:
            tz = '' if sched['tz'] == pigs.DEFAULT_TZ else f" ({sched['tz']})"
            text = f"🐷 Щоденна свиня в цьому чаті: о {no_translate(sched['time'])}{no_translate(tz)}.\n\n" + _PIGTIME_HELP
        else:
            text = "🐷 Щоденна свиня зараз вимкнена.\n\n" + _PIGTIME_HELP
        bot.reply_to(message, text)
        return

    if message.chat.type != 'private' and not is_group_admin(chat_id, message.from_user.id):
        bot.reply_to(message, "🚫 У групі час щоденної свині можуть змінювати тільки адміни чату.")
        return

    if args[0].lower() in ('off', 'stop', 'вимк', 'стоп', 'выкл', '0ff'):
        pigs.disable_schedule(chat_id)
        bot.reply_to(message, "🐷 Щоденну свиню вимкнено. Увімкнути знову: /pigtime 09:00")
        return

    m = _TIME_RE.match(args[0])
    if not m or int(m.group(1)) > 23 or int(m.group(2) or 0) > 59:
        bot.reply_to(message, "❌ Не розумію час. Напиши так: /pigtime 09:00")
        return
    send_time = f"{int(m.group(1)):02d}:{int(m.group(2) or 0):02d}"

    tz = pigs.DEFAULT_TZ
    if len(args) > 1:
        if not pigs.valid_tz(args[1]):
            bot.reply_to(message, "❌ Не знаю такого часового поясу. Приклад: /pigtime 09:00 Europe/Warsaw")
            return
        tz = args[1]

    first_today = pigs.set_schedule(chat_id, send_time, tz, message.from_user.id)
    if first_today is None:
        bot.reply_to(message, "❌ Не вдалося зберегти, база даних недоступна. Спробуй пізніше.")
        return
    when = "Перша свиня прийде сьогодні." if first_today else "Перша свиня прийде завтра."
    tz_note = '' if tz == pigs.DEFAULT_TZ else f" ({tz})"
    bot.reply_to(message, f"✅ Готово! Щодня о {no_translate(send_time)}{no_translate(tz_note)} тут буде свиня. {when}")


def _set_thread_lang(user_id):
    """Мова фонових повідомлень (нагадувань) — мова гравця, якому пишемо."""
    try:
        i18n._ctx.lang = i18n.get_lang(int(user_id))
    except Exception:
        i18n._ctx.lang = None


def _pig_translate(text, chat_id):
    try:
        lang = i18n.get_lang(int(chat_id)) if int(chat_id) > 0 else i18n.DEFAULT_LANG
    except Exception:
        lang = i18n.DEFAULT_LANG
    return i18n.translate(text, lang)


# ============================================
# ЗАПУСК (має бути в самому кінці файлу)
# ============================================
if __name__ == '__main__':
    run_bot_with_retry()
