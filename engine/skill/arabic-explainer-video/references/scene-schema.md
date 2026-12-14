# scenes.json schema

```json
{
  "audio": "narration.mp3",
  "fps": 30,
  "width": 1920,
  "height": 1080,
  "scenes": [
    {
      "id": "s01",
      "start": 0.0,
      "end": 6.4,
      "text": "Narration spoken in this scene",
      "file": "scenes/s01.html",
      "plan": "Host at chalkboard, surprised, label pops at 2.1s, slow push-in",
      "transition": { "type": "wavy", "dur": 0.7, "dir": "left" }
    }
  ]
}
```

## Rules
- Scenes are contiguous: `scenes[i].end == scenes[i+1].start`. First `start` is 0. Last `end` is the audio duration (get it with `ffprobe`).
- Times are seconds in the audio. Inside a scene HTML, animation times are local: `local = global - scene.start`.
- `file` is relative to the folder holding scenes.json.
- `transition` (optional) is the change from this scene to the next. See `transitions.md`. Default `fade` 0.5 s.
- `plan` is free text for you and the user to review. The renderer ignores it.

## Scene HTML contract
Each scene file must:
1. Include `runtime.js`, `components.js` and `fx.js` (the template does this).
2. Define all motion with `anim(...)` before `start()` is called.
3. Call `start(duration)` where duration equals `end - start`. This sets `window.__ready = true` and `seek(0)`.

The renderer calls `seek(t)` for every frame and screenshots the page. Anything not driven by `seek` (CSS animations, timers, video elements) will not render correctly.
