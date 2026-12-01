/* Explicit UI catalog and bindings. Never walks or rewrites user content. */
(function () {
    const catalog = window.ZAPIS_UI_CATALOG || {};
    let locale = 'uk';
    try { locale = localStorage.getItem('zapis-ui-language') === 'ru' ? 'ru' : 'uk'; } catch {}
    const bindings = new Map();
    const normalize = s => String(s).trim().replace(/\s+/g, ' ');
    function t(source, ...args) {
        const original = String(source ?? '');
        const pair = catalog[normalize(original)];
        const translated = pair ? pair[locale === 'uk' ? 1 : 0] : original.trim();
        const result = original.match(/^\s*/)[0] + translated + original.match(/\s*$/)[0];
        return result.replace(/\{(\d+)\}/g, (match, index) => index < args.length ? String(args[index]) : match);
    }
    // Only complete, known status messages are translated; captured filenames stay verbatim.
    function tKnownMessage(source) {
        const value = String(source ?? '');
        if (catalog[normalize(value)]) return t(value);
        const patterns = [
            [/^Подготовка текста: глава (\d+) из (\d+)$/, 'Подготовка текста: глава {0} из {1}'],
            [/^Синтез: глава (\d+) из (\d+)$/, 'Синтез: глава {0} из {1}'],
            [/^Глава (\d+) из (\d+) готова$/, 'Глава {0} из {1} готова'],
            [/^Сохранена глава (\d+): (.+)$/, 'Сохранена глава {0}: {1}'],
            [/^Готово: (\d+) файл\(ов\)$/, 'Готово: {0} файл(ов)'],
        ];
        for (const [pattern, key] of patterns) { const match = value.match(pattern); if (match) return t(key, ...match.slice(1)); }
        return value;
    }
    function bindText(element, render) {
        const update = () => { const value = String(render() ?? ''); if (element.textContent !== value) element.textContent = value; };
        bindings.set(element, update); update();
        return element.textContent;
    }
    function localize(root = document) {
        if (!root.querySelectorAll) return;
        const nodes = [...(root.matches?.('[data-i18n], [data-i18n-placeholder], [data-i18n-title], [data-i18n-aria-label], [data-i18n-alt]') ? [root] : []),
            ...root.querySelectorAll('[data-i18n], [data-i18n-placeholder], [data-i18n-title], [data-i18n-aria-label], [data-i18n-alt]')];
        for (const el of nodes) {
            if (el.hasAttribute('data-i18n')) { const value = t(el.getAttribute('data-i18n')); if (el.textContent !== value) el.textContent = value; }
            for (const attr of ['placeholder', 'title', 'aria-label', 'alt']) {
                const key = el.getAttribute('data-i18n-' + attr);
                if (key !== null) el.setAttribute(attr, t(key));
            }
        }
    }
    function setLocale(value) {
        if (!['ru', 'uk'].includes(value)) return;
        locale = value;
        try { localStorage.setItem('zapis-ui-language', locale); } catch {}
        document.documentElement.lang = locale;
        localize();
        for (const [element, update] of bindings) {
            if (element.isConnected) update(); else bindings.delete(element);
        }
        const select = document.getElementById('ui-language');
        if (select) select.value = locale;
        window.dispatchEvent(new CustomEvent('languagechange', {detail: {locale}}));
    }
    function filterEngines(select) {
        for (const option of select.options) {
            option.hidden = locale === 'uk' ? ['silero', 'yandex', 'sber'].includes(option.value) : ['ukrainian_tts', 'speechma'].includes(option.value);
        }
        if (!select.value || select.selectedOptions[0]?.hidden) select.value = 'edge';
    }
    function filterVoices(engine, voices) {
        if (engine === 'piper') return voices.filter(v => v.startsWith(locale === 'uk' ? 'uk_' : 'ru_'));
        if (engine === 'edge') return voices.filter(v => v.startsWith(locale === 'uk' ? 'uk-UA-' : 'ru-RU-'));
        return voices;
    }
    window.i18n = { t, tKnownMessage, localize, bindText, setLocale, filterEngines, filterVoices, get locale() { return locale; }, get dateLocale() { return locale === 'uk' ? 'uk-UA' : 'ru-RU'; } };
    document.documentElement.lang = locale;
    document.addEventListener('DOMContentLoaded', () => {
        localize();
        const select = document.getElementById('ui-language');
        if (select) { select.value = locale; select.addEventListener('change', () => setLocale(select.value)); }
        // Only newly added, explicitly marked UI fragments are localized.
        new MutationObserver(records => {
            for (const record of records) for (const node of record.addedNodes) if (node.nodeType === 1) localize(node);
        }).observe(document.body, {childList: true, subtree: true});
    });
})();
