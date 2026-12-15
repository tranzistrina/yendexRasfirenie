'use strict';
const $=id=>document.getElementById(id);
let data=null, raw=null, screenshot=null, screenshotReady=false;
const status=(msg,err=false)=>{$('status').textContent=msg;$('status').className=err?'error':'';};
function safePage(s){try{const u=new URL(s);return ['http:','https:'].includes(u.protocol)&&!u.username&&!u.password&&!['127.0.0.1','localhost','[::1]'].includes(u.hostname);}catch{return false;}}
function extract(){
 const clean=(v,n=250)=>String(v??'').replace(/\s+/g,' ').trim().slice(0,n);
 const safeUrl=v=>{try{const u=new URL(v,location.href);if(!['http:','https:'].includes(u.protocol)||u.username||u.password)return '';u.search='';u.hash='';return u.href.slice(0,2000);}catch{return '';}};
 const shown=e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0&&getComputedStyle(e).visibility!=='hidden';};
 const ignored=e=>e.closest('input,textarea,select,form,[contenteditable=true],[aria-hidden=true],[hidden],script,style,noscript,template,nav,footer,aside');
 const root=document.querySelector('main, [role=main], article')||document.body;
 // Text nodes only: do not read form values, storage, cookies, HTML source or private browser APIs.
 const visibleText=(el,max)=>{const w=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);let parts=[],size=0,node;while((node=w.nextNode())&&size<max){let p=node.parentElement;if(!p||ignored(p)||!shown(p))continue;let t=clean(node.nodeValue,4000);if(t){parts.push(t);size+=t.length+1;}}return parts.join('\n').slice(0,max);};
 let headings=[...root.querySelectorAll('h1,h2,h3,h4')].filter(e=>shown(e)&&!ignored(e)).slice(0,80).map(e=>({level:e.tagName,text:clean(e.innerText,300)}));
 let links=[...root.querySelectorAll('a[href]')].filter(e=>shown(e)&&!ignored(e)).slice(0,200).map(e=>({text:clean(e.innerText,250),url:safeUrl(e.href)})).filter(e=>e.url&&e.text);
 let tables=[...root.querySelectorAll('table')].filter(e=>shown(e)&&!ignored(e)).slice(0,12).map(t=>[...t.rows].slice(0,80).map(r=>[...r.cells].slice(0,20).map(c=>visibleText(c,300))));
 let selection='';try{const s=getSelection();if(s&&s.anchorNode&&s.focusNode){const el=n=>n.nodeType===1?n:n.parentElement;if(!ignored(el(s.anchorNode))&&!ignored(el(s.focusNode)))selection=String(s).slice(0,30000);}}catch{}
 return {url:safeUrl(location.href),title:clean(document.title,400),text:visibleText(root,60000),selection,headings,links,tables};
}
function applyScope(){if(!data)return;const mode=$('scope').value;let obj={url:data.url,title:data.title,text:mode==='selection'?data.selection:data.text};if(mode==='structure'){obj.headings=data.headings;obj.links=data.links;obj.tables=data.tables;}$('preview').value=JSON.stringify(obj,null,2);$('stats').textContent='Ссылок: '+data.links.length+' · таблиц: '+data.tables.length+' · символов текста: '+obj.text.length;$('confirm').checked=false;$('send').disabled=true;}
function crop(){if(!raw)return;let top=Math.floor(raw.height*Number($('cropTop').value)/100),bottom=Math.floor(raw.height*Number($('cropBottom').value)/100),height=raw.height-top-bottom;if(height<60)return;let c=document.createElement('canvas'),s=Math.min(1,1800/raw.width);c.width=Math.round(raw.width*s);c.height=Math.round(height*s);c.getContext('2d').drawImage(raw,0,top,raw.width,height,0,0,c.width,c.height);screenshot=c.toDataURL('image/jpeg',.84);$('image').src=screenshot;$('confirm').checked=false;$('send').disabled=true;}
async function collect(){
 $('collect').disabled=true;$('capture').hidden=true;$('confirm').checked=false;$('send').disabled=true;data=null;raw=null;screenshot=null;screenshotReady=false;$('image').removeAttribute('src');status('Читаю активную вкладку…');
 try{const [tab]=await chrome.tabs.query({active:true,currentWindow:true});if(!safePage(tab?.url||''))throw Error('Нужна обычная открытая HTTP(S)-страница. Служебные и локальные страницы не читаются.');
 const results=await chrome.scripting.executeScript({target:{tabId:tab.id},func:extract});
 const d=results?.[0]?.result;if(!d||!safePage(d.url)||new URL(d.url).origin!==new URL(tab.url).origin)throw Error('Вкладка изменилась или недоступна.');
 data=d;$('title').textContent=d.title;$('url').textContent=d.url;applyScope();
 try{const img=await chrome.tabs.captureVisibleTab(tab.windowId,{format:'jpeg',quality:90});const [after]=await chrome.tabs.query({active:true,currentWindow:true});if(after?.id!==tab.id||after.url!==tab.url)throw Error('Вкладка изменилась.');raw=new Image();raw.src=img;await raw.decode();crop();screenshotReady=true;}catch(e){status('Текст прочитан, снимок недоступен: '+e.message,true);}
 $('includeShot').checked=screenshotReady;$('includeShot').disabled=!screenshotReady;$('capture').hidden=false;if(screenshotReady)status('Просмотри текст и снимок перед сохранением.');
 }catch(e){status(e.message,true);}finally{$('collect').disabled=false;}
}
function payload(){if(!data)throw Error('Сначала прочитай страницу.');const p=JSON.parse($('preview').value);if(p.url!==data.url||typeof p.title!=='string'||typeof p.text!=='string')throw Error('URL менять нельзя; title и text должны быть строками.');return {page:p,screenshot:$('includeShot').checked?screenshot:null};}
async function send(){if(!$('confirm').checked)return;$('send').disabled=true;try{const r=await fetch(BRIDGE_URL+'/api/captures',{method:'POST',headers:{'Content-Type':'application/json','Authorization':'Bearer '+BRIDGE_KEY},body:JSON.stringify(payload())});const j=await r.json();if(!r.ok||!j.ok)throw Error(j.error||('HTTP '+r.status));status('Сохранено локально: '+j.id);$('confirm').checked=false;}catch(e){status(e.message,true);}finally{$('send').disabled=!$('confirm').checked;}}
function invalidate(){$('confirm').checked=false;$('send').disabled=true;}
$('collect').onclick=collect;$('scope').onchange=applyScope;$('cropTop').oninput=crop;$('cropBottom').oninput=crop;$('preview').oninput=invalidate;$('includeShot').onchange=invalidate;$('confirm').onchange=()=>{$('send').disabled=!$('confirm').checked;};$('send').onclick=send;
$('download').onclick=()=>{try{if(!$('confirm').checked)throw Error('Сначала подтверди данные.');const url=URL.createObjectURL(new Blob([JSON.stringify(payload(),null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='browser-capture.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);}catch(e){status(e.message,true);}};
$('dashboard').onclick=()=>chrome.tabs.create({url:BRIDGE_URL+'/'});
