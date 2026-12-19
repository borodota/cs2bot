import { $, all, icon, esc, form, rub, fmtTime } from './profiles.js';
import { readMoney, displayMoney, normalized, readXP } from './amounts.js';
import { Search, ScanText, ChartNoAxesColumn, Gift } from 'lucide';

let catalog;
async function names(){
  if(!catalog){
    const data=(await import('./items.tsv')).default;
    catalog=data.trim().split('\n').map(line=>{
      const [name,label]=line.split('\t');
      return {name,label,key:normalized(name+' '+label)};
    });
  }
  return catalog;
}

async function recognizedText(file,lang){
 if(!file||!['image/png','image/jpeg'].includes(file.type)||file.size>12*1024*1024)
    throw new Error('Выберите PNG или JPEG размером до 12 МБ');
 const image=await createImageBitmap(file);
 try{
   const scale=Math.min(1,2560/Math.max(image.width,image.height));
   const w=Math.max(1,Math.round(image.width*scale)),h=Math.max(1,Math.round(image.height*scale));
   const canvas=document.createElement('canvas');canvas.width=w;canvas.height=h;
   const ctx=canvas.getContext('2d',{willReadFrequently:true});
   ctx.drawImage(image,0,0,w,h);
   const rgba=ctx.getImageData(0,0,w,h).data;
   const grey=new Uint8Array(w*h);
   for(let i=0;i<grey.length;i++)grey[i]=(rgba[4*i]*77+rgba[4*i+1]*150+rgba[4*i+2]*29)>>8;
   let text='';
   for(let k=0;k<grey.length;k+=16384)text+=String.fromCharCode(...grey.subarray(k,k+16384));
   return await window.go.main.App.OCR(btoa(text),w,h,lang);
 }finally{image.close()}
}

export function progress(ui,a){
 const week=ui.state.week;
 form('Опыт · '+a.name,`
  <p>Укажите текущее значение из профиля CS2. Счёт в матче и опыт профиля учитываются по-разному.</p>
  <label class="field">Опыт до следующего уровня, набрано из 5 000 XP
   <input type="number" step="1" name="xp" id="bookXP" required min="0" max="5000" value="${a.updated?a.xp:''}" placeholder="Текущий опыт" autofocus></label>
  <label class="check space"><input name="ready" id="bookReady" type="checkbox" ${a.readyAt?'checked':''}> В CS2 доступен выбор наград</label>
  <details class="space"><summary>Подсказка по снимку или тексту</summary>
   <p>Выберите фрагмент профиля с текущим опытом. Распознавание выполняет Windows на этом ПК. Всегда проверяйте результат.</p>
   ${window.go?.main?.App?.OCR?`<input class="space" id="ocrFile" type="file" accept="image/png,image/jpeg">
   <div class="tools space"><select id="ocrLanguage" aria-label="Язык снимка"><option value="ru-RU">Русский</option><option value="en-US">English</option></select>
   <button id="recognize" type="button">${icon(ScanText)}Распознать</button></div>`:''}
   <label class="field">Текст профиля<textarea class="textInput" id="ocrText" rows="3" maxlength="16000" placeholder="Текущий опыт: 1852"></textarea></label>
   <button id="extract" class="space" type="button">Прочитать текст</button>
   <p id="ocrResult" role="status"></p>
  </details>`,'Сохранить',async f=>{
    await ui.change('progress',{id:a.id,week,xp:Number(f.get('xp')),ready:f.has('ready')});
    ui.notify('Опыт сохранён');
 });
 const parse=()=>{
  const hints=readXP($('#ocrText').value),messages=[];
  if(hints.xp!==null){$('#bookXP').value=hints.xp;messages.push('Найдено '+hints.xp+' XP.')}
  if(hints.ready){$('#bookReady').checked=true;messages.push('Есть указание на доступные награды.')}
  if(hints.claimed){$('#bookReady').checked=false;messages.push('Похоже, набор уже получен. Проверьте в игре и отметьте это отдельно.')}
  $('#ocrResult').textContent=messages.length?messages.join(' ')+' Сверьте данные перед сохранением.':'Не удалось уверенно определить опыт и статус. Заполните данные вручную.';
 };
 $('#extract').onclick=parse;
 const btn=$('#recognize');
 if(btn)btn.onclick=async()=>{
   btn.disabled=true;
   try{
    const text=await recognizedText($('#ocrFile').files[0],$('#ocrLanguage').value);
    if(btn.isConnected){$('#ocrText').value=text;parse()}
   }catch(e){if(btn.isConnected)$('#ocrResult').textContent=String(e?.message||e)}
   finally{btn.disabled=false}
 };
}

export function mark(ui,a){
 const week=ui.state.week;
 form('Дроп уже получен?',`<p>Профиль «${esc(a.name)}» будет пропущен до начала следующей учётной недели. В истории останется отметка без предметов. Её можно отменить.</p>
 <label class="check space"><input type="checkbox" name="confirm" required> Я уже забрал награду в CS2</label>`,'Отметить',async f=>{
  await ui.change('mark',{id:a.id,week,confirm:f.has('confirm')});
  ui.notify('Дроп отмечен в истории');
 });
}

export function claim(ui,a){
 const s=ui.state,week=s.week;
 const indices=[0,1,2,3],busy=new Set();
 const examples=[['Fever Case','24,60'],['Kilowatt Case','17,15'],['Recoil Case','12,46'],['Gallery Case','31,95']];
 const choice=i=>`<div class="offer" data-slot="${i}">
  <label class="check"><input aria-label="Выбрать предмет ${i+1}" class="itemSelect" type="checkbox" ${i<2?'checked':''}>${i+1}</label>
  <input class="textInput itemName" list="suggest${i}" maxlength="160" placeholder="Название предмета" aria-label="Предмет ${i+1}">
  <datalist id="suggest${i}"></datalist>
  <input class="textInput itemPrice" inputmode="decimal" maxlength="16" placeholder="Цена, ₽" aria-label="Цена ${i+1}">
  <button type="button" class="priceLookup" title="Получить цену из Steam" aria-label="Запросить цену ${i+1}" ${s.demo?'disabled':''}>${icon(Search)}</button>
  <small class="quote"></small>
 </div>`;
 form('Награды · '+a.name,`
   <p>Для сравнения заполните четыре варианта. Для записи достаточно выбрать полученные предметы. Неизвестные цены можно оставить пустыми.</p>
   <div class="offers">${indices.map(choice).join('')}</div>
   <label class="check space"><input name="both" type="checkbox" id="doubleSlot"> Один особый предмет занимает обе ячейки</label>
   <div class="tools space wrap">
    ${s.demo?'<button type="button" id="example">Заполнить пример</button>':'<button type="button" id="fillPrices">Проверить цены в Steam</button>'}
    <button type="button" id="bestPair">${icon(ChartNoAxesColumn)}Выбрать два дорогих</button>
   </div>
   <p id="suggestion" role="status"></p>
   <p class="space">${s.demo?'В демо цены вымышлены.':'По кнопке английские названия отправляются в Steam Market. Уточните износ и цвет. Показывается цена предложения до комиссии.'}</p>
   <label class="check space"><input name="confirm" type="checkbox" required> Я уже получил отмеченные предметы в CS2</label>
   ${s.settings.autoClose&&s.run.mode==='running'&&s.run.current===a.id?'<p>После записи очередь запросит закрытие CS2, только если GSI подтвердит главное меню этого аккаунта.</p>':''}`,
   'Записать в историю',async f=>{
    if(busy.size)throw new Error('Дождитесь ответов Steam');
    const items=rows.filter(r=>r.on.checked).map(data);
    if(items.length!==(f.has('both')?1:2))throw new Error(f.has('both')?'Отметьте один предмет':'Отметьте ровно два предмета');
    if(items.some(p=>!p.name))throw new Error('Введите названия выбранных предметов');
    await ui.change('claim',{id:a.id,week,items,confirm:f.has('confirm'),both:f.has('both')});
    ui.notify('Полученные предметы записаны в историю');
   },{large:true});
 const rows=all('.offer').map(dom=>({
    dom,name:dom.querySelector('.itemName'),list:dom.querySelector('datalist'),price:dom.querySelector('.itemPrice'),
    on:dom.querySelector('.itemSelect'),button:dom.querySelector('button'),tip:dom.querySelector('.quote')
 }));
 const data=r=>({name:r.name.value.trim(),price:readMoney(r.price.value)});
 const note=$('#suggestion'),confirm=$('#form [name=confirm]'),both=$('#doubleSlot');
 function changed(){note.textContent='';confirm.checked=false}
 async function lookup(r){
  const name=r.name.value.trim(),oldPrice=r.price.value;
  if(!name||busy.has(r)||!r.dom.isConnected)return;
  r.button.disabled=true;busy.add(r);r.tip.textContent='Запрашиваем цену…';
  try{
   const result=await ui.api('quote',{name});
   if(name!==r.name.value.trim()||oldPrice!==r.price.value)return;
   r.price.value=displayMoney(result.price);changed();
   r.tip.textContent=(result.cached?'Из кэша · ':'Steam · ')+fmtTime(result.at);
  }catch(e){if(name===r.name.value.trim()&&oldPrice===r.price.value)r.tip.textContent=String(e?.message||e)}
  finally{busy.delete(r);r.button.disabled=false}
 }
 rows.forEach(r=>{
   r.name.oninput=async()=>{
    changed();r.price.value='';r.tip.textContent='';r.list.replaceChildren();
    const q=normalized(r.name.value);
    if(q.length<2)return;
    try{
     const index=await names();
     if(!r.dom.isConnected||q!==normalized(r.name.value))return;
     const words=q.split(' ');
     for(const x of index){
      if(!words.every(w=>x.key.includes(w)))continue;
      r.list.append(new Option(x.label,x.name));
      if(r.list.childElementCount===18)break;
     }
    }catch{r.tip.textContent='Введите точное название вручную'}
   };
   r.price.oninput=()=>{r.tip.textContent='';changed()};
   r.on.onchange=()=>{changed();if(both.checked&&r.on.checked)rows.forEach(x=>{x.on.checked=x===r})};
   r.button.onclick=()=>{if(!r.name.value.trim())r.name.focus();else lookup(r)};
 });
 both.onchange=()=>{
   changed();$('#bestPair').disabled=both.checked;
   rows.forEach((r,i)=>{r.on.checked=i<(both.checked?1:2)});
 };
 if(s.demo)$('#example').onclick=()=>{
  changed();
  rows.forEach((r,i)=>{[r.name.value,r.price.value]=examples[i]});
 };
 else $('#fillPrices').onclick=async e=>{
   const b=e.currentTarget;
   const pending=rows.filter(r=>r.name.value.trim()&&!r.price.value.trim());
   if(!pending.length){note.textContent='Укажите название в строке с пустой ценой. Лупа обновляет цену одного предмета.';return}
   b.disabled=true;
   try{for(const r of pending){if(!b.isConnected)break;if(!r.price.value.trim())await lookup(r)}}finally{b.disabled=false}
 };
 $('#bestPair').onclick=async()=>{
  try{
    if(busy.size)throw new Error('Дождитесь цен Steam');
    const items=rows.map(data);
    if(items.some(p=>!p.name||p.price==null))throw new Error('Для сравнения нужны названия и цены всех четырёх вариантов');
    const best=await ui.api('rank',{items});
    if(!note.isConnected||both.checked||JSON.stringify(items)!==JSON.stringify(rows.map(data)))return;
    rows.forEach((r,i)=>r.on.checked=best.includes(i));confirm.checked=false;
    note.textContent='Выбраны позиции '+best.map(i=>i+1).join(' и ')+' · '+rub(best.reduce((sum,i)=>sum+items[i].price,0))+'. Подтвердите их в самой игре.';
  }catch(e){note.textContent=String(e?.message||e)}
 };
}
