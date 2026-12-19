import {initDesk,nav,extraNav,sections} from './profiles.js';
import {Arena, HZ, MAG} from './arena.js';
import {Tactical} from './map.js';
import {createElement, Crosshair, Settings2, Radar, Gamepad2, Play, Pause, Square, Timer, RotateCcw, Activity, Box, ScanEye, Download, Trash2} from 'lucide';

const $=s=>document.querySelector(s);
const icon=i=>createElement(i).outerHTML;
const stateNames={patrol:'Патруль',check:'Проверка сигнала',duel:'Атака',aim:'Наведение',down:'Возрождение',cover:'Укрытие',reload:'Перезарядка'};
let mode='ready',game=new Arena(),speed=1,last=0,partial=0,seed=7123;
let toastTimer, pov, camera=false;
function notify(note){
  clearTimeout(toastTimer);$('#toast').textContent=note;$('#toast').hidden=false;
  toastTimer=setTimeout(()=>$('#toast').hidden=true,4400);
}
$('#app').innerHTML=`
<header><div class="brand"><b>${icon(Crosshair)}</b>DropDesk</div>
<nav>${nav}<button data-tab="arena">${icon(Radar)}Полигон</button><button data-tab="practice">${icon(Gamepad2)}Тренировка CS2</button>${extraNav}</nav>
<small class="version">v0.4.0 · ALPHA</small></header>
<div id="demoBanner" hidden>Деморежим учёта · вымышленные профили и цены · без сохранения и запуска Steam</div>
<div id="warning" role="alert" hidden></div>
${sections}
<section id="arena" class="view" hidden>
  <div class="heading"><div><h1>Бой насмерть</h1><p>Автономная симуляция в приложении • без подключения к CS2</p></div>
  <span class="badge" id="phase">Готов к запуску</span></div>
  <div class="layout">
    <article class="scene">
      <div class="toolbar">
      <select id="map" aria-label="Карта"><option value="0">Терминал 07</option><option value="1">Склад 12</option></select>
      <span class="clock">${icon(Timer)}<b id="timer">02:00</b></span>
      <div class="views"><button id="scheme" class="selected" aria-pressed="true">Схема</button><button id="camera" aria-pressed="false">От 1-го лица</button></div></div>
      <div class="stage"><canvas id="mapView" aria-label="Полигон с ботами, стенами и маршрутом Scout"></canvas>
      <canvas id="pov" hidden aria-label="Вид от лица Scout"></canvas>
      <div id="overlay" hidden><div id="reticle"></div><span id="revive"></span><div id="feed"></div></div></div>
      <div class="controls"><button id="play" class="primary">${icon(Play)}Старт</button><button id="pause">${icon(Pause)}Пауза</button>
      <button id="stop">${icon(Square)}Стоп</button><span class="flex"></span><select id="speed" aria-label="Скорость"><option value="0.5">0,5×</option><option selected value="1">1×</option><option value="2">2×</option><option value="4">4×</option></select>
      <button id="replay" title="Повторить сначала" aria-label="Повторить сначала">${icon(RotateCcw)}</button></div>
    </article>
    <aside>
      <article class="pilot">
        <div class="pilotName"><b class="face">${icon(ScanEye)}</b><div><h2>Scout</h2><p id="action">Патруль</p></div><strong id="hp"></strong></div>
        <div class="meter"><div id="hpFill"></div></div>
        <div class="stats"><div><span>Фраги</span><b id="kills">0</b></div><div><span>Смерти</span><b id="deaths">0</b></div><div><span>Точность</span><b id="accuracy">—</b></div></div>
        <div class="line"><span>Цель</span><b id="target"></b></div>
        <div class="line"><span>Магазин</span><b id="rounds"></b></div>
      </article>
      <article class="tune"><h3>${icon(Settings2)}Параметры боя</h3>
        <label class="line">Навык Scout <output id="skillValue">82%</output></label>
        <input aria-label="Навык Scout" type="range" min="10" max="100" step="1" value="82" id="skill">
        <label class="line">Стиль<select id="style"><option value="0">Обход</option><option selected value="1">Баланс</option><option value="2">Натиск</option></select></label>
        <label class="line">Бойцов<select id="count"><option>4</option><option selected>6</option><option>8</option><option>10</option></select></label>
        <label class="line">Время<select id="duration"><option value="60">1 мин</option><option selected value="120">2 мин</option><option value="300">5 мин</option></select></label>
      </article>
    </aside>
  </div>
  <article class="score"><h3>${icon(Activity)}Результаты боя</h3><div id="standings"></div><div class="line summary"><span id="matchStats"></span><label class="route"><input id="route" type="checkbox" checked> Показывать маршрут на схеме</label></div></article>
</section>
<section id="practice" class="view" hidden>
  <div class="heading"><div><h1>Тренировка CS2</h1><p>Локальный сервер • без подбора игроков и начисления XP</p></div></div>
  <div class="layout">
  <article class="setup"><h2>Запуск Scout на карте CS2</h2>
  <p>Профиль управляет серверными ботами. Персонаж аккаунта остаётся под вашим управлением.</p>
  <ol>
  <li>Закройте CS2 и нажмите «Установить Scout». Выберите папку <b>Counter-Strike Global Offensive</b> с подпапкой <b>game</b>.</li>
  <li>Запустите CS2. Из главного меню в консоли разработчика выполните
  <code>game_type 1; game_mode 2; sv_lan 1; map de_dust2</code></li>
  <li>После загрузки карты выполните <code>exec dropdesk_dm</code></li>
  <li>Перейдите в наблюдение. Проверьте путь командой <b>mp_bot_ai_bt</b> и ошибки в консоли. Чтобы сравнить со стандартными ботами, используйте <b>exec dropdesk_stock</b>.</li>
  </ol><p>Экспериментальная функция. Игра может отклонить внешний файл KV3. Не отключайте античит или проверку файлов.</p>
  </article>
  <article class="tune"><h3>${icon(Box)}Профиль CS2</h3><p id="profileInfo"></p>
  <label class="line">Боты<select id="bots"><option>4</option><option>6</option><option selected>8</option><option>10</option><option>12</option><option>14</option></select></label>
  <label class="line">Сложность<select id="level"><option value="0">Легко</option><option value="1">Обычно</option><option value="2">Сложно</option><option value="3" selected>Эксперт</option></select></label>
  <button id="install" class="primary wide">${icon(Download)}Установить Scout</button><button id="localStart" class="wide">${icon(Play)}Запустить Dust II</button><button id="remove" class="wide">${icon(Trash2)}Удалить файлы Scout</button>
  </article></div>
</section>`;
const mapView=new Tactical($('#mapView'));
const controls=['#map','#count','#duration','#style','#skill'];
const number=id=>Number($(id).value);
function reset(){
  game=new Arena({seed,count:number('#count'),map:number('#map'),skill:number('#skill')/100,style:number('#style'),seconds:number('#duration')});
  partial=0;setMode('ready');
}
function setMode(m){
  mode=m;last=performance.now();
  const live=mode==='live',started=live||mode==='paused';
  $('#play').disabled=live;$('#pause').disabled=!live;$('#stop').disabled=!started;
  $('#play').innerHTML=icon(Play)+(mode==='paused'?'Продолжить':mode==='finished'?'Новый бой':'Старт');
  $('#phase').textContent=({ready:'Готов к запуску',live:'Идёт бой',paused:'Пауза',finished:'Бой завершён',stopped:'Остановлен'})[mode];
  for(const id of controls)$(id).disabled=started;
  draw();
}
function text(id,v){const el=$(id);if(el.textContent!==String(v))el.textContent=v}
function fmt(m){return String(m).padStart(2,'0')}
function draw(){
  if(camera&&pov){
    pov.draw(game);
    const a=game.hero,overlay=$('#overlay');
    overlay.style.boxShadow=a.wound>0?'inset 0 0 85px #df2a2699':'none';
    $('#reticle').hidden=!a.hp;
    $('#reticle').classList.toggle('hit',a.hitMarker>0);
    text('#revive',a.hp?'':'Возрождение через '+Math.ceil(a.respawn)+' с');
    const feed=game.events.filter(e=>game.frame-e.at<3.2*HZ).slice(0,3).map(e=>game.players[e.by].name+'  ›  '+game.players[e.who].name).join('\n');
    text('#feed',feed);
  }else mapView.draw(game,$('#route').checked);
  text('#matchStats',Math.round(game.hero.metres)+' м   ·   '+game.hero.shots+' выстр.   ·   Лучшая серия — '+game.hero.best);

  const a=game.hero,remaining=Math.ceil((game.limit-game.frame)/HZ);
  text('#timer',fmt(Math.floor(remaining/60))+':'+fmt(remaining%60));
  text('#action',stateNames[a.state]);text('#kills',a.kills);text('#deaths',a.deaths);
  text('#accuracy',a.shots?Math.round(a.hits/a.shots*100)+'%':'—');
  text('#rounds',a.ammo+' / '+MAG);text('#hp',a.hp+' HP');$('#hpFill').style.width=a.hp+'%';
  text('#target',a.hp&&a.target>=0?game.players[a.target].name:'—');
  const html=game.rankings.map((p,i)=>`<div class="line ${p.id===0?'mine':''}"><span>${i+1}.  ${p.name}</span><b>${p.kills} / ${p.deaths}</b></div>`).join('');
  if($('#standings').dataset.key!==html){$('#standings').dataset.key=html;$('#standings').innerHTML=html}
}
function frame(now){
  if(mode==='live'){
    partial+=Math.min(250,Math.max(0,now-last))*HZ*speed/1000;
    const steps=Math.floor(partial);partial-=steps;
    game.advance(steps);
    if(game.finished)setMode('finished');else if(steps>0)draw();
  }
  last=now;requestAnimationFrame(frame);
}
const desk=initDesk(notify,()=>{});
for(const btn of document.querySelectorAll('nav button'))btn.onclick=()=>{
  desk.switchTab(btn.dataset.tab).catch(err=>notify(String(err)));
  if(mode==='live'&&btn.dataset.tab!=='arena')setMode('paused');
  for(const b of document.querySelectorAll('nav button'))b.classList.toggle('selected',b===btn);
  for(const v of document.querySelectorAll('.view'))v.hidden=v.id!==btn.dataset.tab;
  draw();
};
for(const id of controls)$(id).onchange=reset;
$('#skill').oninput=()=>text('#skillValue',$('#skill').value+'%');
$('#speed').onchange=()=>speed=number('#speed');
$('#play').onclick=()=>{if(mode==='finished'||mode==='stopped'){seed++;reset()}setMode('live')};
$('#pause').onclick=()=>setMode('paused');
$('#stop').onclick=()=>setMode('stopped');
$('#replay').onclick=()=>{reset();setMode('live')};
$('#route').onchange=draw;
for(const id of ['install','remove']){
  $('#'+id).onclick=async()=>{
    try{
      if(!window.go?.main?.App)return notify('Для установки используйте DropDesk.exe в обычном режиме');
      const changed=await window.go.main.App.Practice(id==='remove',number('#bots'),number('#level'));
      if(changed)await desk.refresh();
      if(changed)notify(id==='remove'?'Файлы Scout удалены':'Scout установлен. Теперь запустите CS2');
    }catch(err){notify(String(err))}
  };
}
new ResizeObserver(draw).observe($('#mapView'));
window.addEventListener('resize',draw);
setMode('ready');
document.fonts.ready.then(()=>{mapView.cached=null;draw()});
requestAnimationFrame(frame);

function switchCamera(active){
  camera=active;
  $('#pov').hidden=$('#overlay').hidden=!active;
  $('#mapView').hidden=active;
  for(const [id,on] of [['#scheme',!active],['#camera',active]]){
    $(id).classList.toggle('selected',on);
    $(id).setAttribute('aria-pressed',String(on));
  }
  draw();
}
$('#scheme').onclick=()=>switchCamera(false);
$('#camera').onclick=async()=>{
  try{
    if(!pov){
      const {POV}=await import('./firstperson.js');
      if(!pov)pov=new POV($('#pov'));
    }
    switchCamera(true);
  }catch(e){switchCamera(false);notify('3D недоступно. Проверьте WebGL 2 и драйвер видеокарты. Схема работает без 3D.')}
};
$('#pov').addEventListener('webglcontextlost',()=>{switchCamera(false);notify('Видеодрайвер прервал 3D. Включена схема.')});

$('#localStart').onclick=async()=>{
  if(!window.go?.main?.App)return notify('Для запуска нужен DropDesk.exe');
  try{await window.go.main.App.LaunchPractice('de_dust2');notify('Запрос локальной тренировки передан в Steam')}catch(e){notify(String(e))}
};
