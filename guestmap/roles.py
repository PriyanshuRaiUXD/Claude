"""Step 3b: decide which voice is the guest, using the fact that the guest is the same person on
every show. Runs after diarize.py has cached voice fingerprints for each episode.

For each episode the voices are grouped again; then the guest is the voice whose fingerprint
matches the same voice on the other episodes. Every other voice with at least 5% of the talk time
is a host (this keeps co-hosts); the rest (adverts, clips) is "other".
The match score per episode is reported so a wrong assignment is visible instead of assumed away.
"""
import json, os, sys
import numpy as np
import diarize as dz

HERE = os.path.dirname(os.path.abspath(__file__))
TD, ED = os.path.join(HERE, "data", "transcripts"), os.path.join(HERE, "data", "emb")

def main():
    eps = {}
    for f in sorted(os.listdir(TD)):
        eid = f[:-5]; cache = os.path.join(ED, eid + ".npz")
        if not os.path.exists(cache): continue
        T = json.load(open(os.path.join(TD, f))); z = np.load(cache)
        labels, conf, _ = dz.cluster(z["embs"])
        spk = dz.label_words(T["words"], z["centers"], labels)
        dur = {}
        for w, s in zip(T["words"], spk):
            dur[int(s)] = dur.get(int(s), 0) + (w["e"] - w["s"])
        total = sum(dur.values())
        cents = {}
        for k in dur:
            if k >= 0 and dur[k] / total >= 0.05:
                c = z["embs"][labels == k].mean(0); cents[k] = c / np.linalg.norm(c)
        eps[eid] = {"T": T, "spk": spk, "dur": dur, "total": total, "cents": cents, "f": f}
    # start from the biggest talker in each episode, then refine against the cross-episode consensus
    guest = {e: max(d["cents"], key=lambda k: d["dur"][k]) for e, d in eps.items()}
    for _ in range(4):
        for e, d in eps.items():
            ref = np.mean([eps[o]["cents"][guest[o]] for o in eps if o != e], axis=0)
            ref /= np.linalg.norm(ref)
            guest[e] = max(d["cents"], key=lambda k: float(d["cents"][k] @ ref))
    for e, d in eps.items():
        ref = np.mean([eps[o]["cents"][guest[o]] for o in eps if o != e], axis=0); ref /= np.linalg.norm(ref)
        sims = {k: float(c @ ref) for k, c in d["cents"].items()}
        g = guest[e]; others = [v for k, v in sims.items() if k != g]
        name = {k: ("guest" if k == g else "host") for k in d["cents"]}
        hosts = [k for k in d["cents"] if k != g]
        hn = {k: (f"host{i+1}" if len(hosts) > 1 else "host") for i, k in enumerate(sorted(hosts, key=lambda k: -d["dur"][k]))}
        for w, s in zip(d["T"]["words"], d["spk"]):
            w["spk"] = name.get(int(s), "other")
            w["voice"] = "guest" if int(s) == g else hn.get(int(s), "other")
        d["T"]["diarization"] = {
            "method": "wespeaker resnet34 voice fingerprints, 2s windows, agglomerative grouping; "
                      "guest picked by matching the same voice across episodes",
            "talk_share": {("guest" if k == g else hn[k]): round(d["dur"][k] / d["total"], 3) for k in d["cents"]},
            "other_share": round(1 - sum(d["dur"][k] for k in d["cents"]) / d["total"], 3),
            "guest_voice_match": round(sims[g], 3),
            "best_non_guest_match": round(max(others), 3) if others else None,
            "guest_is_top_talker": bool(g == max(d["cents"], key=lambda k: d["dur"][k])),
        }
        json.dump(d["T"], open(os.path.join(TD, d["f"]), "w"))
        x = d["T"]["diarization"]
        print(f"{e:58s} guest match {x['guest_voice_match']:.2f} vs next {x['best_non_guest_match']}  "
              f"shares {x['talk_share']} other {x['other_share']}")

if __name__ == "__main__":
    main()
