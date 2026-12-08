# Bounty Scout

A monitoring agent built on the **OpenMinion 0.1 Python SDK** — an entry for
**Cortensor Hackathon #5** (DoraHacks, deadline 19 Dec 2026).

One useful, repeatable workflow: check make.fun's public competitions API for
new **official** bounties, compare them against the seen-list from previous
runs, and write a short brief in Indonesian.

```
$ python bounty_scout.py
[bounty-scout] mulai — model nvidia/nemotron-3-ultra-550b-a55b:free, sesi bounty-scout
[approval] diizinkan: save_brief
[bounty-scout] selesai dalam 69 detik
--- brief ---
Bring the most people to the bounties you make on make.fun — $100 — deadline 10 Des 2026, 08:00 WITA — 0 entries
https://make.fun/bounty/bounty-entrants-daily-20261209-0000
```

Demo video: [`demo.mp4`](demo.mp4) (2 min, real run, Indonesian narration).

## How it works (OpenMinion SDK workflow)

`bounty_scout.py` creates one `Agent` with two tools and a durable session:

1. **`check_new_bounties`** — a read-only tool (`@tool(min_scope="READ_ONLY",
   idempotent=True)`). It fetches `GET https://make.fun/api/competitions?status=open`,
   follows `cursor=` pagination, keeps only items whose `sponsor.slug` is
   `"make-fun"`, diffs them against `state/seen.json`, and returns a dict with
   `retrieved_at`, `date`, `official_count`, `new_count` and the new bounties.
   Read-only tools run without confirmation under the default action policy.
2. The model writes the Indonesian brief from that result.
3. **`save_brief`** — a write tool. It writes `state/brief.md` and updates
   `state/seen.json` with all currently open official bounties, so the next
   run only reports bounties that appeared after this one. Writes ask for
   confirmation; the runner passes an `approval_callback` that allows exactly
   this one local write (`approve_save_only`).
4. The turn runs in the durable session `"bounty-scout"` (`session_id`), so
   runs accumulate in one inspectable session, and progress streams through
   `run_stream(on_delta=...)`.

The model is the free `nvidia/nemotron-3-ultra-550b-a55b:free` on OpenRouter
— no purchased credits needed, no cost. Cortensor Portal access is not
required for this project.

## Setup

Python 3.11+.

```bash
pip install -r requirements.txt
export OPENROUTER_API_KEY="sk-or-v1-..."   # your own key; free models work with $0 credits
python bounty_scout.py
```

First run copies `config/agents.example.json` to `.openminion/agents.json`
(provider `openrouter`, model `nvidia/nemotron-3-ultra-550b-a55b:free`).
The key is read from the environment; it is never written to any file here.

Options:

```bash
python bounty_scout.py --model <model-id> --state-dir ./state --timeout 300
```

Run it again any time — a second run right after the first reports
"Tidak ada bounty resmi baru" and the current total. `state/seen.json` is
seeded in this repo with the seen-list as of 8 Dec 2026, 08:02 WITA, so the
first run from a fresh clone reports the bounty that appeared after that.

## Tests

```bash
python -m unittest discover -s tests -v   # 11 tests, no model, no network
```

## Files

| File | What it is |
|---|---|
| `bounty_scout.py` | The agent: tools, workflow, CLI |
| `requirements.txt` | `openminion==0.1.25` (the tested version) |
| `config/agents.example.json` | Example SDK config (no secrets) |
| `state/seen.json`, `state/brief.md` | Seen-list + latest brief (written by runs) |
| `run.log` | Full log of the recorded live run (8 Dec 2026) |
| `tests/` | Unit tests for the pure helpers |
| `demo.mp4` | 2-minute demo video of the real run |
| `BUILDING_BLOCKS_TESTED.md` | What was used, what worked, what did not |
| `WHAT_WE_LEARNED.md` | Actionable product feedback for OpenMinion |

## What it does not do

No auto-submit, no posting, no wallet, no keys in the repo. It only reads a
public API and writes two files in its own `state/` folder.

## License

MIT — see [LICENSE](LICENSE).
