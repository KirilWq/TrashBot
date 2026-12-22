// Telegram WebApp initialization
const tg = window.Telegram.WebApp;

// API Base URL
const API_BASE = '/api/webapp';

// Store initData for authentication
const initData = tg.initData || '';

// Current user data
let userData = {
    id: tg.initDataUnsafe?.user?.id || null,
    username: tg.initDataUnsafe?.user?.username || 'Гравець',
    first_name: tg.initDataUnsafe?.user?.first_name || 'Гравець',
    chat_id: null
};

// Escape user-written text (pig names, usernames) before putting it into HTML
// Купівля пачками в магазині
const SHOP_PACKS = [1, 5, 10];
const SHOP_MAX_QTY = 100;
let currentCoins = null;
const buyingItems = new Set();

function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, ch => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[ch]));
}

// Helper function for authenticated requests
async function apiFetch(url, options = {}) {
    const headers = options.headers || {};
    if (initData) {
        headers['X-Telegram-Init-Data'] = encodeURIComponent(initData);
    }
    return fetch(url, { ...options, headers });
}

// Initialize the app
document.addEventListener('DOMContentLoaded', () => {
    initApp();
});

// Auto-refresh data every 10 seconds
let autoRefreshInterval = null;

function startAutoRefresh() {
    // Clear any existing interval
    if (autoRefreshInterval) {
        clearInterval(autoRefreshInterval);
    }
    
    // Update data every 20 seconds
    autoRefreshInterval = setInterval(() => {
        console.log('Auto-refreshing data...');
        loadUserData();
        
        // Refresh leaderboard if that tab is active
        const activeTab = document.querySelector('.tab-content.active');
        if (activeTab && activeTab.id === 'leaderboard') {
            loadLeaderboard();
        }
        
        // Refresh inventory if that tab is active
        if (activeTab && activeTab.id === 'inventory') {
            loadInventory();
            loadMySkins();
        }
    }, 20000); // 20 seconds
}

function stopAutoRefresh() {
    if (autoRefreshInterval) {
        clearInterval(autoRefreshInterval);
        autoRefreshInterval = null;
    }
}

function showAuthPrompt() {
    const content = document.querySelector('.content');
    const mainEl = document.getElementById('authPrompt');

    if (mainEl) {
        mainEl.style.display = 'block';
        return;
    }

    const promptDiv = document.createElement('div');
    promptDiv.id = 'authPrompt';
    promptDiv.style.cssText = 'text-align:center;padding:60px 20px;color:#8b8b9e;';
    promptDiv.innerHTML = `
        <div style="font-size:48px;margin-bottom:20px;">🔐</div>
        <h3 style="color:#fff;margin-bottom:10px;">Відкрий через Telegram</h3>
        <p style="margin-bottom:20px;">Цей Web App працює тільки через Telegram.<br>Відкрий бота й напиши /webapp</p>
    `;

    // Hide tabs while showing auth prompt
    document.querySelector('.tabs').style.display = 'none';

    // Insert before content
    const mainContent = document.querySelector('.content');
    mainContent.parentNode.insertBefore(promptDiv, mainContent);
}

function initApp() {
    // Expand the WebApp
    tg.expand();

    // Without Telegram user, show auth prompt
    if (!userData.id) {
        showAuthPrompt();
        return;
    }

    // Enable main button color
    tg.MainButton.setParams({
        color: '#667eea',
        text_color: '#ffffff'
    });

    // Set theme colors
    document.documentElement.style.setProperty('--tg-theme-bg-color', tg.themeParams.bg_color || '#0f0f1a');
    document.documentElement.style.setProperty('--tg-theme-text-color', tg.themeParams.text_color || '#ffffff');
    document.documentElement.style.setProperty('--tg-theme-hint-color', tg.themeParams.hint_color || '#8b8b9e');
    document.documentElement.style.setProperty('--tg-theme-link-color', tg.themeParams.link_color || '#00d4ff');
    document.documentElement.style.setProperty('--tg-theme-button-color', tg.themeParams.button_color || '#6c5ce7');
    document.documentElement.style.setProperty('--tg-theme-button-text-color', tg.themeParams.button_text_color || '#ffffff');
    document.documentElement.style.setProperty('--tg-theme-secondary-bg-color', tg.themeParams.secondary_bg_color || '#1a1a2e');

    // Set user info
    document.getElementById('username').textContent = userData.username;
    document.getElementById('userAvatar').textContent = userData.first_name.charAt(0).toUpperCase();

    // Шапка й тло Telegram у кольорі застосунку
    try {
        if (tg.setHeaderColor) tg.setHeaderColor('#0f0f1a');
        if (tg.setBackgroundColor) tg.setBackgroundColor('#0f0f1a');
    } catch (e) { /* старі клієнти Telegram */ }

    // Setup tabs
    setupTabs();
    setupStars();
    const wantTab = new URLSearchParams(location.search).get('tab') || tg.initDataUnsafe?.start_param;
    if (wantTab && document.getElementById(wantTab)) selectTab(wantTab);

    // Setup chat selector
    loadUserChats();

    // Setup feed buttons (MainButton and the big button in the pig card).
    // Their text and state are set by updateFeedButtons() once user data arrives.
    tg.MainButton.onClick(feedHryak);
    document.getElementById('feedBtn').addEventListener('click', feedHryak);
    document.getElementById('todayDailyBtn').addEventListener('click', async () => { await openCommand('/daily'); loadToday(); });
    document.getElementById('todayQuestsBtn').addEventListener('click', () => openCommand('/quests'));
    document.getElementById('todayBossBtn').addEventListener('click', async () => { await openCommand('/boss_attack'); loadToday(); });
    setupEnergyPanel();
    setInterval(updateFeedButtons, 30000);

    // Load initial data
    loadUserData();
    refreshNyEvent();

    // Start auto-refresh
    startAutoRefresh();

    // Ready
    tg.ready();
}

function setupTabs() {
    const tabBtns = document.querySelectorAll('.tab-btn');
    const tabContents = document.querySelectorAll('.tab-content');

    tabBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            if (btn.dataset.tab !== currentTab) haptic('selection');
            selectTab(btn.dataset.tab);
        });
    });
}

function selectTab(tabId) {
    const btn = document.querySelector(`.tab-btn[data-tab="${tabId}"]`);
    if (!btn) return;
    currentTab = tabId; // Save current tab
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.toggle('active', b === btn));
    document.querySelectorAll('.tab-content').forEach(c => c.classList.toggle('active', c.id === tabId));
    btn.scrollIntoView({ block: 'nearest', inline: 'center', behavior: 'smooth' });
    window.scrollTo({ top: 0, behavior: 'smooth' });
    loadTabData(tabId);
}

let userLoadedOnce = false;

async function loadUserData() {
    if (!userData.id) {
        showAuthPrompt();
        return;
    }

    // Повноекранне завантаження лише вперше: автооновлення кожні 20 с не блимає екраном
    if (!userLoadedOnce) showLoading(true);

    try {
        // Get user data from API - завжди відправляємо chat_id (навіть якщо null/0)
        const chatId = userData.chat_id || 0;
        const url = `${API_BASE}/user?user_id=${userData.id}&chat_id=${chatId}`;

        console.log('Loading user data from:', url);
        const response = await apiFetch(url);
        const data = await response.json();
        console.log('User data response:', data);

        if (data.success) {
            const user = data.data;
            userLoadedOnce = true;
            renderUserBadge(user.badge || '');
            const xpNow = Number(user.xp) || 0;
            const xpBar = document.getElementById('xpBar');
            if (xpBar) xpBar.style.width = `${Math.max(0, Math.min(100, xpNow))}%`;

            // Update header
            document.getElementById('coins').textContent = fmtNum(user.coins || 0);
            currentCoins = Number(user.coins) || 0;
            updateShopTotals();
            document.getElementById('xp').textContent = user.xp || 0;
            document.getElementById('userLevel').textContent = `Рівень ${user.level || 1}`;

            // Update hryak info
            if (user.hryak) {
                console.log('Hryak found:', user.hryak);
                document.getElementById('hryakName').textContent = user.hryak.name;
                document.getElementById('hryakWeight').textContent = `${user.hryak.weight} кг`;
                document.getElementById('maxWeight').textContent = `${user.hryak.max_weight} кг`;
                document.getElementById('feedCount').textContent = user.hryak.feed_count;
                document.getElementById('hryakAvatar').textContent = user.skin?.icon || '🐷';
                document.getElementById('equippedSkin').textContent = user.skin?.display_name || '-';

                feedState.hasHryak = true;
                feedState.nextFeedAt = user.hryak.can_feed ? 0 : (user.hryak.next_feed_at || 0);
                updateEnergyPanel(Number(user.energy) || 0);
            } else {
                console.log('No hryak found');
                document.getElementById('hryakName').textContent = 'Немає хряка';
                feedState.hasHryak = false;
                feedState.nextFeedAt = 0;
                updateEnergyPanel(0);
            }
            // Difference between server clock and this device's clock, in seconds
            if (user.server_time) {
                feedState.skew = user.server_time - Date.now() / 1000;
            }
            updateFeedButtons();

            // Update stats
            if (user.stats) {
                document.getElementById('levelStats').textContent = user.level || 1;
                document.getElementById('coinsStats').textContent = (user.coins || 0).toLocaleString();
                document.getElementById('xpStats').textContent = `${user.xp || 0}/100`;
                
                // Форматуємо статистику дуелей (В/П)
                const duelsWon = user.stats.duels_won || 0;
                const duelsLost = user.stats.duels_lost || 0;
                const duelsTotal = duelsWon + duelsLost;
                const duelsWinRate = duelsTotal > 0 ? Math.round((duelsWon / duelsTotal) * 100) : 0;
                document.getElementById('duelsStats').textContent = `${duelsWon}/${duelsLost} (${duelsWinRate}%)`;
                
                // Форматуємо статистику казино (В/П)
                const casinoWins = user.stats.casino_wins || 0;
                const casinoLosses = user.stats.casino_losses || 0;
                const casinoTotal = casinoWins + casinoLosses;
                const casinoWinRate = casinoTotal > 0 ? Math.round((casinoWins / casinoTotal) * 100) : 0;
                document.getElementById('casinoStats').textContent = `${casinoWins}/${casinoLosses} (${casinoWinRate}%)`;
                
                // Трахензебітен
                document.getElementById('trachenStats').textContent = user.trachen_stats?.total_times || 0;
                
                // Турніри
                document.getElementById('tournamentStats').textContent = user.tournament_stats?.tournaments_joined || 0;
                
                // Гільдія (показуємо назву та рівень)
                if (user.user_guild) {
                    const guildLevel = user.user_guild.level || 1;
                    document.getElementById('guildStats').textContent = `${user.user_guild.name} (Рів. ${guildLevel})`;
                } else {
                    document.getElementById('guildStats').textContent = '-';
                }
                
                // Боси
                document.getElementById('bossStats').textContent = user.boss_stats?.bosses_fought || 0;
                
                // Діти
                document.getElementById('childrenStats').textContent = user.children_count || 0;
            }
        }
    } catch (error) {
        console.error('Error loading user data:', error);
        console.error('Error message:', error.message);
        // Don't show alert popup, just log the error
    } finally {
        showLoading(false);
    }
}

function loadTabData(tabId) {
    switch(tabId) {
        case 'profile':
            refreshNyEvent();
            break;
        case 'today':
            loadToday();
            break;
        case 'shop':
            loadShop();
            loadSkins();
            break;
        case 'inventory':
            loadInventory();
            loadMySkins();
            break;
        case 'leaderboard':
            loadLeaderboard();
            loadGlobalLeaderboard();
            break;
        case 'stars':
            loadStars();
            break;
    }
}

// Що дає скін або предмет: рядки з сервера (item_info.py)
function effectsHtml(effects) {
    if (!effects || !effects.length) return '';
    return `<div class="effects">${effects.map(e => `<div class="effect">${escapeHtml(e)}</div>`).join('')}</div>`;
}

async function loadShop() {
    try {
        const response = await apiFetch(`${API_BASE}/shop`);
        const data = await response.json();
        
        const container = document.getElementById('shopItems');
        container.innerHTML = '';
        
        if (data.success) {
            data.data.forEach(item => {
                const itemEl = document.createElement('div');
                itemEl.className = 'shop-item';
                itemEl.dataset.itemId = item.item_id;
                itemEl.dataset.price = item.price;
                itemEl.dataset.qty = '1';
                itemEl.innerHTML = `
                    <div class="icon">${item.name.split(' ')[0]}</div>
                    <div class="name">${item.name}</div>
                    ${item.effects && item.effects.length ? effectsHtml(item.effects) : `<div class="desc">${item.description}</div>`}
                    <div class="price">💰 ${item.price}</div>
                    <div class="qty-chips">
                        ${SHOP_PACKS.map(q => `<button type="button" class="qty-chip${q === 1 ? ' active' : ''}" data-qty="${q}">×${q}</button>`).join('')}
                    </div>
                    <div class="qty-stepper">
                        <button type="button" class="qty-step" data-step="-1" aria-label="Менше">−</button>
                        <input class="qty-input" type="number" inputmode="numeric" min="1" max="${SHOP_MAX_QTY}" value="1" aria-label="Кількість">
                        <button type="button" class="qty-step" data-step="1" aria-label="Більше">+</button>
                    </div>
                    <div class="qty-total"></div>
                    <button class="btn btn-primary buy-btn">Купити</button>
                `;
                bindShopItem(itemEl, item);
                container.appendChild(itemEl);
            });
        }
    } catch (error) {
        console.error('Error loading shop:', error);
    }
}

async function loadNyEvent() {
    try {
        const response = await apiFetch(`${API_BASE}/ny-event`);
        const data = await response.json();
        return data.success ? data.data : null;
    } catch (error) {
        console.error('Error loading New Year event:', error);
        return null;
    }
}

// The ladder block lives in the profile tab, under the pig card
async function refreshNyEvent() {
    renderNyEvent(await loadNyEvent());
}

function renderNyEvent(ny) {
    const box = document.getElementById('nyEvent');
    if (!box) return;
    if (!ny || !ny.active) {
        box.style.display = 'none';
        box.innerHTML = '';
        return;
    }
    const marks = { claimed: '✅', ready: '🎁', locked: '🔒' };
    const rows = ny.tiers.map(t =>
        `<div class="ny-tier ny-${t.state}">${marks[t.state]} ${t.need} ❄️ → ${escapeHtml(t.label)}</div>`).join('');
    const anyReady = ny.tiers.some(t => t.state === 'ready');
    box.style.display = 'block';
    box.innerHTML = `
        <div class="ny-title">🎄 Новорічний івент</div>
        <div class="ny-flakes">❄️ Твої сніжинки: ${ny.flakes}</div>
        ${rows}
        ${anyReady ? '<button class="btn btn-primary" onclick="claimNy()">🎁 Забрати мої нагороди</button>' : ''}
    `;
}

function eventSkinButton(skin, ny) {
    const tier = ny && ny.active ? ny.tiers.find(t => t.skin === skin.name) : null;
    if (!tier) return '<button class="btn" disabled>🎄 Лише за івент</button>';
    if (tier.state === 'claimed') return '<button class="btn" disabled>✅ Забрано</button>';
    if (tier.state === 'ready') return `<button class="btn btn-primary" onclick="claimNy()">🎁 Забрати за ${tier.need} ❄️</button>`;
    return `<button class="btn" disabled>🔒 ${tier.need} ❄️ (у тебе ${ny.flakes})</button>`;
}

async function loadSkins() {
    try {
        const [response, ny] = await Promise.all([apiFetch(`${API_BASE}/skins`), loadNyEvent()]);
        const data = await response.json();
        renderNyEvent(ny);

        const container = document.getElementById('shopSkins');
        container.innerHTML = '';

        if (data.success) {
            data.data.forEach(skin => {
                const skinEl = document.createElement('div');
                skinEl.className = `skin-item rarity-${skin.rarity}`;
                skinEl.innerHTML = `
                    <div class="icon">${skin.icon}</div>
                    <div class="name">${skin.display_name}</div>
                    <div class="desc">${skin.description}</div>
                    ${effectsHtml(skin.effects)}
                    <div class="price">${skin.rarity === 'event' ? '❄️' : skin.rarity === 'stars' ? '⭐ за зірки' : '💰 ' + fmtNum(skin.price)}</div>
                    ${skin.rarity === 'event'
                        ? eventSkinButton(skin, ny)
                        : skin.rarity === 'stars'
                            ? `<button class="btn btn-stars" onclick="selectTab('stars'); selectStarsCat('skins')">⭐ У донаті</button>`
                            : `<button class="btn btn-primary" onclick="buySkin('${skin.name}', ${skin.price})">Купити</button>`}
                `;
                container.appendChild(skinEl);
            });
        }
    } catch (error) {
        console.error('Error loading skins:', error);
    }
}

let nyClaiming = false;
async function claimNy() {
    if (nyClaiming) return;
    nyClaiming = true;
    try {
        const response = await apiFetch(`${API_BASE}/ny-claim`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ chat_id: userData.chat_id || -1 })
        });
        const data = await response.json();
        if (data.success && data.got && data.got.length) {
            tg.showAlert('🎉 Нагороди отримано:\n' + data.got.map(g => '• ' + g).join('\n') +
                '\n\nСкін можна одягнути у вкладці «Інвентар».');
            loadUserData();
            loadMySkins();
        } else if (data.success) {
            tg.showAlert('❄️ Поки нічого забрати.');
        } else {
            tg.showAlert('❌ ' + (data.message || 'Не вдалося забрати нагороди'));
        }
    } catch (error) {
        console.error('Error claiming New Year rewards:', error);
        tg.showAlert('❌ Не вдалося забрати нагороди');
    } finally {
        nyClaiming = false;
        loadSkins();
    }
}

async function loadInventory() {
    try {
        const chatId = userData.chat_id || -1;
        const response = await apiFetch(`${API_BASE}/inventory?user_id=${userData.id}&chat_id=${chatId}`);
        const data = await response.json();

        console.log('Inventory response:', data);

        const container = document.getElementById('inventoryItems');
        container.innerHTML = '';

        let hasItems = false;

        // Show shop items (by item_id string like 'energy', 'spermobak', etc.)
        if (data.success && data.data && data.data.length > 0) {
            hasItems = true;
            const sectionTitle = document.createElement('div');
            sectionTitle.style.cssText = 'padding: 10px; font-size: 13px; color: var(--tg-theme-hint-color); border-bottom: 1px solid rgba(255,255,255,0.1);';
            sectionTitle.textContent = '🏪 Предмети магазину';
            container.appendChild(sectionTitle);

            data.data.forEach(item => {
                const itemEl = document.createElement('div');
                itemEl.className = 'inventory-item';
                itemEl.innerHTML = `
                    <div class="item-info">
                        <span class="item-icon">${item.icon || '📦'}</span>
                        <div class="item-details">
                            <span class="item-name">${item.name}</span>
                            <span class="item-quantity">x${item.quantity}${item.effects && item.effects.length ? '' : (item.description ? ': ' + item.description : '')}</span>
                            ${effectsHtml(item.effects)}
                        </div>
                    </div>
                    <button class="btn btn-primary" style="width: auto; padding: 8px 16px;" onclick="useItem('${item.item_id}')">Використати</button>
                `;
                container.appendChild(itemEl);
            });
        }

        // Show loot/traded items (by numeric ID)
        if (data.success && data.loot_items && data.loot_items.length > 0) {
            hasItems = true;
            const sectionTitle = document.createElement('div');
            sectionTitle.style.cssText = 'padding: 10px; font-size: 13px; color: var(--tg-theme-hint-color); border-bottom: 1px solid rgba(255,255,255,0.1); margin-top: 10px;';
            sectionTitle.textContent = '⚔️ Предмети з боїв/трейдів';
            container.appendChild(sectionTitle);

            data.loot_items.forEach(item => {
                const itemEl = document.createElement('div');
                itemEl.className = 'inventory-item';
                itemEl.innerHTML = `
                    <div class="item-info">
                        <span class="item-icon">${item.icon || '📦'}</span>
                        <div class="item-details">
                            <span class="item-name">${escapeHtml(item.item_name)}</span>
                            <span class="item-quantity">x${item.quantity} | ${item.rarity} | ${item.bonus_type ? '+' + item.bonus_value + ' ' + item.bonus_type : ''}</span>
                        </div>
                    </div>
                    <button class="btn btn-primary" style="width: auto; padding: 8px 16px;" onclick="useItem(${item.id})">Використати</button>
                `;
                container.appendChild(itemEl);
            });
        }

        if (!hasItems) {
            container.innerHTML = '<div style="padding: 20px; text-align: center; color: var(--tg-theme-hint-color);">Інвентар порожній</div>';
        }
    } catch (error) {
        console.error('Error loading inventory:', error);
    }
}

async function loadMySkins() {
    try {
        const chatId = userData.chat_id || -1;
        
        // Load only user's owned skins
        const mySkinsResponse = await apiFetch(`${API_BASE}/my-skins?user_id=${userData.id}&chat_id=${chatId}`);
        const mySkinsData = await mySkinsResponse.json();

        console.log('My skins:', mySkinsData);

        const container = document.getElementById('mySkins');
        container.innerHTML = '';

        if (mySkinsData.success && mySkinsData.data.length > 0) {
            mySkinsData.data.forEach(skin => {
                const skinEl = document.createElement('div');
                skinEl.className = `my-skin-item rarity-${skin.rarity}`;
                
                const isEquipped = skin.equipped;
                
                skinEl.innerHTML = `
                    <div class="item-info">
                        <span class="item-icon">${skin.icon}</span>
                        <div class="item-details">
                            <span class="item-name">${skin.display_name}</span>
                            <span class="item-quantity">
                                ${isEquipped ? '✅ Одягнуто' : 'У власності'}
                            </span>
                            ${effectsHtml(skin.effects)}
                        </div>
                    </div>
                    ${!isEquipped ? 
                        `<button class="btn btn-primary" style="width: auto; padding: 8px 16px;" onclick="equipSkin('${skin.name}')">Одягнути</button>` : 
                        `<button class="btn" disabled style="width: auto; padding: 8px 16px; background: #4caf50; color: white;" disabled>Одягнуто</button>`}
                `;
                container.appendChild(skinEl);
            });
        } else {
            // User has no skins - show default classic skin
            container.innerHTML = `
                <div class="my-skin-item rarity-common">
                    <div class="item-info">
                        <span class="item-icon">🐷</span>
                        <div class="item-details">
                            <span class="item-name">🐷 Класичний</span>
                            <span class="item-quantity">✅ Одягнуто (за замовчуванням)</span>
                            ${effectsHtml(['👀 Лише вигляд, без бонусів'])}
                        </div>
                    </div>
                    <button class="btn" disabled style="width: auto; padding: 8px 16px; background: #4caf50; color: white;" disabled>Одягнуто</button>
                </div>
            `;
        }
    } catch (error) {
        console.error('Error loading my skins:', error);
    }
}

async function loadLeaderboard() {
    try {
        const chatId = userData.chat_id || null;
        
        console.log('Loading leaderboard for chat:', chatId);
        
        // Load chat top - only if chatId is valid
        if (!chatId || chatId === 0) {
            document.getElementById('chatTop').innerHTML = '<div style="padding: 20px; text-align: center; color: var(--tg-theme-hint-color);">Обери чат</div>';
            return;
        }
        
        const chatResponse = await apiFetch(`${API_BASE}/leaderboard/chat?chat_id=${chatId}`);
        const chatData = await chatResponse.json();
        
        console.log('Chat leaderboard response:', chatData);

        const chatContainer = document.getElementById('chatTop');
        chatContainer.innerHTML = '';

        if (chatData.success && chatData.data.length > 0) {
            chatData.data.slice(0, 10).forEach((player, index) => {
                const playerEl = document.createElement('div');
                playerEl.className = 'leaderboard-item';
                
                // Use skin icon if equipped, otherwise default pig
                const skinIcon = player.skin_icon || '🐷';
                const username = player.username || `ID ${player.user_id}`;
                
                playerEl.innerHTML = `
                    <span class="rank ${index < 3 ? 'rank-' + (index + 1) : ''}">${index + 1}</span>
                    <div class="leaderboard-info">
                        <span class="leaderboard-avatar">${skinIcon}</span>
                        <div class="leaderboard-details">
                            <span class="leaderboard-name">${escapeHtml(player.name || 'Невідомо')} ${player.badge ? `<span class="lb-badge">${escapeHtml(player.badge)}</span>` : ''}<span class="lb-user">${escapeHtml(username)}</span></span>
                            <span class="leaderboard-value">${player.weight} кг</span>
                        </div>
                    </div>
                `;
                chatContainer.appendChild(playerEl);
            });
        } else {
            chatContainer.innerHTML = '<div style="padding: 20px; text-align: center; color: var(--tg-theme-hint-color);">Немає гравців в цьому чаті</div>';
        }
    } catch (error) {
        console.error('Error loading leaderboard:', error);
    }
}

async function loadGlobalLeaderboard() {
    try {
        console.log('Loading global leaderboard...');
        
        // Load global top
        const globalResponse = await apiFetch(`${API_BASE}/leaderboard/global`);
        const globalData = await globalResponse.json();
        
        console.log('Global leaderboard response:', globalData);

        const globalContainer = document.getElementById('globalTop');
        globalContainer.innerHTML = '';

        if (globalData.success && globalData.data.length > 0) {
            globalData.data.slice(0, 10).forEach((player, index) => {
                const playerEl = document.createElement('div');
                playerEl.className = 'leaderboard-item';
                
                // Use skin icon if equipped, otherwise default pig
                const skinIcon = player.skin_icon || '🐷';
                const username = player.username || `ID ${player.user_id}`;
                
                playerEl.innerHTML = `
                    <span class="rank ${index < 3 ? 'rank-' + (index + 1) : ''}">${index + 1}</span>
                    <div class="leaderboard-info">
                        <span class="leaderboard-avatar">${skinIcon}</span>
                        <div class="leaderboard-details">
                            <span class="leaderboard-name">${escapeHtml(player.name || 'Невідомо')} ${player.badge ? `<span class="lb-badge">${escapeHtml(player.badge)}</span>` : ''}<span class="lb-user">${escapeHtml(username)}</span></span>
                            <span class="leaderboard-value">${player.weight} кг</span>
                        </div>
                    </div>
                `;
                globalContainer.appendChild(playerEl);
            });
            console.log(`Loaded ${globalData.data.length} players to global leaderboard`);
        } else {
            globalContainer.innerHTML = '<div style="padding: 20px; text-align: center; color: var(--tg-theme-hint-color);">Немає гравців</div>';
            console.log('Global leaderboard is empty');
        }
    } catch (error) {
        console.error('Error loading global leaderboard:', error);
    }
}

// Feed cooldown state, filled by loadUserData()
let feedState = { hasHryak: false, nextFeedAt: 0, skew: 0 };
let feeding = false;
let feedReadyTimeout = null;

// Seconds left until the pig can be fed, using the server clock
function feedSecondsLeft() {
    if (!feedState.nextFeedAt) return 0;
    const serverNow = Date.now() / 1000 + feedState.skew;
    return Math.max(0, Math.ceil(feedState.nextFeedAt - serverNow));
}

function feedWaitText(seconds) {
    const totalMin = Math.ceil(seconds / 60);
    const h = Math.floor(totalMin / 60);
    const m = totalMin % 60;
    return h > 0 ? `⏳ Через ${h} год ${m} хв` : `⏳ Через ${m} хв`;
}

// Sync the big button in the pig card and the Telegram MainButton
function updateFeedButtons() {
    const btn = document.getElementById('feedBtn');
    if (!btn) return;

    if (!feedState.hasHryak) {
        btn.style.display = 'none';
        tg.MainButton.hide();
        return;
    }
    btn.style.display = '';

    const left = feedSecondsLeft();
    let text = '🍽️ Нагодувати';
    let mainText = '🍽️ НАГОДУВАТИ ХРЯКА';
    let enabled = !feeding;
    if (left > 0) {
        text = mainText = feedWaitText(left);
        enabled = false;
        // Re-enable right when the cooldown ends, not up to 30 s later
        clearTimeout(feedReadyTimeout);
        if (left <= 30) feedReadyTimeout = setTimeout(updateFeedButtons, left * 1000 + 500);
    }

    if (btn.dataset.label !== text) {
        btn.dataset.label = text;
        btn.textContent = text;
    }
    btn.disabled = !enabled;

    tg.MainButton.setText(mainText);
    if (enabled) {
        tg.MainButton.setParams({ color: tg.themeParams.button_color || '#667eea' });
        tg.MainButton.enable();
    } else {
        tg.MainButton.setParams({ color: tg.themeParams.hint_color || '#8b8b9e' });
        tg.MainButton.disable();
    }
    tg.MainButton.show();
}

function feedHryak() {
    if (feeding || !feedState.hasHryak || feedSecondsLeft() > 0) return;
    feeding = true;  // block double taps while the confirm and the request are open
    updateFeedButtons();

    const finish = () => {
        feeding = false;
        updateFeedButtons();
    };

    try {
        tg.showConfirm('Нагодувати хряка?', async (confirm) => {
            if (!confirm) {
                finish();
                return;
            }
            showLoading(true);
            try {
                const response = await apiFetch(`${API_BASE}/feed`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        user_id: userData.id,
                        chat_id: userData.chat_id || -1
                    })
                });

                const data = await response.json();

                if (data.success) {
                    const d = data.data;
                    const extra = (d.extra || []).length ? '\n\n' + d.extra.join('\n') : '';
                    const msg = `Вага: ${d.old_weight} → ${d.new_weight} кг (${d.change >= 0 ? '+' : ''}${d.change})` + extra;
                    showResultSheet('🍽️ Хряк наївся!', msg);
                } else {
                    toast(data.message || 'Не вийшло нагодувати, спробуй ще раз', 'error');
                }
            } catch (error) {
                console.error('Error feeding:', error);
                toast('Не вийшло нагодувати, спробуй ще раз', 'error');
            } finally {
                showLoading(false);
                feeding = false;
                await loadUserData();  // updates the card and the cooldown timer
                updateFeedButtons();   // also when the reload failed
                refreshNyEvent();      // feeding can give snowflakes
            }
        });
    } catch (error) {
        // showConfirm is missing or another popup is already open
        console.error('Error opening feed confirm:', error);
        finish();
    }
}

// ⚡ Кілька енергетиків за раз: кожен енергетик одразу годує хряка
const ENERGY_PACKS = [1, 5, 10];
const ENERGY_MAX = 1000;
let energyHave = 0;
let energyQty = 1;
let usingEnergy = false;

function clampEnergy(value) {
    const n = Math.floor(Number(value));
    const max = Math.max(1, Math.min(energyHave, ENERGY_MAX));
    if (!Number.isFinite(n) || n < 1) return 1;
    return Math.min(n, max);
}

function setEnergyQty(qty, fromInput) {
    energyQty = clampEnergy(qty);
    const input = document.getElementById('energyQty');
    if (input && !fromInput) input.value = energyQty;
    document.querySelectorAll('#energyChips .qty-chip').forEach(chip => {
        const v = chip.dataset.qty === 'all' ? energyHave : Number(chip.dataset.qty);
        chip.classList.toggle('active', v === energyQty);
    });
    const btn = document.getElementById('energyBtn');
    if (btn) {
        btn.textContent = `⚡ Використати ×${energyQty}`;
        btn.disabled = usingEnergy || energyHave < 1;
    }
}

function updateEnergyPanel(have) {
    energyHave = Math.max(0, Number(have) || 0);
    const panel = document.getElementById('energyPanel');
    if (!panel) return;
    if (!feedState.hasHryak || energyHave < 1) {
        panel.style.display = 'none';
        return;
    }
    panel.style.display = '';
    document.getElementById('energyCount').textContent = energyHave;
    const input = document.getElementById('energyQty');
    if (input) input.max = Math.min(energyHave, ENERGY_MAX);
    const chips = document.getElementById('energyChips');
    const packs = ENERGY_PACKS.filter(q => q <= energyHave);
    let html = packs.map(q => `<button type="button" class="qty-chip" data-qty="${q}">×${q}</button>`).join('');
    if (energyHave > 1 && !packs.includes(energyHave)) {
        html += `<button type="button" class="qty-chip" data-qty="all">Всі ×${energyHave}</button>`;
    }
    chips.innerHTML = html;
    chips.querySelectorAll('.qty-chip').forEach(chip => {
        chip.addEventListener('click', () => setEnergyQty(chip.dataset.qty === 'all' ? energyHave : chip.dataset.qty));
    });
    setEnergyQty(energyQty);
}

function setupEnergyPanel() {
    const panel = document.getElementById('energyPanel');
    if (!panel) return;
    panel.querySelectorAll('.qty-step').forEach(step => {
        step.addEventListener('click', () => setEnergyQty(energyQty + Number(step.dataset.step)));
    });
    const input = document.getElementById('energyQty');
    input.addEventListener('input', () => {
        if (input.value === '') return;
        setEnergyQty(input.value, true);
    });
    input.addEventListener('blur', () => setEnergyQty(input.value || 1));
    document.getElementById('energyBtn').addEventListener('click', () => useEnergy(energyQty));
}

function useEnergy(qty) {
    if (usingEnergy || !feedState.hasHryak || energyHave < 1) return;
    qty = clampEnergy(qty);
    const extraFree = feedSecondsLeft() <= 0 ? ' Хряка вже можна годувати, тож буде ще +1 звичайне годування.' : '';
    usingEnergy = true;
    setEnergyQty(qty);
    const requestId = newRequestId();
    const done = () => {
        usingEnergy = false;
        setEnergyQty(energyQty);
    };
    try {
        tg.showConfirm(`Використати енергетиків: ${qty} і нагодувати хряка ${qty} разів?${extraFree}`, async (confirm) => {
            if (!confirm) {
                done();
                return;
            }
            showLoading(true);
            try {
                const response = await apiFetch(`${API_BASE}/feed`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        user_id: userData.id,
                        chat_id: userData.chat_id || -1,
                        energy: qty,
                        request_id: requestId
                    })
                });
                const data = await response.json();
                if (data.success) {
                    const d = data.data;
                    let msg = `Нагодовано разів: ${d.fed}\n`;
                    msg += `⚡ Використано енергетиків: ${d.energy_used}${d.free ? ' (+1 звичайне годування)' : ''}. Залишилось: ${d.energy_left}\n`;
                    msg += `Вага: ${d.old_weight} → ${d.new_weight} кг (${d.change >= 0 ? '+' : ''}${d.change})\n`;
                    if (d.fed > 1) msg += `Найкраще годування: ${d.best >= 0 ? '+' : ''}${d.best} кг, найгірше: ${d.worst >= 0 ? '+' : ''}${d.worst} кг\n`;
                    msg += `💰 Нагорода: +${d.coins} монет, +${d.xp} XP`;
                    if ((d.extra || []).length) msg += '\n\n' + d.extra.join('\n');
                    showResultSheet('⚡ Хряк наївся!', msg);
                } else if (!data.duplicate) {
                    toast(data.message || 'Не вийшло нагодувати, спробуй ще раз', 'error');
                }
            } catch (error) {
                console.error('Error using energy:', error);
                toast('Не вийшло нагодувати, спробуй ще раз', 'error');
            } finally {
                showLoading(false);
                usingEnergy = false;
                await loadUserData();
                setEnergyQty(energyQty);
                loadInventory();
                refreshNyEvent();
            }
        });
    } catch (error) {
        console.error('Error opening energy confirm:', error);
        done();
    }
}

function clampQty(value) {
    const n = Math.floor(Number(value));
    if (!Number.isFinite(n) || n < 1) return 1;
    return Math.min(n, SHOP_MAX_QTY);
}

function setShopQty(itemEl, qty, fromInput) {
    qty = clampQty(qty);
    itemEl.dataset.qty = String(qty);
    const input = itemEl.querySelector('.qty-input');
    if (input && !fromInput) input.value = qty;
    itemEl.querySelectorAll('.qty-chip').forEach(chip => {
        chip.classList.toggle('active', Number(chip.dataset.qty) === qty);
    });
    updateShopTotal(itemEl);
}

function updateShopTotal(itemEl) {
    const qty = clampQty(itemEl.dataset.qty);
    const price = Number(itemEl.dataset.price) || 0;
    const total = qty * price;
    const totalEl = itemEl.querySelector('.qty-total');
    const btn = itemEl.querySelector('.buy-btn');
    const short = currentCoins !== null && total > currentCoins;
    if (totalEl) {
        totalEl.textContent = `Разом: 💰 ${total}` + (short ? ` · не вистачає: ${total - currentCoins}` : '');
        totalEl.classList.toggle('short', short);
    }
    if (btn) btn.textContent = qty > 1 ? `Купити ×${qty}` : 'Купити';
}

function updateShopTotals() {
    document.querySelectorAll('#shopItems .shop-item').forEach(updateShopTotal);
}

function bindShopItem(itemEl, item) {
    itemEl.querySelectorAll('.qty-chip').forEach(chip => {
        chip.addEventListener('click', () => setShopQty(itemEl, chip.dataset.qty));
    });
    itemEl.querySelectorAll('.qty-step').forEach(step => {
        step.addEventListener('click', () => setShopQty(itemEl, clampQty(itemEl.dataset.qty) + Number(step.dataset.step)));
    });
    const input = itemEl.querySelector('.qty-input');
    if (input) {
        input.addEventListener('input', () => {
            if (input.value === '') return;
            const n = Math.floor(Number(input.value));
            if (n > SHOP_MAX_QTY) input.value = SHOP_MAX_QTY;
            setShopQty(itemEl, input.value, true);
        });
        input.addEventListener('blur', () => setShopQty(itemEl, input.value || 1));
    }
    itemEl.querySelector('.buy-btn').addEventListener('click', () => {
        buyItem(item.item_id, item.price, clampQty(itemEl.dataset.qty), item.name);
    });
    updateShopTotal(itemEl);
}

function newRequestId() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return Date.now().toString(36) + Math.random().toString(36).slice(2);
}

async function buyItem(itemId, price, quantity = 1, name = '') {
    if (buyingItems.has(itemId)) return;
    quantity = clampQty(quantity);
    const total = price * quantity;
    const question = quantity > 1
        ? `Купити ${quantity} × ${name}? Разом: ${total} монет`
        : `Купити предмет за ${price} монет?`;
    buyingItems.add(itemId);
    const requestId = newRequestId();
    try {
        tg.showConfirm(question, async (confirm) => {
            if (!confirm) {
                buyingItems.delete(itemId);
                return;
            }
            showLoading(true);
            try {
                const requestBody = {
                    user_id: userData.id,
                    chat_id: userData.chat_id || -1,  // Ensure chat_id is set
                    item_id: itemId,
                    quantity: quantity,
                    request_id: requestId
                };

                const response = await apiFetch(`${API_BASE}/buy-item`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(requestBody)
                });

                const data = await response.json();

                if (data.success) {
                    if (typeof data.balance === 'number') {
                        currentCoins = data.balance;
                        document.getElementById('coins').textContent = data.balance;
                    }
                    toast(quantity > 1 ? `Куплено ×${quantity}. Витрачено: ${data.total ?? total} монет` : 'Куплено!', 'success');
                    loadUserData();
                    loadInventory();
                } else if (!data.duplicate) {
                    toast(data.message || 'Не вийшло купити, спробуй ще раз', 'error');
                }
            } catch (error) {
                console.error('Error buying item:', error);
                toast('Не вийшло купити, спробуй ще раз', 'error');
            } finally {
                showLoading(false);
                buyingItems.delete(itemId);
            }
        });
    } catch (error) {
        // showConfirm is missing or another popup is already open
        console.error('Error opening buy confirm:', error);
        buyingItems.delete(itemId);
    }
}

async function buySkin(skinName, price) {
    tg.showConfirm(`Купити скін за ${price} монет?`, async (confirm) => {
        if (confirm) {
            showLoading(true);

            try {
                const requestBody = {
                    user_id: userData.id,
                    chat_id: userData.chat_id || -1,  // Ensure chat_id is set
                    skin_name: skinName
                };
                
                console.log('Buying skin:', requestBody);

                const response = await apiFetch(`${API_BASE}/buy-skin`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(requestBody)
                });

                const data = await response.json();
                console.log('Buy skin response:', data);

                if (data.success) {
                    toast('Куплено!', 'success');
                    loadUserData();
                    loadMySkins();
                } else {
                    toast(data.message || 'Не вийшло купити, спробуй ще раз', 'error');
                }
            } catch (error) {
                console.error('Error buying skin:', error);
                toast('Не вийшло купити, спробуй ще раз', 'error');
            } finally {
                showLoading(false);
            }
        }
    });
}

async function useItem(itemId) {
    // ⚡ Енергетики використовуються пачкою з картки хряка (вкладка «Профіль»)
    if (itemId === 'energy' && feedState.hasHryak && energyHave > 0) {
        const homeTab = document.querySelector('.tab-btn[data-tab="profile"]');
        if (homeTab) homeTab.click();
        const panel = document.getElementById('energyPanel');
        if (panel) panel.scrollIntoView({ behavior: 'smooth', block: 'center' });
        return;
    }
    try {
        const requestBody = {
            user_id: userData.id,
            chat_id: userData.chat_id || -1,
            item_id: itemId
        };
        
        console.log('Using item:', requestBody);

        const response = await apiFetch(`${API_BASE}/use-item`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(requestBody)
        });

        const data = await response.json();
        console.log('Use item response:', data);

        if (data.success) {
            toast('Використано!', 'success');
            loadUserData();
            loadInventory();
        } else {
            toast(data.message || 'Не вийшло використати, спробуй ще раз', 'error');
        }
    } catch (error) {
        console.error('Error using item:', error);
        toast('Не вийшло використати, спробуй ще раз', 'error');
    }
}

async function equipSkin(skinName) {
    try {
        const requestBody = {
            user_id: userData.id,
            chat_id: userData.chat_id || -1,  // Ensure chat_id is set
            skin_name: skinName
        };
        
        console.log('Equipping skin:', requestBody);

        const response = await apiFetch(`${API_BASE}/equip-skin`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(requestBody)
        });

        const data = await response.json();
        console.log('Equip skin response:', data);

        if (data.success) {
            toast('Одягнуто!', 'success');
            loadUserData();
            loadMySkins();
        } else {
            toast(data.message || 'Помилка', 'error');
        }
    } catch (error) {
        console.error('Error equipping skin:', error);
        toast('Помилка', 'error');
    }
}

async function openCommand(command) {
    // Execute command via API
    try {
        const commandPath = command.startsWith('/') ? command.substring(1) : command;
        
        const response = await apiFetch(`${API_BASE}/execute`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                user_id: userData.id,
                chat_id: userData.chat_id || -1,
                command: commandPath
            })
        });
        
        const data = await response.json();
        
        if (data.success) {
            showResultSheet(command, data.message || 'Готово');
            loadUserData();
        } else {
            tg.showAlert(`${command}\n\n❌ ${data.message || 'Помилка!'}`);
        }
    } catch (error) {
        console.error('Error executing command:', error);
        tg.showAlert(`${command}\n\n❌ Команда не спрацювала, спробуй ще раз`);
    }
}

// Shows the command's real answer inside the app (quests, daily bonus, achievements, boss)
function showResultSheet(title, text) {
    let sheet = document.getElementById('resultSheet');
    if (!sheet) {
        sheet = document.createElement('div');
        sheet.id = 'resultSheet';
        sheet.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,0.55);z-index:1000;display:flex;align-items:flex-end;';
        sheet.innerHTML = `
            <div style="background:var(--tg-theme-bg-color,#fff);color:var(--tg-theme-text-color,#000);width:100%;max-height:80vh;overflow:auto;border-radius:16px 16px 0 0;padding:16px;">
                <div id="resultSheetTitle" style="font-weight:600;margin-bottom:8px;"></div>
                <div id="resultSheetText" style="white-space:pre-wrap;font-size:14px;line-height:1.4;"></div>
                <button class="btn btn-primary" style="margin-top:12px;width:100%;" id="resultSheetClose">Закрити</button>
            </div>`;
        document.body.appendChild(sheet);
        sheet.addEventListener('click', (e) => { if (e.target === sheet) sheet.style.display = 'none'; });
        document.getElementById('resultSheetClose').addEventListener('click', () => { sheet.style.display = 'none'; });
    }
    document.getElementById('resultSheetTitle').textContent = title;
    document.getElementById('resultSheetText').textContent = text;
    sheet.style.display = 'flex';
    if (tg.HapticFeedback) tg.HapticFeedback.notificationOccurred('success');
}

// Bottom nav buttons handlers
function openMenu() {
    openCommand('/menu');
}

function openHelp() {
    openCommand('/help');
}

function openBoss() {
    openCommand('/boss');
}

// Action buttons handlers
function openQuests() {
    openCommand('/quests');
}

function openDaily() {
    openCommand('/daily');
}

function openAchievements() {
    openCommand('/achievements');
}

function openGrow() {
    openCommand('/grow');
}

function showLoading(show) {
    const loading = document.getElementById('loading');
    if (show) {
        loading.classList.add('active');
    } else {
        loading.classList.remove('active');
    }
}

// Handle visibility change
document.addEventListener('visibilitychange', () => {
    if (!document.hidden) {
        loadUserData();
    }
});

// Chat Selector Functions
async function loadUserChats() {
    if (!userData.id) return;

    try {
        const response = await apiFetch(`${API_BASE}/user-chats?user_id=${userData.id}`);
        const data = await response.json();

        const chatSelect = document.getElementById('chatSelect');
        const chatSelector = document.getElementById('chatSelector');

        if (data.success && data.data.length > 0) {
            chatSelector.style.display = 'block';

            data.data.forEach(chat => {
                const option = document.createElement('option');
                option.value = chat.chat_id;
                option.textContent = `${chat.hryak_name || 'Хряк'} (Чат ${chat.chat_id})`;
                chatSelect.appendChild(option);
            });

            chatSelect.addEventListener('change', (e) => {
                userData.chat_id = Number(e.target.value);
                console.log('✅ Chat changed to:', userData.chat_id);
                // Reload all data for new chat
                loadUserData();
                loadTabData(currentTab || 'profile');
            });

            // Set default chat
            if (data.data.length > 0) {
                userData.chat_id = data.data[0].chat_id;
                chatSelect.value = data.data[0].chat_id;
                console.log('Default chat set to:', userData.chat_id);
            }
        } else {
            console.log('No chats found for user');
        }
    } catch (error) {
        console.error('Error loading chats:', error);
    }
}

// Track current tab
let currentTab = 'profile';


// ---------- 📅 Вкладка «Сьогодні» ----------
function hmText(seconds) {
    const totalMin = Math.ceil(seconds / 60);
    const h = Math.floor(totalMin / 60);
    const m = totalMin % 60;
    return h > 0 ? `${h} год ${m} хв` : `${m} хв`;
}

function progressBar(p, t) {
    const pct = t > 0 ? Math.round(Math.min(p, t) / t * 100) : 0;
    return `<div class="today-bar"><div class="today-bar-fill" style="width:${pct}%"></div></div>`;
}

async function loadToday() {
    const feedEl = document.getElementById('todayFeed');
    if (!feedEl) return;
    if (!feedState.hasHryak) {
        feedEl.textContent = '🐷 Спочатку заведи хряка: /grow';
    } else {
        const left = feedSecondsLeft();
        feedEl.textContent = left > 0 ? `🍽 Нагодувати можна через ${hmText(left)}` : '🍽 Хряк голодний, тисни кнопку внизу!';
    }
    try {
        const chatId = userData.chat_id || -1;
        const response = await apiFetch(`${API_BASE}/today?chat_id=${chatId}`);
        const res = await response.json();
        if (!res.success) return;
        const d = res.data;

        const dailyEl = document.getElementById('todayDaily');
        const dailyBtn = document.getElementById('todayDailyBtn');
        if (d.daily) {
            dailyEl.textContent = d.daily.ready
                ? `🎁 Щоденний бонус чекає! Стрік: ${d.daily.streak}`
                : `🎁 Щоденний бонус через ${hmText(d.daily.left)}. Стрік: ${d.daily.streak}`;
            dailyBtn.disabled = !d.daily.ready;
        }

        document.getElementById('todayQuests').innerHTML = (d.quests || []).map(q => {
            const mark = q.state === 'claimed' ? '✅' : q.state === 'ready' ? '🎁' : '⬜';
            return `<div class="today-item"><div>${mark} <b>${escapeHtml(q.name)}</b>: ${escapeHtml(q.desc)}</div>
                    ${progressBar(q.progress, q.target)}<div class="today-small">${q.progress}/${q.target}</div></div>`;
        }).join('') || '<div class="today-small">Квестів сьогодні немає</div>';

        const weekHtml = (d.week || []).map(w => `<div class="today-item"><div>${w.done ? '✅' : '⬜'} ${escapeHtml(w.title)}</div>
                ${progressBar(w.progress, w.target)}<div class="today-small">${w.progress}/${w.target}. Нагорода: ${escapeHtml(w.reward)}</div></div>`).join('');
        document.getElementById('todayWeek').innerHTML = weekHtml +
            `<div class="today-small">${d.week_all_done ? '✅' : '🏆'} За всі три: ${escapeHtml(d.week_all_reward || '')}</div>`;

        const bossEl = document.getElementById('todayBoss');
        const bossBtn = document.getElementById('todayBossBtn');
        if (d.boss) {
            bossEl.innerHTML = `${escapeHtml(d.boss.name)} (рівень ${d.boss.level}): ❤️ ${d.boss.health}/${d.boss.max_health}` +
                progressBar(d.boss.health, d.boss.max_health) +
                (d.boss.ready ? '' : `<div class="today-small">Наступний удар через ${hmText(d.boss.left)}</div>`);
            bossBtn.disabled = !d.boss.ready || !feedState.hasHryak;
            bossBtn.style.display = '';
        } else {
            bossEl.textContent = 'Зараз немає боса.';
            bossBtn.style.display = 'none';
        }

        const tBlock = document.getElementById('todayTitlesBlock');
        if (d.titles) {
            document.getElementById('todayTitles').innerHTML =
                `🏅 Герой дня: <b>${escapeHtml(d.titles.hero)}</b> ${escapeHtml(d.titles.hero_reason)}<br>` +
                `🤡 Лох дня: <b>${escapeHtml(d.titles.loser)}</b> ${escapeHtml(d.titles.loser_reason)}`;
            tBlock.style.display = '';
        } else {
            tBlock.style.display = 'none';
        }
    } catch (error) {
        console.error('Error loading today:', error);
    }
}


// ============================================
// ✨ Дрібниці інтерфейсу: числа, вібрація, сповіщення
// ============================================
function fmtNum(n) {
    return (Number(n) || 0).toLocaleString('uk-UA').replace(/\u00a0/g, ' ');
}

function haptic(kind) {
    const h = tg.HapticFeedback;
    if (!h) return;
    try {
        if (kind === 'selection') h.selectionChanged();
        else if (kind === 'success' || kind === 'error' || kind === 'warning') h.notificationOccurred(kind);
        else h.impactOccurred(kind || 'light');
    } catch (e) { /* немає вібрації */ }
}

// Коротке сповіщення внизу екрана замість вікна, яке треба закривати
function toast(message, kind = 'info') {
    const box = document.getElementById('toasts');
    if (!box) { tg.showAlert(message); return; }
    const el = document.createElement('div');
    el.className = `toast toast-${kind}`;
    el.textContent = message;
    box.appendChild(el);
    haptic(kind === 'error' ? 'error' : kind === 'success' ? 'success' : 'light');
    requestAnimationFrame(() => el.classList.add('show'));
    setTimeout(() => {
        el.classList.remove('show');
        setTimeout(() => el.remove(), 300);
    }, kind === 'error' ? 4000 : 2600);
}

function renderUserBadge(icon) {
    const el = document.getElementById('userBadge');
    if (!el) return;
    el.textContent = icon || '';
    el.style.display = icon ? 'inline-block' : 'none';
}

// ============================================
// ⭐ Донат за зірки Telegram
// ============================================
let starsData = null;
let starsCat = 'coins';
let starsBusy = false;

function setupStars() {
    const tipBtn = document.getElementById('tipBtn');
    if (tipBtn) tipBtn.addEventListener('click', () => {
        const n = parseInt(document.getElementById('tipAmount').value, 10);
        const min = starsData?.tip_min || 1, max = starsData?.tip_max || 10000;
        if (!n || n < min || n > max) {
            toast(`Сума: ${min}–${max} ⭐`, 'error');
            return;
        }
        buyStars('tip', n);
    });
}

async function loadStars() {
    try {
        const chatId = userData.chat_id || -1;
        const response = await apiFetch(`${API_BASE}/stars?chat_id=${chatId}`);
        const data = await response.json();
        if (!data.success) {
            document.getElementById('starsItems').innerHTML = `<div class="empty-state">${escapeHtml(data.message || 'Магазин зараз не відкрився')}</div>`;
            return;
        }
        starsData = data.data;
        renderStars();
    } catch (error) {
        console.error('Error loading stars shop:', error);
        document.getElementById('starsItems').innerHTML = '<div class="empty-state">Магазин зараз не відкрився. Спробуй ще раз.</div>';
    }
}

function selectStarsCat(cat) {
    starsCat = cat;
    if (starsData) renderStars();
}

function renderStars() {
    const d = starsData;
    document.getElementById('starsTotal').textContent = fmtNum(d.total_stars);

    const badges = document.getElementById('starsBadges');
    badges.innerHTML = d.badges.map(b => `
        <button class="badge-pill ${b.owned ? 'owned' : 'locked'} ${b.shown ? 'shown' : ''}" data-badge="${escapeHtml(b.id)}" ${b.owned ? '' : 'disabled'}>
            <span class="badge-icon">${escapeHtml(b.icon)}</span>
            <span class="badge-name">${escapeHtml(b.name)}</span>
            ${b.shown ? '<span class="badge-state">✓</span>' : (b.owned ? '' : '<span class="badge-state">🔒</span>')}
        </button>`).join('');
    badges.querySelectorAll('.badge-pill.owned').forEach(el => el.addEventListener('click', () => {
        const id = el.dataset.badge;
        const isShown = el.classList.contains('shown');
        setBadge(isShown ? '' : id);
    }));

    const cats = document.getElementById('starsCats');
    cats.innerHTML = d.categories.map(c => `<button class="chip ${c.id === starsCat ? 'active' : ''}" data-cat="${c.id}">${escapeHtml(c.title)}</button>`).join('');
    cats.querySelectorAll('.chip').forEach(el => el.addEventListener('click', () => { haptic('selection'); selectStarsCat(el.dataset.cat); }));

    const cat = d.categories.find(c => c.id === starsCat) || d.categories[0];
    const grid = document.getElementById('starsItems');
    grid.innerHTML = cat.items.map(item => `
        <div class="star-card ${item.owned ? 'owned' : ''}">
            <div class="star-card-title">${escapeHtml(item.title)}</div>
            <div class="star-card-desc">${escapeHtml(item.desc)}</div>
            ${effectsHtml(item.effects)}
            ${item.owned
                ? '<button class="btn" disabled>✅ Уже є</button>'
                : `<button class="btn btn-stars" data-buy="${escapeHtml(item.id)}">⭐ ${fmtNum(item.stars)}</button>`}
        </div>`).join('');
    grid.querySelectorAll('[data-buy]').forEach(el => el.addEventListener('click', () => buyStars(el.dataset.buy)));
    document.getElementById('starsTip').style.display = starsCat === 'tips' ? 'block' : 'none';

    const hist = document.getElementById('starsHistory');
    hist.innerHTML = d.history.length ? d.history.map(o => `
        <div class="stars-history-item">
            <span>№${o.id} · ${escapeHtml(o.title)}</span>
            <span class="${o.status === 'refunded' ? 'refunded' : ''}">${o.stars} ⭐${o.status === 'refunded' ? ' ↩️' : ''}</span>
        </div>`).join('') : '<div class="empty-state">Покупок ще немає</div>';
}

async function buyStars(productId, stars) {
    if (starsBusy) return;
    if (!tg.openInvoice) {
        toast('Онови Telegram, щоб платити зірками', 'error');
        return;
    }
    starsBusy = true;
    haptic('medium');
    try {
        const response = await apiFetch(`${API_BASE}/stars/invoice`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ product_id: productId, chat_id: userData.chat_id || -1, stars })
        });
        const data = await response.json();
        if (!data.success) {
            toast(data.message || 'Не вдалося створити рахунок', 'error');
            starsBusy = false;
            return;
        }
        tg.openInvoice(data.link, (status) => {
            starsBusy = false;
            if (status === 'paid') {
                toast('🎉 Дякуємо! Товар уже йде до тебе', 'success');
                // Товар видається, коли Telegram повідомить бота про оплату: оновлюємо кілька разів
                [1500, 4000, 8000].forEach(ms => setTimeout(() => { loadStars(); loadUserData(); }, ms));
            } else if (status === 'failed') {
                toast('Оплата не пройшла', 'error');
            }
        });
    } catch (error) {
        console.error('Error creating invoice:', error);
        toast('Не вдалося створити рахунок', 'error');
        starsBusy = false;
    }
}

async function setBadge(badgeId) {
    try {
        const response = await apiFetch(`${API_BASE}/stars/badge`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ badge_id: badgeId || null })
        });
        const data = await response.json();
        if (data.success) {
            toast(badgeId ? 'Значок показується біля імені' : 'Значок сховано', 'success');
            loadStars();
            loadUserData();
        } else {
            toast(data.message || 'Не вдалося змінити значок', 'error');
        }
    } catch (error) {
        toast('Не вдалося змінити значок', 'error');
    }
}
