# Style Guide

Derived from frames of a reference video. The style below is fixed and applies to EVERY topic. The classroom host, the desert, the falcon and the lizard were just that video's content; use them only if they fit the new topic. Update this file if the user shows other frames.

## Overall look
Flat 2D vector cartoon. Calm, warm, slightly desaturated, like a children's educational picture book. Everything has a thin dark-brown outline. A faint paper grain sits over the whole frame. Wide 16:9 compositions with lots of empty space.

## Palette (CSS variables in the template)
| Role | Hex |
|---|---|
| Outline / text | `#3B2A1E` |
| Sand / ground | `#E3D2A6` |
| Pale wall stripes | `#E8DCB8` and `#DCCB9C` |
| Wood floor | `#C99A62` (planks, darker seams `#A97A45`) |
| Chalkboard | `#2F4B47` (frame `#7A4A2B`) |
| Sky | `#C5DCE0` (fades lighter at the horizon) |
| Cloud | `#F7F4EA` |
| Label box | `#F7F1E1` |
| Accent green (lizard, tie, grass) | `#7E9142` |
| Accent red (label pin dot) | `#C0584A` |

Keep to this range. One accent color per scene at most.

## Line and shape
- Outline 3 to 4 px at 1080p, round joins and caps, dark brown, never pure black.
- Shapes are simplified and slightly wobbly, not geometric perfect. Small details (feather bars on the falcon chest, dots on the lizard back) add charm but stay sparse.
- No gradients on characters. Soft flat shading only through one slightly darker tone.
- Ground details: grass tufts drawn as 3 to 4 short strokes, small hollow ovals as pebbles, one long wavy horizon line for dunes or hills.
- Clouds: white fill, dark outline, 3 to 4 round lobes, flat bottom.

## Drawing any subject in this style
Whatever the topic, draw it with the same rules:
- **Characters (people, animals, creatures):** simple rounded body, side or three-quarter view, one big eye or two dot eyes (round glasses for scholars), tiny mouth, thin limbs, expression through eyes, eyebrows, and small extras (sweat drop, open mouth). Same drawing in every scene.
- **Objects and machines:** reduce to 3 to 6 big shapes, one flat fill each, same outline. No tiny parts, no realistic shading.
- **Buildings and places:** flat blocks with a few details (windows, doors, roof line), set on the horizon line.
- **Nature and space:** hills, trees, sea, sky, planets as simple flat shapes with the same outline and a wavy horizon.
- **Maps, charts, diagrams:** paper-like background, thick outlined shapes, arrows drawn as hand-drawn lines, labels in label boxes.
- **Backgrounds:** pick one that suits the subject (sky + ground, room, sea, night sky, plain paper). Keep the same sand/sky/wood family of tones, slightly desaturated, one accent color per scene. Night or dark topics use a deep desaturated blue-brown, never pure black.
- **Optional recurring host:** a professor with a lab coat and big glasses can introduce or recap any topic at the chalkboard (`C.host()`), but only when it helps.

## Text on screen
- Dialogue and captions go in small rounded-rectangle label boxes: off-white fill, 3 px dark outline, soft offset shadow, a tiny red pin-dot on the top-right corner.
- Placed in empty space near whoever or whatever it refers to. Short (under 8 words); conversational dialect when the narration is playful, for example ("صقر ينقض من السما!", "خلاص راحت فيها؟").
- Font: rounded, friendly Arabic sans (Tajawal Bold or Cairo Bold). Size about 44 px, right-to-left, centered.
- Countdown number badge: large circle in the accent color with a thick outline and the number in the Arabic font, pops in at the start of each item.

## Motion and effects
- Pop-in: scale 0.6 to 1.0 with slight overshoot, 0.35 s, for labels and badges.
- Camera: slow push-in of 4 to 8 percent over the scene, occasionally a slow pan.
- Ambient: clouds drift horizontally, grass sways a few degrees, characters blink every 3 to 4 s.
- Reactions: shake (small rotation oscillation) on shock, sweat drop sliding down, quick squash on landing.
- Transitions between items: horizontal wipe or a page-slide, 0.4 s. Between chapters, return to the chalkboard host scene.
- Match energy to the narration: slow when explaining, fast cuts when excited.

## Typical scene types (adapt to the topic)
1. **Opening / recap**: host at the chalkboard or a title scene with the topic drawn large.
2. **Chapter or item intro**: number badge or title label pops in, the subject enters.
3. **Action scene**: wide composition, subject(s) doing something clear, a label or two.
4. **Explainer close-up**: zoom into the part or mechanism, arrow plus short label.
5. **Diagram / map scene**: paper background, shapes drawn in sequence as the narrator mentions them.

## Arabic text rule
Type Arabic in normal logical order and put punctuation (! ؟ . ،) at the END of the sentence in the source string. Never type it reversed to "look right"; the browser places it on the left automatically.
