import {createElement, SlidersHorizontal, FolderOpen, Radio, MessageCircle, RefreshCw, ShieldCheck, Save, ClipboardList, Users, Play, Pause, Square, ArrowDown, ArrowUp, Gift, SkipForward, ListOrdered, Wallet, Download, Calendar, Tag, ChevronRight, X, Trash2} from 'lucide';
import { $, all, icon, esc, fmtTime, rub, hasDrop, form } from './profiles.js';

export function attach(ui){
 const {notify,change,go}=ui;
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
     </article></aside>
     <aside><article>
       <h3>${icon(ShieldCheck)}Запуск выбранного профиля</h3>
       <p>«Играть» сверяет SteamID с активным пользователем Steam и ждёт входа до 10 минут. Если уже открыт другой профиль, переключитесь в Steam. Пароли и maFile приложение не запрашивает.</p>
       <p>При запуске закрытого клиента подсказка имени входа передаётся параметром -login. Её можно снять в параметрах DM. Имя может быть видно в командной строке процесса.</p>
      </article>
      <article><h3>${icon(ClipboardList)}Сведения</h3>
       <p>Версия 0.3.1 · Windows x64</p><p>Данные хранятся в %LOCALAPPDATA%\\DropDesk. В режиме «Демо» учёт ведётся только в памяти.</p>
      </article></aside>
    </div></form>`;
  for(const btn of all('[data-dir]')){
    btn.disabled=s.demo;
    btn.onclick=safe(async()=>{const name=btn.dataset.dir;const dir=await window.go.main.App.ChooseDir(name==='gameDir');if(dir)$('#preferences [name='+name+']').value=dir});
  }
  $('#preferences').onsubmit=safe(async e=>{
    e.preventDefault();
    const f=new FormData(e.target);
    const settings={...cfg,steamDir:f.get('steamDir').trim(),gameDir:f.get('gameDir').trim()};
    await change('settings',{settings});notify('Настройки сохранены');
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
 return {draw(page){if(page==='settings')settings(ui.state);if(page==='log')log(ui.state)}};
}
