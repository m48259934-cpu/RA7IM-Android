// Effects and character motion. Requires runtime.js and components.js. All times are scene-local seconds.
(function () {
  const OUT = '#3B2A1E', NS = 'http://www.w3.org/2000/svg';
  const fx = {};
  const star = (r, c) => { let d = ''; for (let i = 0; i < 8; i++) { const a = i * Math.PI / 4, rr = i % 2 ? r * 0.38 : r; d += (i ? 'L' : 'M') + (r + Math.cos(a) * rr).toFixed(1) + ' ' + (r + Math.sin(a) * rr).toFixed(1); } return `<path d="${d}Z" fill="${c}" stroke="${OUT}" stroke-width="2.5" stroke-linejoin="round"/>`; };

  // ---- entrances / exits ----
  fx.pop = (el, at, o) => { o = o || {}; hideUntil(el, at); anim(el, { at, dur: o.dur || 0.4, from: { scale: o.from || 0.4 }, to: { scale: 1 }, ease: 'back' }); if (o.sound !== false) sfx('pop', at); return el; };
  fx.slideIn = (el, at, o) => { o = o || {}; hideUntil(el, at); anim(el, { at, dur: o.dur || 0.6, from: { x: o.dx || 0, y: o.dy || 0, opacity: 0 }, to: { x: 0, y: 0, opacity: 1 }, ease: o.ease || 'out' }); return el; };
  fx.dropIn = (el, at, o) => { o = o || {}; hideUntil(el, at); anim(el, { at, dur: o.dur || 0.7, from: { y: -(o.h || 500) }, to: { y: 0 }, ease: 'bounce' }); sfx('thud', at + (o.dur || 0.7) * 0.35, 0.7); return el; };
  fx.fadeOut = (el, at, dur) => anim(el, { at, dur: dur || 0.4, from: { opacity: 1 }, to: { opacity: 0 }, ease: 'linear' });
  fx.exitTo = (el, at, o) => { o = o || {}; anim(el, { at, dur: o.dur || 0.6, from: { x: 0, y: 0 }, to: { x: o.dx || 0, y: o.dy || 0 }, ease: 'in' }); };

  // ---- idle life ----
  fx.float = (el, o) => { o = o || {}; const a = o.amp || 8, sp = o.speed || 1.6, ph = o.phase || 0; anim(el, { at: 0, dur: 1, fn: (p, t) => ({ y: Math.sin(t * sp + ph) * a }) }); };
  fx.sway = (el, o) => { o = o || {}; const a = o.deg || 3, sp = o.speed || 1.3, ph = o.phase || 0; anim(el, { at: 0, dur: 1, fn: (p, t) => ({ rotate: Math.sin(t * sp + ph) * a }) }); };
  fx.drift = (el, o) => { o = o || {}; const sp = o.speed || 20; anim(el, { at: 0, dur: 1, fn: (p, t) => ({ x: t * sp * (o.dir || 1) }) }); };
  fx.breathe = (el, o) => { o = o || {}; const a = o.amp || 0.015; anim(el, { at: 0, dur: 1, fn: (p, t) => ({ scaleY: 1 + Math.sin(t * 2.2) * a, scaleX: 1 - Math.sin(t * 2.2) * a * 0.5 }) }); };
  fx.blink = (el, o) => { o = o || {}; const every = o.every || 3.4, off = o.offset || 1.1; anim(el, { at: 0, dur: 1, fn: (p, t) => { const ph = (t - off) % every; return { scaleY: (t >= off && ph < 0.16) ? 1 - 0.92 * Math.sin(ph / 0.16 * Math.PI) : 1 }; } }); };
  // Mouth opens with the real narration loudness. Pass the mouth element (e.g. host .mouth).
  fx.talk = (mouth, o) => { o = o || {}; const at = o.at || 0, end = o.until === undefined ? 1e9 : o.until; anim(mouth, { at, dur: 1, fn: (p, t) => { if (t > end) return { scaleY: 0.2 }; const L = mouthLevel(t); return { scaleY: 0.2 + L * 1.7, scaleX: 1 - 0.18 * L }; } }); };
  fx.wag = (el, o) => { o = o || {}; const a = o.deg || 10, sp = o.speed || 5; anim(el, { at: o.at || 0, dur: 1, fn: (p, t) => ({ rotate: Math.sin(t * sp) * a }) }); };

  // ---- reactions ----
  fx.shake = (el, at, o) => { o = o || {}; const a = o.amp || 10, d = o.dur || 0.5; anim(el, { at, dur: d, fn: p => ({ x: Math.sin(p * 38) * a * (1 - p), rotate: Math.sin(p * 31) * a * 0.25 * (1 - p) }) }); sfx('tick', at, 0.5); };
  fx.squash = (el, at, o) => { o = o || {}; const d = o.dur || 0.45; anim(el, { at, dur: d, fn: p => { const w = Math.sin(p * Math.PI * 3) * (1 - p) * (o.amt || 0.22); return { scaleX: 1 + w, scaleY: 1 - w }; } }); };
  fx.jump = (el, at, o) => { o = o || {}; const h = o.h || 90, d = o.dur || 0.6; anim(el, { at, dur: d, fn: p => ({ y: -4 * h * p * (1 - p) }) }); sfx('boing', at, 0.6); };
  fx.camShake = (cam, at, o) => { o = o || {}; const a = o.amp || 14, d = o.dur || 0.45; anim(cam, { at, dur: d, fn: p => ({ x: Math.sin(p * 53) * a * (1 - p), y: Math.cos(p * 47) * a * (1 - p) }) }); };

  // ---- camera ----
  // fx.camera(cam, {at, dur, scale:[1,1.08], x:[0,-40], y:[0,0], origin:'50% 50%', ease:'inOut'})
  fx.camera = (cam, o) => {
    const sc = o.scale || [1, 1.06], xs = o.x || [0, 0], ys = o.y || [0, 0];
    if (o.origin) cam.style.transformOrigin = o.origin;
    anim(cam, { at: o.at || 0, dur: o.dur || 6, from: { scale: sc[0], x: xs[0], y: ys[0] }, to: { scale: sc[1], x: xs[1], y: ys[1] }, ease: o.ease || 'inOut' });
  };

  // ---- particles ----
  fx.burst = (x, y, at, o) => {
    o = o || {}; const n = o.n || 14, cols = o.colors || ['#F2C14E', '#E07A5F', '#7E9142', '#F7F1E1'], R = rng(o.seed || 7), sp = o.spread || 300, d = o.dur || 0.9, sz = o.size || 12;
    for (let i = 0; i < n; i++) {
      const a = R() * Math.PI * 2, v = sp * (0.5 + R() * 0.7), c = cols[i % cols.length], r = sz * (0.6 + R() * 0.7);
      const el = C.svg(r * 2, r * 2, x - r, y - r, o.shape === 'dot' ? `<circle cx="${r}" cy="${r}" r="${r * 0.7}" fill="${c}" stroke="${OUT}" stroke-width="2.5"/>` : star(r, c));
      hideUntil(el, at);
      anim(el, { at, dur: d, fn: p => { const tt = p * d; return { x: Math.cos(a) * v * tt, y: Math.sin(a) * v * tt + 520 * tt * tt, rotate: p * 360 * (i % 2 ? 1 : -1), opacity: -Math.max(0, p - 0.6) * 2.5 }; } });
    }
    if (o.sound !== false) sfx('sparkle', at, 0.7);
  };
  fx.confetti = (at, o) => {
    o = o || {}; const n = o.n || 60, d = o.dur || 3.2, R = rng(o.seed || 11), cols = ['#F2C14E', '#E07A5F', '#7E9142', '#6FA3B5', '#F7F1E1'];
    for (let i = 0; i < n; i++) {
      const x0 = R() * 1920, w = 14 + R() * 10, c = cols[i % cols.length], ph = R() * 6, delay = R() * 0.5, sw = 40 + R() * 60;
      const el = C.svg(w, w * 0.6, x0, -40, `<rect width="${w}" height="${w * 0.6}" fill="${c}" stroke="${OUT}" stroke-width="2"/>`);
      hideUntil(el, at + delay);
      anim(el, { at: at + delay, dur: d, fn: p => ({ y: p * 1200, x: Math.sin(p * 9 + ph) * sw, rotate: p * 720 + ph * 50 }) });
    }
    sfx('sparkle', at, 0.8);
  };
  fx.sparkle = (x, y, at, o) => { o = o || {}; const r = o.r || 26; const el = C.svg(r * 2, r * 2, x - r, y - r, star(r, '#F7E08A')); hideUntil(el, at); anim(el, { at, dur: o.dur || 0.7, fn: p => ({ scale: Math.sin(p * Math.PI) * 1.2, rotate: p * 90 }) }); anim(el, { at: at + (o.dur || 0.7), dur: 0.01, from: { opacity: 0 }, to: { opacity: 0 } }); return el; };
  fx.sweat = (x, y, at, o) => { o = o || {}; const el = C.svg(22, 34, x, y, `<path d="M11 2 C20 16 22 22 11 32 C0 22 2 16 11 2Z" fill="#BFE3EE" stroke="${OUT}" stroke-width="2.5"/>`); hideUntil(el, at); anim(el, { at, dur: o.dur || 0.9, fn: p => ({ y: p * 60, opacity: -Math.max(0, p - 0.6) * 2.5 }) }); return el; };
  fx.impact = (x, y, at, o) => {
    o = o || {}; const n = o.n || 12, R = o.r || 140; let lines = '';
    for (let i = 0; i < n; i++) { const a = i / n * Math.PI * 2; lines += `<path d="M${R + Math.cos(a) * R * 0.45} ${R + Math.sin(a) * R * 0.45} L${R + Math.cos(a) * R} ${R + Math.sin(a) * R}" stroke="${OUT}" stroke-width="6" stroke-linecap="round"/>`; }
    const el = C.svg(R * 2, R * 2, x - R, y - R, lines); hideUntil(el, at);
    anim(el, { at, dur: 0.45, fn: p => ({ scale: 0.4 + p * 0.9, opacity: -Math.max(0, p - 0.45) * 1.8 }) }); sfx('impact', at);
    return el;
  };
  fx.flash = (at, o) => { o = o || {}; const el = document.createElement('div'); el.style.cssText = `position:absolute;inset:0;background:${o.color || '#fff'};opacity:0;pointer-events:none`; document.getElementById('stage').appendChild(el); anim(el, { at, dur: o.dur || 0.35, from: { opacity: o.amt || 0.8 }, to: { opacity: 0 }, ease: 'linear' }); return el; };
  fx.vignette = (amt) => { const el = document.createElement('div'); el.style.cssText = `position:absolute;inset:0;pointer-events:none;background:radial-gradient(ellipse at center, rgba(0,0,0,0) 55%, rgba(59,42,30,${amt || 0.28}) 100%)`; document.getElementById('stage').appendChild(el); return el; };

  // ---- drawn-on doodles (SVG draw-on) ----
  fx.arrow = (x1, y1, x2, y2, at, o) => {
    o = o || {}; const W = 1920, H = 1080, mx = (x1 + x2) / 2 + (o.bend === undefined ? 60 : o.bend), my = (y1 + y2) / 2 - 60;
    const ang = Math.atan2(y2 - my, x2 - mx), L = 28, c = o.color || OUT;
    const el = C.svg(W, H, 0, 0, `<path class="shaft" d="M${x1} ${y1} Q${mx} ${my} ${x2} ${y2}" fill="none" stroke="${c}" stroke-width="7" stroke-linecap="round"/>
      <path class="head" d="M${x2 + Math.cos(ang + 2.6) * L} ${y2 + Math.sin(ang + 2.6) * L} L${x2} ${y2} L${x2 + Math.cos(ang - 2.6) * L} ${y2 + Math.sin(ang - 2.6) * L}" fill="none" stroke="${c}" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>`);
    el.style.pointerEvents = 'none';
    const sh = el.querySelector('.shaft'), hd = el.querySelector('.head');
    anim(sh, { at, dur: o.dur || 0.5, from: { draw: 0 }, to: { draw: 1 }, ease: 'out' });
    anim(hd, { at: at + (o.dur || 0.5) * 0.85, dur: 0.2, from: { draw: 0 }, to: { draw: 1 }, ease: 'out' });
    sfx('tick', at, 0.6); return el;
  };
  fx.underline = (x, y, w, at, o) => {
    o = o || {}; let d = `M${x} ${y}`; const n = 8;
    for (let i = 1; i <= n; i++) d += ` L${x + w * i / n} ${y + (i % 2 ? 6 : -6)}`;
    const el = C.svg(1920, 1080, 0, 0, `<path class="u" d="${d}" fill="none" stroke="${o.color || '#C0584A'}" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>`);
    el.style.pointerEvents = 'none'; anim(el.querySelector('.u'), { at, dur: o.dur || 0.45, from: { draw: 0 }, to: { draw: 1 } }); return el;
  };
  fx.circle = (cx, cy, rx, ry, at, o) => {
    o = o || {}; const el = C.svg(1920, 1080, 0, 0, `<ellipse class="c" cx="${cx}" cy="${cy}" rx="${rx}" ry="${ry}" transform="rotate(-6 ${cx} ${cy})" fill="none" stroke="${o.color || '#C0584A'}" stroke-width="7" stroke-linecap="round"/>`);
    el.style.pointerEvents = 'none'; anim(el.querySelector('.c'), { at, dur: o.dur || 0.6, from: { draw: 0 }, to: { draw: 1 } }); sfx('tick', at, 0.6); return el;
  };

  // ---- text ----
  // Kinetic text: each word pops in. times = optional array of scene-local seconds per word (from transcript words).
  fx.words = (str, x, y, at, o) => {
    o = o || {}; const words = str.split(/\s+/), size = o.size || 80, w = o.w || 1200;
    const box = C.html(`<div style="position:absolute;left:${x}px;top:${y}px;width:${w}px;direction:rtl;text-align:center;font:800 ${size}px/1.25 var(--font);color:${o.color || '#3B2A1E'};text-shadow:4px 5px 0 rgba(59,42,30,.18)"></div>`);
    words.forEach((wd, i) => {
      const s = document.createElement('span'); s.textContent = wd + ' '; s.style.display = 'inline-block'; s.style.whiteSpace = 'pre'; box.appendChild(s);
      const t = (o.times && o.times[i] !== undefined) ? o.times[i] : at + i * (o.gap || 0.2);
      hideUntil(s, t); anim(s, { at: t, dur: 0.32, from: { scale: 0.5, y: 24 }, to: { scale: 1, y: 0 }, ease: 'back' });
    });
    return box;
  };
  fx.counter = (el, o) => { const at = o.at || 0, dur = o.dur || 1.5, a = o.from || 0, b = o.to; onSeek(t => { if (t < at) { el.textContent = (o.format ? o.format(a) : Math.round(a)); return; } const p = Math.min(1, (t - at) / dur), v = a + (b - a) * EASE.out(p); el.textContent = o.format ? o.format(v) : Math.round(v).toLocaleString('ar-EG'); }); };
  fx.typewriter = (el, text, o) => { const at = o.at || 0, dur = o.dur || 1.2; onSeek(t => { const p = Math.max(0, Math.min(1, (t - at) / dur)); el.textContent = text.slice(0, Math.round(text.length * p)); }); };

  window.fx = fx;
})();
