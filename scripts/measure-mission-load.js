// Evaluate once in a fresh, owned test tab just before clicking Start or Load.
// The player sends both print and printErr to recompLog. The DOM event only
// carries printErr. Keep measurements local and never export game log text.
(() => {
  const ready = () => window.recompLog.some(line =>
    line.includes('Research visuals reconciled after original world-ready'));
  if (!document.body.dataset.gameReady || document.visibilityState !== 'visible' ||
      !Array.isArray(window.recompLog) || window.majestyMissionSample?.running || ready())
    throw Error('Mission sample needs a visible game before the first world loads');

  const sample = window.majestyMissionSample = {running: true, frames: 0, worstMs: 0, over50Ms: 0};
  let start, last, frame, timer, afterReady = 0, lastDraw;
  let restoreDraw;
  // As in measure-gameplay-frames.js, this presenter only draws a full-screen
  // triangle for a fresh composite. The browser can keep scheduling animation
  // callbacks during a long gap between composites. Include both edge gaps.
  function observeDraws() {
    const target = window.GPURenderPassEncoder?.prototype;
    const prior = target && Object.getOwnPropertyDescriptor(target, 'draw');
    if (!prior?.configurable || typeof prior.value !== 'function') return;
    function draw(...args) {
      const result = Reflect.apply(prior.value, this, args);
      const now = performance.now();
      sample.longestDrawGapMs = Math.max(sample.longestDrawGapMs, now - lastDraw);
      lastDraw = now;
      sample.gameDraws++;
      return result;
    }
    Object.defineProperty(target, 'draw', {...prior, value: draw});
    lastDraw = start;
    sample.gameDraws = sample.longestDrawGapMs = 0;
    restoreDraw = () => {
      if (target.draw === draw) Object.defineProperty(target, 'draw', prior);
      else sample.drawTrackingLost = true;
    };
  }
  function finish(error) {
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    window.removeEventListener('pointerdown', begin, true);
    document.removeEventListener('visibilitychange', invalidate);
    restoreDraw?.();
    if (error) sample.error = error;
    else {
      sample.elapsedMs = last - start;
      if (restoreDraw)
        sample.longestDrawGapMs = Math.max(sample.longestDrawGapMs, last - lastDraw);
    }
    sample.running = false;
  }
  function invalidate() { finish('Visibility changed'); }
  function tick() {
    const now = performance.now();
    if (now - start >= 30000) return finish('Mission sample timed out');
    const gap = now - last;
    sample.frames++;
    sample.worstMs = Math.max(sample.worstMs, gap);
    if (gap > 50) sample.over50Ms++;
    last = now;
    if (afterReady) {
      if (--afterReady === 0) return finish();
    } else if (ready()) {
      sample.worldReadyMs = now - start;
      afterReady = 2;
    }
    frame = requestAnimationFrame(tick);
  }
  function begin() {
    clearTimeout(timer);
    if (ready()) return finish('World already loaded');
    start = last = performance.now();
    observeDraws();
    timer = setTimeout(() => finish('Mission sample timed out'), 30000);
    frame = requestAnimationFrame(tick);
  }
  timer = setTimeout(() => finish('No click'), 10000);
  window.addEventListener('pointerdown', begin, {once: true, capture: true});
  document.addEventListener('visibilitychange', invalidate);
  return true;
})()
