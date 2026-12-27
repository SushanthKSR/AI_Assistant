import test from 'node:test';
import assert from 'node:assert/strict';
import {Runner, planRequest} from '../core.mjs';
const apps = ['Notes', 'Files', 'Mail'];
const create = (delay = 0) => new Runner(() => {}, delay);
test('preview never changes the desktop; approved note task does', async () => {
  const r = create(); r.plan('Open Notes and type Hello Windows', apps);
  assert.equal(r.desktop.app, 'Home');
  await r.approve(apps);
  assert.equal(r.desktop.note, 'Hello Windows'); assert.equal(r.status, 'done');
});
test('deletion needs a second approval', async () => {
  const r = create(); r.plan('Open Files and delete draft.txt', apps); await r.approve(apps);
  assert.equal(r.status, 'confirming'); assert.ok(r.desktop.files.includes('draft.txt'));
  await r.confirm(); assert.ok(!r.desktop.files.includes('draft.txt')); assert.equal(r.status, 'done');
});
test('declined send cannot be confirmed later', async () => {
  const r = create(); r.plan('Open Mail and send a message', apps); await r.approve(apps);
  r.stop(); await r.confirm(); assert.equal(r.desktop.sent, false);
});
test('stop cancels an action waiting to execute', async () => {
  const r = create(25); r.plan('Open Notes and type cancelled', apps);
  const pending = r.approve(apps); r.stop(); await pending;
  assert.equal(r.desktop.app, 'Home'); assert.equal(r.status, 'stopped');
});
test('reset invalidates the pending run even after a new plan', async () => {
  const r = create(25); r.plan('Open Notes', apps); const pending = r.approve(apps);
  r.reset(); r.plan('Open Files', apps); await pending;
  assert.equal(r.desktop.app, 'Home'); assert.equal(r.status, 'preview');
});
test('app restrictions are checked at planning and execution', async () => {
  const r = create(); assert.throws(() => r.plan('Open Mail', ['Notes']));
  r.plan('Open Mail', apps); await assert.rejects(r.approve(['Notes']));
  assert.equal(r.desktop.app, 'Home');
});
test('unrecognized tasks fail closed', () => {
  assert.throws(() => planRequest('Open Terminal and run something'));
  assert.throws(() => planRequest('Open Mail and send a message then delete everything'));
});
