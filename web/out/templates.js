/* Reusable call setups; the API owns persistence and resolves the final instructions. */
const CallTemplates=(()=>{
  const fields={objective:['Purpose of the call',2000],instructions:['Custom AI instructions',10000],collect_fields:['Information to collect',2000],expected_outcome:['Expected outcome',2000],greeting:['Optional greeting',2000]};
  const token=/\{\{\s*([a-z][a-z0-9_]{0,39})\s*\}\}/g;
  let rows=null,error='',pending=null,lastId='',session=0,call=null,editor=null,returnFocus=null,suspendedCall=null;
  let editorVariables=new Map();
  const human=key=>key.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());
  const blank=()=>({name:'',category:'General',objective:'',instructions:'',collect_fields:'',expected_outcome:'',greeting:'',language:'Automatic',variables:[]});
  const starters={
    hr:{...blank(),name:'Interview availability',category:'HR',
      objective:'Confirm interview availability for the {{role}} role at {{company}}.',
      instructions:'You are the recruiting assistant for {{company}}. Confirm you are speaking with the candidate. Explain the {{role}} opportunity and ask whether they can attend an interview on {{interview_date}} at {{interview_time}} ({{timezone}}), {{interview_location}}. If unavailable, ask for alternative dates and times. Confirm the agreed details, answer only from the context provided, and record any questions for the recruiter. Do not promise an offer or claim a calendar invitation has been sent.',
      collect_fields:'Interview availability; confirmation of date, time, timezone and location; alternative slots if unavailable; questions for the recruiter.',
      expected_outcome:'A clear availability decision and a confirmed slot or alternative slots for recruiter follow-up.',
      variables:['company','role','interview_date','interview_time','timezone','interview_location'].map(key=>({key,label:human(key),default_value:key==='timezone'?'Asia/Kolkata':''}))},
    sales:{...blank(),name:'Sales lead qualification',category:'Sales',
      objective:'Understand whether {{product}} from {{company}} is a fit for this prospect.',
      instructions:'You are a sales assistant for {{company}}. Briefly introduce {{product}} and ask whether this is a good time. Ask about the prospect’s needs, current approach, timeline, decision process and interest in a follow-up. Avoid pressure; accept a decline and record a request not to be contacted again. Do not invent pricing, features or promises. Summarize their needs and confirm the preferred next step.',
      collect_fields:'Interest level; business need; current solution; purchase timeline; decision maker; preferred follow-up time; requests not to be contacted.',
      expected_outcome:'A qualified lead with an agreed next step, or a clear reason for no interest.',
      variables:['company','product'].map(key=>({key,label:human(key),default_value:''}))}
  };
  function reset(){cancelDelete(false);session++;rows=null;error='';pending=null;lastId='';call=null;editor=null;returnFocus=null;suspendedCall=null;editorVariables.clear()}
  async function load(){
    if(pending)return pending;
    const ticket=session,authEpoch=epoch;
    pending=(async()=>{
      try{
        const result=await api('/templates');
        if(ticket!==session||authEpoch!==epoch||!ready)return;
        if(!Array.isArray(result))throw Error('Templates could not be loaded.');
        rows=result;error='';
      }catch(e){if(ticket===session&&authEpoch===epoch&&ready)error=e.message}
      finally{
        if(ticket===session&&authEpoch===epoch){
          pending=null;
          if(ready&&page==='Call templates')render();
        }
      }
    })();
    return pending;
  }
  function library(){
    const notice=error?`<div class="template-notice" role="alert"><span>Could not load templates: ${E(error)}</span><button class="text-button" onclick="CallTemplates.load()">Try again</button></div>`:'';
    const saved=rows?.length?`<div class="template-list">${rows.map(t=>`<article class="template-card"><div class="template-card-heading"><span class="template-category">${E(t.category)}</span><span class="count-label">${t.variables.length?t.variables.length+' reusable fields':'Ready to reuse'}</span></div><h2>${E(t.name)}</h2><p class="template-purpose">${E(t.objective)}</p><div class="template-collect"><span>Information to collect</span><p>${E(t.collect_fields||'No specific questions added.')}</p></div><div class="template-card-actions"><button class="secondary" onclick="CallTemplates.openCall('${E(t.id)}')" ${!capabilities.outgoing?'disabled title="Outgoing calling is not configured"':''}>Use template ${ic('arrow')}</button><button class="text-button" aria-label="Edit ${E(t.name)}" onclick="CallTemplates.edit('${E(t.id)}')">Edit</button><button class="text-button" aria-label="Duplicate ${E(t.name)}" onclick="CallTemplates.duplicate('${E(t.id)}')">Duplicate</button></div></article>`).join('')}</div>`:rows===null&&!error?'<div class="template-loading" aria-busy="true">Loading your saved templates…</div>':`<div class="template-empty"><h2>Set up once. Call again.</h2><p>Save your purpose, questions and agent instructions. For the next recipient, just choose a template and enter their number.</p><button class="secondary" onclick="CallTemplates.edit()">${ic('plus')} Create a template</button></div>`;
    return `<div class="templates-workspace">${notice}<section aria-labelledby="savedTemplatesTitle"><div class="section-heading"><h2 id="savedTemplatesTitle">Your templates <span class="count-label">${rows?.length??'—'}</span></h2><button class="text-button" onclick="CallTemplates.load()">${uiIcon('refresh')} Refresh</button></div>${saved}</section><section class="template-starters" aria-labelledby="starterTitle"><div><h2 id="starterTitle">Start with a common call</h2><p>Adapt the instructions and save your own defaults.</p></div><div class="starter-options"><button onclick="CallTemplates.starter('hr')"><b>HR · Interview availability</b><span>Confirm a slot, collect alternatives and candidate questions.</span>${ic('arrow')}</button><button onclick="CallTemplates.starter('sales')"><b>Sales · Lead qualification</b><span>Understand needs, interest and the next step.</span>${ic('arrow')}</button></div></section></div>`;
  }
  function languageSelect(id,value='Automatic',handler=''){
    const options=[...new Set(['Automatic','Hindi','English','Gujarati','Hinglish',value])];
    return `<select id="${id}" ${handler}>${options.map(v=>`<option value="${E(v)}" ${v===value?'selected':''}>${E(v)}</option>`).join('')}</select>`;
  }
  function mount(markup,focus){
    returnFocus=document.activeElement;
    const dialog=document.createElement('div');dialog.id='newCallDialog';dialog.className='modal-wrap';dialog.innerHTML=markup;
    $('overlay').append(dialog);$('app').inert=true;document.body.classList.add('dialog-open');$(focus)?.focus();
    dialog.addEventListener('click',event=>{if(event.target===dialog)closeNewCall()});
  }
  function closed(){
    cancelDelete(false);
    if(suspendedCall){
      const parent=suspendedCall;suspendedCall=null;editor=null;call=parent.state;returnFocus=parent.returnFocus;
      $('overlay').append(parent.dialog);$('app').inert=true;document.body.classList.add('dialog-open');
      if(call.template&&!(rows||[]).some(t=>t.id===call.template.id))choose('');
      drawChoices();
      if(parent.useTemplateId){
        choose(parent.useTemplateId);
        if(parent.editingId===parent.useTemplateId){
          document.querySelectorAll('[data-variable]').forEach(input=>{if(Object.hasOwn(parent.overrides,input.dataset.variable))input.value=parent.overrides[input.dataset.variable]});
          if([...document.querySelectorAll('[data-variable]')].some(input=>!input.value.trim()))document.querySelector('.call-variable-details').open=true;
        }
        document.querySelector('input[name="callTemplate"]:checked')?.focus({preventScroll:true});
      }else{
        const editButton=[...document.querySelectorAll('.call-template-edit')].find(button=>button.dataset.templateId===parent.editingId);
        (editButton||$('addCallTemplate')).focus({preventScroll:true});
      }
      return;
    }
    const previous=returnFocus;call=null;editor=null;returnFocus=null;
    if(previous?.isConnected)previous.focus({preventScroll:true});
  }
  function brief(template){
    const defaults=Object.fromEntries(template.variables.map(v=>[v.key,v.default_value]));
    return interpolate(template.objective,defaults);
  }
  function openCall(preferredId){
    if(!capabilities.outgoing||$('newCallDialog'))return;
    const known=activeList().filter(c=>c.contact_name&&c.number!=='Unknown caller');
    call={template:null,loading:true,drafts:{}};
    mount(`<section class="modal call-setup-modal" role="dialog" aria-modal="true" aria-labelledby="newCallTitle"><div class="modal-head"><div><h2 id="newCallTitle">Who are you calling?</h2><p>Choose a recipient and a call template.</p></div><button class="icon-btn" type="button" onclick="closeNewCall()" aria-label="Close new call">${ic('x')}</button></div><form onsubmit="placeCall(event)"><div class="modal-body"><div class="form-row call-recipient-fields"><div class="form-field"><label for="outgoingNumber">Recipient phone number</label><input id="outgoingNumber" type="tel" inputmode="tel" required maxlength="40" list="knownRecipients" placeholder="+91 98765 43210" autocomplete="tel"><datalist id="knownRecipients">${known.map(c=>`<option value="${E(c.number)}">${E(c.contact_name)}</option>`).join('')}</datalist></div><div class="form-field"><label for="outgoingName">Contact name (optional)</label><input id="outgoingName" maxlength="200" autocomplete="name" placeholder="e.g. Priya Shah"></div></div><section class="call-template-picker" aria-labelledby="callTemplatesTitle"><div class="call-template-heading"><div><h3 id="callTemplatesTitle">Call templates</h3><p id="callTemplatesHelp" hidden></p></div><button id="addCallTemplate" class="secondary" type="button" onclick="CallTemplates.beginCreate()" aria-label="Add call template">${ic('plus')}<span>New template</span></button></div><p id="templateLoadStatus" class="call-template-status" role="status">Loading saved templates…</p><div id="callTemplateChoices" class="call-template-options" role="group" aria-label="Choose a call template"></div><button id="retryCallTemplates" type="button" class="text-button" hidden onclick="CallTemplates.retryCallLoad()">${uiIcon('refresh')} Retry loading templates</button></section><div id="callVariables"></div><p id="outgoingError" role="alert" class="field-error"></p></div><div class="modal-actions"><span>${uiIcon('clock')} Up to ${Math.round((settings.engine?.max_call_seconds||300)/60)} minutes</span><button class="secondary" type="button" onclick="closeNewCall()">Cancel</button><button id="placeCallButton" class="primary" type="submit" disabled>Start call ${ic('outgoing')}</button></div></form></section>`,'outgoingNumber');
    let autofilledName=null;
    $('outgoingName').addEventListener('input',()=>{autofilledName=null});
    $('outgoingNumber').addEventListener('change',()=>{
      const contact=known.find(c=>c.number===$('outgoingNumber').value),name=$('outgoingName');
      if(contact){name.value=contact.contact_name;autofilledName=contact.contact_name}
      else{if(autofilledName!==null&&name.value===autofilledName)name.value='';autofilledName=null}
    });
    retryCallLoad(preferredId||lastId);
  }
  function drawChoices(){
    const available=error?[]:rows||[];
    const empty=!error&&!call.loading&&rows!==null&&!available.length;
    $('callTemplatesTitle').textContent=empty?'No call templates yet':'Call templates';
    $('callTemplatesHelp').textContent=empty?'Use the + button to add your first set of instructions.':'';
    $('callTemplatesHelp').hidden=!empty;
    $('callTemplateChoices').hidden=!available.length;
    $('callTemplateChoices').innerHTML=available.length?available.map((t,i)=>`<div class="call-template-choice-row ${call.template?.id===t.id?'is-selected':''}"><label class="call-template-option" for="callTemplate${i}"><input id="callTemplate${i}" type="radio" name="callTemplate" value="${E(t.id)}" aria-labelledby="callTemplateName${i}" aria-describedby="callTemplateBrief${i}" ${call.template?.id===t.id?'checked':''} onchange="CallTemplates.choose(this.value)"><span class="call-template-copy"><span class="call-template-option-title"><b id="callTemplateName${i}">${E(t.name)}</b><small>${E(t.category)}</small></span><span id="callTemplateBrief${i}" class="call-template-brief">${E(brief(t))}</span></span></label><button type="button" class="text-button call-template-edit" data-template-id="${E(t.id)}" aria-label="Edit ${E(t.name)}" onclick="CallTemplates.beginEdit('${E(t.id)}')">Edit</button></div>`).join(''):'';
    $('templateLoadStatus').textContent=error?'Saved templates could not be loaded. Try again.':'';
    $('templateLoadStatus').hidden=!error;
    $('retryCallTemplates').hidden=!error;
    updateStart();
  }
  async function retryCallLoad(preferredId=''){
    const current=call;if(!current)return;
    call.loading=true;$('placeCallButton').disabled=true;$('addCallTemplate').disabled=true;
    $('templateLoadStatus').hidden=false;$('templateLoadStatus').textContent='Loading saved templates…';
    await load();
    if(!call||call!==current||!$('callTemplateChoices'))return;
    call.loading=false;$('addCallTemplate').disabled=false;drawChoices();
    if(!error&&(preferredId||call.template?.id))choose(preferredId||call.template.id);
  }
  function updateStart(){if($('placeCallButton'))$('placeCallButton').disabled=!!error||!!call?.loading||!call?.template}
  function choose(id){
    if(!call)return;
    if(call.template)call.drafts[call.template.id]={revision:call.template.revision,values:variableValues()};
    const template=(rows||[]).find(t=>t.id===id);
    call.template=template?structuredClone(template):null;
    const cached=template&&call.drafts[template.id];
    const values=cached&&cached.revision===template.revision?cached.values:{};
    document.querySelectorAll('input[name="callTemplate"]').forEach(input=>{input.checked=input.value===id;input.closest('.call-template-choice-row').classList.toggle('is-selected',input.checked)});
    const missing=template?.variables.some(v=>!(values[v.key]??v.default_value).trim());
    $('callVariables').innerHTML=template?.variables.length?`<details class="call-variable-details" ${missing?'open':''}><summary><span>Details for this call</span><small>Saved defaults · change if needed</small></summary><div class="call-variable-grid">${template.variables.map((v,i)=>`<div class="form-field"><label for="callVariable${i}">${E(v.label)}</label><input id="callVariable${i}" data-variable="${E(v.key)}" required maxlength="1000" value="${E(values[v.key]??v.default_value)}" oninvalid="this.closest('details').open=true" placeholder="Enter ${E(v.label.toLowerCase())}"></div>`).join('')}</div></details>`:'';
    $('outgoingError').textContent='';updateStart();
  }
  function variableValues(){return Object.fromEntries([...document.querySelectorAll('[data-variable]')].map(el=>[el.dataset.variable,el.value]))}
  function interpolate(text,values){return String(text||'').replace(token,(match,key)=>values[key]?.trim()||match)}
  function payload(){
    if(!call?.template)throw Error('Select a call template to continue.');
    lastId=call.template.id;
    return {phone_number:$('outgoingNumber').value,contact_name:$('outgoingName').value||null,
      template_id:call.template.id,template_revision:call.template.revision,template_variables:variableValues()};
  }
  function beginCreate(){openEditorFromCall()}
  function beginEdit(id){if((rows||[]).some(t=>t.id===id))openEditorFromCall(id)}
  function openEditorFromCall(id){
    if(!call||call.loading||$('placeCallButton')?.dataset.submitting)return;
    const values=variableValues(),overrides={};
    for(const variable of call.template?.variables||[]){if(values[variable.key]!==variable.default_value)overrides[variable.key]=values[variable.key]}
    suspendedCall={dialog:$('newCallDialog'),state:call,returnFocus,editingId:id,overrides};
    suspendedCall.dialog.remove();call=null;returnFocus=null;
    edit(id);
  }
  function remember(saved){session++;pending=null;rows=[saved,...(rows||[]).filter(t=>t.id!==saved.id)];error='';if(page==='Call templates')render()}
  function edit(id,source){
    if($('newCallDialog'))return;
    const existing=(rows||[]).find(t=>t.id===id);
    editor=structuredClone(source||existing||blank());
    editorVariables=new Map(editor.variables.map(variable=>[variable.key,variable]));
    mount(`<section class="modal template-editor-modal" role="dialog" aria-modal="true" aria-labelledby="templateEditorTitle"><div class="modal-head"><div><h2 id="templateEditorTitle">${id?'Edit call template':suspendedCall?'Call instructions':'New call template'}</h2><p>${id?'Update the saved instructions for future calls.':suspendedCall?'Create a template, then use it for this call.':'Keep the instructions. Change the recipient.'}</p></div><button class="icon-btn" type="button" onclick="closeNewCall()" aria-label="Close template editor">${ic('x')}</button></div><form onsubmit="CallTemplates.save(event)"><div class="modal-body template-editor-body"><div class="template-editor-fields"><div class="form-row"><div class="form-field"><label for="templateName">Template name</label><input id="templateName" required maxlength="120" value="${E(editor.name)}" placeholder="e.g. Interview availability" oninput="CallTemplates.update('name',this.value)"></div><div class="form-field"><label for="templateCategory">Category</label><input id="templateCategory" required maxlength="40" value="${E(editor.category)}" oninput="CallTemplates.update('category',this.value)"></div></div><div class="template-variable-help"><h3>Make the changing details reusable</h3><p>Use <code>{{interview_date}}</code> or any <code>{{field_name}}</code> in the text below. Set a default once, then adjust it for any call.</p></div>${Object.entries(fields).map(([key,[label,max]])=>`<div class="form-field"><label for="template_${key}">${label}</label><textarea id="template_${key}" rows="${key==='instructions'?5:2}" maxlength="${max}" ${key==='objective'?'required':''} oninput="CallTemplates.update('${key}',this.value)">${E(editor[key])}</textarea>${key==='greeting'?'<small>Leave blank to use the assistant’s default introduction and consent request.</small>':''}</div>`).join('')}<div class="form-field"><label for="templateLanguage">Language</label>${languageSelect('templateLanguage',editor.language,"onchange=\"CallTemplates.update('language',this.value)\"")}</div></div><aside class="template-preview-rail"><section><h3>Reusable fields</h3><p class="muted">Defaults save time on your next call.</p><div id="templateVariableEditor"></div></section><section class="template-brief-preview"><h3>Agent brief preview</h3><p id="templateObjectivePreview"></p><div><span>Information to collect</span><p id="templateCollectPreview"></p></div></section></aside><p id="templateError" class="field-error" role="alert"></p></div><div class="modal-actions">${id?`<button id="deleteTemplateButton" class="text-button template-delete" type="button" onclick="CallTemplates.remove('${E(id)}')">Delete template</button>`:'<span>Recipient numbers are never saved here.</span>'}<button type="button" class="secondary" onclick="closeNewCall()">Cancel</button><button id="saveTemplateButton" class="primary" type="submit">Save template ${ic('check')}</button></div></form></section>`,'templateName');
    syncVariables();
  }
  function starter(kind){edit(null,starters[kind])}
  function duplicate(id){const t=(rows||[]).find(t=>t.id===id);if(!t)return;const copy=structuredClone(t);delete copy.id;delete copy.revision;edit(null,{...copy,name:(copy.name+' (copy)').slice(0,120)})}
  function update(key,value){editor[key]=value;if(Object.hasOwn(fields,key))syncVariables();else previewEditor()}
  function syncVariables(){
    for(const variable of editor.variables)editorVariables.set(variable.key,variable);
    const used=[...new Set(Object.keys(fields).flatMap(key=>[...editor[key].matchAll(token)].map(match=>match[1])))];
    editor.variables=used.map(key=>editorVariables.get(key)||{key,label:human(key),default_value:''});
    $('templateVariableEditor').innerHTML=used.length?editor.variables.map((v,i)=>`<div class="template-variable-editor"><code>{{${E(v.key)}}}</code><div class="form-field"><label for="variableLabel${i}">Label for ${E(v.key)}</label><input id="variableLabel${i}" required maxlength="80" value="${E(v.label)}" oninput="CallTemplates.updateVariable(${i},'label',this.value)"></div><div class="form-field"><label for="variableDefault${i}">Default for ${E(v.key)}</label><input id="variableDefault${i}" maxlength="1000" value="${E(v.default_value)}" oninput="CallTemplates.updateVariable(${i},'default_value',this.value)" placeholder="Fill once, reuse on future calls"></div></div>`).join(''):'<p class="variable-empty">No changing fields yet. You can reuse this template as it is, or add a placeholder to your instructions.</p>';
    previewEditor();
  }
  function updateVariable(i,key,value){editor.variables[i][key]=value;previewEditor()}
  function previewEditor(){
    const values=Object.fromEntries(editor.variables.map(v=>[v.key,v.default_value]));
    $('templateObjectivePreview').textContent=interpolate(editor.objective,values)||'Your call’s purpose will appear here.';
    $('templateCollectPreview').textContent=interpolate(editor.collect_fields,values)||'Add the questions your assistant should answer.';
  }
  function body(data){return Object.fromEntries([...Object.keys(blank())].map(key=>[key,data[key]]))}
  async function save(event){
    event.preventDefault();const current=editor,button=$('saveTemplateButton'),ticket=epoch;
    if(button.disabled)return;button.disabled=true;$('deleteTemplateButton')?.setAttribute('disabled','');
    $('templateError').textContent='';
    try{
      const data=body(current);
      const saved=await api('/templates'+(current.id?'/'+current.id:''),current.id?'PUT':'POST',current.id?{...data,revision:current.revision}:data);
      if(ticket!==epoch||!ready)return;
      remember(saved);
      if(editor===current){
        const selectSaved=!!suspendedCall&&(!current.id||suspendedCall.state.template?.id===saved.id);
        if(selectSaved)suspendedCall.useTemplateId=saved.id;
        closeNewCall();toast(selectSaved?'Template saved and selected for this call.':'Call template saved.');
      }
    }catch(e){if(ticket===epoch&&editor===current&&$('templateError'))$('templateError').textContent=e.message}
    finally{if(button.isConnected){button.disabled=false;$('deleteTemplateButton')?.removeAttribute('disabled')}}
  }
  function remove(id){
    const current=editor,button=$('deleteTemplateButton');
    if(!current||current.id!==id||!button||button.disabled||$('templateDeleteDialog'))return;
    const name=(rows||[]).find(t=>t.id===id)?.name||current.name;
    const dialog=document.createElement('dialog');dialog.id='templateDeleteDialog';dialog.className='template-confirmation';
    dialog.setAttribute('role','alertdialog');dialog.setAttribute('aria-modal','true');
    dialog.setAttribute('aria-labelledby','templateDeleteTitle');dialog.setAttribute('aria-describedby','templateDeleteDescription');
    dialog.innerHTML=`<div class="template-confirm-head"><h2 id="templateDeleteTitle">Delete template?</h2><button type="button" class="icon-btn" aria-label="Close delete confirmation" onclick="CallTemplates.cancelDelete()">${ic('x')}</button></div><div class="template-confirm-body" id="templateDeleteDescription"><p>Delete <strong>${E(name)}</strong> from your saved templates?</p><p>Past calls keep their original instructions.</p></div><div class="template-confirm-actions"><button class="secondary" type="button" autofocus onclick="CallTemplates.cancelDelete()">Keep template</button><button class="danger template-confirm-delete" id="confirmTemplateDelete" type="button">Yes, delete</button></div>`;
    $('overlay').append(dialog);
    dialog.addEventListener('cancel',event=>{event.preventDefault();cancelDelete()});
    dialog.addEventListener('click',event=>{if(event.target===dialog)cancelDelete()});
    dialog.addEventListener('keydown',event=>{
      if(event.key!=='Tab')return;
      const buttons=[...dialog.querySelectorAll('button')],first=buttons[0],last=buttons.at(-1);
      if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus()}
      else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus()}
    });
    $('confirmTemplateDelete').addEventListener('click',()=>{cancelDelete(false);deleteConfirmed(id,current)});
    dialog.showModal();
  }
  function cancelDelete(restoreFocus=true){
    const dialog=$('templateDeleteDialog');if(!dialog)return;
    dialog.close();dialog.remove();
    if(restoreFocus)$('deleteTemplateButton')?.focus({preventScroll:true});
  }
  async function deleteConfirmed(id,expectedEditor){
    const current=editor,ticket=epoch,button=$('deleteTemplateButton');
    if(!current||current!==expectedEditor||current.id!==id||!button||button.disabled)return;
    $('templateError').textContent='';
    button.disabled=true;$('saveTemplateButton').disabled=true;
    try{
      await api('/templates/'+id,'DELETE');if(ticket!==epoch||!ready)return;
      session++;pending=null;rows=(rows||[]).filter(t=>t.id!==id);if(lastId===id)lastId='';
      if(editor===current)closeNewCall();
      if(call&&$('callTemplateChoices')){if(call.template?.id===id)choose('');drawChoices()}
      if(page==='Call templates')render();toast('Template deleted. Past calls are unchanged.');
    }catch(e){if(ticket===epoch&&editor===current&&$('templateError'))$('templateError').textContent=e.message}
    finally{if(button.isConnected){button.disabled=false;$('saveTemplateButton').disabled=false}}
  }
  return {reset,load,library,openCall,closed,choose,payload,beginCreate,beginEdit,retryCallLoad,edit,starter,duplicate,update,updateVariable,save,remove,cancelDelete};
})();
