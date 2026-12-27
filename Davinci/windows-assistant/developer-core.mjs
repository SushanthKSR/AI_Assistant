export const STORAGE_KEY = 'northstar.workspace.v1';
export const defaultProject = () => ({
  version: 1, name: 'My workspace', activeFile: 'index.html',
  files: [
    {name:'index.html', content:'<!doctype html>\n<html lang="en">\n<head>\n  <meta charset="UTF-8">\n  <title>My first idea</title>\n</head>\n<body>\n  <main>\n    <span class="eyebrow">MADE IN NORTHSTAR</span>\n    <h1>Start with a small idea.</h1>\n    <p>Your next project starts right here.</p>\n    <button id="hello">Say hello ↗</button>\n    <p id="message"></p>\n  </main>\n</body>\n</html>'},
    {name:'style.css', content:'body {\n  margin: 0;\n  min-height: 100vh;\n  display: grid;\n  place-items: center;\n  background: #f3f5ec;\n  color: #294b3c;\n  font-family: system-ui, sans-serif;\n}\nmain { padding: 48px; }\n.eyebrow { font-size: 11px; letter-spacing: 3px; }\nh1 { font-family: Georgia, serif; font-size: 42px; font-weight: 400; }\np { color: #788574; }\nbutton { background: #355e47; color: white; border: 0; padding: 12px 20px; border-radius: 8px; cursor: pointer; }'},
    {name:'main.js', content:"const button = document.querySelector('#hello');\nbutton.addEventListener('click', () => {\n  document.querySelector('#message').textContent = 'Hello from your workspace!';\n});"},
  ],
  notes: '# Project notebook\n\nWhat are we building?\n\n- The problem\n- The smallest useful version\n- What to try next\n',
  tasks: [{id:'welcome', text:'Build something small, then make it better.', done:false}],
  drawing: [], model: '', maxTokens: 2048,
});
export function fileName(value) {
  const name = value.trim();
  if (!name || name.length > 120 || /[\\/\x00-\x1f<>:"|?*]/.test(name) || /^\.+$/.test(name)) throw new Error('Use a filename up to 120 characters without folders or special characters.');
  return name;
}
export function validateProject(value) {
  if (!value || value.version !== 1 || !Array.isArray(value.files) || !value.files.length || value.files.length > 100) throw new Error('This is not a Northstar workspace (version 1, 1–100 files).');
  const files = value.files.map(f => {
    if (!f || typeof f.name !== 'string' || typeof f.content !== 'string') throw new Error('Invalid file in workspace.');
    return {name:fileName(f.name), content:f.content};
  });
  if (new Set(files.map(f=>f.name.toLowerCase())).size !== files.length) throw new Error('Filenames must be unique.');
  if (files.reduce((n,f)=>n+f.content.length,0) > 2_000_000) throw new Error('Keep the workspace under 2 million text characters.');
  const defaults = defaultProject();
  const strokes = Array.isArray(value.drawing) ? value.drawing : [];
  if (strokes.length > 2000 || JSON.stringify(strokes).length > 2_000_000) throw new Error('Drawing is too large.');
  for (const s of strokes) {
    if (!s || !['pen','line','rect','ellipse'].includes(s.tool) || !/^#[0-9a-f]{6}$/i.test(s.color) || !Number.isFinite(s.width) || s.width < 1 || s.width > 30 || !Array.isArray(s.points) || !s.points.length || s.points.length > 20000 || s.points.some(p=>!Array.isArray(p)||p.length!==2||p.some(x=>!Number.isFinite(x)||Math.abs(x)>2000))) throw new Error('Invalid drawing data.');
  }
  const tasks = Array.isArray(value.tasks) ? value.tasks.slice(0,200).map((t,i)=>({id:String(i),text:String(t.text ?? '').slice(0,500),done:!!t.done})) : [];
  return {version:1, name:typeof value.name === 'string' ? value.name.slice(0,80) : defaults.name,
    files, activeFile:files.some(f=>f.name===value.activeFile)?value.activeFile:files[0].name,
    notes:typeof value.notes === 'string'?value.notes.slice(0,200_000):'', tasks, drawing:strokes,
    model:typeof value.model === 'string'?value.model.slice(0,200):'', maxTokens:[512,1024,2048,4096,8192].includes(value.maxTokens)?value.maxTokens:2048};
}
export function transformText(action, input) {
  switch(action) {
    case 'format': return JSON.stringify(JSON.parse(input), null, 2);
    case 'minify': return JSON.stringify(JSON.parse(input));
    case 'validate': JSON.parse(input); return 'Valid JSON.';
    case 'base64-encode': return btoa(Array.from(new TextEncoder().encode(input), b=>String.fromCharCode(b)).join(''));
    case 'base64-decode': return new TextDecoder('utf-8',{fatal:true}).decode(Uint8Array.from(atob(input.trim()),c=>c.charCodeAt(0)));
    case 'url-encode': return encodeURIComponent(input);
    case 'url-decode': return decodeURIComponent(input);
    default: throw new Error('Unknown utility.');
  }
}
export function lineDiff(before, after) {
  const a=before.split('\n'), b=after.split('\n');
  if(a.length>500 || b.length>500) throw new Error('Diff supports up to 500 lines per side.');
  const dp=Array.from({length:a.length+1},()=>new Uint16Array(b.length+1));
  for(let i=a.length-1;i>=0;i--) for(let j=b.length-1;j>=0;j--) dp[i][j]=a[i]===b[j]?1+dp[i+1][j+1]:Math.max(dp[i+1][j],dp[i][j+1]);
  const result=[];let i=0,j=0;
  while(i<a.length || j<b.length) {
    if(i<a.length && j<b.length && a[i]===b[j]){result.push({kind:'same',text:a[i]});i++;j++;}
    else if(j<b.length && (i===a.length || dp[i][j+1]>=dp[i+1][j])){result.push({kind:'add',text:b[j++]});}
    else result.push({kind:'remove',text:a[i++]});
  }
  return result;
}
export function codeBlocks(text) {
  return [...text.matchAll(/```([^\n`]*)\n([\s\S]*?)```/g)].map(m=>({language:m[1].trim(),code:m[2].replace(/\n$/,'')}));
}
