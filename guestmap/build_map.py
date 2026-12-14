"""Step 5: turn all exchanges into the guest map.

MEASURED here:
  - topic groups: exchanges whose question+answer opening are close in meaning (text embeddings,
    grouped by similarity). Group labels are the most distinctive words, picked automatically.
  - repeat questions: the same ask appearing on different shows (embedding similarity of the ask).
  - recycled meaning share: fraction of an answer's passages (about 30-60 words each) that have a
    close match in meaning on at least one OTHER episode. High = rehearsed talking point.
    A "talking point" is a passage matched on 3 or more episodes in total.
    This measures reuse, not sincerity. The similarity cut-off is a judgement call; sample pairs
    at several cut-offs are saved under "similarity_calibration" so the choice can be checked.
  - verbatim share: fraction of an answer's 5-word sequences also said on other episodes.
  - stock lines: 6-word sequences the guest repeats across 3+ episodes.
NOT measured here: audience response (replays, clips, comments). No permitted source was available.
"""
import json, os, re, collections, math
import numpy as np
from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.text import CountVectorizer, ENGLISH_STOP_WORDS

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "data")
N = 5  # n-gram length for recycled-wording measurement

def norm_words(t):
    return re.findall(r"[a-z0-9']+", t.lower())

def ngrams(ws, n=N):
    return {" ".join(ws[i:i + n]) for i in range(len(ws) - n + 1)}

def embed(texts):
    from fastembed import TextEmbedding
    m = TextEmbedding("BAAI/bge-small-en-v1.5")
    v = np.array(list(m.embed(texts, batch_size=64)), dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)

def main(repeat_sim=0.75, sem_sim=0.85):
    X = json.load(open(os.path.join(D, "exchanges.json")))
    eps = sorted({x["episode"] for x in X})
    # ---- recycled wording -------------------------------------------------
    by_ep = collections.defaultdict(set)
    for x in X:
        x["_ng"] = ngrams(norm_words(x["answer"])); by_ep[x["episode"]] |= x["_ng"]
    ng_eps = collections.Counter(g for s in by_ep.values() for g in s)
    for x in X:
        own = x["_ng"]
        x["recycled_share"] = round(sum(ng_eps[g] > 1 for g in own) / len(own), 3) if own else 0.0
    # stock lines: 8-word sequences heard in 3+ episodes, merged into longest runs
    by_ep8 = collections.defaultdict(set)
    for x in X:
        by_ep8[x["episode"]] |= ngrams(norm_words(x["answer"]), 6)
    c8 = collections.Counter(g for s in by_ep8.values() for g in s)
    stock, used = [], set()
    for g, k in sorted(c8.items(), key=lambda kv: (-kv[1], kv[0])):
        if k < 3 or any(len(set(g.split()) & set(u.split())) >= 4 for u in used): continue
        used.add(g); stock.append({"line": g, "episodes": k})
    # ---- recycled meaning: answer passages that say the same thing on other episodes ------
    chunks, owner = [], []
    for i, x in enumerate(X):
        buf = []
        for sent in re.split(r"(?<=[.?!])\s+", x["answer"]):
            buf.append(sent)
            if sum(len(b.split()) for b in buf) >= 30:
                chunks.append(" ".join(buf)); owner.append(i); buf = []
        if buf and sum(len(b.split()) for b in buf) >= 15:
            chunks.append(" ".join(buf)); owner.append(i)
    C = embed(chunks); owner = np.array(owner)
    ep_of = np.array([eps.index(X[i]["episode"]) for i in owner])
    SC = C @ C.T
    n_other = np.zeros(len(chunks), dtype=int); best = np.zeros(len(chunks)); best_j = np.zeros(len(chunks), dtype=int)
    for e in range(len(eps)):
        cols = np.where(ep_of == e)[0]
        if not len(cols): continue
        m = SC[:, cols].max(1); m[ep_of == e] = -1
        n_other += (m >= sem_sim)
        upd = m > best; best[upd] = m[upd]; best_j[upd] = cols[SC[np.where(upd)[0]][:, cols].argmax(1)]
    for i, x in enumerate(X):
        mine = np.where(owner == i)[0]
        x["passages"] = int(len(mine))
        x["recycled_meaning_share"] = round(float((n_other[mine] >= 1).mean()), 3) if len(mine) else None
        x["passages_heard_elsewhere"] = int((n_other[mine] >= 1).sum())
    calib = []
    for lo in (0.70, 0.75, 0.80, 0.85, 0.90):
        idx = np.where((best >= lo) & (best < lo + 0.05))[0]
        for a in idx[:: max(1, len(idx) // 3)][:3]:
            calib.append({"sim": round(float(best[a]), 2), "a": chunks[a][:220], "b": chunks[best_j[a]][:220]})
    talking_points = []
    order = np.argsort(-n_other)
    used_tp = np.zeros(len(chunks), dtype=bool)
    for a in order:
        if n_other[a] < 2 or used_tp[a]: continue
        fam = np.where(SC[a] >= sem_sim)[0]; used_tp[fam] = True
        talking_points.append({"passage": chunks[a][:320], "episodes": int(len(set(ep_of[fam]))),
                               "shows": sorted({X[owner[j]]["show"] + " " + X[owner[j]]["released"][:4] for j in fam})})
    talking_points.sort(key=lambda t: -t["episodes"])
    # ---- topics -----------------------------------------------------------
    topic_text = [x["ask"] + " " + " ".join(x["answer"].split()[:60]) for x in X]
    E = embed(topic_text)
    k_topics = int(min(60, max(12, len(X) // 14)))
    lab = AgglomerativeClustering(n_clusters=k_topics, linkage="ward").fit_predict(E)
    stop = list(ENGLISH_STOP_WORDS | {"know", "like", "just", "yeah", "think", "going", "really", "people",
            "right", "thing", "things", "want", "got", "mean", "say", "said", "kind", "lot", "way", "don",
            "ve", "ll", "re", "didn", "doesn", "isn", "okay", "gonna", "actually", "bryan", "johnson"})
    cv = CountVectorizer(stop_words=stop, ngram_range=(1, 2), min_df=2)
    docs = [" ".join(topic_text[i] for i in range(len(X)) if lab[i] == k) for k in sorted(set(lab))]
    M = cv.fit_transform(docs).toarray().astype(float); vocab = np.array(cv.get_feature_names_out())
    tf = M / (M.sum(1, keepdims=True) + 1e-9); idf = np.log(1 + len(docs) / (1 + (M > 0).sum(0)))
    score = tf * idf
    topics = []
    for row, k in enumerate(sorted(set(lab))):
        members = [i for i in range(len(X)) if lab[i] == k]
        for i in members: X[i]["topic_id"] = int(k)
        shows = sorted({X[i]["show"] + " " + X[i]["released"][:4] for i in members})
        rec = [X[i]["recycled_meaning_share"] for i in members if X[i]["passages"] >= 2]
        cent = E[members].mean(0)
        proper = [i for i in members if "?" in X[i]["ask"] and 6 <= len(X[i]["ask"].split()) <= 45] or members
        rep = max(proper, key=lambda i: float(E[i] @ cent))
        topics.append({
            "topic_id": int(k), "label": ", ".join(vocab[np.argsort(-score[row])[:5]]),
            "exchanges": len(members), "episodes": len({X[i]["episode"] for i in members}),
            "shows": shows, "years": sorted({X[i]["released"][:4] for i in members}),
            "median_answer_words": int(np.median([X[i]["a_words"] for i in members])),
            "recycled_share_mean": round(float(np.mean(rec)), 3) if rec else None,
            "typical_ask": X[rep]["ask"][:300],
            "asks": [{"show": X[i]["show"], "year": X[i]["released"][:4], "t": X[i]["t_start"],
                      "ask": X[i]["ask"][:260], "a_words": X[i]["a_words"],
                      "recycled": X[i]["recycled_meaning_share"], "q_type": X[i]["q_type"],
                      "followup": X[i]["is_followup"]} for i in members],
        })
    topics.sort(key=lambda t: (-t["episodes"], -t["exchanges"]))
    # ---- near-identical asks on different shows ---------------------------
    A = embed([x["ask"] for x in X]); S = A @ A.T
    repeats = []
    seen = set()
    for i in range(len(X)):
        if i in seen or len(X[i]["ask"].split()) < 5: continue
        grp = [j for j in np.where(S[i] >= repeat_sim)[0] if len(X[j]["ask"].split()) >= 5]
        if len({X[j]["episode"] for j in grp}) >= 3:
            seen |= set(grp)
            repeats.append({"ask": X[i]["ask"][:220], "episodes": len({X[j]["episode"] for j in grp}),
                            "variants": [{"show": X[j]["show"], "year": X[j]["released"][:4],
                                          "ask": X[j]["ask"][:220], "recycled": X[j]["recycled_meaning_share"]}
                                         for j in grp]})
    repeats.sort(key=lambda r: -r["episodes"])
    # ---- per-episode summary ---------------------------------------------
    ep_rows = []
    for e in eps:
        xs = [x for x in X if x["episode"] == e]
        long = [x for x in xs if x["a_words"] >= 40]
        ep_rows.append({"episode": e, "show": xs[0]["show"], "released": xs[0]["released"],
                        "exchanges": len(xs), "followup_share": round(np.mean([x["is_followup"] for x in xs]), 2),
                        "median_q_words": int(np.median([x["q_words"] for x in xs])),
                        "median_a_words": int(np.median([x["a_words"] for x in xs])),
                        "recycled_meaning_share": round(float(np.mean([x["recycled_meaning_share"] for x in long if x["passages"]])), 3),
                        "verbatim_5gram_share": round(float(np.mean([x["recycled_share"] for x in long])), 3),
                        "q_types": dict(collections.Counter(x["q_type"] for x in xs))})
    for x in X: x.pop("_ng", None)
    json.dump(X, open(os.path.join(D, "exchanges.json"), "w"), indent=1)
    out = {"episodes": ep_rows, "topics": topics, "repeat_questions": repeats, "stock_lines": stock[:60], "talking_points": talking_points[:80],
           "similarity_calibration": calib, "settings": {"sem_sim": sem_sim, "repeat_sim": repeat_sim},
           "n_exchanges": len(X)}
    json.dump(out, open(os.path.join(D, "guest_map.json"), "w"), indent=1)
    print("exchanges", len(X), "topics", len(topics), "multi-episode topics",
          sum(t["episodes"] >= 3 for t in topics), "repeat asks", len(repeats), "stock lines", len(stock), "talking points", len(talking_points))

if __name__ == "__main__":
    main()
