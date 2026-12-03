/* Explicit, disposable UI sandbox. Loaded only by demo.html; no storage or network. */
(() => {
  const copy = value => structuredClone(value);
  const id = n => `d0000000-0000-4000-8000-${String(n).padStart(12,'0')}`;
  let rows, demoSettings, sequence, templates;
  function transcript(lines){return lines.map(([speaker,message],index)=>({seq:index+1,speaker,message,elapsed_ms:1000+index*8500}))}
  function seed(){
    const now=Date.now();templates=[];
    const record=(n,minutesAgo,duration,fields)=>({id:id(n),started_at:new Date(now-minutesAgo*60000).toISOString(),ended_at:new Date(now-minutesAgo*60000+duration*1000).toISOString(),status:'ended',direction:'incoming',summary_status:'ready',control_ready:false,...fields});
    rows=[
      record(1,12,154,{contact_name:'Riya Patel',phone_number:'+12025550101',summary:'Riya confirmed tomorrow’s delivery between 10:00 and 11:00 in the morning. She will be available to receive it at reception.\n\nNext steps: send the building address and delivery reference before the visit. No payment or change of address was requested.',transcript:transcript([
        ['agent','Hello, this is the AI assistant for AI Call Studio. This call will be transcribed and summarized. Is it okay to continue?'],
        ['caller','Yes, that’s fine. I’m calling to confirm the delivery for tomorrow.'],
        ['agent','Of course. What time would work best for you?'],
        ['caller','Between ten and eleven in the morning. I’ll be at reception. Could you send me the building address and delivery reference?'],
        ['agent','I’ve noted the 10 to 11 morning slot, with delivery at reception, and your request for the address and reference.'],
        ['caller','Perfect, that’s everything. Thank you.'],
        ['agent','Thank you, Riya. I’ll pass those details along. Goodbye.']
      ])}),
      record(2,65,187,{contact_name:'Arjun Shah',phone_number:'+12025550102',direction:'outgoing',summary:'Arjun is available for a project check-in on Thursday at 3:00 PM. He asked for the updated proposal beforehand.\n\nNext steps: send a calendar invitation and attach the proposal. The meeting will take approximately 30 minutes.',transcript:transcript([
        ['agent','Hi Arjun. I’m an AI assistant calling to arrange the project check-in. This call is transcribed and summarized. May we continue?'],
        ['caller','Yes. Thursday afternoon would be good.'],
        ['agent','Would three o’clock work for a thirty-minute meeting?'],
        ['caller','That works. Please send the updated proposal before the meeting.'],
        ['agent','Noted: Thursday at three, for thirty minutes, with the proposal shared beforehand. Thank you.']
      ])}),
      record(3,180,79,{contact_name:null,phone_number:'+12025550103',summary:'The caller asked about appointment availability on Friday afternoon. The preferred time is after 2:00 PM. No appointment has been confirmed.\n\nNext step: check availability and return the caller’s call.',transcript:transcript([
        ['agent','Hello, I’m the AI assistant. With your permission, this call will be transcribed and summarized. Is that okay?'],
        ['caller','Yes. Do you have any appointments on Friday afternoon?'],
        ['agent','I can take your preferred time and ask for a follow-up. What time suits you?'],
        ['caller','Any time after two. Please call me back on this number.'],
        ['agent','I’ll pass on your request for Friday after two and a callback.']
      ])}),
      record(4,1440,112,{contact_name:'Meera Desai',phone_number:'+12025550104',summary_status:'failed',summary:null,transcript:transcript([
        ['agent','Hello, I’m the AI assistant. May I transcribe and summarize our conversation?'],
        ['caller','Yes. I’m following up on the quotation. Could you email the revised version by Friday?'],
        ['agent','I’ve noted your request for a revised quotation by Friday.'],
        ['caller','Thank you. Please include the installation costs.'],
        ['agent','I’ll include that detail in the message. Goodbye.']
      ])}),
      record(5,1520,138,{contact_name:'Kabir Rao',phone_number:'+12025550105',direction:'outgoing',summary:'Kabir confirmed receipt of the documents and will review them this week. He asked to be contacted again on Monday.\n\nNext step: schedule a follow-up for Monday; no further documents are needed now.',transcript:transcript([
        ['agent','Hello Kabir, I’m an AI assistant following up on the documents. May I transcribe and summarize this call?'],
        ['caller','Yes, I received everything. I’ll review it this week.'],
        ['agent','Is there anything else you need at this stage?'],
        ['caller','No, just follow up with me on Monday.'],
        ['agent','Thank you. I’ll note a follow-up for Monday.']
      ])}),
      record(6,2870,18,{contact_name:null,phone_number:null,summary:'The caller declined AI transcription. The assistant acknowledged the choice and ended the call. No further conversation was captured.',hangup_reason:'consent_refused',transcript:transcript([
        ['agent','Hello, I’m an AI assistant. May this call be transcribed and summarized?'],
        ['caller','No, thank you.'],
        ['agent','Understood. I’ll end the call now. Goodbye.']
      ])})
    ];
    demoSettings={system_instruction:'You are a helpful personal calling assistant. Be warm, concise and accurate. Confirm important dates and next steps. Never promise an action you cannot complete. Ask permission before continuing with AI transcription.',greeting:'Hello, I’m your AI assistant. This conversation will be transcribed and summarized. Is it okay to continue?',language:'Automatic'};
    sequence=10;
  }
  function finish(row,reason){
    row.status='ended';row.ended_at=new Date().toISOString();row.control_ready=false;row.hangup_reason=reason;
    row.transcript.push({seq:row.transcript.length+1,speaker:'agent',message:'Thank you. I’ve noted the details for follow-up. Goodbye.',elapsed_ms:Math.max(1000,Date.now()-Date.parse(row.started_at))});
    row.summary_status='ready';row.summary='This simulated conversation has ended. The caller’s request was noted for follow-up.\n\nDemo only: no real call was placed and no real action was taken.';
  }
  // No fallback to the real API. Unknown routes fail within this sandbox.
  api=async function(path,method='GET',body){
    for(const row of rows)if(inProgress(row)&&Date.now()-Date.parse(row.started_at)>=300000)finish(row,'maximum_duration');
    if(path==='/settings'&&method==='GET')return copy(demoSettings);
    if(path==='/settings'&&method==='PUT'){demoSettings=copy(body);return copy(demoSettings)}
    if(path==='/capabilities'&&method==='GET')return {outgoing:true,hangup:true};
    if(path==='/gateway'&&method==='GET')return {state:'online',connected:true,in_call:rows.some(inProgress),endpoint:'demo'};
    if(path==='/templates'&&method==='GET')return copy(templates);
    if(path==='/templates'&&method==='POST'){
      const template={...copy(body),id:id(sequence++),revision:1};templates.unshift(template);return copy(template);
    }
    const templateMatch=path.match(/^\/templates\/([a-f0-9-]{36})$/i);
    if(templateMatch){
      const template=templates.find(t=>t.id===templateMatch[1]);
      if(!template)throw Error('Template not found.');
      if(method==='DELETE'){templates=templates.filter(t=>t!==template);return {deleted:true}}
      if(method==='PUT'){
        if(template.revision!==body.revision)throw Error('This template changed. Reopen it.');
        Object.assign(template,copy(body),{revision:template.revision+1});return copy(template);
      }
    }
    if(path==='/calls'&&method==='GET')return copy(rows.map(({transcript,...row})=>row));
    if(path==='/calls'&&method==='POST'){
      if(rows.some(inProgress))throw Error('End the sample live call before simulating another.');
      if(body.template_id){
        const template=templates.find(t=>t.id===body.template_id);
        if(!template)throw Error('Template not found.');
        if(body.template_revision!==template.revision)throw Error('Template changed. Reopen New Call.');
        const values=Object.fromEntries(template.variables.map(v=>[v.key,body.template_variables[v.key]??v.default_value]));
        if(Object.values(values).some(v=>!v.trim()))throw Error('Fill all template details.');
        body={...body,call_template_name:template.name,...Object.fromEntries(['objective','instructions','collect_fields','greeting','expected_outcome'].map(key=>[key,template[key].replace(/\{\{\s*([a-z][a-z0-9_]{0,39})\s*\}\}/g,(_,key)=>values[key])]))};
      }
      const row={id:id(sequence++),phone_number:body.phone_number,contact_name:body.contact_name,objective:body.objective,instructions:body.instructions,collect_fields:body.collect_fields,expected_outcome:body.expected_outcome,call_template_name:body.call_template_name,direction:'outgoing',status:'active',control_ready:true,started_at:new Date().toISOString(),ended_at:null,summary_status:'pending',summary:null,transcript:transcript([
        ['agent',body.greeting||'Hello, this is a simulated AI call. May we continue?'],
        ['caller','Yes, please go ahead.'],
        ['agent',`The purpose of this sample call is: ${body.objective}`],
        ['caller','Thank you. Please note the details and arrange a follow-up.']
      ])};
      rows.unshift(row);return {id:row.id,status:row.status};
    }
    const match=path.match(/^\/calls\/([a-f0-9-]{36})(?:\/(hangup|summarize))?$/i);
    const row=match&&rows.find(c=>c.id===match[1]);
    if(!row)throw Error('This action is unavailable in the demo.');
    if(!match[2]&&method==='GET')return copy(row);
    if(!match[2]&&method==='DELETE'){
      if(inProgress(row))throw Error('End the sample call before removing it.');
      rows=rows.filter(c=>c!==row);return {deleted:true};
    }
    if(match[2]==='hangup'&&method==='POST'){
      if(inProgress(row))finish(row,'dashboard_request');return {requested:true};
    }
    if(match[2]==='summarize'&&method==='POST'){
      if(inProgress(row))throw Error('End the sample call before summarizing it.');
      row.summary=row.summary||'Meera requested a revised quotation by Friday, including installation costs.\n\nNext step: prepare the revised quotation and email it before Friday. This is a sample summary.';
      row.summary_status='ready';return {requested:true};
    }
    throw Error('This action is unavailable in the demo.');
  };
  const baseRender=render,baseNewCall=newCall,baseToast=toast;
  toast=function(message){
    const labels={
      'Settings saved. Changes apply to the next call.':'Sample settings saved in this tab only.',
      'Call requested. Waiting for the gateway.':'Sample call started. No number was dialed.',
      'Hangup requested. The assistant will finish its farewell.':'Sample call ended. Its summary is ready.',
      'Summary requested.':'Sample summary updated.'
    };
    baseToast(labels[message]||'Demo: '+message);
  };
  render=function(){
    baseRender();
    if(!ready)return;
    const banner=document.createElement('aside');banner.className='demo-banner';banner.setAttribute('aria-label','Demo mode');
    banner.innerHTML=`<div><b>Demo workspace</b><p>Fictional calls. Changes stay in this tab. No real calls are placed.</p></div><div class="demo-actions"><button class="secondary" onclick="previewDemoLive()">${live?'View sample live call':'Preview live call'}</button><button class="text-button" onclick="resetDemo()">Reset demo</button><a class="text-button" href="/">Exit demo ${ic('arrow')}</a></div>`;
    document.querySelector('.page').prepend(banner);
    document.querySelector('.workspace-name b').textContent='Demo workspace';
    document.querySelector('.workspace-name small').textContent='Sample conversations';
    document.querySelector('.workspace-label').textContent='Demo';
    
    const signout=document.querySelector('.signout span');if(signout)signout.textContent='Exit demo';
  };
  const baseTemplateCall=CallTemplates.openCall;
  CallTemplates.openCall=function(...args){
    baseTemplateCall(...args);
    const modal=$('newCallDialog');if(!modal)return;
    const note=document.createElement('p');note.className='demo-modal-note';note.textContent='Simulation only. No number will be dialed, and no AI service will be contacted.';
    modal.querySelector('.modal-body').prepend(note);
    $('placeCallButton').innerHTML='Simulate call '+ic('outgoing');
  };
  logout=function(){window.location.assign('/')};
  exportCall=function(callId){
    const call=activeList().find(c=>c.id===callId);if(!call)return;
    const content='DEMO — FICTIONAL CONVERSATION\nNo real call was placed.\n\n'+call.name+'\n'+call.time+'\n\nSUMMARY\n'+(call.summary||'No summary')+'\n\nTRANSCRIPT\n'+call.messages.map(m=>m[1]+' '+m[0]+': '+m[2]).join('\n');
    const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([content],{type:'text/plain'}));link.download='demo-call-'+callId+'.txt';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  };
  deleteCall=async function(callId){
    if(!confirm('Remove this sample conversation from the demo? Reset demo will restore it.'))return;
    try{await api('/calls/'+callId,'DELETE');selected=null;await refresh(true);toast('Sample conversation removed.')}catch(error){toast(error.message)}
  };
  window.resetDemo=function(){
    CallTemplates.reset();closeNewCall();seed();epoch++;selectionVersion++;settingsOrigin=null;
    page='Overview';selected=null;manualSelection=false;mobileDetail=false;menuOpen=false;tab='Summary';filter='All';query='';errorText='';lastFingerprint='';
    settings={prompt:demoSettings.system_instruction,greeting:demoSettings.greeting,language:demoSettings.language};draft={...settings};
    capabilities={outgoing:true,hangup:true};gateway={state:'online',connected:true,in_call:false,endpoint:'demo'};key='';ready=true;loaded=true;
    calls=rows.map(adapt);live=null;elapsed=0;selected=calls[0].id;render();window.scrollTo(0,0);
  };
  window.previewDemoLive=function(){
    if(!rows.some(inProgress))rows.unshift({id:id(sequence++),contact_name:'Nisha Verma',phone_number:'+12025550106',direction:'incoming',status:'active',control_ready:true,started_at:new Date(Date.now()-74000).toISOString(),ended_at:null,summary_status:'pending',summary:null,transcript:transcript([
      ['agent','Hello, I’m the AI assistant. May I transcribe and summarize this call?'],
      ['caller','Yes, that’s okay. I’d like to check when my order will be ready.'],
      ['agent','I can take a message and ask for an update. Do you have your order reference?'],
      ['caller','It’s CS-2048. I’m hoping to collect it tomorrow afternoon.'],
      ['agent','Thank you. I’ve noted reference CS-2048 and your preferred collection time.']
    ])});
    const row=rows.find(inProgress);live=adapt(row);calls=rows.filter(c=>c!==row).map(adapt);nav('Live calls');
  };
  resetDemo();
})();
