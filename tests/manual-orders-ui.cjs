const {chromium}=require('./node_modules/playwright');const assert=require('node:assert/strict');
(async()=>{
const b=await chromium.launch({channel:'msedge',headless:true});const p=await b.newPage({viewport:{width:1365,height:960}});const errors=[];p.on('pageerror',e=>errors.push(e.message));
let saved,firstSave=true,requests=[];const items=[{id:'burger',name:'Burger',price:100,available:true,variants:[],addons:[]}];
function quote(d){return {...d,items:d.items.map(i=>({...i,name:'Burger',unit_price:100,line_total:i.qty*100})),subtotal:d.items.reduce((s,i)=>s+i.qty*100,0),delivery_fee:d.order_type==='delivery'?50:0,total:d.items.reduce((s,i)=>s+i.qty*100,0)+(d.order_type==='delivery'?50:0),currency:'PKR',eta_min:20,eta_max:30};}
await p.route('**/api/**',r=>{const path=new URL(r.request().url()).pathname;const method=r.request().method();let data={};
if(path==='/api/auth/me')data={user:{id:'u',role:'RESTAURANT_ADMIN'},restaurant:{name:'Test',currency:'PKR'},subscription:{status:'ACTIVE'}};
if(path==='/api/stream')return r.fulfill({contentType:'text/event-stream',body: "event: ready" + String.fromCharCode(10) + "data: connected" + String.fromCharCode(10,10)});
if(path==='/api/menu')data={categories:[],items};
if(path==='/api/orders')data=saved?[saved]:[];
if(path.endsWith('/preview')||path.endsWith('/edit-preview'))data=quote(r.request().postDataJSON());
if(path==='/api/orders/manual'&&method==='POST'){const d=r.request().postDataJSON();requests.push(d);if(firstSave){firstSave=false;return r.fulfill({status:409,json:{detail:'Review the latest total before creating this order.'}})}saved={...quote(d),id:'o',order_number:1001,source:'manual',status:'New',customer_id:'c',created_at:new Date().toISOString(),status_history:[],revision:0,amendments:[]};data=saved;}
if(path==='/api/orders/o')data=saved;
if(path==='/api/orders/o/details'){const d=r.request().postDataJSON();saved={...saved,...quote(d),revision:1,amendments:[{id:'a',at:new Date().toISOString(),summary:'Staff updated order: '+d.reason,before_total:saved.total,after_total:quote(d).total,before_items:saved.items,after_items:quote(d).items}]};data=saved}
return r.fulfill({json:data});});
await p.goto('http://localhost:3000/login');await p.evaluate(()=>localStorage.setItem('token','fixture'));await p.goto('http://localhost:3000/orders');
await p.getByTestId('new-manual-order').click();await p.getByTestId('manual-name').fill('Walk-in customer');await p.getByTestId('manual-notes').fill('No onions');
await p.getByTestId('manual-item').selectOption('burger');await p.getByTestId('manual-add-item').click();
p.once('dialog',d=>d.dismiss());await p.getByRole('link',{name:'Back to orders'}).click();assert.match(p.url(),/orders\/new/);
console.log('PASS manual entry and unsaved navigation protection');
await p.getByTestId('manual-review').click();await p.getByTestId('manual-quote').waitFor();assert.match(await p.getByTestId('manual-quote').innerText(),/PKR 100/);
await p.screenshot({path:'local/manual-order-desktop.png',fullPage:true});
await p.setViewportSize({width:390,height:844});assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await p.getByTestId('manual-quote').scrollIntoViewIfNeeded();await p.screenshot({path:'local/manual-order-mobile.png'});
await p.getByTestId('manual-save').click();await p.getByRole('alert').filter({hasText:'Review the latest total'}).waitFor();assert.equal(await p.getByTestId('manual-name').inputValue(),'Walk-in customer');
await p.getByTestId('manual-review').click();await p.getByTestId('manual-save').click();await p.waitForURL('**/orders/o');assert.equal(requests[0].request_id,requests[1].request_id);assert.equal(requests[0].items[0].unit_price,undefined);
console.log('PASS trusted quote, mobile layout, failure recovery and retry identity');
await p.getByText('Created manually by restaurant staff').waitFor();await p.getByText('No onions',{exact:true}).waitFor();await p.getByTestId('edit-order-details').click();
assert.equal(await p.getByTestId('manual-phone').getAttribute('readonly'),'');
await p.getByRole('spinbutton',{name:'Quantity for line 1'}).fill('3');await p.getByTestId('manual-reason').fill('Customer added two burgers');await p.getByTestId('manual-review').click();await p.getByTestId('manual-quote').waitFor();await p.getByTestId('manual-save').click();await p.waitForURL('**/orders/o');
assert.equal(saved.total,300);await p.getByText('Staff updated order: Customer added two burgers',{exact:true}).waitFor();
console.log('PASS staff item edit, immutable customer identity and audit history');
await p.getByTestId('order-print-ticket-button').click();await p.getByTestId('kitchen-ticket-dialog').waitFor();assert.match(await p.getByTestId('kitchen-ticket-dialog').innerText(),/NOTES: No onions/);
console.log('PASS kitchen ticket includes handling notes');await p.goto('http://localhost:3000/orders');await p.getByTestId('orders-source-filter').selectOption('manual');await p.getByTestId('order-card-1001').waitFor();await p.getByTestId('orders-source-filter').selectOption('chat');assert.equal(await p.getByTestId('order-card-1001').count(),0);console.log('PASS manual/chat source filter');assert.deepEqual(errors,[]);await b.close();
})().catch(e=>{console.error(e);process.exit(1)});
