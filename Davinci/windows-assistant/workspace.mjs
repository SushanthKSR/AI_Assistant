import {STORAGE_KEY,defaultProject,validateProject,fileName,transformText,lineDiff} from './developer-core.mjs';
import {DrawingBoard} from './drawing.mjs';
import {VoiceInput, appendTranscript} from './voice.mjs';
const $=id=>document.getElementById(id);
const el=(tag,text='',cls='')=>{const e=document.createElement(tag);e.textContent=text;e.className=cls;return e;};
let project=defaultProject(), loadError='';
try {const saved=localStorage.getItem(STORAGE_KEY);if(saved)project=validateProject(JSON.parse(saved));}
catch {loadError='Could not restore your saved workspace. Export your work before reloading; autosave is paused to preserve the previous data.';}
let autosaveEnabled=!loadError, saveTimer, toastTimer, config={csrf:'',connected:false}, messages=[], busy=false, utility='json';
let voiceBusy=false, voiceConsent=false, voiceDraft='';
const SpeechRecognition=window.SpeechRecognition||window.webkitSpeechRecognition;
const currentFile=()=>project.files.find(f=>f.name===project.activeFile);
function toast(text){$('toast').textContent=text;$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,6500);}
function saveNow(){
  clearTimeout(saveTimer);
  if(!autosaveEnabled){$('save-state').textContent='Autosave paused';return;}
  try{localStorage.setItem(STORAGE_KEY,JSON.stringify(project));$('save-state').textContent='Saved on this browser';}
  catch{$('save-state').textContent='Not saved — export workspace';toast('Browser storage is full or unavailable. Export your workspace to keep changes.');}
}
function save(){ $('save-state').textContent=autosaveEnabled?'Saving…':'Autosave paused';clearTimeout(saveTimer);saveTimer=setTimeout(saveNow,350); }
window.addEventListener('pagehide',saveNow);
function download(name,data,type='text/plain'){const blob=data instanceof Blob?data:new Blob([data],{type});const url=URL.createObjectURL(blob);const a=el('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);}
async function api(path,body){
  if(!config.csrf)throw new Error('Local server is not ready. Reload the workspace.');
  const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':config.csrf},body:JSON.stringify(body)});
  const data=await response.json();if(!response.ok)throw new Error(data.error||'Request failed.');return data;
}
const action=fn=>async()=>{try{await fn();}catch(e){toast(e.message||'The action failed.');}};
function showView(name){
  document.querySelectorAll('.view').forEach(e=>e.hidden=e.id!=='view-'+name);
  document.querySelectorAll('[data-view]').forEach(e=>{e.classList.toggle('active',e.dataset.view===name);e.setAttribute('aria-current',e.dataset.view===name?'page':'false');});
}
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>showView(b.dataset.view));
function renderFiles(){
  $('files').replaceChildren(...project.files.map(f=>{
    const b=el('button','',f.name===project.activeFile?'file active-file':'file');
    b.append(el('span',f.name.endsWith('.html')?'◇':f.name.endsWith('.css')?'#':'{ }','file-icon'),el('span',f.name));
    b.onclick=()=>{project.activeFile=f.name;renderEditor();save();};return b;
  }));$('file-count').textContent=project.files.length;
}
function renderEditor(){
  renderFiles();$('editor').value=currentFile().content;$('active-filename').textContent=project.activeFile;
  $('editor').maxLength=2_000_000-project.files.filter(f=>f!==currentFile()).reduce((n,f)=>n+f.content.length,0);
  $('file-language').textContent=project.activeFile.split('.').at(-1).toUpperCase();$('attachment-name').textContent=project.activeFile;
  $('delete-file').disabled=project.files.length===1;updateEditorStatus();
}
function updateEditorStatus(){
  const e=$('editor'),lines=e.value.split('\n');
  $('line-numbers').textContent=lines.map((_,i)=>i+1).join('\n');
  $('line-numbers').scrollTop=e.scrollTop;
  const preceding=e.value.slice(0,e.selectionStart).split('\n');
  $('cursor-position').textContent=`Ln ${preceding.length}, Col ${preceding.at(-1).length+1}`;
  $('character-count').textContent=e.value.length.toLocaleString()+' characters';
}
$('editor').oninput=()=>{currentFile().content=$('editor').value;updateEditorStatus();save();};
$('editor').onkeyup=updateEditorStatus;$('editor').onclick=updateEditorStatus;
$('editor').onscroll=()=>$('line-numbers').scrollTop=$('editor').scrollTop;
$('editor').onkeydown=e=>{if(e.key==='Tab'){e.preventDefault();const t=e.target;t.setRangeText('  ',t.selectionStart,t.selectionEnd,'end');t.dispatchEvent(new Event('input'));}};
let nameCallback;
function askName(title,initial,callback){$('name-title').textContent=title;$('name-input').value=initial;$('name-error').textContent='';nameCallback=callback;$('name-dialog').showModal();$('name-input').focus();$('name-input').select();}
$('cancel-name').onclick=()=>$('name-dialog').close();
$('name-form').onsubmit=e=>{e.preventDefault();try{const name=fileName($('name-input').value);nameCallback(name);$('name-dialog').close();}catch(err){$('name-error').textContent=err.message;}};
let confirmCallback;
function confirmAction(title,text,callback){$('confirm-title').textContent=title;$('confirm-text').textContent=text;confirmCallback=callback;$('confirm-dialog').showModal();}
$('cancel-confirm').onclick=()=>$('confirm-dialog').close();
$('accept-confirm').onclick=action(async()=>{$('confirm-dialog').close();await confirmCallback();});
function addFile(name,content=''){
  if(project.files.length>=100)throw new Error('The workspace supports up to 100 files.');
  if(project.files.reduce((n,f)=>n+f.content.length,content.length)>2_000_000)throw new Error('Workspace text limit reached. Export files before adding more.');
  if(project.files.some(f=>f.name.toLowerCase()===name.toLowerCase()))throw new Error('A file with that name already exists.');
  project.files.push({name,content});project.activeFile=name;renderEditor();save();showView('code');
}
$('new-file').onclick=()=>askName('New file','untitled.js',name=>addFile(name));
$('rename-file').onclick=()=>askName('Rename file',project.activeFile,name=>{
  if(project.files.some(f=>f!==currentFile()&&f.name.toLowerCase()===name.toLowerCase()))throw new Error('A file with that name already exists.');
  currentFile().name=name;project.activeFile=name;renderEditor();save();
});
$('delete-file').onclick=()=>confirmAction('Remove '+project.activeFile+'?','This removes the browser copy. Your original imported file is unchanged.',()=>{project.files=project.files.filter(f=>f!==currentFile());project.activeFile=project.files[0].name;renderEditor();save();});
$('download-file').onclick=()=>download(project.activeFile,currentFile().content);
$('import-files').onclick=()=>$('files-input').click();
$('files-input').onchange=async e=>{
  try {
    const incoming=[];
    for(const file of e.target.files){if(file.size>1_000_000)throw new Error('Each imported text file must be under 1 MB.');const content=await file.text();if(content.includes('\0'))throw new Error('Only text files are supported.');incoming.push({name:fileName(file.name),content});}
    const candidate=validateProject({...project,files:[...project.files,...incoming],activeFile:incoming[0]?.name||project.activeFile});
    project=candidate;renderEditor();save();toast('Files imported. The originals are unchanged.');
  }catch(err){toast(err.message);}finally{e.target.value='';}
};
$('project-name').value=project.name;$('project-name').oninput=e=>{project.name=e.target.value;save();};
$('export-project').onclick=()=>{saveNow();download('northstar-workspace.json',JSON.stringify(project,null,2),'application/json');toast('Workspace exported. API keys and chat history are not included.');};
$('import-project').onclick=()=>$('workspace-input').click();
$('workspace-input').onchange=async e=>{
  try{const file=e.target.files[0];if(!file)return;if(file.size>20_000_000)throw new Error('Workspace file must be under 20 MB.');const next=validateProject(JSON.parse(await file.text()));
    confirmAction('Replace this workspace?','Importing replaces the current files, notebook, tasks, and drawing. Export the current workspace first if you need a backup.',()=>{project=next;autosaveEnabled=true;$('project-name').value=project.name;$('notes').value=project.notes;$('model').value=project.model;$('output-limit').value=project.maxTokens;board.load(project.drawing);renderEditor();renderTasks();save();$('preview-panel').hidden=true;$('preview-frame').removeAttribute('srcdoc');toast('Workspace imported.');});
  }catch(err){toast(err.message);}finally{e.target.value='';}
};
$('preview-code').onclick=action(()=>{
  const html=currentFile().name.match(/\.html?$/i)?currentFile():project.files.find(f=>/\.html?$/i.test(f.name));
  if(!html)throw new Error('Add an HTML file to preview. Other languages can be edited and downloaded.');
  const css=project.files.find(f=>f.name==='style.css')?.content||'';
  const js=project.files.find(f=>f.name==='main.js')?.content||'';
  const doc=new DOMParser().parseFromString(html.content,'text/html');
  doc.querySelectorAll('script[src], link, base, meta[http-equiv]').forEach(e=>e.remove());
  const policy=doc.createElement('meta');policy.httpEquiv='Content-Security-Policy';
  policy.content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'; object-src 'none'";
  doc.head.prepend(policy);
  const style=doc.createElement('style');style.textContent=css.replace(/<\/style/gi,'<\\/style');doc.head.append(style);
  const script=doc.createElement('script');script.textContent=js.replace(/<\/script/gi,'<\\/script');doc.body.append(script);
  $('preview-frame').srcdoc='<!doctype html>'+doc.documentElement.outerHTML;$('preview-panel').hidden=false;
});
$('close-preview').onclick=()=>{$('preview-panel').hidden=true;$('preview-frame').removeAttribute('srcdoc');};
const board=new DrawingBoard($('drawing'),project.drawing,strokes=>{project.drawing=strokes;save();},toast);
document.querySelectorAll('[data-tool]').forEach(b=>b.onclick=()=>{board.tool=b.dataset.tool;document.querySelectorAll('[data-tool]').forEach(x=>x.classList.toggle('selected',x===b));});
$('draw-color').oninput=e=>board.color=e.target.value;$('draw-width').oninput=e=>board.width=Number(e.target.value);
$('undo-draw').onclick=()=>board.undo();$('redo-draw').onclick=()=>board.redo();
$('clear-draw').onclick=()=>confirmAction('Clear the board?','This removes all strokes. Export a PNG first if you need a copy.',()=>board.clear());
$('export-draw').onclick=()=>board.exportPNG(blob=>{if(blob)download('northstar-drawing.png',blob);});
$('notes').value=project.notes;$('notes').maxLength=200_000;$('notes').oninput=e=>{project.notes=e.target.value;save();};
$('export-notes').onclick=()=>download('notebook.md',project.notes,'text/markdown');
function renderTasks(){
  $('task-count').textContent=project.tasks.filter(t=>t.done).length+'/'+project.tasks.length;
  $('tasks').replaceChildren(...project.tasks.map(t=>{
    const row=el('div','','task-row');const label=el('label'),check=el('input');check.type='checkbox';check.checked=t.done;
    check.onchange=()=>{t.done=check.checked;renderTasks();save();};label.append(check,el('span',t.text,t.done?'done':''));
    const remove=el('button','×');remove.setAttribute('aria-label','Remove task '+t.text);remove.onclick=()=>{project.tasks=project.tasks.filter(x=>x!==t);renderTasks();save();};row.append(label,remove);return row;
  }));
}
$('task-form').onsubmit=e=>{e.preventDefault();const text=$('task-input').value.trim();if(!text)return;if(project.tasks.length>=200){toast('Keep the list under 200 tasks.');return;}project.tasks.push({id:crypto.randomUUID(),text,done:false});$('task-input').value='';renderTasks();save();};
function selectUtility(name){
  utility=name;document.querySelectorAll('[data-utility]').forEach(b=>b.classList.toggle('selected',b.dataset.utility===name));
  $('utility-output').readOnly=name!=='diff';$('input-label').textContent=name==='diff'?'Before':'Input';$('output-label').textContent=name==='diff'?'After':'Output';
  $('utility-input').value='';$('utility-output').value='';$('diff-result').hidden=true;$('utility-status').textContent='';
  const actions=name==='json'?[['format','Format JSON'],['minify','Minify'],['validate','Validate']]:name==='encoding'?[['base64-encode','Base64 encode'],['base64-decode','Base64 decode'],['url-encode','URL encode'],['url-decode','URL decode']]:[['diff','Compare']];
  $('utility-actions').replaceChildren(...actions.map(([id,label])=>{const b=el('button',label);b.onclick=()=>{
    try{
      if(id==='diff'){
        const diff=lineDiff($('utility-input').value,$('utility-output').value);$('diff-result').replaceChildren(...diff.map(d=>el('div',(d.kind==='add'?'+ ':d.kind==='remove'?'- ':'  ')+d.text,d.kind)));$('diff-result').hidden=false;
        $('utility-status').textContent=diff.filter(d=>d.kind==='add').length+' added · '+diff.filter(d=>d.kind==='remove').length+' removed';
      }else{const result=transformText(id,$('utility-input').value);if(id==='validate')$('utility-status').textContent=result;else{$('utility-output').value=result;$('utility-status').textContent='Done · processed locally';}}
    }catch(err){$('utility-status').textContent=err.message;}
  };return b;}));
}
document.querySelectorAll('[data-utility]').forEach(b=>b.onclick=()=>selectUtility(b.dataset.utility));
$('copy-utility').onclick=action(async()=>{await navigator.clipboard.writeText(utility==='diff'?$('diff-result').innerText:$('utility-output').value);toast('Copied output.');});
function renderConnection(){
  $('connection-state').textContent=config.connected?'Key connected':'Connect a model';$('open-settings').classList.toggle('connected',config.connected);
  $('connection-detail').textContent=config.connected?'Key available from '+config.source+'. A model request will verify access.':'No API key connected.';
  $('model-status').textContent=config.connected?'Ready for your selected model':'Bring your own API key';$('chat-state').textContent=config.connected?'Ready when you are':'No model connected';
  $('disconnect').disabled=!config.connected;
  $('test-free-model').disabled=!config.connected||busy;
}
function openSettings(){voice.cancel();$('settings').showModal();}
$('open-settings').onclick=openSettings;$('settings-nav').onclick=openSettings;$('chat-connect').onclick=openSettings;
$('close-settings').onclick=()=>{$('api-key').value='';$('settings').close();};
$('settings').addEventListener('close',()=>$('api-key').value='');
$('connect').onclick=action(async()=>{
  const key=$('api-key').value.trim();$('api-key').value='';const result=await api('/api/connect',{key});config={...config,...result};renderConnection();toast('Key stored for this session. Choose a model to start.');
});
$('disconnect').onclick=action(async()=>{config={...config,...await api('/api/disconnect',{})};renderConnection();toast('Disconnected. Session key removed from server memory.');});
$('output-limit').value=project.maxTokens;$('output-limit').onchange=e=>{project.maxTokens=Number(e.target.value);save();};
if(!project.model)project.model='openrouter/free';
$('model').value=project.model;$('model').onchange=e=>{project.model=e.target.value.trim();save();};
$('refresh-models').onclick=action(async()=>{
  $('refresh-models').disabled=true;$('model-status').textContent='Loading models from OpenRouter…';
  try{const result=await api('/api/models',{});$('model-options').replaceChildren(...result.models.map(m=>{const o=el('option',m.name);o.value=m.id;return o;}));$('model-status').textContent=result.models.length+' models · type to search';}
  catch(e){$('model-status').textContent='Could not load models';throw e;}
  finally{$('refresh-models').disabled=false;}
});
$('use-free-model').onclick=()=>{if(busy||voiceBusy)return;project.model='openrouter/free';$('model').value=project.model;save();toast('Free Models Router selected. Your API key is still required.');};
document.querySelectorAll('[data-prompt]').forEach(b=>b.onclick=()=>{$('prompt').value=b.dataset.prompt;$('prompt').focus();});
$('review-code').onclick=()=>{$('prompt').value='Review this code for bugs, clarity, and practical improvements.';$('attach-file').checked=true;$('prompt').focus();};
function renderMessage(role,text,meta=''){
  const article=el('article','', 'message '+role);article.append(el('div',role==='user'?'YOU':'NORTHSTAR','message-role'));
  const pattern=/```([^\n`]*)\n([\s\S]*?)```/g;let end=0;
  for(const m of text.matchAll(pattern)){
    if(m.index>end)article.append(el('div',text.slice(end,m.index),'message-text'));
    const code=m[2].replace(/\n$/,'');const block=el('div','','code-block'),bar=el('div','','code-block-bar');
    bar.append(el('span',m[1]||'code'));
    const copy=el('button','Copy');copy.onclick=action(async()=>{await navigator.clipboard.writeText(code);toast('Code copied.');});bar.append(copy);
    if(role==='assistant'){
      const insert=el('button','Add as file');insert.onclick=()=>{const ext=({javascript:'js',typescript:'ts',python:'py',html:'html',css:'css',json:'json',bash:'sh'})[m[1].trim()]||'txt';askName('Add model code as a new file','suggestion.'+ext,name=>addFile(name,code));};bar.append(insert);
    }
    block.append(bar,el('pre',code));article.append(block);end=m.index+m[0].length;
  }
  if(end<text.length)article.append(el('div',text.slice(end),'message-text'));
  if(meta)article.append(el('div',meta,'message-meta'));return article;
}
function setBusy(value){
  busy=value;const locked=busy||voiceBusy;
  for(const id of ['send-chat','new-chat','prompt','attach-file','model','use-free-model','review-code'])$(id).disabled=locked;
  document.querySelectorAll('[data-prompt]').forEach(b=>b.disabled=locked);
  $('voice-toggle').disabled=busy||!SpeechRecognition;
  $('voice-language').disabled=locked;
  $('test-free-model').disabled=locked||!config.connected;
  $('connect').disabled=busy;$('disconnect').disabled=busy||!config.connected;
  $('send-chat').textContent=busy?'Thinking…':'Send ↗';
  $('chat-state').textContent=busy?'Waiting for OpenRouter…':voiceBusy?'Finish dictation to send':config.connected?'Ready when you are':'No model connected';
}
$('send-chat').onclick=action(async()=>{
  if(busy||voiceBusy)return;if(!config.connected){openSettings();throw new Error('Connect your OpenRouter key first.');}
  const prompt=$('prompt').value.trim(),model=$('model').value.trim();
  if(!prompt)throw new Error('Write a message first.');if(!model)throw new Error('Enter a model ID or load the model list.');
  if(messages.length>=28)throw new Error('Start a new chat to keep the conversation within its size limit.');
  const file=$('attach-file').checked?{...currentFile()}:null;
  const content=prompt+(file?'\n\nAttached file: '+file.name+'\n<project-file>\n'+file.content+'\n</project-file>':'');
  const next=[...messages,{role:'user',content}];
  if(next.reduce((n,m)=>n+m.content.length,0)>100000)throw new Error('Conversation exceeds 100,000 characters. Start a new chat or attach a smaller file.');
  project.model=model;save();setBusy(true);
  if(!messages.length)$('chat').replaceChildren();
  const pending=renderMessage('user',prompt,file?'Attached '+file.name:'');$('chat').append(pending);
  const waiting=el('div','Thinking with '+model+'…','thinking');$('chat').append(waiting);waiting.scrollIntoView({block:'nearest'});
  try{
    const result=await api('/api/chat',{model,messages:next,max_tokens:project.maxTokens});
    messages=[...next,{role:'assistant',content:result.content}];$('prompt').value='';$('attach-file').checked=false;
    waiting.remove();const reply=renderMessage('assistant',result.content,result.model+(result.usage.total_tokens?' · '+result.usage.total_tokens+' tokens':'')+(result.finish_reason==='length'?' · Output limit reached':''));$('chat').append(reply);reply.scrollIntoView({block:'nearest'});
  }catch(err){waiting.remove();pending.append(el('div','Not completed: '+err.message,'message-error'));throw err;}
  finally{setBusy(false);}
});
$('prompt').onkeydown=e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();$('send-chat').click();}};
$('new-chat').onclick=()=>{if(busy||voiceBusy)return;messages=[];$('chat').replaceChildren(el('div','New conversation. Only messages in this chat will be sent.','empty-chat'));toast('Chat cleared. It was not saved to disk.');};

const voice=new VoiceInput({
  createRecognition:SpeechRecognition?()=>new SpeechRecognition():null,
  onState:state=>{
    voiceBusy=state!=='idle';
    $('voice-toggle').textContent=state==='starting'?'■ Cancel':state==='listening'?'■ Stop':state==='stopping'?'Finishing…':'🎙 Dictate';
    $('voice-toggle').setAttribute('aria-label',state==='starting'?'Cancel dictation':voiceBusy?'Stop dictation':'Start dictation');
    $('voice-toggle').setAttribute('aria-pressed',String(voiceBusy));
    $('voice-toggle').classList.toggle('listening',voiceBusy);
    $('voice-cancel').hidden=!voiceBusy;
    $('voice-status').textContent=state==='starting'?'Waiting for microphone permission…':state==='listening'?'Listening… Stop to keep the transcript. Escape cancels.':state==='stopping'?'Finishing transcription…':'Microphone off. Review your prompt before sending.';
    setBusy(busy);
  },
  onTranscript:(final,interim)=>{
    $('voice-transcript').textContent=[final,interim].filter(Boolean).join(' ');
    $('voice-transcript').hidden=!(final||interim);
  },
  onComplete:text=>{
    try{$('prompt').value=appendTranscript(voiceDraft,text);$('voice-status').textContent='Transcript added. Review it, then click Send.';$('prompt').focus();}
    catch(e){$('voice-status').textContent=e.message;toast(e.message);}
  },
  onError:message=>{$('voice-status').textContent=message;},
});
function startDictation(){
  if(busy||voiceBusy)return;
  voiceDraft=$('prompt').value;
  voice.start($('voice-language').value);
}
$('voice-toggle').onclick=()=>{
  if(voice.state==='starting'){voice.cancel();return;}
  if(voice.active){voice.stop();return;}
  if(!voiceConsent){$('voice-consent').showModal();return;}
  startDictation();
};
$('voice-cancel').onclick=()=>{voice.cancel();$('voice-status').textContent='Dictation cancelled. Your previous prompt is unchanged.';};
$('start-voice-consent').onclick=()=>{voiceConsent=true;$('voice-consent').close();startDictation();};
$('close-voice-consent').onclick=()=>$('voice-consent').close();
$('cancel-voice-consent').onclick=()=>$('voice-consent').close();
window.addEventListener('pagehide',()=>voice.cancel());
// Never leave a microphone running after the user switches away.
document.addEventListener('visibilitychange',()=>{if(document.hidden)voice.cancel();});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&voice.active){voice.cancel();$('voice-status').textContent='Dictation cancelled. Your previous prompt is unchanged.';}});
$('test-free-model').onclick=async()=>{
  if(busy||voiceBusy)return;
  if(!config.connected){$('free-test-result').textContent='Connect your key first.';return;}
  setBusy(true);$('free-test-result').textContent='Testing openrouter/free…';
  try{
    const result=await api('/api/test-free',{});
    $('free-test-result').textContent='Response received from '+result.model+': '+result.content.slice(0,500)+(result.finish_reason==='length'?' (Output limit reached.)':'');
  }catch(e){$('free-test-result').textContent='Test failed: '+e.message;}
  finally{setBusy(false);}
};
if(!SpeechRecognition)$('voice-status').textContent='Voice unavailable in this browser. Open this workspace in Chrome with speech recognition support, or type your prompt.';
setBusy(false);

renderEditor();renderTasks();selectUtility('json');
try{const response=await fetch('/api/config');if(!response.ok)throw new Error();config=await response.json();renderConnection();}
catch{toast('Could not connect to the local server. Restart serve.py and reload.');}
if(loadError){$('save-state').textContent='Autosave paused';toast(loadError);}
