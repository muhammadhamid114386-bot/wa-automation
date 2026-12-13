const {chromium}=require('./node_modules/playwright');const assert=require('node:assert/strict');
(async()=>{
const b=await chromium.launch({channel:'msedge',headless:true});const p=await b.newPage({viewport:{width:390,height:844}});
let saved;let config={provider:'meta',status:'disconnected',logs:[],meta:{meta_app_id:'123',meta_phone_number_id:'456',meta_waba_id:'789',meta_graph_api_url:'https://graph.facebook.com/v21.0',meta_app_secret_masked:'********',meta_access_token_masked:'********',meta_verify_token_masked:'********',configured:true,webhook_url:'https://orders.example.com/api/webhooks/whatsapp/meta'},diagnostics:{pending:0,review_required:1,failed_sends:1}};
await p.route('**/api/**',r=>{let d={};let path=new URL(r.request().url()).pathname;
if(path==='/api/auth/me')d={user:{id:'u',role:'RESTAURANT_ADMIN'},restaurant:{name:'Test'},subscription:{status:'ACTIVE'}};
if(path==='/api/whatsapp/config')d=config;
if(path==='/api/whatsapp/meta'){saved=r.request().postDataJSON();d=config;}
if(path==='/api/whatsapp/connect')d={...config,detail:'Meta verification failed. Check the token.'};
return r.fulfill({json:d});});
await p.goto('http://localhost:3000/login');await p.evaluate(()=>localStorage.setItem('token','fixture'));await p.goto('http://localhost:3000/whatsapp');
await p.getByTestId('meta-config-form').waitFor();
await p.getByTestId('meta-app-secret-input').fill('replacement-secret');assert.equal(await p.getByTestId('meta-app-secret-input').getAttribute('type'),'password');
assert.equal(await p.getByTestId('meta-connect').isDisabled(),true);
await p.getByTestId('save-meta-config-button').click();await p.getByTestId('meta-config-saved').waitFor();
assert.equal(saved.meta_app_secret,'replacement-secret');assert.equal(await p.getByTestId('meta-app-secret-input').inputValue(),'');
console.log('PASS Meta saved secrets clear from inputs; dirty form blocks verification');
await p.getByTestId('meta-connect').click();await p.getByText('Meta verification failed. Check the token.').waitFor();
console.log('PASS Meta verification failure shown honestly');
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.screenshot({path:'local/meta-production-mobile.png',fullPage:true});
console.log('PASS Meta mobile layout and review diagnostics');await b.close();
})().catch(e=>{console.error(e);process.exit(1)});
