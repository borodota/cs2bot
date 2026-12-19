import {setupOnline} from './online.js';
import {createElement, UserRoundPlus, Users,Plus,ChevronRight, Globe,UserRound, Play,X, Pencil, CircleHelp, Trash2, Download, ListOrdered, Cog, Square, History, Archive} from 'lucide';
export const $=s=>document.querySelector(s);
export const all=s=>[...document.querySelectorAll(s)];
export const icon=i=>createElement(i).outerHTML;
export const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export const fmtTime=t=>new Date(t*1000).toLocaleString('ru-RU',{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'});
export const rub=n=>n==null?'Без оценки':(n/100).toLocaleString('ru-RU',{style:'currency',currency:'RUB'});
export const hasDrop=(s,id)=>s.history.some(h=>h.account===id&&s.week<=h.at&&h.at<s.week+604800);

export async function api(op,body={}){
  const payload=JSON.stringify(body);
  if(window.go?.main?.App)return JSON.parse(await window.go.main.App.Call(op,payload));
  if(location.host==='127.0.0.1:32921'){
    const r=await fetch('/demo/'+op,{method:'POST',headers:{'Content-Type':'application/json'},body:payload});
    if(!r.ok)throw new Error((await r.text()).trim());
    return r.json();
  }
  throw new Error('Для работы с аккаунтами откройте DropDesk.exe');
}
const phases={steam:'Запуск Steam',login:'Войдите в Steam',verify:'Проверка SteamID',start:'Запуск CS2',game:'Игра открыта',dm:'В матче DM',loaded:'Карта DM',warmup:'Разминка',over:'Матч окончен',menu:'Главное меню',other:'Другой режим',mismatch:'Другой аккаунт',error:'Ошибка запуска',ended:'Игра закрыта'};
export const nav=`<button data-tab="profiles" class="selected">${icon(Users)}Аккаунты</button><button data-tab="queue">${icon(ListOrdered)}Очередь</button><button data-tab="history">${icon(Archive)}История</button>`;
export const extraNav=`<button data-tab="log">${icon(History)}Журнал</button><button data-tab="settings" title="Настройки" aria-label="Настройки">${icon(Cog)}</button>`;
export const sections=`
<section id="profiles" class="view">
  <div class="heading"><div><h1>Аккаунты</h1><p>Выберите профиль Steam для игры в Deathmatch.</p></div>
    <div class="tools"><button data-op="import">${icon(Download)}Импорт Steam</button><button class="primary" data-op="add">${icon(Plus)}Добавить аккаунт</button></div></div>
  <div class="layout profileLayout">
    <article class="profilesPanel">
      <div class="panelHeader"><h3>${icon(Users)}Мои аккаунты <span class="count" id="profileCount">0</span></h3><span id="steamStatus" class="quiet"></span></div>
      <div id="accountRows" class="listarea"><p>Загружаем список…</p></div>
    </article>
    <aside>
      <article class="tune launchPanel">
        <h3>${icon(Globe)}DM с игроками</h3>
        <div id="selectedName"></div>
        <div id="dmSetup">
          <div class="serverTypes" role="group" aria-label="Способ подключения">
            <button type="button" id="officialDM" aria-pressed="true">Подбор Valve</button>
            <button type="button" id="publicDM" aria-pressed="false">Сообщество</button>
          </div>
          <div id="matchPreferences">
           <label class="line">Группа карт<select id="dmGroup" aria-label="Группа карт">
             <option value="">Как в CS2</option><option value="mg_casualalpha">Альфа</option>
             <option value="mg_casualdelta">Дельта</option><option value="mg_casualsigma">Сигма</option>
             <option value="mg_hostage">Заложники</option><option value="mg_de_cbble">Cobblestone</option>
           </select></label>
           <p id="groupNote"></p>
          </div>
          <div id="serverPreferences" hidden>
           <label class="field">Публичный сервер CS2<input id="serverAddress" placeholder="IPv4:порт" maxlength="64" autocomplete="off" spellcheck="false"></label>
           <button class="subtle" type="button" id="chooseServer">${icon(ListOrdered)}Выбрать из WarmupServer</button>
           <p id="serverDetails"></p>
          </div>
          <div class="checks">
           <label><input id="dmGSI" type="checkbox" checked> Показывать режим и счёт через GSI</label>
           <label title="Имя из списка Steam передаётся параметром -login без пароля и может быть видно в командной строке процесса."><input id="dmHint" type="checkbox" checked> Подсказать Steam имя входа</label>
          </div>
        </div>
        <div id="activeLaunch" aria-live="polite"></div>
        <p id="limitNote"></p>
      </article>
      <article class="note"><h3>${icon(CircleHelp)}<span id="guideTitle"></span></h3><div id="dmGuide"></div></article>
    </aside>
  </div>
</section>
<section class="view" id="queue" hidden></section>
<section class="view" id="history" hidden></section>
<section class="view" id="log" hidden></section>
<section class="view" id="settings" hidden></section>
<dialog id="dialog"><form id="form" autocomplete="off"></form></dialog>`;

export function form(title,content,submit,handler,options={}){
  const dialog=$('#dialog'),f=$('#form');
  if(dialog.open)dialog.close();
  f.innerHTML=`<div class="panelHeader"><h2>${esc(title)}</h2><button class="subtle" type="button" aria-label="Закрыть" id="closeDialog">${icon(X)}</button></div>
    ${content}<p role="alert" class="bad" id="formError"></p>
    <div class="buttons"><button type="button" id="cancelDialog">Отмена</button>
    <button class="${options.danger?'danger':'primary'}" type="submit">${esc(submit)}</button></div>`;
  dialog.classList.toggle('large',!!options.large);
  $('#closeDialog').onclick=$('#cancelDialog').onclick=()=>dialog.close();
  f.onsubmit=async e=>{
    e.preventDefault();
    const b=f.querySelector('[type=submit]');
    if(b.disabled)return;
    b.disabled=true;$('#formError').textContent='';
    try{if(await handler(new FormData(f))!==false&&b.isConnected)dialog.close()}
    catch(err){if(b.isConnected)$('#formError').textContent=String(err?.message||err)}
    finally{b.disabled=false}
  };
  dialog.showModal();
}

export function initDesk(notify,onView){
  const online=setupOnline({$,all,api,esc,form,notify});
  let s,active='profiles',selected='',busy=false,renderKey='',rev=0,inflight=0;
  let ledger;
  const frozen=()=>s?.play?.id&&!['ended','error'].includes(s.play.phase);
  const go=tab=>$('nav [data-tab="'+tab+'"]').click();
  const ui={notify,go,api,update,change,get state(){return s}};
  function update(data){
    s=data;
    for(const key of ['accounts','history','log'])s[key]??=[];
    s.run.skipped??=[];s.play??={};
    if(frozen())selected=s.play.id;
    if(!s.accounts.some(a=>a.id===selected))selected=s.accounts.find(a=>a.id===s.live.id)?.id||s.accounts[0]?.id||'';
    const stamp=JSON.stringify([active,s,selected]);
    if(stamp===renderKey)return;
    renderKey=stamp;
    $('.version').textContent=s.demo?'ДЕМО':'v0.4.0 · ALPHA';
    $('#demoBanner').hidden=!s.demo;
    $('#warning').textContent=s.live.warning;$('#warning').hidden=!s.live.warning;
    if(active==='profiles')drawAccounts();
    else if(ledger)ledger.draw(active);
    if(active==='practice')updatePractice(s);
  }

  async function change(op,data={}){
    const stamp=++rev;
    inflight++;
    try{
      const result=await api(op,data);
      if(stamp===rev)update(result);
      return result;
    }finally{inflight--}
  }

  async function refresh(){
    if(busy||inflight||$('#dialog').open)return;
    try{await change('snapshot')}
    catch(e){$('#warning').hidden=false;$('#warning').textContent=String(e?.message||e)}
  }

  function drawAccounts(){
    const a=s.accounts.find(a=>a.id===selected);
    const playing=frozen(),inQueue=s.run.mode==='running';
    $('#profileCount').textContent=s.accounts.length;
    $('[data-op=import]').disabled=s.demo;
    $('#steamStatus').textContent=s.demo?'Тестовый список':s.live.id?'Steam открыт':s.live.steam?'Ожидается вход':'Steam закрыт';
    $('#selectedName').innerHTML=a?`<div class="picked">${icon(UserRound)}<b>${esc(a.name)}</b></div>`:`<p>Профиль не выбран</p>`;
    $('#accountRows').innerHTML=s.accounts.length?s.accounts.map(p=>`
    <div data-id="${p.id}" class="profileRow ${p.id===selected?'current':''}">
      <button data-op="select" aria-pressed="${p.id===selected}" class="selectAccount">
      <span class="avatar">${esc([...p.name][0].toUpperCase())}</span>
      <span class="name"><b>${esc(p.name)}</b><small>${p.id}</small></span></button>
      <span class="pill ${p.id===s.live.id?'green':''}">${p.id===s.play.id&&playing?phases[s.play.phase]:p.id===s.live.id?'В Steam':hasDrop(s,p.id)?'Дроп получен':'В списке'}</span>
      <button data-op="edit" title="Изменить" class="subtle" aria-label="Изменить ${esc(p.name)}">${icon(Pencil)}</button>
      <button data-op="play" class="playOne ${p.id===selected?'primary':''}" ${(playing||s.demo||inQueue)?'disabled':''}>${icon(Play)}${s.live.gamePID&&!s.demo?'Следить':'Играть'}</button>
    </div>`).join(''):`
    <div class="empty"><div class="emptyIcon">${icon(UserRoundPlus)}</div><h2>Добавьте первый аккаунт</h2>
      <p>Импортируйте сохранённые профили из Steam или укажите SteamID64 и псевдоним вручную.</p>
      <button data-op="add" class="primary">${icon(Plus)}Добавить аккаунт</button>
      <button data-op="openSteam" class="subtle">Открыть Steam ${icon(ChevronRight)}</button>
    </div>`;
    const q=s.play, tel=s.live.telemetry, stats=q.gsi&&q.phase==='dm'&&tel?.id===q.id&&q.id===s.live.id&&tel?.stats;
    const watch=!!s.live.gamePID&&!s.demo;
    online.lock(!!playing||watch||inQueue,s.demo);
    const activity=stats?`<div class="matchStats">${[['Убийства',stats.kills],['Смерти',stats.deaths],['Помощь',stats.assists],['Очки',stats.score]].map(([k,v])=>`<span><b>${v}</b>${k}</span>`).join('')}</div>`:'';
    const name=esc(s.accounts.find(p=>p.id===q.id)?.name||'');
    const beforeLaunch=['steam','verify','login'].includes(q.phase);
    const details=q.id?`<div class="playState ${q.phase==='error'?'failed':''}"><strong>${esc(phases[q.phase])} · ${name}</strong><p>${esc(q.note)}</p>${activity}</div>`:'';
    $('#activeLaunch').innerHTML=details+(playing?`
      <button class="wide" data-op="cancelPlay">${icon(Square)}${beforeLaunch?'Отменить запуск':'Закончить наблюдение'}</button>`:`
      ${watch?'<p>CS2 уже открыта. Для нового запуска закройте игру. Открытый матч можно отслеживать через установленный GSI.</p>':''}
      <button class="primary wide" data-op="play" ${a&&!s.demo?'':'disabled'}>${icon(Play)}${watch?'Следить за CS2':s.demo?'Запуск отключён в демо':'Играть в CS2'}</button>`);
    if(inQueue)$('#activeLaunch').innerHTML='<p>Очередь уже запущена. Для отдельного запуска поставьте её на паузу.</p><button class="wide" data-go="queue">Открыть очередь</button>';
    $('#dmGuide').closest('article').hidden=!!(inQueue||watch && (!playing||q.watch||['dm','over','loaded','warmup'].includes(q.phase)));
    if(!playing&&!watch&&!s.demo&&!s.live.gameDir&&!inQueue)$('#activeLaunch').innerHTML+='<button data-go="settings" class="subtle wide">Указать папку CS2 для GSI</button>';
  }
  function updatePractice(s){
    const info=$('#profileInfo');
    if(info)info.textContent=s.live.bots?'Scout установлен · ботов '+s.live.bots:'Профиль пока не найден в выбранной папке';
  }
  async function play(id){
    if(!id||s.demo)return;
    selected=id;renderKey='';update(s);
    if(s.live.gamePID){
      await change('play',{id,watch:true});
      return;
    }
    const request=online.request(id);
    if(request.gsi&&!s.live.gameDir){
      const gameDir=await window.go.main.App.ChooseDir(true);
      if(!gameDir){notify('Для запуска без выбора папки снимите флажок GSI');return}
      await change('settings',{settings:{...s.settings,gameDir}});
    }
    await change('play',request);
  }

  function add(){
    form('Добавить аккаунт',`<p>Используйте публичный SteamID64. Пароль и Steam Guard вводятся только в Steam.</p>
      <label class="field">Псевдоним<input name="name" required maxlength="64" placeholder="Например, Основной" autofocus></label>
      <label class="field">SteamID64 или ссылка с числовым ID<input name="id" required maxlength="120" placeholder="76561198…"></label>
      ${s.live.id?`<button type="button" class="subtle" id="useActive">Использовать активный SteamID ${s.live.id}</button>`:''}
      <p>Если профиль уже сохранён в Steam, можно закрыть это окно и нажать «Импорт Steam».</p>`,'Добавить',async f=>{
        const id=f.get('id').trim().replace(/^https:\/\/steamcommunity\.com\/profiles\/(\d{17})\/?$/i,'$1');
        selected=id;
        await change('add',{id,name:f.get('name').trim()});notify('Аккаунт добавлен');
      });
    if($('#useActive'))$('#useActive').onclick=()=>$('#form [name=id]').value=s.live.id;
  }
  function edit(p){
    form('Настройки аккаунта',`<p>SteamID64 · ${p.id}</p><label class="field">Псевдоним<input required maxlength="64" name="name" value="${esc(p.name)}"></label>
    <button type="button" class="subtle bad wide" id="deleteAccount">${icon(Trash2)}Убрать из списка</button>`,'Сохранить',async f=>{await change('rename',{id:p.id,name:f.get('name')})});
    $('#deleteAccount').onclick=()=>form('Убрать аккаунт?',`<p>Профиль «${esc(p.name)}» исчезнет из списка DropDesk. Данные в Steam и история дропов сохранятся.</p>`,'Убрать',async()=>{await change('remove',{id:p.id,confirm:true})},{danger:true});
  }
  $('#profiles').addEventListener('click',async e=>{
    const button=e.target.closest('button');
    if(!button||busy||button.disabled)return;
    if(button.dataset.go){go(button.dataset.go);return}
    if(!s)return;
    const id=button.closest('[data-id]')?.dataset.id||selected;
    const op=button.dataset.op;
    if(!op)return;
    busy=true;
    try{
      if(op==='select'){if(!frozen()){selected=id;update(s)}}
      if(op==='add')add();
      if(op==='edit')edit(s.accounts.find(p=>p.id===id));
      if(op==='play')await play(id);
      if(op==='import'){
        const before=s.accounts.length;
        await change('import');notify('Добавлено аккаунтов — '+(s.accounts.length-before));
      }
      if(op==='cancelPlay'||op==='openSteam')await change(op);
    }catch(err){notify(String(err.message||err))}
    finally{busy=false}
  });
  const switchTab=async tab=>{
    active=tab;onView(tab);renderKey='';
    if(!['profiles','arena','practice'].includes(tab)&&!ledger){
      ledger=(await import('./ledger.js')).attach(ui);
    }
    if(s)update(s);
    if(tab!=='arena')await refresh();
  };
  setInterval(()=>{if(!document.hidden&&!['arena','settings','history'].includes(active))refresh()},1800);
  refresh();
  return {switchTab,refresh};
}
