#!/usr/bin/env python3
"""Transcribe narration audio with word-level timestamps (faster-whisper).

Usage: python transcribe.py audio.mp3 --out work/transcript.json [--lang ar] [--model medium]
Output JSON: {"duration": float, "language": str, "segments": [{start,end,text}], "words": [{start,end,word}]}
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path


def audio_duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


def write_envelope(audio, out_dir, fps=30):
    """Loudness per video frame (0..1) so characters' mouths can follow the real narration."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(audio), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype("float32") / 32768.0
    n = int(16000 / fps)
    k = len(x) // n
    rms = np.sqrt((x[: k * n].reshape(k, n) ** 2).mean(axis=1))
    peak = np.percentile(rms, 95) or 1.0
    v = np.clip(rms / peak, 0, 1)
    v = np.convolve(v, [0.25, 0.5, 0.25], mode="same")
    path = Path(out_dir) / "envelope.json"
    path.write_text(json.dumps({"fps": fps, "values": [round(float(a), 3) for a in v]}))
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("--out", default="work/transcript.json")
    ap.add_argument("--lang", default=None, help="language code, e.g. ar (auto-detect if omitted)")
    ap.add_argument("--model", default="medium", help="tiny/base/small/medium/large-v3")
    args = ap.parse_args()

    try:
        from faster_whisper import WhisperModel
    except ImportError:
        sys.exit("faster-whisper is not installed. Run: pip install faster-whisper")

    model = WhisperModel(args.model, device="auto", compute_type="auto")
    segments, info = model.transcribe(args.audio, language=args.lang, word_timestamps=True, vad_filter=False)

    seg_out, words_out = [], []
    for s in segments:
        seg_out.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()})
        for w in (s.words or []):
            words_out.append({"start": round(w.start, 2), "end": round(w.end, 2), "word": w.word.strip()})

    result = {
        "duration": round(audio_duration(args.audio), 3),
        "language": info.language,
        "segments": seg_out,
        "words": words_out,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        ep = write_envelope(args.audio, out.parent)
        print(f"lip-sync envelope -> {ep}")
    except Exception as e:  # numpy missing etc. Lip-sync falls back to a generic chatter.
        print("envelope skipped:", e)
    print(f"{len(seg_out)} segments, {len(words_out)} words, {result['duration']}s -> {out}")


if __name__ == "__main__":
    main()
