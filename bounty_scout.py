"""Bounty Scout — a monitoring agent built on the OpenMinion 0.1 Python SDK.

One useful, repeatable workflow: check make.fun's public competitions API for
new *official* bounties (sponsor.slug == "make-fun"), compare them against the
seen-list from previous runs, and write a short brief in Indonesian.

The agent uses two OpenMinion tools:
  * ``check_new_bounties`` — read-only lookup (min_scope="READ_ONLY"), runs
    without confirmation.
  * ``save_brief`` — writes ``brief.md`` and updates ``state/seen.json``.
    The default action policy asks for confirmation before a write, so the
    runner passes an approval callback that allows this one local write.

Setup (no secrets in this repo):
  1. ``pip install -r requirements.txt`` (Python 3.11+)
  2. ``export OPENROUTER_API_KEY="sk-or-v1-..."`` — your own OpenRouter key.
     Free models work with $0 purchased credits.
  3. ``python bounty_scout.py`` — first run copies
     ``config/agents.example.json`` to ``.openminion/agents.json``.

Run it again any time; only bounties that appeared since the last run are
reported as new.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

# --- VM quirk (see BUILDING_BLOCKS_TESTED.md) -------------------------------
# This machine's default NO_PROXY list contains IPv6 bracket entries that
# break the httpx client OpenMinion uses (InvalidURL: Invalid port: ':1]').
# Restricting NO_PROXY to loopback hosts works around it. The two hosts this
# agent calls (openrouter.ai, make.fun) are public, so nothing is lost.
os.environ["NO_PROXY"] = "localhost,127.0.0.1"
os.environ["no_proxy"] = "localhost,127.0.0.1"

API_BASE = "https://make.fun/api/competitions?status=open"
BOUNTY_URL = "https://make.fun/bounty/"
MODEL_DEFAULT = "nvidia/nemotron-3-ultra-550b-a55b:free"
SESSION_ID = "bounty-scout"

MONTHS_ID = [
    "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
    "Jul", "Agu", "Sep", "Okt", "Nov", "Des",
]

# ---------------------------------------------------------------------------
# Pure helpers (unit-tested, no model needed)
# ---------------------------------------------------------------------------

def _http_get_json(url: str) -> dict:
    """GET a JSON document, tolerating this VM's flaky proxy.

    urllib hits ``IncompleteRead`` on large chunked responses through the
    proxy, so retry twice and then fall back to curl (the same pattern the
    make.fun watch scripts use). Raises RuntimeError only if all fail.
    """
    last_exc: Exception | None = None
    for _ in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Bounty-Scout/0.1"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except Exception as exc:  # IncompleteRead, URLError, HTTPError
            last_exc = exc
    for _ in range(3):
        try:
            proc = subprocess.run(
                ["curl", "-s", "--max-time", "30", url],
                capture_output=True,
                timeout=60,
            )
            if proc.returncode == 0 and proc.stdout:
                return json.loads(proc.stdout)
        except Exception as exc:
            last_exc = exc
    raise RuntimeError(f"make.fun API unreachable after retries: {last_exc}")


def fetch_page(cursor: str | None = None) -> dict:
    """Fetch one page of the public competitions list."""
    url = API_BASE
    if cursor:
        url += "&cursor=" + urllib.parse.quote(cursor)
    return _http_get_json(url)


def fetch_all_official(max_pages: int = 5) -> list[dict]:
    """All open competitions whose sponsor is the verified make.fun account."""
    official: list[dict] = []
    cursor: str | None = None
    for _ in range(max_pages):
        page = fetch_page(cursor)
        for item in page.get("items", []):
            sponsor = item.get("sponsor") or {}
            if sponsor.get("slug") == "make-fun":
                official.append(item)
        cursor = page.get("next_cursor")
        if not cursor:
            break
    return official


def prize_usd(item: dict) -> float:
    """Prize pool in USD (list API uses rewardAmount, detail uses potUsd)."""
    for key in ("rewardAmount", "potUsd", "prizeUsd"):
        value = item.get(key)
        if isinstance(value, (int, float)):
            return float(value)
    return 0.0


def deadline_wita(iso: str) -> str:
    """'2026-12-14T10:00:00.000Z' -> '14 Des 2026, 18:00 WITA'."""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return iso
    wita = dt.astimezone(timezone(timedelta(hours=8)))
    return (
        f"{wita.day} {MONTHS_ID[wita.month - 1]} {wita.year}, "
        f"{wita.hour:02d}:{wita.minute:02d} WITA"
    )


def diff_new(official: list[dict], seen_ids: set[str]) -> list[dict]:
    """Official bounties whose id is not in the seen set, newest first."""
    new = [item for item in official if item.get("id") not in seen_ids]
    new.sort(key=lambda item: item.get("deadline") or "", reverse=True)
    return new


def format_brief(new_items: list[dict], official_count: int, checked_at: str) -> str:
    """Short Indonesian brief of the new official bounties."""
    lines = [f"Bounty baru make.fun — dicek {checked_at}"]
    if not new_items:
        lines.append("")
        lines.append(
            f"Tidak ada bounty resmi baru. "
            f"Total bounty resmi yang sedang buka: {official_count}."
        )
        return "\n".join(lines)
    lines.append("")
    for item in new_items:
        title = item.get("title") or item.get("slug") or item.get("id")
        prize = prize_usd(item)
        prize_text = f"${prize:,.0f}".replace(",", ".") if prize else "hadiah tidak tercantum"
        deadline = deadline_wita(item["deadline"]) if item.get("deadline") else "deadline tidak tercantum"
        entries = item.get("submissionCount", 0)
        slug = item.get("slug") or item.get("id")
        lines.append(f"{title} — hadiah {prize_text}, deadline {deadline}, {entries} entry sejauh ini")
        lines.append(f"{BOUNTY_URL}{slug}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------
# State handling
# ---------------------------------------------------------------------------

def load_seen(state_dir: Path) -> set[str]:
    path = state_dir / "seen.json"
    if not path.exists():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return set()
    return set(data.get("seen_ids", []))


def save_state(state_dir: Path, official: list[dict], brief_text: str) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "brief.md").write_text(brief_text, encoding="utf-8")
    now_wita = datetime.now(timezone(timedelta(hours=8)))
    checked = (
        f"{now_wita.day} {MONTHS_ID[now_wita.month - 1]} {now_wita.year}, "
        f"{now_wita.hour:02d}:{now_wita.minute:02d} WITA"
    )
    data = {
        "seen_ids": sorted({item.get("id") for item in official if item.get("id")}),
        "checked_at": checked,
        "official_count": len(official),
    }
    (state_dir / "seen.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# OpenMinion agent
# ---------------------------------------------------------------------------

def ensure_config(repo_dir: Path) -> Path:
    """Copy the example config to .openminion/agents.json on first run."""
    target = repo_dir / ".openminion" / "agents.json"
    if not target.exists():
        example = repo_dir / "config" / "agents.example.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(example, target)
        print(f"[setup] config dibuat dari contoh: {target}")
    return target


def build_agent(state_dir: Path, config_path: Path, model: str):
    """Create the Agent with its two tools. SDK imports live here so the
    pure helpers above stay importable (and unit-testable) without it."""
    from openminion import Agent
    from openminion.tools import tool

    @tool(
        min_scope="READ_ONLY",
        idempotent=True,
        description=(
            "Check make.fun's public competitions API for new OFFICIAL "
            "bounties (sponsor make-fun only) that are not in the seen list. "
            "Returns JSON with official_count, new_count and the new bounties "
            "(id, title, prize, deadline, entry count, link)."
        ),
    )
    def check_new_bounties() -> dict:
        official = fetch_all_official()
        seen = load_seen(state_dir)
        new = diff_new(official, seen)
        now_utc = datetime.now(timezone.utc)
        now_wita = now_utc.astimezone(timezone(timedelta(hours=8)))
        return {
            # Dated-evidence keys the OpenMinion freshness verifier looks for
            # (modules/brain/runtime/verification/policy.py). The tool MUST
            # return a dict: a JSON string would hide these keys inside a
            # string, and the verifier would refuse the answer as ungrounded.
            "retrieved_at": now_utc.isoformat(),
            "date": (
                f"{now_wita.day} {MONTHS_ID[now_wita.month - 1]} {now_wita.year}, "
                f"{now_wita.hour:02d}:{now_wita.minute:02d} WITA"
            ),
            "official_count": len(official),
            "new_count": len(new),
            "new": [
                {
                    "id": item.get("id"),
                    "title": item.get("title") or item.get("slug"),
                    "prize_usd": prize_usd(item),
                    "deadline_wita": deadline_wita(item["deadline"])
                    if item.get("deadline")
                    else None,
                    "entries": item.get("submissionCount", 0),
                    "link": BOUNTY_URL + (item.get("slug") or item.get("id") or ""),
                }
                for item in new
            ],
        }

    @tool(
        description=(
            "Save the Indonesian brief text to brief.md in the state folder "
            "and update seen.json with all currently open official bounties, "
            "so the next run only reports bounties that appear after this one."
        ),
    )
    def save_brief(brief_text: str) -> str:
        official = fetch_all_official()
        save_state(state_dir, official, brief_text)
        return (
            f"Brief disimpan ke {state_dir / 'brief.md'}; "
            f"seen.json diperbarui dengan {len(official)} bounty resmi."
        )

    agent = Agent(
        instructions=(
            "You are Bounty Scout, a monitoring agent. Your one workflow:\n"
            "1. Call check_new_bounties to find new official make.fun bounties.\n"
            "2. Write a short brief in Indonesian: for each new bounty, one "
            "line with its title, prize in USD, deadline in WITA, entry count, "
            "and its link on the next line. If there is no new bounty, say so "
            "in one sentence and give the total count of open official bounties.\n"
            "3. Call save_brief with the exact brief text.\n"
            "4. Reply with the brief text itself, nothing else."
        ),
        tools=[check_new_bounties, save_brief],
        config_path=str(config_path),
        agent_id="openminion",
        model=model,
        name="bounty-scout",
    )
    return agent


def approve_save_only(tool_name: str, args: dict, approval_id: str) -> bool:
    """Approval callback: allow only the agent's own save_brief write."""
    if tool_name == "save_brief":
        print(f"[approval] diizinkan: {tool_name} (id={approval_id})")
        return True
    print(f"[approval] ditolak: {tool_name} (id={approval_id})")
    return False


_seen_phases: set[tuple] = set()


def _print_delta(event: object) -> None:
    """Print one streaming progress event as a compact trace line.

    PhaseStatus objects arrive on every step; only print when the
    (status, label, mode) triple changes, so the log stays readable.
    """
    if event.__class__.__name__ == "PhaseStatus":
        key = (event.status_key, event.label, event.mode_state)
        if key in _seen_phases:
            return
        _seen_phases.add(key)
        mode = f" ({event.mode_state})" if event.mode_state else ""
        print(f"[phase] {event.status_key}: {event.label}{mode}", flush=True)
        return
    if isinstance(event, dict):
        text = event.get("text") or event.get("delta") or ""
        if text:
            print(str(text)[:300], flush=True)
        return
    text = repr(event)[:300]
    if text:
        print(text, flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bounty Scout — pemantau bounty make.fun.")
    parser.add_argument("--model", default=MODEL_DEFAULT, help="model id (default: free nemotron)")
    parser.add_argument("--state-dir", default=None, help="state folder (default: ./state)")
    parser.add_argument("--timeout", type=float, default=300.0, help="turn timeout in seconds")
    args = parser.parse_args(argv)

    repo_dir = Path(__file__).resolve().parent
    state_dir = Path(args.state_dir) if args.state_dir else repo_dir / "state"

    if not os.environ.get("OPENROUTER_API_KEY"):
        print(
            "OPENROUTER_API_KEY belum diatur. Export dulu, contoh:\n"
            '  export OPENROUTER_API_KEY="sk-or-v1-..."\n'
            "Model gratis bisa dipakai dengan kredit $0.",
            file=sys.stderr,
        )
        return 2

    config_path = ensure_config(repo_dir)
    agent = build_agent(state_dir, config_path, args.model)

    t0 = time.time()
    print(f"[bounty-scout] mulai — model {args.model}, sesi {SESSION_ID}")
    result = agent.run_stream(
        "Cek bounty resmi baru di make.fun dan tulis brief Bahasa Indonesianya.",
        session_id=SESSION_ID,
        timeout_seconds=args.timeout,
        approval_callback=approve_save_only,
        on_delta=_print_delta,
    )
    print(f"[bounty-scout] selesai dalam {time.time() - t0:.0f} detik")
    print("--- brief ---")
    print(result.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
