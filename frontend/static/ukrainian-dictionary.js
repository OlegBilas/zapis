/* Local Ukrainian stress dictionary editor. */
document.addEventListener('DOMContentLoaded', () => {
    const $ = id => document.getElementById(id);
    const make = (tag, text) => { const e=document.createElement(tag); if(text!==undefined)e.textContent=text; return e; };
    const endpoint='/api/tts/ukrainian/dictionary';
    let dict=Object.create(null), busy=false;
    const dialog=make('dialog'); dialog.style.maxWidth='min(95vw, 680px)'; dialog.style.width='100%';
    const heading=make('h2','Словник українських наголосів');
    const search=make('input');search.placeholder='Пошук слова';
    const word=make('input');word.placeholder='Слово без наголосу';
    const letters=make('div'); const status=make('p');const list=make('div');
    list.style.maxHeight='35vh';list.style.overflow='auto';
    const audio=make('audio');audio.controls=true;audio.hidden=true;
    let stressed='';
    function button(label, fn){const b=make('button',label);b.type='button';b.className='btn btn--ghost';b.addEventListener('click',fn);return b;}
    function drawLetters(){
        letters.replaceChildren();stressed='';
        const plain=word.value.trim().normalize('NFC').replace(/\u0301/g,'');
        Array.from(plain).forEach((letter,i)=>{
            const b=button(letter,()=>{stressed=Array.from(plain).map((c,j)=>c+(i===j?'\u0301':'')).join('');status.textContent=stressed;});
            b.disabled=!/[аеєиіїоуюя]/i.test(letter);letters.append(b);
        });
    }
    async function request(data){
        const response=await fetch(endpoint,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
        const result=await response.json();if(!response.ok)throw Error(result.error||'Помилка словника');return result.dictionary;
    }
    async function save(next){
        if(busy)return;busy=true;
        try{dict=Object.assign(Object.create(null),await request(next));draw();status.textContent='Збережено';}
        catch(e){status.textContent=e.message;}finally{busy=false;}
    }
    function draw(){
        list.replaceChildren();
        for(const key of Object.keys(dict).sort((a,b)=>a.localeCompare(b,'uk'))){
            if(!key.includes(search.value.toLowerCase()))continue;
            const row=make('div');row.append(make('span',dict[key]+' '),
                button('Редагувати',()=>{word.value=key;drawLetters();stressed=dict[key];status.textContent=stressed;}),
                button('Видалити',()=>{const next={...dict};delete next[key];save(next);}));
            list.append(row);
        }
    }
    word.addEventListener('input',drawLetters);search.addEventListener('input',draw);
    const upload=make('input');upload.type='file';upload.accept='.json,application/json';upload.hidden=true;
    upload.addEventListener('change',async()=>{try{const data=JSON.parse(await upload.files[0].text());if(!data||Array.isArray(data)||typeof data!=='object')throw Error('Потрібен JSON-об’єкт');await save({...dict,...data});}catch(e){status.textContent=e.message;}finally{upload.value='';}});
    dialog.append(heading,search,list,word,letters,
        button('Зберегти слово',()=>{if(!stressed){status.textContent='Оберіть наголошену голосну';return;}save({...dict,[word.value.trim().toLowerCase()]:stressed});}),
        button('Прослухати',async()=>{try{
            const speaker=$('tts-engine')?.value==='ukrainian_tts'?$('tts-speaker').value:$('video-engine')?.value==='ukrainian_tts'?$('video-speaker').value:'oleksa';
            const response=await fetch('/api/video/preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:stressed||word.value,voice:{engine:'ukrainian_tts',speaker}})});
            const result=await response.json();if(!response.ok)throw Error(JSON.stringify(result.detail||result));audio.src=result.audio;audio.hidden=false;await audio.play();
        }catch(e){status.textContent=e.message;}}),
        audio,button('Імпорт JSON',()=>upload.click()),upload,
        button('Експорт JSON',()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(dict,null,2)],{type:'application/json'}));const a=make('a');a.href=url;a.download='stress_uk.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}),
        status,button('Закрити',()=>{audio.pause();dialog.close();}));
    document.body.append(dialog);
    for(const prefix of ['tts','video']){
        const field=$(prefix+'-uk-stress-field');if(!field)continue;
        field.append(button('Словник наголосів',async()=>{dialog.showModal();try{dict=Object.assign(Object.create(null),await request());draw();status.textContent='';}catch(e){status.textContent=e.message;}}));
    }
});
