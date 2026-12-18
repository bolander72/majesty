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
  let start, last, frame, timer, afterReady = 0;
  function finish(error) {
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    window.removeEventListener('pointerdown', begin, true);
    document.removeEventListener('visibilitychange', invalidate);
    if (error) sample.error = error;
    else sample.elapsedMs = last - start;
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
    timer = setTimeout(() => finish('Mission sample timed out'), 30000);
    frame = requestAnimationFrame(tick);
  }
  timer = setTimeout(() => finish('No click'), 10000);
  window.addEventListener('pointerdown', begin, {once: true, capture: true});
  document.addEventListener('visibilitychange', invalidate);
  return true;
})()
