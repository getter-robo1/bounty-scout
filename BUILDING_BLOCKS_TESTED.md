# Building Blocks Tested

What Bounty Scout used from OpenMinion 0.1.25, what worked, and what did not.
Tested 8 Dec 2026 on Python 3.12.3, model
`nvidia/nemotron-3-ultra-550b-a55b:free` via OpenRouter (free tier, $0 credits).

## Used and working

- **`Agent` (Python API)** — `Agent(instructions, tools, config_path,
  agent_id, model, name)` + `run_stream(..., session_id, timeout_seconds,
  approval_callback, on_delta)`. Three live turns verified end to end.
- **`@tool` decorator** — two tools. `check_new_bounties` declared
  `min_scope="READ_ONLY", idempotent=True` runs without confirmation;
  `save_brief` (default `WRITE_SAFE`) asks for confirmation, resolved by the
  `approval_callback` (`Callable[[tool_name, args, approval_id], bool]`).
- **OpenRouter provider preset** — base `https://openrouter.ai/api/v1`,
  key from the `OPENROUTER_API_KEY` env var, model set in
  `providers.openrouter.model`. Free models work with $0 purchased credits.
- **Sessions** — `session_id="bounty-scout"` accepted; state persists in
  `.openminion/state/openminion.db`. Repeat runs reuse the same session.
- **`run_stream` / `on_delta`** — progress events stream during the turn
  (`PhaseStatus`: analyzing → working → executing → evaluating_completion →
  completed; `llm_call_count` / `llm_call_limit` visible).
- **Config file** — `openminion config init` creates `.openminion/agents.json`;
  provider + model overridden in JSON. First run of `bounty_scout.py` copies
  the shipped example config.
- **Loop guard** — repeated identical tool calls are detected and the turn is
  stopped with `[act] repeated identical tool calls detected without reaching
  a final answer.` (Hit once, see below.)

## Found while building (all reproduced)

1. **Freshness verifier refuses time-sensitive answers unless the tool
   returns a dict with a dated-evidence key.** The request "cek bounty baru"
   is classified time-sensitive with `require_exact_date`. The verifier
   (`modules/brain/runtime/verification/policy.py`) looks for one of
   `current_datetime | date | evidence_date | observed_at | published_at |
   query_time | retrieved_at | utc` inside the tool result. My first
   `check_new_bounties` returned a **JSON string** — the keys were hidden
   inside the string, so the verifier replaced the final answer with
   *"I couldn't provide a grounded current other answer because Missing
   exact-date evidence…"* even though the brief had already been written
   correctly to disk. Returning a **dict** with `retrieved_at` + `date`
   fixed it. (Two live runs to diagnose; the fix is in the shipped code.)
2. **Default tool classification surprises authors of pure functions.**
   A `@tool` with no `min_scope` is `WRITE_SAFE` with unknown reversibility,
   so the default policy asks for confirmation before running it — even for a
   pure function like multiply. Declaring `min_scope="READ_ONLY"` fixes it
   for lookups. The decorator docstring explains this, but the first-run
   confirmation prompt gives no hint.
3. **`NO_PROXY` from the VM breaks the SDK's HTTP client.** The machine's
   default `NO_PROXY` list contains bracketed IPv6 entries (`[::1]`,
   `[fd8b:...]`); OpenMinion's httpx client fails with
   `InvalidURL: Invalid port: ':1]'`. Workaround: run with
   `NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1`
   (applied inside `bounty_scout.py`).
4. **urllib `IncompleteRead` on large chunked responses through the proxy.**
   `GET https://make.fun/api/competitions?status=open` failed twice in a row
   with `IncompleteRead` (102 kB read). The first live run looped on the
   failing tool call until the loop guard stopped it. Fixed in the agent:
   retry urllib twice, then fall back to `curl` (3 attempts). Not an
   OpenMinion bug, but the environment every builder on this kind of VM hits.
5. **Harmless-looking context warnings on every run:**
   `WARNING openminion.modules.context.service: context selection credit
   failed id=mem_...: record not found: mem_...` (3× per run). Does not
   block anything, but on a fresh install it reads like a real failure.
6. **Free-model turn latency and context size.** A 2-tool turn took 53–91 s
   (5 LLM calls in the worst run). One `DECIDE` call carried 22,750 input
   tokens — the context the runtime assembles is heavy for a small task.

## Not tested

- Cortensor Portal / Gemma4 (access not available; optional per the rules).
- Multi-agent handoffs / subagents, memory bundles, daemon mode, MCP tools.
- Paid models (no credits; free tier only).
