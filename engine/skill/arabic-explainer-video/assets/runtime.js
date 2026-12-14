// Deterministic animation engine. Everything is a function of time t (seconds, scene-local).
//   anim(el, {at, dur, from:{}, to:{}, ease:'out'|'back'|'inOut'|'linear'})
//   anim(el, {at, dur, fn:(p, t) => ({...})})   // custom motion; p = 0..1 clamped, t = scene time
//     fn returns ADDITIVE values for x, y, rotate, opacity, draw and MULTIPLICATIVE factors for scale, scaleX, scaleY.
//   onSeek(cb)   // cb(t) runs every seek (used for counters, typewriters)
//   sfx(name, at, vol)  // schedules a sound effect (mixed by render.py)
//   start(durationSeconds)
// Props: x, y (px), scale, scaleX, scaleY, rotate (deg), opacity, draw (0..1, SVG stroke draw-on).
(function () {
  const tracks = [], cbs = [];
  window.__sfx = [];
  const EASE = {
    linear: t => t,
    out: t => 1 - Math.pow(1 - t, 3),
    in: t => t * t * t,
    inOut: t => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2),
    back: t => { const c = 1.70158, c3 = c + 1; return 1 + c3 * Math.pow(t - 1, 3) + c * Math.pow(t - 1, 2); },
    elastic: t => (t === 0 || t === 1) ? t : Math.pow(2, -10 * t) * Math.sin((t * 10 - 0.75) * (2 * Math.PI) / 3) + 1,
    bounce: t => { const n = 7.5625, d = 2.75; if (t < 1 / d) return n * t * t; if (t < 2 / d) return n * (t -= 1.5 / d) * t + 0.75; if (t < 2.5 / d) return n * (t -= 2.25 / d) * t + 0.9375; return n * (t -= 2.625 / d) * t + 0.984375; },
  };
  const DEFAULT = { x: 0, y: 0, scale: 1, scaleX: 1, scaleY: 1, rotate: 0, opacity: 1 };
  const MULT = { scale: 1, scaleX: 1, scaleY: 1 };

  window.EASE = EASE;
  window.rng = function (seed) { let s = seed >>> 0; return function () { s = (s + 0x6D2B79F5) >>> 0; let t = s; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; };

  window.anim = function (el, o) {
    tracks.push({ el, at: o.at || 0, dur: Math.max(o.dur || 0.5, 0.001), from: o.from || {}, to: o.to || {}, ease: o.ease || 'out', fn: o.fn });
    if (!el.style.transformOrigin) el.style.transformOrigin = 'center';
    if (el instanceof SVGElement) el.style.transformBox = 'fill-box';
  };
  window.hideUntil = function (el, at) {
    anim(el, { at: 0, dur: 0.001, from: { opacity: 0 }, to: { opacity: 0 } });
    anim(el, { at: at, dur: 0.001, from: { opacity: 0 }, to: { opacity: 1 } });
  };
  window.onSeek = function (cb) { cbs.push(cb); };
  window.sfx = function (name, at, vol) { window.__sfx.push([name, at, vol === undefined ? 1 : vol]); };

  // Mouth/lip-sync level 0..1 from the real narration loudness (render.py injects ENVELOPE).
  window.mouthLevel = function (t) {
    const E = window.ENVELOPE;
    if (!E) return 0.5 + 0.5 * Math.sin(t * 15) * Math.sin(t * 4.3);
    const g = (window.__sceneStart || 0) + t, i = Math.round(g * (window.ENVELOPE_FPS || 30));
    return E[Math.max(0, Math.min(E.length - 1, i))] || 0;
  };

  function apply(t) {
    const sorted = tracks.slice().sort((a, b) => a.at - b.at);
    const state = new Map();
    for (const tr of sorted) {
      const s = state.get(tr.el) || {};
      state.set(tr.el, s);
      const p = Math.min(1, Math.max(0, (t - tr.at) / tr.dur));
      if (tr.fn) {
        if (t < tr.at) continue;
        const v = tr.fn(p, t);
        for (const k in v) {
          if (k in MULT) s[k] = (s[k] !== undefined ? s[k] : 1) * v[k];
          else s[k] = (s[k] !== undefined ? s[k] : (DEFAULT[k] || 0)) + v[k];
        }
        continue;
      }
      const e = (EASE[tr.ease] || EASE.out)(p);
      const keys = new Set([...Object.keys(tr.from), ...Object.keys(tr.to)]);
      keys.forEach(key => {
        if (t < tr.at && key in s) return;
        const a = tr.from[key] !== undefined ? tr.from[key] : (s[key] !== undefined ? s[key] : (DEFAULT[key] !== undefined ? DEFAULT[key] : 0));
        const b = tr.to[key] !== undefined ? tr.to[key] : a;
        s[key] = a + (b - a) * e;
      });
    }
    state.forEach((s, el) => {
      const x = s.x || 0, y = s.y || 0, r = s.rotate || 0;
      const sc = s.scale === undefined ? 1 : s.scale;
      const sx = sc * (s.scaleX === undefined ? 1 : s.scaleX), sy = sc * (s.scaleY === undefined ? 1 : s.scaleY);
      el.style.transform = `translate(${x}px, ${y}px) rotate(${r}deg) scale(${sx}, ${sy})`;
      if (s.opacity !== undefined) el.style.opacity = Math.max(0, Math.min(1, s.opacity));
      if (s.draw !== undefined) { el.setAttribute('pathLength', '1'); el.style.strokeDasharray = '1 1'; el.style.strokeDashoffset = String(1 - Math.max(0, Math.min(1, s.draw))); }
    });
    cbs.forEach(cb => cb(t));
  }

  window.seek = apply;
  window.start = function (duration) {
    window.SCENE_DURATION = duration;
    const go = () => { apply(0); window.__ready = true; };
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(go); else go();
  };
})();
