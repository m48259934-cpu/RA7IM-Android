// Reusable pieces in the reference style. All return DOM elements already added to #stage
// (or SVG markup strings for the *Svg helpers). Positions are in 1920x1080 stage pixels.
(function () {
  const OUT = '#3B2A1E';
  const stage = () => document.getElementById('stage');
  const NS = 'http://www.w3.org/2000/svg';

  function html(markup) {
    const d = document.createElement('div');
    d.innerHTML = markup.trim();
    const el = d.firstChild;
    (document.getElementById('camera') || stage()).appendChild(el);
    return el;
  }
  function svg(w, h, x, y, inner, extraStyle) {
    return html(`<svg xmlns="${NS}" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="position:absolute;left:${x}px;top:${y}px;overflow:visible;${extraStyle || ''}">${inner}</svg>`);
  }
  const stroke = `stroke="${OUT}" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"`;

  const C = {};
  C.html = html;
  C.svg = svg;

  // Caption / dialogue label box with the red pin dot. Arabic, right-to-left.
  C.label = function (text, x, y, opts) {
    const w = (opts && opts.w) || 560;
    return html(`<div class="label" style="left:${x}px;top:${y}px;width:${w}px">${text}<i></i></div>`);
  };

  // Big countdown number badge.
  C.badge = function (number, x, y) {
    return html(`<div class="badge" style="left:${x}px;top:${y}px">${number}</div>`);
  };

  C.cloud = function (x, y, scale) {
    const s = scale || 1;
    return svg(300, 150, x, y, `<g transform="scale(${s})"><path d="M40 120 C5 120 5 70 45 70 C45 30 100 20 120 55 C140 20 205 25 205 70 C250 65 265 120 220 120 Z" fill="#F7F4EA" ${stroke}/></g>`);
  };

  C.grass = function (x, y, scale) {
    const s = scale || 1;
    return svg(60, 50, x, y, `<g transform="scale(${s})" fill="none" stroke="#7E8450" stroke-width="3.5" stroke-linecap="round"><path d="M10 48 C8 30 6 20 2 8"/><path d="M22 48 C22 30 24 18 28 4"/><path d="M34 48 C38 34 44 26 52 18"/></g>`);
  };

  C.pebble = function (x, y) {
    return svg(30, 20, x, y, `<ellipse cx="15" cy="10" rx="11" ry="6" fill="none" ${stroke} stroke-width="3"/>`);
  };

  // Generic background for any topic: sky gradient + ground + one wavy horizon line.
  // opts: {skyTop, skyBottom, ground, horizon (y px, default 660)}. Use C.paperBg for diagrams.
  C.sceneBg = function (opts) {
    const o = Object.assign({ skyTop: '#BFD8DE', skyBottom: '#E4E8D2', ground: '#E3D2A6', horizon: 660 }, opts || {});
    const h = o.horizon;
    return svg(1920, 1080, 0, 0, `
      <defs><linearGradient id="sg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${o.skyTop}"/><stop offset="1" stop-color="${o.skyBottom}"/></linearGradient></defs>
      <rect width="1920" height="1080" fill="url(#sg)"/>
      <rect y="${h}" width="1920" height="${1080 - h}" fill="${o.ground}"/>
      <path d="M0 ${h + 30} C300 ${h - 30} 600 ${h + 50} 960 ${h + 10} C1300 ${h - 30} 1600 ${h + 30} 1920 ${h}" fill="none" ${stroke} stroke-width="3"/>`);
  };

  // Plain paper background for maps, charts, diagrams, title cards.
  C.paperBg = function (color) {
    return svg(1920, 1080, 0, 0, `<rect width="1920" height="1080" fill="${color || '#EFE4C4'}"/>`);
  };

  // Full-frame desert: pale sky, two dune lines, sand ground. Returns the background group.
  C.desertBg = function () {
    return svg(1920, 1080, 0, 0, `
      <defs><linearGradient id="skyg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#BFD8DE"/><stop offset="1" stop-color="#E4E8D2"/></linearGradient></defs>
      <rect width="1920" height="1080" fill="url(#skyg)"/>
      <rect y="640" width="1920" height="440" fill="#E3D2A6"/>
      <path d="M0 700 C300 640 600 720 960 680 C1300 640 1600 700 1920 670" fill="none" ${stroke} stroke-width="3"/>
      <path d="M0 760 C400 730 800 790 1200 750 C1500 720 1750 760 1920 745" fill="none" ${stroke} stroke-width="3"/>`);
  };

  // Full-frame classroom: striped wall, chalkboard, wood floor. Chalkboard area: x 530-1760, y 230-790.
  C.classroomBg = function () {
    let stripes = '';
    for (let i = 0; i < 40; i++) stripes += `<rect x="${i * 50}" y="0" width="25" height="820" fill="#DCCB9C"/>`;
    let planks = '';
    for (let i = -6; i < 16; i++) planks += `<path d="M${i * 160 + 400} 820 L${i * 260 + 100} 1080" stroke="#A97A45" stroke-width="3" fill="none"/>`;
    return svg(1920, 1080, 0, 0, `
      <rect width="1920" height="820" fill="#E8DCB8"/>${stripes}
      <rect y="800" width="1920" height="26" fill="#B98350" ${stroke} stroke-width="3"/>
      <rect y="826" width="1920" height="254" fill="#C99A62"/>${planks}
      <rect x="520" y="220" width="1250" height="580" rx="14" fill="#7A4A2B" ${stroke}/>
      <rect x="548" y="248" width="1194" height="524" rx="8" fill="#2F4B47" ${stroke} stroke-width="3"/>
      <g fill="#F2F4EE" opacity="0.10"><ellipse cx="800" cy="400" rx="90" ry="26"/><ellipse cx="1300" cy="360" rx="80" ry="22"/><ellipse cx="1200" cy="520" rx="95" ry="26"/><ellipse cx="900" cy="560" rx="85" ry="24"/></g>`);
  };

  // Professor host. Parts have classes: .head .arm .mouth .pupils for animating.
  // pose: 'point' (arm toward the board), 'down'.
  C.host = function (x, y, scale, pose) {
    const s = scale || 1;
    const arm = pose === 'down'
      ? `<path class="arm" d="M175 215 C190 260 190 300 180 330" fill="none" ${stroke} stroke-width="14"/>`
      : `<path class="arm" d="M175 215 C230 205 280 200 330 190" fill="none" ${stroke} stroke-width="14"/><circle cx="338" cy="188" r="14" fill="#F7F4EA" ${stroke}/>`;
    return svg(400, 640, x, y, `<g transform="scale(${s})">
      <rect x="95" y="520" width="34" height="50" rx="8" fill="#6B4A2E" ${stroke}/><rect x="145" y="520" width="34" height="50" rx="8" fill="#6B4A2E" ${stroke}/>
      <path d="M105 440 L108 525 M160 440 L162 525" fill="none" ${stroke} stroke-width="12"/>
      <path d="M70 205 L75 460 L205 460 L210 205 C190 185 90 185 70 205 Z" fill="#F7F4EA" ${stroke}/>
      <path d="M118 200 L138 260 L158 200 Z" fill="#7E9142" ${stroke} stroke-width="3"/>
      ${arm}
      <path d="M85 215 C65 260 70 300 80 330" fill="none" ${stroke} stroke-width="14"/>
      <g class="head"><circle cx="140" cy="110" r="78" fill="#F7F4EA" ${stroke}/>
        <circle cx="110" cy="100" r="26" fill="none" ${stroke} stroke-width="5"/><circle cx="170" cy="100" r="26" fill="none" ${stroke} stroke-width="5"/>
        <path d="M136 100 L144 100" ${stroke} stroke-width="5"/>
        <g class="pupils"><circle cx="112" cy="102" r="7" fill="${OUT}"/><circle cx="172" cy="102" r="7" fill="${OUT}"/></g>
        <ellipse class="mouth" cx="140" cy="152" rx="11" ry="15" fill="#7A3B2E" ${stroke} stroke-width="3"/></g>
    </g>`);
  };


  // Lizard (side view, facing right). Parts: .tail .eye .pupil. Origin box 520x190.
  C.lizard = function (x, y, scale, color) {
    const g = color || '#7E9142', dk = '#5E7030', s = scale || 1;
    const leg = (d) => `<path d="${d}" fill="none" stroke="${OUT}" stroke-width="22" stroke-linecap="round" stroke-linejoin="round"/><path d="${d}" fill="none" stroke="${g}" stroke-width="13" stroke-linecap="round" stroke-linejoin="round"/>`;
    return svg(520, 190, x, y, `<g transform="scale(${s})">
      <g class="tail"><path d="M215 108 C160 128 100 104 24 140 C96 150 160 158 215 134 Z" fill="${g}" ${stroke}/></g>
      ${leg('M235 140 L222 176 L248 178')}${leg('M270 142 L262 178 L288 180')}
      <ellipse cx="305" cy="112" rx="110" ry="40" fill="${g}" ${stroke}/>
      <g fill="${dk}"><circle cx="255" cy="96" r="7"/><circle cx="290" cy="90" r="8"/><circle cx="325" cy="92" r="7"/><circle cx="355" cy="100" r="6"/></g>
      ${leg('M335 144 L330 180 L356 181')}${leg('M375 138 L380 176 L404 172')}
      <ellipse cx="415" cy="103" rx="60" ry="40" fill="${g}" ${stroke}/>
      <path d="M458 120 C472 124 482 118 488 110" fill="none" ${stroke} stroke-width="3.5"/>
      <g class="eye"><circle cx="430" cy="88" r="19" fill="#F7F4EA" ${stroke} stroke-width="3.5"/><circle class="pupil" cx="436" cy="89" r="7.5" fill="${OUT}"/></g>
    </g>`);
  };

  // Falcon (standing, facing left). Parts: .eye .pupil .wing .tail. Origin box 260x400.
  C.falcon = function (x, y, scale) {
    const s = scale || 1; let bars = '';
    for (let i = 0; i < 7; i++) bars += `<path d="M${78 + (i % 2) * 6} ${158 + i * 17} L${120 - (i % 2) * 4} ${158 + i * 17}" stroke="#8A6A4A" stroke-width="3" stroke-linecap="round"/>`;
    return svg(260, 400, x, y, `<g transform="scale(${s})">
      <path d="M95 322 L92 376 M122 322 L126 376" fill="none" stroke="#E0B33C" stroke-width="9" stroke-linecap="round"/>
      <path d="M80 378 L108 378 M114 378 L142 378" fill="none" stroke="#E0B33C" stroke-width="9" stroke-linecap="round"/>
      <g class="tail"><path d="M118 300 L172 388 L122 392 L96 312 Z" fill="#7A5334" ${stroke}/></g>
      <path d="M118 96 C172 96 200 150 194 240 C188 312 140 332 108 322 C66 304 58 205 78 143 C88 108 100 96 118 96 Z" fill="#8B5E3C" ${stroke}/>
      <ellipse cx="96" cy="222" rx="38" ry="92" fill="#F3E6C8" ${stroke} stroke-width="3.5"/>${bars}
      <g class="wing"><path d="M140 140 C190 150 204 240 176 318 C150 300 134 230 140 140 Z" fill="#6A4529" ${stroke}/></g>
      <circle cx="100" cy="76" r="44" fill="#8B5E3C" ${stroke}/>
      <path d="M62 70 C40 74 24 84 18 94 C36 98 52 96 66 92 Z" fill="#E8B93C" ${stroke}/>
      <g class="eye"><circle cx="84" cy="66" r="13" fill="#F7F4EA" ${stroke} stroke-width="3.5"/><circle class="pupil" cx="80" cy="67" r="5.5" fill="${OUT}"/></g>
      <path d="M70 52 C80 46 92 46 100 52" fill="none" ${stroke} stroke-width="4"/>
    </g>`);
  };

  // Generic person. opts: {shirt, skin, hair, pants}. Parts: .head .arm-l .arm-r .mouth. Origin box 240x520.
  C.person = function (x, y, scale, opts) {
    const o = Object.assign({ shirt: '#6FA3B5', skin: '#F0CBA0', hair: '#4A3426', pants: '#5B5F78' }, opts || {}), s = scale || 1;
    return svg(240, 520, x, y, `<g transform="scale(${s})">
      <path d="M92 330 L90 500 M150 330 L152 500" fill="none" stroke="${o.pants}" stroke-width="30" stroke-linecap="round"/>
      <path d="M92 330 L90 500 M150 330 L152 500" fill="none" ${stroke} stroke-width="3" opacity="0"/>
      <rect x="72" y="494" width="40" height="18" rx="8" fill="#5A3E2B" ${stroke}/><rect x="132" y="494" width="40" height="18" rx="8" fill="#5A3E2B" ${stroke}/>
      <path class="arm-l" d="M72 190 C48 240 52 290 62 320" fill="none" stroke="${o.skin}" stroke-width="18" stroke-linecap="round"/>
      <path class="arm-r" d="M168 190 C192 240 188 290 178 320" fill="none" stroke="${o.skin}" stroke-width="18" stroke-linecap="round"/>
      <path d="M66 190 C66 170 174 170 174 190 L180 346 L60 346 Z" fill="${o.shirt}" ${stroke}/>
      <g class="head"><circle cx="120" cy="110" r="62" fill="${o.skin}" ${stroke}/>
        <path d="M60 100 C58 48 100 36 126 40 C168 42 184 76 180 104 C168 80 150 70 120 70 C92 70 72 80 60 100 Z" fill="${o.hair}" ${stroke}/>
        <g class="pupils"><circle cx="98" cy="112" r="7" fill="${OUT}"/><circle cx="142" cy="112" r="7" fill="${OUT}"/></g>
        <ellipse class="mouth" cx="120" cy="143" rx="12" ry="12" fill="#7A3B2E" ${stroke} stroke-width="3"/></g>
    </g>`);
  };

  // Big title card for chapters / items. sub is optional smaller line.
  C.titleCard = function (text, sub) {
    return html(`<div class="label" style="left:360px;top:360px;width:1200px;font-size:96px;line-height:1.3;padding:34px 40px">${text}${sub ? `<div style="font-size:48px;font-weight:600;opacity:.75;margin-top:8px">${sub}</div>` : ''}<i></i></div>`);
  };

  window.C = C;
})();
