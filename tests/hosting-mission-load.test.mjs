import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const probe = readFileSync(new URL('../scripts/measure-mission-load.js', import.meta.url), 'utf8');
const marker = 'Research visuals reconciled after original world-ready';

function trial(log = []) {
  const window = Object.assign(new EventTarget(), {recompLog: log});
  const document = Object.assign(new EventTarget(), {
    visibilityState: 'visible', body: {dataset: {gameReady: 'true'}},
  });
  let now = 0, frame, timer;
  vm.runInNewContext(probe, {window, document, performance: {now: () => now},
    requestAnimationFrame: callback => { frame = callback; },
    cancelAnimationFrame: () => { frame = null; },
    setTimeout: callback => { timer = callback; }, clearTimeout: () => { timer = null; }});
  return {window, document, sample: window.majestyMissionSample,
    click: () => window.dispatchEvent(new Event('pointerdown')),
    advance: ms => { now += ms; frame(); }, expire: () => timer(), idle: () => !frame && !timer};
}

test('click to world-ready includes the first stall and waits two more browser frames', () => {
  const t = trial();
  t.click();
  t.advance(86);
  t.window.recompLog.push('regular stdout ' + marker);
  t.advance(13);
  t.advance(12);
  assert.ok(t.sample.running);
  t.advance(10);
  assert.equal(t.sample.elapsedMs, 121);
  assert.equal(t.sample.worldReadyMs, 99);
  assert.equal(t.sample.over50Ms, 1);
  assert.equal(t.sample.worstMs, 86);
  assert.ok(t.idle() && !t.sample.running);
});

test('a stale signal, missing click, hidden page or timeout cannot produce a load time', () => {
  assert.throws(() => trial([marker]), /before the first world/);
  for (const action of ['idle', 'hidden', 'late', 'timeout']) {
    const t = trial();
    if (action !== 'idle') t.click();
    if (action === 'hidden') t.document.dispatchEvent(new Event('visibilitychange'));
    else if (action === 'late') t.advance(30001);
    else t.expire();
    assert.ok(t.idle() && !t.sample.running && t.sample.error);
    assert.equal(t.sample.elapsedMs, undefined);
  }
});

test('game draws can stop while the browser keeps ticking, including the edges of the wait', () => {
  const t = trial();
  class Encoder { draw(...args) { return [this, ...args]; } }
  const original = Encoder.prototype.draw;
  t.window.GPURenderPassEncoder = Encoder;
  const encoder = new Encoder();
  t.click();
  for (let i = 0; i < 100; i++) t.advance(10);
  assert.deepEqual(encoder.draw(3, 2), [encoder, 3, 2]);
  t.advance(10);
  encoder.draw(3);
  for (let i = 0; i < 150; i++) t.advance(10);
  t.window.recompLog.push(marker);
  t.advance(10);
  t.advance(10);
  t.advance(10);
  assert.equal(t.sample.gameDraws, 2);
  assert.equal(t.sample.longestDrawGapMs, 1530);
  assert.equal(t.sample.worstMs, 10);
  assert.equal(Encoder.prototype.draw, original);
});

test('an invalidated mission probe restores only its own draw observer', () => {
  for (const replace of [true, false]) {
    const t = trial();
    class Encoder { draw() {} }
    const original = Encoder.prototype.draw;
    const next = () => {};
    t.window.GPURenderPassEncoder = Encoder;
    t.click();
    assert.notEqual(Encoder.prototype.draw, original);
    if (replace) Encoder.prototype.draw = next;
    t.expire();
    assert.equal(Encoder.prototype.draw, replace ? next : original);
    assert.equal(Boolean(t.sample.drawTrackingLost), replace);
    assert.ok(t.idle() && t.sample.error);
  }
});
