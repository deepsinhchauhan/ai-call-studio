const {test,expect}=require('@playwright/test');
const A='11111111-1111-4111-8111-111111111111',B='22222222-2222-4222-8222-222222222222',C='33333333-3333-4333-8333-333333333333';
function call(id,time,overrides={}){const started_at=`2026-12-02T${time}`;return {id,started_at,ended_at:new Date(Date.parse(started_at+'Z')+90000).toISOString(),status:'ended',direction:'incoming',summary:'Summary '+id,summary_status:'ready',transcript:[],...overrides}}
async function setup(page,initial){
  const state={rows:initial,templates:[],requests:[],outgoing:true,gateway:{state:'online',connected:true,in_call:false}};
  await page.route('**/api/**',async route=>{
    const request=route.request(),url=new URL(request.url()),resource=url.pathname.slice(4);
    if(request.headers().authorization!=='Bearer local-browser-test')return route.fulfill({status:401,json:{}});
    if(resource==='/settings'){
      if(request.method()==='PUT'){
        state.requests.push({resource,body:request.postDataJSON()});
        if(state.saveGate){state.saveBlocked=true;await state.saveGate}
        if(state.failSettingsSave)return route.fulfill({status:503,json:{detail:'Settings could not be saved'}});
      }
      return route.fulfill({json:request.method()==='PUT'?request.postDataJSON():{system_instruction:'Helpful',language:'English',greeting:'Ask consent'}});
    }
    if(resource==='/templates'){
      if(request.method()==='POST'){const template={...request.postDataJSON(),id:A,revision:1};state.templates.push(template);return route.fulfill({status:201,json:template})}
      return route.fulfill({json:state.templates});
    }
    if(resource==='/capabilities')return route.fulfill({json:{outgoing:state.outgoing,hangup:true}});
    if(resource==='/gateway')return state.failGateway?route.fulfill({status:503,json:{}}):route.fulfill({json:state.gateway});
    if(resource==='/calls'&&request.method()==='GET')return state.failCalls?route.fulfill({status:503,json:{detail:'Service unavailable'}}):route.fulfill({json:state.rows.map(({transcript,...row})=>row)});
    if(request.method()==='DELETE'){
      state.requests.push({resource,body:null});state.rows=state.rows.filter(c=>resource!=='/calls/'+c.id);
      return route.fulfill({json:{deleted:true}});
    }
    if(request.method()==='POST'){
      state.requests.push({resource,body:request.postDataJSON()});
      if(resource==='/calls'){
        const requestBody=request.postDataJSON(),template=state.templates.find(t=>t.id===requestBody.template_id),body={...template,...requestBody};delete body.id;state.rows.unshift(call(C,'13:00:00',{...body,status:'dialing',direction:'outgoing',control_ready:false}));
        return route.fulfill({status:202,json:{id:C,status:'dialing'}});
      }
      const summaryCall=state.rows.find(c=>resource==='/calls/'+c.id+'/summarize');
      if(summaryCall)summaryCall.summary_status='generating';
      return route.fulfill({status:202,json:{requested:true}});
    }
    const row=state.rows.find(c=>resource==='/calls/'+c.id);
    if(row&&state.pauseId===row.id){state.blocked=true;await state.gate;state.pauseId=null}
    return route.fulfill({status:row?200:404,json:row||{}});
  });
  await page.goto('/');await page.getByLabel('Dashboard password').fill('local-browser-test');await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page.locator('.call-row')).toHaveCount(initial.length);
  return state;
}
async function refresh(page){await page.evaluate(()=>refresh(true))}

test('endpoint badge automatically follows online and offline without changing the conversation',async({page})=>{
  const state=await setup(page,[call(A,'10:00:00')]);
  await expect(page.locator('#gatewayStatus')).toContainText('Phone connected');
  state.gateway={state:'offline',connected:false,in_call:false};
  await expect(page.locator('#gatewayStatus')).toContainText('Phone offline');
  await expect(page.locator('.call-row.selected')).toHaveAttribute('onclick',`selectCall('${A}')`);
  state.gateway={state:'online',connected:true,in_call:true};
  await expect(page.locator('#gatewayStatus')).toContainText('Phone connected');
  await expect(page.locator('#gatewayStatus')).toHaveAttribute('title',/connected and in use/);
});

test('failed endpoint check clears stale online status and keeps unsaved settings',async({page})=>{
  const state=await setup(page,[call(A,'10:00:00')]);
  await page.locator('.main-nav').getByRole('button',{name:'Agent settings'}).click();
  await page.getByLabel('System instructions').fill('An unsaved edit');
  state.failGateway=true;
  await expect(page.locator('#gatewayStatus')).toContainText('Status unavailable');
  await expect(page.getByLabel('System instructions')).toHaveValue('An unsaved edit');
  state.failGateway=false;
  await expect(page.locator('#gatewayStatus')).toContainText('Phone connected');
});

test('newest default, full numbers, names, filters and search retain ordering',async({page})=>{
  await setup(page,[call(A,'10:00:00',{phone_number:'+919876543210',contact_name:'Saved name'}),call(B,'11:00:00',{phone_number:'+442079460018',direction:'outgoing'})]);
  await expect(page.locator('.call-row').first()).toHaveAttribute('onclick',`selectCall('${B}')`);
  await expect(page.locator('.call-row.selected')).toHaveAttribute('onclick',`selectCall('${B}')`);
  await expect(page.locator('.detail-title')).toContainText('+442079460018');
  await page.screenshot({path:'.artifacts/screenshots/dashboard-desktop.png',fullPage:true});
  await page.getByRole('button',{name:'Incoming',exact:true}).click();await expect(page.locator('.call-row')).toHaveCount(1);
  await expect(page.locator('.call-row')).toContainText('Saved name');await expect(page.locator('.call-row')).toContainText('+919876543210');
  await page.getByRole('button',{name:'All',exact:true}).click();await page.getByLabel('Search calls').fill('9876543210');
  await expect(page.locator('.call-row')).toHaveCount(1);await page.getByLabel('Search calls').fill('Saved name');await expect(page.locator('.call-row')).toHaveCount(1);
});

test('new incoming call surfaces without replacing manually selected history',async({page})=>{
  const state=await setup(page,[call(A,'10:00:00'),call(B,'11:00:00')]);
  await page.locator(`[onclick="selectCall('${A}')"]`).click();
  state.rows.push(call(C,'13:00:00',{status:'active',ended_at:null,phone_number:'+919876543210',control_ready:true}));await refresh(page);
  await expect(page.locator('.call-row.selected')).toHaveAttribute('onclick',`selectCall('${A}')`);
  await expect(page.locator('.live-strip')).toContainText('+919876543210');
  await page.getByRole('button',{name:'View call'}).click();await expect(page.locator('#messages')).toBeVisible();
  await expect(page.getByRole('button',{name:'End call',exact:true})).toBeVisible();
});

test('automatic selection follows a new incoming call',async({page})=>{
  const state=await setup(page,[call(A,'10:00:00')]);
  state.rows.push(call(B,'11:00:00',{status:'active',ended_at:null}));await refresh(page);
  await expect(page.locator('.call-row.selected')).toHaveAttribute('onclick',`selectCall('${B}')`);
  await expect(page.locator('#messages')).toBeVisible();
});

test('live transcript follows bottom and preserves a reader scrolled upward',async({page})=>{
  const transcript=Array.from({length:35},(_,i)=>({seq:i+1,speaker:i%2?'agent':'caller',message:'Message '+i+' '+('content '.repeat(12)),elapsed_ms:i*2000}));
  const state=await setup(page,[call(A,'10:00:00',{status:'active',ended_at:null,transcript})]);
  const distance=()=>page.locator('#messages').evaluate(el=>el.scrollHeight-el.clientHeight-el.scrollTop);
  await expect.poll(distance).toBeLessThan(3);
  state.rows[0].transcript.push({seq:36,speaker:'agent',message:'New message',elapsed_ms:72000});await refresh(page);
  await expect.poll(distance).toBeLessThan(3);
  await page.locator('#messages').evaluate(el=>el.scrollTop=80);
  state.rows[0].transcript.push({seq:37,speaker:'caller',message:'Another message',elapsed_ms:74000});await refresh(page);
  expect(await page.locator('#messages').evaluate(el=>el.scrollTop)).toBe(80);
});

test('outgoing form sends per-call instructions and end control targets its ID',async({page})=>{
  const state=await setup(page,[call(A,'10:00:00')]);
  await page.getByRole('button',{name:'New Call',exact:true}).click();
  await page.getByLabel('Recipient phone number').fill('+919876543210');await page.getByLabel('Contact name (optional)').fill('Delivery contact');await page.getByRole('button',{name:'Add call template'}).click();await page.getByLabel('Template name',{exact:true}).fill('Delivery');await page.getByLabel('Purpose of the call').fill('Arrange delivery');
  await page.getByLabel('Custom AI instructions').fill('Ask for tomorrow');await page.getByLabel('Information to collect').fill('Arrival time');
  await page.getByLabel('Language',{exact:true}).selectOption('Gujarati');
  await page.getByLabel('Optional greeting').fill('Hello, I am calling about a delivery.');
  await page.getByLabel('Expected outcome').fill('Confirm a delivery window');
  await page.getByRole('button',{name:'Save template',exact:true}).click();await expect(page.getByRole('radio',{name:'Delivery',exact:true})).toBeChecked();
  await page.getByRole('button',{name:'Start call',exact:true}).click();
  await expect.poll(()=>state.requests.length).toBe(1);
  expect(state.templates[0].instructions).toBe('Ask for tomorrow');
  expect(state.templates[0].collect_fields).toBe('Arrival time');
  expect(state.templates[0].expected_outcome).toBe('Confirm a delivery window');
  expect(state.templates[0].language).toBe('Gujarati');
  expect(state.requests[0].body.contact_name).toBe('Delivery contact');
  await page.getByRole('button',{name:'End call',exact:true}).click();
  await expect.poll(()=>state.requests.length).toBe(2);
  expect(state.requests[1].resource).toBe('/calls/'+C+'/hangup');
});

test('changing an auto-filled number clears its old contact name but preserves manual names',async({page})=>{
  await setup(page,[call(A,'10:00:00',{phone_number:'+919876543210',contact_name:'Saved contact'})]);
  await page.getByRole('button',{name:'New Call',exact:true}).click();
  const number=page.getByLabel('Recipient phone number'),name=page.getByLabel('Contact name (optional)');
  await number.fill('+919876543210');await name.click();await expect(name).toHaveValue('Saved contact');
  await number.fill('+919876543211');await name.click();await expect(name).toHaveValue('');
  await name.fill('Manually entered');await number.fill('+919876543212');await name.click();await expect(name).toHaveValue('Manually entered');
});

test('mobile layout has no horizontal overflow',async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await setup(page,[call(A,'10:00:00',{phone_number:'+919876543210',contact_name:'Saved name'})]);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await page.screenshot({path:'.artifacts/screenshots/dashboard-mobile.png',fullPage:true});
});

test('a delayed detail response cannot overwrite a newer manual selection',async({page})=>{
  const state=await setup(page,[call(A,'11:00:00',{phone_number:'+919876543210'}),call(B,'10:00:00',{phone_number:'+442079460018'})]);
  let release;state.pauseId=A;state.gate=new Promise(resolve=>release=resolve);
  const pending=page.evaluate(()=>refresh(true));
  await expect.poll(()=>state.blocked).toBe(true);
  await page.locator(`[onclick="selectCall('${B}')"]`).click();
  release();await pending;
  await expect(page.locator('.detail-title')).toContainText('+442079460018');
  await expect(page.locator('.summary-box')).toContainText('Summary '+B);
});

test('password Show/Hide preserves input and never submits the login',async({page})=>{
  let requests=0;page.on('request',request=>{if(request.url().includes('/api/'))requests++});
  await page.goto('/');const input=page.getByLabel('Dashboard password');
  await input.fill('visibility-test-only');await expect(input).toHaveAttribute('type','password');
  await page.getByRole('button',{name:'Show password',exact:true}).click();
  await expect(input).toHaveAttribute('type','text');await expect(input).toHaveValue('visibility-test-only');
  await expect(page.getByRole('button',{name:'Hide password',exact:true})).toHaveAttribute('aria-pressed','true');
  await page.getByRole('button',{name:'Hide password',exact:true}).press('Enter');
  await expect(input).toHaveAttribute('type','password');expect(requests).toBe(0);
});

test('login rejection keeps password and allows retry',async({page})=>{
  await page.route('**/api/settings',route=>route.fulfill({status:401,json:{detail:'Authentication required'}}));
  await page.goto('/');await page.getByLabel('Dashboard password').fill('incorrect-test-only');
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page.getByRole('alert')).toContainText('Authentication required');
  await expect(page.getByLabel('Dashboard password')).toHaveValue('incorrect-test-only');
  await expect(page.getByRole('button',{name:'Sign in',exact:true})).toBeEnabled();
});

test('assistant settings preview, save and discard remain functional',async({page})=>{
  const state=await setup(page,[call(A,'10:00:00')]);
  await page.getByRole('button',{name:'Agent settings',exact:true}).click();
  await expect(page.getByRole('heading',{level:1})).toHaveText('Agent settings');
  await page.getByLabel('System instructions').fill('Help arrange a delivery.');
  await page.getByLabel('Incoming greeting').fill('Hello, may I help with your appointment?');
  await expect(page.locator('#greetingPreview')).toHaveText('Hello, may I help with your appointment?');
  await page.getByLabel('Preferred language').selectOption('Gujarati');
  await page.getByRole('button',{name:'Save settings',exact:true}).click();
  await expect.poll(()=>state.requests.length).toBe(1);
  expect(state.requests[0].body).toMatchObject({system_instruction:'Help arrange a delivery.',greeting:'Hello, may I help with your appointment?',language:'Gujarati',engine:{mode:'auto',gemini_model:'gemini-3.8-live'}});
  await expect(page.getByRole('heading',{level:1})).toHaveText('Call overview');
  await page.getByRole('button',{name:'Agent settings',exact:true}).click();
  await page.getByLabel('System instructions').fill('Unsaved change');
  await page.getByRole('button',{name:'Discard changes',exact:true}).click();
  await expect(page.getByLabel('System instructions')).toHaveValue('Help arrange a delivery.');
});

for(const origin of ['Overview','Call history','Live calls']){
  test(`saving settings returns to ${origin}`,async({page})=>{
    const state=await setup(page,[call(A,'10:00:00')]);
    await page.getByRole('button',{name:origin,exact:true}).click();
    await page.getByRole('button',{name:'Agent settings',exact:true}).click();
    // Re-entering the current menu item must not overwrite the return destination.
    await page.getByRole('button',{name:'Agent settings',exact:true}).click();
    await page.getByRole('button',{name:'Save settings',exact:true}).click();
    await expect(page.getByRole('heading',{level:1})).toHaveText(origin==='Overview'?'Call overview':origin);
    expect(state.requests).toHaveLength(1);
    await expect(page.getByRole('status')).toContainText('Settings saved');
  });
}

test('saving returns to the same historical selection, filter and search',async({page})=>{
  await setup(page,[call(A,'11:00:00',{phone_number:'+919876543210',contact_name:'Saved name'}),call(B,'10:00:00',{phone_number:'+919876543211',contact_name:'Saved older call'})]);
  await page.getByRole('button',{name:'Call history',exact:true}).click();
  await page.getByRole('button',{name:'Incoming',exact:true}).click();
  await page.getByLabel('Search calls').fill('Saved');
  await page.locator(`[onclick="selectCall('${B}')"]`).click();
  await page.getByRole('tab',{name:'Transcript'}).click();
  await page.getByRole('button',{name:'Agent settings',exact:true}).click();
  await page.getByRole('button',{name:'Save settings',exact:true}).click();
  await expect(page.getByRole('heading',{level:1})).toHaveText('Call history');
  await expect(page.getByLabel('Search calls')).toHaveValue('Saved');
  await expect(page.getByRole('button',{name:'Incoming',exact:true})).toHaveAttribute('aria-pressed','true');
  await expect(page.locator('.call-row.selected')).toHaveAttribute('onclick',`selectCall('${B}')`);
  await expect(page.getByRole('tab',{name:'Transcript'})).toHaveAttribute('aria-selected','true');
});

test('failed settings save keeps edits and does not navigate away',async({page})=>{
  const state=await setup(page,[call(A,'10:00:00')]);state.failSettingsSave=true;
  await page.getByRole('button',{name:'Call history',exact:true}).click();
  await page.getByRole('button',{name:'Agent settings',exact:true}).click();
  await page.getByLabel('System instructions').fill('Keep these unsaved instructions.');
  await page.getByRole('button',{name:'Save settings',exact:true}).click();
  await expect(page.locator('.notice')).toContainText('Settings could not be saved');
  await expect(page.getByRole('heading',{level:1})).toHaveText('Agent settings');
  await expect(page.getByLabel('System instructions')).toHaveValue('Keep these unsaved instructions.');
  await expect(page.getByRole('button',{name:'Save settings',exact:true})).toBeEnabled();
});

test('a delayed save does not override navigation made while waiting',async({page})=>{
  const state=await setup(page,[call(A,'10:00:00')]);let release;
  state.saveGate=new Promise(resolve=>release=resolve);
  await page.getByRole('button',{name:'Agent settings',exact:true}).click();
  await page.getByRole('button',{name:'Save settings',exact:true}).click();
  await expect.poll(()=>state.saveBlocked).toBe(true);
  await expect(page.getByRole('button',{name:'Saving…',exact:true})).toBeDisabled();
  await page.getByRole('button',{name:'Call history',exact:true}).click();release();
  await expect(page.getByRole('status')).toContainText('Settings saved');
  await expect(page.getByRole('heading',{level:1})).toHaveText('Call history');
});

test('mobile navigation and conversation back flow work by keyboard',async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await setup(page,[call(A,'10:00:00',{phone_number:'+919876543210',contact_name:'Saved name'})]);
  await expect(page.locator('.conversation-list')).toBeVisible();await expect(page.locator('.conversation-detail')).toBeHidden();
  await page.locator('.call-row').click();await expect(page.locator('.conversation-detail')).toBeVisible();
  await expect(page.locator('.conversation-list')).toBeHidden();
  await page.getByRole('button',{name:'All conversations',exact:true}).click();await expect(page.locator('.conversation-list')).toBeVisible();
  await page.getByRole('button',{name:'Open navigation',exact:true}).click();
  await expect(page.getByRole('navigation',{name:'Main navigation'})).toBeVisible();
  await page.getByRole('button',{name:'Agent settings',exact:true}).click();
  await expect(page.getByRole('heading',{level:1})).toHaveText('Agent settings');
  await expect(page.locator('.side')).toBeHidden();
  await page.getByRole('button',{name:'Open navigation',exact:true}).click();await page.keyboard.press('Escape');
  await expect(page.getByRole('button',{name:'Open navigation',exact:true})).toBeFocused();
});

test('call dialog traps focus, closes with Escape and does not call on cancel',async({page})=>{
  const state=await setup(page,[call(A,'10:00:00')]);
  await page.getByRole('button',{name:'New Call',exact:true}).click();
  await expect(page.getByLabel('Recipient phone number')).toBeFocused();
  await expect(page.locator('#app')).toHaveAttribute('inert','');
  const cancel=page.getByRole('button',{name:'Cancel',exact:true});await cancel.focus();await page.keyboard.press('Tab');
  await expect(page.getByRole('button',{name:'Close new call',exact:true})).toBeFocused();
  await page.keyboard.press('Escape');await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.locator('#app')).not.toHaveAttribute('inert','');
  await expect(page.getByRole('button',{name:'New Call',exact:true})).toBeFocused();
  expect(state.requests).toHaveLength(0);
});

test('empty workspace and empty live state have useful real actions',async({page})=>{
  await setup(page,[]);
  await expect(page.locator('.stat strong').first()).toHaveText('0');
  await expect(page.locator('.empty-workspace')).toBeVisible();
  await page.getByRole('button',{name:'Configure your assistant'}).click();
  await expect(page.getByLabel('System instructions')).toBeVisible();
  await page.getByRole('button',{name:'Live calls',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Nothing on the line right now.'})).toBeVisible();
  await page.getByRole('button',{name:'Browse call history'}).click();
  await expect(page.getByRole('heading',{level:1})).toHaveText('Call history');
});

test('conversation tabs support arrow keys without losing the selected call',async({page})=>{
  await setup(page,[call(A,'10:00:00')]);
  await page.getByRole('tab',{name:'Summary',exact:true}).focus();await page.keyboard.press('ArrowRight');
  await expect(page.getByRole('tab',{name:/Transcript/})).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#messages')).toBeVisible();await page.keyboard.press('ArrowRight');
  await expect(page.getByRole('heading',{name:'Call information'})).toBeVisible();
  await page.keyboard.press('Home');await expect(page.getByRole('tab',{name:'Summary',exact:true})).toBeFocused();
});

test('refresh failure keeps conversations and clears its notice on recovery',async({page})=>{
  const state=await setup(page,[call(A,'10:00:00')]);state.failCalls=true;await refresh(page);
  await expect(page.locator('.connection-notice')).toContainText('Service unavailable');
  await expect(page.locator('.call-row')).toHaveCount(1);state.failCalls=false;await refresh(page);
  await expect(page.locator('.connection-notice')).toHaveCount(0);await expect(page.locator('.call-row')).toHaveCount(1);
});

test('summary retry changes state and export contains the selected conversation',async({page})=>{
  const state=await setup(page,[call(A,'10:00:00',{summary:null,summary_status:'failed',transcript:[{seq:1,speaker:'caller',message:'Please confirm tomorrow.',elapsed_ms:1000}]})]);
  await page.getByRole('button',{name:'Retry summary',exact:true}).click();
  await expect.poll(()=>state.requests.length).toBe(1);expect(state.requests[0].resource).toBe('/calls/'+A+'/summarize');
  await expect(page.getByRole('button',{name:'Generating summary…',exact:true})).toBeDisabled();
  const pending=page.waitForEvent('download');await page.getByRole('button',{name:'Export text',exact:true}).click();
  const download=await pending;expect(download.suggestedFilename()).toBe('call-'+A+'.txt');
  const stream=await download.createReadStream();let text='';for await(const chunk of stream)text+=chunk;
  expect(text).toContain('Please confirm tomorrow.');expect(text).toContain('TRANSCRIPT');
});

test('deleting a historical call targets that record and selects the next one',async({page})=>{
  const state=await setup(page,[call(A,'11:00:00'),call(B,'10:00:00')]);
  await page.getByRole('tab',{name:'Details',exact:true}).click();page.once('dialog',dialog=>dialog.accept());
  await page.getByRole('button',{name:'Delete record',exact:true}).click();
  await expect(page.locator('.call-row')).toHaveCount(1);expect(state.requests[0].resource).toBe('/calls/'+A);
  await expect(page.locator('.call-row.selected')).toHaveAttribute('onclick',`selectCall('${B}')`);
});

for(const width of [320,390,768,1024,1440,1920]){
  test(`all major screens fit at ${width}px`,async({page})=>{
    await page.setViewportSize({width,height:900});
    await page.goto('/');await expect(page.getByRole('heading',{level:1})).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await setup(page,[call(A,'10:00:00',{phone_number:'+919876543210',contact_name:'Saved name'})]);
    for(const name of ['Overview','Call history','Agent settings','Live calls']){
      if(width<=900)await page.getByRole('button',{name:'Open navigation',exact:true}).click();
      await page.getByRole('button',{name,exact:true}).click();
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
      await expect(page.getByRole('heading',{level:1})).toBeVisible();
    }
    await page.getByRole('button',{name:'New Call',exact:true}).click();
    await expect(page.getByRole('dialog')).toBeVisible();
    expect(await page.getByRole('dialog').evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
    await page.getByRole('button',{name:'Add call template'}).focus();
    const field=await page.getByRole('button',{name:'Add call template'}).boundingBox(),footer=await page.locator('.modal-actions').boundingBox();
    expect(field.y+field.height).toBeLessThanOrEqual(footer.y+2);
    await page.keyboard.press('Escape');
  });
}
