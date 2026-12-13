const {chromium}=require('./node_modules/playwright');
const assert=require('node:assert/strict');
(async()=>{
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1365,height:960}});const errors=[];page.on('pageerror',e=>errors.push(e.message));
let riders=[],firstSave=true,failDispatch=true,enabled=true,dispatches=[];
let order={id:'o',order_number:1001,customer_name:'Ayesha',customer_phone:'923001234567',customer_id:'c',order_type:'delivery',address:'House 10 Lahore',status:'Ready',items:[{item_id:'burger',name:'Burger',qty:1,line_total:500}],subtotal:500,delivery_fee:100,total:600,currency:'PKR',created_at:new Date().toISOString(),status_history:[],eta_min:20,eta_max:30};
const feedback={items:[{id:'o',order_number:1001,customer_name:'Ayesha',delivered_at:new Date().toISOString(),feedback_request:{state:'received'},feedback:{rating:5,comment:'Great food and polite rider'}}],total:1,page:1,summary:{responses:1,average:5,low_ratings:0}};
await page.route('**/api/**',route=>{const path=new URL(route.request().url()).pathname,method=route.request().method();let data={};
if(path==='/api/auth/me')data={user:{id:'u',role:'RESTAURANT_ADMIN'},restaurant:{id:'r',name:'Test Restaurant'},subscription:{status:'ACTIVE'}};
if(path==='/api/stream')return route.fulfill({contentType:'text/event-stream',body:'event: ready\ndata: connected\n\n'});
if(path==='/api/riders'){if(method==='POST'){if(firstSave){firstSave=false;return route.fulfill({status:422,json:{detail:'Enter a valid contact number'}})}riders.push({id:'rider-1',...route.request().postDataJSON(),phone:'923001234567'});data=riders[0]}else data=riders;}
if(path==='/api/riders/rider-1'){riders[0]={...riders[0],...route.request().postDataJSON()};data=riders[0];}
if(path==='/api/orders')data=[order];if(path==='/api/orders/o')data=order;
if(path==='/api/orders/o/status'){const body=route.request().postDataJSON();dispatches.push(body);if(failDispatch){failDispatch=false;return route.fulfill({status:409,json:{detail:'Order changed. Refresh and review before updating its status.'}})}order={...order,status:body.status,rider:{id:riders[0].id,name:riders[0].name,phone:riders[0].phone},rider_notification:{state:'pending'}};data=order;}
if(path==='/api/feedback')data=feedback;
if(path==='/api/feedback/automation'){if(method==='PUT')enabled=route.request().postDataJSON().feedback_enabled;data={feedback_enabled:enabled,delay_minutes:20};}
if(path==='/api/analytics/summary')data={top_items:[]};
if(path==='/api/analytics/sales')data={series:[],metrics:{sales:{value:0,previous:0},orders:{value:0,previous:0},aov:{value:0,previous:0}},mix:[],top_items:[],currency:'PKR'};
return route.fulfill({json:data});});
await page.goto('http://localhost:3000/login');await page.evaluate(()=>localStorage.setItem('token','fixture'));await page.goto('http://localhost:3000/riders');
await page.getByTestId('add-rider').click();await page.getByTestId('rider-name').fill('Ali Rider');await page.getByTestId('rider-phone').fill('03001234567');await page.getByRole('textbox',{name:'Internal notes'}).fill('Private emergency contact');
page.once('dialog',d=>d.dismiss());await page.getByRole('button',{name:'Cancel',exact:true}).click();assert.equal(await page.getByTestId('rider-name').inputValue(),'Ali Rider');
await page.getByTestId('save-rider').click();await page.getByRole('alert').filter({hasText:'valid contact'}).waitFor();assert.equal(await page.getByTestId('rider-name').inputValue(),'Ali Rider');await page.getByTestId('save-rider').click();await page.getByRole('button',{name:'Edit Ali Rider'}).waitFor();
console.log('PASS rider creation, unsaved protection and save failure recovery');
await page.getByText('Enter a valid contact number',{exact:true}).waitFor({state:'hidden'});await page.screenshot({path:'local/riders-desktop.png',fullPage:true});
await page.getByRole('button',{name:'Edit Ali Rider'}).click();await page.getByRole('checkbox').uncheck();await page.getByTestId('save-rider').click();await page.getByText('Inactive',{exact:true}).waitFor();
await page.goto('http://localhost:3000/orders/o');await page.getByTestId('advance-order-status-button').click();await page.getByText('No active riders.',{exact:false}).waitFor();assert.equal(await page.getByTestId('confirm-dispatch').isDisabled(),true);await page.getByRole('button',{name:'Back',exact:true}).click();
console.log('PASS inactive rider excluded from assignment');
await page.goto('http://localhost:3000/riders');await page.getByRole('button',{name:'Edit Ali Rider'}).click();await page.getByRole('checkbox').check();await page.getByTestId('save-rider').click();await page.getByText('Active',{exact:true}).waitFor();
await page.goto('http://localhost:3000/orders');await page.getByTestId('order-action-advance-1001').click();await page.getByTestId('dispatch-rider').selectOption('rider-1');assert.doesNotMatch(await page.getByTestId('rider-message-preview').innerText(),/Private/);await page.getByTestId('confirm-dispatch').click();await page.getByRole('alert').filter({hasText:'Order changed'}).waitFor();assert.equal(await page.getByTestId('dispatch-rider').inputValue(),'rider-1');await page.getByTestId('confirm-dispatch').click();await page.getByTestId('dispatch-dialog').waitFor({state:'hidden'});assert.equal(dispatches[1].rider_id,'rider-1');
await page.getByTestId('order-card-1001').click();await page.getByTestId('order-delivery').waitFor();assert.match(await page.getByTestId('order-delivery').innerText(),/Ali Rider/);
console.log('PASS board dispatch, name/phone preview, error recovery and rider in order drawer');
await page.goto('http://localhost:3000/feedback');await page.getByText('Great food and polite rider').waitFor();await page.getByTestId('feedback-enabled').uncheck();await page.getByText('Automation off',{exact:false}).waitFor();assert.equal(enabled,false);
console.log('PASS feedback list, ratings and automation toggle');
order={...order,status:'Ready'};await page.goto('http://localhost:3000/orders');await page.getByTestId('order-card-1001').click();await page.getByTestId('drawer-advance-status').click();await page.getByTestId('dispatch-rider').selectOption('rider-1');await page.getByTestId('confirm-dispatch').click();await page.getByTestId('dispatch-dialog').waitFor({state:'hidden'});console.log('PASS assignment popup from open order drawer');
order={...order,status:'Ready'};await page.goto('http://localhost:3000/orders');await page.getByTestId('orders-view-toggle-table').click();await page.getByTestId('order-status-select-1001').click();await page.getByRole('option',{name:'Out for Delivery',exact:true}).click();await page.getByTestId('dispatch-dialog').waitFor();await page.getByTestId('dispatch-rider').selectOption('rider-1');await page.getByTestId('confirm-dispatch').click();await page.getByTestId('dispatch-dialog').waitFor({state:'hidden'});console.log('PASS assignment from table status dropdown');

await page.goto('http://localhost:3000/dashboard');await page.getByTestId('feedback-summary').getByText('5.0',{exact:false}).waitFor();assert.match(await page.getByTestId('feedback-summary').innerText(),/5.0/);
console.log('PASS dashboard feedback summary');
await page.setViewportSize({width:390,height:844});await page.evaluate(()=>localStorage.setItem('theme','dark'));await page.goto('http://localhost:3000/riders');await page.getByRole('button',{name:'Edit Ali Rider'}).waitFor();await page.evaluate(()=>document.documentElement.classList.add('dark'));assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await page.screenshot({path:'local/riders-mobile.png',fullPage:true});await page.getByTestId('add-rider').click();assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await page.getByRole('button',{name:'Cancel',exact:true}).click();
await page.goto('http://localhost:3000/feedback');await page.getByText('Great food and polite rider').waitFor();assert.equal(await page.evaluate(()=>document.documentElement.classList.contains('dark')),true);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await page.screenshot({path:'local/feedback-mobile.png',fullPage:true});
console.log('PASS mobile dark layout and no horizontal overflow');assert.deepEqual(errors,[]);await browser.close();
})().catch(e=>{console.error(e);process.exit(1)});
