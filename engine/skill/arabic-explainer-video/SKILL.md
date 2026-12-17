---
name: arabic-explainer-video
description: Turn a voice-over audio file into a complete, polished animated 2D video on ANY topic (science, history, nature, tech, stories, facts, tutorials), always drawn in one fixed hand-drawn flat cartoon style (warm muted palette, thin brown outlines, paper grain, caption labels) with cinematic transitions, lip-synced characters, particle effects, sound effects and optional ducked music, synced to the narration. Use whenever the user wants a cartoon video made from narration, whether or not they already have audio. If there is no audio yet, this skill first suggests 10 topics (or picks one), asks duration and language, writes the narration script, then asks for the voice recording. Also use when the user sends voice audio, or mentions "ابغى فيديو", "اقترح مواضيع", "حوّل الصوت لفيديو", animated explainer, cartoon facts video, or this drawing style, even if they don't say "skill".
compatibility: Needs ffmpeg, Python 3 with numpy, faster-whisper and playwright (chromium). Works in Claude Code or Cowork on the user's machine, or in a chat sandbox that has these tools.
---

# Arabic Explainer Video

Input: narration audio (usually Arabic). Output: a finished MP4 where every scene is animated in the fixed drawing style of `references/style-guide.md`, with transitions, lip-sync, effects, and sound, all synced to the narration. The style never changes; the topic always does.

The audio is the master. Never edit, speed up, or trim it. Video length equals audio length.

## Start here: is there audio yet?
- **No audio yet** (user just wants a video, or asks for topic ideas): follow `references/intake.md`. In order: topic (10 suggestions, their own, or you choose) -> duration -> language -> narration script -> ask them to send the voice recording. Stop and wait for the audio.
- **Audio already sent**: skip intake and go to the Workflow. Ask nothing the audio already answers.

## Workflow

### 0. Environment and quality level
Check `ffmpeg -version` and `python3 -c "import numpy, faster_whisper, playwright"`. If something is missing, install it (`pip install numpy faster-whisper playwright && playwright install chromium`) and say what you installed. No network and tools missing: stop and say so.

Choose the render quality with the user's limits in mind:
- `--quality high`: best (30 fps, large files). `standard` (default): 1080p, 30 fps.
- `--quality lite`: 720p, 24 fps, small files. Use it on free plans or when files must stay under about 30 MB.
- Long videos on limited plans: render in parts with `--scenes s01:s10`, `--scenes s11:s20`, ... and tell the user to join them.

Make a folder `work/` next to the audio.

### 1. Transcribe
```
python scripts/transcribe.py voice.mp3 --out work/transcript.json --lang ar
```
Produces `segments`, `words` (with timestamps) and `work/envelope.json` (narration loudness, used for lip-sync). Read the transcript fully and fix mishearings in the text, keeping timings.

### 2. Plan scenes, transitions and effects
Decide the structure from what the narration is: ranked list -> number badges per item; story -> plot beats; explanation -> intro, steps, recap. Do not force a countdown or host onto content that is not a list.

Split into scenes of 3 to 8 seconds, cutting only at sentence boundaries. Write `work/scenes.json` (`references/scene-schema.md`). For every scene decide and record in `plan`: what is on screen, labels, the effect moments, and the transition to the next scene chosen with `references/transitions.md`.

Show the user a short scene list and continue unless they object.

### 3. Build scenes
Once: copy `assets/runtime.js`, `assets/components.js`, `assets/fx.js` into `work/scenes/`. For each scene copy `assets/scene_template.html` to `work/scenes/<id>.html` and replace the example between the SCENE CONTENT markers. The API of every helper is in `references/motion-and-sfx.md`; read it before the first scene.

- Subjects: use ready characters (`C.falcon`, `C.lizard`, `C.person`, `C.host`) when they fit. For anything else draw inline SVG following "Drawing any subject in this style" in the style guide and save recurring drawings to `work/assets/<name>.svg` so they look identical every time.
- All motion goes through `anim()` / `fx.*`. Never use CSS `animation`, `setTimeout` or video elements; frames are rendered by seeking to a time.
- Sync to speech: labels, badges, effects and sounds start at the moment the related words are spoken (word timestamps minus the scene start).

### 4. Quality bar (every scene must pass)
1. Entrance animation for each element (`fx.pop`, `fx.slideIn`, `fx.dropIn`). Nothing just appears.
2. Idle life on every character and ambient layer (`fx.blink`, `fx.float`, `fx.sway`, `fx.drift` for clouds, `fx.wag`).
3. Speaking characters use `fx.talk` so the mouth follows the real audio.
4. A camera move (`fx.camera`) in every scene, different direction or origin from the previous scene.
5. At least one accent effect per scene at the key moment (`fx.burst`, `fx.impact`, `fx.sweat`, `fx.shake`, `fx.arrow`, `fx.circle`, `fx.underline`, `fx.confetti`, `fx.flash`), and a matching `sfx`.
6. Nothing static for more than about 2 seconds.
7. Transitions vary: never the same type twice in a row, and each is chosen for the story moment (see `references/transitions.md`).
8. Text: short, large, readable, Arabic right-to-left with punctuation at the end of the string.
9. Consistent look: same palette, outline weight and fonts in every scene.

### 5. Preview, then fix
```
python scripts/render.py work/scenes.json --audio voice.mp3 --preview
```
Writes `work/preview/<id>.png` per scene and `t_<a>_<b>_<type>.png` showing each transition at its midpoint. View them all. Check against the quality bar and style guide, fix, re-preview. Do not run the full render before this passes.

### 6. Render
```
python scripts/render.py work/scenes.json --audio voice.mp3 --out video.mp4 [--quality lite] [--music bg.mp3 --music-vol 0.12]
```
Frames are captured by seeking, transitions are composed in the master page, sound effects are synthesized and mixed under the narration, and music (if given) ducks automatically when the narrator speaks. Rendering is slow; tell the user and print progress. Use only music the user supplied or royalty-free tracks they confirm; never include copyrighted music.

### 7. Deliver
Give the MP4 path, duration, scene count, quality level. Mention anything simplified and offer to refine named scenes. Remind the user that characters are hand-built SVG, not a professional animator's work, and that they can ask for any scene to be redone.

## Rules
- On-screen facts must match the narration. Do not add facts the narrator did not say.
- No copyrighted characters, logos, or music. No real people.
- Arabic labels: write the string in normal logical order with punctuation at the end (`خلاص راحت فيها؟`), never reversed.
- Match the narrator's tone. Light humor and casual dialogue labels when the narration is playful; neutral and clear for serious topics.
- Keep the drawing style identical across topics. To change the look, edit `references/style-guide.md` and the CSS variables in the template, not the engine.
