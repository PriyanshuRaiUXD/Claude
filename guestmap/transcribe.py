"""Step 2: download podcast audio from the publisher's RSS enclosure and transcribe it locally.

Input : data/apple_search_results.json (from Apple's podcast search API) + the SELECTION list below.
Output: data/transcripts/<slug>.json  -> word-level timestamps, punctuation, episode metadata.
Nothing here touches YouTube. Audio comes from the URL the publisher lists in its own podcast feed.
"""
import json, os, re, subprocess, sys, time
import numpy as np, soundfile as sf
from faster_whisper import WhisperModel, BatchedInferencePipeline

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
# (show name, substring of episode title) — chosen to span 2015-2026, big and small shows,
# friendly and sceptical hosts, and one repeat host (Modern Wisdom 2023 vs 2026).
SELECTION = [
    ("Modern Wisdom", "#631"),
    ("The Diary Of A CEO with Steven Bartlett", "Ageing Backwards"),
    ("The Tucker Carlson Show", "Bryan Johnson"),
    ("The Ranveer Show", "Bryan Johnson"),
    ("Sabrina Halper Show", "Bryan Johnson"),
    ("Botez Sisters Podcast", "Bryan Johnson"),
    ("Modern Wisdom", "#1054"),
    ("My First Million", "Bryan Johnson:  How He Is Getting"),
    ("What Now? with Trevor Noah", "Bryan Johnson Wants"),
    ("On Purpose with Jay Shetty", "Bryan Johnson"),
    ("Boys Club", "Ep. 110"),
    ("Bankless", "Bryan Johnson"),
    ("The Jordan Harbinger Show", "223:"),
    ("The James Altucher Show", "Ep. 137"),
]

def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]

def main():
    eps = json.load(open(os.path.join(DATA, "apple_search_results.json")))
    model = WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=4)
    pipe = BatchedInferencePipeline(model=model)
    for show, frag in SELECTION:
        m = [e for e in eps if e.get("collectionName") == show and frag in e.get("trackName", "")]
        if not m:
            print("NOT FOUND", show, frag, flush=True); continue
        e = m[0]
        sid = slug(show) + "--" + e["releaseDate"][:10]
        out = os.path.join(DATA, "transcripts", sid + ".json")
        if os.path.exists(out):
            print("skip", sid, flush=True); continue
        mp3 = os.path.join(DATA, "audio", sid + ".mp3")
        wav = os.path.join(DATA, "audio", sid + ".wav")
        t0 = time.time()
        if not os.path.exists(mp3):
            r = subprocess.run(["curl", "-sS", "-L", "-m", "600", "-A", "PodcastResearchPilot/0.1",
                                "-o", mp3, e["episodeUrl"]])
            if r.returncode != 0 or os.path.getsize(mp3) < 1_000_000:
                print("DOWNLOAD FAILED", sid, flush=True); continue
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", mp3, "-ac", "1", "-ar", "16000", wav], check=True)
        audio, sr = sf.read(wav, dtype="float32")
        segs, _ = pipe.transcribe(audio, batch_size=8, word_timestamps=True, language="en")
        words = [{"w": w.word, "s": round(w.start, 2), "e": round(w.end, 2), "p": round(w.probability, 2)}
                 for s in segs for w in (s.words or [])]
        json.dump({"id": sid, "show": show, "title": e["trackName"], "released": e["releaseDate"][:10],
                   "duration_s": round(len(audio) / sr), "audio_url": e["episodeUrl"],
                   "feed_url": e.get("feedUrl"), "apple_track_id": e["trackId"],
                   "asr_model": "faster-whisper base.en int8", "words": words}, open(out, "w"))
        print("done", sid, round(len(audio) / sr / 60), "min audio in", round(time.time() - t0), "s", flush=True)

if __name__ == "__main__":
    main()
