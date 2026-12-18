// Evaluate only in an owned, visible, single-game test tab. This is outside
// the player bundle. Return immediately so the driver can move the pointer.
(duration => {
  const {queue} = window.Module.preinitializedWebGPUDevice;
  const canvas = document.querySelector('#canvas');
  const {width, height} = canvas;
  if (!document.body.dataset.gameReady || document.visibilityState !== 'visible' ||
      window.majestyFrameSample?.running || !Number.isInteger(duration) ||
      duration < 1000 || duration > 15000) throw Error('Invalid gameplay sample');

  const undo = [];
  function count(target, key, record) {
    const original = target[key];
    if (typeof original !== 'function') throw Error('Unsupported renderer');
    const prior = Object.getOwnPropertyDescriptor(target, key);
    function measured(...args) {
      const result = Reflect.apply(original, this, args);
      record(...args);
      return result;
    }
    Object.defineProperty(target, key, {value: measured, configurable: true});
    undo.push(() => {
      if (target[key] !== measured) return;
      if (prior) Object.defineProperty(target, key, prior);
      else delete target[key];
    });
  }

  let uploads = 0, copies = 0, draws = 0, repeats = 0, last;
  let error;
  const gaps = [];
  const invalidate = () => { error = 'Visibility or viewport changed'; };
  const restore = () => { for (const reset of undo.reverse()) reset(); };
  const start = performance.now();
  try {
    for (const [target, event] of [[document, 'visibilitychange'], [window, 'resize']]) {
      target.addEventListener(event, invalidate);
      undo.push(() => target.removeEventListener(event, invalidate));
    }
    count(queue, 'writeTexture', (_, data) => {
      // A failed resize can stretch 800x600 game frames onto a 1080p canvas.
      if (data.byteLength >= 800 * 600 * 4) {
        if (data.byteLength !== width * height * 4) error = 'Game surface differs from canvas';
        uploads++;
      }
    });
    count(GPUCommandEncoder.prototype, 'copyTextureToTexture', () => copies++);
    count(GPURenderPassEncoder.prototype, 'draw', () => draws++);
    count(queue, 'submit', () => {
      // This presenter copies every composite. Only a newly composed frame
      // also draws a full-screen triangle. Extra uploads can be superseded.
      if (copies !== 1 || draws > 1) error = 'Unexpected presentation commands';
      if (draws) {
        const now = performance.now();
        if (last !== undefined) gaps.push(now - last);
        last = now;
      } else repeats++;
      draws = copies = 0;
    });
    window.majestyFrameSample = {running: true};
    setTimeout(() => {
      restore();
      const elapsedMs = performance.now() - start;
      if (width !== canvas.width || height !== canvas.height) invalidate();
      if (!uploads || !gaps.length) error = 'Insufficient game frames';
      gaps.sort((a, b) => a - b);
      window.majestyFrameSample = error ? {error} : {
        width, height, elapsedMs, uploads, repeats, fresh: gaps.length + 1,
        freshPerSecond: (gaps.length + 1) * 1000 / elapsedMs,
        p95Ms: gaps[Math.ceil(gaps.length * .95) - 1],
        worstMs: gaps.at(-1), over50Ms: gaps.filter(ms => ms > 50).length,
      };
    }, duration);
    return true;
  } catch (e) {
    restore();
    delete window.majestyFrameSample;
    throw e;
  }
})(9760)
