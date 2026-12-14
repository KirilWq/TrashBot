"""
🐷 Свинячі гіфки для TrashBot.

- /pig      випадкова гіфка зі свинею (усі джерела)
- /piglet   милі поросята
- /svinki   гіфка з каналів свинок у Telegram (svinki0, СвиноКолодязь)
- /pigtime  щоденна свиня в чат у вибраний час

Джерела:
1. Список гіфок з GIPHY (прямі посилання media.giphy.com). Під час старту
   кожне посилання перевіряється, неробочі викидаються.
2. Публічні канали Telegram: бот читає їхню веб-версію (t.me/s/...),
   збирає пости з відео/гіфками. Бот не учасник цих каналів, тож copy_message
   не працює: сервер сам завантажує відео поста з його публічної сторінки
   (t.me/канал/номер?embed=1) і надсилає файл. Після першої відправки
   Telegram дає file_id, і далі пост летить миттєво.
   Пост без відео або з помилкою більше не пропонується.
3. Якщо задано GIPHY_API_KEY (безкоштовний ключ GIPHY), ще й пошук на GIPHY.
"""
import html as _html
import io
import logging
import os
import random
import re
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone

import requests

logger = logging.getLogger(__name__)

DEFAULT_TZ = 'Europe/Kiev'
CHANNELS = ('svinki0', 'SvinoKolodyaz')
CHANNEL_PAGES = 25            # скільки сторінок по ~20 постів читати з кожного каналу
CHANNEL_REFRESH = 12 * 3600   # як часто оновлювати список постів
UA = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/124.0 Safari/537.36')

# id гіфки на GIPHY, тип ('cute' милі поросята / 'fun' смішні)
GIPHY_GIFS = [
    ('9qagkyDgg7RM4', 'fun'),  # peppa pig
    ('4HRjNjZnuGDPDgl1Lk', 'fun'),  # john pork
    ('ThCpqjXJw862c', 'cute'),  # Pig Piglet GIF
    ('OKCUZ2z8KTzAojODMa', 'cute'),  # Happy Dance Floor pig cute
    ('YbAFzdjLjY9scPDzGF', 'fun'),  # masked dancer pig
    ('1yjqpYcPkZfdzVU9bL', 'fun'),  # exercise pig
    ('28LHIcHtlECcucCrZ1', 'fun'),  # pig life
    ('EDcNia37voXwnh0DAa', 'fun'),  # dance pig
    ('wGa98qHoxOjLi', 'cute'),  # Pig Piglet GIF
    ('LHBfOi4svPgMFhhDyS', 'fun'),  # happy pigs
    ('JZ4G1BlzJPCMM', 'fun'),  # pig GIF
    ('mY4uM2SY60BJC', 'cute'),  # piglets baby pigs
    ('3X3JaTDVqY8RG', 'fun'),  # excited pig
    ('twG2m3mewlRvi', 'fun'),  # pig weee
    ('DvL5nyL7HVND2', 'cute'),  # piglet
    ('pexttYvpxc1UqyvXNT', 'cute'),  # sleep pig
    ('kkfSbyXbDAuhPQ3n1u', 'fun'),  # piggy
    ('qxkWWoBKK4jXG', 'fun'),  # pig
    ('fnUk7NWX4X5o7lwcRr', 'fun'),  # piggy dance
    ('yeW0vQeBVTJWVXwSSL', 'fun'),  # smiling pig
    ('NjpYvzArDbz0Y', 'fun'),  # porky pig
    ('li9stFLBFcRqg', 'cute'),  # piglets
    ('auQkjYcyWMhIQ', 'cute'),  # pig piglet
    ('RRcI5Ny1uPH0I', 'cute'),  # piglet
    ('X3n7JP4HHuJLa', 'cute'),  # piglet
    ('N6qooOEjfnTq0', 'fun'),  # pig piggy
    ('c85Ke5MKNGiWO8DTOS', 'fun'),  # happy pig
    ('mrbgOUMkswCli', 'fun'),  # piggies
    ('l2Sq8roOxmQKH12cE', 'fun'),  # south park piggy
    ('A36zwWbsZ1JCg', 'fun'),  # door rubbing piggy
    ('ST6P05FwdjmYE', 'fun'),  # piggies
    ('xmjMkoO9Hc4wsYMsYs', 'fun'),  # oh no piggy
    ('ZFuPxYpT4qYOWnDAno', 'fun'),  # hungry pig
    ('9P5h1I3s8nev4jDTZs', 'fun'),  # year of the pig
    ('htCcAYoYRGocU', 'cute'),  # piggy cute piglet
    ('McbMxF8Rs3ZzrMvd8C', 'cute'),  # sweet pig
    ('86hPuftkPSH0uveRoP', 'cute'),  # cute pig
    ('qLAJmaBxZnofiiExFh', 'fun'),  # loop pig
    ('YgmXFkPtTPG1y', 'cute'),  # cute pig
    ('VU1lVa9OpmEHm', 'fun'),  # piggy
    ('blLnJWpcFN9p6', 'fun'),  # rider hog
    ('11xficVBgcJfnq', 'fun'),  # pool pig
    ('LSQjPniAHL31zPrXB0', 'fun'),  # pig in mud
    ('sgrjZcdbS85fJRSfwy', 'fun'),  # peppa
    ('23ew84DK3kjBO4okUX', 'fun'),  # pig splashing
    ('pI9ByT1pDKpgs', 'fun'),  # bath piggy
    ('AIVFWIkYQyzZAWEZlu', 'fun'),  # pig in mud
    ('115YFB5uEmH9jW', 'fun'),  # piggy in water
    ('SE8QTw7wYnE3S8X3Qc', 'fun'),  # lazy pig
    ('vMDRjOuaNGds4', 'cute'),  # tiny pig swimming
    ('e9C2t8UTqHWa6q7N3P', 'fun'),  # mummy pig
    ('V1sRwKavwnVxS', 'cute'),  # baby pigs
    ('u34NAQE27bmbC', 'cute'),  # piglets
    ('oXsN81mo4plRtl24QT', 'fun'),  # gunda pig
    ('l0HlMZrXA2H7aqpwI', 'fun'),  # sing rosita pig
    ('VtnJ9odE7S0CWlNSyx', 'fun'),  # pig eating
    ('L9AqjFr6H4iaY', 'cute'),  # sleeping pig lip flick
    ('13d2I3nReDZOrC', 'cute'),  # piglets
    ('olgeswTlVqYJiYzYEF', 'fun'),  # pig smile
    ('BxrKxfsa5a1B6sv4HL', 'fun'),  # pig cracking up
    ('zCW5K3eeyAoEArJAXB', 'fun'),  # pig eating
    ('eK9LgFU49sDeEXfnFF', 'fun'),  # piggy eating
    ('DRI4dtTDzY3Kw', 'fun'),  # funny pig laughing
    ('xnQU5pDVvRFQsiQgm1', 'fun'),  # john pork
    ('8cGPFWcvqv98Vpk8xr', 'fun'),  # hallmark pig
    ('CyCfvmJr1cBZm', 'fun'),  # peppa
    ('8qfrIDsi7M0Ew', 'cute'),  # pink piggy
    ('1X4A8d96x0b8x98Q2Y', 'cute'),  # aww piglet
    ('Ver3sfOcSg9GWEd7cw', 'fun'),  # tuntun pig
    ('GUdYcKnKCIhBVxhr6X', 'fun'),  # gordon pig
    ('GEePldWqNVRPn5dGLB', 'cute'),  # cute piglet
    ('nVMQWJ8hzI9awoyCpc', 'cute'),  # pig love
    ('yEktkaaGsDvYQ', 'cute'),  # piglets
    ('m8AzCBar1YmIukyGSB', 'fun'),  # cartoon pig pumpkin
    ('n2xphDG4TVvi0', 'fun'),  # box pig
    ('xXqpuURrhGEyZr1BGj', 'cute'),  # hamlet piglet wtf
    ('lVWE7MfPIWLsI', 'cute'),  # piglets
    ('WEB8k7UGBVfFe', 'cute'),  # piglet love
    ('oTNoCOYOd2vxCyJPYd', 'fun'),  # pig orakel
    ('kIOm1qCwpNlO8', 'cute'),  # piglet
    ('kXL6WANu2vhxm', 'cute'),  # piglet
    ('fSD3yT23GL0SPqEIqF', 'fun'),  # fat pig hungry
    ('Nu85rJG7JQPRe', 'fun'),  # 90s pig gordy
    ('8qABb3dgjun8PdNirg', 'fun'),  # pig in bikini
    ('kQyrHbYXUCnwtmEi1T', 'fun'),  # pet pig eating
    ('gIYVDvaWqNWJB9K1y6', 'fun'),  # style pig
    ('Emp6vfM3aBL7ymCcwV', 'fun'),  # pigs best friends
    ('5Gvgk99Rzol0oFR2kN', 'fun'),  # john pork eat
    ('xxDQyjezm0ClUtcyzp', 'fun'),  # cool pig mafia
    ('Y0qpYjrIPL4uBlsBzV', 'fun'),  # pig cory
    ('ddGy9Dv5GDCV8GgWQr', 'fun'),  # afro pig
    ('DUFoRJGzoR6fHHAR9c', 'cute'),  # cute pig viralhog
    ('l2YWBLA72M4mTk5MY', 'fun'),  # christmas story pig
    ('ateoIuZ8jvhyOUFwoD', 'cute'),  # sleep pig lazy
    ('0il7rvDDOGi8nS9wHY', 'fun'),  # pig shocked
    ('0reDndAJpMQNPd2QGA', 'fun'),  # pig
    ('Pn9CKfYqBUTJrKixgh', 'fun'),  # gunda pig
    ('BY7kOvbDp2nrW', 'fun'),  # comida pig
    ('44cbEVuU6FJzAsGjP6', 'fun'),  # pig drinking
    ('5nrVTxu0G5kGQjCC6b', 'cute'),  # dodo piglet
    ('oxJ154cDfWGBy', 'fun'),  # peppa
    ('twqzlAECHO8FIGSppv', 'fun'),  # pigs feeding
    ('0KEi8oNnX9mQW6ijPt', 'fun'),  # pig snuffling
    ('pzWoWeQFpXGnSvHKQC', 'fun'),  # masked pig dance
    ('5NpxMDTLLA1QQ', 'cute'),  # baby pig
    ('l2JJImcdoIIJWaqsw', 'cute'),  # awww piglet
    ('xX0RwSMb5xeerVNG0x', 'cute'),  # baby piglet
    ('j7rY8Gvi2SLm0', 'fun'),  # piggy
    ('pAl9mFwraN9rq', 'cute'),  # sleeping pig
    ('cxsTxCxBaZmyk', 'cute'),  # tiny piglet
    ('5QMOICVmXremPSa0k7', 'fun'),  # pig money run
    ('xT1R9H5nGOZIXreKJ2', 'fun'),  # hey arnold pig
    ('U82bSaJlqnsoU', 'fun'),  # rider hog
    ('hTglyDb0Fb7DXIqTI8', 'cute'),  # running piglet
    ('PMV64MwhDMM2YAzLaL', 'cute'),  # dodo piglets
    ('7lKUAaDLNmDnhqaxxG', 'fun'),  # pig fall
    ('Eoc9uVCqn0CX9yef6a', 'fun'),  # scary pig
    ('mgmqtuvSDog9zT9zfW', 'fun'),  # running pig
    ('3o6nUN2nW1f01pkGJy', 'fun'),  # flying pig
    ('gzeSLffFvCHNns2mMP', 'fun'),  # pig wow
    ('5vqCHbd8fLDpu', 'fun'),  # oink
    ('77nxcriRmKAFu9bdpy', 'fun'),  # pig nike
    ('qQ8FvvRsnUNZRtjQfv', 'fun'),  # im out pig
    ('S4RoO8e4hzbAA', 'fun'),  # squeal
    ('1Rj8Yw24rIybzR7i58', 'cute'),  # pink pig
    ('l0DAGTmMaiBg0ILe0', 'fun'),  # cartoon pig
    ('4vxXA57vTNMoe38Zch', 'cute'),  # pigs cute
    ('0mEhqMCmMTTaxyzygL', 'fun'),  # miss piggy eating
    ('XCmy9kOLV6hZOcsrSe', 'fun'),  # pig eating
    ('iHp4ixVDtRpaE', 'fun'),  # piggy
    ('IdsVMlO8mvYSSuYWrK', 'fun'),  # chocolate pig
    ('5zqcNINHItHyvDrCQr', 'fun'),  # pigs dinner
    ('N02cTGkpjTznRbzTY1', 'fun'),  # dwight pig snout
    ('q8CNLxZpJKjNPrORxD', 'fun'),  # feeding pigs
    ('uWzYTCbhN9PFOUN6l7', 'cute'),  # dodo piglets
    ('CDMe5rnR7ZRx6', 'fun'),  # piggy
    ('zaTyahdil6L3U5iPDn', 'fun'),  # pig snuffling
    ('FywR4Bi2NAhBjdcnzL', 'fun'),  # pig eating
    ('fXJE9kHBjrzEIPY20D', 'fun'),  # feral hogs
    ('1iwx0fj4q01QSrEm1w', 'fun'),  # wild boar rainbow
    ('ZauimSDoiGpoRbDFTq', 'fun'),  # hog riding a pig
    ('NPGKzdZk9mOB9TYk2C', 'fun'),  # pig eating
    ('RI5IsOYD1C43knUkhz', 'fun'),  # warthog beast mode
    ('Me8FzKWGBlticgxSRZ', 'fun'),  # wild pig family
    ('iP4AvTwon2SlO', 'fun'),  # wild boar
    ('SgvK7OKiakiHXIAO3U', 'fun'),  # cartoon boar
    ('qmrjV6Wg23vB6', 'fun'),  # wild boars
    ('K3TH60E3dbaF1Ago5w', 'fun'),  # boar peekaboo
    ('hQoLK0ZNX5CPGLH88z', 'fun'),  # wild pig dance
    ('ZTXf6xQd5Es6Uujmv2', 'fun'),  # pigs walking
    ('1tvh91VGovSv6vrxkW', 'fun'),  # wild boar what
    ('17g3SnBqaGyqztOv57', 'fun'),  # warthog fight
    ('w1f8Tqo4UXmhFagG5g', 'fun'),  # miss piggy
    ('IejSXacvYZ7Lf2g4wC', 'fun'),  # spin pig shrek
    ('GnaM4hu06Jfqk2BC6g', 'fun'),  # pig piggy bread tree
    ('tPPBPNPZvR0vneqQtf', 'fun'),  # clap pig
    ('XEJ5dzupGn6ObyEseP', 'fun'),  # turtle piggy
    ('G4xY1wpVJgw60HEX5q', 'fun'),  # pig finger guns
    ('Vv4tl5vHMf1T1F9aaq', 'fun'),  # john pork
    ('QLp0GzWVStA8rI9aLg', 'fun'),  # pig wink mullet
    ('e9dQv5dcmobbRMSjPQ', 'fun'),  # scared peppa
    ('vN7N5CydPhvDxhRs89', 'fun'),  # john pork
    ('TstLdEjBd1KaYVuOFs', 'fun'),  # john pork
    ('afpAHreRfDa7nd3Sbt', 'fun'),  # tuff peppa
    ('FvylMdyqrWV8GmMZSS', 'fun'),  # brave pig
    ('tbQoDiFscVh8k', 'fun'),  # peppa
    ('hPcdTMM1kXQR6ng4il', 'fun'),  # gamer pig
    ('4bHUrHmiDV0LS', 'fun'),  # bed pig
    ('ZXlDOOsfV0a8U', 'cute'),  # pet pig sleeping
    ('uZ0QD8kPMY8yoFqXAL', 'fun'),  # pigs in a barn
    ('kfcQ1GbfDLOzfyfrQC', 'fun'),  # tired pig
    ('aOrHKC88I6vgk', 'fun'),  # porky pig
    ('TGceBE4tsR50bD1WhI', 'cute'),  # sleeping piglet
    ('3oGRFq5GHUwIYoPIRi', 'cute'),  # cute pig sleeping
    ('l3fQueO8cHyZl2Pvi', 'fun'),  # sing rosita
    ('7zL3MGdlcExHEWPJ7g', 'fun'),  # dancing pig
    ('3o7btXCa8MPS7NmyVG', 'fun'),  # charlottes web pig
    ('bSVYTkOexUvwJZIei2', 'fun'),  # dancing pig
    ('VAPwbK9ZfB3pOQ7sgP', 'fun'),  # masked pig dance
    ('l0HlF3dyj6zAwYodq', 'fun'),  # sing rosita
    ('l4JyKJatpJ78vC1kA', 'fun'),  # sing rosita
    ('ufg7fX0UzMgHC', 'cute'),  # rihanna piglet
    ('l4JyZQNxgBu11mRgc', 'fun'),  # sing rosita
    ('cNYN2Z93rFmiIOcoNV', 'fun'),  # pig mic drop
    ('YxLyKSVtp4WoU', 'cute'),  # winnie piglet
]

# Пости з відео/гіфками, знайдені вручну (на випадок, якщо веб-версія каналу недоступна)
CHANNEL_SEED = {
    'svinki0': [5719, 5721, 5724, 5727, 5728, 5730, 5731, 5734, 5736, 5739, 5742, 5744,
                5747, 5748, 5749, 5750, 5751, 5752, 5756, 5757, 5758],
    'SvinoKolodyaz': [1130, 1134, 1135, 1137, 1143, 1144, 1145, 1149, 1150, 1158, 1160, 1161],
}

_lock = threading.RLock()
_giphy_ok = {}        # id -> url, що відповідає
_giphy_checked = False
_bad_giphy = set()
_file_ids = {}        # ключ -> file_id від Telegram (швидше за повторну відправку)
_channel_posts = {ch: set(CHANNEL_SEED.get(ch, [])) for ch in CHANNELS}
_bad_posts = set()    # (channel, id)
_dead_channels = set()
_recent = {}          # chat_id -> deque останніх ключів, щоб не повторюватись
_last_cmd = {}        # chat_id -> час останньої команди (антиспам)


def _session():
    s = requests.Session()
    s.headers['User-Agent'] = UA
    return s


# ---------------- GIPHY ----------------

def _giphy_urls(gid):
    return (f'https://media.giphy.com/media/{gid}/giphy.mp4',
            f'https://media.giphy.com/media/{gid}/giphy.gif')


def _check_url(s, url):
    try:
        r = s.head(url, timeout=15, allow_redirects=True)
        ctype = r.headers.get('Content-Type', '')
        size = int(r.headers.get('Content-Length') or 0)
        return r.status_code == 200 and (ctype.startswith('video/') or ctype.startswith('image/')) \
            and size < 19 * 1024 * 1024
    except Exception:
        return False


def check_giphy():
    """Перевіряє кожне посилання GIPHY і лишає лише робочі."""
    global _giphy_checked
    s = _session()
    ok = {}
    for gid, _tag in GIPHY_GIFS:
        for url in _giphy_urls(gid):
            if _check_url(s, url):
                ok[gid] = url
                break
    with _lock:
        _giphy_ok.clear()
        _giphy_ok.update(ok)
        _giphy_checked = True
    logger.info(f"🐷 Свинячі гіфки GIPHY: робочих {len(ok)} з {len(GIPHY_GIFS)}")
    bad = [g for g, _ in GIPHY_GIFS if g not in ok]
    if bad:
        logger.info(f"🐷 Неробочі гіфки GIPHY: {', '.join(bad[:40])}")


def _giphy_api_search(query):
    """Запасний варіант: пошук на GIPHY, якщо задано GIPHY_API_KEY."""
    key = os.environ.get('GIPHY_API_KEY')
    if not key:
        return None
    try:
        r = requests.get('https://api.giphy.com/v1/gifs/random',
                         params={'api_key': key, 'tag': query, 'rating': 'pg-13'}, timeout=10)
        data = r.json().get('data') or {}
        gid = data.get('id')
        return gid
    except Exception as e:
        logger.warning(f"⚠️ GIPHY API: {type(e).__name__}")
        return None


# ---------------- Канали Telegram ----------------

_POST_RE = re.compile(r'data-post="([A-Za-z0-9_]+)/(\d+)"')
_VIDEO_RE = re.compile(r'<video[^>]*?\ssrc="([^"]+)"')
MAX_VIDEO = 19 * 1024 * 1024
_video_urls = {}      # (channel, id) -> пряме посилання на відео (живе кілька годин)


def _parse_channel_page(html, channel):
    """Повертає ({id: video_url}, найменший id на сторінці)."""
    found = {}
    ids = []
    matches = list(_POST_RE.finditer(html))
    for i, m in enumerate(matches):
        if m.group(1).lower() != channel.lower():
            continue
        end = matches[i + 1].start() if i + 1 < len(matches) else len(html)
        block = html[m.end():end]
        pid = int(m.group(2))
        ids.append(pid)
        v = _VIDEO_RE.search(block)
        if v:
            found[pid] = _html.unescape(v.group(1))
    return found, (min(ids) if ids else None)


def _post_video_url(s, ch, pid):
    """Свіже посилання на відео поста з його публічної сторінки."""
    r = s.get(f'https://t.me/{ch}/{pid}', params={'embed': '1', 'mode': 'tme'}, timeout=20)
    if r.status_code != 200:
        return None
    v = _VIDEO_RE.search(r.text)
    return _html.unescape(v.group(1)) if v else None


def _download(s, url):
    with s.get(url, timeout=40, stream=True) as r:
        if r.status_code != 200:
            return None
        ctype = r.headers.get('Content-Type', '')
        if ctype and not (ctype.startswith('video/') or ctype.startswith('image/')
                          or ctype.startswith('application/octet-stream')):
            return None
        buf = io.BytesIO()
        for chunk in r.iter_content(256 * 1024):
            buf.write(chunk)
            if buf.tell() > MAX_VIDEO:
                return None
        if buf.tell() < 1000:
            return None
        buf.seek(0)
        buf.name = 'pig.mp4'
        return buf


def _channel_media(ch, pid):
    """Файл відео поста (BytesIO) або None."""
    s = _session()
    url = _video_urls.get((ch, pid))
    data = None
    if url:
        try:
            data = _download(s, url)
        except Exception:
            data = None
    if data is None:
        url = _post_video_url(s, ch, pid)
        if not url:
            raise ValueError('у пості немає відео')
        _video_urls[(ch, pid)] = url
        data = _download(s, url)
        if data is None:
            raise ValueError('відео не завантажилось або завелике')
    return data


def refresh_channels():
    s = _session()
    for ch in CHANNELS:
        posts = {}
        before = None
        pages = 0
        try:
            while pages < CHANNEL_PAGES:
                url = f'https://t.me/s/{ch}' + (f'?before={before}' if before else '')
                r = s.get(url, timeout=20)
                if r.status_code != 200:
                    logger.warning(f"⚠️ Канал {ch}: HTTP {r.status_code}")
                    break
                found, oldest = _parse_channel_page(r.text, ch)
                pages += 1
                posts.update(found)
                if not oldest or oldest <= 1 or (before and oldest >= before):
                    break
                before = oldest
                time.sleep(1.5)
        except Exception as e:
            logger.warning(f"⚠️ Канал {ch}: {type(e).__name__}")
        with _lock:
            if posts:
                for pid, url in posts.items():
                    _video_urls[(ch, pid)] = url
                _channel_posts[ch] = (set(posts) | set(CHANNEL_SEED.get(ch, []))) - {p for c, p in _bad_posts if c == ch}
        logger.info(f"🐷 Канал {ch}: {pages} стор., постів з гіфками/відео {len(posts)}, "
                    f"у пулі {len(_channel_posts.get(ch, ()))}")


def _self_test_channels():
    """Пробує завантажити по одному відео з кожного каналу й пише результат у лог."""
    for ch in CHANNELS:
        with _lock:
            posts = sorted(_channel_posts.get(ch, ()), reverse=True)[:5]
        for pid in posts:
            try:
                data = _channel_media(ch, pid)
                logger.info(f"🐷 Перевірка каналу {ch}: пост {pid} завантажено, {len(data.getvalue()) // 1024} КБ")
                break
            except Exception as e:
                logger.info(f"🐷 Перевірка каналу {ch}: пост {pid} не вийшов ({str(e)[:80]})")


def _background_sources():
    try:
        check_giphy()
    except Exception as e:
        logger.error(f"❌ Перевірка гіфок GIPHY: {e}")
    while True:
        try:
            refresh_channels()
        except Exception as e:
            logger.error(f"❌ Оновлення каналів свинок: {e}")
        _self_test_channels()
        time.sleep(CHANNEL_REFRESH)


# ---------------- Відправка ----------------

def _candidates(kind):
    """Список (тип, ключ, дані) для вибору."""
    with _lock:
        giphy = []
        for gid, tag in GIPHY_GIFS:
            if gid in _bad_giphy:
                continue
            if _giphy_checked and gid not in _giphy_ok:
                continue
            if kind == 'cute' and tag != 'cute':
                continue
            if kind == 'channel':
                break
            giphy.append(('giphy', f'g:{gid}', gid))
        chan = []
        if kind in ('any', 'channel'):
            for ch, posts in _channel_posts.items():
                if ch in _dead_channels:
                    continue
                for p in posts:
                    if (ch, p) not in _bad_posts:
                        chan.append(('chan', f'c:{ch}:{p}', (ch, p)))
    if kind == 'channel':
        return chan
    if kind in ('cute', 'giphy'):
        return giphy
    # 'any': приблизно навпіл GIPHY і канали
    if chan and giphy:
        return giphy if random.random() < 0.5 else chan
    return giphy or chan


def _pick(chat_id, kind):
    pool = _candidates(kind)
    if not pool:
        return None
    recent = _recent.setdefault(chat_id, deque(maxlen=40))
    fresh = [c for c in pool if c[1] not in recent] or pool
    choice = random.choice(fresh)
    recent.append(choice[1])
    return choice


def _send_one(bot, chat_id, item, caption=None, reply_to=None):
    src, key, data = item
    if src == 'giphy':
        gid = data
        media = _file_ids.get(key) or _giphy_ok.get(gid) or _giphy_urls(gid)[0]
        msg = bot.send_animation(chat_id, media, caption=caption, reply_to_message_id=reply_to,
                                 allow_sending_without_reply=True)
        anim = getattr(msg, 'animation', None) or getattr(msg, 'document', None) or getattr(msg, 'video', None)
        if anim is not None:
            _file_ids[key] = anim.file_id
        return msg
    ch, pid = data
    media = _file_ids.get(key) or _channel_media(ch, pid)
    msg = bot.send_animation(chat_id, media, caption=caption, reply_to_message_id=reply_to,
                             allow_sending_without_reply=True)
    anim = getattr(msg, 'animation', None) or getattr(msg, 'video', None) or getattr(msg, 'document', None)
    if anim is not None:
        _file_ids[key] = anim.file_id
    return msg


def _mark_bad(item, err):
    src, key, data = item
    text = str(err)
    with _lock:
        if src == 'giphy':
            _file_ids.pop(key, None)
            _bad_giphy.add(data)
        else:
            ch, pid = data
            _file_ids.pop(key, None)
            _video_urls.pop((ch, pid), None)
            _bad_posts.add((ch, pid))
    logger.info(f"🐷 Пропускаю {key}: {text[:150]}")


def _is_chat_problem(err):
    text = str(err).lower()
    return any(s in text for s in ('bot was blocked', 'bot was kicked', 'not enough rights',
                                   'have no rights', 'chat_write_forbidden', 'need administrator rights',
                                   'group chat was upgraded', 'user is deactivated'))


def send_random(bot, chat_id, kind='any', caption=None, reply_to=None, tries=6):
    """Надсилає випадкову свиню. Повертає True, якщо вдалося.
    Якщо канали підвели, бере гіфку з GIPHY, щоб свиня все одно прийшла."""
    last = None
    cur = kind
    chan_fails = 0
    for _ in range(tries + 2):
        item = _pick(chat_id, cur)
        if item is None:
            if cur in ('any', 'channel'):
                cur = 'giphy'
                continue
            break
        try:
            _send_one(bot, chat_id, item, caption=caption, reply_to=reply_to)
            return True
        except Exception as e:
            if _is_chat_problem(e):
                raise
            last = e
            _mark_bad(item, e)
            if item[0] == 'chan':
                chan_fails += 1
                if cur == 'any' or chan_fails >= 3:
                    cur = 'giphy'
    # Запасний варіант: GIPHY API, якщо є ключ
    gid = _giphy_api_search('piglet' if kind == 'cute' else 'pig')
    if gid:
        try:
            bot.send_animation(chat_id, _giphy_urls(gid)[0], caption=caption,
                               reply_to_message_id=reply_to, allow_sending_without_reply=True)
            return True
        except Exception as e:
            last = e
    if last:
        logger.warning(f"⚠️ Не вдалося надіслати свиню в {chat_id}: {str(last)[:150]}")
    return False


def too_fast(chat_id, seconds=3):
    now = time.time()
    if now - _last_cmd.get(chat_id, 0) < seconds:
        return True
    _last_cmd[chat_id] = now
    return False


def pool_size():
    with _lock:
        g = len(_giphy_ok) if _giphy_checked else len(GIPHY_GIFS)
        c = sum(len(p) for ch, p in _channel_posts.items() if ch not in _dead_channels)
    return g, c


# ---------------- Щоденна свиня ----------------

def _tz(name):
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        return None


def local_now(tz_name):
    tz = _tz(tz_name)
    if tz is None:
        return datetime.now(timezone(timedelta(hours=2)))
    return datetime.now(tz)


def valid_tz(name):
    return _tz(name) is not None


def init_tables():
    from db import get_connection
    conn = get_connection()
    if not conn:
        return
    try:
        with conn.cursor() as cur:
            cur.execute('''
                CREATE TABLE IF NOT EXISTS pig_daily (
                    chat_id BIGINT PRIMARY KEY,
                    send_time TEXT NOT NULL,
                    tz TEXT NOT NULL DEFAULT 'Europe/Kiev',
                    enabled BOOLEAN NOT NULL DEFAULT TRUE,
                    last_sent TEXT,
                    set_by BIGINT,
                    updated_at BIGINT
                )
            ''')
        conn.commit()
        logger.info("✅ Таблиця pig_daily готова")
    except Exception as e:
        logger.error(f"❌ pig_daily: {e}")
    finally:
        conn.close()


def _db(query, params=(), fetch=False):
    from db import get_connection
    conn = get_connection()
    if not conn:
        return None
    try:
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall() if fetch else cur.rowcount
        conn.commit()
        return rows
    except Exception as e:
        logger.error(f"❌ pig_daily запит: {e}")
        return None
    finally:
        conn.close()


def get_schedule(chat_id):
    rows = _db('SELECT send_time, tz, enabled, last_sent FROM pig_daily WHERE chat_id = %s',
               (chat_id,), fetch=True)
    if not rows:
        return None
    t, tz, enabled, last = rows[0]
    return {'time': t, 'tz': tz, 'enabled': enabled, 'last_sent': last}


def set_schedule(chat_id, send_time, tz, user_id):
    """Зберігає час. Повертає True, якщо перша свиня буде вже сьогодні."""
    now = local_now(tz)
    today = now.date().isoformat()
    first_today = now.strftime('%H:%M') < send_time
    last = None if first_today else today
    res = _db('''
        INSERT INTO pig_daily (chat_id, send_time, tz, enabled, last_sent, set_by, updated_at)
        VALUES (%s, %s, %s, TRUE, %s, %s, %s)
        ON CONFLICT (chat_id) DO UPDATE SET send_time = EXCLUDED.send_time, tz = EXCLUDED.tz,
            enabled = TRUE, last_sent = EXCLUDED.last_sent, set_by = EXCLUDED.set_by,
            updated_at = EXCLUDED.updated_at
    ''', (chat_id, send_time, tz, last, user_id, int(time.time())))
    if res is None:
        return None
    return first_today


def disable_schedule(chat_id):
    return _db('UPDATE pig_daily SET enabled = FALSE, updated_at = %s WHERE chat_id = %s',
               (int(time.time()), chat_id))


def _claim(chat_id, today):
    """Позначає, що сьогодні вже надіслано. Захищає від подвійної відправки двома копіями бота."""
    rows = _db('''
        UPDATE pig_daily SET last_sent = %s
        WHERE chat_id = %s AND enabled AND (last_sent IS NULL OR last_sent <> %s)
        RETURNING chat_id
    ''', (today, chat_id, today), fetch=True)
    return bool(rows)


DAILY_CAPTIONS = [
    "🐷 Щоденна свиня прибула!",
    "🐽 Хрю! Твоя свиня на сьогодні.",
    "🐖 Свиня дня. Без неї день не почнеться.",
    "🐷 Час свині! Хрю-хрю.",
    "🐽 Доставка свиней, розпишіться.",
]


def _scheduler_loop(bot, translate):
    fails = {}
    while True:
        try:
            rows = _db('SELECT chat_id, send_time, tz, last_sent FROM pig_daily WHERE enabled',
                       fetch=True) or []
            for chat_id, send_time, tz, last_sent in rows:
                now = local_now(tz or DEFAULT_TZ)
                today = now.date().isoformat()
                if last_sent == today or now.strftime('%H:%M') < send_time:
                    continue
                if not _claim(chat_id, today):
                    continue
                late = (now.hour * 60 + now.minute) - (int(send_time[:2]) * 60 + int(send_time[3:]))
                caption = translate(random.choice(DAILY_CAPTIONS), chat_id)
                try:
                    ok = send_random(bot, chat_id, 'any', caption=caption)
                except Exception as e:
                    logger.warning(f"⚠️ Щоденна свиня: чат {chat_id} недоступний, вимикаю: {str(e)[:120]}")
                    disable_schedule(chat_id)
                    continue
                if ok:
                    logger.info(f"🐷 Щоденна свиня в {chat_id} ({send_time} {tz}"
                                f"{', запізнення ' + str(late) + ' хв' if late > 5 else ''})")
                    fails.pop((chat_id, today), None)
                else:
                    n = fails.get((chat_id, today), 0) + 1
                    fails[(chat_id, today)] = n
                    if n < 3:
                        # повернемо можливість спробувати ще раз
                        _db('UPDATE pig_daily SET last_sent = %s WHERE chat_id = %s',
                            (last_sent, chat_id))
        except Exception as e:
            logger.error(f"❌ Планувальник свиней: {e}")
        time.sleep(30)


def start(bot, translate):
    """Запускає фонові потоки: перевірку джерел і щоденну свиню."""
    init_tables()
    threading.Thread(target=_background_sources, daemon=True, name='pig-sources').start()
    threading.Thread(target=_scheduler_loop, args=(bot, translate), daemon=True,
                     name='pig-daily').start()
    logger.info("🐷 Свинячі гіфки запущено")
