const icons={wave:'<path d="M3 12h2l2-7 3 14 3-16 3 13 2-4h3"/>',grid:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',phone:'<path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6 19.8 19.8 0 0 1-3.1-8.7A2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7l.6 3a2 2 0 0 1-.6 2.1l-1.3 1.3a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.6l3 .6a2 2 0 0 1 1.8 2.1z"/>',incoming:'<path d="M18 3v7h-7M18 10l-8-8M22 16v4a2 2 0 0 1-2 2C10 21 3 14 2 4a2 2 0 0 1 2-2h4l2 6-3 3a16 16 0 0 0 6 6l3-3z"/>',outgoing:'<path d="M14 3h7v7M21 3l-8 8M22 16v4a2 2 0 0 1-2 2C10 21 3 14 2 4a2 2 0 0 1 2-2h4l2 6-3 3a16 16 0 0 0 6 6l3-3z"/>',history:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',settings:'<circle cx="12" cy="12" r="3"/><path d="M12 2l2 3 3-1 3 3-1 3 3 2-3 2 1 3-3 3-3-1-2 3-2-3-3 1-3-3 1-3-3-2 3-2-1-3 3-3 3 1z"/>',plus:'<path d="M12 5v14M5 12h14"/>',search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/>',spark:'<path d="m12 3 2.3 6.7L21 12l-6.7 2.3L12 21l-2.3-6.7L3 12l6.7-2.3zM20 2v4M18 4h4"/>',check:'<path d="m5 12 4 4L19 6"/>',chevron:'<path d="m9 18 6-6-6-6"/>',send:'<path d="m22 2-7 20-4-9-9-4 20-7zM22 2 11 13"/>',x:'<path d="m6 6 12 12M18 6 6 18"/>',download:'<path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/>',shield:'<path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11z"/><path d="m9 12 2 2 4-4"/>',file:'<path d="M6 3h9l4 4v14H6zM14 3v5h5M9 12h7M9 16h7"/>',arrow:'<path d="M5 12h14m-6-6 6 6-6 6"/>'};function ic(n){return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+(icons[n]||icons.phone)+'</svg>'}const E=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const $=id=>document.getElementById(id);const fmt=s=>Math.floor(s/60)+'m '+String(s%60).padStart(2,'0')+'s';const clock=s=>String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0');function toast(t){$('overlay').querySelector('.notice')?.remove();let n=document.createElement('div');n.className='notice';n.setAttribute('role','status');n.textContent=t;$('overlay').append(n);clearTimeout(toastTimer);toastTimer=setTimeout(()=>n.remove(),3000)}function nav(p){if(p==='Agent settings'&&page!=='Agent settings')settingsOrigin={page,selected,manualSelection,tab,filter,query,mobileDetail,scrollY:window.scrollY,transcriptScroll:CallState.scrollSnapshot($('messages'),selected)};page=p;menuOpen=false;mobileDetail=false;query='';filter='All';if(p==='Live calls'){selected=live?.id||null;manualSelection=false;selectionVersion++;tab='Transcript'}if(p==='Agent settings'){draft=structuredClone(settings);EngineUI.keys={};}render();refresh(true);if(p==='Call templates')CallTemplates.load();window.scrollTo(0,0)}function activeList(){return CallState.sortCalls(live?[live,...calls]:calls)}function selectCall(id){mobileDetail=matchMedia('(max-width:760px)').matches;selected=id;manualSelection=true;selectionVersion++;tab=id===live?.id?'Transcript':'Summary';render();refresh(true);if(matchMedia('(max-width:760px)').matches)document.querySelector('.conversation-detail')?.scrollIntoView({block:'start'})}function switchTab(t){tab=t;render()}function filtered(){return activeList().filter(c=>(filter==='All'||(filter==='Incoming'&&c.direction==='incoming')||(filter==='Outgoing'&&c.direction==='outgoing')||(filter==='Live'&&c.status==='active'))&&[c.name,c.number,c.category,c.summary].join(' ').toLowerCase().includes(query.toLowerCase()))}function setQuery(v){query=v;$('callRows').innerHTML=callRows();if($('filteredCount'))$('filteredCount').textContent=filtered().length+' calls';if($('visibleCallCount'))$('visibleCallCount').textContent=filtered().length+' of '+activeList().length+' calls'}function setFilter(v){filter=v;render()}
let mobileDetail=false,menuOpen=false,loaded=false,lastUpdated=0;
let settingsOrigin=null,savingSettings=false;
let manualSelection=false,selectionVersion=0,refreshQueued=false,refreshForce=false;
let calls=[],live=null,settings={prompt:'',greeting:'',language:'Automatic',engine:EngineUI.defaults()},draft=structuredClone(settings),page='Overview',selected=null,tab='Summary',filter='All',query='',elapsed=0,toastTimer,key='',ready=false,refreshing=false,epoch=0,lastFingerprint='',errorText='';
let capabilities={outgoing:false,hangup:false};
let gateway={state:'checking',connected:null,in_call:false},gatewayRefreshing=false;
const inProgress=c=>['active','dialing','connecting'].includes(c.status);
const validId=x=>typeof x==='string'&&/^[a-f0-9-]{36}$/i.test(x);
async function api(path,method='GET',body){const r=await fetch('/api'+path,{method,cache:'no-store',signal:path==='/gateway'?AbortSignal.timeout(4000):undefined,headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});if(!r.ok){const body=await r.json().catch(()=>({}));throw Error(typeof body.detail==='string'?body.detail:Array.isArray(body.detail)?body.detail.map(error=>error.msg).join('; '):'API request failed ('+r.status+')')}return r.json()}
function togglePassword(button){const input=$('password');const visible=input.type==='password';input.type=visible?'text':'password';button.textContent=visible?'Hide':'Show';button.setAttribute('aria-label',visible?'Hide password':'Show password');button.setAttribute('aria-pressed',String(visible))}
async function login(e){e.preventDefault();const button=$('signInButton');if(button?.disabled)return;if(button){button.disabled=true;button.textContent='Signing in…'}key=$('password').value;try{const s=await api('/settings');capabilities=await api('/capabilities').catch(()=>({outgoing:false,hangup:false}));settings={prompt:s.system_instruction,greeting:s.greeting,language:s.language,engine:EngineUI.normalize(s.engine)};draft=structuredClone(settings);ready=true;epoch++;CallTemplates.reset();CallTemplates.load();EngineUI.refresh();render();refresh(true);refreshGateway()}catch(e){key='';if($('loginError'))$('loginError').textContent=e.message}finally{if(button?.isConnected){button.disabled=false;button.innerHTML='Sign in '+ic('arrow')}}}
function logout(){CallTemplates.reset();document.body.classList.remove('dialog-open');EngineUI.keys={};EngineUI.info={credentials:{},gemini_models:['gemini-3.8-live']};gateway={state:'checking',connected:null,in_call:false};settingsOrigin=null;ready=false;epoch++;selectionVersion++;key='';calls=[];live=null;selected=null;manualSelection=false;$('overlay').replaceChildren();page='Overview';mobileDetail=false;menuOpen=false;loaded=false;lastUpdated=0;capabilities={outgoing:false,hangup:false};tab='Summary';filter='All';query='';lastFingerprint='';refreshQueued=false;refreshForce=false;loginPage()}
const toDate=CallState.toDate;
function adapt(c){let start=toDate(c.started_at),end=toDate(c.ended_at)||new Date();let d=start?Math.max(0,Math.floor((end-start)/1000))||0:0;let messages=[];for(const t of [...(c.transcript||[])].sort((a,b)=>a.seq-b.seq)){let last=messages.at(-1);let sp=t.speaker==='agent'?'agent':'caller';if(last&&last[0]===sp&&last[4]===t.delivery_status&&last[5]===t.provider&&t.elapsed_ms-last[3]<10000){last[2]+=(/^\s/.test(t.message)||/\s$/.test(last[2])?'':' ')+t.message;last[3]=t.elapsed_ms}else messages.push([sp,clock(Math.floor(t.elapsed_ms/1000)),t.message,t.elapsed_ms,t.delivery_status,t.provider])}let direction=c.direction||'unknown';return {engine_mode:c.engine_mode,engine_config:c.engine_config,initial_provider:c.initial_provider,final_provider:c.final_provider,engine_status:c.engine_status,failover_reason:c.failover_reason,provider_switches:c.provider_switches,engine_health:c.engine_health,engine_metrics:c.engine_metrics,summary_provider:c.summary_provider,summary_model:c.summary_model,transcript_delivery_failed:c.transcript_delivery_failed,call_template_name:c.call_template_name,objective:c.objective,instructions:c.instructions,collect_fields:c.collect_fields,expected_outcome:c.expected_outcome,id:c.id,started_at:c.started_at,name:c.contact_name||c.phone_number||'Unknown caller',direction,number:c.phone_number||'Unknown caller',phone_raw:c.phone_raw,contact_name:c.contact_name,control_ready:c.control_ready,hangup_reason:c.hangup_reason,time:start&&!isNaN(start)?start.toLocaleString():'Unknown',duration:d,status:c.status,category:'Unclassified',priority:'Unknown',summary:c.summary||'',summary_status:c.summary_status,messages,facts:[['Summary status',c.summary_status],['Duration',fmt(d)]],actions:[]}}
async function refresh(force=false){
  if(!ready)return;
  if(refreshing){refreshQueued=true;refreshForce=refreshForce||force;return}
  refreshing=true;
  const ticket=epoch;
  try{
    const rows=CallState.sortCalls((await api('/calls')).filter(c=>validId(c.id)));
    if(!ready||ticket!==epoch)return;
    const choice=CallState.selection(rows,selected,manualSelection,page);
    if(choice.id!==selected){
      selected=choice.id;
      tab=rows.find(c=>c.id===selected)&&inProgress(rows.find(c=>c.id===selected))?'Transcript':'Summary';
    }
    manualSelection=choice.manual;
    const id=selected, revision=selectionVersion;
    const detail=id?await api('/calls/'+id):null;
    if(!ready||ticket!==epoch)return;
    if(id!==selected||revision!==selectionVersion){refreshQueued=true;refreshForce=true;return}
    const data=rows.map(c=>adapt(detail?.id===c.id?detail:c));
    live=data.find(inProgress)||null;
    calls=data.filter(c=>c!==live);
    elapsed=live?.duration||0;
    const recovering=Boolean(errorText);
    errorText='';loaded=true;lastUpdated=Date.now();
    const fingerprint=JSON.stringify([rows,detail]);
    if(!['Agent settings','Call templates'].includes(page)&&(force||recovering||fingerprint!==lastFingerprint)){
      render();
      lastFingerprint=fingerprint;
    }else if($('liveClock'))$('liveClock').textContent=clock(elapsed);
  }catch(e){
    if(ready&&ticket===epoch&&errorText!==e.message){errorText=e.message;if(!['Agent settings','Call templates'].includes(page))render();toast('Refresh failed: '+e.message)}
  }finally{
    refreshing=false;
    if(refreshQueued&&ready){
      const forceNext=refreshForce;
      refreshQueued=false;refreshForce=false;
      queueMicrotask(()=>refresh(forceNext));
    }
  }
}
function configJSON(){return JSON.stringify({system_instruction:draft.prompt,greeting:draft.greeting,language:draft.language,engine:EngineUI.normalize(draft.engine)},null,2)}
function edit(k,v){draft[k]=v;if($('greetingPreview'))$('greetingPreview').textContent=draft.greeting;if($('jsonPreview'))$('jsonPreview').textContent=configJSON()}
async function saveSettings(){
  if(savingSettings)return;const invalid=document.querySelector('.settings-fields input:invalid');if(invalid){invalid.reportValidity();return}
  if(!draft.prompt.trim()||!draft.greeting.trim()){toast('Instructions and greeting are required.');return}
  const origin=settingsOrigin,ticket=epoch,button=$('saveSettingsButton');
  savingSettings=true;
  if(button){button.disabled=true;button.textContent='Saving…'}
  try{
    const saved=await api('/settings','PUT',JSON.parse(configJSON()));
    if(!ready||ticket!==epoch)return;
    await EngineUI.saveKeys();
    settings={prompt:saved.system_instruction,greeting:saved.greeting,language:saved.language,engine:EngineUI.normalize(saved.engine)};
    if(page!=='Agent settings'||settingsOrigin===origin)draft=structuredClone(settings);
    // Do not move the user if they navigated elsewhere while the request was pending.
    if(page==='Agent settings'&&settingsOrigin===origin){
      selectionVersion++;
      page=origin?.page||'Overview';
      if(origin){({selected,manualSelection,tab,filter,query,mobileDetail}=origin)}
      menuOpen=false;
      settingsOrigin=null;
      render();
      const messages=$('messages');
      if(messages)messages.scrollTop=CallState.scrollTarget(origin?.transcriptScroll,selected,messages.scrollHeight);
      window.scrollTo(0,origin?.scrollY||0);
      refresh(true);
    }
    toast('Settings saved. Changes apply to the next call.');
  }catch(e){
    if(ready&&ticket===epoch)toast(e.message);
  }finally{
    savingSettings=false;
    if(button?.isConnected){button.disabled=false;button.innerHTML='Save settings '+ic('check')}
  }
}
async function retrySummary(id){try{await api('/calls/'+id+'/summarize','POST');toast('Summary requested.');refresh(true)}catch(e){toast(e.message)}}
async function deleteCall(id){if(!confirm('Delete this call transcript and summary from the application database?'))return;try{await api('/calls/'+id,'DELETE');selected=null;refresh(true);toast('Call record deleted.')}catch(e){toast(e.message)}}
function exportCall(id){let c=activeList().find(x=>x.id===id);if(!c)return;let content=c.name+'\n'+c.time+'\nAI preference: '+EngineUI.mode(c.engine_mode)+'\nAI engine: '+EngineUI.label(c)+'\nProvider switches: '+JSON.stringify(EngineUI.json(c.provider_switches,[]))+'\n\nSUMMARY\n'+(c.summary||'No summary')+'\n\nTRANSCRIPT\n'+c.messages.map(m=>m[1]+' '+m[0]+(['generated','interrupted','partial'].includes(m[4])?' ['+m[4]+']':'')+': '+m[2]).join('\n');let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([content],{type:'text/plain'}));a.download='call-'+id+'.txt';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}
async function refreshGateway(){
  if(!ready||gatewayRefreshing)return;
  gatewayRefreshing=true;const ticket=epoch;
  try{
    const status=await api('/gateway');
    if(ready&&ticket===epoch)gateway=status;
  }catch{
    if(ready&&ticket===epoch)gateway={state:'unknown',connected:null,in_call:false};
  }finally{
    gatewayRefreshing=false;
    if(ready&&ticket===epoch&&$('gatewayStatus'))$('gatewayStatus').outerHTML=gatewayIndicator();
  }
}
loginPage();setInterval(()=>refresh(),1500);setInterval(()=>refreshGateway(),1500);

function closeNewCall(){$('newCallDialog')?.remove();$('app').inert=false;document.body.classList.remove('dialog-open');document.querySelector('[data-new-call]')?.focus({preventScroll:true});CallTemplates.closed()}
async function placeCall(event){
  event.preventDefault();const button=$('placeCallButton');if(!button||button.disabled)return;button.disabled=true;button.dataset.submitting='true';
  const dialog=$('newCallDialog'),ticket=epoch;
  try{
    const result=await api('/calls','POST',CallTemplates.payload());
    if(!ready||ticket!==epoch)return;
    if(dialog===$('newCallDialog')){selected=result.id;manualSelection=true;selectionVersion++;tab='Transcript';page='Live calls';closeNewCall()}
    toast('Call requested. Waiting for the gateway.');await refresh(true);
  }catch(e){if(ready&&ticket===epoch&&dialog===$('newCallDialog')&&$('outgoingError'))$('outgoingError').textContent=e.message}
  finally{if(button.isConnected){button.disabled=false;delete button.dataset.submitting}}
}
async function endCall(id){
  try{await api('/calls/'+id+'/hangup','POST');toast('Hangup requested. The assistant will finish its farewell.');refresh(true)}catch(e){toast(e.message)}
}
