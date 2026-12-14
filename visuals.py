"""
🖼 Картинки для повідомлень бота: картка хряка (/my), новорічна драбина (/eventprogress)
і карта територій (/guild_territories).

Малює Pillow прямо на сервері, без браузера й зовнішніх сервісів.
- Шрифти лежать у static/visuals/fonts (Inter + Noto Color Emoji, ліцензія OFL).
- Написи на картинці перекладаються тими ж словниками, що й текст бота (i18n).
- Готова картинка з тими самими даними повторно не малюється: Telegram повертає
  file_id, і ми відправляємо його ще раз.
- Якщо щось пішло не так, send_card() повертає None, і команда шле звичайний текст.
"""
import hashlib
import io
import logging
import math
import os
import random
import re
import threading
import time
from collections import OrderedDict

from PIL import Image, ImageDraw, ImageFilter, ImageFont

logger = logging.getLogger(__name__)

_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'visuals', 'fonts')
_EMOJI_FONT_PATH = os.path.join(_DIR, 'NotoColorEmoji.ttf')
S = 2  # малюємо вдвічі більше й зменшуємо: так краї кругів рівні

_render_lock = threading.Lock()  # одна картинка за раз: менше пам'яті й CPU на Render


# ---------------------------------------------------------------- переклад

def _tr(text, lang):
    try:
        import i18n
        return i18n.translate(text, lang)
    except Exception:
        return text


# ---------------------------------------------------------------- шрифти й емодзі

_fonts = {}


def _font(weight, size):
    key = (weight, size)
    f = _fonts.get(key)
    if f is None:
        f = ImageFont.truetype(os.path.join(_DIR, f'Inter-{weight}.otf'), int(size * S))
        _fonts[key] = f
    return f


_emoji_font = None
_emoji_cache = OrderedDict()
_glyph_ok = {}
_notdef = {}

_EMOJI_RE = re.compile(
    '(?:[\U0001F1E6-\U0001F1FF]{2}'
    '|[#*0-9]️?⃣'
    '|[©®‼⁉™ℹ↔-↙↩↪⌚-⏿Ⓜ'
    '▪-◾☀-➿⤴⤵⬅-⭕〰〽㊗㊙'
    '\U0001F000-\U0001FAFF]'
    '[️\U0001F3FB-\U0001F3FF]?'
    '(?:‍[☀-➿\U0001F000-\U0001FAFF][️\U0001F3FB-\U0001F3FF]?)*)'
)


def _emoji_img(seq, px):
    """Емодзі як RGBA-картинка заввишки px (уже в масштабі S). None, якщо немає гліфа."""
    global _emoji_font
    key = (seq, px)
    if key in _emoji_cache:
        _emoji_cache.move_to_end(key)
        return _emoji_cache[key]
    if _emoji_font is None:
        _emoji_font = ImageFont.truetype(_EMOJI_FONT_PATH, 109)
    im = Image.new('RGBA', (136 * max(1, len(seq)), 160), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((0, 10), seq, font=_emoji_font, embedded_color=True)
    box = im.getbbox()
    out = None
    if box:
        im = im.crop(box)
        w = max(1, round(im.width * px / im.height))
        out = im.resize((w, px), Image.LANCZOS)
    _emoji_cache[key] = out
    if len(_emoji_cache) > 400:
        _emoji_cache.popitem(last=False)
    return out


def _glyph_print(ch, f):
    im = Image.new('L', (int(f.size * 2), int(f.size * 2)), 0)
    ImageDraw.Draw(im).text((0, 0), ch, font=f, fill=255)
    return im.tobytes()


def _has_glyph(ch, f):
    """Чи є символ у шрифті Inter (інакше буде порожній квадратик — його пропускаємо)."""
    if ch.isspace():
        return True
    key = (ch, id(f))
    ok = _glyph_ok.get(key)
    if ok is None:
        nd = _notdef.get(id(f))
        if nd is None:
            nd = _notdef[id(f)] = _glyph_print('\U000F0000', f)
        ok = _glyph_ok[key] = _glyph_print(ch, f) != nd
    return ok


def _segments(text, f):
    """Ділить рядок на шматки тексту й емодзі; символи без гліфа викидає."""
    segs = []
    pos = 0
    for m in _EMOJI_RE.finditer(text):
        if m.start() > pos:
            segs.append(('t', text[pos:m.start()]))
        segs.append(('e', m.group(0)))
        pos = m.end()
    if pos < len(text):
        segs.append(('t', text[pos:]))
    out = []
    for kind, s in segs:
        if kind == 't':
            s = ''.join(c for c in s if c not in '️‍' and _has_glyph(c, f))
            if s:
                out.append(('t', s))
        else:
            out.append(('e', s))
    return out


class Canvas:
    """Полотно в «дизайнерських» одиницях (1 = 1 піксель готової картинки)."""

    def __init__(self, w, h, base=None):
        self.w, self.h = w, h
        self.img = base.copy() if base is not None else Image.new('RGBA', (w * S, h * S), (0, 0, 0, 255))
        self.d = ImageDraw.Draw(self.img)

    # --- фігури
    def _needs_alpha(self, *cols):
        return any(c is not None and len(c) == 4 and c[3] < 255 for c in cols)

    def _shape(self, box, draw_fn, width=0):
        """Напівпрозора фігура: малюємо на маленькому шарі лише розміру фігури."""
        x0, y0, x1, y1 = [v * S for v in box]
        pad = int(width * S) + 2
        ox, oy = int(x0) - pad, int(y0) - pad
        layer = Image.new('RGBA', (int(x1 - x0) + 2 * pad + 2, int(y1 - y0) + 2 * pad + 2), (0, 0, 0, 0))
        draw_fn(ImageDraw.Draw(layer), [x0 - ox, y0 - oy, x1 - ox, y1 - oy])
        sx, sy = max(0, ox), max(0, oy)
        crop = layer.crop((sx - ox, sy - oy, layer.width, layer.height))
        self.img.alpha_composite(crop, (sx, sy))

    def rect(self, box, r, fill=None, outline=None, width=0):
        args = dict(radius=int(r * S), fill=fill, outline=outline, width=int(width * S))
        if self._needs_alpha(fill, outline):
            self._shape(box, lambda d, xy: d.rounded_rectangle(xy, **args), width)
        else:
            self.d.rounded_rectangle([v * S for v in box], **args)

    def circle(self, cx, cy, r, fill=None, outline=None, width=0):
        box = (cx - r, cy - r, cx + r, cy + r)
        args = dict(fill=fill, outline=outline, width=int(width * S))
        if self._needs_alpha(fill, outline):
            self._shape(box, lambda d, xy: d.ellipse(xy, **args), width)
        else:
            self.d.ellipse([v * S for v in box], **args)

    def line(self, pts, fill, width):
        self.d.line([(x * S, y * S) for x, y in pts], fill=fill, width=int(width * S), joint='curve')

    def polygon(self, pts, fill):
        self.d.polygon([(x * S, y * S) for x, y in pts], fill=fill)

    def paste(self, im, x, y):
        self.img.alpha_composite(im, (int(round(x * S)), int(round(y * S))))

    # --- текст
    def measure(self, text, weight, size):
        f = _font(weight, size)
        w = 0.0
        for kind, s in _segments(text, f):
            if kind == 't':
                w += f.getlength(s)
            else:
                e = _emoji_img(s, int(size * 1.05 * S))
                w += (e.width if e else 0) + size * 0.12 * S
        return w / S

    def fit(self, text, weight, size, max_w):
        """Обрізає текст з «…», щоб влазив у max_w."""
        if self.measure(text, weight, size) <= max_w:
            return text
        while text and self.measure(text + '…', weight, size) > max_w:
            text = text[:-1]
        return text.rstrip() + '…'

    def text(self, x, y, text, weight, size, fill, anchor='l', max_w=None):
        """Текст з емодзі. y — середина рядка. anchor: l / m / r."""
        if max_w:
            text = self.fit(text, weight, size, max_w)
        f = _font(weight, size)
        w = self.measure(text, weight, size)
        if anchor == 'm':
            x -= w / 2
        elif anchor == 'r':
            x -= w
        cx = x * S
        for kind, s in _segments(text, f):
            if kind == 't':
                self.d.text((cx, y * S), s, font=f, fill=fill, anchor='lm')
                cx += f.getlength(s)
            else:
                e = _emoji_img(s, int(size * 1.05 * S))
                if e:
                    cx += size * 0.06 * S
                    self.img.alpha_composite(e, (int(cx), int(y * S - e.height / 2)))
                    cx += e.width + size * 0.06 * S
        return w

    def emoji(self, seq, x, y, size, alpha=1.0):
        """Емодзі з лівим верхнім кутом у (x, y). Повертає ширину."""
        e = _emoji_img(seq, int(size * S))
        if not e:
            return 0
        if alpha < 1:
            e = e.copy()
            e.putalpha(e.getchannel('A').point(lambda a: int(a * alpha)))
        self.paste(e, x, y)
        return e.width / S

    def emoji_c(self, seq, cx, cy, size, alpha=1.0):
        e = _emoji_img(seq, int(size * S))
        if not e:
            return
        self.emoji(seq, cx - e.width / S / 2, cy - size / 2, size, alpha)

    def to_jpeg(self):
        out = self.img.resize((self.w, self.h), Image.LANCZOS).convert('RGB')
        buf = io.BytesIO()
        out.save(buf, 'JPEG', quality=90, optimize=True)
        buf.seek(0)
        return buf


def _vgrad(w, h, top, bottom):
    g = Image.linear_gradient('L').resize((w * S, h * S))
    a = Image.new('RGBA', g.size, tuple(top) + (255,))
    b = Image.new('RGBA', g.size, tuple(bottom) + (255,))
    return Image.composite(b, a, g)


def _glow(color, r, blur):
    """Кругле сяйво (маленьке, кешоване), щоб не розмивати всю картинку."""
    key = ('glow', color, r, blur)
    im = _bg_cache.get(key)
    if im is None:
        size = int((r + blur * 3) * 2 * S)
        im = Image.new('RGBA', (size, size), color[:3] + (0,))
        c = size / 2
        ImageDraw.Draw(im).ellipse([c - r * S, c - r * S, c + r * S, c + r * S], fill=color)
        im = im.filter(ImageFilter.GaussianBlur(blur * S))
        _bg_cache[key] = im
    return im


_bg_cache = {}


def _fmt(n):
    try:
        return f"{int(n):,}".replace(',', ' ')
    except (TypeError, ValueError):
        return str(n)


# ================================================================ 1. новорічна драбина

def _ny_background(w, h):
    key = ('ny', w, h)
    if key not in _bg_cache:
        img = _vgrad(w, h, (14, 31, 66), (36, 22, 74))
        rnd = random.Random(7)
        layer = Image.new('RGBA', img.size, (255, 255, 255, 0))
        d = ImageDraw.Draw(layer)
        for _ in range(70):
            x, y = rnd.uniform(0, w), rnd.uniform(0, h)
            r = rnd.uniform(1.2, 3.6)
            d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S],
                      fill=(255, 255, 255, int(rnd.uniform(70, 200))))
        img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(0.6 * S)))
        _bg_cache[key] = img
    return _bg_cache[key]


def _split_icon(label):
    m = _EMOJI_RE.match(label)
    if m:
        return m.group(0), label[m.end():].strip()
    return '🎁', label


def render_ny_ladder(data, lang='uk'):
    """data: player, chat, flakes, days_left, period, tiers=[(need, label, state)], state ∈ claimed/ready/locked"""
    t = lambda s: _tr(s, lang)
    W, H = 1200, 760
    c = Canvas(W, H, _ny_background(W, H))

    c.emoji('🎄', 56, 44, 54)
    c.text(130, 80, t('Новорічний івент'), 'Bold', 46, (255, 255, 255), max_w=640)
    sub = data.get('period', '')
    if data.get('days_left') is not None:
        sub = (sub + ' · ' if sub else '') + f"{t('Днів до кінця')}: {data['days_left']}"
    c.text(132, 124, sub, 'Medium', 22, (178, 196, 235), max_w=660)

    # гравець
    c.rect((820, 46, 1144, 118), 36, fill=(255, 255, 255, 28))
    c.emoji('🐷', 838, 60, 42)
    c.text(894, 70, data.get('player', ''), 'SemiBold', 22, (255, 255, 255), max_w=236)
    if data.get('chat'):
        c.text(894, 98, data['chat'], 'Medium', 18, (178, 196, 235), max_w=236)

    flakes = int(data.get('flakes', 0))
    tiers = data['tiers']
    goal = max(n for n, _, _ in tiers)
    c.text(56, 252, _fmt(flakes), 'ExtraBold', 110, (255, 255, 255))
    cw = c.measure(_fmt(flakes), 'ExtraBold', 110)
    c.emoji('❄️', 56 + cw + 14, 212, 64)
    nxt = next((n for n, _, s in tiers if n > flakes), None)
    line = t('сніжинок зібрано')
    if nxt:
        line += f" · {t('до наступної нагороди')}: {nxt - flakes}"
    else:
        line += ' · ' + t('усі нагороди відкрито!')
    c.text(56, 334, line, 'Medium', 24, (200, 214, 245), max_w=1088)

    # смуга прогресу
    x0, x1, y = 80, 1120, 440
    c.rect((x0, y - 14, x1, y + 14), 14, fill=(255, 255, 255, 40))
    fx = x0 + (x1 - x0) * min(flakes, goal) / goal
    if fx - x0 >= 28:
        bar = _vgrad(int(fx - x0), 28, (120, 200, 255), (90, 140, 255))
        mask = Image.new('L', bar.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, bar.width - 1, bar.height - 1], radius=14 * S, fill=255)
        c.img.paste(bar, (x0 * S, (y - 14) * S), mask)
    col = {'claimed': (84, 214, 140), 'ready': (255, 196, 64), 'locked': (120, 130, 170)}
    for need, label, state in tiers:
        cx = x0 + (x1 - x0) * need / goal
        cx = min(cx, x1 - 2)
        c.circle(cx, y, 22, fill=col[state], outline=(255, 255, 255), width=3)
        c.text(cx, y, str(need), 'Bold', 16 if need < 100 else 14, (20, 24, 48), anchor='m')

    # картки сходинок
    n = len(tiers)
    gap = 16
    cw_ = (1088 - gap * (n - 1)) / n
    for i, (need, label, state) in enumerate(tiers):
        bx = 56 + i * (cw_ + gap)
        by = 510
        fill = {'claimed': (84, 214, 140, 230), 'ready': (255, 196, 64, 235), 'locked': (255, 255, 255, 22)}[state]
        outline = {'claimed': (84, 214, 140), 'ready': (255, 196, 64), 'locked': (255, 255, 255, 60)}[state]
        c.rect((bx, by, bx + cw_, by + 196), 22, fill=fill, outline=outline, width=2)
        icon, text = _split_icon(label)
        c.emoji_c(icon, bx + cw_ / 2, by + 50, 56, alpha=0.5 if state == 'locked' else 1)
        tcol = (255, 255, 255) if state == 'locked' else (30, 30, 50)
        text = t(text)
        text = text[:1].upper() + text[1:]
        c.text(bx + cw_ / 2, by + 116, text, 'SemiBold', 20, tcol, anchor='m', max_w=cw_ - 20)
        if state == 'claimed':
            c.text(bx + cw_ / 2, by + 158, t('Отримано'), 'Bold', 20, (20, 90, 50), anchor='m')
        elif state == 'ready':
            c.text(bx + cw_ / 2, by + 158, t('Можна забрати!'), 'Bold', 20, (110, 60, 0), anchor='m')
        else:
            c.text(bx + cw_ / 2, by + 158, f"{need - flakes} ❄️ {t('до нагороди')}", 'Bold', 20, (190, 200, 235), anchor='m')

    c.text(W / 2, H - 30, 'TrashBot · /eventprogress', 'Medium', 16, (130, 145, 190), anchor='m')
    return c.to_jpeg()


# ================================================================ 2. картка хряка

# колір тіла і «головний убір» за скіном
_SKIN_LOOK = {
    'wild': dict(body=(176, 126, 96), dark=(120, 80, 60), snout=(150, 100, 80)),
    'golden': dict(body=(250, 206, 90), dark=(215, 160, 40), snout=(240, 180, 60), glow=(255, 220, 90, 160)),
    'rainbow': dict(glow=(170, 120, 255, 150)),
    'cyber': dict(body=(160, 182, 205), dark=(90, 110, 140), snout=(130, 160, 190), glow=(80, 220, 255, 140)),
    'royal': dict(hat='👑', glow=(255, 200, 80, 140)),
    'santa_hog': dict(hat='santa'),
    'snow_boar': dict(body=(236, 242, 252), dark=(170, 190, 220), snout=(210, 222, 245), glow=(150, 200, 255, 150)),
}


def _draw_pig(c, cx, cy, r, look):
    pink = look.get('body', (255, 170, 190))
    dark = look.get('dark', (220, 110, 140))
    snout = look.get('snout', (255, 128, 160))
    if look.get('hat') != 'santa':
        for sx in (-1, 1):
            ex = cx + sx * r * 0.62
            c.polygon([(ex - r * 0.28, cy - r * 0.62), (ex + r * 0.28, cy - r * 0.68), (ex + sx * r * 0.18, cy - r * 1.18)], dark)
    else:
        ex = cx - r * 0.62
        c.polygon([(ex - r * 0.28, cy - r * 0.62), (ex + r * 0.28, cy - r * 0.68), (ex - r * 0.18, cy - r * 1.18)], dark)
    c.circle(cx, cy, r, fill=pink)  # тіло-голова (коло)
    for sx in (-1, 1):
        ex = cx + sx * r * 0.38
        c.circle(ex, cy - r * 0.21, r * 0.11, fill=(40, 30, 40))
        c.circle(ex + r * 0.01, cy - r * 0.25, r * 0.04, fill=(255, 255, 255))
        c.circle(cx + sx * r * 0.66, cy + r * 0.15, r * 0.14, fill=(255, 140, 165, 150))
    c.d.ellipse([(cx - r * 0.42) * S, (cy + r * 0.02) * S, (cx + r * 0.42) * S, (cy + r * 0.5) * S], fill=snout)
    for sx in (-1, 1):
        nx = cx + sx * r * 0.15
        c.d.ellipse([(nx - r * 0.07) * S, (cy + r * 0.17) * S, (nx + r * 0.07) * S, (cy + r * 0.35) * S], fill=dark)
    hat = look.get('hat')
    if hat == 'santa':
        hx, hy = cx + r * 0.35, cy - r * 1.02
        c.polygon([(hx - r * 0.74, hy + r * 0.16), (hx + r * 0.55, hy - r * 0.04), (hx + r * 0.7, hy - r * 0.74), (hx - r * 0.23, hy - r * 0.47)], (214, 50, 60))
        c.rect((hx - r * 0.88, hy + r * 0.02, hx + r * 0.64, hy + r * 0.33), r * 0.16, fill=(255, 255, 255))
        c.circle(hx + r * 0.72, hy - r * 0.76, r * 0.16, fill=(255, 255, 255))
    elif hat:
        c.emoji_c(hat, cx, cy - r * 1.02, r * 0.75)


def render_pig(data, lang='uk'):
    """data: name, owner, chat, rank, total, weight, max_weight, feed_count, duels_won, duels_lost,
    skin_key, skin_name, skin_icon, feed_ready (bool), feed_left (str), history=[weights по днях]"""
    t = lambda s: _tr(s, lang)
    W, H = 1200, 680
    key = ('pigbg', W, H)
    if key not in _bg_cache:
        _bg_cache[key] = _vgrad(W, H, (255, 241, 232), (255, 222, 214))
    c = Canvas(W, H, _bg_cache[key])
    ink, muted = (60, 30, 40), (150, 100, 110)

    look = _SKIN_LOOK.get(data.get('skin_key') or '', {})
    c.rect((40, 40, 470, 640), 36, fill=(255, 255, 255, 200))
    g = _glow(look.get('glow', (255, 196, 64, 110)), 150, 28)
    c.paste(g, 255 - g.width / S / 2, 290 - g.height / S / 2)
    _draw_pig(c, 255, 300, 128, look)

    if data.get('skin_icon') and look.get('hat') is None and not look.get('body'):
        c.circle(372, 392, 40, fill=(255, 255, 255), outline=(255, 128, 160), width=4)
        c.emoji_c(data['skin_icon'], 372, 392, 44)

    skin_name = t(data.get('skin_name') or 'Звичайний хряк')
    pill = f"{t('Скін')}: {skin_name}" if data.get('skin_name') else skin_name
    pw = min(380, c.measure(pill, 'Bold', 20) + 48)
    c.rect((255 - pw / 2, 470, 255 + pw / 2, 514), 22, fill=(214, 60, 70))
    c.text(255, 492, pill, 'Bold', 20, (255, 255, 255), anchor='m', max_w=pw - 30)

    if data.get('rank'):
        c.text(255, 566, f"🏅 {t('Місце в чаті')}: #{data['rank']} / {data.get('total', data['rank'])}",
               'SemiBold', 22, (120, 80, 90), anchor='m', max_w=400)
    feed = '🍽️ ' + (t('Можна годувати!') if data.get('feed_ready') else f"{t('Годувати через')} {t(data.get('feed_left', ''))}")
    c.text(255, 606, feed, 'Medium', 19, (90, 160, 110) if data.get('feed_ready') else muted, anchor='m', max_w=400)

    c.text(520, 92, data.get('name') or t('Безіменний Хряк'), 'ExtraBold', 50, ink, max_w=640)
    sub = ' · '.join(x for x in (data.get('owner'), data.get('chat')) if x)
    c.text(522, 142, sub, 'Medium', 22, muted, max_w=630)

    hist = [int(v) for v in data.get('history') or []]
    week = ''
    if len(hist) >= 2:
        diff = hist[-1] - hist[max(0, len(hist) - 8)]
        week = f"{'+' if diff >= 0 else ''}{_fmt(diff)} {t('кг за тиждень')}"
    duels = int(data.get('duels_won', 0)) + int(data.get('duels_lost', 0))
    win = f"{round(100 * int(data.get('duels_won', 0)) / duels)}% {t('перемог')}" if duels else t('ще не бився')
    stats = [
        ('⚖️', t('Вага'), f"{_fmt(data.get('weight', 0))} {t('кг')}", week),
        ('🏆', t('Рекорд'), f"{_fmt(data.get('max_weight', 0))} {t('кг')}", ''),
        ('🍽️', t('Годувань'), _fmt(data.get('feed_count', 0)), ''),
        ('⚔️', t('Дуелі'), f"{_fmt(data.get('duels_won', 0))} / {_fmt(data.get('duels_lost', 0))}", win),
    ]
    for i, (ico, lab, val, sub) in enumerate(stats):
        bx = 520 + (i % 2) * 320
        by = 186 + (i // 2) * 150
        c.rect((bx, by, bx + 300, by + 132), 26, fill=(255, 255, 255, 220))
        c.emoji(ico, bx + 22, by + 20, 30)
        c.text(bx + 64, by + 36, lab, 'SemiBold', 20, muted, max_w=220)
        c.text(bx + 22, by + 80, val, 'ExtraBold', 38, ink, max_w=260)
        if sub:
            good = i == 0 and not sub.startswith('-')
            c.text(bx + 24, by + 114, sub, 'Medium', 17, (90, 170, 110) if good else (150, 120, 125), max_w=260)

    bx, by, bw, bh = 520, 492, 620, 148
    c.rect((bx, by, bx + bw, by + bh), 26, fill=(255, 255, 255, 220))
    c.text(bx + 22, by + 28, t('Вага по днях'), 'SemiBold', 18, muted)
    if len(hist) >= 2:
        pts = hist[-14:]
        lo, hi = min(pts), max(pts)
        pad = max(2, (hi - lo) * 0.1)
        lo, hi = lo - pad, hi + pad
        gx0, gx1, gy0, gy1 = bx + 24, bx + bw - 30, by + 52, by + bh - 20
        P = [(gx0 + (gx1 - gx0) * i / (len(pts) - 1), gy1 - (gy1 - gy0) * (v - lo) / (hi - lo)) for i, v in enumerate(pts)]
        ox, oy = int(gx0 * S), int((gy0 - 10) * S)
        layer = Image.new('RGBA', (int((gx1 - gx0) * S) + 2, int((gy1 - gy0 + 12) * S)), (255, 128, 160, 0))
        ImageDraw.Draw(layer).polygon([(x * S - ox, y * S - oy) for x, y in P] + [(gx1 * S - ox, gy1 * S - oy), (gx0 * S - ox, gy1 * S - oy)],
                                      fill=(255, 128, 160, 60))
        c.img.alpha_composite(layer, (ox, oy))
        c.line(P, (232, 80, 120), 4)
        lx, ly = P[-1]
        c.circle(lx, ly, 7, fill=(232, 80, 120), outline=(255, 255, 255), width=3)
        c.text(bx + bw - 22, by + 28, f"{len(pts)} {t('дн.')}", 'Medium', 17, muted, anchor='r')
    else:
        c.text(bx + bw / 2, by + 90, t('Графік з’явиться, коли хряк поживе тут кілька днів'),
               'Medium', 18, muted, anchor='m', max_w=bw - 40)
    return c.to_jpeg()


# ================================================================ 3. карта територій

# 6 основних місць на острові (за типом бонусу) і запасні для інших назв
TERRITORY_SLOTS = {
    'coins': ('Шахта', '🏭', (330, 265)),
    'xp': ('Ліс', '🌲', (600, 235)),
    'power': ('Замок', '🏰', (870, 265)),
    'blessing': ('Храм', '⛩️', (330, 640)),
    'trade': ('Ринок', '🏪', (600, 610)),
    'defense': ('Фортеця', '🏯', (870, 640)),
}
_EXTRA_SLOTS = [(465, 430), (735, 430), (195, 450), (1005, 450)]
_BASE_INCOME = {'coins': 50, 'xp': 25, 'power': 100, 'blessing': 75, 'trade': 120, 'defense': 80}
_GUILD_COLORS = [(232, 84, 84), (74, 144, 226), (245, 180, 40), (170, 100, 230),
                 (40, 190, 160), (255, 130, 60), (230, 90, 170), (120, 200, 70)]


def _map_background(w, h):
    key = ('map', w, h)
    if key not in _bg_cache:
        img = _vgrad(w, h, (34, 52, 40), (22, 34, 30))
        rnd = random.Random(3)
        cx, cy = 600, 470
        pts = []
        for k in range(60):
            a = 2 * math.pi * k / 60
            rad = 1 + 0.07 * math.sin(3 * a) + 0.05 * math.cos(5 * a) + rnd.uniform(-0.02, 0.02)
            pts.append(((cx + 500 * rad * math.cos(a)) * S, (cy + 290 * rad * math.sin(a)) * S))
        shadow = Image.new('RGBA', img.size, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).polygon([(x + 10 * S, y + 16 * S) for x, y in pts], fill=(0, 0, 0, 90))
        img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(14 * S)))
        ImageDraw.Draw(img).polygon(pts, fill=(118, 170, 96), outline=(214, 200, 150), width=8 * S)
        c = Canvas(w, h, img)
        c.d.ellipse([528 * S, 404 * S, 672 * S, 476 * S], fill=(96, 160, 200), outline=(214, 200, 150), width=4 * S)
        c.d.ellipse([560 * S, 422 * S, 610 * S, 440 * S], fill=(140, 195, 225))
        for x, y in ((205, 430), (455, 505), (760, 360), (995, 440), (430, 370), (745, 510), (140, 520), (1060, 530)):
            c.emoji('🌳', x, y, 30, alpha=0.75)
        _bg_cache[key] = c.img
    return _bg_cache[key]


def map_layout(territories, wars):
    """Розкладає території з бази по місцях на карті. Повертає (points, extra_count)."""
    used = {}
    points = []
    extras = list(_EXTRA_SLOTS)
    for t in territories:
        btype = t.get('bonus_type')
        slot = TERRITORY_SLOTS.get(btype)
        if slot and btype not in used:
            used[btype] = True
            xy, icon = slot[2], slot[1]
        elif extras:
            xy = extras.pop(0)
            icon = slot[1] if slot else '📍'
        else:
            continue
        points.append(dict(name=t['name'], icon=icon, xy=xy, owner=t.get('guild_name'),
                           owner_id=t.get('owner_guild_id'), income=t.get('income_per_hour', 0),
                           btype=btype, id=t.get('id')))
    for btype, (name, icon, xy) in TERRITORY_SLOTS.items():
        if btype not in used:
            points.append(dict(name=name, icon=icon, xy=xy, owner=None, owner_id=None,
                               income=_BASE_INCOME[btype], btype=btype, id=None))
    shown = sum(1 for t in territories if any(p['id'] == t.get('id') for p in points))
    return points, len(territories) - shown


def render_territory_map(data, lang='uk'):
    """data: points (з map_layout), wars=[(territory_id, attacker_score, defender_score)], hidden"""
    t = lambda s: _tr(s, lang)
    W, H = 1200, 850
    c = Canvas(W, H, _map_background(W, H))
    points = data['points']
    captured = [p for p in points if p['owner']]

    c.text(48, 62, t('Карта територій'), 'Bold', 42, (255, 255, 255))
    sub = f"{t('Територій')}: {len(points)} · {t('захоплено')}: {len(captured)} · {t('дохід щогодини')}"
    if data.get('hidden'):
        sub += f" · +{data['hidden']} {t('не вмістилось')}"
    c.text(50, 106, sub, 'Medium', 20, (170, 200, 175), max_w=1100)

    colors = {}
    for p in captured:
        k = p['owner_id'] or p['owner']
        if k not in colors:
            colors[k] = _GUILD_COLORS[len(colors) % len(_GUILD_COLORS)]

    by_id = {p['id']: p for p in points if p['id']}
    # дороги між сусідніми точками (кожна з'єднана з двома найближчими)
    roads = set()
    for i, p in enumerate(points):
        near = sorted(range(len(points)), key=lambda j: math.dist(p['xy'], points[j]['xy']))[1:3]
        for j in near:
            roads.add(tuple(sorted((i, j))))
    for i, j in roads:
        c.line([points[i]['xy'], points[j]['xy']], (200, 186, 140), 5)

    for p in points:
        x, y = p['xy']
        col = colors.get(p['owner_id'] or p['owner'], (150, 160, 150)) if p['owner'] else (150, 160, 150)
        g = _glow(col + ((120,) if p['owner'] else (40,)), 70, 18)
        c.paste(g, x - g.width / S / 2, y - g.height / S / 2)
        c.circle(x, y, 44, fill=(255, 255, 255), outline=col, width=6)
        c.emoji_c(p['icon'], x, y, 46)
        name = t(p['name'])
        own = p['owner'] or t('вільна')
        unit = t('XP/год') if p['btype'] == 'xp' else t('монет/год')
        sub = f"{own} · {_fmt(p['income'])} {unit}"
        nw = min(240, c.measure(name, 'Bold', 20))
        sw = min(222, c.measure(sub, 'SemiBold', 16)) + 18
        w = max(nw, sw) + 28
        c.rect((x - w / 2, y + 52, x + w / 2, y + 110), 18, fill=(20, 30, 24, 225))
        c.text(x, y + 68, name, 'Bold', 20, (255, 255, 255), anchor='m', max_w=240)
        c.circle(x - sw / 2 + 5.5, y + 95, 5.5, fill=col)
        c.text(x - sw / 2 + 18, y + 95, sub, 'SemiBold', 16, (225, 232, 222), max_w=222)

    for tid, a, d in data.get('wars', []):
        p = by_id.get(tid)
        if not p:
            continue
        x, y = p['xy']
        wx, wy = x - 64, y - 40
        c.rect((wx - 54, wy - 16, wx + 54, wy + 16), 16, fill=(200, 40, 50), outline=(255, 255, 255), width=2)
        c.text(wx, wy, f"⚔️ {a}:{d}", 'Bold', 18, (255, 255, 255), anchor='m')

    lx, ly = 48, H - 40
    legend = []
    seen = set()
    for p in captured:
        k = p['owner_id'] or p['owner']
        if k not in seen:
            seen.add(k)
            legend.append((p['owner'], colors[k]))
    legend.append((t('вільна'), (150, 160, 150)))
    for name, col in legend[:6]:
        w = min(200, c.measure(name, 'SemiBold', 20))
        if lx + 32 + w > W - 230:
            break
        c.circle(lx + 11, ly, 11, fill=col)
        c.text(lx + 32, ly, name, 'SemiBold', 20, (235, 240, 230), max_w=200)
        lx += 32 + w + 28
    c.text(W - 48, ly, '/guild_territories', 'Medium', 18, (150, 180, 155), anchor='r')
    return c.to_jpeg()


# ================================================================ відправка

RENDERERS = {
    'ny': render_ny_ladder,
    'pig': render_pig,
    'map': render_territory_map,
}

_file_ids = OrderedDict()


def render(kind, data, lang='uk'):
    with _render_lock:
        t0 = time.time()
        buf = RENDERERS[kind](data, lang)
        ms = int((time.time() - t0) * 1000)
    logger.info(f"🖼 Картинка {kind} ({lang}) намальована за {ms} мс, {buf.getbuffer().nbytes // 1024} КБ")
    return buf, ms


def send_card(bot, message, kind, data, caption, reply_markup=None):
    """Відправляє картинку у відповідь на message. Повертає повідомлення або None (тоді шли текст)."""
    try:
        import i18n
        lang = i18n.current_lang(message.chat.id)
        caption = i18n.translate(caption, lang)
        if reply_markup is not None:
            reply_markup = i18n.translate_markup(reply_markup, lang)
    except Exception:
        lang = 'uk'
    chat_id = message.chat.id
    key = hashlib.sha1(repr((kind, lang, data)).encode('utf-8')).hexdigest()
    kw = dict(caption=caption[:1024], reply_to_message_id=message.message_id,
              allow_sending_without_reply=True, reply_markup=reply_markup)
    fid = _file_ids.get(key)
    if fid:
        try:
            return bot.send_photo(chat_id, fid, **kw)
        except Exception as e:
            logger.warning(f"⚠️ Повторна картинка {kind} не пішла, малюю заново: {e}")
            _file_ids.pop(key, None)
    try:
        try:
            bot.send_chat_action(chat_id, 'upload_photo')
        except Exception:
            pass
        buf, _ = render(kind, data, lang)
        msg = bot.send_photo(chat_id, buf, **kw)
        try:
            _file_ids[key] = msg.photo[-1].file_id
            if len(_file_ids) > 500:
                _file_ids.popitem(last=False)
        except Exception:
            pass
        return msg
    except Exception as e:
        logger.error(f"❌ Картинка {kind} не вдалася, шлю текст: {e}", exc_info=True)
        return None


# ---------------------------------------------------------------- приклад даних і прогрів

SAMPLE = {
    'ny': dict(player='Борис Хрякович', chat='Трешня', flakes=37, days_left=31, period='01.12 – 14.01',
               tiers=[(10, '💰 100 монет', 'claimed'), (25, '🍎 Вітаміни ×3', 'ready'),
                      (50, '🎅 скін «Дід Хряк»', 'locked'), (100, '☃️ скін «Сніговий кабан»', 'locked')]),
    'pig': dict(name='Борис Хрякович 🐽', owner='@kyrylo', chat='Трешня', rank=2, total=17, weight=248,
                max_weight=261, feed_count=143, duels_won=31, duels_lost=12, skin_key='santa_hog',
                skin_name='🎅 Дід Хряк', skin_icon='🎅', feed_ready=False, feed_left='3 год 20 хв',
                history=[201, 205, 204, 212, 218, 216, 224, 229, 231, 236, 233, 240, 244, 248]),
}


def _sample_map():
    terr = [
        dict(id=1, name='Шахта', bonus_type='coins', guild_name='Хрюкодав', owner_guild_id=1, income_per_hour=50),
        dict(id=2, name='Замок', bonus_type='power', guild_name='Свинарник', owner_guild_id=2, income_per_hour=100),
        dict(id=3, name='Храм', bonus_type='blessing', guild_name='Сало Клан', owner_guild_id=3, income_per_hour=75),
        dict(id=4, name='Ринок', bonus_type='trade', guild_name='Хрюкодав', owner_guild_id=1, income_per_hour=120),
    ]
    points, hidden = map_layout(terr, [])
    return dict(points=points, wars=[(4, 3, 2)], hidden=hidden)


def warmup():
    """Малює всі картинки один раз: прогріває кеш фонів і пише в лог реальний час на сервері."""
    try:
        times = {}
        for kind in ('ny', 'pig', 'map'):
            data = SAMPLE.get(kind) or _sample_map()
            _, times[kind] = render(kind, data, 'uk')
        _, times['ny-again'] = render('ny', SAMPLE['ny'], 'uk')
        logger.info(f"🖼 Прогрів картинок: {times} мс")
    except Exception as e:
        logger.error(f"❌ Прогрів картинок не вдався: {e}", exc_info=True)


if __name__ == '__main__':
    import sys
    logging.basicConfig(level=logging.INFO)
    out = sys.argv[1] if len(sys.argv) > 1 else '.'
    for kind in ('ny', 'pig', 'map'):
        data = SAMPLE.get(kind) or _sample_map()
        buf, ms = render(kind, data, 'uk')
        open(os.path.join(out, f'{kind}.jpg'), 'wb').write(buf.read())
