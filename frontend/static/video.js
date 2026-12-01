/* Native Zapis video workflow. Text and titles are always inserted as text. */
(function () {
    const $ = selector => document.querySelector(selector);
    const state = { campaign: null, engines: {}, settings: {}, busy: false, available: false, timer: null };
    const key = 'zapis-video-draft-v1';
    let builtInDefaults = false;
    let protectedValues = new Set();
    try { protectedValues = new Set(JSON.parse(localStorage.getItem(key + '-edited-values') || '[]')); } catch {}
    function localizeDefaults() {
        if (builtInDefaults && state.campaign) state.campaign = window.videoDefaults.campaign(state.campaign, window.i18n.locale, protectedValues);
    }
    const labels = { screenshot: window.i18n.t("Реальный экран"), flow: window.i18n.t("Анимированная схема"), title: window.i18n.t("Заголовок"), steps: window.i18n.t("Шаги"), compare: window.i18n.t("Сравнение"), cta: window.i18n.t("Предложение") };
    const node = (tag, text, className) => {
        const el = document.createElement(tag);
        if (text !== undefined)
            el.textContent = text;
        if (className)
            el.className = className;
        return el;
    };
    const uiNode = (tag, render, className) => {
        const el = node(tag, undefined, className);
        const caption = tag === 'label' ? node('span') : el;
        if (caption !== el) el.append(caption);
        window.i18n.bindText(caption, () => window.i18n.t(render()));
        return el;
    };
    async function api(url, options = {}) {
        const controller = url === 'preview' ? new AbortController() : null;
        const timer = controller ? setTimeout(() => controller.abort(), 300000) : null;
        try {
            const response = await fetch('/api/video/' + url, controller ? {...options, signal: controller.signal} : options);
            const data = await response.json();
            if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail));
            return data;
        } catch (error) {
            if (error.name === 'AbortError') throw new Error(window.i18n.t('Створення проби перевищило 5 хвилин. Перевірте повідомлення сервера та повторіть спробу.'));
            throw error;
        } finally {
            if (timer !== null) clearTimeout(timer);
        }
    }
    const jsonPost = data => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
    function error(message = '') { window.i18n.bindText($('#video-error'), () => window.i18n.tKnownMessage(message)); $('#video-error').hidden = !message; }
    function persist() {
        if (!state.campaign)
            return;
        $('#video-json').value = JSON.stringify(state.campaign, null, 2);
        try {
            localStorage.setItem(key, JSON.stringify(state.campaign));
            localStorage.setItem(key + '-defaults-mode', JSON.stringify(builtInDefaults));
            localStorage.setItem(key + '-edited-values', JSON.stringify([...protectedValues]));
        }
        catch { }
    }
    function field(label, value, change, multiline = false) {
        const wrapper = node('label', undefined, 'field');
        wrapper.append(uiNode('span', () => label));
        const input = node(multiline ? 'textarea' : 'input');
        input.value = value || '';
        if (multiline)
            input.rows = 2;
        input.addEventListener('input', () => { protectedValues.add(input.value); change(input.value); persist(); });
        wrapper.append(input);
        return wrapper;
    }
    function drawCampaign() {
        $('#video-product').value = state.campaign.product || '';
        const list = $('#video-scenes');
        list.replaceChildren();
        state.campaign.scenes.forEach((scene, index) => {
            const card = node('article', undefined, 'video-scene');
            const header = node('header');
            header.append(uiNode('span', () => `${String(index + 1).padStart(2, '0')} · ${window.i18n.t(labels[scene.type] || scene.type)}`), uiNode('span', () => window.i18n.t("{0} с минимум", scene.seconds)));
            card.append(header);
            card.append(field(window.i18n.t("Текст в кадре"), scene.title, value => { scene.title = value; }, true));
            card.append(field(window.i18n.t("Пояснение"), scene.body, value => { scene.body = value; }, true));
            card.append(field(window.i18n.t("Текст диктора"), scene.narration, value => { scene.narration = value; }, true));
            const controls = node('div', undefined, 'video-row');
            for (const [label, accept, type] of [[window.i18n.t("Скриншот"), 'image/png,image/jpeg,image/webp', 'image'], [window.i18n.t("Готовая озвучка"), '.wav', 'audio']]) {
                const button = uiNode('label', () => label, 'btn btn--ghost');
                const input = node('input');
                input.type = 'file';
                input.accept = accept;
                input.hidden = true;
                input.addEventListener('change', async () => {
                    if (!input.files.length)
                        return;
                    const data = new FormData();
                    data.append('file', input.files[0]);
                    button.setAttribute('aria-busy', 'true');
                    try {
                        const uploaded = await api('assets', { method: 'POST', body: data });
                        scene[type] = uploaded.asset;
                        if (type === 'image') {
                            scene.type = 'screenshot';
                            scene.imageCaption = scene.imageCaption || window.videoDefaults.text('Скриншот проекта', window.i18n.locale);
                        }
                        persist();
                        drawCampaign();
                        error();
                    }
                    catch (e) {
                        error(e.message);
                    }
                    finally {
                        button.removeAttribute('aria-busy');
                    }
                });
                button.append(input);
                controls.append(button);
            }
            if (scene.audio) {
                const clear = uiNode('button', () => window.i18n.t("Использовать синтез"), 'btn btn--ghost');
                clear.addEventListener('click', () => { delete scene.audio; persist(); drawCampaign(); });
                controls.append(clear);
            }
            card.append(controls);
            if (scene.image) {
                const image = node('img');
                image.src = '/api/video/asset?path=' + encodeURIComponent(scene.image);
                image.alt = scene.imageCaption || 'Скриншот сцены';
                image.className = 'video-source-image';
                card.append(image);
                card.append(node('p', scene.image, 'video-image-name'));
            }
            if (scene.audio)
                card.append(uiNode('p', () => window.i18n.t("Озвучка из файла: ") + scene.audio, 'video-image-name'));
            list.append(card);
        });
        persist();
    }
    function voice() { return { engine: $('#video-engine').value, speaker: $('#video-speaker').value, normalize: $('#video-normalize').checked, accent: $('#video-accent').checked, length_scale: Number($('#video-speed').value), stress: ($('#video-uk-stress').checked ? 'dictionary' : 'model'), speed: Number($('#video-uk-speed').value) }; }
    function saveVoice() {
        try {
            localStorage.setItem('zapis-video-voice-v1', JSON.stringify(voice()));
        }
        catch { }
    }
    function showSample(result, play = false) {
        const sample = node('div', undefined, 'video-sample');
        sample.append(uiNode('p', () => window.i18n.t("{0} · {1} · {2} с", result.engine, result.speaker, result.seconds)));
        const audio = node('audio');
        audio.controls = true;
        audio.preload = 'none';
        audio.src = result.audio;
        sample.append(audio);
        const use = uiNode('button', () => window.i18n.t("Выбрать этот голос"), 'btn btn--ghost');
        use.addEventListener('click', () => { $('#video-engine').value = result.engine; applyEngine(result.speaker); saveVoice(); });
        sample.append(use);
        const remove = uiNode('button', () => window.i18n.t("Удалить пробу"), 'btn btn--ghost');
        remove.addEventListener('click', async () => {
            remove.disabled = true;
            audio.pause();
            audio.removeAttribute('src');
            audio.load();
            try {
                await api(`previews/${encodeURIComponent(result.id)}`, { method: 'DELETE' });
                sample.remove();
            }
            catch (e) {
                audio.src = result.audio;
                audio.load();
                remove.disabled = false;
                error(e.message);
            }
        });
        sample.append(remove);
        $('#video-voice-samples').prepend(sample);
        if (play)
            audio.play().catch(() => { });
    }
    function applyEngine(preferred) {
        const engine = $('#video-engine').value;
        const speakers = window.i18n.filterVoices(engine, state.engines[engine]?.speakers || []);
        const select = $('#video-speaker');
        select.replaceChildren(...speakers.map(s => {
            const label = s === 'uk-UA-OstapNeural' ? window.i18n.t('Остап — украинский') : s === 'uk-UA-PolinaNeural' ? window.i18n.t('Полина — украинский') : s === 'Ostap' ? 'Остап (Speechma)' : s === 'Polina' ? 'Поліна (Speechma)' : s;
            const o = node('option', label);
            o.value = s;
            return o;
        }));
        const configured = state.settings[engine] || {};
        let candidate = preferred || configured.speaker || configured.voice;
        if (engine === 'edge' && window.i18n.locale === 'uk' && !String(candidate || '').startsWith('uk-UA-'))
            candidate = 'uk-UA-PolinaNeural';
        if (speakers.includes(candidate))
            select.value = candidate;
        $('#video-uk-speed-field').hidden = engine !== 'ukrainian_tts';
        $('#video-uk-speed').value = configured.speed || 1;
        $('#video-uk-speed').nextElementSibling.value = $('#video-uk-speed').value;
        $('#video-uk-stress-field').hidden = engine !== 'ukrainian_tts';
        $('#video-uk-dictionary-field').hidden = engine !== 'ukrainian_tts';
        $('#video-uk-stress').checked = (configured.stress || 'dictionary') === 'dictionary';
        $('#video-normalize').disabled = engine === 'ukrainian_tts';
        $('#video-speed-field').hidden = engine !== 'piper';
        $('#video-accent').disabled = engine !== 'silero';
        $('#video-accent').closest('label').hidden = engine !== 'silero';
        window.i18n.bindText($('#video-voice-hint'), () => ({ ukrainian_tts: window.i18n.t("Українська озвучка. Спочатку запустіть PREPARE-UKRAINIAN-TTS.cmd."), silero: window.i18n.t("При первом использовании загрузится модель Silero."), piper: window.i18n.t("Голос загрузится один раз, затем работает без интернета. Значение больше 1 замедляет речь."), edge: window.i18n.t("Нужен интернет. Доступность зависит от сервиса Edge."), yandex: window.i18n.t("Используются ключ и настройки SpeechKit из раздела «Озвучка». Запросы оплачиваются по тарифу провайдера."), sber: window.i18n.t("Используются ключи SaluteSpeech из раздела «Озвучка». Запросы оплачиваются по тарифу провайдера."), speechma: window.i18n.t("Speechma — платный API. Добавьте ключ в разделе «Озвучка».") })[engine]);
    }
    function applyLocaleEngineVisibility() {
        const select = $('#video-engine');
        if (!select)
            return;
        window.i18n.filterEngines(select);
    }
    function busy(value) {
        state.busy = value;
        $('#video-storyboard').disabled = value || !state.available;
        $('#video-render').disabled = value || !state.available;
        $('#video-preview').disabled = value;
    }
    function showResult(job) {
        const container = $('#video-outputs');
        container.replaceChildren();
        for (const output of job.outputs || []) {
            const card = node('article', undefined, 'video-output');
            card.append(uiNode('h3', () => window.i18n.t("{0} · {1} с", output.format === 'portrait' ? window.i18n.t("Вертикальный") : window.i18n.t("Горизонтальный"), output.seconds.toFixed(1))));
            if (output.video) {
                const video = node('video');
                video.controls = true;
                video.preload = 'metadata';
                video.src = output.video;
                video.poster = output.poster;
                const track = node('track');
                track.kind = 'subtitles';
                track.src = output.subtitles;
                track.srclang = 'ru';
                track.label = window.i18n.t("Русский");
                video.append(track);
                card.append(video);
            }
            else {
                const image = node('img');
                image.src = output.poster;
                image.alt = window.i18n.t("Первый кадр раскадровки");
                card.append(image);
            }
            const links = node('div', undefined, 'video-row');
            for (const [label, url] of [[window.i18n.t("Все сцены"), output.review], [window.i18n.t("Скачать MP4"), output.video], [window.i18n.t("Сценарий"), output.scenario], [window.i18n.t("Субтитры"), output.subtitles]]) {
                if (!url)
                    continue;
                const a = uiNode('a', () => label);
                a.href = url;
                a.target = '_blank';
                a.rel = 'noopener';
                links.append(a);
            }
            card.append(links);
            container.append(card);
        }
        $('#video-result').hidden = !(job.outputs || []).length;
    }
    async function history() {
        const data = await api('jobs');
        const list = $('#video-history');
        list.replaceChildren();
        if (!data.jobs.length)
            list.append(uiNode('p', () => window.i18n.t("Сборок пока нет. Начните с раскадровки."), 'hint'));
        for (const job of data.jobs) {
            const row = node('article', undefined, 'video-history-item');
            const first = job.outputs?.[0];
            if (first) {
                const image = node('img');
                image.src = first.poster;
                image.alt = '';
                row.append(image);
            }
            const text = node('div');
            text.append(node('p', job.product), uiNode('small', () => `${new Date(job.created_at).toLocaleString(window.i18n.dateLocale)} · ${job.command === 'render' ? window.i18n.t("Ролик") : window.i18n.t("Раскадровка")} · ${job.status === 'done' ? window.i18n.t("Готово") : job.status === 'error' ? window.i18n.t("Ошибка") : job.status === 'interrupted' ? window.i18n.t("Прервано") : window.i18n.t("Сборка")}`));
            row.append(text);
            const open = uiNode('button', () => window.i18n.t("Открыть"), 'btn btn--ghost');
            open.addEventListener('click', () => {
                showResult(job);
                error(job.status === 'error' ? job.message : '');
                window.i18n.bindText($('#video-progress'), () => window.i18n.tKnownMessage(job.message));
                if (job.status === 'done')
                    $('#video-result').scrollIntoView({ behavior: 'smooth', block: 'start' });
            });
            row.append(open);
            list.append(row);
        }
        return data.jobs;
    }
    async function poll(identifier) {
        try {
            const job = await api('jobs/' + identifier);
            $('#video-progress').textContent = job.message;
            if (['done', 'error', 'interrupted'].includes(job.status)) {
                busy(false);
                if (job.status !== 'done')
                    error(job.message);
                else
                    showResult(job);
                await history();
                return;
            }
            state.timer = setTimeout(() => poll(identifier), 1800);
        }
        catch (e) {
            busy(false);
            error(e.message);
        }
    }
    async function start(command) {
        if (state.busy)
            return;
        error();
        busy(true);
        window.i18n.bindText($('#video-progress'), () => window.i18n.t("Проверяем сценарий и файлы…"));
        try {
            const job = await api('jobs', jsonPost({ campaign: state.campaign, command, preset: $('#video-preset').value, format: $('#video-format').value, voice: voice() }));
            saveVoice();
            await poll(job.id);
        }
        catch (e) {
            busy(false);
            error(e.message);
            $('#video-progress').textContent = '';
        }
    }
    document.addEventListener('DOMContentLoaded', async () => {
        const previewText = $('#video-preview-text');
        let previewEdited = false;
        previewText.value = window.videoDefaults.text(previewText.value, window.i18n.locale);
        previewText.addEventListener('input', () => { previewEdited = true; });
        window.addEventListener('languagechange', () => {
            if (!previewEdited) previewText.value = window.videoDefaults.text(previewText.value, window.i18n.locale);
            if (builtInDefaults && state.campaign) { localizeDefaults(); drawCampaign(); }
        });
        $('#video-product').addEventListener('input', () => {
            if (state.campaign) {
                state.campaign.product = $('#video-product').value;
                protectedValues.add(state.campaign.product);
                persist();
            }
        });
        $('#video-load-example').addEventListener('click', async () => {
            try {
                if (state.campaign)
                    localStorage.setItem(key + '-previous', JSON.stringify(state.campaign));
                state.campaign = await api('examples/' + $('#video-example').value);
                builtInDefaults = true; protectedValues.clear(); localizeDefaults();
                drawCampaign();
                error();
            }
            catch (e) {
                error(e.message);
            }
        });
        $('#video-apply-json').addEventListener('click', () => {
            try {
                const campaign = JSON.parse($('#video-json').value);
                if (!Array.isArray(campaign.scenes))
                    throw new Error(window.i18n.t("В сценарии нужен массив scenes."));
                state.campaign = campaign;
                builtInDefaults = false;
                drawCampaign();
                error();
            }
            catch (e) {
                error(e.message);
            }
        });
        $('#video-import-json').addEventListener('change', async (event) => {
            try {
                const file = event.target.files[0];
                if (!file)
                    return;
                const data = JSON.parse(await file.text());
                if (!Array.isArray(data.scenes))
                    throw new Error(window.i18n.t("В сценарии нужен массив scenes."));
                state.campaign = data;
                builtInDefaults = false;
                drawCampaign();
                error();
            }
            catch (e) {
                error(e.message);
            }
        });
        $('#video-download-json').addEventListener('click', () => {
            if (!state.campaign)
                return;
            const url = URL.createObjectURL(new Blob([JSON.stringify(state.campaign, null, 2)], { type: 'application/json' }));
            const a = node('a');
            a.href = url;
            a.download = (state.campaign.id || 'campaign') + '.json';
            a.click();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
        });
        $('#video-engine').addEventListener('change', () => { applyEngine(); saveVoice(); });
        window.addEventListener('languagechange', () => {
            const previous = $('#video-engine').value;
            applyLocaleEngineVisibility();
            applyEngine();
            saveVoice();
        });
        $('#video-speaker').addEventListener('change', saveVoice);
        $('#video-uk-stress').addEventListener('change', () => {
            state.settings.ukrainian_tts = {...state.settings.ukrainian_tts, stress: $('#video-uk-stress').checked ? 'dictionary' : 'model'};
            saveVoice();
        });
        $('#video-speed').addEventListener('input', () => { $('#video-speed-label').textContent = Number($('#video-speed').value).toFixed(2); saveVoice(); });
        $('#video-preview').addEventListener('click', async () => {
            error();
            const button = $('#video-preview');
            button.disabled = true;
            window.i18n.bindText(button, () => window.i18n.t("Создаём пробу…"));
            try {
                const result = await api('preview', jsonPost({ text: $('#video-preview-text').value, voice: voice() }));
                saveVoice();
                showSample(result, true);
            }
            catch (e) {
                error(e.message);
            }
            finally {
                button.disabled = false;
                window.i18n.bindText(button, () => window.i18n.t("Прослушать пробу"));
            }
        });
        $('#video-storyboard').addEventListener('click', () => start('storyboard'));
        $('#video-render').addEventListener('click', () => start('render'));
        if (location.hash === '#video')
            $('.mode-btn[data-mode="video"]').click();
        try {
            const [status, voices] = await Promise.all([api('status'), fetch('/api/tts/voices').then(r => r.json())]);
            state.available = status.available;
            state.engines = voices.engines || {};
            state.settings = voices.tts || {};
            window.i18n.bindText($('#video-health'), () => status.available ? window.i18n.t("Инструменты готовы") : status.help);
            let preferred;
            try {
                preferred = JSON.parse(localStorage.getItem('zapis-video-voice-v1'));
            }
            catch { }
            $('#video-engine').value = preferred?.engine || voices.engine || 'piper';
            const preferredEngine = $('#video-engine').value;
            applyLocaleEngineVisibility();
            applyEngine(preferredEngine === $('#video-engine').value ? preferred?.speaker : undefined);
            if (preferred) {
                $('#video-uk-speed').value = preferred.speed || 1;
                $('#video-uk-speed').nextElementSibling.value = $('#video-uk-speed').value;
                $('#video-uk-stress').checked = (preferred.stress || 'dictionary') === 'dictionary';
                $('#video-normalize').checked = preferred.normalize;
                $('#video-accent').checked = preferred.accent;
                $('#video-speed').value = preferred.length_scale;
                $('#video-speed-label').textContent = Number(preferred.length_scale).toFixed(2);
            }
            try {
                const saved = JSON.parse(localStorage.getItem(key));
                if (Array.isArray(saved?.scenes)) {
                    state.campaign = saved;
                    const mode = localStorage.getItem(key + '-defaults-mode');
                    builtInDefaults = mode === null ? ['edo-recording', 'edo-unf3', 'motion-showcase'].includes(saved.id) : mode === 'true';
                }
            }
            catch { }
            if (!state.campaign) {
                state.campaign = await api('examples/edo-short');
                builtInDefaults = true;
            }
            localizeDefaults();
            drawCampaign();
            busy(false);
            const samples = await api('previews');
            samples.previews.slice().reverse().forEach(sample => showSample(sample));
            const jobs = await history();
            const running = jobs.find(j => ['running', 'queued'].includes(j.status));
            if (running) {
                busy(true);
                poll(running.id);
            }
            else if (jobs[0]?.status === 'done')
                showResult(jobs[0]);
        }
        catch (e) {
            error(e.message);
        }
    });
})();
