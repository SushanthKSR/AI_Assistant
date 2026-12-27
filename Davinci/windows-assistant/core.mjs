export const examples = [
  'Open Notes and type Plan our Windows assistant',
  'Open Files and delete draft.txt',
  'Open Mail and send a message',
];

export function planRequest(input) {
  const text = input.trim();
  if (!text) throw new Error('Type a task first.');
  if (text.length > 1000) throw new Error('Keep this demo task under 1,000 characters.');
  const note = text.match(/^open notes(?: and type ([\s\S]+))?$/i);
  if (note) return [{ app: 'Notes', kind: 'open', label: 'Open Notes' },
    ...(note[1] ? [{ app: 'Notes', kind: 'type', value: note[1], label: 'Replace the simulated note with your text' }] : [])];
  if (/^open files(?: and delete draft\.txt)?$/i.test(text)) return [
    { app: 'Files', kind: 'open', label: 'Open Files' },
    ...(/ and delete /i.test(text) ? [{ app: 'Files', kind: 'delete', value: 'draft.txt', sensitive: true, label: 'Delete draft.txt from the simulated folder' }] : [])];
  if (/^open mail(?: and send a message)?$/i.test(text)) return [
    { app: 'Mail', kind: 'open', label: 'Open Mail' },
    ...(/ and send /i.test(text) ? [{ app: 'Mail', kind: 'send', sensitive: true, label: 'Send the sample message to alex@example.test' }] : [])];
  throw new Error('This offline planner supports the example tasks below. General language and model connections are not implemented yet.');
}

export const freshDesktop = () => ({ app: 'Home', note: 'A blank space for your next idea.', files: ['draft.txt', 'roadmap.pdf', 'designs'], sent: false });

export class Runner {
  constructor(onChange, delay = 900) {
    this.onChange = onChange; this.delay = delay; this.desktop = freshDesktop();
    this.steps = []; this.index = 0; this.status = 'idle'; this.generation = 0; this.log = [];
  }
  emit(message) {
    if (message) this.log.unshift({ time: new Date().toLocaleTimeString(), message });
    this.onChange(this);
  }
  plan(input, allowed) {
    if (['running', 'confirming'].includes(this.status)) throw new Error('Stop the current task before planning another.');
    const steps = planRequest(input);
    if (steps.some(s => !allowed.includes(s.app))) throw new Error('This task needs an app that is disabled in Allowed apps.');
    this.generation++; this.steps = steps; this.index = 0; this.status = 'preview';
    this.emit('Plan ready. No actions taken.');
  }
  async approve(allowed) {
    if (this.status !== 'preview') return;
    if (this.steps.some(s => !allowed.includes(s.app))) { this.stop(); throw new Error('App access changed. Create a new plan.'); }
    this.status = 'running'; this.emit('Plan approved. Executing in the simulator.');
    await this.advance(this.generation);
  }
  async advance(token) {
    while (this.index < this.steps.length && token === this.generation && this.status === 'running') {
      const step = this.steps[this.index];
      if (step.sensitive) { this.status = 'confirming'; this.emit('Paused: approval required for ' + step.kind + '.'); return; }
      await new Promise(resolve => setTimeout(resolve, this.delay));
      if (token !== this.generation || this.status !== 'running') return;
      this.apply(step); this.index++; this.emit(step.label);
    }
    if (token === this.generation && this.status === 'running') { this.status = 'done'; this.emit('Task completed in the simulator.'); }
  }
  apply(step) {
    if (step.kind === 'open') this.desktop.app = step.app;
    if (step.kind === 'type') this.desktop.note = step.value;
    if (step.kind === 'delete') this.desktop.files = this.desktop.files.filter(f => f !== step.value);
    if (step.kind === 'send') this.desktop.sent = true;
  }
  async confirm() {
    if (this.status !== 'confirming') return;
    const step = this.steps[this.index]; this.apply(step); this.index++;
    this.status = 'running'; this.emit('Approved: ' + step.label);
    await this.advance(this.generation);
  }
  stop() { this.generation++; this.status = 'stopped'; this.emit('Stopped. Pending actions cancelled; completed actions remain.'); }
  reset() {
    this.generation++; this.desktop = freshDesktop(); this.steps = []; this.index = 0;
    this.status = 'idle'; this.log = []; this.emit('Demo reset.');
  }
}
