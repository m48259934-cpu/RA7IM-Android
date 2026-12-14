# Motion, effects and sound: API cheat sheet

All times are scene-local seconds. All helpers live in `fx.*` (fx.js), `C.*` (components.js), plus `anim`, `hideUntil`, `onSeek`, `sfx`, `rng`, `mouthLevel` (runtime.js).

## Low level
- `anim(el, {at, dur, from:{}, to:{}, ease})` props: `x y scale scaleX scaleY rotate opacity draw`. Eases: `out in inOut back elastic bounce linear`.
- `anim(el, {at, dur, fn:(p,t)=>({...})})` custom motion. Return additive x/y/rotate/opacity/draw, multiplicative scale/scaleX/scaleY.
- `hideUntil(el, at)` keeps an element invisible until `at`. `onSeek(t=>...)` runs every frame (counters, typewriters).
- `sfx(name, at, vol)` schedules a sound. Names: `pop tick ding thud impact boing sparkle whoosh swoosh`.

## Components (C.*)
Backgrounds: `desertBg() classroomBg() sceneBg({skyTop,skyBottom,ground,horizon}) paperBg(color)`.
Props: `cloud(x,y,scale) grass(x,y,scale) pebble(x,y) label(text,x,y,{w}) badge(num,x,y) titleCard(text,sub)`.
Characters: `host(x,y,scale,'point'|'down')`, `person(x,y,scale,{shirt,skin,hair,pants})`, `falcon(x,y,scale)`, `lizard(x,y,scale,color)`. Parts to animate: `.eye .pupil .pupils .mouth .head .tail .wing .arm-l .arm-r .arm`.
Each returns the element; get a part with `el.querySelector('.mouth')`.

## Effects (fx.*)
- Entrances: `pop(el,at)` `slideIn(el,at,{dx,dy})` `dropIn(el,at,{h})` `fadeOut(el,at)` `exitTo(el,at,{dx,dy})`
- Idle: `float` `sway` `drift` `breathe` `blink(partEl)` `wag(partEl)` `talk(mouthEl,{at,until})` (follows real audio loudness)
- Reactions: `shake(el,at)` `squash(el,at)` `jump(el,at)` `camShake(cam,at)` `sweat(x,y,at)`
- Camera: `camera(cam,{at,dur,scale:[1,1.08],x:[0,-40],y:[0,0],origin:'50% 50%'})`
- Particles: `burst(x,y,at,{n,colors,shape})` `confetti(at)` `sparkle(x,y,at)` `impact(x,y,at)` `flash(at)` `vignette(amt)`
- Doodles drawn on: `arrow(x1,y1,x2,y2,at)` `underline(x,y,w,at)` `circle(cx,cy,rx,ry,at)`
- Text: `words(str,x,y,at,{times,size,w})` kinetic word-by-word (pass `times` from transcript word timestamps), `counter(el,{at,dur,from,to})`, `typewriter(el,text,{at,dur})`

## Sync pattern
For a word spoken at global time G in a scene starting at S: use `at = G - S`. Pull G from `transcript.words`. Put the effect 0.05 to 0.1 s before the word for punch.

## Layout
Stage is 1920x1080. Keep labels inside x 60..1860, y 40..1040. Characters on the ground band (y 600..1000). Keep faces and key action out of the bottom 120 px.
