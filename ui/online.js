// Keep official matchmaking and community connections separate. Both require
// a user action, and only the CS2 client can start a Valve search.
export function setupOnline({$,all,api,esc,form,notify}){
  let community=false,loading=false,servers=null;
  const notes={
    '':'Оставить группу из настроек игры.',
    mg_casualalpha:'Inferno, Mirage и Dust II',
    mg_casualdelta:'Anubis, Nuke, Cache и Vertigo',
    mg_casualsigma:'Ancient (ночь), Train и Overpass',
    mg_hostage:'Office и Italy',
    mg_de_cbble:'Cobblestone'
  };
  const clean=value=>value.trim().replace(/^(?:steam:\/\/connect\/|connect\s+)/i,'').replace(/\/$/,'');
  const valid=value=>/^(?:\d{1,3}\.){3}\d{1,3}:\d{4,5}$/.test(value);

  function choose(on){
    community=on;
    $('#officialDM').setAttribute('aria-pressed',String(!on));
    $('#publicDM').setAttribute('aria-pressed',String(on));
    $('#matchPreferences').hidden=on;
    $('#serverPreferences').hidden=!on;
    $('#guideTitle').textContent=on?'Прямое подключение':'Как начать матч';
    $('#dmGuide').innerHTML=on?
     '<p>Выберите доверенный DM-сервер или вставьте его адрес. «Играть» передаст адрес в CS2. Если потребуется, подтвердите подключение в игре.</p><p>Сервер увидит ваш IP. Режим, правила, наличие игроков и свободных мест зависят от владельца.</p>':
     '<ol class="guide"><li>В CS2 откройте «Играть» → «Подбор матча».</li><li>Проверьте «Бой насмерть» и группу карт.</li><li>Нажмите «Начать» в игре.</li></ol>';
    $('#limitNote').textContent=on?'Публичные серверы сообщества работают отдельно от подбора Valve. Не рассчитывайте на недельный дроп.':'DropDesk передаст настройки DM в CS2. Игра может сохранить их или оставить прежний выбор. Поиск запускаете и играете вы.';
    $('#groupNote').textContent=notes[$('#dmGroup').value];
  }
  $('#officialDM').onclick=()=>choose(false);
  $('#publicDM').onclick=()=>choose(true);
  $('#dmGroup').onchange=()=>choose(false);
  $('#serverAddress').oninput=()=>$('#serverDetails').textContent='';
  $('#serverAddress').onchange=e=>e.target.value=clean(e.target.value);

  function directory(rows) {
    const regions=[...new Set(rows.map(r=>r.gs_region))].sort();
    form('DM-серверы WarmupServer',`
      <p>Публичный каталог сообщества. Число игроков и доступность уточняйте на сервере. Нажатие «Выбрать» только заполнит адрес.</p>
      <div class="serverFilter"><label class="field">Регион<select id="region"><option value="">Все регионы</option>${regions.map(r=>`<option>${esc(r)}</option>`).join('')}</select></label>
       <label class="field">Город, карта или режим<input id="filterServer" type="search" placeholder="Например, Mirage" autocomplete="off"></label>
      </div>
      <div id="serverList"></div>`,'Выбрать',f=>{
      if(!f.has('endpoint'))throw new Error('Выберите сервер');
      const r=rows[Number(f.get('endpoint'))];
      $('#serverAddress').value=r.gs_ip;
      $('#serverDetails').textContent=r.gs_location+' · '+r.gs_map+' · '+r.gs_type;
    },{large:true});
    function render(){
      const region=$('#region').value, q=$('#filterServer').value.trim().toLowerCase();
      const hits=rows.map((r,i)=>({r,i})).filter(({r})=>
        (!region||r.gs_region===region)&&[r.gs_location,r.gs_map,r.gs_type,r.gs_ip].join(' ').toLowerCase().includes(q))
        .sort((a,b)=>a.r.gs_location.localeCompare(b.r.gs_location)||a.r.gs_map.localeCompare(b.r.gs_map));
      $('#serverList').innerHTML=hits.map(({r,i})=>`
       <label class="serverRow"><input type="radio" name="endpoint" value="${i}">
         <span><b>${esc(r.gs_location)} · ${esc(r.gs_map)}</b><small>${esc(r.gs_type)}</small></span><code>${esc(r.gs_ip)}</code>
       </label>`).join('')||'<p>Серверы не найдены. Измените условия поиска.</p>';
      $('#form button[type=submit]').disabled=true;
      $('#serverList').scrollTop=0;
    }
    $('#region').onchange=$('#filterServer').oninput=render;
    $('#serverList').onchange=()=>$('#form button[type=submit]').disabled=false;
    render();
  }

  $('#chooseServer').onclick=async()=>{
    if(loading)return;
    const b=$('#chooseServer'),prev=b.innerHTML;
    loading=true;b.disabled=true;b.textContent='Читаем каталог…';
    try{
      servers??=await api('servers');
      if(!$('#profiles').hidden&&community&&!$('#dialog').open&&!$('#publicDM').disabled)directory(servers);
    }catch(e){notify(String(e.message||e))}
    finally{loading=false;b.disabled=$('#publicDM').disabled;b.innerHTML=prev}
  };
  choose(false);
  return {
    lock(busy,demo){
      for(const field of all('#dmSetup button,#dmSetup select,#dmSetup input'))field.disabled=busy;
      $('#chooseServer').disabled=busy||demo||loading;
      if(demo)$('#chooseServer').title='Сеть отключена в деморежиме';
      $('#dmSetup').hidden=busy;
      $('#limitNote').hidden=busy;
    },
    request(id){
      let target={kind:'official',group:$('#dmGroup').value};
      if(community){
        const address=clean($('#serverAddress').value);
        if(!valid(address)){
          $('#serverAddress').focus();
          throw new Error('Выберите DM-сервер или вставьте публичный адрес в формате IPv4:порт');
        }
        target={kind:'community',address};
      }
      return {id,target,gsi:$('#dmGSI').checked,hint:$('#dmHint').checked};
    }
  };
}
