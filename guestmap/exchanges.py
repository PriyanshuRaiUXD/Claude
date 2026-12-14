"""Step 4: cut each diarized transcript into question-answer exchanges and measure each one.

An exchange = one host prompt + everything the guest says until the next host prompt.
Short host interjections ("yeah", "right") stay inside the answer and are counted as interjections.
Everything written here is MEASURED from the transcript and its word timings, except q_type,
which is a rule-based label (see QTYPE_RULES) and should be treated as approximate.
"""
import json, os, re
HERE = os.path.dirname(os.path.abspath(__file__))
AD = re.compile(r"promo code|percent off|% off|dot com slash|\.com/|sponsor|free trial|money.back|"
                r"link in the (description|show notes)|subscribe|use code|check out|go to [a-z]+\.com", re.I)
QTYPE_RULES = [  # first match wins
    ("challenge", r"\b(critic|skeptic|sceptic|push ?back|people (say|think|would say)|isn'?t (it|that)|"
                  r"but (isn'?t|don'?t|doesn'?t|what about|how)|devil'?s advocate|accus|scam|cult|weird|crazy)\b"),
    ("personal", r"\b(feel|felt|afraid|fear|lonel|love|happy|happiness|depress|sad|father|dad|mother|mom|"
                 r"childhood|kids?|son|divorce|relationship|dating|religio|mormon|church|cry|regret|miss)\b"),
    ("hypothetical", r"\b(if you (could|had|were)|imagine|what would|suppose|let'?s say|would you ever)\b"),
    ("why", r"\bwhy\b"),
    ("how", r"\bhow (do|did|does|can|would|should|much|many|long|often|are|is)\b"),
    ("closed", r"^(so |and |but |well |okay |ok )?(do|does|did|is|are|was|were|can|could|would|will|have|has|"
               r"should)\b"),
    ("what", r"\b(what|which|who|where|when)\b"),
]

def turns(words):
    out = []
    for w in words:
        if out and out[-1]["spk"] == w["spk"]:
            out[-1]["words"].append(w)
        else:
            out.append({"spk": w["spk"], "words": [w]})
    for t in out:
        t["text"] = "".join(x["w"] for x in t["words"]).strip()
        t["n"] = len(t["words"]); t["s"] = t["words"][0]["s"]; t["e"] = t["words"][-1]["e"]
    return out

def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.?!])\s+", text) if s.strip()]

def the_ask(q_text):
    qs = [s for s in sentences(q_text) if s.endswith("?")]
    return " ".join(qs[-2:]) if qs else " ".join(sentences(q_text)[-2:])

def qtype(ask):
    if "?" not in ask:
        return "statement"
    low = ask.lower()
    for name, pat in QTYPE_RULES:
        if re.search(pat, low):
            return name
    return "other"

def build(T):
    ts = [t for t in turns(T["words"]) if t["spk"] != "other"]
    ex, cur = [], None
    for t in ts:
        is_prompt = t["spk"] == "host" and (t["n"] >= 12 or ("?" in t["text"] and t["n"] >= 4))
        if is_prompt:
            if cur and cur["a_n"] < 15:           # host kept talking: same prompt continues
                cur["q"].append(t)
            else:
                if cur: ex.append(cur)
                cur = {"q": [t], "a": [], "interj": 0, "a_n": 0}
        elif cur:
            if t["spk"] == "guest":
                cur["a"].append(t); cur["a_n"] += t["n"]
            else:
                cur["interj"] += 1
    if cur: ex.append(cur)
    rows = []
    for c in ex:
        if c["a_n"] < 15: continue
        q_text = " ".join(t["text"] for t in c["q"]); a_text = " ".join(t["text"] for t in c["a"])
        q_n = sum(t["n"] for t in c["q"])
        if q_n > 120 and len(AD.findall(q_text)) >= 2:   # host-read advert, not a question
            continue
        aw = [w for t in c["a"] for w in t["words"]]
        gaps = [b["s"] - a["e"] for t in c["a"] for a, b in zip(t["words"], t["words"][1:])]
        speak = sum(t["e"] - t["s"] for t in c["a"])
        ask = the_ask(q_text)
        rows.append({
            "episode": T["id"], "show": T["show"], "released": T["released"],
            "t_start": round(c["q"][0]["s"], 1), "t_end": round(c["a"][-1]["e"], 1),
            "question_full": q_text, "ask": ask, "answer": a_text,
            "q_words": q_n, "a_words": c["a_n"], "q_type": qtype(ask),
            "a_seconds": round(speak, 1),
            "response_latency_s": round(max(0.0, c["a"][0]["s"] - c["q"][-1]["e"]), 2),
            "guest_words_per_min": round(60 * c["a_n"] / speak) if speak > 5 else None,
            "pauses_over_0.7s": sum(g > 0.7 for g in gaps),
            "longest_pause_s": round(max(gaps), 2) if gaps else 0,
            "host_interjections": c["interj"],
            "asr_confidence": round(sum(w["p"] for w in aw) / len(aw), 2),
        })
    for i, r in enumerate(rows):
        r["idx"] = i
        r["position_pct"] = round(100 * r["t_start"] / T["duration_s"])
        prev = rows[i - 1] if i else None
        r["is_followup"] = bool(prev and r["q_words"] <= 25 and r["t_start"] - prev["t_end"] < 5)
    return rows

if __name__ == "__main__":
    tdir = os.path.join(HERE, "data", "transcripts"); allrows = []
    for f in sorted(os.listdir(tdir)):
        T = json.load(open(os.path.join(tdir, f)))
        if "diarization" not in T: continue
        rows = build(T); allrows += rows
        print(f"{T['id']:55s} exchanges={len(rows):3d}  median answer words="
              f"{sorted(r['a_words'] for r in rows)[len(rows)//2] if rows else 0}")
    json.dump(allrows, open(os.path.join(HERE, "data", "exchanges.json"), "w"), indent=1)
    print("total", len(allrows))
