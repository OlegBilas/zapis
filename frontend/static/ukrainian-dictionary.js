/* Local Ukrainian stress dictionary editor. */
document.addEventListener('DOMContentLoaded', () => {
    const $ = id => document.getElementById(id);
    const make = (tag, text, className='') => {
        const element = document.createElement(tag);
        if (text !== undefined) {
            if (tag === 'label') {
                const caption=document.createElement('span');
                caption.textContent=text;
                caption.setAttribute('data-i18n',text);
                element.append(caption);
            } else {
                element.textContent = text;
                if (tag !== 'span') element.setAttribute('data-i18n', text);
            }
        }
        if (className) element.className = className;
        return element;
    };
    const endpoint='/api/tts/ukrainian/dictionary';
    const acute='\u0301';
    let dict=Object.create(null), busy=false, selectedVowel=-1, activePrefix='tts';

    const dialog=make('dialog', undefined, 'ukdict-dialog');
    dialog.lang=window.i18n?.locale||'uk';
    window.addEventListener('languagechange',()=>{dialog.lang=window.i18n.locale;});
    const content=make('div', undefined, 'ukdict');
    const heading=make('h2','Словник українських наголосів','ukdict__title');
    heading.id='ukdict-title';
    dialog.setAttribute('aria-labelledby',heading.id);
    const intro=make('p','Додайте слово з тексту в тій самій формі, у якій воно звучить. Оберіть наголошену голосну — редактор покаже наголос перед збереженням.','ukdict__intro');
    const searchLabel=make('label','Знайти слово у словнику','ukdict__label');
    const search=make('input',undefined,'ukdict__input');
    search.type='search'; search.placeholder='Наприклад, молоко'; search.setAttribute('data-i18n-placeholder',search.placeholder);
    searchLabel.append(search);
    const list=make('div',undefined,'ukdict__list');
    list.setAttribute('aria-label','Слова у словнику');
    list.setAttribute('data-i18n-aria-label','Слова у словнику');

    const formTitle=make('h3','Додати або змінити слово','ukdict__step-title');
    const wordLabel=make('label','1. Введіть слово без позначки наголосу','ukdict__label');
    const word=make('input',undefined,'ukdict__input');
    word.type='text'; word.placeholder='Наприклад, молоко'; word.autocomplete='off'; word.setAttribute('data-i18n-placeholder',word.placeholder);
    wordLabel.append(word);
    const vowelHint=make('p','2. Натисніть голосну, на яку падає наголос.','ukdict__hint');
    const letters=make('div',undefined,'ukdict__vowels');
    letters.setAttribute('role','group');
    letters.setAttribute('aria-label','Оберіть наголошену голосну');
    letters.setAttribute('data-i18n-aria-label','Оберіть наголошену голосну');
    const preview=make('output','Варіант із наголосом з’явиться тут.','ukdict__preview');
    preview.setAttribute('aria-live','polite');
    const status=make('p',undefined,'ukdict__status');
    status.setAttribute('role','status');
    const saveButton=make('button','3. Зберегти слово','btn btn--primary');
    saveButton.type='button';
    const listenButton=make('button','Прослухати вимову','btn btn--ghost');
    listenButton.type='button';
    const contextLabel=make('label','Речення зі словом (для визначення наголосу за контекстом)','ukdict__label');
    const context=make('textarea');
    contextLabel.append(context);
    const suggestButton=make('button','Запропонувати наголос','btn btn--ghost');
    suggestButton.type='button';
    suggestButton.addEventListener('click',async()=>{
        const plain=word.value.trim().normalize('NFC').replace(/\u0301/g,'').toLocaleLowerCase('uk');
        if (!plain) { setStatus(window.i18n?.t('Спочатку введіть слово.')||'Спочатку введіть слово.'); return; }
        suggestButton.disabled=true;
        try {
            const response=await fetch('/api/tts/ukrainian/accent',{method:'POST',headers:{'Content-Type':'application/json'},
                body:JSON.stringify({text:context.value.trim()||plain,stress:$(activePrefix+'-uk-stress').checked?'dictionary':'model'})});
            const data=await response.json();
            if (word.value.trim().normalize('NFC').replace(/\u0301/g,'').toLocaleLowerCase('uk')!==plain) return;
            if (!response.ok) throw Error(data.error||'Не вдалося визначити наголос.');
            const tokens=data.text.match(/[А-Яа-яІіЇїЄєҐґ\u0301]+(?:['’ʼ-][А-Яа-яІіЇїЄєҐґ\u0301]+)*/g)||[];
            const matches=tokens.filter(token=>token.replace(/\u0301/g,'').toLocaleLowerCase('uk')===plain);
            const choices=[...new Set(matches)];
            if (choices.length!==1 || !choices[0].includes(acute)) {
                setStatus(window.i18n?.t('Наголос неоднозначний. Уточніть речення або оберіть голосну вручну.')||'Наголос неоднозначний. Уточніть речення або оберіть голосну вручну.');
                return;
            }
            const index=Array.from(choices[0]).indexOf(acute)-1;
            drawLetters(index);
            setStatus(window.i18n?.t('Перевірте підказку та збережіть слово.')||'Перевірте підказку та збережіть слово.');
        } catch(error) { setStatus(error.message); }
        finally { suggestButton.disabled=false; }
    });
    const audio=make('audio'); audio.controls=true; audio.hidden=true;

    const toolbar=make('div',undefined,'ukdict__toolbar');
    const upload=make('input'); upload.type='file'; upload.accept='.json,application/json'; upload.hidden=true;
    const importButton=make('button','Імпортувати JSON','btn btn--ghost'); importButton.type='button';
    const exportButton=make('button','Експортувати JSON','btn btn--ghost'); exportButton.type='button';
    const closeButton=make('button','Закрити','btn btn--ghost'); closeButton.type='button';
    toolbar.append(importButton,exportButton,closeButton);

    function setStatus(message) {
        if (window.i18n) window.i18n.bindText(status,()=>window.i18n.t(message));
        else status.textContent=message;
    }
    function button(label, fn, className='btn btn--ghost btn--sm') {
        const element=make('button',label,className);
        element.type='button'; element.addEventListener('click',fn);
        return element;
    }
    function accentedWord() {
        const chars=Array.from(word.value.trim().normalize('NFC')).filter(char=>char!==acute);
        if (selectedVowel<0 || selectedVowel>=chars.length) return '';
        return chars.map((char,index)=>char+(index===selectedVowel?acute:'')).join('');
    }
    function updatePreview() {
        const value=accentedWord();
        preview.removeAttribute('data-i18n');
        const render=()=>value ? `${window.i18n?.t('Попередній вигляд:')||'Попередній вигляд:'} ${value}` : (window.i18n?.t('Варіант із наголосом з’явиться тут.')||'Варіант із наголосом з’явиться тут.');
        if (window.i18n) window.i18n.bindText(preview,render); else preview.textContent=render();
        saveButton.disabled=busy || !value;
    }
    function drawLetters(restoreIndex=-1) {
        letters.replaceChildren();
        selectedVowel=restoreIndex;
        const chars=Array.from(word.value.trim().normalize('NFC')).filter(char=>char!==acute);
        chars.forEach((letter,index)=>{
            const isVowel=/^[аеєиіїоуюя]$/i.test(letter);
            const vowelButton=button(letter,()=>{
                if (!isVowel) return;
                selectedVowel=index;
                setStatus('');
                drawLetters(index);
            },'ukdict__vowel');
            vowelButton.disabled=!isVowel;
            vowelButton.setAttribute('aria-label',window.i18n?.t('Наголос на голосній «{0}»',letter)||`Наголос на голосній «${letter}»`);
            vowelButton.setAttribute('aria-pressed',String(index===selectedVowel));
            if (index===selectedVowel) vowelButton.classList.add('ukdict__vowel--selected');
            letters.append(vowelButton);
        });
        updatePreview();
    }
    async function request(data) {
        const response=await fetch(endpoint,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
        const result=await response.json();
        if (!response.ok) throw Error(result.error||'Не вдалося зберегти словник.');
        return result.dictionary;
    }
    async function save(next) {
        if (busy) return;
        busy=true; saveButton.disabled=true;
        try {
            dict=Object.assign(Object.create(null),await request(next));
            draw(); setStatus('Слово збережено.');
        } catch(error) { setStatus(error.message); }
        finally { busy=false; updatePreview(); }
    }
    function draw() {
        list.replaceChildren();
        const keys=Object.keys(dict).sort((a,b)=>a.localeCompare(b,'uk'));
        const matches=keys.filter(key=>key.includes(search.value.trim().toLocaleLowerCase('uk')));
        if (!matches.length) {
            list.append(make('p',keys.length?'Слів за цим пошуком не знайдено.':'У словнику ще немає слів. Додайте перше слово нижче.','ukdict__empty'));
            return;
        }
        for (const key of matches) {
            const row=make('div',undefined,'ukdict__row');
            row.append(make('span',dict[key],'ukdict__entry'));
            row.append(button('Змінити',()=>{
                word.value=key;
                const accented=Array.from(dict[key]);
                const acuteIndex=accented.indexOf(acute);
                drawLetters(acuteIndex>0?Array.from(dict[key].slice(0,acuteIndex)).length-1:-1);
                setStatus('Змініть наголос або збережіть слово.');
            }));
            row.append(button('Видалити',()=>{
                const next={...dict}; delete next[key]; save(next);
            }));
            list.append(row);
        }
    }

    word.addEventListener('input',()=>{setStatus('');drawLetters();});
    search.addEventListener('input',draw);
    saveButton.addEventListener('click',()=>{
        const key=word.value.trim().normalize('NFC').replace(/\u0301/g,'').toLocaleLowerCase('uk');
        const value=accentedWord();
        if (!key || !value) { setStatus('Введіть слово й оберіть наголошену голосну.'); return; }
        save({...dict,[key]:value});
    });
    listenButton.addEventListener('click',async()=>{
        const sample=accentedWord()||word.value.trim();
        if (!sample) { setStatus('Спочатку введіть слово.'); return; }
        try {
            const speaker=$(activePrefix+'-speaker')?.value || 'oleksa';
            const stress=$(activePrefix+'-uk-stress').checked ? 'dictionary' : 'model';
            const response=await fetch('/api/video/preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:sample,voice:{engine:'ukrainian_tts',speaker,stress}})});
            const result=await response.json();
            if (!response.ok) throw Error(JSON.stringify(result.detail||result));
            audio.src=result.audio; audio.hidden=false; await audio.play();
        } catch(error) { setStatus(error.message); }
    });
    importButton.addEventListener('click',()=>upload.click());
    upload.addEventListener('change',async()=>{
        const file=upload.files?.[0];
        if (!file) return;
        try {
            const data=JSON.parse(await file.text());
            if (!data||Array.isArray(data)||typeof data!=='object') throw Error('Файл має містити JSON-об’єкт «слово: слово́».');
            await save({...dict,...data});
        } catch(error) { setStatus(error.message); }
        finally { upload.value=''; }
    });
    exportButton.addEventListener('click',()=>{
        const url=URL.createObjectURL(new Blob([JSON.stringify(dict,null,2)],{type:'application/json'}));
        const link=make('a'); link.href=url; link.download='stress_uk.json'; link.click();
        setTimeout(()=>URL.revokeObjectURL(url),1000);
    });
    closeButton.addEventListener('click',()=>{audio.pause();dialog.close();});

    content.append(heading,intro,searchLabel,list,formTitle,wordLabel,contextLabel,suggestButton,vowelHint,letters,preview,saveButton,listenButton,audio,status,toolbar,upload);
    dialog.append(content); document.body.append(dialog); window.i18n?.localize(dialog);
    window.addEventListener('languagechange',()=>drawLetters(selectedVowel));
    for (const prefix of ['tts','video']) {
        const field=$(`${prefix}-uk-dictionary-field`);
        if (!field) continue;
        field.append(button('Відкрити словник наголосів',async()=>{
            activePrefix=prefix;
            dialog.showModal();
            try { dict=Object.assign(Object.create(null),await request()); draw(); setStatus(''); }
            catch(error) { setStatus(error.message); }
        }));
    }
});
