import {book} from './book.js';
import {createElement, SlidersHorizontal, FolderOpen, Radio, MessageCircle, RefreshCw, ShieldCheck, Save, ClipboardList, Users, Play, Pause, Square, ArrowDown, ArrowUp, Gift, SkipForward, ListOrdered, Wallet, Download, Calendar, Tag, ChevronRight, X, Trash2} from 'lucide';
import { $, all, icon, esc, fmtTime, rub, hasDrop, form } from './profiles.js';

export function attach(ui){
 const {notify,change}=ui;
 const pages=book(ui);
 const checked=v=>v?'checked':'';
 const disabled=v=>v?'disabled':'';
 const formats=['Воскресенье','Понедельник','Вторник','Среда','Четверг','Пятница','Суббота'];
 const safe=fn=>async e=>{try{await fn(e)}catch(e){notify(String(e.message||e))}};
 const inputLine=(name,label,placeholder,initial)=>`<label class="field">${label}<span class="tools"><input type="text" name="${name}" placeholder="${esc(placeholder||'Автоопределение')}" value="${esc(initial)}"><button type="button" class="choose" aria-label="Обзор — ${label}" data-dir="${name}">${icon(FolderOpen)}</button></span></label>`;
 function settings(s){
  const cfg=s.settings,l=s.live;
  $('#settings').innerHTML=`<form id="preferences" autocomplete="off">
    <div class="heading"><div><h1>Настройки</h1><p>Папки и параметры текущего пользователя Windows</p></div>
    <div class="tools">${s.demo?'':'<button id="demo" type="button">Открыть демо</button>'}<button type="submit" class="primary">${icon(Save)}Сохранить</button></div></div>
    <div class="twoCol">
     <aside><article>
      <h3>${icon(FolderOpen)}Steam и Counter-Strike 2</h3>
      ${inputLine('steamDir','Папка Steam',l.steamDir,cfg.steamDir)}
      ${inputLine('gameDir','Папка CS2, содержащая game',l.gameDir,cfg.gameDir)}
      <p>Оставьте поля пустыми для автоопределения. После ручного выбора нажмите «Сохранить».</p>
     </article><article>
      <h3>${icon(Radio)}Game State Integration</h3>
      <p>${s.demo?'Отключено в деморежиме':l.listening?'Приёмник активен на 127.0.0.1:37831':'Порт недоступен'}</p>
      <p>${l.gsi?'Файл конфигурации установлен':'Файл DropDesk не установлен'}. После изменения перезапустите CS2.</p>
      <div class="tools"><button id="gsi" type="button" ${disabled(s.demo)}>${l.gsi?'Удалить конфигурацию':'Установить GSI'}</button><button type="button" id="scan" title="Проверить" ${disabled(s.demo)}>${icon(RefreshCw)}</button></div>
     </article>
      <article><h3>${icon(ListOrdered)}Очередь и учётная неделя</h3>
       <label class="check space"><input name="autoLaunch" type="checkbox" ${checked(cfg.autoLaunch)} ${disabled(s.demo)}> Открывать Steam и CS2 при старте очереди</label>
       <label class="check space"><input name="autoClose" type="checkbox" ${checked(cfg.autoClose)} ${disabled(s.demo)}> Закрывать CS2 после записи предметов в очереди</label>
       <p>Закрытие применяется только в главном меню с совпадающим SteamID по данным GSI.</p>
       <div class="serverFilter"><label class="field">День смены недели<select name="weekday">${formats.map((v,i)=>`<option value="${i}" ${i===cfg.weekday?'selected':''}>${v}</option>`).join('')}</select></label>
       <label class="field">Время в UTC<select name="hourUTC">${Array.from({length:24},(_,i)=>`<option value="${i}" ${i===cfg.hourUTC?'selected':''}>${String(i).padStart(2,'0')}:00</option>`).join('')}</select></label></div>
       <p>Это граница локального учёта. Изменение начала недели может сбросить очередь. История сохранится.</p>
      </article>
     </aside>
     <aside>
      <article><h3>${icon(MessageCircle)}Telegram</h3>
       <fieldset class="telegram" ${disabled(s.demo)}>
        <label class="check space"><input name="telegram" type="checkbox" ${checked(cfg.telegram)}> Отправлять уведомления</label>
        <label class="field">Chat ID<input name="chatID" value="${esc(cfg.chatID)}" placeholder="Числовой ID беседы" maxlength="24"></label>
        <label class="field">Токен бота<input name="token" autocomplete="new-password" type="password" maxlength="130" placeholder="${s.hasToken?'Сохранён в DPAPI. Оставьте пустым':'Токен от BotFather'}"></label>
        ${s.hasToken?`<label class="check space"><input name="forget" type="checkbox"> Удалить токен при сохранении</label>`:''}
        <p>После сохранения отправляются сообщения о дропах, завершении очереди и проблемах с игрой. В сообщении могут быть псевдоним, названия предметов и цены.</p>
        <button id="testTelegram" class="space" type="button" ${disabled(!s.hasToken||!cfg.chatID)}>Отправить тест в сохранённый чат</button>
       </fieldset>
      </article>
      <article>

       <h3>${icon(ShieldCheck)}Запуск выбранного профиля</h3>
       <p>«Играть» сверяет SteamID с активным пользователем Steam и ждёт входа до 10 минут. Если уже открыт другой профиль, переключитесь в Steam. Пароли и maFile приложение не запрашивает.</p>
       <p>При запуске закрытого клиента подсказка имени входа передаётся параметром -login. Её можно снять в параметрах DM. Имя может быть видно в командной строке процесса.</p>
      </article>
      <article><h3>${icon(ClipboardList)}Сведения</h3>
       <p>Версия 0.4.0 · Windows x64</p><p>Данные хранятся в %LOCALAPPDATA%\\DropDesk. В режиме «Демо» учёт ведётся только в памяти.</p>
      </article></aside>
    </div></form>`;
  for(const btn of all('[data-dir]')){
    btn.disabled=s.demo;
    btn.onclick=safe(async()=>{const name=btn.dataset.dir;const dir=await window.go.main.App.ChooseDir(name==='gameDir');if(dir){$('#preferences [name='+name+']').value=dir;$('#preferences').dispatchEvent(new Event('input'))}});
  }
  $('#preferences').onsubmit=safe(async e=>{
    e.preventDefault();
    const f=new FormData(e.target);
    const settings={...cfg,chatID:f.get('chatID')?.trim()||'',telegram:f.has('telegram')&&!f.has('forget'),
      weekday:Number(f.get('weekday')),hourUTC:Number(f.get('hourUTC')),autoLaunch:f.has('autoLaunch'),autoClose:f.has('autoClose'),steamDir:f.get('steamDir').trim(),gameDir:f.get('gameDir').trim()};
    const token=f.get('token')?.trim()||'';
    await change('settings',{settings,token,forget:f.has('forget')});
    if($('#preferences')===e.target)e.target.elements.token.value='';
    notify('Настройки сохранены');
  });
  const prefs=$('#preferences');
  const messageTest=$('#testTelegram');
  prefs.oninput=()=>{
    messageTest.disabled=true;
    messageTest.title='Сначала сохраните изменения';
    $('#scan').disabled=$('#gsi').disabled=true;
  };
  if(prefs.elements.forget)prefs.elements.forget.onchange=e=>{
   const forget=e.target.checked;
   if(forget){prefs.elements.token.value='';prefs.elements.telegram.checked=false}
   prefs.elements.token.disabled=prefs.elements.telegram.disabled=forget;
  };
  messageTest.onclick=safe(async()=>{
   messageTest.disabled=true;
   try{await ui.api('telegramTest');notify('Тестовое сообщение отправлено')}
   finally{messageTest.disabled=false}
  });
  if($('#demo'))$('#demo').onclick=safe(()=>window.go.main.App.OpenDemo());
  $('#gsi').onclick=safe(async()=>{await change(l.gsi?'gsiRemove':'gsiInstall');notify('Конфигурация обновлена. Перезапустите CS2')});
  $('#scan').onclick=safe(async()=>{await change('scan');notify('Проверка завершена')});
 }
 let logErrors=false;
 function log(s){
  $('#log').innerHTML=`<div class="heading"><div><h1>Журнал</h1><p>События и ошибки • последние 600 записей</p></div><label class="check"><input type="checkbox" id="errorsOnly" ${checked(logErrors)}>Ошибки и предупреждения</label></div>
   <article class="logs">${s.log.slice().reverse().filter(e=>!logErrors||['warn','error'].includes(e.kind)).map(e=>`<div class="entry"><time>${esc(fmtTime(e.at))}</time><span class="pill ${e.kind}">${({warn:'Внимание',info:'Событие',error:'Ошибка',ok:'Готово'})[e.kind]}</span><span>${esc(e.text)}</span></div>`).join('')||'<p class="empty">Событий пока нет.</p>'}</article>`;
  $('#errorsOnly').onchange=e=>{logErrors=e.target.checked;log(s)};
 }
 return {draw(page){if(page==='settings')settings(ui.state);if(page==='log')log(ui.state);if(page==='queue'||page==='history')pages[page](ui.state)}};
}
