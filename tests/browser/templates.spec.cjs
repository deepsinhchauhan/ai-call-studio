const {test,expect}=require('@playwright/test');
const fs=require('node:fs/promises');
const ID='a1111111-1111-4111-8111-111111111111',SALES='a2222222-2222-4222-8222-222222222222';
const hr={id:ID,revision:1,name:'Interview availability',category:'HR',objective:'Interview for {{role}}',instructions:'Ask about {{date}}. Confirm attendance.',collect_fields:'Availability on {{date}}; alternative slot',expected_outcome:'Confirmed interview slot',greeting:'',language:'English',variables:[{key:'role',label:'Role',default_value:'Designer'},{key:'date',label:'Interview date',default_value:'Friday at 3 PM IST'}]};
const sales={...hr,id:SALES,name:'Sales qualification',category:'Sales',objective:'Qualify interest in the product',instructions:'Ask about needs and timeline.',collect_fields:'Interest; timeline; next step',variables:[]};
async function setup(page,initial=[hr,sales]){
  const state={templates:structuredClone(initial),posts:[],deletes:[],failLoad:false,failSave:false,failDelete:false,failCall:false,sequence:3};
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.route('**/api/**',async route=>{
    const req=route.request(),path=new URL(req.url()).pathname.slice(4),method=req.method();
    if(req.headers().authorization!=='Bearer template-browser-test')return route.fulfill({status:401,json:{}});
    if(path==='/settings')return route.fulfill({json:{system_instruction:'Be helpful',greeting:'Ask permission',language:'English'}});
    if(path==='/capabilities')return route.fulfill({json:{outgoing:true,hangup:true}});
    if(path==='/gateway')return route.fulfill({json:{state:'online',connected:true}});
    if(path==='/calls'&&method==='GET')return route.fulfill({json:[]});
    if(path==='/calls'&&method==='POST'){
      state.posts.push(req.postDataJSON());
      return route.fulfill({status:409,json:{detail:state.failCall?'This template changed. Reopen New Call to review the latest version.':'The gateway already has a call'}});
    }
    if(path==='/templates'&&method==='GET')return route.fulfill(state.failLoad?{status:503,json:{detail:'Service unavailable'}}:{json:state.templates});
    if(path.startsWith('/templates')){
      if(method==='DELETE'){
        state.deletes.push(path);
        if(state.failDelete)return route.fulfill({status:503,json:{detail:'Template could not be deleted'}});
        if(state.deleteGate)await state.deleteGate;
      }
      if(state.failSave)return route.fulfill({status:503,json:{detail:'Template could not be saved'}});
      if(state.saveGate)await state.saveGate;
      if(method==='POST'){
        const template={...req.postDataJSON(),id:`a${state.sequence++}000000-0000-4000-8000-000000000000`,revision:1};
        state.templates.unshift(template);return route.fulfill({status:201,json:template});
      }
      const template=state.templates.find(t=>path==='/templates/'+t.id);
      if(!template)return route.fulfill({status:404,json:{detail:'Template not found'}});
      if(method==='DELETE'){state.templates=state.templates.filter(t=>t!==template);return route.fulfill({json:{deleted:true}})}
      Object.assign(template,req.postDataJSON(),{revision:template.revision+1});return route.fulfill({json:template});
    }
    return route.fulfill({status:404,json:{}});
  });
  await page.goto('/');await page.getByLabel('Dashboard password').fill('template-browser-test');await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page.getByRole('heading',{level:1})).toHaveText('Call overview');
  return {state,errors};
}
async function requestDelete(page){
  await page.getByRole('button',{name:'Delete template',exact:true}).click();
  const confirmation=page.getByRole('alertdialog',{name:'Delete template?',exact:true});
  await expect(confirmation).toBeVisible();return confirmation;
}
async function confirmDelete(page){const confirmation=await requestDelete(page);await confirmation.getByRole('button',{name:'Yes, delete',exact:true}).click()}
async function nav(page){if(await page.getByRole('button',{name:'Open navigation'}).isVisible())await page.getByRole('button',{name:'Open navigation'}).click();await page.getByRole('button',{name:'Call templates',exact:true}).click();await expect(page.locator('.template-card')).toHaveCount(2)}

test('saved defaults let an HR call start with only a new phone number',async({page})=>{
  const {state,errors}=await setup(page);await page.getByRole('button',{name:'New Call',exact:true}).click();
  await page.getByRole('radio',{name:'Interview availability',exact:true}).check();
  await page.getByLabel('Recipient phone number').fill('9876543210');
  await expect(page.getByLabel('Role',{exact:true})).toHaveValue('Designer');await expect(page.getByLabel('Role',{exact:true})).toBeHidden();
  await page.getByRole('button',{name:'Start call',exact:true}).click();
  expect(state.posts).toEqual([{phone_number:'9876543210',contact_name:null,template_id:ID,template_revision:1,template_variables:{role:'Designer',date:'Friday at 3 PM IST'}}]);
  expect(errors).toEqual([]);
});

test('empty template copy is shown once and switches to the list after creation and back after deletion',async({page})=>{
  await setup(page,[]);await page.getByRole('button',{name:'New Call',exact:true}).click();
  const picker=page.locator('.call-template-picker');
  await expect(picker.getByRole('heading')).toHaveText('No call templates yet');
  await expect(picker.getByText('Use the + button to add your first set of instructions.',{exact:true})).toHaveCount(1);
  await expect(picker).not.toContainText('Select the approach for this conversation');
  await expect(page.locator('#callTemplateChoices')).toBeHidden();
  await expect(page.getByRole('button',{name:'Start call',exact:true})).toBeDisabled();
  await fs.mkdir('.artifacts/templates',{recursive:true});
  await page.screenshot({path:'.artifacts/templates/empty-template-1440.png'});
  await page.setViewportSize({width:390,height:844});await page.screenshot({path:'.artifacts/templates/empty-template-390.png'});
  await page.getByRole('button',{name:'Add call template',exact:true}).click();
  await page.getByLabel('Template name',{exact:true}).fill('Interview');await page.getByLabel('Purpose of the call').fill('Confirm availability');
  await page.getByRole('button',{name:'Save template',exact:true}).click();
  await expect(picker.getByRole('heading')).toHaveText('Call templates');
  await expect(page.locator('#callTemplatesHelp')).toBeHidden();
  await expect(page.getByRole('radio',{name:'Interview',exact:true})).toBeChecked();
  await expect(page.getByRole('button',{name:'Start call',exact:true})).toBeEnabled();
  await page.getByRole('button',{name:'Edit Interview',exact:true}).click();await confirmDelete(page);
  await expect(picker.getByRole('heading')).toHaveText('No call templates yet');
  await expect(page.getByRole('button',{name:'Start call',exact:true})).toBeDisabled();
});

test('a failed template load shows a retry rather than an empty-library message',async({page})=>{
  const {state}=await setup(page,[]);state.failLoad=true;
  await page.getByRole('button',{name:'New Call',exact:true}).click();
  await expect(page.getByRole('button',{name:'Retry loading templates',exact:true})).toBeVisible();
  await expect(page.locator('#callTemplatesTitle')).toHaveText('Call templates');
  await expect(page.locator('#callTemplatesHelp')).toBeHidden();
  await expect(page.getByRole('dialog')).not.toContainText('No call templates yet');
  state.failLoad=false;await page.getByRole('button',{name:'Retry loading templates',exact:true}).click();
  await expect(page.locator('#callTemplatesTitle')).toHaveText('No call templates yet');
});

test('mouse selection has no inner outline and keyboard focus frames the whole template row',async({page})=>{
  await page.setViewportSize({width:900,height:780});await setup(page);
  await page.getByRole('button',{name:'New Call',exact:true}).click();
  const radio=page.getByRole('radio',{name:'Interview availability',exact:true});
  await radio.check();
  const outlines=()=>radio.evaluate(input=>({input:getComputedStyle(input).outlineStyle,
    label:getComputedStyle(input.closest('label')).outlineStyle,
    row:getComputedStyle(input.closest('.call-template-choice-row')).outlineStyle}));
  expect(await outlines()).toEqual({input:'none',label:'none',row:'none'});
  await fs.mkdir('.artifacts/templates',{recursive:true});
  await page.screenshot({path:'.artifacts/templates/selected-mouse-900.png'});
  await page.getByRole('button',{name:'Add call template',exact:true}).click();await page.keyboard.press('Escape');
  await page.keyboard.press('Tab');await expect(radio).toBeFocused();
  expect(await outlines()).toEqual({input:'none',label:'none',row:'solid'});
  await page.screenshot({path:'.artifacts/templates/selected-keyboard-900.png'});
  await page.setViewportSize({width:390,height:780});await page.getByLabel('Recipient phone number').click();await radio.click();
  expect(await outlines()).toEqual({input:'none',label:'none',row:'none'});
  await page.screenshot({path:'.artifacts/templates/selected-mouse-390.png'});
});

test('changing templates and returning preserves details entered for this call',async({page})=>{
  const {state}=await setup(page);await page.getByRole('button',{name:'New Call',exact:true}).click();
  await page.getByRole('radio',{name:'Interview availability',exact:true}).check();
  await page.locator('.call-variable-details summary').click();await page.getByLabel('Interview date',{exact:true}).fill('Monday at 10 AM');
  await page.getByRole('radio',{name:'Sales qualification',exact:true}).check();
  await page.getByRole('radio',{name:'Interview availability',exact:true}).check();
  await expect(page.getByLabel('Interview date',{exact:true})).toHaveValue('Monday at 10 AM');
  await page.getByLabel('Recipient phone number').fill('9876543210');await page.getByRole('button',{name:'Start call',exact:true}).click();
  expect(state.posts[0].template_variables.date).toBe('Monday at 10 AM');
});

test('temporarily editing a placeholder does not erase its saved label and default',async({page})=>{
  await setup(page);await page.getByRole('button',{name:'New Call',exact:true}).click();
  await page.getByRole('button',{name:'Edit Interview availability',exact:true}).click();
  await page.getByLabel('Label for role').fill('Interview role');
  await page.getByLabel('Purpose of the call').fill('Interview for {{rol}}');
  await page.getByLabel('Purpose of the call').fill('Interview for {{role}}');
  await expect(page.getByLabel('Label for role')).toHaveValue('Interview role');
  await expect(page.getByLabel('Default for role')).toHaveValue('Designer');
});

test('recipient comes first and instructions only appear after choosing the plus action',async({page})=>{
  await setup(page);await page.getByRole('button',{name:'New Call',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Who are you calling?'})).toBeVisible();
  await expect(page.getByRole('dialog').locator('input:visible:not([type=radio])')).toHaveCount(2);
  await expect(page.getByRole('dialog').locator('textarea')).toHaveCount(0);
  const recipient=await page.getByLabel('Recipient phone number').boundingBox(),templates=await page.locator('.call-template-picker').boundingBox();
  expect(recipient.y+recipient.height).toBeLessThan(templates.y);
  await expect(page.locator('.call-template-option').first()).toContainText('Interview for Designer');
  await page.getByLabel('Recipient phone number').fill('9876543210');await page.getByLabel('Contact name (optional)').fill('Candidate');
  await page.getByRole('button',{name:'Add call template',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Call instructions',exact:true})).toBeVisible();
  await expect(page.getByLabel('Custom AI instructions')).toBeVisible();
  await page.getByRole('button',{name:'Cancel',exact:true}).click();
  await expect(page.getByLabel('Recipient phone number')).toHaveValue('9876543210');
  await expect(page.getByLabel('Contact name (optional)')).toHaveValue('Candidate');
  await expect(page.getByRole('button',{name:'Add call template',exact:true})).toBeFocused();
});

test('switching templates preserves recipients and uses the selected defaults',async({page})=>{
  const {state}=await setup(page);await page.getByRole('button',{name:'New Call',exact:true}).click();
  await page.getByLabel('Recipient phone number').fill('9876543210');await page.getByLabel('Contact name (optional)').fill('Candidate');
  await page.getByRole('radio',{name:'Interview availability',exact:true}).check();
  await expect(page.getByLabel('Role',{exact:true})).toBeHidden();
  await page.locator('.call-variable-details summary').click();
  await page.getByLabel('Interview date',{exact:true}).fill('Monday');
  await page.getByRole('radio',{name:'Sales qualification',exact:true}).check();
  await expect(page.getByLabel('Recipient phone number')).toHaveValue('9876543210');
  await expect(page.getByLabel('Contact name (optional)')).toHaveValue('Candidate');
  await expect(page.locator('[data-variable]')).toHaveCount(0);
  await page.getByRole('radio',{name:'Interview availability',exact:true}).check();
  await page.locator('.call-variable-details summary').click();await page.getByLabel('Interview date',{exact:true}).fill('');
  await page.locator('.call-variable-details summary').click();
  await page.getByRole('button',{name:'Start call',exact:true}).click();expect(state.posts).toEqual([]);
  await expect(page.getByLabel('Interview date',{exact:true})).toBeVisible();
  await page.getByLabel('Interview date',{exact:true}).fill('Tuesday');
  await page.getByRole('button',{name:'Start call',exact:true}).click();expect(state.posts[0].template_variables.date).toBe('Tuesday');
});

test('plus creates and selects a template without losing or saving the recipient',async({page})=>{
  const {state}=await setup(page,[]);await page.getByRole('button',{name:'New Call',exact:true}).click();
  await page.getByLabel('Recipient phone number').fill('9876543210');
  await page.getByLabel('Contact name (optional)').fill('Never save this contact');
  await expect(page.getByRole('button',{name:'Start call',exact:true})).toBeDisabled();
  await page.getByRole('button',{name:'Add call template',exact:true}).click();
  await page.getByLabel('Template name',{exact:true}).fill('Delivery check');
  await page.getByLabel('Purpose of the call').fill('Confirm delivery');
  await page.getByLabel('Custom AI instructions').fill('Ask about the delivery window.');
  await page.getByLabel('Information to collect').fill('Available time');
  await page.getByRole('button',{name:'Save template',exact:true}).click();
  await expect(page.getByRole('radio',{name:'Delivery check',exact:true})).toBeChecked();
  await expect(page.getByLabel('Recipient phone number')).toHaveValue('9876543210');
  await expect(page.getByLabel('Contact name (optional)')).toHaveValue('Never save this contact');
  expect(JSON.stringify(state.templates)).not.toContain('9876543210');expect(JSON.stringify(state.templates)).not.toContain('Never save this contact');
  await page.getByRole('button',{name:'Start call',exact:true}).click();expect(state.posts[0].template_id).toBe(state.templates[0].id);
  await page.keyboard.press('Escape');await page.getByRole('button',{name:'New Call',exact:true}).click();
  await expect(page.getByLabel('Recipient phone number')).toHaveValue('');await expect(page.getByLabel('Contact name (optional)')).toHaveValue('');
  await expect(page.getByRole('radio',{name:'Delivery check',exact:true})).toBeChecked();
});

test('inline edit saves the selected revision and preserves recipient and call-specific values',async({page})=>{
  const {state,errors}=await setup(page);await page.getByRole('button',{name:'New Call',exact:true}).click();
  await page.getByLabel('Recipient phone number').fill('9876543210');await page.getByLabel('Contact name (optional)').fill('Candidate');
  await page.getByRole('radio',{name:'Interview availability',exact:true}).check();
  await page.locator('.call-variable-details summary').click();await page.getByLabel('Interview date',{exact:true}).fill('Monday');
  await expect(page.getByRole('button',{name:'Delete template',exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Edit Interview availability',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Edit call template',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Delete template',exact:true})).toBeVisible();
  await page.getByLabel('Template name',{exact:true}).fill('Recruiter availability');await page.getByLabel('Default for role').fill('Engineer');
  await page.getByRole('button',{name:'Save template',exact:true}).click();
  await expect(page.getByRole('radio',{name:'Recruiter availability',exact:true})).toBeChecked();
  await expect(page.getByLabel('Recipient phone number')).toHaveValue('9876543210');await expect(page.getByLabel('Contact name (optional)')).toHaveValue('Candidate');
  await expect(page.getByLabel('Role',{exact:true})).toHaveValue('Engineer');await expect(page.getByLabel('Interview date',{exact:true})).toHaveValue('Monday');
  await expect(page.getByRole('button',{name:'Delete template',exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Start call',exact:true}).click();expect(state.posts[0]).toMatchObject({template_id:ID,template_revision:2,template_variables:{role:'Engineer',date:'Monday'}});
  expect(errors).toEqual([]);
});

test('inline edit cancel and save keep a different selected template',async({page})=>{
  await setup(page);await page.getByRole('button',{name:'New Call',exact:true}).click();
  await page.getByRole('radio',{name:'Interview availability',exact:true}).check();
  await page.getByRole('button',{name:'Edit Sales qualification',exact:true}).click();
  await page.getByLabel('Template name',{exact:true}).fill('Unsaved sales change');await page.keyboard.press('Escape');
  await expect(page.getByRole('radio',{name:'Interview availability',exact:true})).toBeChecked();
  await expect(page.getByRole('button',{name:'Edit Sales qualification',exact:true})).toBeFocused();
  await page.getByRole('button',{name:'Edit Sales qualification',exact:true}).click();
  await expect(page.getByLabel('Template name',{exact:true})).toHaveValue('Sales qualification');
  await page.getByLabel('Template name',{exact:true}).fill('Sales follow-up');await page.getByRole('button',{name:'Save template',exact:true}).click();
  await expect(page.getByRole('radio',{name:'Interview availability',exact:true})).toBeChecked();
  await expect(page.getByRole('radio',{name:'Sales follow-up',exact:true})).not.toBeChecked();
});

test('template deletion only happens after accepting the editor confirmation',async({page})=>{
  const {state}=await setup(page);await page.getByRole('button',{name:'New Call',exact:true}).click();
  await page.getByLabel('Recipient phone number').fill('9876543210');await page.getByLabel('Contact name (optional)').fill('Candidate');
  await page.getByRole('radio',{name:'Interview availability',exact:true}).check();
  await expect(page.getByRole('button',{name:'Delete template',exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Edit Interview availability',exact:true}).click();
  const confirmation=await requestDelete(page);
  await expect(confirmation).toContainText('Interview availability');await expect(confirmation).toContainText('Past calls keep their original instructions');
  await confirmation.getByRole('button',{name:'Keep template',exact:true}).click();expect(state.deletes).toEqual([]);
  await expect(page.getByLabel('Template name',{exact:true})).toHaveValue('Interview availability');
  await confirmDelete(page);
  await expect(page.getByRole('radio',{name:'Interview availability',exact:true})).toHaveCount(0);
  expect(state.deletes).toEqual(['/templates/'+ID]);expect(state.templates.map(t=>t.id)).toEqual([SALES]);
  await expect(page.getByLabel('Recipient phone number')).toHaveValue('9876543210');await expect(page.getByLabel('Contact name (optional)')).toHaveValue('Candidate');
  await expect(page.getByRole('button',{name:'Start call',exact:true})).toBeDisabled();
  await expect(page.getByRole('button',{name:'Delete template',exact:true})).toHaveCount(0);
  await page.getByRole('radio',{name:'Sales qualification',exact:true}).check();await expect(page.getByRole('button',{name:'Start call',exact:true})).toBeEnabled();
});

test('failed confirmed deletion preserves the editor and can be retried',async({page})=>{
  const {state}=await setup(page);await page.getByRole('button',{name:'New Call',exact:true}).click();
  await page.getByRole('button',{name:'Edit Sales qualification',exact:true}).click();state.failDelete=true;
  await confirmDelete(page);
  await expect(page.locator('#templateError')).toContainText('could not be deleted');expect(state.templates).toHaveLength(2);
  await expect(page.getByRole('button',{name:'Delete template',exact:true})).toBeEnabled();await expect(page.getByRole('button',{name:'Save template',exact:true})).toBeEnabled();
  state.failDelete=false;await confirmDelete(page);
  await expect(page.getByRole('radio',{name:'Sales qualification',exact:true})).toHaveCount(0);expect(state.templates.map(t=>t.id)).toEqual([ID]);
});

test('custom deletion dialog traps focus and Escape keeps the editor and template',async({page})=>{
  const {state}=await setup(page);let browserDialogs=0;page.on('dialog',dialog=>{browserDialogs++;dialog.dismiss()});
  await page.getByRole('button',{name:'New Call',exact:true}).click();await page.getByRole('button',{name:'Edit Interview availability',exact:true}).click();
  const confirmation=await requestDelete(page),keep=confirmation.getByRole('button',{name:'Keep template',exact:true});
  await expect(keep).toBeFocused();expect(state.deletes).toEqual([]);
  await page.keyboard.press('Tab');await expect(confirmation.getByRole('button',{name:'Yes, delete',exact:true})).toBeFocused();
  await page.keyboard.press('Tab');await expect(confirmation.getByRole('button',{name:'Close delete confirmation',exact:true})).toBeFocused();
  await page.keyboard.press('Shift+Tab');await expect(confirmation.getByRole('button',{name:'Yes, delete',exact:true})).toBeFocused();
  await page.keyboard.press('Escape');await expect(confirmation).toHaveCount(0);
  await expect(page.getByRole('heading',{name:'Edit call template',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Delete template',exact:true})).toBeFocused();
  expect(state.deletes).toEqual([]);expect(browserDialogs).toBe(0);
});

test('a pending confirmed deletion cannot repeat and reconciles a reopened call form',async({page})=>{
  const {state}=await setup(page);await page.getByRole('button',{name:'New Call',exact:true}).click();
  await page.getByRole('radio',{name:'Interview availability',exact:true}).check();
  await page.getByRole('button',{name:'Edit Interview availability',exact:true}).click();
  let release;state.deleteGate=new Promise(resolve=>release=resolve);
  await confirmDelete(page);
  await expect(page.getByRole('button',{name:'Delete template',exact:true})).toBeDisabled();
  await page.evaluate(id=>CallTemplates.remove(id),ID);expect(state.deletes).toHaveLength(1);
  await page.keyboard.press('Escape');await expect(page.getByRole('radio',{name:'Interview availability',exact:true})).toBeChecked();
  release();await expect(page.getByRole('radio',{name:'Interview availability',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Start call',exact:true})).toBeDisabled();expect(state.deletes).toHaveLength(1);
});

test('library creates from a starter, edits, duplicates and deletes templates',async({page})=>{
  const {state,errors}=await setup(page);await nav(page);
  await page.getByRole('button',{name:/HR · Interview availability/}).click();
  await expect(page.getByLabel('Template name',{exact:true})).toHaveValue('Interview availability');
  await page.getByLabel('Default for company').fill('Northstar');await page.getByLabel('Default for role').fill('Designer');
  await page.getByLabel('Default for interview_date').fill('10 December');await page.getByLabel('Default for interview_time').fill('3 PM');
  await page.getByLabel('Default for interview_location').fill('on a video call');
  await expect(page.locator('#templateObjectivePreview')).toContainText('Designer role at Northstar');
  await page.getByRole('button',{name:'Save template',exact:true}).click();await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.locator('.template-card')).toHaveCount(3);
  const card=page.locator('.template-card').first();await card.getByRole('button',{name:/Edit/}).click();
  await page.getByLabel('Template name',{exact:true}).fill('Northstar interviews');
  await page.getByRole('button',{name:'Save template',exact:true}).click();await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.locator('.template-card').first().getByRole('button',{name:/Duplicate/}).click();
  await expect(page.getByLabel('Template name',{exact:true})).toHaveValue('Northstar interviews (copy)');
  await page.getByRole('button',{name:'Save template',exact:true}).click();await expect(page.locator('.template-card')).toHaveCount(4);
  await page.locator('.template-card').first().getByRole('button',{name:/Edit/}).click();
  await confirmDelete(page);
  await expect(page.locator('.template-card')).toHaveCount(3);expect(state.templates.find(t=>t.name==='Northstar interviews').revision).toBe(2);expect(errors).toEqual([]);
});

test('load, save and stale call errors preserve work and allow recovery',async({page})=>{
  const {state}=await setup(page);await nav(page);state.failLoad=true;await page.getByRole('button',{name:'Refresh',exact:true}).click();
  await expect(page.getByRole('alert')).toContainText('Could not load templates');state.failLoad=false;await page.getByRole('button',{name:'Try again'}).click();await expect(page.locator('.template-notice')).toHaveCount(0);
  await page.getByRole('button',{name:'Edit Interview availability',exact:true}).click();await page.getByLabel('Template name',{exact:true}).fill('Keep this name');
  state.failSave=true;await page.getByRole('button',{name:'Save template',exact:true}).click();await expect(page.locator('#templateError')).toContainText('could not be saved');await expect(page.getByLabel('Template name',{exact:true})).toHaveValue('Keep this name');
  state.failSave=false;await page.getByRole('button',{name:'Save template',exact:true}).click();await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.locator('.template-card').first().getByRole('button',{name:'Use template'}).click();await page.getByLabel('Recipient phone number').fill('9876543210');
  state.failCall=true;await page.getByRole('button',{name:'Start call',exact:true}).click();await expect(page.locator('#outgoingError')).toContainText('template changed');
  await expect(page.getByLabel('Recipient phone number')).toHaveValue('9876543210');await expect(page.getByRole('button',{name:'Start call',exact:true})).toBeEnabled();
  state.templates[0].revision=3;state.templates[0].variables[0].default_value='Updated role';
  await page.keyboard.press('Escape');await page.locator('.template-card').first().getByRole('button',{name:'Use template'}).click();
  await page.locator('.call-variable-details summary').click();await expect(page.getByLabel('Role',{exact:true})).toHaveValue('Updated role');
});

test('template text is rendered literally and polling preserves an open editor',async({page})=>{
  const malicious={...hr,name:'<img src=x onerror=alert(1)>',objective:'<script>throw Error("unsafe")</script> {{role}}'};
  const {errors}=await setup(page,[malicious,sales]);await nav(page);
  await expect(page.locator('.template-card').first().locator('img,script')).toHaveCount(0);
  await page.locator('.template-card').first().getByRole('button',{name:/Edit/}).click();
  await page.getByLabel('Template name',{exact:true}).fill('Unsaved name');
  await page.evaluate(()=>refresh(true));
  await expect(page.getByLabel('Template name',{exact:true})).toHaveValue('Unsaved name');
  expect(errors).toEqual([]);
});

test('template editor prevents duplicate saves while the first request is pending',async({page})=>{
  const {state}=await setup(page);await nav(page);await page.getByRole('button',{name:'New template',exact:true}).click();
  await page.getByLabel('Template name',{exact:true}).fill('Once only');await page.getByLabel('Purpose of the call').fill('Confirm availability');
  let release;state.saveGate=new Promise(resolve=>release=resolve);
  await page.getByRole('button',{name:'Save template',exact:true}).click();await expect(page.getByRole('button',{name:'Save template',exact:true})).toBeDisabled();
  await page.locator('.template-editor-modal form').evaluate(el=>el.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
  release();await expect(page.getByRole('dialog')).toHaveCount(0);expect(state.templates.filter(t=>t.name==='Once only')).toHaveLength(1);
});

for(const width of [320,390,768,1024,1440,1920])test(`templates and editor remain usable at ${width}px`,async({page})=>{
  await page.setViewportSize({width,height:900});await setup(page);await nav(page);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await fs.mkdir('.artifacts/templates',{recursive:true});
  if([390,768,1440].includes(width))await page.screenshot({path:`.artifacts/templates/library-${width}.png`,fullPage:true});
  await page.locator('.template-card').first().getByRole('button',{name:'Use template'}).click();
  await expect(page.getByRole('radio',{name:'Interview availability',exact:true})).toBeChecked();
  await expect(page.getByRole('dialog').getByRole('button',{name:'Edit Interview availability',exact:true})).toBeVisible();
  await expect(page.getByLabel('Role',{exact:true})).toBeHidden();
  if([390,768,1440].includes(width))await page.screenshot({path:`.artifacts/templates/call-${width}.png`});
  await page.locator('.call-variable-details summary').click();await page.getByLabel('Interview date',{exact:true}).focus();const field=await page.getByLabel('Interview date',{exact:true}).boundingBox(),footer=await page.locator('.modal-actions').boundingBox();expect(field.y+field.height).toBeLessThanOrEqual(footer.y+2);
  await page.getByRole('dialog').getByRole('button',{name:'Edit Interview availability',exact:true}).click();
  await expect(page.getByRole('button',{name:'Delete template',exact:true})).toBeInViewport();
  const confirmation=await requestDelete(page);
  expect(await confirmation.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
  const bounds=await confirmation.boundingBox();expect(bounds.x).toBeGreaterThanOrEqual(0);expect(bounds.x+bounds.width).toBeLessThanOrEqual(width);
  if([390,768,1440].includes(width))await page.screenshot({path:`.artifacts/templates/delete-confirmation-${width}.png`});
  await confirmation.getByRole('button',{name:'Keep template',exact:true}).click();
  expect(await page.getByRole('dialog').evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
  await page.keyboard.press('Escape');await expect(page.getByRole('dialog').getByRole('button',{name:'Edit Interview availability',exact:true})).toBeFocused();
  await page.keyboard.press('Escape');await page.getByRole('button',{name:'New template',exact:true}).click();
  await page.getByLabel('Template name',{exact:true}).fill('Follow-up');await page.getByLabel('Purpose of the call').fill('Follow up with {{company}}');
  await page.getByLabel('Default for company').fill('Northstar');
  expect(await page.getByRole('dialog').evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
  if([390,768,1440].includes(width))await page.screenshot({path:`.artifacts/templates/editor-${width}.png`});
  await page.getByLabel('Default for company').focus();const last=await page.getByLabel('Default for company').boundingBox(),actions=await page.locator('.modal-actions').boundingBox();expect(last.y+last.height).toBeLessThanOrEqual(actions.y+2);
  await page.keyboard.press('Escape');await expect(page.getByRole('button',{name:'New template',exact:true})).toBeFocused();
});
