import { ListOrdered,ArrowDown,ArrowUp,Play,Pause,Square,SkipForward,Gift,Check,ChartNoAxesColumn,Wallet,Archive,Download,Trash2,Settings2 } from 'lucide';
import { $, icon, esc, form, rub, fmtTime, hasDrop } from './profiles.js';
import { readMoney,displayMoney } from './amounts.js';
import { claim,mark,progress } from './claims.js';

const disabled=flag=>flag?'disabled':'';
const runStatus={idle:'Остановлена',paused:'Пауза',running:'Запущена',done:'Завершена'};
const liveStatus={
 steam:'Открываем Steam',login:'Выберите текущий аккаунт в Steam',othergame:'Закройте CS2 другого профиля и смените пользователя в Steam',
 verified:'SteamID совпадает',starting:'Ожидаем запуск CS2',waiting:'Игра открыта. Нет свежих данных GSI',
 menu:'В CS2 откройте «Подбор матча» → «Бой насмерть» и нажмите «Начать»',
 mismatch:'Игра передаёт другой SteamID',loading:'Загрузка',loaded:'Карта DM загружена',
 dm:'В матче Deathmatch',over:'Матч окончен. Проверьте опыт и награды',other:'Другой игровой режим',check:'Проверяем состояние игры'
};
const block=(title,body,hint)=>`<article class="numberCard"><small>${title}</small><b>${body}</b><p>${hint}</p></article>`;
const inWeek=(s,t)=>t>=s.week&&t<s.week+604800;
const badge=(label,kind='')=>`<span class="pill ${kind}">${esc(label)}</span>`;
const btn=(op,text,symbol,off=false,style='',label='')=>`<button data-act="${op}" ${disabled(off)} class="${style}" ${label?`title="${esc(label)}" aria-label="${esc(label)}"`:''}>${symbol?icon(symbol):''}${text}</button>`;

export function book(ui){
 const {change,notify,go}=ui;
 let weekly=false,historySize=50,mutating=false;
 function queue(s){
  const w=s.weekly,r=s.run,playing=s.play?.id&&!['ended','error'].includes(s.play.phase);
  const a=s.accounts.find(p=>p.id===r.current),l=s.live,run=r.mode==='running',paused=r.mode==='paused';
  const hint=paused?r.reason:s.demo?'Демо без запуска Steam':liveStatus[l.phase]||'Проверяем Steam и CS2';
  const done=!!w.enabled&&w.enabled===w.finished;
  $('#queue').innerHTML=`
  <div class="heading"><div><h1>Очередь</h1><p>Учётная неделя с ${fmtTime(s.week)} до ${fmtTime(s.week+604800)} по местному времени</p></div>
   <div class="tools">${btn('start',paused?'Продолжить':'Старт',Play,run||playing||!w.enabled||done,'primary')}${btn('pause','Пауза',Pause,!run)}${btn('stop','Стоп',Square,r.mode==='idle')}</div>
  </div>
  <div class="layout profileLayout">
   <article class="profilesPanel">
    <div class="panelHeader"><h3>${icon(ListOrdered)}Порядок аккаунтов</h3>${badge(runStatus[r.mode],run?'green':'')}</div>
    <div class="listarea">${s.accounts.map((p,i)=>{
      const claimed=hasDrop(s,p.id),active=p.id===r.current,skipped=r.skipped.includes(p.id);
      const label=claimed?'Получен':active?'Текущий':!p.enabled?'Исключён':skipped?'Отложен':p.readyAt?'Доступен':'Ожидает';
      return `<div class="queueRow ${active?'current':''}" data-key="${p.id}">
       <div class="tools order"><input type="checkbox" class="enabled" aria-label="Включить ${esc(p.name)} в очередь" ${p.enabled?'checked':''} ${disabled(active)}>
        <span class="positions">${btn('up','',ArrowUp,i===0,'subtle','Переместить выше')}${btn('down','',ArrowDown,i===s.accounts.length-1,'subtle','Переместить ниже')}</span></div>
       <div class="qname"><b class="truncate" title="${esc(p.name)} · ${p.id}">${esc(p.name)}</b>
       <small>${claimed?'До новой недели':p.updated?p.xp.toLocaleString('ru-RU')+' / 5 000 XP':'Опыт не указан'}</small>
       <progress max="5000" value="${claimed?5000:p.xp}"></progress></div>
       ${badge(label,claimed||active||p.readyAt?'green':'')}
       <div class="tools qactions">${claimed?btn('history','История',Archive):btn('xp','XP',null,false,'','Изменить опыт')+btn('items','Дроп',Gift,false,'','Сравнить или записать предметы')+btn('mark','',Check,false,'subtle','Уже получен без записи предметов')}</div>
      </div>`;
    }).join('')||`<div class="empty"><p>Добавьте аккаунт, чтобы настроить порядок.</p>${btn('profiles','Добавить аккаунт',null,false,'primary')}</div>`}</div>
   </article>
   <aside>
    <article class="queueSummary"><h3>${icon(Gift)}Дроп за неделю</h3>
     <div class="line"><strong>${w.finished} из ${w.enabled}</strong><span>${w.enabled?Math.round(w.finished/w.enabled*100):0}%</span></div>
     <progress max="${w.enabled||1}" value="${w.finished}"></progress>
     <p>Ожидают ${w.pending} · Отложено ${r.skipped.length}</p>
    </article>
    ${a?`<article class="queueCurrent" data-key="${a.id}">
     <h3 class="green truncate">${esc(a.name)}</h3><p>${esc(hint)}</p>
     ${run&&l.telemetry?.id===a.id&&l.telemetry.map?`<p>${esc(l.telemetry.map)} · ${esc(l.telemetry.mode)}</p>`:''}
     ${run&&!s.demo&&!s.settings.autoLaunch&&!l.gamePID?btn(l.id===a.id?'openGame':'openSteam',l.id===a.id?'Запустить CS2':'Открыть Steam',Play,l.phase==='starting','wide'):''}
     <div class="tools space wrap">${btn('items','Предметы',Gift,false,'primary')}${btn('skip','Отложить',SkipForward,!run)}</div>
     ${btn('mark','Уже получил',Check,false,'subtle wide')}
    </article>`:''}
    <article class="note"><h3>${icon(Settings2)}Как работает очередь</h3>
     <p>${playing?'На вкладке «Аккаунты» завершите наблюдение перед стартом очереди.':s.demo?'Тестовый порядок. Данные не сохраняются.':s.settings.autoLaunch?'После старта программа откроет Steam и запросит CS2 при совпадении SteamID. Поиск матча и игра остаются за вами.':'Запускайте Steam и CS2 вручную. Очередь отслеживает текущий профиль.'}</p>
     <p>Смена аккаунта проходит в Steam. После подтверждения дропа очередь перейдёт дальше. Отложенные профили вернутся при новом старте.</p>
     ${btn('settings','Настроить очередь',null,false,'subtle')}
    </article>
   </aside>
  </div>`;
 }
 function history(s){
  const w=weekly?s.weekly:s.total,all=s.history.slice().reverse().filter(h=>!weekly||inWeek(s,h.at)||(h.items||[]).some(i=>i.soldAt&&inWeek(s,i.soldAt)));
  $('#history').innerHTML=`
    <div class="heading"><div><h1>История</h1><p>Суммы в рублях. Выручка учитывается на дату продажи.</p></div>
     <div class="tools"><select id="bookPeriod" aria-label="Период истории"><option value="all">Всё время</option><option value="week" ${weekly?'selected':''}>За неделю</option></select>
     ${btn('export','Весь CSV',Download,!window.go?.main?.App?.Export||!s.history.length)}</div></div>
    <div class="numbers">
      ${block('Дропы',w.drops,'Записано предметов — '+w.items)}
      ${block('Оценка при получении',rub(w.estimate),'Без оценки — '+w.unknown)}
      ${block('Выручка после комиссии',rub(w.revenue),'Отмечено продаж — '+w.soldCount)}
    </div>
    <article class="records">
     ${all.slice(0,historySize).map(h=>`<section class="record" data-drop="${h.id}">
      <div class="panelHeader"><h3 class="truncate">${esc(h.alias)} ${h.both?badge('Обе ячейки'):''}</h3>
        <div class="tools"><span class="quiet">${esc(fmtTime(h.at))}${weekly&&!inWeek(s,h.at)?' · продажа на этой неделе':''}</span>${btn('undo','',Trash2,false,'subtle','Отменить запись')}</div></div>
      ${(h.items||[]).map((p,i)=>`<div class="soldItem" data-index="${i}"><span>${esc(p.name)}</span><strong>${rub(p.price)}</strong>
       ${btn('sale',p.sold==null?'Учесть продажу':rub(p.sold)+' · '+fmtTime(p.soldAt),Wallet,false,p.sold==null?'':'green','Указать поступление после комиссии')}</div>`).join('')||'<p>Уже получен · состав не указан</p>'}
     </section>`).join('')||`<div class="empty"><h2>Записей пока нет</h2><p>Укажите полученные предметы в очереди.</p>${btn('queue','К очереди',ListOrdered,false,'primary')}</div>`}
     ${historySize<all.length?btn('more','Показать ещё',null,false,'wide'):''}
    </article>`;
  $('#bookPeriod').onchange=e=>{weekly=e.target.value==='week';historySize=50;history(s)};
 }
 async function perform(e){
  const b=e.target.closest('button[data-act]');
  const op=b?.dataset.act;
  if(!op||b.disabled||mutating)return;
  mutating=true;
  const s=ui.state,id=b.closest('[data-key]')?.dataset.key;
  const index=s.accounts.findIndex(p=>p.id===id),a=s.accounts[index];
  try{
   if(['profiles','settings','history','queue'].includes(op)){go(op);return}
   if(['start','pause','stop','openGame','openSteam'].includes(op)){await change(op);return}
   if(op==='skip'){await change(op,{id});return}
   if(['up','down'].includes(op)){await change('move',{id,position:index+(op==='up'?-1:1)});return}
   if(op==='xp')return progress(ui,a);
   if(op==='items')return claim(ui,a);
   if(op==='mark')return mark(ui,a);
   if(op==='export'){if(await window.go.main.App.Export())notify('История выгружена в CSV');return}
   if(op==='more'){historySize+=50;history(s);return}
   const dropID=Number(b.closest('[data-drop]')?.dataset.drop);
   const drop=s.history.find(h=>h.id===dropID);
   if(op==='undo'){
    form('Отменить запись?',`<p>Будут удалены запись о дропе «${esc(drop.alias)}» и связанные отметки продаж. Изменения касаются только локальной истории.</p>`,'Отменить запись',()=>change('undo',{dropID,confirm:true}),{danger:true});
   }
   if(op==='sale'){
    const position=Number(b.closest('[data-index]').dataset.index),p=drop.items[position];
    form('Продажа',`<p>${esc(p.name)}</p><label class="field">Поступило на баланс Steam после комиссии, ₽<input name="amount" inputmode="decimal" maxlength="16" ${p.sold==null?'required':''} value="${displayMoney(p.sold)}" autofocus></label>
     <p>${p.sold==null?'Укажите фактическую сумму. Это локальная запись о продаже.':'Для отмены отметки оставьте поле пустым.'}</p>`,'Сохранить',f=>change('sale',{dropID,position,amount:readMoney(f.get('amount'))}));
   }
  }catch(err){notify(String(err.message||err))}
  finally{mutating=false}
 }
 $('#queue').onclick=$('#history').onclick=perform;
 $('#queue').onchange=async e=>{
  if(!e.target.matches('.enabled'))return;
  const id=e.target.closest('[data-key]').dataset.key;
  try{await change('enable',{id,enabled:e.target.checked})}
  catch(err){queue(ui.state);notify(String(err.message||err))}
 };
 return {queue,history};
}
