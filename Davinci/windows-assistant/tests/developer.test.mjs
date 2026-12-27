import test from 'node:test';
import assert from 'node:assert/strict';
import {defaultProject,validateProject,fileName,transformText,lineDiff,codeBlocks} from '../developer-core.mjs';

test('project exports round trip files, notes, tasks and drawings without secrets',()=>{
  const p=defaultProject();p.notes='my notes';p.apiKey='not-exportable';p.drawing=[{tool:'rect',color:'#355e47',width:3,points:[[10,20],[100,200]]}];
  const restored=validateProject(JSON.parse(JSON.stringify(p)));
  assert.deepEqual(restored.files,p.files);assert.equal(restored.notes,p.notes);assert.deepEqual(restored.drawing,p.drawing);assert.ok(!('apiKey' in restored));
});
test('imports reject ambiguous names, oversized projects and malformed drawing data',()=>{
  const p=defaultProject();assert.throws(()=>fileName('../secrets'));
  assert.throws(()=>validateProject({...p,files:[...p.files,{name:'INDEX.HTML',content:''}]}));
  assert.throws(()=>validateProject({...p,files:[{name:'large.js',content:'x'.repeat(2_000_001)}]}));
  assert.throws(()=>validateProject({...p,drawing:[{tool:'script',points:[]}]}));
});
test('JSON formatter/minifier preserve values and reject invalid input',()=>{
  assert.equal(transformText('format','{"x":[1,true]}'),'{\n  "x": [\n    1,\n    true\n  ]\n}');
  assert.equal(transformText('minify',' { "x": 1 } '),'{"x":1}');assert.throws(()=>transformText('validate','{bad}'));
});
test('UTF-8 base64 and URL tools round trip Unicode',()=>{
  const text='Hello, नमस्ते 👋';assert.equal(transformText('base64-decode',transformText('base64-encode',text)),text);
  assert.equal(transformText('url-decode',transformText('url-encode',text)),text);
});
test('line diff preserves input and output sequences',()=>{
  const before='a\nb\nc',after='a\nd\nc';const diff=lineDiff(before,after);
  assert.equal(diff.filter(x=>x.kind!=='add').map(x=>x.text).join('\n'),before);
  assert.equal(diff.filter(x=>x.kind!=='remove').map(x=>x.text).join('\n'),after);
  assert.throws(()=>lineDiff('\n'.repeat(501),''));
});
test('model code extraction does not execute or interpret content',()=>{
  assert.deepEqual(codeBlocks('Example:\n```js\nalert("hi");\n```'),[{language:'js',code:'alert("hi");'}]);
});
