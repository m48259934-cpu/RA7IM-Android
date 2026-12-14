#!/usr/bin/env python3
"""Render scenes.json to a finished MP4: scenes, transitions, lip-sync, sound effects, optional music.

  python render.py work/scenes.json --audio narration.mp3 --preview            # PNG per scene + per transition
  python render.py work/scenes.json --audio narration.mp3 --out video.mp4      # full render
  python render.py ... --quality lite                                          # 720p/24fps, small files
  python render.py ... --scenes s01:s08 --out part1.mp4                        # render only a range
  python render.py ... --music bg.mp3 --music-vol 0.12                         # music ducks under narration
"""
import argparse
import bisect
import json
import shutil
import subprocess
import sys
import wave
from pathlib import Path

QUALITY = {
    "lite": dict(scale=2 / 3, fps=24, crf=27),
    "standard": dict(scale=1.0, fps=30, crf=20),
    "high": dict(scale=1.0, fps=30, crf=16),
}
TRANS_SFX = {"fade": None, "slide": "whoosh", "push": "whoosh", "wipe": "whoosh", "wavy": "whoosh",
             "iris": "swoosh", "zoom": "swoosh", "blinds": "whoosh", "flip": "swoosh", "whip": "whoosh", "spin": "swoosh"}
SYNTH = {
    "pop": "aevalsrc='0.8*sin(2*PI*(420+700*exp(-t*35))*t)*exp(-t*20)':d=0.18:s=44100",
    "tick": "aevalsrc='0.5*sin(2*PI*1800*t)*exp(-t*90)':d=0.06:s=44100",
    "ding": "aevalsrc='0.5*(sin(2*PI*1320*t)+0.5*sin(2*PI*1980*t))*exp(-t*6)':d=0.9:s=44100",
    "thud": "aevalsrc='0.9*sin(2*PI*(70+80*exp(-t*18))*t)*exp(-t*9)':d=0.5:s=44100",
    "impact": "aevalsrc='0.9*sin(2*PI*(60+90*exp(-t*25))*t)*exp(-t*8)+0.3*(random(0)*2-1)*exp(-t*40)':d=0.5:s=44100",
    "boing": "aevalsrc='0.6*sin(2*PI*(260+160*sin(2*PI*9*t))*t)*exp(-t*5)':d=0.5:s=44100",
    "sparkle": "aevalsrc='0.35*(sin(2*PI*2400*t)+sin(2*PI*3200*t))*exp(-t*14)':d=0.4:s=44100",
    "whoosh": "anoisesrc=d=0.6:c=pink:r=44100:a=0.5,highpass=f=300,lowpass=f=4500,afade=t=in:d=0.25,afade=t=out:st=0.25:d=0.35",
    "swoosh": "anoisesrc=d=0.45:c=pink:r=44100:a=0.4,highpass=f=500,lowpass=f=6000,afade=t=in:d=0.18,afade=t=out:st=0.18:d=0.27",
}
SR = 44100


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def synth_sfx(folder):
    import numpy as np
    out = {}
    for name, expr in SYNTH.items():
        f = folder / f"sfx_{name}.wav"
        if not f.exists():
            run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", expr, "-ac", "1", "-ar", str(SR), str(f)])
        with wave.open(str(f)) as w:
            out[name] = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype("float32") / 32768.0
    return out


def mix_sfx(events, t0, total, folder):
    import numpy as np
    lib = synth_sfx(folder)
    buf = np.zeros(int(total * SR) + SR, dtype="float32")
    for name, g, vol in events:
        if name not in lib:
            continue
        i = int((g - t0) * SR)
        if i < 0 or i >= len(buf):
            continue
        s = lib[name] * 0.55 * vol
        n = min(len(s), len(buf) - i)
        buf[i:i + n] += s[:n]
    buf = np.clip(buf, -1, 1)
    path = folder / "sfx_mix.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((buf * 32767).astype("int16").tobytes())
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scenes")
    ap.add_argument("--audio", required=True)
    ap.add_argument("--out", default="video.mp4")
    ap.add_argument("--quality", choices=QUALITY, default="standard")
    ap.add_argument("--scenes", dest="range", default=None, help="range like s01:s08")
    ap.add_argument("--music", default=None)
    ap.add_argument("--music-vol", type=float, default=0.12)
    ap.add_argument("--no-sfx", action="store_true")
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit("playwright is not installed. Run: pip install playwright && playwright install chromium")

    spec = json.loads(Path(args.scenes).read_text(encoding="utf-8"))
    base = Path(args.scenes).resolve().parent
    q = QUALITY[args.quality]
    fps = q["fps"] if args.quality != "standard" else spec.get("fps", q["fps"])
    W, H = spec.get("width", 1920), spec.get("height", 1080)
    scenes = spec["scenes"]
    for a, b in zip(scenes, scenes[1:]):
        if abs(a["end"] - b["start"]) > 0.01:
            sys.exit(f"Scenes not contiguous: {a['id']} ends {a['end']} but {b['id']} starts {b['start']}")

    ids = [s["id"] for s in scenes]
    i0, i1 = 0, len(scenes) - 1
    if args.range:
        a, b = args.range.split(":")
        i0, i1 = ids.index(a), ids.index(b)
    t0, t1 = scenes[i0]["start"], scenes[i1]["end"]

    env = None
    ef = base / "envelope.json"
    if ef.exists():
        env = json.loads(ef.read_text())

    work = base / "_render"
    work.mkdir(exist_ok=True)
    shutil.copy(Path(__file__).resolve().parent.parent / "assets" / "master.html", work / "master.html")

    def trans_of(i):
        t = dict(scenes[i].get("transition") or {})
        t.setdefault("type", "fade")
        t.setdefault("dur", 0.5)
        t.setdefault("dir", "left")
        return t

    starts = [s["start"] for s in scenes]

    def state(t):
        i = max(0, min(len(scenes) - 1, bisect.bisect_right(starts, t) - 1))
        if i < i1:
            tr = trans_of(i)
            if tr["type"] != "cut" and t >= scenes[i]["end"] - tr["dur"] / 2:
                return i, i + 1, (t - (scenes[i]["end"] - tr["dur"] / 2)) / tr["dur"]
        if i > i0:
            tr = trans_of(i - 1)
            if tr["type"] != "cut" and t < scenes[i]["start"] + tr["dur"] / 2:
                return i - 1, i, (t - (scenes[i]["start"] - tr["dur"] / 2)) / tr["dur"]
        return i, None, 0.0

    sfx_events = []
    loaded = {"fa": None, "fb": None}

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path="/data/data/com.termux/files/usr/lib/chromium/chrome",
            headless=True,
            args=["--no-sandbox", "--disable-gpu"],
        )
        page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=q["scale"])
        page.goto((work / "master.html").resolve().as_uri())

        def frame_of(slot):
            return page.frame(name=slot)

        def ensure(idx, pin=()):
            for slot, v in loaded.items():
                if v == idx:
                    return slot
            slot = next(s for s in ("fa", "fb") if loaded[s] not in pin)
            sc = scenes[idx]
            url = (base / sc["file"]).resolve().as_uri()
            page.evaluate("([s,u]) => loadSlot(s,u)", [slot, url])
            fr = frame_of(slot)
            fr.wait_for_function("window.__ready === true", timeout=20000)
            fr.evaluate("([s,e,f]) => { window.__sceneStart = s; if (e) { window.ENVELOPE = e; window.ENVELOPE_FPS = f; } }",
                        [sc["start"], env["values"] if env else None, env["fps"] if env else 30])
            loaded[slot] = idx
            if not args.no_sfx:
                for name, at, vol in fr.evaluate("window.__sfx || []"):
                    sfx_events.append((name, sc["start"] + at, vol))
            return slot

        def render_at(t, force=None):
            cur, nxt, pr = force if force else state(t)
            s_cur = ensure(cur, pin=(nxt,) if nxt is not None else ())
            frame_of(s_cur).evaluate("t => seek(t)", t - scenes[cur]["start"])
            if nxt is None:
                page.evaluate("c => setIdle(c)", s_cur)
            else:
                s_nxt = ensure(nxt, pin=(cur,))
                frame_of(s_nxt).evaluate("t => seek(t)", t - scenes[nxt]["start"])
                tr = trans_of(cur)
                page.evaluate("([a,b,n,p,d]) => setTransition(a,b,n,p,d)",
                              [s_cur, s_nxt, tr["type"], max(0.0, min(1.0, pr)), tr["dir"]])

        if args.preview:
            prev = base / "preview"
            prev.mkdir(exist_ok=True)
            for i in range(i0, i1 + 1):
                sc = scenes[i]
                dur = sc["end"] - sc["start"]
                render_at(sc["start"] + dur * 0.6, force=(i, None, 0.0))
                page.screenshot(path=str(prev / f"{sc['id']}.png"))
                if i < i1 and trans_of(i)["type"] != "cut":
                    render_at(sc["end"], force=(i, i + 1, 0.5))
                    page.screenshot(path=str(prev / f"t_{sc['id']}_{scenes[i + 1]['id']}_{trans_of(i)['type']}.png"))
                print("preview", sc["id"])
            browser.close()
            print(f"Previews in {prev}")
            return

        vid = work / "video_noaudio.mp4"
        ff = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(fps), "-i", "-",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", str(q["crf"]), "-preset", "medium", str(vid)],
            stdin=subprocess.PIPE)
        f0, f1 = round(t0 * fps), round(t1 * fps)
        for f in range(f0, f1):
            t = f / fps
            render_at(t)
            ff.stdin.write(page.screenshot(type="jpeg", quality=92))
            if (f - f0) % (fps * 5) == 0:
                print(f"  {t:6.1f}s / {t1:.1f}s", flush=True)
        ff.stdin.close()
        ff.wait()
        browser.close()

    if not args.no_sfx:
        for i in range(i0, i1):
            tr = trans_of(i)
            s = TRANS_SFX.get(tr["type"])
            if s:
                sfx_events.append((s, scenes[i]["end"] - tr["dur"] / 2, 0.8))

    total = t1 - t0
    inputs = ["-i", str(vid), "-ss", str(t0), "-t", str(total), "-i", args.audio]
    idx = 2
    mix = ["[nar]"]
    if args.music:
        filt = "[1:a]volume=1.0,asplit=2[nar][nsc];"
    else:
        filt = "[1:a]volume=1.0[nar];"
    if not args.no_sfx and sfx_events:
        sm = mix_sfx(sfx_events, t0, total, work)
        inputs += ["-i", str(sm)]
        filt += f"[{idx}:a]volume=0.7[sx];"
        mix.append("[sx]")
        idx += 1
    if args.music:
        inputs += ["-stream_loop", "-1", "-i", args.music]
        filt += f"[{idx}:a]volume={args.music_vol}[m0];[m0][nsc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[md];"
        mix.append("[md]")
    filt += "".join(mix) + f"amix=inputs={len(mix)}:normalize=0:duration=first,alimiter=limit=0.95[a]"
    run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", filt, "-map", "0:v", "-map", "[a]",
         "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", str(total), args.out])
    print("done ->", args.out)


if __name__ == "__main__":
    main()
