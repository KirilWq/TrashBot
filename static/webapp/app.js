// 🐷 Веб-застосунок TrashBot. Усі дані беруться з /api/webapp/*, гравця сервер упізнає за підписом Telegram.
const tg = (window.Telegram && window.Telegram.WebApp) || {};
const API_BASE = '/api/webapp';
const initData = tg.initData || '';
const tgUser = (tg.initDataUnsafe && tg.initDataUnsafe.user) || {};
const $ = (id) => document.getElementById(id);

const REFRESH_MS = 30000;
const CHAT_KEY = 'webapp_chat';
const TABS = ['today', 'profile', 'shop', 'inventory', 'leaderboard', 'stars'];

let chatId = null;          // вибраний чат; null, поки список не прийшов
let currentTab = 'profile';
let currentCoins = null;
const busy = new Set();     // дії, що вже виконуються: подвійне натискання нічого не робить

// Без чатів граємо хряком з особистих повідомлень бота (там chat_id = id гравця)
const cid = () => chatId || tgUser.id;

// ============================================
// Дрібниці
// ============================================
function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
}

function fmtNum(n) {
    return (Number(n) || 0).toLocaleString('uk-UA').replace(/\u00a0/g, ' ');
}

const signed = (n) => (n >= 0 ? '+' : '') + n;

// Час до події: «3 год 5 хв»
function hmText(seconds) {
    const totalMin = Math.max(1, Math.ceil(seconds / 60));
    const h = Math.floor(totalMin / 60);
    const m = totalMin % 60;
    return [h > 0 ? `${h} год` : '', m > 0 ? `${m} хв` : ''].filter(Boolean).join(' ');
}

// «🍎 Вітаміни» → іконка й назва окремо
function splitIcon(name, icon) {
    const m = String(name || '').match(/^([^\p{L}\p{N}]+)\s*(.*)$/u);
    return { icon: icon || (m && m[1].trim()) || '📦', name: (m && m[2]) || String(name || '') };
}

// Перемальовує лише те, що змінилось: автооновлення не збиває прокручування
function setHtml(el, html) {
    if (!el || el._html === html) return false;
    el._html = html;
    el.innerHTML = html;
    return true;
}

function setText(id, value) {
    const el = $(id);
    if (el && el._text !== value) {
        el._text = value;
        el.textContent = value;
    }
}

const show = (id, on) => { $(id).style.display = on ? '' : 'none'; };
const effectsHtml = (effects) => `<div class="effects nt">${(effects || []).map(e => `<div class="effect">${escapeHtml(e)}</div>`).join('')}</div>`;
const bar = (p, t, cls = '') => `<div class="bar ${cls}"><div style="width:${t > 0 ? Math.round(Math.min(p, t) / t * 100) : 0}%"></div></div>`;
const newRequestId = () => (window.crypto && crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + Math.random().toString(36).slice(2));

function haptic(kind) {
    const h = tg.HapticFeedback;
    if (!h) return;
    try {
        if (kind === 'selection') h.selectionChanged();
        else if (kind === 'success' || kind === 'error') h.notificationOccurred(kind);
        else h.impactOccurred(kind || 'light');
    } catch (e) { /* немає вібрації */ }
}

// Коротке сповіщення над вкладками
function toast(message, kind = 'info') {
    const box = $('toasts');
    const el = document.createElement('div');
    el.className = `toast toast-${kind}`;
    el.textContent = message;
    while (box.children.length > 1) box.firstChild.remove();
    box.appendChild(el);
    haptic(kind);
    setTimeout(() => el.remove(), kind === 'error' ? 4000 : 2600);
}

function confirmTg(text) {
    const question = window.webappI18n.translate(text);
    return new Promise(resolve => {
        try {
            tg.showConfirm(question, resolve);
        } catch (e) {
            resolve(tg.showConfirm ? false : window.confirm(question));
        }
    });
}

let pending = 0;
function progress(delta) {
    pending = Math.max(0, pending + delta);
    $('loading').classList.toggle('active', pending > 0);
}

// ============================================
// Запити
// ============================================
const OFFLINE = 'Сервер не відповідає. Перевір інтернет і спробуй ще раз.';

async function api(path, body) {
    const headers = initData ? { 'X-Telegram-Init-Data': encodeURIComponent(initData) } : {};
    const options = { headers };
    if (body) {
        headers['Content-Type'] = 'application/json';
        options.method = 'POST';
        options.body = JSON.stringify({ chat_id: cid(), ...body });
    }
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 25000);
    options.signal = ctl.signal;
    progress(1);
    try {
        const response = await fetch(API_BASE + path, options);
        if (response.status === 401) return { success: false, message: 'Сесія застаріла. Закрий застосунок і відкрий його знову.' };
        return await response.json();
    } catch (error) {
        console.log('API', path, String(error));
        return { success: false, offline: true, message: OFFLINE };
    } finally {
        clearTimeout(timer);
        progress(-1);
    }
}

// Читає дані вибраного чату. null, якщо гравець уже перемкнув чат.
async function load(path) {
    const forChat = cid();
    const data = await api(`${path}${path.includes('?') ? '&' : '?'}chat_id=${forChat}`);
    return forChat === cid() ? data : null;
}

// Одна дія за раз: кнопка гасне, поки сервер відповідає
async function act(key, button, fn) {
    if (busy.has(key)) return;
    busy.add(key);
    if (button) button.disabled = true;
    try {
        await fn();
    } finally {
        busy.delete(key);
        if (button) button.disabled = false;
    }
}

function failBox(el, message, retry) {
    setHtml(el, `<div class="empty">${escapeHtml(message)}<button class="btn btn-secondary">🔄 Спробувати ще раз</button></div>`);
    el.querySelector('.btn').addEventListener('click', () => { el._html = null; retry(); });
}

// ============================================
// Запуск
// ============================================
function applyTheme() {
    document.documentElement.dataset.theme = tg.colorScheme === 'light' ? 'light' : 'dark';
    const css = getComputedStyle(document.documentElement);
    try {
        if (tg.setHeaderColor) tg.setHeaderColor(css.getPropertyValue('--primary-solid').trim());
        if (tg.setBackgroundColor) tg.setBackgroundColor(css.getPropertyValue('--bg').trim());
        if (tg.setBottomBarColor) tg.setBottomBarColor(css.getPropertyValue('--card').trim());
    } catch (e) { /* старі клієнти Telegram */ }
}

function showAuthPrompt() {
    document.querySelector('.header').style.display = 'none';
    document.querySelector('.tabs').style.display = 'none';
    setHtml(document.querySelector('.content'), `
        <div class="empty" style="padding-top:80px">
            <div style="font-size:56px">🔐</div>
            <h3>Відкрий через Telegram</h3>
            <p>Цей Web App працює тільки через Telegram.</p>
            <p>Відкрий бота й напиши /webapp</p>
        </div>`);
}

async function initApp() {
    if (!tgUser.id) {
        showAuthPrompt();
        return;
    }
    tg.expand();
    applyTheme();
    if (tg.onEvent) tg.onEvent('themeChanged', applyTheme);
    if (tg.MainButton) tg.MainButton.hide();

    setText('username', tgUser.username || tgUser.first_name || 'Гравець');
    setText('userAvatar', (tgUser.first_name || tgUser.username || '🐷').slice(0, 1).toUpperCase());

    document.querySelectorAll('.tab-btn').forEach(btn => btn.addEventListener('click', () => {
        if (btn.dataset.tab !== currentTab) haptic('selection');
        selectTab(btn.dataset.tab);
    }));
    document.querySelectorAll('[data-cmd]').forEach(btn => btn.addEventListener('click', () => runCommand(btn.dataset.cmd, btn)));
    $('helpBtn').addEventListener('click', () => act('help', $('helpBtn'), openHelp));
    $('growBtn').addEventListener('click', () => runCommand('grow', $('growBtn')));
    $('feedBtn').addEventListener('click', feedHryak);
    $('todayFeedBtn').addEventListener('click', feedHryak);
    $('todayDailyBtn').addEventListener('click', () => runCommand('daily', $('todayDailyBtn')));
    $('todayBossBtn').addEventListener('click', () => runCommand('boss_attack', $('todayBossBtn')));
    $('chatSelect').addEventListener('change', (e) => pickChat(Number(e.target.value)));
    setupEnergyPanel();
    setupShop();
    setupInventory();
    setupStars();
    setupSheet();

    const start = new URLSearchParams(location.search).get('tab') || (tg.initDataUnsafe && tg.initDataUnsafe.start_param);
    if (TABS.includes(start)) currentTab = start;
    markTab();

    // Минулий чат відкриваємо одразу, не чекаючи списку: так хряк з'являється на один запит раніше
    try {
        chatId = Number(localStorage.getItem(CHAT_KEY)) || null;
    } catch (e) { /* сховище вимкнене */ }
    const chats = loadUserChats();
    if (!chatId) await chats;
    refreshAll();

    setInterval(tick, 15000);
    setInterval(() => { if (!document.hidden) refreshAll(); }, REFRESH_MS);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshAll(); });
    tg.ready();
}

function refreshAll() {
    loadUserData();
    loadTab(currentTab);
}

async function loadUserChats() {
    const res = await api('/user-chats');
    if (!res.success) return;
    const chats = res.data || [];
    const known = chats.some(c => Number(c.chat_id) === chatId);
    const select = $('chatSelect');
    setHtml(select, chats.map(c => `<option value="${Number(c.chat_id)}">${escapeHtml(chatLabel(c))}</option>`).join(''));
    select.style.display = chats.length ? '' : 'none';
    if (!known) {
        const wrong = chatId !== null;      // запам'ятованого чату вже немає
        chatId = chats.length ? Number(chats[0].chat_id) : null;
        if (wrong) refreshAll();
    }
    if (chatId) select.value = String(chatId);
}

function chatLabel(c) {
    const t = window.webappI18n.translate;
    const place = c.chat_title || t(Number(c.chat_id) > 0 ? 'Особисті повідомлення' : Number(c.chat_id) === -1 ? 'Веб-застосунок' : 'Чат');
    return `${place} · ${c.hryak_name || t('Хряк')}`;
}

function pickChat(id) {
    chatId = id;
    try {
        localStorage.setItem(CHAT_KEY, String(id));
    } catch (e) { /* сховище вимкнене */ }
    haptic('selection');
    refreshAll();
}

// ============================================
// Вкладки
// ============================================
function markTab() {
    document.querySelectorAll('.tab-btn').forEach(b => {
        b.classList.toggle('active', b.dataset.tab === currentTab);
        b.setAttribute('aria-current', b.dataset.tab === currentTab ? 'page' : 'false');
    });
    document.querySelectorAll('.tab-content').forEach(c => c.classList.toggle('active', c.id === currentTab));
}

function selectTab(tabId) {
    if (!TABS.includes(tabId)) return;
    currentTab = tabId;
    markTab();
    window.scrollTo(0, 0);
    loadTab(tabId);
}

function loadTab(tabId) {
    if (tabId === 'today') loadToday();
    if (tabId === 'profile') refreshNyEvent();
    if (tabId === 'shop') { loadShop(); loadSkins(); }
    if (tabId === 'inventory') { loadInventory(); loadMySkins(); }
    if (tabId === 'leaderboard') { loadTop('chatTop', '/leaderboard/chat', 'Немає гравців в цьому чаті'); loadTop('globalTop', '/leaderboard/global', 'Немає гравців'); }
    if (tabId === 'stars') loadStars();
}

// ============================================
// 🐷 Профіль
// ============================================
let feedState = { loaded: false, hasHryak: false, nextFeedAt: 0, skew: 0 };

const winRate = (w, l) => `${w || 0}/${l || 0} (${w + l > 0 ? Math.round(w / (w + l) * 100) : 0}%)`;

async function loadUserData() {
    const res = await load('/user');
    if (!res) return;
    if (!res.success) {
        toast(res.message || OFFLINE, 'error');
        return;
    }
    const user = res.data;
    const xp = Number(user.xp) || 0;
    currentCoins = Number(user.coins) || 0;
    setText('coins', fmtNum(currentCoins));
    setText('xp', `${xp}/100`);
    $('xpBar').style.width = `${Math.max(0, Math.min(100, xp))}%`;
    setText('userLevel', `Рівень ${user.level || 1}`);
    setText('userBadge', user.badge || '');
    $('userBadge').style.display = user.badge ? 'inline' : 'none';
    updateShopTotals();

    const pig = user.hryak;
    feedState = {
        loaded: true,
        hasHryak: !!pig,
        nextFeedAt: pig && !pig.can_feed ? pig.next_feed_at || 0 : 0,
        skew: user.server_time ? user.server_time - Date.now() / 1000 : 0,   // годинник телефона може брехати
    };
    show('hryakStats', !!pig);
    show('growBtn', !pig);
    show('noHryakHint', !pig);
    setText('hryakName', pig ? pig.name : window.webappI18n.translate('Немає хряка'));
    setText('hryakAvatar', (user.skin && user.skin.icon) || '🐷');
    if (pig) {
        setText('hryakWeight', `${fmtNum(pig.weight)} кг`);
        setText('maxWeight', `${fmtNum(pig.max_weight)} кг`);
        setText('feedCount', fmtNum(pig.feed_count));
        setText('equippedSkin', user.skin ? splitIcon(user.skin.display_name).name : '-');
    }
    updateEnergyPanel(pig ? Number(user.energy) || 0 : 0);
    tick();

    const s = user.stats || {};
    setText('duelsStats', winRate(s.duels_won, s.duels_lost));
    setText('casinoStats', winRate(s.casino_wins, s.casino_losses));
    setText('trachenStats', String((user.trachen_stats || {}).total_times || 0));
    setText('tournamentStats', String((user.tournament_stats || {}).tournaments_joined || 0));
    setText('guildStats', user.user_guild ? `${user.user_guild.name} (${user.user_guild.level || 1})` : '-');
    setText('bossStats', String((user.boss_stats || {}).bosses_fought || 0));
    setText('childrenStats', String(user.children_count || 0));
}

function feedSecondsLeft() {
    if (!feedState.nextFeedAt) return 0;
    return Math.max(0, Math.ceil(feedState.nextFeedAt - Date.now() / 1000 - feedState.skew));
}

// Кнопки годування і таймер. Рахується в телефоні, без запитів.
function tick() {
    if (!feedState.loaded) return;
    const left = feedSecondsLeft();
    ['feedBtn', 'todayFeedBtn'].forEach(id => {
        show(id, feedState.hasHryak && (id === 'feedBtn' || left === 0));
        setText(id, left > 0 ? `⏳ Через ${hmText(left)}` : '🍽️ Нагодувати');
        $(id).disabled = left > 0 || busy.has('feed');
    });
    setText('todayFeed', !feedState.hasHryak ? '🐷 Спочатку заведи хряка на вкладці «Профіль»'
        : left > 0 ? `🍽 Нагодувати можна через ${hmText(left)}` : '🍽 Хряк голодний!');
}

function feedHryak() {
    if (!feedState.hasHryak || feedSecondsLeft() > 0) return;
    act('feed', $('feedBtn'), async () => {
        tick();
        const res = await api('/feed', {});
        if (res.success) {
            const d = res.data;
            openSheet('🍽️ Хряк наївся!', [`Вага: ${d.old_weight} → ${d.new_weight} кг (${signed(d.change)})`, ...(d.extra || [])].join('\n\n'));
        } else {
            toast(res.message || 'Не вийшло нагодувати, спробуй ще раз', 'error');
        }
        await loadUserData();
        loadTab(currentTab);
    }).then(tick);
}

// ⚡ Кілька енергетиків за раз: кожен енергетик одразу годує хряка
const ENERGY_PACKS = [1, 5, 10];
const ENERGY_MAX = 1000;
let energyHave = 0;
let energyQty = 1;

function setEnergyQty(qty, fromInput) {
    const n = Math.floor(Number(qty));
    energyQty = Number.isFinite(n) && n > 0 ? Math.min(n, Math.max(1, Math.min(energyHave, ENERGY_MAX))) : 1;
    if (!fromInput) $('energyQty').value = energyQty;
    document.querySelectorAll('#energyChips .qty-chip').forEach(c => c.classList.toggle('active', Number(c.dataset.qty) === energyQty));
    setText('energyBtn', `⚡ Використати ×${energyQty}`);
}

function updateEnergyPanel(have) {
    energyHave = have;
    show('energyPanel', have > 0);
    if (!have) return;
    setText('energyCount', fmtNum(have));
    const all = Math.min(have, ENERGY_MAX);
    const packs = ENERGY_PACKS.filter(q => q <= have);
    setHtml($('energyChips'), packs.map(q => `<button type="button" class="qty-chip" data-qty="${q}">×${q}</button>`).join('') +
        (packs.includes(all) ? '' : `<button type="button" class="qty-chip" data-qty="${all}">Всі</button>`));
    if (document.activeElement !== $('energyQty')) setEnergyQty(energyQty);
}

function setupEnergyPanel() {
    $('energyPanel').addEventListener('click', (e) => {
        const chip = e.target.closest('.qty-chip'), step = e.target.closest('.qty-step');
        if (chip) setEnergyQty(chip.dataset.qty);
        if (step) setEnergyQty(energyQty + Number(step.dataset.step));
    });
    $('energyQty').addEventListener('input', (e) => { if (e.target.value !== '') setEnergyQty(e.target.value, true); });
    $('energyQty').addEventListener('blur', (e) => setEnergyQty(e.target.value));
    $('energyBtn').addEventListener('click', () => act('energy', $('energyBtn'), useEnergy));
}

async function useEnergy() {
    const qty = energyQty;
    const extraFree = feedSecondsLeft() <= 0 ? ' Хряка вже можна годувати, тож буде ще +1 звичайне годування.' : '';
    if (!await confirmTg(`Використати енергетиків: ${qty}?${extraFree}`)) return;
    const res = await api('/feed', { energy: qty, request_id: newRequestId() });
    if (res.success) {
        const d = res.data;
        const lines = [`Нагодовано разів: ${d.fed}`,
            `⚡ Використано енергетиків: ${d.energy_used}${d.free ? ' (+1 звичайне годування)' : ''}. Залишилось: ${d.energy_left}`,
            `Вага: ${d.old_weight} → ${d.new_weight} кг (${signed(d.change)})`];
        if (d.fed > 1) lines.push(`Найкраще годування: ${signed(d.best)} кг, найгірше: ${signed(d.worst)} кг`);
        lines.push(`💰 Нагорода: +${d.coins} монет, +${d.xp} XP`);
        openSheet('⚡ Хряк наївся!', lines.join('\n') + (d.extra || []).map(x => '\n\n' + x).join(''));
    } else if (!res.duplicate) {
        toast(res.message || 'Не вийшло нагодувати, спробуй ще раз', 'error');
    }
    await loadUserData();
    loadTab(currentTab);
}

// 🎄 Новорічна драбина
let ny = null;

async function refreshNyEvent() {
    const res = await api('/ny-event');
    if (res.success) renderNyEvent(res.data);
}

function renderNyEvent(data) {
    ny = data && data.active ? data : null;
    show('nyEvent', !!ny);
    if (!ny) return;
    const marks = { claimed: '✅', ready: '🎁', locked: '🔒' };
    setHtml($('nyEvent'), `
        <h3>🎄 Новорічний івент</h3>
        <p class="line">❄️ Твої сніжинки: ${ny.flakes}</p>
        ${ny.tiers.map(t => `<div class="ny-tier ny-${t.state} nt">${marks[t.state]} ${t.need} ❄️ → ${escapeHtml(t.label)}</div>`).join('')}
        ${ny.tiers.some(t => t.state === 'ready') ? '<button class="btn btn-primary" onclick="claimNy(this)">🎁 Забрати мої нагороди</button>' : ''}`);
}

function claimNy(button) {
    act('ny', button, async () => {
        const res = await api('/ny-claim', {});
        if (res.success && res.got && res.got.length) {
            openSheet('🎉 Нагороди отримано', res.got.map(g => '• ' + g).join('\n') + '\n\n' + 'Скін можна одягнути у вкладці «Інвентар».');
        } else {
            toast(res.success ? '❄️ Поки нічого забрати.' : res.message || 'Не вдалося забрати нагороди', res.success ? 'info' : 'error');
        }
        refreshAll();
        refreshNyEvent();
    });
}

// ============================================
// 📅 Сьогодні
// ============================================
async function loadToday() {
    tick();
    const res = await load('/today');
    if (!res) return;
    if (!res.success) {
        if (!$('todayQuests')._html) failBox($('todayQuests'), res.message, loadToday);
        return;
    }
    const d = res.data;

    if (d.daily) {
        setText('todayDaily', d.daily.ready ? `🎁 Щоденний бонус чекає! Стрік: ${d.daily.streak}`
            : `🎁 Щоденний бонус через ${hmText(d.daily.left)}. Стрік: ${d.daily.streak}`);
    }
    show('todayDailyBtn', !!(d.daily && d.daily.ready));

    const marks = { claimed: '✅', ready: '🎁', open: '⬜' };
    setHtml($('todayQuests'), (d.quests || []).map(q => `
        <div class="today-item">
            <div class="nt">${marks[q.state]} <b>${escapeHtml(q.name)}</b>: ${escapeHtml(q.desc)}</div>
            ${bar(q.progress, q.target)}<div class="small">${q.progress}/${q.target}</div>
        </div>`).join('') || '<div class="small">Квестів сьогодні немає</div>');

    setHtml($('todayWeek'), (d.week || []).map(w => `
        <div class="today-item">
            <div class="nt">${w.done ? '✅' : '⬜'} ${escapeHtml(w.title)}</div>
            ${bar(w.progress, w.target)}<div class="small">${w.progress}/${w.target}. <span>Нагорода:</span> <span class="nt">${escapeHtml(w.reward)}</span></div>
        </div>`).join('') + `<div class="small">${d.week_all_done ? '✅' : '🏆'} <span>За всі три:</span> <span class="nt">${escapeHtml(d.week_all_reward)}</span></div>`);

    if (d.boss) {
        const left = d.boss.ready ? '' : `<div class="small">Наступний удар через ${hmText(d.boss.left)}</div>`;
        setHtml($('todayBoss'), `<span class="nt">${escapeHtml(splitIcon(d.boss.name).name)}</span> <span>(рівень ${d.boss.level})</span>
            ${bar(d.boss.health, d.boss.max_health, 'hp')}<div class="small">❤️ ${fmtNum(d.boss.health)}/${fmtNum(d.boss.max_health)}</div>${left}`);
    } else {
        setHtml($('todayBoss'), 'Зараз немає боса.');
    }
    show('todayBossBtn', !!(d.boss && d.boss.ready && feedState.hasHryak));

    show('todayTitlesBlock', !!d.titles);
    if (d.titles) {
        const row = (label, who, why) => `<div>${label} <span class="nt"><b>${escapeHtml(who)}</b> ${escapeHtml(why)}</span></div>`;
        setHtml($('todayTitles'), row('🏅 Герой дня:', d.titles.hero, d.titles.hero_reason) + row('🤡 Лох дня:', d.titles.loser, d.titles.loser_reason));
    }
}

// ============================================
// 🏪 Магазин
// ============================================
const SHOP_PACKS = [1, 5, 10];
const SHOP_MAX_QTY = 100;
const clampQty = (v) => { const n = Math.floor(Number(v)); return Number.isFinite(n) && n > 0 ? Math.min(n, SHOP_MAX_QTY) : 1; };

async function loadShop() {
    const box = $('shopItems');
    const res = await api('/shop');
    if (!res.success) {
        if (!box.querySelector('.shop-item')) failBox(box, res.message, loadShop);
        return;
    }
    const changed = setHtml(box, res.data.map(item => {
        const v = splitIcon(item.name);
        return `
        <div class="shop-item" data-id="${escapeHtml(item.item_id)}" data-price="${Number(item.price)}" data-name="${escapeHtml(v.name)}" data-qty="1">
            <div class="item-top">
                <div class="icon">${v.icon}</div>
                <div class="item-text"><div class="name nt">${escapeHtml(v.name)}</div>${effectsHtml(item.effects)}</div>
                <div class="price">💰 ${fmtNum(item.price)}</div>
            </div>
            <div class="qty-row">
                <div class="qty-stepper">
                    <button type="button" class="qty-step" data-step="-1" aria-label="Менше">−</button>
                    <input class="qty-input" type="number" inputmode="numeric" min="1" max="${SHOP_MAX_QTY}" value="1" aria-label="Кількість">
                    <button type="button" class="qty-step" data-step="1" aria-label="Більше">+</button>
                </div>
                <div class="qty-chips">${SHOP_PACKS.map(q => `<button type="button" class="qty-chip" data-qty="${q}">×${q}</button>`).join('')}</div>
            </div>
            <button class="btn btn-primary buy-btn">Купити</button>
        </div>`;
    }).join(''));
    if (changed) document.querySelectorAll('#shopItems .shop-item').forEach(el => setShopQty(el, 1));
}

function setShopQty(el, qty, fromInput) {
    qty = clampQty(qty);
    el.dataset.qty = qty;
    if (!fromInput) el.querySelector('.qty-input').value = qty;
    el.querySelectorAll('.qty-chip').forEach(c => c.classList.toggle('active', Number(c.dataset.qty) === qty));
    updateShopTotal(el);
}

// Кнопка одразу каже, скільки це коштує або скільки монет бракує
function updateShopTotal(el) {
    const total = Number(el.dataset.qty) * Number(el.dataset.price);
    const lack = currentCoins === null ? 0 : total - currentCoins;
    const btn = el.querySelector('.buy-btn');
    const label = lack > 0 ? `Бракує ${fmtNum(lack)} монет` : `Купити за ${fmtNum(total)} монет`;
    if (btn._label !== label) {
        btn._label = label;
        btn.textContent = label;
    }
    btn.disabled = lack > 0 || busy.has('buy:' + el.dataset.id);
}

function updateShopTotals() {
    document.querySelectorAll('#shopItems .shop-item').forEach(updateShopTotal);
    document.querySelectorAll('#shopSkins [data-buy-skin]').forEach(b => { b.disabled = currentCoins !== null && Number(b.dataset.price) > currentCoins; });
}

function setupShop() {
    const box = $('shopItems');
    box.addEventListener('click', (e) => {
        const el = e.target.closest('.shop-item');
        if (!el) return;
        const chip = e.target.closest('.qty-chip'), step = e.target.closest('.qty-step');
        if (chip) setShopQty(el, chip.dataset.qty);
        if (step) setShopQty(el, Number(el.dataset.qty) + Number(step.dataset.step));
        if (e.target.closest('.buy-btn')) act('buy:' + el.dataset.id, e.target.closest('.buy-btn'), () => buyItem(el)).then(updateShopTotals);
    });
    box.addEventListener('input', (e) => { if (e.target.value !== '') setShopQty(e.target.closest('.shop-item'), e.target.value, Number(e.target.value) <= SHOP_MAX_QTY); });
    box.addEventListener('focusout', (e) => { if (e.target.matches('.qty-input')) setShopQty(e.target.closest('.shop-item'), e.target.value); });

    $('shopSkins').addEventListener('click', (e) => {
        const buy = e.target.closest('[data-buy-skin]');
        const wear = e.target.closest('[data-equip]');
        if (buy) act('skin', buy, () => buySkin(buy)).then(updateShopTotals);
        if (wear) act('skin', wear, () => equipSkin(wear.dataset.equip));
        if (e.target.closest('[data-stars]')) { starsCat = 'skins'; selectTab('stars'); }
        if (e.target.closest('[data-ny]')) claimNy(e.target.closest('[data-ny]'));
    });
}

async function buyItem(el) {
    const qty = clampQty(el.dataset.qty);
    const total = qty * Number(el.dataset.price);
    if (!await confirmTg(`Купити ${el.dataset.name} ×${qty}? Разом: ${total} монет`)) return;
    const res = await api('/buy-item', { item_id: el.dataset.id, quantity: qty, request_id: newRequestId() });
    if (res.success) {
        toast(`Куплено ×${qty}. Витрачено: ${res.total ?? total} монет`, 'success');
        await loadUserData();
    } else if (!res.duplicate) {
        toast(res.message || 'Не вийшло купити, спробуй ще раз', 'error');
    }
}

function skinButton(skin, mine) {
    const own = mine[skin.name];
    if (own) {
        return own.equipped ? '<button class="btn" disabled>✅ Одягнуто</button>'
            : `<button class="btn btn-secondary" data-equip="${escapeHtml(skin.name)}">Одягнути</button>`;
    }
    if (skin.rarity === 'stars') return '<button class="btn btn-stars" data-stars>⭐ У донаті</button>';
    if (skin.rarity === 'event') {
        const tier = ny && ny.tiers.find(t => t.skin === skin.name);
        if (tier && tier.state === 'ready') return `<button class="btn btn-primary" data-ny>🎁 Забрати за ${tier.need} ❄️</button>`;
        return tier ? `<button class="btn" disabled>🔒 ${ny.flakes}/${tier.need} ❄️</button>` : '<button class="btn" disabled>🎄 Лише за івент</button>';
    }
    return `<button class="btn btn-primary" data-buy-skin="${escapeHtml(skin.name)}" data-price="${Number(skin.price)}">Купити</button>`;
}

async function loadSkins() {
    const box = $('shopSkins');
    const [res, my] = await Promise.all([api('/skins'), load('/my-skins'), refreshNyEvent()]);
    if (!my) return;
    if (!res.success) {
        if (!box.querySelector('.skin-item')) failBox(box, res.message, loadSkins);
        return;
    }
    const mine = Object.fromEntries((my.data || []).map(s => [s.name, s]));
    setHtml(box, res.data.map(skin => `
        <div class="skin-item rarity-${escapeHtml(skin.rarity)}">
            <div class="icon">${escapeHtml(skin.icon)}</div>
            <div class="name nt">${escapeHtml(splitIcon(skin.display_name).name)}</div>
            ${effectsHtml(skin.effects)}
            <div class="price">${skin.rarity === 'event' ? '❄️' : skin.rarity === 'stars' ? '⭐' : '💰 ' + fmtNum(skin.price)}</div>
            ${skinButton(skin, mine)}
        </div>`).join(''));
    updateShopTotals();
}

async function buySkin(button) {
    const price = Number(button.dataset.price);
    if (!await confirmTg(`Купити скін за ${price} монет?`)) return;
    const res = await api('/buy-skin', { skin_name: button.dataset.buySkin });
    toast(res.success ? 'Куплено! Скін можна одягнути.' : res.message || 'Не вийшло купити, спробуй ще раз', res.success ? 'success' : 'error');
    await Promise.all([loadUserData(), loadSkins()]);
}

async function equipSkin(name) {
    const res = await api('/equip-skin', { skin_name: name });
    toast(res.success ? 'Одягнуто!' : res.message || 'Не вийшло одягнути, спробуй ще раз', res.success ? 'success' : 'error');
    await loadUserData();
    loadTab(currentTab);
}

// ============================================
// 🎒 Інвентар
// ============================================
function itemRow(icon, name, sub, effects, tail) {
    return `<div class="row"><div class="icon">${escapeHtml(icon)}</div>
        <div class="item-text"><div class="name nt">${escapeHtml(name)}</div>${sub ? `<div class="small nt">${escapeHtml(sub)}</div>` : ''}${effectsHtml(effects)}</div>${tail}</div>`;
}

async function loadInventory() {
    const box = $('inventoryItems');
    const res = await load('/inventory');
    if (!res) return;
    if (!res.success) {
        if (!box.querySelector('.row')) failBox(box, res.message, loadInventory);
        return;
    }
    const useBtn = (id) => `<button class="btn btn-primary btn-small" data-use="${escapeHtml(id)}">Використати</button>`;
    const items = (res.data || []).map(i => {
        const v = splitIcon(i.name);
        return itemRow(v.icon, `${v.name} ×${i.quantity}`, '', i.effects, useBtn(i.item_id));
    });
    const loot = (res.loot_items || []).map(i => {
        const v = splitIcon(i.title || i.item_name);
        return itemRow(v.icon, `${v.name} ×${i.quantity}`, i.usable ? '' : [i.type_name, i.bonus].filter(Boolean).join(', '), i.effects, i.usable ? useBtn(i.item_name) : '');
    });
    setHtml(box, items.join('') + (loot.length ? '<div class="list-head">⚔️ Предмети з боїв/трейдів</div>' + loot.join('') : '') ||
        '<div class="empty">Інвентар порожній. Предмети продаються в магазині.<button class="btn btn-secondary" onclick="selectTab(\'shop\')">🏪 Магазин</button></div>');
}

async function loadMySkins() {
    const box = $('mySkins');
    const res = await load('/my-skins');
    if (!res) return;
    if (!res.success) {
        if (!box.querySelector('.row')) failBox(box, res.message, loadMySkins);
        return;
    }
    setHtml(box, (res.data || []).map(s => itemRow(s.icon, splitIcon(s.display_name).name, '', s.effects,
        s.equipped ? '<span class="state">✅ Одягнуто</span>' : `<button class="btn btn-secondary btn-small" data-equip="${escapeHtml(s.name)}">Одягнути</button>`)).join('') ||
        '<div class="empty">Скінів поки немає</div>');
}

function setupInventory() {
    $('inventory').addEventListener('click', (e) => {
        const use = e.target.closest('[data-use]'), wear = e.target.closest('[data-equip]');
        if (use) act('use', use, () => useItem(use.dataset.use));
        if (wear) act('skin', wear, () => equipSkin(wear.dataset.equip));
    });
}

async function useItem(itemId) {
    // ⚡ Енергетики використовуються пачкою з картки хряка (вкладка «Профіль»)
    if (itemId === 'energy' && energyHave > 0) {
        selectTab('profile');
        $('energyPanel').scrollIntoView({ block: 'center' });
        return;
    }
    const res = await api('/use-item', { item_id: itemId });
    toast(res.success ? 'Використано!' : res.message || 'Не вийшло використати, спробуй ще раз', res.success ? 'success' : 'error');
    await Promise.all([loadUserData(), loadInventory()]);
}

// ============================================
// 🏆 Топ
// ============================================
async function loadTop(boxId, path, emptyText) {
    const box = $(boxId);
    const res = await load(path);
    if (!res) return;
    if (!res.success) {
        if (!box.querySelector('.row')) failBox(box, res.message, () => loadTop(boxId, path, emptyText));
        return;
    }
    setHtml(box, (res.data || []).slice(0, 10).map((p, i) => `
        <div class="row nt ${Number(p.user_id) === tgUser.id ? 'me' : ''}">
            <span class="rank ${i < 3 ? 'top' : ''}">${['🥇', '🥈', '🥉'][i] || i + 1}</span>
            <div class="icon">${escapeHtml(p.skin_icon || '🐷')}</div>
            <div class="item-text"><div class="name">${escapeHtml(p.name || '?')} ${escapeHtml(p.badge || '')}</div>${p.username ? `<div class="small">${escapeHtml(p.username)}</div>` : ''}</div>
            <b>${fmtNum(p.weight)} ${escapeHtml(window.webappI18n.translate('кг'))}</b>
        </div>`).join('') || `<div class="empty">${emptyText}</div>`);
}

// ============================================
// Команди бота і вікно з відповіддю
// ============================================
function runCommand(command, button) {
    return act('cmd', button, async () => {
        const res = await api('/execute', { command });
        if (res.success && command === 'grow') {
            toast('🎉 Хряк твій! Тепер нагодуй його.', 'success');   // відповідь /grow говорить про кнопки чату
        } else if (res.success) {
            const text = plain(res.message || '');
            const [first, ...rest] = text.split('\n');
            const body = rest.join('\n').trim();
            openSheet(body ? first.replace(/:$/, '') : '', body || first);
        } else {
            toast(res.message || 'Команда не спрацювала, спробуй ще раз', 'error');
        }
        await loadUserData();
        loadTab(currentTab);
    });
}

// Розмітка повідомлень Telegram тут зайва: лишаємо сам текст
function plain(text) {
    return text.replace(/<\/?(b|i|u|s|code|pre|a)(\s[^>]*)?>/gi, '')
        .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&')
        .replace(/^(\s*)_(.+)_\s*$/gm, '$1$2')
        .replace(/^(\p{Extended_Pictographic}\ufe0f?) \1 /gmu, '$1 ').trim();
}

function openSheet(title, text) {
    const t = window.webappI18n.translate;
    fillSheet(title, () => { $('resultSheetText').textContent = t(text); });
    haptic('success');
}

function fillSheet(title, fill) {
    $('resultSheetTitle').textContent = window.webappI18n.translate(title);
    $('resultSheetTitle').style.display = title ? '' : 'none';
    fill();
    $('resultSheetText').scrollTop = 0;
    $('resultSheet').style.display = '';
    document.body.classList.add('locked');
    if (tg.BackButton) tg.BackButton.show();
}

function closeSheet() {
    $('resultSheet').style.display = 'none';
    document.body.classList.remove('locked');
    if (tg.BackButton) tg.BackButton.hide();
}

function setupSheet() {
    $('resultSheet').addEventListener('click', (e) => { if (e.target === $('resultSheet')) closeSheet(); });
    $('resultSheetClose').addEventListener('click', closeSheet);
    if (tg.BackButton) tg.BackButton.onClick(closeSheet);
}

async function openHelp() {
    const res = await api('/help');
    if (!res.success) {
        toast(res.message, 'error');
        return;
    }
    fillSheet('❓ Допомога', () => {
        $('resultSheetText').innerHTML = res.data.map(s => `<details><summary>${escapeHtml(s.title)}</summary>${s.commands.map(c =>
            `<div class="help-cmd"><b>/${escapeHtml(c.cmd)}</b> ${escapeHtml(c.desc)}</div>`).join('')}</details>`).join('');
    });
}

// ============================================
// ⭐ Донат за зірки Telegram
// ============================================
let starsData = null;
let starsCat = 'coins';

function setupStars() {
    $('tipBtn').addEventListener('click', () => {
        const n = parseInt($('tipAmount').value, 10);
        const min = (starsData && starsData.tip_min) || 1, max = (starsData && starsData.tip_max) || 10000;
        if (!n || n < min || n > max) toast(`Сума: ${min}–${max} ⭐`, 'error');
        else buyStars('tip', n, $('tipBtn'));
    });
    $('starsCats').addEventListener('click', (e) => {
        const chip = e.target.closest('.chip');
        if (!chip) return;
        haptic('selection');
        starsCat = chip.dataset.cat;
        renderStars();
    });
    $('starsItems').addEventListener('click', (e) => {
        const buy = e.target.closest('[data-buy]');
        if (buy) buyStars(buy.dataset.buy, undefined, buy);
    });
    $('starsBadges').addEventListener('click', (e) => {
        const pill = e.target.closest('.badge-pill');
        if (pill) act('badge', pill, () => setBadge(pill.classList.contains('shown') ? '' : pill.dataset.badge));
    });
}

async function loadStars() {
    const res = await load('/stars');
    if (!res) return;
    if (!res.success) {
        if (!starsData) failBox($('starsItems'), res.message || 'Магазин зараз не відкрився', loadStars);
        return;
    }
    starsData = res.data;
    renderStars();
}

function renderStars() {
    const d = starsData;
    if (!d) return;
    setText('starsTotal', fmtNum(d.total_stars));
    setHtml($('starsCats'), d.categories.map(c => `<button class="chip ${c.id === starsCat ? 'active' : ''}" data-cat="${escapeHtml(c.id)}">${escapeHtml(c.title)}</button>`).join(''));
    const cat = d.categories.find(c => c.id === starsCat) || d.categories[0];
    setHtml($('starsItems'), cat.items.map(item => `
        <div class="star-card">
            <div class="name">${escapeHtml(item.title)}</div>
            <div class="small">${escapeHtml(item.desc)}</div>
            ${effectsHtml(item.effects)}
            ${item.owned ? '<button class="btn" disabled>✅ Уже є</button>' : `<button class="btn btn-stars" data-buy="${escapeHtml(item.id)}">⭐ ${fmtNum(item.stars)}</button>`}
        </div>`).join(''));
    show('starsTip', starsCat === 'tips');
    setHtml($('starsBadges'), d.badges.map(b => `
        <button class="badge-pill ${b.shown ? 'shown' : ''}" data-badge="${escapeHtml(b.id)}" ${b.owned ? '' : 'disabled'}>${escapeHtml(b.icon)} <span>${escapeHtml(b.name)}</span>${b.shown ? ' ✓' : b.owned ? '' : ' 🔒'}</button>`).join(''));
    setHtml($('starsHistory'), d.history.map(o => `
        <div class="stat-row"><span>№${o.id} · ${escapeHtml(o.title)}</span><span class="${o.status === 'refunded' ? 'refunded' : ''}">${fmtNum(o.stars)} ⭐</span></div>`).join('') || '<div class="small">Покупок ще немає</div>');
}

function buyStars(productId, stars, button) {
    if (!tg.openInvoice) {
        toast('Онови Telegram, щоб платити зірками', 'error');
        return;
    }
    act('stars', button, async () => {
        const res = await api('/stars/invoice', { product_id: productId, stars });
        if (!res.success) {
            toast(res.message || 'Не вдалося створити рахунок', 'error');
            return;
        }
        const status = await new Promise(resolve => tg.openInvoice(res.link, resolve));
        if (status === 'paid') {
            toast('🎉 Дякуємо! Товар уже йде до тебе', 'success');
            // Товар видається, коли Telegram повідомить бота про оплату: оновлюємо кілька разів
            [1500, 4000, 8000].forEach(ms => setTimeout(() => { loadStars(); loadUserData(); }, ms));
        } else if (status === 'failed') {
            toast('Оплата не пройшла', 'error');
        }
    });
}

async function setBadge(badgeId) {
    const res = await api('/stars/badge', { badge_id: badgeId || null });
    if (res.success) toast(badgeId ? 'Значок показується біля імені' : 'Значок сховано', 'success');
    else toast(res.message || 'Не вдалося змінити значок', 'error');
    await Promise.all([loadStars(), loadUserData()]);
}

initApp();
