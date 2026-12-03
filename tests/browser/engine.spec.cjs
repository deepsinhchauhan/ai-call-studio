const {test,expect}=require('@playwright/test');
async function setup(page){
  const state={tests:[],saved:null,keys:[],fail:false};
  await page.route('**/api/**',async route=>{
    const req=route.request(),path=new URL(req.url()).pathname;
    if(req.headers().authorization!=='Bearer engine-ui-test')return route.fulfill({status:401,json:{}});
    if(path==='/api/settings'){
      if(req.method()==='PUT')state.saved=req.postDataJSON();
      return route.fulfill({json:state.saved||{system_instruction:'Ask concise questions',greeting:'Disclose AI and ask permission',language:'Hindi'}});
    }
    if(path==='/api/capabilities')return route.fulfill({json:{outgoing:false,hangup:true}});
    if(path==='/api/gateway')return route.fulfill({json:{state:'offline'}});
    if(path==='/api/calls')return route.fulfill({json:[]});
    if(path==='/api/engine')return route.fulfill({json:{credentials:{gemini:true,groq:false},gemini_models:['gemini-3.8-live'],speech_configured:true,local_llm_configured:false}});
    if(path==='/api/engine/models')return route.fulfill({json:req.postDataJSON().profile_id==='gemini'?{models:['gemini-3.8-live','gemini-next-live'],summary_models:['gemini-3.8-live','gemini-next-live','gemini-3.8-flash']}:{models:['available-model','backup-model']}});
    if(path==='/api/engine/test'){
      state.tests.push(req.postDataJSON());
      return route.fulfill({json:state.fail?{ok:false,error:'rate_limited',latency_ms:80}:{ok:true,latency_ms:80}});
    }
    if(path==='/api/engine/credentials'){state.keys.push(req.postDataJSON());return route.fulfill({json:{configured:true}})}
    return route.fulfill({status:404,json:{}});
  });
  await page.goto('/');await page.getByLabel('Dashboard password').fill('engine-ui-test');await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page.getByRole('heading',{level:1})).toHaveText('Call overview');
  if(await page.getByRole('button',{name:'Open navigation'}).isVisible())await page.getByRole('button',{name:'Open navigation'}).click();
  await page.locator('.main-nav').getByRole('button',{name:'Agent settings'}).click();
  await expect(page.getByLabel('Engine preference')).toHaveValue('auto');return state;
}

test('draft keys and selected models can be tested, keys stay out of preferences',async({page})=>{
  const state=await setup(page);
  await page.getByLabel('Gemini API key',{exact:true}).fill('private-ui-key');
  await page.locator('#test-gemini').click();await expect(page.locator('#test-result-gemini')).toHaveText('Connected · 80 ms');
  expect(state.tests[0].api_key).toBe('private-ui-key');
  await page.getByRole('button',{name:'Refresh supported Live models'}).click();
  await page.getByLabel('Gemini Live model').selectOption('gemini-next-live');
  await page.getByLabel('Gemini summary model').selectOption('gemini-next-live');
  await page.getByLabel('Reasoning model',{exact:true}).fill('available-model');
  await page.getByLabel('API key',{exact:true}).fill('groq-ui-key');
  await page.locator('#test-groq').click();await expect(page.locator('#test-result-groq')).toHaveText('Connected · 80 ms');
  expect(state.tests[1].engine.llm_profiles[0].model).toBe('available-model');
  await page.locator('#test-summary').click();await expect(page.locator('#test-result-summary')).toHaveText('Connected · 80 ms');
  expect(state.tests[2].engine.gemini_model).toBe('gemini-next-live');
  expect(state.tests[2].purpose).toBe('summary');
  await page.getByLabel('Maximum call duration (seconds)').fill('120');
  await page.getByLabel('Maximum call duration (seconds)').press('Tab');
  await page.getByRole('button',{name:'Save settings',exact:true}).click();
  await expect.poll(()=>state.keys.length).toBe(2);
  expect(state.saved.engine.max_call_seconds).toBe(120);
  expect(state.saved.engine.gemini_model).toBe('gemini-next-live');
  expect(state.saved.engine.summary_gemini_model).toBe('gemini-next-live');
  expect(JSON.stringify(state.saved)).not.toContain('private-ui-key');expect(JSON.stringify(state.saved)).not.toContain('groq-ui-key');
});

test('custom provider and fallback model remain editable and isolated from discard',async({page})=>{
  await setup(page);await page.getByRole('button',{name:'Add LLM provider / model'}).click();
  await page.locator('.engine-profile').filter({hasText:'New LLM provider'}).locator('summary').click();
  await page.locator('#provider-name-provider_1').fill('Backup brain');
  await page.locator('#provider-url-provider_1').fill('https://inference.example/v1');
  await page.locator('#provider-model-provider_1').fill('another-model');
  await page.getByLabel('Second fallback (optional)').selectOption('provider_1');
  await expect(page.locator('#enginePathPreview')).toContainText('Backup brain');
  await page.getByRole('button',{name:'Discard changes',exact:true}).click();
  await expect(page.getByLabel('Second fallback (optional)')).toHaveValue('');
  await expect(page.locator('#provider-name-provider_1')).toHaveCount(0);
});

test('connection failures remain visible without discarding edits',async({page})=>{
  const state=await setup(page);state.fail=true;
  await page.getByLabel('Reasoning model',{exact:true}).fill('chosen-model');
  await page.locator('#test-groq').click();
  await expect(page.locator('#test-result-groq')).toContainText('Connection failed · rate limited');
  await expect(page.getByLabel('Reasoning model',{exact:true})).toHaveValue('chosen-model');
  await expect(page.locator('#test-groq')).toBeEnabled();
});

for(const width of [1440,768,390])test(`engine settings fit at ${width}px`,async({page})=>{
  await page.setViewportSize({width,height:900});await setup(page);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:`.artifacts/screenshots/engine-${width}.png`,fullPage:true});
  await page.screenshot({path:`.artifacts/screenshots/engine-${width}-viewport.png`});
});


test('conversation history shows saved preference, actual engine and switch reason',async({page})=>{
  await setup(page);
  await page.evaluate(()=>{
    refresh=async()=>{};
    const cfg=EngineUI.defaults();cfg.llm_profiles[0].model='available-model';
    const record=adapt({id:'12345678-1234-4234-8234-123456789abc',status:'ended',direction:'incoming',started_at:'2026-12-03T10:00:00Z',ended_at:'2026-12-03T10:01:00Z',summary_status:'ready',engine_mode:'auto',engine_config:cfg,initial_provider:'gemini',final_provider:'pipeline_groq',failover_reason:'quota_exhausted',provider_switches:[{from:'gemini',to:'pipeline_groq',reason:'quota_exhausted',elapsed_ms:15000}]});
    calls=[record];selected=record.id;page='Call history';tab='Details';render();
  });
  await expect(page.locator('.engine-history')).toContainText('Preference usedAuto');
  await expect(page.locator('.engine-history')).toContainText('Local speech + Groq');
  await expect(page.locator('.engine-history')).toContainText('available-model');
  await expect(page.locator('.engine-history')).toContainText('quota exhausted');
});


test('Flash stays available for an explicitly selected text summary model',async({page})=>{
  const state=await setup(page);
  await page.getByRole('button',{name:'Refresh supported Live models'}).click();
  await expect(page.getByLabel('Gemini Live model').locator('option[value="gemini-3.8-flash"]')).toHaveCount(0);
  await page.getByLabel('Gemini summary model').selectOption('gemini-3.8-flash');
  await page.locator('#test-summary').click();
  await expect(page.locator('#test-result-summary')).toContainText('Connected');
  expect(state.tests[0].purpose).toBe('summary');
  expect(state.tests[0].engine.summary_gemini_model).toBe('gemini-3.8-flash');
  await page.getByRole('button',{name:'Save settings',exact:true}).click();
  await expect.poll(()=>state.saved?.engine.summary_gemini_model).toBe('gemini-3.8-flash');
});
