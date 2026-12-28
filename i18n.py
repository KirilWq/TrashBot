"""
Локалізація бота: українська (основна), англійська, російська.

Як це працює:
- Тексти в коді залишаються українськими.
- Перед відправкою кожне повідомлення, підпис кнопки, відповідь на callback
  та inline-результат перекладаються за словниками locales/en.json і locales/ru.json
  (ключ — український фрагмент тексту з коду, значення — переклад).
- Мова береться з того, хто натиснув/написав (таблиця user_languages).
- Текст між no_translate(...) не перекладається (напр. питання квізу,
  які вже написані потрібною мовою).
"""
import copy
import html
import json
import logging
import os
import re
import threading
import time

from telebot import types
from telebot.apihelper import ApiTelegramException

logger = logging.getLogger(__name__)

LANGS = ('uk', 'en', 'ru')
DEFAULT_LANG = 'uk'
LANG_NAMES = {
    'uk': '🇺🇦 Українська',
    'en': '🇬🇧 English',
    'ru': '🇷🇺 Русский',
}
LANG_BUTTON_TEXT = '🌐 Мова / Language / Язык'

_LOCALES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'locales')

# Невидимі маркери для ділянок, які не треба перекладати
_NT_START = '⁣⁤'
_NT_END = '⁤⁣'
_NT_SPLIT = re.compile(re.escape(_NT_START) + '(.*?)' + re.escape(_NT_END), re.S)

_tables = {}
_regex = {}
_ctx = threading.local()
_lang_cache = {}
_LANG_CACHE_TTL = 600


def _load():
    for lang in LANGS:
        if lang == DEFAULT_LANG:
            continue
        path = os.path.join(_LOCALES_DIR, f'{lang}.json')
        try:
            with open(path, encoding='utf-8') as f:
                table = json.load(f)
        except Exception as e:
            logger.warning(f"⚠️ Не вдалося завантажити переклад {lang}: {e}")
            table = {}
        table = {k: v for k, v in table.items() if isinstance(v, str) and v and v != k}
        _tables[lang] = table
        if not table:
            continue
        parts = []
        for key in sorted(table, key=len, reverse=True):
            p = re.escape(key)
            if key[0].isalnum():
                p = r'(?<!\w)' + p
            if key[-1].isalnum():
                p = p + r'(?!\w)'
            parts.append(p)
        _regex[lang] = re.compile('|'.join(parts))
        logger.info(f"🌐 Переклад {lang}: {len(table)} фрагментів")


_load()


def no_translate(text):
    """Позначає текст, який не треба перекладати (вже потрібною мовою)."""
    if not text:
        return text
    return f"{_NT_START}{text}{_NT_END}"


def _strip_markers(text):
    return text.replace(_NT_START, '').replace(_NT_END, '')


def translate(text, lang):
    """Перекладає український текст на lang. Для 'uk' лише прибирає маркери."""
    if not isinstance(text, str) or not text:
        return text
    rx = _regex.get(lang)
    if lang == DEFAULT_LANG or rx is None:
        return _strip_markers(text)
    table = _tables[lang]

    def tr(segment):
        return rx.sub(lambda m: table.get(m.group(0), m.group(0)), segment)

    out = []
    pos = 0
    for m in _NT_SPLIT.finditer(text):
        out.append(tr(text[pos:m.start()]))
        out.append(m.group(1))
        pos = m.end()
    out.append(tr(text[pos:]))
    return _strip_markers(''.join(out))


def t(text, lang=None):
    """Явний переклад рядка мовою поточного користувача."""
    return translate(text, lang or current_lang())


# ---------- мова користувача ----------

def get_lang(user_id):
    """Мова користувача з кешу або БД."""
    if not user_id:
        return DEFAULT_LANG
    cached = _lang_cache.get(user_id)
    now = time.time()
    if cached and now - cached[1] < _LANG_CACHE_TTL:
        return cached[0]
    lang = DEFAULT_LANG
    try:
        from db import get_user_language
        lang = get_user_language(user_id) or DEFAULT_LANG
    except Exception as e:
        logger.warning(f"⚠️ Не вдалося отримати мову {user_id}: {e}")
    if lang not in LANGS:
        lang = DEFAULT_LANG
    _lang_cache[user_id] = (lang, now)
    return lang


def set_lang(user_id, lang, username=None):
    """Зберігає мову користувача."""
    if lang not in LANGS:
        return False
    try:
        from db import set_user_language
        ok = set_user_language(user_id, lang, username)
    except Exception as e:
        logger.error(f"❌ Не вдалося зберегти мову {user_id}: {e}")
        ok = False
    _lang_cache[user_id] = (lang, time.time())
    _ctx.lang = lang
    return ok


def current_lang(chat_id=None):
    """Мова для поточної відповіді: того, хто написав, або власника приватного чату."""
    lang = getattr(_ctx, 'lang', None)
    if lang:
        return lang
    try:
        if chat_id is not None and int(chat_id) > 0:
            return get_lang(int(chat_id))
    except (TypeError, ValueError):
        pass
    return DEFAULT_LANG


# ---------- переклад розмітки ----------

def _tr_button(btn, lang):
    if isinstance(btn, str):
        return translate(btn, lang)
    if isinstance(btn, dict):
        if 'text' in btn:
            btn['text'] = translate(btn['text'], lang)
        return btn
    if hasattr(btn, 'text'):
        btn.text = translate(btn.text, lang)
    return btn


def translate_markup(markup, lang):
    if markup is None:
        return markup
    keyboard = getattr(markup, 'keyboard', None)
    if not keyboard:
        return markup
    if lang == DEFAULT_LANG:
        has_markers = any(
            _NT_START in (b if isinstance(b, str) else (b.get('text', '') if isinstance(b, dict) else getattr(b, 'text', '') or ''))
            for row in keyboard for b in row
        )
        if not has_markers:
            return markup
    m = copy.deepcopy(markup)
    rows = [[_tr_button(b, lang) for b in row] for row in m.keyboard]
    try:
        m.keyboard = rows
    except AttributeError:  # новіші pyTelegramBotAPI: keyboard лише для читання
        m.inline_keyboard = rows
    return m


def _tr_inline_results(results, lang):
    out = []
    for r in results or []:
        r = copy.deepcopy(r)
        for attr in ('title', 'description', 'caption'):
            val = getattr(r, attr, None)
            if isinstance(val, str):
                setattr(r, attr, translate(val, lang))
        content = getattr(r, 'input_message_content', None)
        if content is not None and isinstance(getattr(content, 'message_text', None), str):
            content.message_text = translate(content.message_text, lang)
        if getattr(r, 'reply_markup', None) is not None:
            r.reply_markup = translate_markup(r.reply_markup, lang)
        out.append(r)
    return out


def _is_parse_error(e):
    return isinstance(e, ApiTelegramException) and "can't parse entities" in str(e)


def _plain(text):
    """Текст без розмітки: так Telegram його точно прийме (ім'я з «_» більше не глушить відповідь)."""
    import re
    t = _strip_markers(text) if isinstance(text, str) else text
    if not isinstance(t, str):
        return t
    t = re.sub(r'\*\*|__', '', t)
    return re.sub(r'\\([_*`\[\]().!\-])', r'\1', t)


_BOLD = re.compile(r'\*\*(?! )([^*\n]+)(?<! )\*\*')


def _stars_to_bold(text, kwargs):
    """Текст із «**…**», який шлють без parse_mode: гравець бачив би самі зірочки. Робимо справжній жирний через HTML:
    решту тексту екрануємо, тож «_» у командах і «<ID>» у підказках лишаються як є."""
    if kwargs.get('parse_mode') or kwargs.get('entities') or not isinstance(text, str) or not _BOLD.search(text):
        return text, kwargs
    text = _BOLD.sub(r'<b>\1</b>', html.escape(text, quote=False))
    return text, dict(kwargs, parse_mode='HTML')


def _without_markup(call, text, args, kwargs):
    """Повтор без parse_mode, коли Telegram не розібрав Markdown навіть в оригіналі."""
    if not kwargs.get('parse_mode'):
        return None
    kwargs = dict(kwargs)
    kwargs.pop('parse_mode', None)
    start = (_strip_markers(text) if isinstance(text, str) else str(text))[:80].replace('\n', ' ')
    logger.warning(f"⚠️ Telegram не розібрав розмітку, шлю відповідь без неї. Текст: {start!r}")
    return call(_plain(text), *args, **kwargs)


FLOOD_RETRIES = 2
FLOOD_MAX_WAIT = 15


def _flood_wait(e):
    """Скільки секунд чекати, якщо Telegram відповів 429 Too Many Requests (інакше None)."""
    if not isinstance(e, ApiTelegramException) or getattr(e, 'error_code', None) != 429:
        return None
    try:
        wait = int((e.result_json or {}).get('parameters', {}).get('retry_after', 1))
    except Exception:
        wait = 1
    return max(1, wait)


def _retry_flood(fn):
    """Обгортка: на 429 чекає retry_after і пробує ще раз (до FLOOD_RETRIES разів)."""
    def wrapped(*args, **kwargs):
        for attempt in range(FLOOD_RETRIES + 1):
            try:
                return fn(*args, **kwargs)
            except Exception as e:
                wait = _flood_wait(e)
                if wait is None or attempt == FLOOD_RETRIES or wait > FLOOD_MAX_WAIT:
                    raise
                logger.warning(f"⚠️ Telegram: забагато запитів, чекаю {wait} с і повторюю ({attempt + 1}/{FLOOD_RETRIES})")
                time.sleep(wait)
    return wrapped


# ---------- підключення до бота ----------

def install(bot):
    """Підміняє методи відправки бота, щоб усі відповіді перекладались."""
    orig_send = _retry_flood(bot.send_message)
    orig_edit = _retry_flood(bot.edit_message_text)
    orig_answer_cb = _retry_flood(bot.answer_callback_query)
    orig_answer_inline = bot.answer_inline_query
    orig_exec = bot._exec_task

    def send_message(chat_id, text, *args, **kwargs):
        lang = current_lang(chat_id)
        new_text = translate(text, lang)
        if 'reply_markup' in kwargs:
            kwargs['reply_markup'] = translate_markup(kwargs['reply_markup'], lang)
        bold, bold_kw = (new_text, kwargs) if args else _stars_to_bold(new_text, kwargs)  # args[0]: parse_mode
        try:
            return orig_send(chat_id, bold, *args, **bold_kw)
        except Exception as e:
            if not _is_parse_error(e):
                raise
            if new_text != _strip_markers(text):
                logger.warning(f"⚠️ Переклад зламав розмітку ({lang}), шлю оригінал")
                try:
                    return orig_send(chat_id, _strip_markers(text), *args, **kwargs)
                except Exception as e2:
                    if not _is_parse_error(e2):
                        raise
            res = _without_markup(lambda t, *a, **k: orig_send(chat_id, t, *a, **k), new_text, args, kwargs)
            if res is None:
                raise
            return res

    def edit_message_text(text, chat_id=None, *args, **kwargs):
        lang = current_lang(chat_id if chat_id is not None else kwargs.get('chat_id'))
        new_text = translate(text, lang)
        if 'reply_markup' in kwargs:
            kwargs['reply_markup'] = translate_markup(kwargs['reply_markup'], lang)
        bold, bold_kw = (new_text, kwargs) if args[2:] else _stars_to_bold(new_text, kwargs)  # args[2]: parse_mode
        try:
            return orig_edit(bold, chat_id, *args, **bold_kw)
        except Exception as e:
            if isinstance(e, ApiTelegramException) and 'message is not modified' in str(e):
                return None  # повторне натискання тієї ж кнопки, нічого міняти
            if not _is_parse_error(e):
                raise
            if new_text != _strip_markers(text):
                logger.warning(f"⚠️ Переклад зламав розмітку ({lang}), редагую оригіналом")
                try:
                    return orig_edit(_strip_markers(text), chat_id, *args, **kwargs)
                except Exception as e2:
                    if not _is_parse_error(e2):
                        raise
            res = _without_markup(lambda t, *a, **k: orig_edit(t, chat_id, *a, **k), new_text, args, kwargs)
            if res is None:
                raise
            return res

    def answer_callback_query(callback_query_id, text=None, *args, **kwargs):
        if text:
            text = translate(text, current_lang())
        return orig_answer_cb(callback_query_id, text, *args, **kwargs)

    def answer_inline_query(inline_query_id, results, *args, **kwargs):
        results = _tr_inline_results(results, current_lang())
        return orig_answer_inline(inline_query_id, results, *args, **kwargs)

    def exec_task(task, *args, **kwargs):
        update = args[0] if args else None
        user = getattr(update, 'from_user', None) or getattr(update, 'user', None)
        user_id = getattr(user, 'id', None)

        def run(*a, **k):
            prev = getattr(_ctx, 'lang', None)
            _ctx.lang = get_lang(user_id) if user_id else None
            try:
                return task(*a, **k)
            finally:
                _ctx.lang = prev

        return orig_exec(run, *args, **kwargs)

    bot.send_message = send_message
    bot.edit_message_text = edit_message_text
    bot.answer_callback_query = answer_callback_query
    bot.answer_inline_query = answer_inline_query
    bot._exec_task = exec_task
    logger.info("🌐 Локалізацію підключено")


def language_keyboard(current=None):
    markup = types.InlineKeyboardMarkup(row_width=1)
    for code in LANGS:
        label = LANG_NAMES[code] + (' ✅' if code == current else '')
        markup.add(types.InlineKeyboardButton(no_translate(label), callback_data=f"setlang_{code}"))
    return markup
