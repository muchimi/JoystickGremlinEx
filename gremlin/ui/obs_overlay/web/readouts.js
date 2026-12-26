// Display-only tracking. Never feed interpolated values back into GEX.
(() => {
  "use strict";
  const active = new Set();
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  let frame = 0;

  function tick(now) {
    frame = 0;
    for (const dial of active) {
      if (!dial.element.isConnected) {
        active.delete(dial);
        continue;
      }
      const dt = Math.max(0, (now - dial.time) / 1000);
      dial.time = now;
      const error = dial.target - dial.value;
      // Exact critically damped PD step for a constant target. Increase the
      // gains for large errors. Integral gain is zero to avoid wind-up.
      const rate = 14 + 24 * Math.abs(error) / (Math.abs(error) + dial.scale);
      const decay = Math.exp(-rate * dt);
      const slope = dial.velocity - rate * error;
      const step = error + (slope * dt - error) * decay;
      if (motion.matches || dt > .25 || !Number.isFinite(step) ||
          Math.abs(error - step) < dial.tolerance || Math.abs(step) >= Math.abs(error)) {
        dial.value = dial.target;
        dial.velocity = 0;
        active.delete(dial);
      } else {
        dial.value += step;
        dial.velocity = (dial.velocity - rate * slope * dt) * decay;
      }
      dial.draw(dial.value);
    }
    if (active.size) frame = requestAnimationFrame(tick);
  }

  class Readout {
    constructor(element, draw, {smooth = true, whole = false, scale = 10, tolerance = .0001} = {}) {
      this.element = element;
      this.draw = value => draw(whole && Number.isFinite(value) ? Math.round(value) : value);
      this.smooth = smooth;
      this.scale = scale;
      this.tolerance = whole ? .01 : tolerance;
      this.velocity = 0;
    }

    set(target) {
      if (this.target === target && this.initialized) return;
      this.initialized = true;
      this.target = target;
      if (!this.smooth || motion.matches || !Number.isFinite(target) || !Number.isFinite(this.value)) {
        active.delete(this);
        this.velocity = 0;
        this.value = target;
        this.draw(target);
        return;
      }
      if ((target - this.value) * this.velocity <= 0) this.velocity = 0;
      if (!active.has(this)) this.time = performance.now();
      active.add(this);
      if (!frame) frame = requestAnimationFrame(tick);
    }
  }
  window.GexReadout = Readout;
})();
