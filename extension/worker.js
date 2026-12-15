'use strict';
importScripts('config.js');
const ORIGINS=['<all_urls>'], STORE='bridgeSessionV2', EXPIRY='bridge-expiry', WAKE='bridge-wake';
let loopRunning=false, ending=false, starting=false, note='Нет активной сессии';
const pause=ms=>new Promise(r=>setTimeout(r,ms));
const isoNow=()=>new Date().toISOString();
function allowedUrl(value){
 try{const u=new URL(value);const h=u.hostname.toLowerCase().replace(/^\[|\]$/g,'');return ['http:','https:'].includes(u.protocol)&&!u.username&&!u.password&&h.includes('.')&&!h.endsWith('.local')&&!h.endsWith('.localhost')&&!h.endsWith('.internal')&&!/^\d+(?:\.\d+){3}$/.test(h)&&h!=='localhost';}catch{return false;}
}
function safeUrl(value){try{const u=new URL(value);if(!allowedUrl(u.href))return '';u.search='';u.hash='';return u.href.slice(0,2000);}catch{return '';}}
async function api(path,method='GET',body){
 const ctrl=new AbortController();const timeout=setTimeout(()=>ctrl.abort(),12000);
 try{const r=await fetch(BRIDGE_URL+path,{method,headers:{'Authorization':'Bearer '+BRIDGE_KEY,'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body),cache:'no-store',signal:ctrl.signal});const j=await r.json();if(!r.ok)throw Error(j.error||('HTTP '+r.status));return j;}finally{clearTimeout(timeout);}
}
async function state(){return (await chrome.storage.session.get(STORE))[STORE]||null;}
async function setState(s){if(s)await chrome.storage.session.set({[STORE]:s});else await chrome.storage.session.remove(STORE);}
async function guard(s,remote=false){
 const current=await state();
 if(!current||current.id!==s.id||Date.now()>=s.expiresAt||ending)throw Error('Сессия завершена');
 if(!await chrome.permissions.contains({origins:ORIGINS}))throw Error('Доступ отозван');
 const t=await chrome.tabs.get(s.tabId).catch(()=>null);
 if(!t||t.windowId!==s.windowId)throw Error('Рабочая вкладка закрыта');
 if(remote){const r=await api('/api/session/status');if(!r.active||r.id!==s.id)throw Error('Сессия остановлена сервером');}
 return t;
}
async function stop(reason='Сессия остановлена'){
 if(ending)return;ending=true;note=reason;let s=null;
 try{s=await state();await setState(null);await chrome.alarms.clear(EXPIRY);await chrome.alarms.clear(WAKE);if(s){try{await api('/api/session/stop','POST',{id:s.id});}catch{}}try{if(await chrome.permissions.contains({origins:ORIGINS}))await chrome.permissions.remove({origins:ORIGINS});}catch{}
 }finally{ending=false;}
}
async function start(minutes){
 if(starting||ending)throw Error('Сессия уже переключается');
 starting=true;
 let serverSession=null;
 try{
  if(![5,15,30,60].includes(minutes))throw Error('Недопустимая длительность');
  const existing=await state();if(existing&&Date.now()<existing.expiresAt)throw Error('Сначала останови текущую сессию');
  if(!await chrome.permissions.contains({origins:ORIGINS}))throw Error('Не выдано временное разрешение');
  const r=await api('/api/session/start','POST',{minutes});serverSession=r.id;
  const w=await chrome.windows.create({url:'about:blank',type:'normal',focused:true});
  const tab=w.tabs?.[0]||(await chrome.tabs.query({windowId:w.id,active:true}))[0];if(!tab?.id)throw Error('Не создана рабочая вкладка');
  const s={id:r.id,expiresAt:Math.min(r.expires_at_ms,Date.now()+minutes*60000),windowId:w.id,tabId:tab.id};
  await setState(s);await chrome.alarms.create(EXPIRY,{when:s.expiresAt});await chrome.alarms.create(WAKE,{periodInMinutes:0.5});
  note='Ожидает задания';runLoop();return s;
 }catch(e){if(serverSession)try{await api('/api/session/stop','POST',{id:serverSession});}catch{}await setState(null);try{await chrome.permissions.remove({origins:ORIGINS});}catch{}throw e;}finally{starting=false;}
}
function extractPage(){
 const clean=(v,n=250)=>String(v??'').replace(/\s+/g,' ').trim().slice(0,n);
 const safe=v=>{try{const u=new URL(v,location.href);if(!['http:','https:'].includes(u.protocol)||u.username||u.password)return '';u.hash='';u.search='';return u.href.slice(0,2000);}catch{return '';}};
 const shown=e=>{const r=e.getBoundingClientRect();const s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none';};
 const ignored=e=>e.closest('input,textarea,select,form,[contenteditable=true],[aria-hidden=true],[hidden],script,style,noscript,template,nav,footer,aside');
 const password=[...document.querySelectorAll('input[type=password]')].some(shown);
 if(password)return {blocked:true,reason:'Страница содержит видимое поле пароля'};
 const root=document.querySelector('main, [role=main], article')||document.body;
 const visibleText=(el,max)=>{if(!el)return '';const w=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);let parts=[],size=0,node;while((node=w.nextNode())&&size<max){let p=node.parentElement;if(!p||ignored(p)||!shown(p))continue;let t=clean(node.nodeValue,4000);if(t){parts.push(t);size+=t.length+1;}}return parts.join('\n').slice(0,max);};
 const headings=[...root.querySelectorAll('h1,h2,h3,h4')].filter(e=>shown(e)&&!ignored(e)).slice(0,80).map(e=>({level:e.tagName,text:clean(e.innerText,300)}));
 const links=[...root.querySelectorAll('a[href]')].filter(e=>shown(e)&&!ignored(e)).slice(0,200).map(e=>({text:clean(e.innerText||e.getAttribute('aria-label')||e.querySelector('img')?.alt,250),url:safe(e.href)})).filter(e=>e.url&&e.text);
 const tables=[...root.querySelectorAll('table')].filter(e=>shown(e)&&!ignored(e)).slice(0,12).map(t=>[...t.rows].slice(0,80).map(r=>[...r.cells].slice(0,20).map(c=>visibleText(c,300))));
 // Product schema is evidence only, not a live availability assertion.
 const products=[];
 const visit=(v,depth=0)=>{if(!v||typeof v!=='object'||depth>5||products.length>=10)return;if(Array.isArray(v)){for(const x of v.slice(0,30))visit(x,depth+1);return;}if([v['@type']].flat().includes('Product')){
   const o=Array.isArray(v.offers)?v.offers[0]:v.offers||{};
   products.push({name:clean(v.name,350),sku:clean(v.sku||v.productID,100),price:clean(o.price,40),currency:clean(o.priceCurrency,12),availability:clean(o.availability,120),rating:clean(v.aggregateRating?.ratingValue,12),reviews:clean(v.aggregateRating?.reviewCount??v.aggregateRating?.ratingCount,20)});
 }if(v['@graph'])visit(v['@graph'],depth+1);if(v.mainEntity)visit(v.mainEntity,depth+1);};
 for(const e of [...document.querySelectorAll('script[type="application/ld+json"]')].slice(0,15)){try{if(e.textContent.length<300000)visit(JSON.parse(e.textContent));}catch{}}
 const evidence=[...document.querySelectorAll('[data-widget="webPrice"],[data-widget="webPriceCompact"],[data-widget="webProductPrice"],[data-widget="webAddToCart"],[data-widget="webOutOfStock"],[data-widget="webAvailability"]')].filter(shown).slice(0,12).map(e=>({widget:clean(e.getAttribute('data-widget'),80),text:visibleText(e,700)})).filter(x=>x.text);
 return {url:safe(location.href),title:clean(document.title,400),text:visibleText(root,60000),headings,links,tables,products,evidence};
}
async function script(s,func,args=[]){
 await guard(s,true);
 const tab=await chrome.tabs.get(s.tabId);
 if(!allowedUrl(tab.url||''))throw Error('Служебная, локальная или недоступная страница');
 const r=await chrome.scripting.executeScript({target:{tabId:s.tabId},func,args});
 if(!r?.length)throw Error('Страница не ответила');
 return r[0].result;
}
async function waitReady(s){
 const deadline=Math.min(Date.now()+25000,s.expiresAt);
 while(Date.now()<deadline){
  const t=await guard(s);
  if(t.status==='complete'&&!t.pendingUrl&&allowedUrl(t.url||''))return t;
  await pause(450);
 }
 throw Error('Страница не загрузилась за отведённое время');
}
async function capture(s,job){
 if(!allowedUrl(job.url))throw Error('Недопустимый URL');
 await guard(s,true);
 await chrome.tabs.update(s.tabId,{url:job.url});
 await waitReady(s);
 await pause(Math.min(8000,Math.max(800,job.settle_ms||2000)));
 await waitReady(s);
 let page=await script(s,extractPage);
 if(page?.blocked)throw Error(page.reason);
 if(!page||!allowedUrl(page.url))throw Error('Нет доступных данных страницы');
 const landing=page.url;
 const screenshots=[];
 let shotError='';
 // captureVisibleTab requires the task tab to still be the active tab of its dedicated window.
 async function shot(){
  await guard(s,true);
  const [before]=await chrome.tabs.query({windowId:s.windowId,active:true});
  if(before?.id!==s.tabId||safeUrl(before.url)!==landing)throw Error('Рабочая вкладка или адрес изменились');
  const im=await chrome.tabs.captureVisibleTab(s.windowId,{format:'jpeg',quality:85});
  const [after]=await chrome.tabs.query({windowId:s.windowId,active:true});
  if(after?.id!==s.tabId||after.url!==before.url||safeUrl(after.url)!==landing)throw Error('Вкладка изменилась во время захвата');
  if(typeof im!=='string'||im.length>12_000_000)throw Error('Слишком большой снимок');
  return im;
 }
 if(job.screenshot!==false){try{screenshots.push(await shot());}catch(e){shotError=e.message;}}
 const allLinks=new Map(page.links.map(x=>[x.url,x]));
 const allHeadings=new Map(page.headings.map(x=>[x.level+x.text,x]));
 const texts=[page.text], products=[...page.products], evidence=[...page.evidence];
 for(let i=0;i<Math.min(6,job.scrolls||0);i++){
  await script(s,()=>{window.scrollBy(0,Math.max(400,Math.floor(innerHeight*.85)));});
  await pause(750);
  const p=await script(s,extractPage);
  if(!p||p.blocked||p.url!==landing)throw Error('Страница изменилась при прокрутке');
  if(!texts.includes(p.text))texts.push(p.text);
  for(const a of p.links)if(allLinks.size<200&&!allLinks.has(a.url))allLinks.set(a.url,a);
  for(const a of p.headings)if(allHeadings.size<80&&!allHeadings.has(a.level+a.text))allHeadings.set(a.level+a.text,a);
  for(const a of p.products)if(products.length<10&&!products.some(b=>JSON.stringify(a)===JSON.stringify(b)))products.push(a);
  for(const a of p.evidence)if(evidence.length<12&&!evidence.some(b=>JSON.stringify(a)===JSON.stringify(b)))evidence.push(a);
 }
 await guard(s,true);
 page.text=texts.join('\n\n').slice(0,60000);page.links=[...allLinks.values()];page.headings=[...allHeadings.values()];
 page.products=products;page.evidence=evidence;
 return {page,screenshot:screenshots[0]||null,screenshot_error:shotError,observed_at:isoNow()};
}
async function runLoop(){
 if(loopRunning||ending)return;loopRunning=true;
 try{
  while(true){
   const s=await state();if(!s)break;
   try{await guard(s,true);}catch(e){await stop(e.message);break;}
   let job;try{const r=await api('/api/session/claim','POST',{id:s.id});job=r.job;}catch(e){await stop('Связь с сервером потеряна: '+e.message);break;}
   if(!job){note='Ожидает задания';await pause(1500);continue;}
   note='Читаю '+job.url.slice(0,150);
   try{const result=await capture(s,job);await guard(s,true);await api('/api/session/result','POST',{id:s.id,job_id:job.id,lease:job.lease,...result});note='Страница сохранена';}
   catch(e){try{await api('/api/session/result','POST',{id:s.id,job_id:job.id,lease:job.lease,error:String(e.message||e).slice(0,400)});}catch{}note='Ошибка: '+String(e.message||e).slice(0,180);}
   await pause(500);
  }
 }finally{loopRunning=false;}
}
chrome.action.onClicked.addListener(()=>chrome.tabs.create({url:chrome.runtime.getURL('session.html')}));
chrome.runtime.onMessage.addListener((m,sender,reply)=>{
 if(sender.id!==chrome.runtime.id)return false;
 (async()=>{
  if(m.type==='start'){const s=await start(m.minutes);return {ok:true,active:true,...s};}
  if(m.type==='stop'){await stop();return {ok:true};}
  if(m.type==='status'){let s=await state();if(s&&Date.now()>=s.expiresAt){await stop('Время истекло');s=null;}if(!s&&!starting&&!ending&&await chrome.permissions.contains({origins:ORIGINS}))await chrome.permissions.remove({origins:ORIGINS}).catch(()=>{});if(s)runLoop();return {ok:true,active:!!s,...s,note};}
  return {ok:false,error:'Неизвестная команда'};
 })().then(reply,e=>reply({ok:false,error:String(e.message||e)}));return true;
});
chrome.alarms.onAlarm.addListener(a=>{if(a.name===EXPIRY)stop('Время истекло');else if(a.name===WAKE)runLoop();else if(a.name==='bridge-orphan')state().then(s=>{if(!s&&!starting)stop('Не начата сессия');});});
chrome.permissions.onAdded.addListener(()=>{chrome.alarms.create('bridge-orphan',{delayInMinutes:0.5});});
chrome.permissions.onRemoved.addListener(async()=>{if(!ending&&(await state())&&!await chrome.permissions.contains({origins:ORIGINS}))await stop('Доступ отозван');});
chrome.windows.onRemoved.addListener(async id=>{const s=await state();if(s?.windowId===id)await stop('Рабочее окно закрыто');});
chrome.runtime.onStartup.addListener(()=>stop('Браузер перезапущен; доступ отозван'));
chrome.runtime.onInstalled.addListener(()=>stop('Расширение обновлено; доступ отозван'));
(async()=>{const s=await state();if(s&&Date.now()<s.expiresAt)runLoop();else if(s)await stop('Время истекло');})();
