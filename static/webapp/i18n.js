// Локалізація Web App: перекладає українські тексти сторінки мовою користувача (en/ru).
// Словник (locales/webapp.json) приходить з /api/webapp/i18n і лишається в телефоні, тож удруге сторінка
// відкривається одразу своєю мовою. Елементи з класом nt (імена, тексти, які переклав сервер) не чіпаємо.
(function () {
    const tg = window.Telegram && window.Telegram.WebApp;
    const WORD = /[\p{L}\p{N}_]/u;
    const STORE = 'webapp_i18n';
    let table = null;
    let byFirst = {};   // перша літера → ключі від найдовшого
    let lang = 'uk';
    let observing = false;

    function setTable(newLang, newTable) {
        lang = newLang;
        table = newTable && Object.keys(newTable).length ? newTable : null;
        byFirst = {};
        if (!table) return;
        Object.keys(table).sort((a, b) => b.length - a.length).forEach(k => (byFirst[k[0]] = byFirst[k[0]] || []).push(k));
    }

    function isWordChar(ch) {
        return !!ch && WORD.test(ch);
    }

    function translate(text) {
        if (!table || typeof text !== 'string' || !/[А-Яа-яЇїІіЄєҐґ]/.test(text)) return text;
        const whole = text.trim();
        if (table[whole] !== undefined) return text.replace(whole, () => table[whole]);
        let out = '';
        let i = 0;
        outer: while (i < text.length) {
            for (const k of byFirst[text[i]] || []) {
                if (!text.startsWith(k, i)) continue;
                const okStart = !isWordChar(k[0]) || !isWordChar(text[i - 1]);
                const okEnd = !isWordChar(k[k.length - 1]) || !isWordChar(text[i + k.length]);
                if (okStart && okEnd) {
                    out += table[k];
                    i += k.length;
                    continue outer;
                }
            }
            out += text[i];
            i += 1;
        }
        return out;
    }

    function walk(node) {
        if (node.nodeType === Node.TEXT_NODE) {
            const t = translate(node.nodeValue);
            if (t !== node.nodeValue) node.nodeValue = t;
            return;
        }
        if (node.nodeType !== Node.ELEMENT_NODE || node.tagName === 'SCRIPT' || node.tagName === 'STYLE') return;
        ['placeholder', 'title', 'aria-label'].forEach((attr) => {
            const v = node.getAttribute(attr);
            if (v) {
                const t = translate(v);
                if (t !== v) node.setAttribute(attr, t);
            }
        });
        if (node.classList.contains('nt')) return;
        node.childNodes.forEach(walk);
    }

    function translateNode(node) {
        const el = node.nodeType === Node.ELEMENT_NODE ? node.parentElement : node.parentNode;
        if (el && el.closest && el.closest('.nt')) return;
        walk(node);
    }

    function apply() {
        if (!table) return;
        document.documentElement.lang = lang;
        translateNode(document.body);
        if (observing) return;
        observing = true;
        new MutationObserver((mutations) => mutations.forEach((m) => {
            if (m.type === 'characterData') translateNode(m.target);
            else m.addedNodes.forEach(translateNode);
        })).observe(document.body, { childList: true, subtree: true, characterData: true });
    }

    function reveal() {
        document.documentElement.style.visibility = '';
    }

    function cached() {
        try {
            return JSON.parse(localStorage.getItem(STORE) || 'null');
        } catch (e) {
            return null;
        }
    }

    async function load() {
        const initData = (tg && tg.initData) || '';
        const headers = initData ? { 'X-Telegram-Init-Data': encodeURIComponent(initData) } : {};
        try {
            const resp = await fetch('/api/webapp/i18n?hint=' + encodeURIComponent(hint), { headers });
            const data = await resp.json();
            const old = cached();
            try {
                localStorage.setItem(STORE, JSON.stringify({ lang: data.lang, table: data.table }));
            } catch (e) { /* сховище вимкнене */ }
            if (old && table && old.lang !== data.lang) {
                location.reload();   // мову змінили в боті: сторінка вже перекладена старою
                return;
            }
            setTable(data.lang || 'uk', data.table);
            apply();
        } catch (e) {
            console.log('i18n load failed', e);
        }
        reveal();
    }

    const hint = (tg && tg.initDataUnsafe && tg.initDataUnsafe.user && tg.initDataUnsafe.user.language_code) || '';
    window.webappI18n = { translate, lang: () => lang };

    const saved = cached();
    if (saved && saved.lang) {
        setTable(saved.lang, saved.table);
        apply();
    } else if (/^(en|ru)/.test(hint)) {
        // Перше відкриття не українською: чекаємо словник, але не довше 1.2 с
        document.documentElement.style.visibility = 'hidden';
        setTimeout(reveal, 1200);
    }
    load();
})();
