/* Local word-level stress edits; no dictionary or network request. */
(function () {
    const vowel = /[аеєиіїоуюяыэёАЕЄИІЇОУЮЯЫЭЁ]/;
    const wordChar = /[А-Яа-яІіЇїЄєҐґ’ʼ'\-+\u0301]/;
    function edit(value, start, end, remove = false, marker = '\u0301') {
        if (!remove && end > start && !(end - start === 1 && vowel.test(value[start] || ''))) return null;
        let index = start;
        if (end - start === 1 && vowel.test(value[start] || '')) index = start;
        else if (start > 0 && vowel.test(value[start - 1])) index = start - 1;
        else if (!remove && !vowel.test(value[start] || '')) return null;
        if (remove && !wordChar.test(value[index] || '') && index > 0) index--;
        let left = index, right = index;
        while (left > 0 && wordChar.test(value[left - 1])) left--;
        while (right < value.length && wordChar.test(value[right])) right++;
        if (left === right) return null;
        const local = value.slice(left, right);
        const offset = value.slice(left, index).replace(/[+\u0301]/g, '').length;
        let clean = local.replace(/[+\u0301]/g, '');
        const insertAt = offset + (marker === '+' ? 0 : 1);
        if (!remove) clean = clean.slice(0, insertAt) + marker + clean.slice(insertAt);
        return {start: left, end: right, text: clean, caret: left + (remove ? Math.min(clean.length, offset + 1) : offset + 2)};
    }
    function createToolbar(textarea, getMarker = () => '\u0301') {
        const toolbar = document.createElement('div');
        toolbar.className = 'stress-editor-toolbar';
        const hint = document.createElement('p');
        hint.className = 'hint';
        window.i18n.bindText(hint, () => window.i18n.t('Виділіть голосну або поставте курсор після неї та натисніть «Поставити наголос». «Прибрати наголос» очищає поточне слово.'));
        const actions = document.createElement('div');
        function apply(remove) {
            if (toolbar.closest('[hidden]')) return;
            const change = edit(textarea.value, textarea.selectionStart, textarea.selectionEnd, remove, getMarker());
            if (!change) { hint.setAttribute('role', 'status'); return; }
            textarea.focus();
            textarea.setRangeText(change.text, change.start, change.end, 'end');
            textarea.setSelectionRange(change.caret, change.caret);
            textarea.dispatchEvent(new Event('input', {bubbles: true}));
        }
        for (const [label, remove] of [['Поставити наголос', false], ['Прибрати наголос', true]]) {
            const button = document.createElement('button');
            button.type = 'button'; button.className = 'btn btn--secondary btn--sm';
            window.i18n.bindText(button, () => window.i18n.t(label));
            button.addEventListener('mousedown', event => event.preventDefault());
            button.addEventListener('click', () => apply(remove));
            actions.append(button);
        }
        textarea.addEventListener('keydown', event => {
            if (event.ctrlKey && event.altKey && ['KeyA', 'KeyR'].includes(event.code)) {
                event.preventDefault(); apply(event.code === 'KeyR');
            }
        });
        toolbar.append(actions, hint);
        return toolbar;
    }
    window.stressEditor = {edit, createToolbar};
})();
