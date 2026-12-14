# Transitions

Set per scene in `scenes.json` as `"transition": {"type": "...", "dur": 0.7, "dir": "left"}`. It describes the change from this scene to the NEXT one. Omitted = soft `fade`, 0.5 s. `"type": "cut"` = hard cut. The transition is centered on the scene boundary, so narration timing is preserved.

| type | look | `dir` | use it for |
|---|---|---|---|
| `fade` | crossfade | n/a | calm continuation, same place, time passing |
| `slide` | new scene slides in, old drifts and dims | left/right/up/down | next point in the same topic |
| `push` | old scene pushed out by the new | left/right/up/down | next list item, next chapter |
| `wipe` | straight wipe with a brown edge line | left/right/up/down | step in a process |
| `wavy` | hand-drawn wavy edge sweeping across (signature look) | left/right | the default "cartoon" move between items |
| `iris` | wobbly circle opens from the center | n/a | reveal, surprise, new character, start of a story |
| `zoom` | fly into the old scene, new one settles in | n/a | zoom into a detail, "meanwhile", big idea |
| `blinds` | strips open | left/right (vertical), up/down (horizontal) | list, data, schedule |
| `flip` | 3D card flip | n/a | before/after, myth vs fact, twist |
| `whip` | fast pan with motion blur | left/right/up/down | high energy, jokes, fast sequences |
| `spin` | rotate and scale | n/a | chaos, dizzy, explosion aftermath |

## Choosing well
- Duration: 0.4 to 0.6 s for energetic, 0.8 to 1.0 s for calm or big moments. Never above 1.2 s.
- Never use the same type twice in a row. Over a video, mix at least 4 types.
- Match the story: `iris` or `zoom` into a reveal; `whip` for a punchline; `flip` for a twist; `wavy` or `push` between countdown items; `fade` when mood is soft; `cut` only for hard comedic timing.
- Direction consistency: moving forward in a list always uses the same `dir` (e.g. left), so the viewer feels progress.
- First scene: no transition in. Last scene: end with `fade` out is not needed; the final scene simply ends.
- Transitions add a whoosh sound automatically (not for `fade`).
