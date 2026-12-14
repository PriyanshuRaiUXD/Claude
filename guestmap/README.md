# Guest map pilot

Builds a map of every question one podcast guest has been asked across shows, and how much of
each answer the guest repeats elsewhere. Pilot guest: Bryan Johnson, 14 interviews, 2015–2026.

Output: `report/guest_map.html`.

## Steps

| Step | Script | What it does |
|---|---|---|
| 1 | (manual) | Search Apple's podcast API for the guest; results in `data/apple_search_results.json` |
| 2 | `transcribe.py` | Download audio from each publisher's feed, transcribe locally with word timings |
| 3 | `diarize.py Bryan` | Voice fingerprints per episode (slow; cached in `data/emb/`) |
| 3b | `roles.py` | Pick the guest as the voice that matches across episodes; keep co-hosts |
| 4 | `exchanges.py` | Cut into question–answer exchanges and measure each |
| 5 | `build_map.py` | Topic groups, repeated questions, answer reuse, talking points |
| 6 | `report.py` | Write the HTML page from the data and `analysis.json` |

`analysis.json` holds the topic names and the written reading. Those are judgement, not measurement,
and must be rewritten by hand (or by a language model) whenever the episode set changes, because
topic group numbers change with the data.

## To run for another guest

Change the search term in step 1, the `SELECTION` list in `transcribe.py`, the first-name argument
to `diarize.py`, and rewrite `analysis.json`.

## Known limits

- No audience-response data. YouTube's terms bar automated access, and its official API does not
  give captions or replay graphs for other people's videos.
- Speech recognition is the small "base" model; names and numbers are sometimes wrong.
- About one exchange in five had a wrong boundary or garbled question in a 24-exchange hand check.
- `data/` (audio, transcripts) is not committed.
