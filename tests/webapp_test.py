"""Веб-застосунок у справжньому Chrome на розмір телефона: усі вкладки, світла й темна тема, три мови.
Справжня база (DATABASE_URL), фальшивий Telegram. Падає на помилках JS і API, горизонтальному
прокручуванні, нечитабельному тексті, дрібних кнопках і неперекладених рядках. Знімки: webapp-shots/.

Run: DATABASE_URL=postgresql://... python tests/webapp_test.py . (потрібні playwright і Google Chrome)."""
import os, sys, json, time, itertools, threading, logging, hmac, hashlib, urllib.parse
sys.path.insert(0, os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else '.'))
os.environ.setdefault('BOT_TOKEN', '123456:FAKE')
os.environ.setdefault('PORT', '18082')
os.environ['UPDATE_POSTS'] = '0'
from telebot import apihelper

SHOTS = os.environ.get('SHOTS_DIR', 'webapp-shots')
os.makedirs(SHOTS, exist_ok=True)
GROUP, UID = -100500, 111
_mid = itertools.count(9000)


def chat(cid):
    return {"id": cid, "type": "private" if cid > 0 else "supergroup", "title": "Pig Farm", "first_name": "A"}


class R:
    def __init__(s, res): s.status_code = 200; s._j = {"ok": True, "result": res}; s.text = json.dumps(s._j); s.reason = 'OK'
    def json(s): return s._j


def sender(method, url, params=None, files=None, **kw):
    m = url.rsplit('/', 1)[-1]
    cid = int((params or {}).get('chat_id', -100) or -100)
    if m == 'getMe': return R({"id": 999, "is_bot": True, "first_name": "TB", "username": "trash_bot"})
    if m == 'getChat': return R(chat(cid))
    if m == 'getUpdates': return R([])
    if m == 'createInvoiceLink': return R("https://t.me/$fakeinvoice")
    if m.startswith('send') or m.startswith('edit'):
        return R({"message_id": next(_mid), "date": int(time.time()), "chat": chat(cid), "text": "x"})
    return R(True)


apihelper.CUSTOM_REQUEST_SENDER = sender
errors = []


class Cap(logging.Handler):
    def emit(self, r):
        if r.levelno >= logging.ERROR: errors.append(r.getMessage()[:300])


logging.getLogger().addHandler(Cap())
import bot as B
import db, i18n, stars_shop, update_posts

# ---------- тестові гравці ----------
NAMES = ['Baron von Schweinhund the Third', 'Oink', 'Porky_99', 'Sir Bacon', 'Hamlet', 'Big Mama', 'Truffle', 'Rex',
         'Snout', 'Peppa', 'Mudslide', 'Gordon']


def pig(uid, cid, user, name, weight):
    h = B.create_hryak(uid, cid, user)
    h.update(name=name, weight=weight, max_weight=weight + 40, feed_count=weight // 9)
    B.save_hryak(h)


update_posts.init_tables()
update_posts.record_chat(GROUP, True, 'Pig Farm')
pig(UID, GROUP, 'tester_with_long_nick', 'Sir Oinks-a-Lot', 1234)
pig(UID, UID, 'tester_with_long_nick', 'Homebody', 57)
for n, name in enumerate(NAMES):
    pig(2000 + n, GROUP, f'player_{n}', name, 2600 - n * 190)
skins = db.get_all_skins()
for s in skins[1:4] + [s for s in skins if s['rarity'] in ('event', 'stars')][:3]:
    db.buy_skin(UID, GROUP, s['id'])
db.equip_skin(UID, GROUP, skins[2]['id'])
db.add_coins(UID, GROUP, 43210, False)
for it in db.get_shop_items():
    db.add_to_inventory(UID, GROUP, it['item_id'], 12 if it['item_id'] == 'energy' else 3)
db.add_item_to_user(UID, GROUP, 'weapon', 'Iron tusk', 'rare', 'strength', 5)
db.add_item_to_user(UID, GROUP, 'item', 'vitamins')
if not db.get_active_boss():
    B.boss_spawn_next()
db.day_titles(GROUP, db._kyiv_day(), lambda: ((2001, 'Oink'), (2002, 'Porky_99'), '', ''))
stars_shop.give_badge(UID, 'supporter' if 'supporter' in stars_shop.BADGES else next(iter(stars_shop.BADGES)))
for pid in ('tip_50', 'coins_1k'):
    if pid in stars_shop.PRODUCTS:
        oid, _ = stars_shop.create_order(UID, GROUP, pid)
        order = stars_shop.get_order(oid)
        stars_shop.claim_payment(f'{stars_shop.PAYLOAD_PREFIX}{oid}', UID, order['stars'], f'ch{oid}')
errors.clear()


def init_data():
    params = {"auth_date": str(int(time.time())), "query_id": "q",
              "user": json.dumps({"id": UID, "first_name": "Kyrylo", "username": "tester_with_long_nick"})}
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(params.items()))
    key = hmac.new(b"WebAppData", os.environ['BOT_TOKEN'].encode(), hashlib.sha256).digest()
    params["hash"] = hmac.new(key, dcs.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(params)


THEMES = {
    'dark': dict(bg_color='#17212b', text_color='#f5f5f5', hint_color='#708499', link_color='#6ab3f3', button_color='#5288c1',
                 button_text_color='#ffffff', secondary_bg_color='#232e3c', section_bg_color='#17212b'),
    'light': dict(bg_color='#ffffff', text_color='#000000', hint_color='#999999', link_color='#2481cc', button_color='#2481cc',
                  button_text_color='#ffffff', secondary_bg_color='#efeff3', section_bg_color='#ffffff'),
}

# Заміна telegram-web-app.js: ті самі методи, відповіді фальшиві, виклики видно в window.__tg
TG_STUB = r'''
(() => {
  const cfg = %s;
  const log = window.__tg = { calls: [] };
  const rec = n => (...a) => { log.calls.push([n, ...a.filter(x => typeof x !== 'function')]); };
  const later = (cb, v) => cb && setTimeout(() => cb(v), 0);
  for (const [k, v] of Object.entries(cfg.theme))
    document.documentElement.style.setProperty('--tg-theme-' + k.replace(/_/g, '-'), v);
  const mb = { text: 'CONTINUE', isVisible: false, isActive: true,
    setText(t) { mb.text = t; return mb; }, setParams(p) { Object.assign(mb, p); return mb; }, onClick(f) { log.main = f; return mb; },
    offClick() { return mb; }, show() { mb.isVisible = true; return mb; }, hide() { mb.isVisible = false; return mb; },
    enable() { mb.isActive = true; return mb; }, disable() { mb.isActive = false; return mb; }, showProgress() { return mb; }, hideProgress() { return mb; } };
  const tg = { initData: cfg.initData, initDataUnsafe: { user: { id: %d, first_name: 'Kyrylo', username: 'tester_with_long_nick' } },
    themeParams: cfg.theme, colorScheme: cfg.scheme, platform: 'android', version: '8.0', viewportHeight: innerHeight, isExpanded: true,
    BackButton: { show: rec('back-show'), hide: rec('back-hide'), onClick(f) { log.back = f; } },
    MainButton: mb, isVersionAtLeast: () => true, onEvent: (n, f) => { (log.ev = log.ev || {})[n] = f; }, offEvent() {},
    HapticFeedback: { impactOccurred: rec('haptic'), notificationOccurred: rec('haptic'), selectionChanged: rec('haptic') },
    expand: rec('expand'), ready: rec('ready'), close: rec('close'), setHeaderColor: rec('header'), setBackgroundColor: rec('bg'),
    setBottomBarColor: rec('bottom'), disableVerticalSwipes: rec('noswipe'),
    showAlert(m, cb) { log.calls.push(['alert', m]); later(cb); },
    showConfirm(m, cb) { log.calls.push(['confirm', m]); later(cb, true); },
    openInvoice(u, cb) { log.calls.push(['invoice', u]); later(cb, 'cancelled'); }, openTelegramLink: rec('link') };
  window.Telegram = { WebApp: tg };
})();
'''

# Перевірки сторінки: ширина, контраст, дрібні кнопки, неперекладене
AUDIT = r'''
(lang) => {
  const out = { wide: [], contrast: [], small: [], cyr: [], clipped: [] };
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const tag = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (el.className && el.className.split ? '.' + el.className.trim().split(/\s+/).join('.') : '');
  const scroller = el => el.closest('.tabs');
  const rgba = s => { const m = s.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[ ,\/]+/).map(Number); return [p[0], p[1], p[2], p[3] === undefined ? 1 : p[3]]; };
  const over = (a, b) => [0, 1, 2].map(i => a[i] * a[3] + b[i] * (1 - a[3])).concat(1);
  const lum = c => { const f = c.slice(0, 3).map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]; };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const stops = s => (s.match(/rgba?\([^)]+\)/g) || []).map(rgba).filter(c => c && c[3] > 0);
  // Усі можливі кольори тла під елементом (для градієнта: кожна його зупинка)
  const backs = el => {
    const layers = [];
    for (let e = el; e; e = e.parentElement) {
      const s = getComputedStyle(e), clip = (s.webkitBackgroundClip || s.backgroundClip || '');
      if (!clip.includes('text')) {
        const own = [];
        const before = getComputedStyle(e, '::before');
        if (e.classList.contains('tab-btn') && before.opacity === '1') own.push(...stops(before.backgroundImage));
        if (!own.length && s.backgroundImage.includes('linear-gradient')) own.push(...stops(s.backgroundImage));
        if (!own.length) { const c = rgba(s.backgroundColor); if (c && c[3] > 0) own.push(c); }
        if (own.length) { layers.push(own); if (own.every(c => c[3] === 1)) break; }
      }
    }
    let res = [[255, 255, 255, 1]];
    for (const own of layers.reverse()) res = own.flatMap(c => res.slice(0, 3).map(b => over(c, b)));
    return res;
  };
  if (document.scrollingElement.scrollWidth > innerWidth + 1) out.wide.push('page ' + document.scrollingElement.scrollWidth);
  const seen = {};
  document.querySelectorAll('body *').forEach(el => {
    if (!vis(el) || el.closest('.loading')) return;
    const r = el.getBoundingClientRect();
    if (!scroller(el) && (r.right > innerWidth + 1 || r.left < -1) && !out.wide.includes(tag(el))) out.wide.push(tag(el));
    if (/^(BUTTON|SELECT|INPUT)$/.test(el.tagName) && Math.min(r.height, r.width) < 38) { const t = tag(el) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height); if (!out.small.includes(t)) out.small.push(t); }
    const texts = [...el.childNodes].filter(n => n.nodeType === 3 && n.nodeValue.trim());
    if (!texts.length) return;
    const text = texts.map(n => n.nodeValue.trim()).join(' ');
    const s = getComputedStyle(el);
    if (/hidden|clip/.test(s.overflowX) && s.textOverflow !== 'ellipsis' && el.scrollWidth > el.clientWidth + 1) out.clipped.push(tag(el) + ': ' + text.slice(0, 50));
    if (lang === 'en' ? /[А-Яа-яІіЇїЄєҐґ]/.test(text) : lang === 'ru' ? /[ІіЇїЄєҐґ]/.test(text) : false) if (!out.cyr.includes(text) && !text.includes('Язык')) out.cyr.push(text.slice(0, 90));
    if (!/[\p{L}\p{N}]/u.test(text)) return;
    let fg = [rgba(s.webkitTextFillColor) || rgba(s.color)];
    if (fg[0][3] === 0 && s.backgroundImage !== 'none') fg = stops(s.backgroundImage);
    let op = 1; for (let e = el; e; e = e.parentElement) op *= Number(getComputedStyle(e).opacity);
    const bs = backs(el);
    const worst = Math.min(...fg.flatMap(f => bs.map(b => ratio(over([f[0], f[1], f[2], f[3] * op], b), b))));
    const big = parseFloat(s.fontSize) >= 18.6 || (parseFloat(s.fontSize) >= 14 && Number(s.fontWeight) >= 700);
    if (worst < (big ? 3 : 4)) { const k = tag(el); if (!seen[k] || seen[k][0] > worst) seen[k] = [Math.round(worst * 100) / 100, text.slice(0, 40)]; }
  });
  out.contrast = Object.entries(seen).map(([k, v]) => k + ' ' + v[0] + ' «' + v[1] + '»');
  return out;
}
'''

report, problems = {}, []
TABS = ['today', 'profile', 'shop', 'inventory', 'leaderboard', 'stars']
URL = f"http://127.0.0.1:{os.environ['PORT']}/webapp"


def note(where, audit):
    bad = {k: v[:12] for k, v in audit.items() if v}
    if bad:
        report[where] = bad
        problems.append(where)


from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(channel='chrome')

    def open_app(lang, scheme, width=390, height=690, query=''):
        i18n.set_lang(UID, lang)
        ctx = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=2, is_mobile=True,
                                  has_touch=True, color_scheme=scheme, reduced_motion='reduce')
        page = ctx.new_page()
        page.js = []
        page.reqs = []
        page.on('pageerror', lambda e: page.js.append('JS: ' + str(e)[:200]))
        page.on('console', lambda m: page.js.append('console: ' + m.text[:200]) if m.type == 'error' else None)
        page.on('response', lambda r: page.reqs.append((r.url.split('/', 3)[-1][:80], int(r.headers.get('content-length') or 0) // 1024)))
        stub = TG_STUB % (json.dumps({'initData': init_data(), 'theme': THEMES[scheme], 'scheme': scheme}), UID)
        page.route('https://telegram.org/**', lambda r: r.fulfill(status=200, content_type='application/javascript', body=stub))
        page.t0 = time.time()
        page.goto(URL + query)
        return page

    def tab(page, name):
        page.click(f'.tab-btn[data-tab="{name}"]')
        page.wait_for_timeout(900)

    # 1. Перше і друге відкриття: хряк має з'явитися сам і швидко
    for lang in ('uk', 'en'):
        page = open_app(lang, 'dark')
        for attempt in ('first', 'second'):
            if attempt == 'second':
                page.reqs.clear()
                page.t0 = time.time()
                page.reload()
            try:
                page.wait_for_function("document.getElementById('hryakWeight').textContent.replace(/\\D/g,'') === '1234'", timeout=8000)
                report[f'{lang}-{attempt}-open'] = f"{time.time() - page.t0:.2f} с"
            except Exception:
                problems.append(f'{lang}-{attempt}-open')
                report[f'{lang}-{attempt}-open'] = "хряк не з'явився за 8 с: " + page.inner_text('#hryakName')
            page.wait_for_timeout(600)
            report[f'{lang}-{attempt}-requests'] = [f'{u} {k} КБ' for u, k in page.reqs]
            page.screenshot(path=f'{SHOTS}/{lang}-{attempt}-open.png')
        page.context.close()

    # 2. Усі вкладки в темах і мовах
    for lang, scheme, width in (('uk', 'dark', 390), ('uk', 'light', 390), ('en', 'light', 390), ('ru', 'dark', 390), ('ru', 'light', 320)):
        page = open_app(lang, scheme, width)
        page.wait_for_timeout(1500)
        for t in TABS:
            tab(page, t)
            key = f'{lang}-{scheme}-{width}-{t}'
            page.screenshot(path=f'{SHOTS}/{key}.png', full_page=True)
            note(key, page.evaluate(AUDIT, lang))
            for i in range(1, page.locator('.chip').count() if t == 'stars' else 0):
                page.locator('.chip').nth(i).click()
                page.wait_for_timeout(150)
                note(f'{key}-{i}', page.evaluate(AUDIT, lang))
                if i == 2:
                    page.screenshot(path=f'{SHOTS}/{key}-{i}.png', full_page=True)
        if page.js:
            problems.append(f'{lang}-{scheme} js')
            report[f'{lang}-{scheme} js'] = page.js[:6]
        page.context.close()

    # 3. Натискання: усе, що можна зробити в застосунку
    for lang, scheme in (('uk', 'dark'), ('en', 'light')):
        page = open_app(lang, scheme)
        page.wait_for_timeout(2500)
        done = {}

        def step(name, action, shot=False):
            before = len(page.evaluate('window.__tg.calls'))
            try:
                action()
                page.wait_for_timeout(700)
            except Exception as e:
                problems.append(f'{lang} {name}')
                done[name] = 'FAIL ' + str(e)[:160]
                return
            seen = [c for c in page.evaluate('window.__tg.calls')[before:] if c[0] in ('alert', 'confirm', 'invoice')]
            toasts = page.eval_on_selector_all('.toast', 'els => els.map(e => e.textContent)')
            sheet = page.evaluate("(() => { const s = document.getElementById('resultSheet'); return s && getComputedStyle(s).display !== 'none' ? s.innerText.slice(0, 200) : null; })()")
            done[name] = {'tg': seen, 'toast': toasts, 'sheet': sheet}
            if shot:
                page.screenshot(path=f'{SHOTS}/{lang}-{scheme}-act-{name}.png')
            note(f'{lang}-{scheme}-act-{name}', page.evaluate(AUDIT, lang))
            if sheet:
                page.click('#resultSheetClose')
                page.wait_for_timeout(400)

        tab(page, 'today')
        if lang == 'uk':    # у другому проході хряк ситий, бонус забрано, бос на кулдауні
            step('feed', lambda: page.click('#todayFeedBtn', timeout=3000), True)
            step('daily', lambda: page.click('#todayDailyBtn', timeout=3000))
            step('boss-hit', lambda: page.click('#todayBossBtn', timeout=3000), True)
        tab(page, 'profile')
        step('energy', lambda: page.click('#energyBtn', timeout=3000), True)
        for cmd in ('quests', 'achievements', 'boss'):
            step(cmd, lambda: page.click(f'[data-cmd="{cmd}"]', timeout=3000), True)

        def helps():
            page.click('#helpBtn', timeout=3000)
            page.locator('summary').nth(1).click(timeout=3000)
        step('help', helps, True)
        tab(page, 'shop')

        def five():
            page.locator('#shopItems .qty-chip[data-qty="5"]').first.click(timeout=3000)
            page.locator('.buy-btn').first.click(timeout=3000)
        step('buy-item', five, True)
        step('buy-skin', lambda: page.locator('[data-buy-skin]').first.click(timeout=3000))
        step('equip-shop', lambda: page.locator('#shopSkins [data-equip]').last.click(timeout=3000), True)
        tab(page, 'inventory')
        step('use-item', lambda: page.locator('[data-use]').nth(1).click(timeout=3000), True)
        if lang == 'uk':
            step('use-traded', lambda: page.locator('.list-head ~ .row [data-use]').first.click(timeout=3000))
        step('equip', lambda: page.locator('#mySkins [data-equip]').first.click(timeout=3000))
        step('use-energy', lambda: page.locator('[data-use="energy"]').click(timeout=3000), True)
        tab(page, 'stars')
        step('invoice', lambda: page.locator('[data-buy]').first.click(timeout=3000))
        step('badge', lambda: page.locator('.badge-pill').first.click(timeout=3000))
        step('chat', lambda: page.select_option('#chatSelect', str(UID), timeout=3000))
        if 'Homebody' not in page.inner_text('#hryakName') and page.evaluate("document.getElementById('hryakName').textContent") != 'Homebody':
            problems.append(f'{lang} chat switch')
        for name, d in done.items():
            text = json.dumps(d, ensure_ascii=False)
            if isinstance(d, dict) and ('<b>' in text or 'зламал' in text or 'broke' in text or not (d['tg'] or d['toast'] or d['sheet'] or name in ('chat', 'use-energy'))):
                problems.append(f'{lang} {name}: відповідь')
        report[f'actions-{lang}'] = done
        if page.js:
            problems.append(f'actions-{lang} js')
            report[f'actions-{lang} js'] = page.js[:8]
        page.context.close()

    # 4. Новий гравець без хряка
    db._q('DELETE FROM hryaky WHERE user_id = %s', (UID,))
    B.hryaky_data.clear()
    page = open_app('uk', 'light')
    page.wait_for_timeout(2500)
    for t in TABS:
        tab(page, t)
        page.screenshot(path=f'{SHOTS}/newbie-{t}.png', full_page=True)
        note(f'newbie-{t}', page.evaluate(AUDIT, 'uk'))
    tab(page, 'profile')
    page.click('#growBtn')
    page.wait_for_timeout(1500)
    page.screenshot(path=f'{SHOTS}/newbie-grow.png')
    if not db.list_hryaky(user_id=UID, chat_id=UID):
        problems.append('newbie grow')
    page.context.close()
    browser.close()

if errors:
    problems.append('server errors')
    report['server errors'] = errors[:10]
print("REPORT " + json.dumps(report, ensure_ascii=False, indent=1).encode("utf-8", "replace").decode(), flush=True)
print('PROBLEMS', len(problems), problems, flush=True)
os._exit(1 if problems else 0)
