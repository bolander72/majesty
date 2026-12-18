import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const probe = readFileSync(new URL('../scripts/measure-gameplay-frames.js', import.meta.url), 'utf8');

function trial() {
  let now = 0, finish;
  class GPUCommandEncoder { copyTextureToTexture() {} }
  class GPURenderPassEncoder { draw() {} }
  const encoder = new GPUCommandEncoder(), pass = new GPURenderPassEncoder();
  const queue = Object.create({writeTexture() {}});
  const submit = () => 42;
  Object.defineProperty(queue, 'submit', {configurable: true, value: submit});
  const window = Object.assign(new EventTarget(), {Module: {preinitializedWebGPUDevice: {queue}}});
  const document = Object.assign(new EventTarget(), {
    visibilityState: 'visible', body: {dataset: {gameReady: 'true'}},
    querySelector: () => ({width: 1920, height: 1080}),
  });
  const start = () => vm.runInNewContext(probe, {
    window, document, GPUCommandEncoder, GPURenderPassEncoder,
    performance: {now: () => now}, setTimeout: fn => { finish = fn; },
  });
  function frame(t, bytes = 1920 * 1080 * 4) {
    now = t;
    if (bytes) { queue.writeTexture({}, {byteLength: bytes}); pass.draw(); }
    encoder.copyTextureToTexture();
    assert.equal(queue.submit(), 42);
  }
  return {window, document, queue, pass, start, frame, end() {
    now = 9760;
    finish();
    assert.equal(queue.submit, submit);
    assert.equal(Object.hasOwn(queue, 'writeTexture'), false);
    return window.majestyFrameSample;
  }};
}

test('count fresh compositions separately from repeats and superseded uploads', () => {
  const t = trial();
  const draw = t.pass.draw;
  t.start();
  assert.throws(t.start, /Invalid gameplay/);
  t.frame(10);
  t.frame(20, 0);
  t.queue.writeTexture({}, {byteLength: 1920 * 1080 * 4});
  t.frame(75);
  t.frame(95);
  const r = t.end();
  assert.equal(t.pass.draw, draw);
  assert.deepEqual([r.uploads, r.repeats, r.fresh, r.p95Ms, r.over50Ms], [4, 1, 3, 65, 1]);
});

test('exclude hidden, resized and scaled-up gameplay', () => {
  for (const reason of ['hidden', 'resize', 'scaled']) {
    const t = trial();
    t.start();
    t.frame(10);
    if (reason === 'hidden') t.document.dispatchEvent(new Event('visibilitychange'));
    if (reason === 'resize') t.window.dispatchEvent(new Event('resize'));
    t.frame(30, reason === 'scaled' ? 800 * 600 * 4 : undefined);
    assert.ok(t.end().error);
  }
});
