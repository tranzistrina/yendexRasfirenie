'use strict';
const $=id=>document.getElementById(id);
let working=false;
function status(s,bad=false){$('status').textContent=s;$('status').className=bad?'error':'';}
async function refresh(){
 if(working)return;
 try{
  const s=await chrome.runtime.sendMessage({type:'status'});
  if(!s?.ok)throw Error(s?.error||'Сервис расширения не отвечает');
  $('setup').hidden=!!s.active;$('running').hidden=!s.active;$('start').disabled=!!s.active;
  if(s.active){const sec=Math.max(0,Math.ceil((s.expiresAt-Date.now())/1000));$('remaining').textContent=Math.floor(sec/60)+' мин '+String(sec%60).padStart(2,'0')+' сек';$('progress').textContent='Рабочее окно '+s.windowId+' · '+(s.note||'Ожидает задания');status('Доступ активен до окончания таймера.');}
  else status(s.note||'Нет активной сессии. Доступ к сайтам отозван.');
 }catch(e){status(e.message,true);}
}
$('start').onclick=async()=>{
 if(working)return;working=true;$('start').disabled=true;
 try{
  const granted=await chrome.permissions.request({origins:['<all_urls>','http://127.0.0.1/*']});
  if(!granted)throw Error('Разрешение не предоставлено.');
  const s=await chrome.runtime.sendMessage({type:'start',minutes:Number($('minutes').value)});
  if(!s?.ok)throw Error(s?.error||'Не удалось начать сессию');
 }catch(e){try{await chrome.runtime.sendMessage({type:'stop'});await chrome.permissions.remove({origins:['<all_urls>']});}catch{}status('Не удалось начать: '+e.message,true);working=false;$('start').disabled=false;return;}
 working=false;await refresh();
};
$('stop').onclick=async()=>{working=true;$('stop').disabled=true;try{const s=await chrome.runtime.sendMessage({type:'stop'});if(!s?.ok)throw Error(s?.error||'Ошибка остановки');}catch(e){status(e.message,true);}finally{working=false;$('stop').disabled=false;await refresh();}};
$('dashboard').onclick=()=>chrome.tabs.create({url:'http://127.0.0.1:59924/'});
$('manual').onclick=()=>{location.href='popup.html';};
refresh();setInterval(refresh,1000);
