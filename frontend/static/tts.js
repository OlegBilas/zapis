/**
 * Режим «Озвучка» (текст → аудиокнига): переключатель режимов, загрузка .txt,
 * запуск синтеза и приём SSE-прогресса с бэкенда /api/tts/synthesize.
 */
(function () {
    const $ = (sel) => document.querySelector(sel);
    const $$ = (sel) => Array.from(document.querySelectorAll(sel));
    const state = { file: null, busy: false, runs: [], isPptx: false, pptxSlides: null, pptxRequestId: 0, splitBeforePptx: null, preparedPptx: false };
    document.addEventListener('DOMContentLoaded', init);
    async function init() {
        setupModeSwitch();
        setupUpload();
        setupAccentPreview();
        $('#tts-uk-stress').addEventListener('change', () => {
            state.tts = state.tts || {};
            state.tts.ukrainian_tts = {...state.tts.ukrainian_tts, stress: $('#tts-uk-stress').checked ? 'dictionary' : 'model'};
        });
        $('#tts-accent-toolbar').append(window.stressEditor.createToolbar($('#tts-accent-result'), () => $('#tts-engine').value === 'silero' ? '+' : '\u0301'));
        await loadVoices();
        const engSel = $('#tts-engine');
        if (engSel)
            engSel.addEventListener('change', applyEngine);
        $('#tts-speaker').addEventListener('change', updateTextEditorControls);
        const speed = $('#tts-piper-speed');
        if (speed) {
            speed.addEventListener('input', () => {
                const v = $('#tts-speed-val');
                if (v)
                    v.textContent = parseFloat(speed.value).toFixed(2);
            });
        }
        const cs = $('#tts-cloud-save');
        if (cs)
            cs.addEventListener('click', saveCloudCreds);
        const ct = $('#tts-cloud-test');
        if (ct)
            ct.addEventListener('click', testCloud);
        $('#btn-synthesize').addEventListener('click', synthesize);
        const splitLabel = $('#tts-split').nextElementSibling;
        splitLabel.removeAttribute('data-i18n');
        window.i18n.bindText(splitLabel, () => window.i18n.t(state.isPptx || state.preparedPptx ? 'Файл на слайд' : 'Файл на главу'));
        $('#tts-split').addEventListener('change', updatePresentationOptions);
        loadRuns(); // история озвучек
    }
    function setupAccentPreview() {
        const status = source => window.i18n.bindText($('#tts-accent-status'), () => window.i18n.tKnownMessage(source));
        $('#tts-accent-load').addEventListener('click', async () => {
            try {
                const file = state.file;
                if (!file) throw Error(window.i18n.t('Сначала загрузите файл.'));
                if (state.isPptx && !state.pptxSlides) throw Error(window.i18n.t('Дождитесь чтения слайдов.'));
                const form = new FormData();
                form.append('file', file);
                form.append('options', JSON.stringify(pptxOptions()));
                const response = await fetch('/api/tts/text-preview', {method: 'POST', body: form});
                const result = await response.json();
                if (!response.ok || result.error) throw Error(result.error || response.statusText);
                const text = result.text || '';
                if (file !== state.file) return;
                if (text.length > 20000) throw Error(window.i18n.t('Для предварительного просмотра используйте не более 20000 символов.'));
                $('#tts-accent-source').value = text;
                $('#tts-accent-result').value = text;
                status('Текст завантажено в редактор. Відредагуйте його та натисніть «Використати для озвучення».');
            } catch (error) { status(error.message); }
        });
        $('#tts-accent-auto').addEventListener('click', async () => {
            if (!supportsUkrainianAccents()) return;
            const text = $('#tts-accent-result').value;
            const originalFile = state.file;
            const originalResult = $('#tts-accent-result').value;
            if (!text.trim()) { status('Введите исходный текст.'); return; }
            if (text.length > 20000) { status('Для предварительного просмотра используйте не более 20000 символов.'); return; }
            const button = $('#tts-accent-auto'); button.disabled = true;
            status('Подготовка ударений… Первый запуск может занять несколько минут.');
            const controller = new AbortController();
            const timer = setTimeout(() => controller.abort(), 190000);
            try {
                const response = await fetch('/api/tts/ukrainian/accent', {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({text, stress: ($('#tts-uk-stress').checked ? 'dictionary' : 'model')}), signal: controller.signal,
                });
                const data = await response.json();
                if (!response.ok || data.error) throw Error(data.error || response.statusText);
                // Do not overwrite newer typing while the model is working.
                if (!supportsUkrainianAccents() || state.file !== originalFile || $('#tts-accent-result').value !== originalResult) { status('Текст изменился. Повторите расстановку ударений.'); return; }
                $('#tts-accent-result').value = data.text;
                status('Проверьте ударения и нажмите «Использовать для озвучивания».');
            } catch (error) {
                status(error.name === 'AbortError' ? 'Підготовка наголосів перевищила 180 секунд. Перевірте наявність моделей наголошення та повторіть спробу.' : error.message);
            } finally { clearTimeout(timer); button.disabled = false; }
        });
        $('#tts-accent-use').addEventListener('click', () => {
            if (state.busy) { status('Дождитесь завершения озвучивания.'); return; }
            const text = $('#tts-accent-result').value;
            if (!text.trim()) { status('Введите текст.'); return; }
            const title = $('#tts-title').value.trim() || 'edited-text';
            state.file = new File([text], title + '.txt', {type: 'text/plain;charset=utf-8'});
            state.preparedPptx = state.isPptx || state.preparedPptx;
            state.isPptx = false; state.pptxSlides = null; state.pptxRequestId++;
            $('#tts-split').disabled = false;
            $('#tts-pptx-preview').hidden = true;
            $('#tts-pptx-single-file-hint').hidden = !state.preparedPptx;
            $('#tts-split').closest('label').hidden = false;
            $('#tts-file-input').value = '';
            $('#tts-upload-meta').hidden = false;
            const preparedName = state.file.name;
            window.i18n.bindText($('#tts-upload-meta'), () => preparedName);
            $('#btn-synthesize').disabled = false;
            updatePresentationOptions();
            status('Используется отредактированный TXT. Исходный файл на диске сохранён.');
        });
    }
    function setupModeSwitch() {
        $$('.mode-btn').forEach((btn) => {
            btn.addEventListener('click', () => {
                const mode = btn.dataset.mode;
                document.body.dataset.mode = mode;
                $$('.mode-btn').forEach((b) => b.classList.toggle('mode-btn--active', b === btn));
                $$('main[id^="view-"]').forEach(view => { view.hidden = view.id !== `view-${mode}`; });
            });
        });
    }
    async function loadVoices() {
        try {
            const res = await fetch('/api/tts/voices');
            const data = await res.json();
            state.engines = data.engines || {
                silero: { speakers: data.speakers || ['baya'], fixed_rate: false },
            };
            const tts = data.tts || {};
            state.tts = tts;
            const eng = $('#tts-engine');
            if (eng)
                eng.value = data.engine || tts.engine || 'silero';
            applyLocaleEngineVisibility();
            const ex = tts.export || {};
            if (ex.format)
                $('#tts-format').value = ex.format;
            if ((tts.silero || {}).sample_rate) {
                $('#tts-sample-rate').value = String(tts.silero.sample_rate);
            }
            $('#tts-split').checked = ex.split_chapters !== false;
            $('#tts-accent').checked = !tts.accent || tts.accent.enabled !== false;
            $('#tts-use-llm').checked = !!(tts.normalize && tts.normalize.use_llm);
            $('#tts-pause-each').checked = !!tts.pause_each_sentence;
            const ls = (tts.piper && tts.piper.length_scale) || 1.0;
            $('#tts-piper-speed').value = String(ls);
            const sv = $('#tts-speed-val');
            if (sv)
                sv.textContent = parseFloat(ls).toFixed(2);
            // Предзаполнение облачных ключей (если ранее сохранены в settings).
            const yx = tts.yandex || {}, sb = tts.sber || {}, sm = tts.speechma || {};
            const yk = $('#tts-yandex-key');
            if (yk)
                yk.value = yx.api_key || '';
            const yf = $('#tts-yandex-folder');
            if (yf)
                yf.value = yx.folder_id || '';
            const si = $('#tts-sber-id');
            if (si)
                si.value = sb.client_id || '';
            const ss = $('#tts-sber-secret');
            if (ss)
                ss.value = sb.client_secret || '';
            const sk = $('#tts-speechma-key');
            if (sk)
                sk.value = sm.api_key || '';
            applyEngine();
        }
        catch (e) {
            console.error('voices load failed', e);
        }
    }
    // Подстраивает форму под выбранный движок: список голосов, видимость частоты
    // (её диктуют Piper и облако) и доступность ударений (ruaccent — только Silero).
    function applyEngine() {
        const engineSel = $('#tts-engine');
        const engine = engineSel ? engineSel.value : 'silero';
        const info = (state.engines && state.engines[engine]) || { speakers: [], fixed_rate: false };
        const tts = state.tts || {};
        const isCloud = engine === 'yandex' || engine === 'sber' || engine === 'speechma';
        let saved;
        if (engine === 'piper')
            saved = tts.piper && tts.piper.speaker;
        else if (engine === 'ukrainian_tts')
            saved = tts.ukrainian_tts && tts.ukrainian_tts.speaker;
        else if (engine === 'yandex')
            saved = tts.yandex && tts.yandex.voice;
        else if (engine === 'sber')
            saved = tts.sber && tts.sber.voice;
        else if (engine === 'edge')
            saved = tts.edge && tts.edge.voice;
        else if (engine === 'speechma')
            saved = tts.speechma && tts.speechma.voice;
        else
            saved = tts.silero && tts.silero.speaker;
        const sel = $('#tts-speaker');
        const speakers = window.i18n.filterVoices(engine, info.speakers || []);
        const hifi = info.hifi || [];
        sel.innerHTML = speakers.map((s) => {
            const mark = hifi.includes(s) ? ' ★' : '';
            const label = s === 'uk-UA-OstapNeural' ? window.i18n.t('Остап — украинский') : s === 'uk-UA-PolinaNeural' ? window.i18n.t('Полина — украинский') : s === 'Ostap' ? 'Остап (Speechma)' : s === 'Polina' ? 'Поліна (Speechma)' : s;
            return `<option value="${s}">${label}${mark}</option>`;
        }).join('');
        if (saved && speakers.includes(saved))
            sel.value = saved;
        if (engine === 'edge' && window.i18n.locale === 'uk' && !String(saved || '').startsWith('uk-UA-') && speakers.includes('uk-UA-PolinaNeural'))
            sel.value = 'uk-UA-PolinaNeural';
        const rateField = $('#tts-rate-field');
        if (rateField)
            rateField.style.display = info.fixed_rate ? 'none' : '';
        updateTextEditorControls();
        $('#tts-piper-dependency').hidden = engine !== 'piper';
        $('#tts-uk-speed-field').hidden = engine !== 'ukrainian_tts';
        $('#tts-uk-speed').value = tts.ukrainian_tts?.speed || 1;
        $('#tts-uk-speed').nextElementSibling.value = $('#tts-uk-speed').value;
        $('#tts-uk-stress-field').hidden = engine !== 'ukrainian_tts';
        $('#tts-uk-dictionary-field').hidden = engine !== 'ukrainian_tts';
        $('#tts-uk-stress').checked = (tts.ukrainian_tts?.stress || 'dictionary') === 'dictionary';
        $('#tts-use-llm').disabled = false;
        const llmField = $('#tts-use-llm').closest('label');
        llmField.hidden = false;
        const speedField = $('#tts-speed-field');
        if (speedField)
            speedField.hidden = engine !== 'piper';
        // Ударения (ruaccent) понимает только Silero.
        const accent = $('#tts-accent');
        const note = $('#tts-accent-note');
        const accentApplies = engine === 'silero';
        if (accent)
            accent.disabled = !accentApplies;
        const accentField = $('#tts-accent-field');
        if (accentField)
            accentField.hidden = !accentApplies;
        if (note)
            window.i18n.bindText(note, () => accentApplies ? '' : window.i18n.t("— только для Silero"));
        // Облачные учётные данные.
        const creds = $('#tts-cloud-creds');
        if (creds) {
            creds.hidden = !isCloud;
            creds.querySelectorAll('[data-engine]').forEach((el) => {
                el.style.display = el.dataset.engine === engine ? '' : 'none';
            });
        }
        const hint = $('#tts-cloud-hint');
        if (hint && isCloud) {
            window.i18n.bindText(hint, () => info.needs_config
                ? window.i18n.t("⚠ Ключи не заданы — заполните и сохраните, иначе озвучка не сработает.") : window.i18n.t("Ключи заданы. Синтез идёт в облаке (нужен интернет)."));
            hint.style.color = info.needs_config ? 'var(--danger, #e53935)' : '';
        }
    }
    // Сохранение облачных ключей в settings (deep-merge не затирает прочие поля).
    async function saveCloudCreds() {
        const engine = $('#tts-engine').value;
        let patch = null;
        if (engine === 'yandex') {
            patch = { tts: { yandex: {
                        api_key: ($('#tts-yandex-key').value || '').trim(),
                        folder_id: ($('#tts-yandex-folder').value || '').trim(),
                    } } };
        }
        else if (engine === 'sber') {
            patch = { tts: { sber: {
                        client_id: ($('#tts-sber-id').value || '').trim(),
                        client_secret: ($('#tts-sber-secret').value || '').trim(),
                    } } };
        }
        else if (engine === 'speechma') {
            patch = { tts: { speechma: { api_key: ($('#tts-speechma-key').value || '').trim() } } };
        }
        if (!patch)
            return;
        const hint = $('#tts-cloud-hint');
        try {
            const res = await fetch('/api/settings', {
                method: 'PUT', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(patch),
            });
            if (!res.ok)
                throw new Error('HTTP ' + res.status);
            await loadVoices(); // обновит needs_config/голос
            // loadVoices ставит движок из сохранённых настроек (пока ещё silero,
            // т.к. выбор движка персистится только при синтезе) — возвращаем
            // выбор пользователя, иначе список сбрасывается на Silero.
            const es = $('#tts-engine');
            if (es && es.value !== engine) {
                es.value = engine;
                applyEngine();
            }
            if (hint) {
                window.i18n.bindText(hint, () => window.i18n.t("Ключи сохранены."));
                hint.style.color = '';
            }
        }
        catch (e) {
            alert(window.i18n.t("Не удалось сохранить ключи: ") + (e.message || e));
        }
    }
    // Проверка ключа коротким синтезом через /api/tts/test.
    async function testCloud() {
        const engine = $('#tts-engine').value;
        const speaker = $('#tts-speaker').value;
        const hint = $('#tts-cloud-hint');
        if (hint) {
            window.i18n.bindText(hint, () => window.i18n.t("Проверка…"));
            hint.style.color = '';
        }
        try {
            const res = await fetch('/api/tts/test', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ engine, speaker }),
            });
            const d = await res.json();
            if (d.ok) {
                if (hint) {
                    window.i18n.bindText(hint, () => window.i18n.t("✓ Ключ работает (") + (d.samples || 0) + window.i18n.t(" сэмплов)."));
                    hint.style.color = '';
                }
            }
            else {
                if (hint) {
                    window.i18n.bindText(hint, () => '✗ ' + (d.error || window.i18n.t("ошибка")));
                    hint.style.color = 'var(--danger, #e53935)';
                }
            }
        }
        catch (e) {
            if (hint) {
                hint.textContent = '✗ ' + (e.message || e);
                hint.style.color = 'var(--danger, #e53935)';
            }
        }
    }
    function setupUpload() {
        const area = $('#tts-upload-area');
        const input = $('#tts-file-input');
        const meta = $('#tts-upload-meta');
        area.addEventListener('click', () => input.click());
        area.addEventListener('dragover', (e) => { e.preventDefault(); area.classList.add('dragover'); });
        area.addEventListener('dragleave', () => area.classList.remove('dragover'));
        area.addEventListener('drop', (e) => {
            e.preventDefault();
            area.classList.remove('dragover');
            const f = e.dataTransfer.files[0];
            if (f)
                accept(f);
        });
        input.addEventListener('change', (e) => {
            const f = e.target.files[0];
            if (f)
                accept(f);
            input.value = '';
        });
        function accept(f) {
            $('#tts-accent-source').value = '';
            $('#tts-accent-result').value = '';
            if (state.preparedPptx) {
                if (state.splitBeforePptx !== null) $('#tts-split').checked = state.splitBeforePptx;
                state.splitBeforePptx = null;
                state.preparedPptx = false;
            }
            const supported = /\.(txt|rtf|pptx)$/i.test(f.name);
            if (!supported) {
                state.pptxRequestId++;
                state.file = null;
                state.pptxSlides = null;
                if (state.isPptx && state.splitBeforePptx !== null) {
                    $('#tts-split').checked = state.splitBeforePptx;
                    state.splitBeforePptx = null;
                }
                state.isPptx = false;
                $('#tts-split').disabled = false;
                $('#tts-pptx-single-file-hint').hidden = true;
                $('#tts-split').closest('label').hidden = false;
                $('#tts-pptx-preview').hidden = true;
                meta.hidden = false;
                window.i18n.bindText(meta, () => window.i18n.t("Підтримуються лише файли .txt, .rtf і .pptx."));
                $('#btn-synthesize').disabled = true;
                return;
            }
            const isPptx = /\.pptx$/i.test(f.name);
            if (!state.isPptx && isPptx) {
                state.splitBeforePptx = $('#tts-split').checked;
                $('#tts-split').checked = false;
            }
            else if (state.isPptx && !isPptx && state.splitBeforePptx !== null) {
                $('#tts-split').checked = state.splitBeforePptx;
                state.splitBeforePptx = null;
            }
            state.isPptx = isPptx;
            state.pptxSlides = null;
            const requestId = ++state.pptxRequestId;
            state.file = f;
            updatePresentationOptions();
            $('#tts-split').disabled = false;
            $('#tts-pptx-single-file-hint').hidden = !isPptx;
            $('#tts-split').closest('label').hidden = false;
            meta.hidden = false;
            window.i18n.bindText(meta, () => `${f.name} · ${(f.size / 1024).toFixed(1)} KB${isPptx ? window.i18n.t(" · Текст слайдів і вибрані нотатки") : ''}`);
            if (!$('#tts-title').value.trim()) {
                $('#tts-title').value = f.name.replace(/\.[^.]+$/, '');
            }
            if (isPptx)
                previewPptx(f, requestId);
            else {
                $('#tts-pptx-preview').hidden = true;
                $('#btn-synthesize').disabled = state.busy;
            }
        }
    }
    async function previewPptx(file, requestId) {
        const preview = $('#tts-pptx-preview');
        preview.classList.remove('tts-pptx-preview--error');
        preview.lang = 'uk';
        preview.replaceChildren();
        preview.hidden = false;
        preview.appendChild(document.createTextNode(window.i18n.t("Читаю слайди та нотатки…")));
        $('#btn-synthesize').disabled = true;
        try {
            const formData = new FormData();
            formData.append('file', file);
            const response = await fetch('/api/tts/pptx-preview', { method: 'POST', body: formData });
            const result = await response.json();
            if (requestId !== state.pptxRequestId || state.file !== file)
                return;
            if (!response.ok)
                throw new Error(result.error || `HTTP ${response.status}`);
            state.pptxSlides = result.slides || [];
            renderPptxPreview(state.pptxSlides);
            $('#btn-synthesize').disabled = state.busy || !state.pptxSlides.length;
        }
        catch (error) {
            if (requestId !== state.pptxRequestId || state.file !== file)
                return;
            preview.replaceChildren();
            preview.appendChild(document.createTextNode(error.message || String(error)));
            preview.classList.add('tts-pptx-preview--error');
            state.pptxSlides = null;
        }
    }
    function updatePresentationOptions() {
        const label = $('#tts-split').nextElementSibling;
        window.i18n.bindText(label, () => window.i18n.t(state.isPptx || state.preparedPptx ? 'Файл на слайд' : 'Файл на главу'));
        window.i18n.bindText($('#tts-pptx-single-file-hint'), () => window.i18n.t($('#tts-split').checked ? 'Кожен непорожній слайд буде збережено в окремий аудіофайл.' : 'Для презентації буде створено один аудіофайл.'));
    }
    function supportsUkrainianAccents() {
        return $('#tts-engine').value === 'ukrainian_tts'
            || ($('#tts-engine').value === 'piper' && $('#tts-speaker').value.startsWith('uk_UA-ukrainian_tts-medium#'));
    }
    function updateTextEditorControls() {
        const manual = supportsUkrainianAccents() || $('#tts-engine').value === 'silero';
        $('#tts-accent-preview').hidden = false;
        $('#tts-accent-toolbar').hidden = !manual;
        $('#tts-accent-auto').hidden = !supportsUkrainianAccents();
    }
    function applyLocaleEngineVisibility() {
        const select = $('#tts-engine');
        if (!select)
            return;
        window.i18n.filterEngines(select);
    }
    window.addEventListener('languagechange', () => {
        applyLocaleEngineVisibility();
        applyEngine();
    });
    function pptxOptions() {
        if (!state.isPptx || !state.pptxSlides) return {};
        return {
            pptx_include_notes: Array.from(document.querySelectorAll('[data-pptx-note]:checked')).map(el => Number(el.dataset.pptxNote)),
            pptx_notes: Object.fromEntries(state.pptxSlides.map(slide => [String(slide.number), slide.notes || ''])),
            pptx_slide_texts: Object.fromEntries(state.pptxSlides.map(slide => [String(slide.number), slide.text || ''])),
        };
    }
    function renderPptxPreview(slides) {
        const preview = $('#tts-pptx-preview');
        preview.classList.remove('tts-pptx-preview--error');
        preview.replaceChildren();
        const hint = document.createElement('p');
        hint.className = 'tts-pptx-preview__hint';
        window.i18n.bindText(hint, () => window.i18n.t('Редагуйте текст слайдів і за потреби додавайте пояснювальні нотатки. Наголоси можна ставити в тексті слайдів. Зміни застосовуються до озвучення, оригінал PPTX не змінюється.'));
        preview.appendChild(hint);
        const heading = document.createElement('p');
        heading.className = 'tts-pptx-preview__count';
        window.i18n.bindText(heading, () => window.i18n.t("Слайдів: {0}", slides.length));
        preview.appendChild(heading);
        for (const slide of slides) {
            const details = document.createElement('details');
            details.className = 'tts-pptx-preview__slide';
            const summary = document.createElement('summary');
            window.i18n.bindText(summary, () => window.i18n.t("Слайд {0}{1}", slide.number, slide.notes ? window.i18n.t(" · є нотатки") : ''));
            details.appendChild(summary);
            const textTitle = document.createElement('strong');
            window.i18n.bindText(textTitle, () => window.i18n.t("Текст слайда"));
            details.appendChild(textTitle);
            const slideText = document.createElement('textarea');
            slideText.className = 'tts-pptx-preview__text';
            slideText.rows = 5;
            slideText.value = slide.text || '';
            window.i18n.bindText(textTitle, () => { slideText.setAttribute('aria-label', window.i18n.t('Текст слайда')); return window.i18n.t('Текст слайда'); });
            slideText.addEventListener('input', () => { slide.text = slideText.value; });
            details.appendChild(slideText);
            {
                const label = document.createElement('label');
                label.className = 'tts-pptx-preview__note-toggle';
                const checkbox = document.createElement('input');
                checkbox.type = 'checkbox';
                checkbox.checked = false;
                checkbox.dataset.pptxNote = String(slide.number);
                const labelText = document.createElement('span');
                window.i18n.bindText(labelText, () => window.i18n.t("Додати пояснювальні нотатки"));
                label.append(checkbox, labelText);
                details.appendChild(label);
                const notesTitle = document.createElement('strong');
                window.i18n.bindText(notesTitle, () => window.i18n.t("Нотатки доповідача"));
                details.appendChild(notesTitle);
                const notes = document.createElement('textarea');
                notes.className = 'tts-pptx-preview__text';
                notes.rows = 7;
                notes.value = slide.notes || '';
                notes.setAttribute('aria-label', window.i18n.t('Нотатки доповідача'));
                notes.addEventListener('input', () => { slide.notes = notes.value; });
                details.appendChild(notes);
            }
            preview.appendChild(details);
        }
    }
    function setProgress(pct, text) {
        $('#tts-progress').hidden = false;
        $('#tts-progress-fill').style.width = `${Math.max(0, Math.min(100, pct || 0))}%`;
        if (text)
            window.i18n.bindText($('#tts-progress-text'), () => window.i18n.tKnownMessage(text));
    }
    async function synthesize() {
        if (!state.file || state.busy)
            return;
        state.busy = true;
        const btn = $('#btn-synthesize');
        btn.disabled = true;
        setProgress(0, window.i18n.t("Подготовка…"));
        renderBusy();
        const options = {
            title: $('#tts-title').value.trim(),
            author: $('#tts-author').value.trim(),
            engine: $('#tts-engine').value,
            speaker: $('#tts-speaker').value,
            sample_rate: parseInt($('#tts-sample-rate').value, 10),
            format: $('#tts-format').value,
            split_chapters: $('#tts-split').checked,
            pptx_prepared_text: !!state.preparedPptx,
            ...pptxOptions(),
            accent: $('#tts-accent').checked,
            use_llm: $('#tts-use-llm').checked,
            pause_each_sentence: $('#tts-pause-each').checked,
            length_scale: parseFloat($('#tts-piper-speed').value) || 1.0,
            stress: ($('#tts-uk-stress').checked ? 'dictionary' : 'model'),
            speed: Number($('#tts-uk-speed').value),
        };
        const fd = new FormData();
        fd.append('file', state.file);
        fd.append('options', JSON.stringify(options));
        try {
            await streamSynthesis(fd, {
                onProgress: (d) => setProgress(d.percent, d.message),
                onDone: (d) => { setProgress(100, d.message || window.i18n.t("Готово")); renderResult(d); loadRuns(); },
                onError: (msg) => { $('#tts-progress').hidden = true; renderError(msg); },
            });
        }
        catch (e) {
            renderError(e.message || String(e));
        }
        finally {
            state.busy = false;
            btn.disabled = !state.file;
        }
    }
    // SSE через fetch + ReadableStream (тот же протокол, что и stream.js).
    async function streamSynthesis(formData, cb) {
        const res = await fetch('/api/tts/synthesize', { method: 'POST', body: formData });
        if (!res.ok) {
            let m = `HTTP ${res.status}`;
            try {
                const j = await res.json();
                m = j.error || m;
            }
            catch (_) { /* ignore */ }
            cb.onError(m);
            return;
        }
        const reader = res.body.getReader();
        const decoder = new TextDecoder('utf-8');
        let buffer = '';
        while (true) {
            const { value, done } = await reader.read();
            if (done)
                break;
            buffer += decoder.decode(value, { stream: true });
            let idx;
            while ((idx = buffer.indexOf('\n\n')) >= 0) {
                const chunk = buffer.slice(0, idx);
                buffer = buffer.slice(idx + 2);
                const line = chunk.split('\n').find((l) => l.startsWith('data:'));
                if (!line)
                    continue;
                const dataStr = line.slice(5).trim();
                if (!dataStr)
                    continue;
                let d;
                try {
                    d = JSON.parse(dataStr);
                }
                catch (_) {
                    continue;
                }
                if (d.error) {
                    cb.onError(d.error);
                    return;
                }
                if (d.done) {
                    cb.onDone(d);
                    return;
                }
                cb.onProgress(d);
            }
        }
    }
    function renderBusy() {
        const root = $('#tts-result');
        root.classList.remove('empty');
        root.innerHTML = "<div class=\"empty__hint\"><span data-i18n=\"Идёт озвучивание… можно следить за прогрессом слева.\">Идёт озвучивание… можно следить за прогрессом слева.</span></div>";
    }
    function renderResult(d) {
        const root = $('#tts-result');
        root.classList.remove('empty');
        const files = d.files || [];
        const dir = d.output_dir || '';
        const items = files.map((f) => {
            const full = `${dir}/${f}`;
            const src = `/api/tts/audio?path=${encodeURIComponent(full)}`;
            return `<div class="tts-file">\n                <div class="tts-file__name">${escapeHtml(f)}</div>\n                <audio controls preload="none" src="${src}"></audio>\n            </div>`;
        }).join('');
        root.innerHTML = `\n            <div class="tts-done">\n                <div class="tts-done__head">\n                    <span><strong><span data-i18n="Готово:">Готово:</span></strong> ${files.length} <span data-i18n="файл(ов)">файл(ов)</span></span>\n                    <button class="btn btn--secondary btn--sm" id="tts-open-folder"><span data-i18n="Открыть папку">Открыть папку</span></button>\n                </div>\n                <div class="tts-done__path">${escapeHtml(dir)}</div>\n                <div class="tts-files">${items}</div>\n            </div>`;
        const open = $('#tts-open-folder');
        if (open) {
            open.addEventListener('click', () => {
                fetch('/api/tts/reveal', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ path: dir }),
                }).catch(() => { });
            });
        }
    }
    function renderError(msg) {
        const root = $('#tts-result');
        root.classList.remove('empty');
        const text = msg == null ? '' : String(msg);
        root.innerHTML = `\n            <div class="tts-error">\n                <div class="tts-error__head">\n                    <span class="tts-error__title"><span data-i18n="Ошибка озвучивания">Ошибка озвучивания</span></span>\n                    <button class="btn btn--secondary btn--sm" id="tts-copy-error"><span data-i18n="Скопировать">Скопировать</span></button>\n                </div>\n                <pre class="tts-error__text" id="tts-error-text">${escapeHtml(text)}</pre>\n            </div>`;
        window.i18n.bindText($('#tts-error-text'), () => window.i18n.tKnownMessage(text));
        const copy = $('#tts-copy-error');
        if (copy) {
            copy.addEventListener('click', async () => {
                try {
                    await navigator.clipboard.writeText(text);
                }
                catch (_) {
                    // Фолбэк, если Clipboard API недоступен (не-https и т.п.):
                    // выделяем текст, чтобы пользователь скопировал руками.
                    const sel = window.getSelection();
                    const range = document.createRange();
                    range.selectNodeContents($('#tts-error-text'));
                    sel.removeAllRanges();
                    sel.addRange(range);
                }
                const old = copy.textContent;
                window.i18n.bindText(copy, () => window.i18n.t("Скопировано"));
                setTimeout(() => { window.i18n.bindText(copy, () => window.i18n.t(old)); }, 1500);
            });
        }
    }
    // ---------- История озвучек (зеркало списка расшифровок) ----------
    async function loadRuns() {
        try {
            const res = await fetch('/api/tts/runs');
            const data = await res.json();
            state.runs = data.runs || [];
        }
        catch (e) {
            console.error('runs load failed', e);
            state.runs = [];
        }
        renderRuns();
    }
    function renderRuns() {
        const list = $('#tts-runs');
        if (!list)
            return;
        if (!state.runs.length) {
            list.innerHTML = "<div class=\"tts-history__empty\"><span data-i18n=\"Пока нет озвучек.\">Пока нет озвучек.</span></div>";
            return;
        }
        list.innerHTML = state.runs.map((r) => {
            const meta = [
                formatRunDate(r.created_at),
                r.engine,
                r.voice,
                r.files_count ? window.i18n.t("{0} ф.", r.files_count) : '',
            ].filter(Boolean).join(' · ');
            return `<div class="tts-run" data-id="${r.id}">\n                <div class="tts-run__main">\n                    <div class="tts-run__name">${escapeHtml(r.title)}</div>\n                    <div class="tts-run__meta">${escapeHtml(meta)}</div>\n                </div>\n                <button class="tts-run__del" title="Удалить (вместе с файлами)" data-i18n-title="Удалить (вместе с файлами)">×</button>\n            </div>`;
        }).join('');
        list.querySelectorAll('.tts-run').forEach((row) => {
            const id = row.dataset.id;
            row.querySelector('.tts-run__main').addEventListener('click', () => openRun(id));
            row.querySelector('.tts-run__del').addEventListener('click', (e) => {
                e.stopPropagation();
                deleteRun(id);
            });
        });
    }
    async function openRun(id) {
        try {
            const res = await fetch(`/api/tts/runs/${id}`);
            if (!res.ok) {
                alert(window.i18n.t("Не удалось загрузить озвучку"));
                return;
            }
            const rec = await res.json();
            // Переиспользуем renderResult — он строит плееры из files + output_dir.
            renderResult({ files: rec.files || [], output_dir: rec.output_dir || '' });
        }
        catch (e) {
            alert(window.i18n.t("Ошибка: ") + e.message);
        }
    }
    async function deleteRun(id) {
        if (!confirm(window.i18n.t("Удалить озвучку безвозвратно (вместе с аудиофайлами)?")))
            return;
        try {
            await fetch(`/api/tts/runs/${id}`, { method: 'DELETE' });
            loadRuns();
        }
        catch (e) {
            console.error('delete run failed', e);
        }
    }
    function formatRunDate(ts) {
        if (!ts)
            return '';
        const d = new Date(ts * 1000);
        return d.toLocaleDateString(window.i18n.dateLocale) + ' ' + d.toLocaleTimeString(window.i18n.dateLocale, { hour: '2-digit', minute: '2-digit' });
    }
    function escapeHtml(s) {
        const d = document.createElement('div');
        d.textContent = s == null ? '' : s;
        return d.innerHTML;
    }
})();
