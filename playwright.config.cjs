const {defineConfig}=require('@playwright/test');
module.exports=defineConfig({
  testDir:'./tests/browser',timeout:20000,fullyParallel:false,workers:1,
  use:{baseURL:'http://127.0.0.1:8876',browserName:'chromium',
    launchOptions:{executablePath:process.env.CALL_STUDIO_BROWSER||'C:/Program Files/Google/Chrome/Application/chrome.exe'},
    viewport:{width:1440,height:900}},
  webServer:{command:'node scripts/serve-web.cjs',url:'http://127.0.0.1:8876',reuseExistingServer:false},
});
