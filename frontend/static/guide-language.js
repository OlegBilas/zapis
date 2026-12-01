/* Locale for linked help pages and generated review controls. */
(function () {
    let locale = 'uk';
    try { locale = localStorage.getItem('zapis-ui-language') === 'ru' ? 'ru' : 'uk'; } catch {}
    const help = location.pathname.startsWith('/video-guide/');
    const translated = /\.uk\.html$/.test(location.pathname);
    const supported = /\/(?:recording|article_preview)(?:\.uk)?\.html$/.test(location.pathname);
    function destination(language) {
        const url = new URL(location.href);
        url.pathname = url.pathname.replace(/(?:\.uk)?\.html$/, language === 'uk' ? '.uk.html' : '.html');
        return url.href;
    }
    if (help && supported && translated !== (locale === 'uk')) {
        location.replace(destination(locale));
        return;
    }
    document.documentElement.lang = locale;
    if (!help) {
        const labels = {
            'Готовый ролик': 'Готовий ролик', 'Раскадровка': 'Розкадрування',
            'С озвучкой': 'З озвученням', 'Без озвучки': 'Без озвучення',
            'Скачать MP4': 'Завантажити MP4', 'Сценарий JSON': 'Сценарій JSON',
            'Текст диктора': 'Текст диктора', 'Параметры и хеши': 'Параметри та хеші',
            'Все сборки': 'Усі збірки', 'Диктор:': 'Диктор:',
            'На чём основана сцена': 'На чому ґрунтується сцена',
            'Проверьте формулировки, читаемость и настоящие скриншоты до сборки MP4. Озвучка добавляется командой render.': 'Перевірте формулювання, читабельність і справжні знімки екрана перед збиранням MP4. Озвучення додається командою render.',
            'Субтитры синхронизированы по границам сцен. Сборка не публикуется автоматически.': 'Субтитри синхронізовані за межами сцен. Збірка не публікується автоматично.',
        };
        if (locale === 'uk') {
            // Translate only application controls, never scene titles or narration.
            for (const element of document.querySelectorAll('nav a, .metrics span, .eyebrow, main > .panel, main > .muted, article summary, article b')) {
                const value = element.textContent.trim();
                if (labels[value]) element.textContent = labels[value];
                else if (element.matches('.metrics span')) element.textContent = value.replace('кадров/с', 'кадрів/с');
                else if (element.matches('.eyebrow')) element.textContent = value.replace('Готовый ролик', 'Готовий ролик').replace('Раскадровка', 'Розкадрування');
            }
            for (const image of document.querySelectorAll('article img[alt]')) image.alt = image.alt.replace(/^Кадр /, 'Кадр ');
        }
    }
    const bar = document.createElement('nav');
    bar.setAttribute('aria-label', locale === 'uk' ? 'Навігація та мова' : 'Навигация и язык');
    bar.style.cssText = 'display:flex;gap:18px;flex-wrap:wrap;max-width:1064px;margin:16px auto;padding:0 24px;font:15px/1.5 Arial,sans-serif';
    const back = document.createElement('a');
    back.href = '/#video';
    back.textContent = locale === 'uk' ? '← До Zapis' : '← В Zapis';
    bar.append(back);
    for (const [language, label] of [['uk', 'Українська'], ['ru', 'Русский']]) {
        const link = document.createElement('a');
        link.textContent = label;
        link.href = help && supported ? destination(language) : location.href;
        if (locale === language) link.setAttribute('aria-current', 'true');
        link.addEventListener('click', () => {
            try { localStorage.setItem('zapis-ui-language', language); } catch {}
        });
        bar.append(link);
    }
    document.body.prepend(bar);
    if (help) {
        const prompt = document.getElementById('prompt');
        if (prompt) prompt.style.height = prompt.scrollHeight + 2 + 'px';
    }
})();
