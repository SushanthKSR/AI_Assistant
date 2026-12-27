import { Runner, examples } from './core.mjs';
const $ = id => document.getElementById(id);
const allowed = () => [...document.querySelectorAll('#permissions input:checked')].map(x => x.value);
const node = (tag, text, cls) => { const el = document.createElement(tag); el.textContent = text; if (cls) el.className = cls; return el; };
const runner = new Runner(render);
function render(r) {
  const busy = ['running', 'confirming'].includes(r.status);
  $('status').textContent = ({idle:'Ready',preview:'Awaiting approval',running:'Running',confirming:'Needs approval',done:'Completed',stopped:'Stopped'})[r.status];
  $('plan').disabled = busy; $('request').disabled = busy;
  $('approve').disabled = r.status !== 'preview'; $('stop').disabled = !['preview','running','confirming'].includes(r.status);
  document.querySelectorAll('#permissions input, [data-open], #examples button').forEach(el => el.disabled = busy);
  $('plan-list').replaceChildren();
  if (!r.steps.length) $('plan-list').append(node('p', 'Your steps will appear here before anything happens.', 'empty'));
  r.steps.forEach((s, i) => {
    const row = node('div', '', 'step' + (i < r.index ? ' completed' : ''));
    row.append(node('span', i < r.index ? '✓' : String(i + 1), 'step-number'), node('span', s.label));
    if (s.sensitive) row.append(node('span', 'ASK', 'risk'));
    $('plan-list').append(row);
  });
  $('confirmation').hidden = r.status !== 'confirming';
  $('confirm-description').textContent = r.status === 'confirming' ? r.steps[r.index].label + '. This affects demo data only.' : '';
  $('welcome').hidden = r.desktop.app !== 'Home'; $('app-window').hidden = r.desktop.app === 'Home';
  $('app-title').textContent = r.desktop.app; $('app-content').replaceChildren();
  if (r.desktop.app === 'Notes') {
    $('app-content').append(node('div','PERSONAL / UNTITLED','small-label'), node('h2','A note to yourself.'), node('p',r.desktop.note,'note-text'));
  } else if (r.desktop.app === 'Files') {
    $('app-content').append(node('div','This PC  /  Documents','breadcrumb'));
    r.desktop.files.forEach(f => $('app-content').append(node('div', (f === 'designs' ? '▰  ' : '▤  ') + f,'file-row')));
  } else if (r.desktop.app === 'Mail') {
    $('app-content').append(node('div', r.desktop.sent ? 'SENT · SIMULATION ONLY' : 'DRAFT · SIMULATION ONLY','small-label'),node('p','To: alex@example.test'),node('h2','A quick hello'),node('p','Hi Alex, the Windows assistant prototype is ready to try.'),node('p',r.desktop.sent ? '✓ Message marked sent in the simulator. No email was delivered.' : 'Waiting for your approval.','mail-state'));
  }
  $('activity').replaceChildren(...r.log.slice(0, 12).map(item => {
    const li = node('li',''); li.append(node('time',item.time),node('span',item.message)); return li;
  }));
  if (!r.log.length) $('activity').append(node('li','No actions yet. Start with one of the example tasks.','muted'));
}
function guard(fn) { return async () => { $('error').textContent = ''; try { await fn(); } catch (e) { $('error').textContent = e.message; } }; }
examples.forEach((text,i) => {
  const b = node('button',['Write a note ↗','Delete a demo file ↗','Send a demo message ↗'][i]);
  b.onclick = () => { $('request').value = text; $('error').textContent = ''; }; $('examples').append(b);
});
$('plan').onclick = guard(() => runner.plan($('request').value, allowed()));
$('approve').onclick = guard(() => runner.approve(allowed()));
$('confirm').onclick = guard(() => runner.confirm());
$('decline').onclick = () => runner.stop(); $('stop').onclick = () => runner.stop();
$('reset').onclick = () => { runner.reset(); $('error').textContent = ''; };
document.addEventListener('keydown', e => { if (e.key === 'Escape' && ['preview','running','confirming'].includes(runner.status)) runner.stop(); });
document.querySelectorAll('[data-open]').forEach(b => b.onclick = guard(() => {
  $('request').value = 'Open ' + b.dataset.open; runner.plan($('request').value, allowed());
}));
render(runner);
