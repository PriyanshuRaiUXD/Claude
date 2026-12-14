"""Step 6: write the guest map as one self-contained HTML page (report/guest_map.html).

Reads data/guest_map.json, data/exchanges.json, the transcripts' speaker-separation summaries,
and analysis.json (topic names and the written reading of the data, which are judgement and are
marked as such on the page).
"""
import html, json, os, collections

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "data")
esc = html.escape


def mmss(t):
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def pct(v):
    return "–" if v is None else f"{round(100 * v)}%"


def bar(v, vmax=0.5):
    if v is None:
        return '<span class="muted">–</span>'
    w = max(2, round(100 * min(v, vmax) / vmax))
    return f'<span class="bar"><i style="width:{w}%"></i></span><span class="num">{pct(v)}</span>'


def main():
    G = json.load(open(os.path.join(D, "guest_map.json")))
    X = json.load(open(os.path.join(D, "exchanges.json")))
    A = json.load(open(os.path.join(HERE, "analysis.json")))
    names = {int(k): v for k, v in A.get("topic_names", {}).items()}
    dia = {}
    for f in os.listdir(os.path.join(D, "transcripts")):
        T = json.load(open(os.path.join(D, "transcripts", f)))
        dia[T["id"]] = (T.get("diarization", {}), T["duration_s"], T["title"])
    eps = sorted(G["episodes"], key=lambda e: e["released"])
    hours = sum(dia[e["episode"]][1] for e in eps) / 3600
    is_mixed = lambda t: bool(names.get(t["topic_id"], {}).get("mixed"))
    all_topics = sorted(G["topics"], key=lambda t: (is_mixed(t), -t["episodes"], -t["exchanges"]))
    topics = [t for t in all_topics if not is_mixed(t)]
    tname = lambda t: ("Unsorted group: " + t["label"]) if is_mixed(t) else (names.get(t["topic_id"], {}).get("name") or t["label"])

    # ---------- episodes table
    ep_rows = ""
    for e in eps:
        d, dur, title = dia[e["episode"]]
        hosts = sum(v for k, v in d.get("talk_share", {}).items() if k != "guest")
        ep_rows += (f"<tr><td><b>{esc(e['show'])}</b><div class='sub'>{esc(title[:90])}</div></td>"
                    f"<td class='num'>{e['released']}</td><td class='num'>{round(dur / 60)}</td>"
                    f"<td class='num'>{e['exchanges']}</td><td class='num'>{e['median_q_words']}</td>"
                    f"<td class='num'>{e['median_a_words']}</td><td class='num'>{pct(e['followup_share'])}</td>"
                    f"<td class='num'>{pct(hosts)}</td><td>{bar(e['recycled_meaning_share'])}</td>"
                    f"<td class='num'>{d.get('guest_voice_match', 0):.2f}"
                    f"<span class='muted'> / {d.get('best_non_guest_match') or 0:.2f}</span></td></tr>")

    # ---------- topic x episode grid
    count = collections.Counter((x["topic_id"], x["episode"]) for x in X)
    head = "".join(f"<th class='rot'><span>{esc(e['show'][:22])} ’{e['released'][2:4]}</span></th>" for e in eps)
    grid = ""
    for t in topics:
        cells = ""
        for e in eps:
            n = count.get((t["topic_id"], e["episode"]), 0)
            step = 0 if n == 0 else 1 if n == 1 else 2 if n == 2 else 3 if n <= 4 else 4
            tip = f"{tname(t)} · {e['show']} {e['released'][:4]} · {n} exchange{'s' if n != 1 else ''}"
            cells += f"<td class='c s{step}' data-tip=\"{esc(tip)}\">{n or ''}</td>"
        grid += (f"<tr><th class='rowh'><a href='#t{t['topic_id']}'>{esc(tname(t))}</a></th>{cells}"
                 f"<td class='num tot'>{t['episodes']}/{len(eps)}</td></tr>")

    # ---------- topic detail
    detail = ""
    for t in all_topics:
        asks = sorted(t["asks"], key=lambda a: (a["year"], a["show"], a["t"]))
        li = "".join(
            f"<li><span class='who'>{esc(a['show'][:26])} {a['year']} · {mmss(a['t'])}</span>"
            f"<span class='ask'>{esc(a['ask'])}</span>"
            f"<span class='meta'>{a['a_words']} words · reuse {pct(a['recycled'])}"
            f"{' · follow-up' if a.get('followup') else ''}</span></li>" for a in asks)
        note = names.get(t["topic_id"], {}).get("note", "")
        detail += (f"<details id='t{t['topic_id']}'><summary><span class='tn'>{esc(tname(t))}</span>"
                   f"<span class='ts'>{t['episodes']} of {len(eps)} shows · {t['exchanges']} exchanges · "
                   f"answer reuse {pct(t['recycled_share_mean'])} · median answer {t['median_answer_words']} words"
                   f"</span></summary>"
                   f"{'<p class=note>' + esc(note) + '</p>' if note else ''}"
                   f"<p class='auto'>Automatic keywords: {esc(t['label'])}</p><ul class='asks'>{li}</ul></details>")

    # ---------- talking points
    tp = "".join(f"<li><span class='badge'>{p['episodes']} shows</span><span class='ask'>“{esc(p['passage'])}”</span>"
                 f"<span class='meta'>{esc(', '.join(p['shows']))}</span></li>" for p in G["talking_points"][:18])
    stock = "".join(f"<li><span class='badge'>{s['episodes']} shows</span><code>{esc(s['line'])}</code></li>"
                    for s in G["stock_lines"][:14])

    # ---------- unrehearsed answers
    fresh = [x for x in X if x["passages"] >= 4 and x["recycled_meaning_share"] == 0 and "?" in x["ask"]]
    fresh.sort(key=lambda x: -x["a_words"])
    fr = "".join(f"<li><span class='who'>{esc(x['show'][:26])} {x['released'][:4]} · {mmss(x['t_start'])}</span>"
                 f"<span class='ask'>{esc(x['ask'][:260])}</span>"
                 f"<span class='meta'>{x['a_words']}-word answer, none of it matched on another show</span></li>"
                 for x in fresh[:14])

    sec = lambda items: "".join(f"<li>{esc(i)}</li>" for i in items)
    reading = "".join(f"<div class='card'><h3>{esc(r['title'])}</h3><p>{esc(r['body'])}</p>"
                      f"<p class='basis'>Basis: {esc(r['basis'])}</p></div>" for r in A["reading"])
    cal = "".join(f"<tr><td class='num'>{c['sim']:.2f}</td><td>{esc(c['a'][:170])}…</td><td>{esc(c['b'][:170])}…</td></tr>"
                  for c in G["similarity_calibration"] if c["sim"] >= 0.78)

    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(A['guest'])} guest map</title>
<meta name="claude:search" content="A guest map for one podcast guest: every question-and-answer exchange from {len(eps)} interview podcasts, grouped by topic, with how often each topic was asked and how much of each answer the guest repeats on other shows. Tables, a topic-by-show grid, and expandable lists of the questions each host asked. A research pilot report, also called an interview question map.">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Sans+Condensed:wght@600&family=IBM+Plex+Mono:wght@400;500&display=swap">
<style>
:root {{ /* layout: one reading column, wide tables scroll inside their own box */
  --bg:#f5f7fa; --surface:#ffffff; --ink:#16202b; --ink2:#566475; --line:#dbe2ea; --accent:#1b64be;
  --s1:#cce3fd; --s2:#84b9f3; --s3:#338ced; --s4:#0f4a96; --ok:#0b6b2a; --warn:#8a5a00; --okbg:#e3f3e7; --warnbg:#fbefd6;
  --display:"IBM Plex Sans Condensed","Arial Narrow",sans-serif; --body:"IBM Plex Sans",system-ui,sans-serif;
  --mono:"IBM Plex Mono",ui-monospace,monospace; }}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{ color-scheme:dark;
  --bg:#10161d; --surface:#18212b; --ink:#e8edf2; --ink2:#9aa8b7; --line:#2a3644; --accent:#6aabf1;
  --s1:#0e3d7e; --s2:#1757ac; --s3:#338ced; --s4:#9dc8f7; --ok:#6fd08a; --warn:#e8b95a; --okbg:#143021; --warnbg:#3a2c0d; }} }}
:root[data-theme="dark"] {{ color-scheme:dark;
  --bg:#10161d; --surface:#18212b; --ink:#e8edf2; --ink2:#9aa8b7; --line:#2a3644; --accent:#6aabf1;
  --s1:#0e3d7e; --s2:#1757ac; --s3:#338ced; --s4:#9dc8f7; --ok:#6fd08a; --warn:#e8b95a; --okbg:#143021; --warnbg:#3a2c0d; }}
* {{ box-sizing:border-box }} html,body {{ margin:0 }}
body {{ background:var(--bg); color:var(--ink); font:15px/1.55 var(--body); }}
main {{ max-width:1080px; margin:0 auto; padding:28px 20px 80px; display:flex; flex-direction:column; gap:28px }}
h1 {{ font:600 34px/1.1 var(--display); margin:0; text-wrap:balance }}
h2 {{ font:600 22px/1.2 var(--display); margin:0 0 4px; text-wrap:balance }}
h3 {{ font:600 15px/1.3 var(--body); margin:0 0 6px }}
p {{ margin:0 0 10px; max-width:70ch }} .lede {{ color:var(--ink2); font-size:16px }}
section {{ background:var(--surface); border:1px solid var(--line); border-radius:10px; padding:20px }}
.sub,.muted,.meta,.auto,.basis {{ color:var(--ink2); font-size:13px }} .num {{ font-variant-numeric:tabular-nums; text-align:right; white-space:nowrap }}
.tiles {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px }}
.tile {{ border:1px solid var(--line); border-radius:8px; padding:12px }} .tile b {{ display:block; font:600 26px/1.1 var(--display) }}
.pill {{ display:inline-block; border-radius:999px; padding:2px 10px; font-size:12px; font-weight:600 }}
.pill.ok {{ background:var(--okbg); color:var(--ok) }} .pill.warn {{ background:var(--warnbg); color:var(--warn) }}
.cols {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)); gap:16px }}
ul.plain {{ margin:6px 0 0; padding-left:18px }} ul.plain li {{ margin-bottom:5px }}
.scroll {{ overflow-x:auto }} table {{ border-collapse:collapse; width:100%; font-size:13.5px }}
th,td {{ padding:7px 9px; border-bottom:1px solid var(--line); text-align:left; vertical-align:top }}
thead th {{ font-weight:600; color:var(--ink2); font-size:12.5px }}
.bar {{ display:inline-block; width:70px; height:8px; background:var(--line); border-radius:4px; margin-right:6px; vertical-align:middle }}
.bar i {{ display:block; height:8px; background:var(--accent); border-radius:4px }}
table.grid {{ width:auto }} table.grid td.c {{ width:30px; min-width:30px; height:26px; text-align:center; padding:0; border:2px solid var(--surface); border-radius:6px; font:500 12px var(--mono); cursor:default }}
td.s0 {{ background:transparent }} td.s1 {{ background:var(--s1); color:var(--ink) }} td.s2 {{ background:var(--s2); color:#0b1a2b }}
td.s3 {{ background:var(--s3); color:#fff }} td.s4 {{ background:var(--s4); color:#fff }}
:root[data-theme="dark"] td.s4 {{ color:#0b1a2b }} :root[data-theme="dark"] td.s1 {{ color:#e8edf2 }}
th.rot {{ height:150px; vertical-align:bottom; padding:0 0 6px; border:0 }} th.rot span {{ display:block; writing-mode:vertical-rl; transform:rotate(180deg); font-weight:500; font-size:12px; white-space:nowrap }}
th.rowh {{ font-weight:500; white-space:nowrap; border:0; padding:2px 10px 2px 0 }} th.rowh a {{ color:var(--ink); text-decoration:none }} th.rowh a:hover {{ color:var(--accent); text-decoration:underline }}
td.tot {{ border:0; color:var(--ink2); padding-left:10px }}
.legend {{ display:flex; gap:14px; align-items:center; flex-wrap:wrap; font-size:12.5px; color:var(--ink2); margin:10px 0 0 }}
.legend i {{ display:inline-block; width:16px; height:14px; border-radius:4px; vertical-align:middle; margin-right:5px }}
details {{ border-top:1px solid var(--line); padding:10px 0 }} summary {{ cursor:pointer; display:flex; flex-wrap:wrap; gap:4px 14px; align-items:baseline }}
summary:focus-visible, a:focus-visible {{ outline:2px solid var(--accent); outline-offset:2px }}
.tn {{ font-weight:600 }} .ts {{ color:var(--ink2); font-size:13px }} .note {{ margin:8px 0 4px }}
ul.asks {{ list-style:none; margin:8px 0 0; padding:0; display:flex; flex-direction:column; gap:9px }}
ul.asks li {{ display:grid; grid-template-columns:210px 1fr; gap:2px 14px }}
.who {{ font:400 12px var(--mono); color:var(--ink2) }} .ask {{ grid-column:2 }} ul.asks .meta {{ grid-column:2 }}
.badge {{ font:500 12px var(--mono); color:var(--accent) }} code {{ font:400 13px var(--mono) }}
.card {{ border:1px solid var(--line); border-radius:8px; padding:14px }} .card p {{ margin-bottom:6px }}
#tip {{ position:fixed; pointer-events:none; background:var(--ink); color:var(--bg); padding:5px 9px; border-radius:6px; font-size:12.5px; display:none; z-index:5; max-width:300px }}
@media (max-width:620px) {{ ul.asks li {{ grid-template-columns:1fr }} .ask, ul.asks .meta {{ grid-column:1 }} h1 {{ font-size:27px }} }}
</style></head><body><main>
<header>
<h1>{esc(A['guest'])} guest map</h1>
<p class="lede">{esc(A['lede'])}</p>
</header>

<section><div class="tiles">
<div class="tile"><b>{len(eps)}</b>interviews, {eps[0]['released'][:4]}–{eps[-1]['released'][:4]}</div>
<div class="tile"><b>{hours:.1f}</b>hours of audio transcribed</div>
<div class="tile"><b>{G['n_exchanges']}</b>question-and-answer exchanges</div>
<div class="tile"><b>{len(topics)}</b>named topic groups</div>
<div class="tile"><b>{len(G['talking_points'])}</b>talking points heard on 3+ shows</div>
</div></section>

<section><h2>What is measured and what is not</h2>
<div class="cols">
<div><span class="pill ok">Measured</span><ul class="plain">{sec(A['measured'])}</ul></div>
<div><span class="pill warn">Not measured</span><ul class="plain">{sec(A['not_measured'])}</ul></div>
<div><span class="pill warn">Assumed or judged</span><ul class="plain">{sec(A['assumed'])}</ul></div>
</div></section>

<section><h2>Reading of the data</h2>
<p class="sub">Written interpretation. Each point states the measurement it rests on.</p>
<div class="cols">{reading}</div></section>

<section><h2>Which topics each show asked about</h2>
<p class="sub">Each cell is the number of exchanges on that topic in that interview. Shows run left to right in date order. Select a topic name to see the questions.</p>
<div class="scroll"><table class="grid"><thead><tr><th></th>{head}<th></th></tr></thead><tbody>{grid}</tbody></table></div>
<div class="legend"><span><i style="background:var(--s1)"></i>1</span><span><i style="background:var(--s2)"></i>2</span><span><i style="background:var(--s3)"></i>3–4</span><span><i style="background:var(--s4)"></i>5 or more exchanges</span><span>Right-hand column: shows that asked about the topic</span></div>
</section>

<section><h2>The interviews</h2>
<div class="scroll"><table><thead><tr><th>Show and episode</th><th class="num">Released</th><th class="num">Minutes</th><th class="num">Exchanges</th><th class="num">Median question (words)</th><th class="num">Median answer (words)</th><th class="num">Follow-ups</th><th class="num">Host talk share</th><th>Answer reuse</th><th class="num">Guest voice match / next voice</th></tr></thead><tbody>{ep_rows}</tbody></table></div>
<p class="sub" style="margin-top:10px">Answer reuse: share of the guest's answer passages that closely match, in meaning, a passage he gave on another of these shows. Guest voice match: similarity of the voice labelled as the guest to the same voice on the other shows (1.00 is identical), followed by the closest other voice in that episode.</p>
</section>

<section><h2>Talking points he repeats</h2>
<p class="sub">Answer passages with a close match in meaning on three or more shows. The quoted text is one instance, as transcribed by machine.</p>
<ul class="asks">{tp}</ul>
<h3 style="margin-top:18px">Word-for-word lines</h3>
<p class="sub">Six-word sequences that appear in his answers on three or more shows.</p>
<ul class="asks">{stock}</ul></section>

<section><h2>Questions that drew an answer heard nowhere else</h2>
<p class="sub">Longer answers with no passage matched on any other show in this set. These are candidates for fresh ground, limited to these {len(eps)} interviews.</p>
<ul class="asks">{fr}</ul></section>

<section><h2>Every topic, with the questions asked</h2>
<p class="sub">Timestamps are positions in the podcast audio file, which can include inserted adverts. Question text is machine-transcribed and unedited.</p>
{detail}</section>

<section><h2>How the similarity cut-off was chosen</h2>
<p class="sub">Two passages count as the same talking point at a similarity of {G['settings']['sem_sim']:.2f} or higher. Sample pairs near the cut-off:</p>
<div class="scroll"><table><thead><tr><th class="num">Similarity</th><th>Passage</th><th>Closest passage on another show</th></tr></thead><tbody>{cal}</tbody></table></div></section>

<section><h2>Method and limits</h2><ul class="plain">{sec(A['method'])}</ul></section>
</main><div id="tip"></div>
<script>
const tip=document.getElementById('tip');
document.querySelectorAll('[data-tip]').forEach(c=>{{
  c.addEventListener('mousemove',e=>{{tip.textContent=c.dataset.tip;tip.style.display='block';
    tip.style.left=Math.min(e.clientX+12,innerWidth-310)+'px';tip.style.top=(e.clientY+14)+'px';}});
  c.addEventListener('mouseleave',()=>tip.style.display='none');}});
document.querySelectorAll('th.rowh a').forEach(a=>a.addEventListener('click',()=>{{
  const d=document.querySelector(a.getAttribute('href')); if(d) d.open=true;}}));
</script></body></html>"""
    os.makedirs(os.path.join(HERE, "report"), exist_ok=True)
    out = os.path.join(HERE, "report", "guest_map.html")
    open(out, "w").write(page)
    print("wrote", out, round(len(page) / 1024), "KB")


if __name__ == "__main__":
    main()
