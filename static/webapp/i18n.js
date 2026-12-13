// Локалізація Web App: перекладає українські тексти сторінки мовою користувача (en/ru).
// Словник приходить з /api/webapp/i18n; переклад іде фрагментами, як і в боті.
(function () {
    const tg = window.Telegram && window.Telegram.WebApp;
    const WORD = /[\p{L}\p{N}_]/u;
    let table = null;
    let keys = [];
    let lang = 'uk';

    function isWordChar(ch) {
        return !!ch && WORD.test(ch);
    }

    function translate(text) {
        if (!table || typeof text !== 'string' || !text || !/[А-Яа-яЇїІіЄєҐґ]/.test(text)) {
            return text;
        }
        const whole = text.trim();
        if (table[whole] !== undefined) {
            return text.replace(whole, table[whole]);
        }
        let out = '';
        let i = 0;
        outer: while (i < text.length) {
            for (const k of keys) {
                if (text.startsWith(k, i)) {
                    const before = i > 0 ? text[i - 1] : '';
                    const after = text[i + k.length] || '';
                    const okStart = !isWordChar(k[0]) || !isWordChar(before);
                    const okEnd = !isWordChar(k[k.length - 1]) || !isWordChar(after);
                    if (okStart && okEnd) {
                        out += table[k];
                        i += k.length;
                        continue outer;
                    }
                }
            }
            out += text[i];
            i += 1;
        }
        return out;
    }

    function translateNode(node) {
        if (!table) return;
        if (node.nodeType === Node.TEXT_NODE) {
            const t = translate(node.nodeValue);
            if (t !== node.nodeValue) node.nodeValue = t;
            return;
        }
        if (node.nodeType !== Node.ELEMENT_NODE) return;
        if (node.tagName === 'SCRIPT' || node.tagName === 'STYLE') return;
        ['placeholder', 'title', 'aria-label'].forEach((attr) => {
            const v = node.getAttribute && node.getAttribute(attr);
            if (v) {
                const t = translate(v);
                if (t !== v) node.setAttribute(attr, t);
            }
        });
        node.childNodes.forEach(translateNode);
    }

    function wrapTelegram() {
        if (!tg) return;
        ['showAlert', 'showConfirm'].forEach((name) => {
            const orig = tg[name] && tg[name].bind(tg);
            if (!orig) return;
            tg[name] = (message, ...rest) => orig(translate(message), ...rest);
        });
        if (tg.MainButton && tg.MainButton.setText) {
            const origSet = tg.MainButton.setText.bind(tg.MainButton);
            tg.MainButton.setText = (text) => origSet(translate(text));
            if (tg.MainButton.text) origSet(translate(tg.MainButton.text));
        }
    }

    function reveal() {
        document.documentElement.style.visibility = '';
    }

    async function load() {
        const initData = (tg && tg.initData) || '';
        const hint = (tg && tg.initDataUnsafe && tg.initDataUnsafe.user && tg.initDataUnsafe.user.language_code) || '';
        try {
            const headers = {};
            if (initData) headers['X-Telegram-Init-Data'] = encodeURIComponent(initData);
            const resp = await fetch('/api/webapp/i18n?hint=' + encodeURIComponent(hint), { headers });
            const data = await resp.json();
            lang = data.lang || 'uk';
            if (lang !== 'uk' && data.table && Object.keys(data.table).length) {
                table = data.table;
                keys = Object.keys(table).sort((a, b) => b.length - a.length);
                document.documentElement.lang = lang;
                wrapTelegram();
                translateNode(document.body);
                new MutationObserver((mutations) => {
                    mutations.forEach((m) => {
                        if (m.type === 'characterData') {
                            translateNode(m.target);
                        } else {
                            m.addedNodes.forEach(translateNode);
                        }
                    });
                }).observe(document.body, { childList: true, subtree: true, characterData: true });
            }
        } catch (e) {
            console.log('i18n load failed', e);
        }
        reveal();
    }

    window.webappI18n = { translate: (t) => translate(t), lang: () => lang };

    // Ховаємо сторінку, поки не прийде словник (не довше 1.5 с), щоб не мигала українська
    document.documentElement.style.visibility = 'hidden';
    setTimeout(reveal, 1500);
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', load);
    } else {
        load();
    }
})();
