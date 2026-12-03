const {test,expect}=require('@playwright/test');
const fs=require('node:fs/promises');

let apiRequests,scriptErrors;
test.beforeEach(async({page})=>{
  apiRequests=[];scriptErrors=[];
  page.on('pageerror',error=>scriptErrors.push(error.message));
  page.on('request',request=>{if(new URL(request.url()).pathname.startsWith('/api/'))apiRequests.push(request.url())});
  await page.route('**/api/**',route=>route.abort());
});
test.afterEach(async()=>{
  expect(apiRequests,'Demo must never contact the real API').toEqual([]);
  expect(scriptErrors,'Demo must not raise script errors').toEqual([]);
});
async function open(page){await page.goto('/demo.html');await expect(page.getByRole('complementary',{name:'Demo mode'})).toBeVisible()}
async function nav(page,name){
  if(await page.getByRole('button',{name:'Open navigation'}).isVisible())await page.getByRole('button',{name:'Open navigation'}).click();
  await page.locator('.main-nav').getByRole('button',{name,exact:true}).click();
}

test('templates can be created and reused in the isolated demo',async({page})=>{
  await open(page);await nav(page,'Call templates');
  await page.getByRole('button',{name:/Sales · Lead qualification/}).click();
  await page.getByLabel('Default for company').fill('Northstar');
  await page.getByLabel('Default for product').fill('Scheduling software');
  await page.getByRole('button',{name:'Save template',exact:true}).click();
  await expect(page.locator('.template-card')).toHaveCount(1);
  await page.getByRole('button',{name:'Use template'}).click();
  await expect(page.locator('.demo-modal-note')).toBeVisible();
  await page.getByLabel('Recipient phone number').fill('+12025550109');
  await page.getByRole('button',{name:'Simulate call',exact:true}).click();
  await expect(page.getByRole('heading',{level:1})).toHaveText('Live calls');
  await expect(page.locator('#messages')).toContainText('Scheduling software from Northstar');
  await page.getByRole('tab',{name:'Details',exact:true}).click();
  await expect(page.locator('.details-list').first()).toContainText('Sales lead qualification');
  await page.getByRole('button',{name:'Reset demo'}).click();await nav(page,'Call templates');
  await expect(page.locator('.template-card')).toHaveCount(0);
});

test('inline edit and confirmed delete work in the isolated demo without changing call history',async({page})=>{
  await open(page);await page.getByRole('button',{name:'New Call',exact:true}).click();
  await page.getByLabel('Recipient phone number').fill('+12025550109');await page.getByLabel('Contact name (optional)').fill('Sample recipient');
  await page.getByRole('button',{name:'Add call template',exact:true}).click();
  await expect(page.getByRole('button',{name:'Delete template',exact:true})).toHaveCount(0);
  await page.getByLabel('Template name',{exact:true}).fill('Follow-up');await page.getByLabel('Purpose of the call').fill('Confirm the next meeting');
  await page.getByRole('button',{name:'Save template',exact:true}).click();
  await page.getByRole('button',{name:'Edit Follow-up',exact:true}).click();
  await page.getByLabel('Template name',{exact:true}).fill('Meeting follow-up');await page.getByRole('button',{name:'Save template',exact:true}).click();
  await expect(page.getByRole('radio',{name:'Meeting follow-up',exact:true})).toBeChecked();
  await page.getByRole('button',{name:'Edit Meeting follow-up',exact:true}).click();
  await page.getByRole('button',{name:'Delete template',exact:true}).click();await page.getByRole('alertdialog').getByRole('button',{name:'Keep template',exact:true}).click();
  await expect(page.getByLabel('Template name',{exact:true})).toHaveValue('Meeting follow-up');
  await page.getByRole('button',{name:'Delete template',exact:true}).click();await page.getByRole('alertdialog').getByRole('button',{name:'Yes, delete',exact:true}).click();
  await expect(page.getByRole('radio')).toHaveCount(0);await expect(page.getByRole('button',{name:'Simulate call',exact:true})).toBeDisabled();
  await expect(page.getByLabel('Recipient phone number')).toHaveValue('+12025550109');await expect(page.getByLabel('Contact name (optional)')).toHaveValue('Sample recipient');
  await page.keyboard.press('Escape');await expect(page.locator('.call-row')).toHaveCount(6);
});

test('sample overview shows full numbers, computed totals, summary and transcript',async({page})=>{
  await open(page);
  await expect(page.locator('.call-row')).toHaveCount(6);
  await expect(page.locator('.call-row.selected')).toContainText('Riya Patel');
  await expect(page.locator('.call-row.selected')).toContainText('+12025550101');
  await expect(page.locator('.stat .num')).toHaveText(['6','0','1m 55s','5']);
  await expect(page.locator('.summary-box')).toContainText('delivery between 10:00 and 11:00');
  await page.getByRole('tab',{name:/Transcript/}).click();
  await expect(page.locator('#messages .msg')).toHaveCount(7);
  await expect(page.locator('#messages')).toContainText('building address and delivery reference');
  await page.getByRole('tab',{name:'Details',exact:true}).click();
  await expect(page.locator('.details-list').first()).toContainText('+12025550101');
  await expect(page.locator('.details-list').first()).toContainText('Riya Patel');
});

test('demo history filters and searches sample conversations',async({page})=>{
  await open(page);await nav(page,'Call history');
  await page.getByRole('button',{name:'Outgoing',exact:true}).click();
  await expect(page.locator('.call-row')).toHaveCount(2);
  await page.getByRole('button',{name:'All',exact:true}).click();
  await page.getByLabel('Search calls').fill('quotation');
  await expect(page.locator('.call-row')).toHaveCount(0);
  await page.getByLabel('Search calls').fill('Meera');
  await expect(page.locator('.call-row')).toHaveCount(1);
  await page.getByLabel('Search calls').fill('');
  await page.locator('.call-row').filter({hasText:'Unknown caller'}).click();
  await expect(page.locator('.summary-box')).toContainText('declined AI transcription');
});

test('failed sample summary can be retried and exported',async({page})=>{
  await open(page);await page.locator('.call-row').filter({hasText:'Meera Desai'}).click();
  await expect(page.locator('.summary-box')).toContainText('needs another try');
  await page.getByRole('button',{name:'Retry summary',exact:true}).click();
  await expect(page.locator('.summary-box')).toContainText('installation costs');
  const downloadPromise=page.waitForEvent('download');
  await page.getByRole('button',{name:'Export text',exact:true}).click();
  const download=await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/^demo-call-d0000000-.*\.txt$/);
  expect(await fs.readFile(await download.path(),'utf8')).toContain('DEMO — FICTIONAL CONVERSATION');
});

test('sample live call can be viewed and ended without telephony',async({page})=>{
  await open(page);await page.getByRole('button',{name:'Preview live call',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Live calls',exact:true})).toBeVisible();
  await expect(page.locator('.detail-title')).toContainText('Nisha Verma');
  await expect(page.locator('#messages')).toContainText('CS-2048');
  await page.getByRole('button',{name:'End call',exact:true}).click();
  await expect(page.locator('.no-live')).toBeVisible();
  await nav(page,'Call history');
  await page.locator('.call-row').filter({hasText:'Nisha Verma'}).click();
  await expect(page.locator('.summary-box')).toContainText('simulated conversation has ended');
});

test('outgoing demo form simulates a call with custom context',async({page})=>{
  await open(page);await page.getByRole('button',{name:'New Call',exact:true}).click();
  await expect(page.getByRole('dialog')).toContainText('No number will be dialed');
  await page.getByLabel('Recipient phone number').fill('+12025550109');
  await page.getByLabel('Contact name (optional)').fill('Sample recipient');
  await page.getByRole('button',{name:'Add call template'}).click();await page.getByLabel('Template name',{exact:true}).fill('Appointment confirmation');
  await page.getByLabel('Purpose of the call').fill('Confirm the Thursday appointment');
  await page.getByLabel('Custom AI instructions').fill('Ask about accessibility and note any requests.');
  await page.getByLabel('Information to collect').fill('Preferred time');
  await page.getByLabel('Expected outcome').fill('An agreed appointment time');
  await page.getByRole('button',{name:'Save template',exact:true}).click();await expect(page.getByRole('radio',{name:'Appointment confirmation',exact:true})).toBeChecked();
  await page.getByRole('button',{name:'Simulate call',exact:true}).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.locator('.detail-title')).toContainText('Sample recipient');
  await expect(page.locator('#messages')).toContainText('Confirm the Thursday appointment');
  await expect(page.locator('.notice')).toContainText('No number was dialed');
  await page.getByRole('button',{name:'End call',exact:true}).click();
  await nav(page,'Call history');
  await expect(page.locator('.call-row')).toHaveCount(7);
});

test('sample settings stay in memory and return to the originating view',async({page})=>{
  await open(page);await nav(page,'Call history');
  await page.locator('.call-row').filter({hasText:'Arjun Shah'}).click();
  await page.getByRole('tab',{name:/Transcript/}).click();
  await nav(page,'Agent settings');
  await page.getByLabel('System instructions').fill('A sample assistant for a demo only.');
  await page.getByRole('button',{name:'Save settings'}).click();
  await expect(page.getByRole('heading',{name:'Call history',exact:true})).toBeVisible();
  await expect(page.locator('.detail-title')).toContainText('Arjun Shah');
  await expect(page.getByRole('tab',{name:/Transcript/})).toHaveAttribute('aria-selected','true');
  await nav(page,'Agent settings');
  await expect(page.getByLabel('System instructions')).toHaveValue('A sample assistant for a demo only.');
  await page.reload();await nav(page,'Agent settings');
  await expect(page.getByLabel('System instructions')).not.toHaveValue('A sample assistant for a demo only.');
});

test('delete only removes a sample and reset restores all demo data',async({page})=>{
  await open(page);await page.getByRole('tab',{name:'Details',exact:true}).click();
  page.once('dialog',dialog=>{expect(dialog.message()).toContain('sample conversation');dialog.accept()});
  await page.getByRole('button',{name:'Delete record',exact:true}).click();
  await expect(page.locator('.call-row')).toHaveCount(5);
  await page.getByRole('button',{name:'Reset demo',exact:true}).click();
  await expect(page.locator('.call-row')).toHaveCount(6);
  await expect(page.locator('.call-row.selected')).toContainText('Riya Patel');
  await expect(page.locator('.stat .num')).toHaveText(['6','0','1m 55s','5']);
});

test('demo connections are blocked and exiting returns to the real login',async({page})=>{
  await open(page);
  expect(await page.evaluate(async()=>{try{await fetch('/api/calls');return false}catch{return true}})).toBe(true);
  expect(await page.evaluate(async()=>{try{await api('/unknown');return false}catch{return true}})).toBe(true);
  await page.getByRole('link',{name:/Exit demo/}).click();
  await expect(page.getByLabel('Dashboard password')).toBeVisible();
  await expect(page.locator('.demo-banner')).toHaveCount(0);
  await expect(page.getByRole('link',{name:'Explore with sample calls'})).toHaveAttribute('href','/demo.html');
});

for(const width of [320,390,768,1024,1440,1920])test(`demo layout and dialog remain usable at ${width}px`,async({page})=>{
  await page.setViewportSize({width,height:900});await open(page);
  await expect(page.getByRole('button',{name:'Reset demo',exact:true})).toBeInViewport();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  if([390,768,1440].includes(width))await page.screenshot({path:`.artifacts/screenshots/demo-overview-${width}.png`,fullPage:true});
  if(width<=760)await page.locator('.call-row').first().click();
  await expect(page.locator('.summary-box')).toBeVisible();
  await page.getByRole('tab',{name:/Transcript/}).click();
  await expect(page.locator('#messages')).toBeVisible();
  if([390,768,1440].includes(width))await page.screenshot({path:`.artifacts/screenshots/demo-transcript-${width}.png`,fullPage:true});
  await page.getByRole('button',{name:'New Call',exact:true}).click();
  await expect(page.getByRole('button',{name:'Simulate call',exact:true})).toBeInViewport();
  if([390,768,1440].includes(width))await page.screenshot({path:`.artifacts/screenshots/demo-call-${width}.png`,fullPage:true});
  await page.getByRole('button',{name:'Add call template'}).focus();
  const field=await page.getByRole('button',{name:'Add call template'}).boundingBox(),footer=await page.locator('.modal-actions').boundingBox();
  expect(field.y+field.height).toBeLessThanOrEqual(footer.y);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.keyboard.press('Escape');await expect(page.getByRole('dialog')).toHaveCount(0);
});
