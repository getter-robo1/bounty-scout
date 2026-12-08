# What We Learned

Actionable product feedback for OpenMinion, from building Bounty Scout
(OpenMinion 0.1.25, 8 Dec 2026). Ordered by impact on a new builder.

1. **Parse JSON-string tool outputs in the freshness verifier — or say so in
   the docs.** A tool that returns a JSON string is the most natural thing a
   Python author writes, and the verifier silently treats it as having no
   dated evidence, then replaces a correct final answer with a refusal. Either
   parse JSON strings when scanning for evidence keys, or document that
   time-sensitive tools must return dicts.
2. **Hint the fix inside the confirmation prompt.** When the default policy
   stops a pure-function tool for confirmation, the prompt could add one
   line: "Tip: declare min_scope='READ_ONLY' for side-effect-free lookups."
   That turns a confusing first-run stop into a one-line fix.
3. **Sanitize `NO_PROXY` (or fail with a clear message).** Bracketed IPv6
   entries in `NO_PROXY` are common on cloud VMs, and the resulting
   `InvalidURL: Invalid port: ':1]'` does not point at the cause. Dropping
   malformed entries at startup would save every builder on such a VM an
   hour of debugging.
4. **Name the failing tool in the loop-guard message.** "[act] repeated
   identical tool calls detected" is good protection, but when the loop is
   caused by a tool that keeps raising (our `IncompleteRead`), the message
   should include the tool name and the last error so the author can fix the
   tool instead of the model.
5. **Ship a compact stream mode for demos and logs.** `run_stream` deltas
   are full `PhaseStatus` reprs (hundreds of characters per event). A
   built-in compact renderer (`[phase] executing (tool_call)`, one line per
   change) would make live demos and CI logs readable without custom code.
6. **Silence or explain the `mem_... record not found` context warning.**
   It fires on a fresh install, on every run, and looks like a failure. If it
   is expected on first use, say so once; if it is a real bug, the fresh
   install path is where to fix it.
7. **Document a free-model path for hackathon builders.** OpenRouter's free
   tier (`:free` models, $0 credits) works end to end with the `openrouter`
   preset. One paragraph + one example config would let builders without
   API budgets start immediately.
8. **A minimal `config init` would help.** The default `agents.json` is
   several hundred lines; a `--minimal` flag producing just the agent profile
   + provider would make the config legible for a first project.
