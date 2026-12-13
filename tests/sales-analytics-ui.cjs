const {chromium}=require('./node_modules/playwright');const assert=require('node:assert/strict');const fs=require('node:fs');const report=require('./sales-fixture.cjs');
(async()=>{
const b=await chromium.launch({channel:'msedge',headless:true});const p=await b.newPage({viewport:{width:1440,height:1100},acceptDownloads:true});let empty=false,fail=false;const errors=[];let calls=0;
p.on('pageerror',e=>errors.push(e.message));
await p.addInitScript(()=>{window.EventSource=class{constructor(){window.testStream=this}close(){}addEventListener(){}}});
await p.route('**/api/**',r=>{const url=new URL(r.request().url());let data={};
if(url.pathname==='/api/auth/me')data={user:{id:'u',role:'RESTAURANT_ADMIN'},restaurant:{name:'Pizza Palace',currency:'PKR'},subscription:{status:'ACTIVE'}};
if(url.pathname==='/api/orders')data=[];
if(url.pathname==='/api/analytics/summary')data={today_orders:36,today_sales:46200,pending_orders:8,average_order_value:1283,top_items:[]};
if(url.pathname==='/api/analytics/sales'){calls++;if(fail)return r.fulfill({status:500,json:{detail:'Temporary test failure'}});data=report(Number(url.searchParams.get('days')),empty,url.searchParams.get('scope'))}
if(url.pathname==='/api/whatsapp/config')data={provider:'meta',status:'connected',logs:[]};return r.fulfill({json:data});});
await p.goto('http://localhost:3000/login');await p.evaluate(()=>localStorage.setItem('token','fixture'));await p.goto('http://localhost:3000/dashboard');
await p.getByTestId('sales-total').waitFor();assert.ok(await p.locator('[data-testid="sales-trend-chart"] svg').count()>0);
await p.getByTestId('sales-analytics').screenshot({path:'local/sales-analytics-desktop.png'});
console.log('PASS populated charts and desktop rendering');
await p.getByTestId('sales-range-7').click();await p.waitForFunction(expected=>document.querySelector('[data-testid="sales-total"]')?.textContent===expected,'PKR '+report(7).metrics.sales.value.toLocaleString('en-PK'));
assert.match(await p.getByTestId('sales-total').innerText(),new RegExp(report(7).metrics.sales.value.toLocaleString('en-PK')));
await p.getByRole('button',{name:'orders',exact:true}).click();assert.ok(await p.getByRole('heading',{name:'Daily order volume'}).isVisible());
await p.getByTestId('sales-scope').selectOption('completed');await p.waitForTimeout(400);assert.match(await p.getByTestId('sales-total').innerText(),new RegExp(report(7,false,'completed').metrics.sales.value.toLocaleString('en-PK')));
console.log('PASS date filters, completed-only scope and order chart toggle');
const downloadPromise=p.waitForEvent('download');await p.getByRole('button',{name:'Download daily sales CSV'}).click();const dl=await downloadPromise;const csv=fs.readFileSync(await dl.path(),'utf8');assert.equal(csv.split(String.fromCharCode(13,10)).length,8);assert.match(dl.suggestedFilename(),/completed/);console.log('PASS CSV matches selected period and scope');
await p.getByText('Daily breakdown & comparison details',{exact:true}).click();assert.equal(await p.locator('tbody tr').count(),7);
await p.setViewportSize({width:390,height:844});assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await p.getByTestId('sales-trend-chart').scrollIntoViewIfNeeded();await p.screenshot({path:'local/sales-analytics-mobile.png'});await p.getByTestId('sales-top-items').scrollIntoViewIfNeeded();await p.screenshot({path:'local/sales-analytics-mobile-items.png'});await p.getByTestId('sales-order-mix').scrollIntoViewIfNeeded();await p.screenshot({path:'local/sales-analytics-mobile-mix.png'});console.log('PASS mobile layout and accessible daily table');
empty=true;const before=calls;await p.evaluate(()=>window.testStream.onmessage({data:JSON.stringify({type:'order_update'})}));await p.getByTestId('sales-empty').waitFor();assert.ok(calls>before);assert.equal(await p.getByTestId('sales-total').innerText(),'PKR 0');console.log('PASS realtime invalidation and honest zero-data state');
fail=true;await p.getByTestId('sales-range-90').click();await p.getByText('Sales data could not be loaded.',{exact:true}).waitFor({timeout:20000});fail=false;await p.getByRole('button',{name:'Try again',exact:true}).click();await p.getByTestId('sales-empty').waitFor();console.log('PASS request failure and retry recovery');
assert.deepEqual(errors,[]);await b.close();
})().catch(e=>{console.error(e);process.exit(1)});
