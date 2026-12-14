"""Step 3: work out who is speaking each word (host vs guest), without any gated or paid model.

Method: cut the audio into 2-second windows every 1 second, turn each window into a voice
fingerprint with an open speaker-recognition model, group similar fingerprints, then give each
transcribed word the speaker of the window it falls in. Speaker changes are snapped to the nearest
sentence end. The two voices with the most talk time are kept; everything else (ads, intro clips,
co-hosts with little airtime) is labelled "other".

Guest = the voice with the most talk time. This is an ASSUMPTION; a cross-check counts which voice
says the guest's first name (hosts address the guest by name) and flags disagreement.
"""
import json, os, re, sys
import numpy as np, soundfile as sf, sherpa_onnx
from sklearn.cluster import AgglomerativeClustering

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(HERE, "data", "models", "spk.onnx")
WIN, HOP, SR = 2.0, 1.0, 16000
NAME_SPELLINGS = {"bryan": {"bryan", "brian"}}  # the transcriber spells names inconsistently

def embed_windows(audio, words, threads=2):
    ex = sherpa_onnx.SpeakerEmbeddingExtractor(
        sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=MODEL, num_threads=threads))
    # only embed windows that contain speech according to the transcript
    spoken = np.zeros(int(len(audio) / SR) + 2, dtype=bool)
    for w in words:
        spoken[int(w["s"]):int(w["e"]) + 1] = True
    centers, embs = [], []
    t = 0.0
    while t + WIN <= len(audio) / SR:
        if spoken[int(t)] and spoken[int(t + WIN - 0.01)]:
            st = ex.create_stream()
            st.accept_waveform(SR, audio[int(t * SR):int((t + WIN) * SR)])
            st.input_finished()
            e = np.array(ex.compute(st), dtype=np.float32)
            embs.append(e / (np.linalg.norm(e) + 1e-9)); centers.append(t + WIN / 2)
        t += HOP
    return np.array(centers), np.array(embs)

def cluster(embs, threshold=0.6, cap=6000):
    """Group voice fingerprints. For long episodes, cluster a sample then assign the rest."""
    idx = np.arange(len(embs))
    if len(embs) > cap:
        idx = np.sort(np.random.default_rng(0).choice(len(embs), cap, replace=False))
    lab = AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average",
                                  distance_threshold=threshold).fit_predict(embs[idx])
    ids, counts = np.unique(lab, return_counts=True)
    keep = ids[np.argsort(-counts)][:6]
    cents = np.array([embs[idx][lab == k].mean(0) for k in keep])
    cents /= np.linalg.norm(cents, axis=1, keepdims=True)
    sims = embs @ cents.T
    return sims.argmax(1), sims.max(1), counts[np.argsort(-counts)][:6]

def label_words(words, centers, labels):
    mids = np.array([(w["s"] + w["e"]) / 2 for w in words])
    pos = np.clip(np.searchsorted(centers, mids), 1, len(centers) - 1)
    near = np.where(np.abs(centers[pos] - mids) < np.abs(centers[pos - 1] - mids), pos, pos - 1)
    spk = labels[near].copy()
    spk[np.abs(centers[near] - mids) > 3.0] = -1          # no nearby fingerprint
    # majority smoothing over a 9-word neighbourhood removes single-word flips
    sm = spk.copy()
    for i in range(len(spk)):
        seg = spk[max(0, i - 4):i + 5]; seg = seg[seg >= 0]
        if len(seg): sm[i] = np.bincount(seg).argmax()
    # snap each speaker change to the nearest sentence end within 6 words
    ends = np.array([bool(re.search(r"[.?!]$", w["w"].strip())) for w in words])
    out = sm.copy(); i = 1
    while i < len(sm):
        if sm[i] != sm[i - 1]:
            cand = [j for j in range(max(1, i - 6), min(len(sm), i + 7)) if ends[j - 1]]
            if cand:
                j = min(cand, key=lambda j: abs(j - i))
                if j > i: out[i:j] = sm[i - 1]
                else: out[j:i] = sm[i]
                i = max(i, j)
        i += 1
    return out

def diarize(transcript_path, wav_path, guest_first_name):
    T = json.load(open(transcript_path)); words = T["words"]
    audio, sr = sf.read(wav_path, dtype="float32"); assert sr == SR
    cache = os.path.join(HERE, "data", "emb", T["id"] + ".npz")
    if os.path.exists(cache):
        z = np.load(cache); centers, embs = z["centers"], z["embs"]
    else:
        centers, embs = embed_windows(audio, words)
        os.makedirs(os.path.dirname(cache), exist_ok=True); np.savez(cache, centers=centers, embs=embs)
    labels, conf, sizes = cluster(embs)
    spk = label_words(words, centers, labels)
    dur = {}
    for w, s in zip(words, spk):
        dur[int(s)] = dur.get(int(s), 0) + (w["e"] - w["s"])
    order = sorted((k for k in dur if k >= 0), key=lambda k: -dur[k])
    guest, host = order[0], (order[1] if len(order) > 1 else None)
    said = {k: 0 for k in order}
    for w, s in zip(words, spk):
        if int(s) in said and re.sub(r"\W", "", w["w"]).lower() in NAME_SPELLINGS.get(guest_first_name.lower(), {guest_first_name.lower()}):
            said[int(s)] += 1
    name = {guest: "guest", host: "host"}
    for w, s in zip(words, spk):
        w["spk"] = name.get(int(s), "other")
    total = sum(dur.values())
    T["diarization"] = {
        "method": "wespeaker resnet34 fingerprints, 2s windows, agglomerative clustering",
        "talk_share": {name.get(k, f"other{k}"): round(dur[k] / total, 3) for k in order},
        "guest_name_said_by": {name.get(k, f"other{k}"): v for k, v in said.items()},
        "guest_assignment_check": "ok" if host is None or said.get(host, 0) >= said.get(guest, 0)
                                   else "CONFLICT: the voice labelled guest says the guest's name more",
        "mean_fingerprint_match": round(float(conf.mean()), 3),
    }
    json.dump(T, open(transcript_path, "w"))
    return T["diarization"]

if __name__ == "__main__":
    tdir = os.path.join(HERE, "data", "transcripts")
    for f in sorted(os.listdir(tdir)):
        p = os.path.join(tdir, f)
        try:
            if "diarization" in json.load(open(p)) and "--force" not in sys.argv:
                continue
        except ValueError:      # transcript still being written
            continue
        wav = os.path.join(HERE, "data", "audio", f.replace(".json", ".wav"))
        print(f, json.dumps(diarize(p, wav, sys.argv[1] if len(sys.argv) > 1 else "Bryan")), flush=True)
