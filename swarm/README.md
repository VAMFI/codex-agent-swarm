# Codex Agent Swarm — Codex plugin preview

Swarm routes one authorized task to the smallest useful native Codex team,
records handoffs on a local board, and requires independent verification of the
current work. Version **0.2.1**. Trivial and status-only work uses zero workers.
Additional agents consume quota; savings depend on the job and are not promised.

## Use it

Ask for the outcome and constraints; the coordinator chooses a useful split:

> Use Swarm to implement [task]. Preserve existing work, assign disjoint file
> ownership, and verify the final behavior with the existing acceptance checks.

> Use Swarm to research [question] with independent source checks. Stay read-only
> and distinguish current primary evidence from assumptions.

> Use Swarm to extract these records and check schema, missing fields, and source
> fidelity. Handle it directly if a team would add no useful verification.

For adaptive models, authorize selection explicitly:

> Use Swarm with adaptive model selection for this task. Choose from this host's
> advertised models and supported reasoning settings. Keep a bounded team and
> independent verification; report limitations and actual evidence.

An explicit model/reasoning pin takes precedence. Without adaptive authority or
usable model metadata, workers inherit current settings with stated uncertainty.
An unavailable pin blocks dispatch; Swarm never silently substitutes another model.

For status:

> Use Swarm Status to inspect the existing board at [absolute path].

Status inspection never spawns, resumes, messages, migrates, or changes a board.

## What it provides

- **Swarm:** task-specific evidence policies for coding, research, writing,
  planning, extraction, visual/computer use, and high-risk investigation.
- **Useful allocation:** dependency waves, distinct author/reader slots,
  compatible idle reuse, and a separate verifier started at handoff. Default
  cap four includes retained/idle agents and the reserved verifier.
- **Local board:** ordered SQLite messages, pagination, ownership checks,
  recorded handles/task states, native-state observations, and revision gates.
- **Routing helper:** deterministic JSON plans from explicit task facts and
  live capability/model metadata. It performs no dispatch or model switching.
- **Swarm Status:** read-only progress, blockers, evidence, and available live state.

The plugin supplies skills and Python helpers. Codex's native tools execute
agents and deliver messages. Board posts do not wake idle workers. There is no
autonomous scheduler, background monitor, automatic worktree provisioning,
or global agent configuration change.

## Local dashboard

On Codex Desktop with MCP Apps enabled, use **Swarm** in the sidebar to switch
between linked boards, or **+ → Swarm** in a conversation to see its board.
Ask “Show this thread’s Swarm board inline” for a card in the conversation.
The desktop host starts the plugin's Python stdio server. No HTTP listener,
browser URL, separate installation or network service is required.

Expand a team member to see evidence, filter the latest 25 messages by
participant under Activity, or check recorded ownership under Files. The
visible app refreshes every three seconds. The language button switches
between English and Chinese. The board records claims and timestamps.
An open board may have no running agents. Assigned means work was handed out.
Workers submit final reports with `result --handoff HANDLE` to request review.
Only the coordinator accepts evidence and closes the run after verification.
Check live native state and actual artifacts separately.

The coordinator links a new Desktop run by default unless you opt out.
To associate an older board, ask Swarm to link that exact board in its original
thread. The helper requires CODEX_THREAD_ID in the coordinator environment:

```sh
python skills/swarm/scripts/dashboard.py --link "/absolute/path/to/board.sqlite"
```

Linking stores the title and absolute path in
`$CODEX_HOME/swarm/boards/<thread-id>.json` (default `~/.codex/swarm/boards`).
A new link in a thread replaces its previous pointer. Remove that JSON file
to unlink without deleting the database. The global view can read linked
boards across projects. The thread and inline views require host-provided
thread metadata and never fall back to another thread. The server reads SQLite
in read-only mode. No agents are started or signaled by viewing a board.
Existing CLI and text-only workflows remain available without app support.

### Coordination and event history

The plan and ready queue show the latest coordinator snapshots. The Graph
tab replays up to 200 posts with directed message counts and short excerpts.
Select a connection to jump to its last post. Activity retains the latest
25 full messages. Recipients are board addresses, including broadcasts.

The optional SubagentStart and SubagentStop hooks record only IDs, event
state and time under `$CODEX_HOME/swarm/events/<run>/` for linked threads.
A worker can associate its own thread ID with a registered handle. Reassigning
work supersedes older events. A stop indicates an idle turn, never acceptance
or proof that all subprocesses exited. The Stop hook gives one nonblocking
reminder per board head for unresolved work. Review the hooks in Codex before
enabling them. No hook wakes workers, blocks user actions or changes SQLite.

See the [dispatch and identity instructions](skills/swarm/references/board.md).
The coordinator uses native tools to dispatch, check progress and resolve
stalls. The panel and `dashboard.py --check` show recorded signals even when
no separate monitor agent is available. Event files remain local. Remove the
corresponding run directory when discarding a link if desired.

## Requirements and local installation

Use local Codex with native spawn/message/wait tools, Python 3.9+ with SQLite,
and a writable local scratch directory shared by workers. No separate server
or API key is needed. Normal Codex permissions, access, and quota apply.

Keep `swarm/` with its accompanying `../.agents/plugins/marketplace.json` catalog.
The public repository uses marketplace `vamfi`; the earlier local evaluation used
`swarm-local`.
From that parent marketplace root, run the supported local installation flow:

```sh
codex plugin marketplace add "$PWD"
codex plugin add swarm@vamfi
```

These commands register the local source and install/enable the same plugin
identity, `swarm@vamfi`. For updates, edit this source and refresh/reinstall
through the host's supported flow; do not edit the installed cache. Check local
CLI help for update support. Refresh the desktop client if needed, without
restarting a busy session automatically. A plugin-only ZIP needs a local
marketplace catalog pointing its `swarm` entry to `./swarm`.

Historical evaluation: version 0.2.0 was installed and enabled on the evaluation Mac. Real native
workers exercised the installed skills and helpers; see [verification](VERIFICATION.md)
and [evaluation](EVALUATION.md) for exact checks and limitations. Installation
on another host still requires its supported local flow and capabilities.

Uninstall with `codex plugin remove swarm@vamfi`. Remove the marketplace
only if unused. Preserve task boards and workspaces until reviewed.

## Review, recovery, and limits

Material producer results advance the v2 work revision. A verifier captures the
revision before review; completion records that exact revision and `finish`
rejects stale approval. The board does not monitor/hash actual files or prove
that reported checks are true. Inspect real artifacts after final edits.

Existing v0.1 boards remain readable. A deliberate `migrate` command preserves
history, upgrades the local schema, and invalidates old verifier approvals.
Migration is never silent. V2 `observe` records evidenced native-state claims;
`rebind` requires expected-handle/inactivity evidence and preserves history.
Reconcile actual files and native state before replacing any writer.

Idle or interrupted agents may retain native slots. Interruption is not permanent
termination or proof that subprocesses stopped. Same-handle follow-up can resume
intentional work when supported; changing a worker model needs a new agent on
hosts without live switching. Cancellation preserves work and reports any
remaining activity or missing visibility.

Model capability/ranking labels are documented hypotheses, not measured cost or
quality guarantees. Runtime model identity may be unobservable; distinguish a
requested model from a confirmed identity. The router uses advertised IDs and
supported efforts, with task evidence deciding adequacy. Unsupported hosts degrade
honestly. No finite local evaluation proves all models, users, or jobs succeed.

Board access is local trust, not authentication or a permission sandbox. Ownership
claims do not restrict actual filesystem access; reconcile symlink/case aliases.
Do not store secrets or unnecessary private information on the board.

## Develop and inspect

```sh
python3 -m unittest discover -s tests -v
python3 skills/swarm/scripts/board.py --help
python3 skills/swarm/scripts/route.py < /actual/run/route-input.json
```

See [routing and examples](skills/swarm/references/routing.md),
[board commands](skills/swarm/references/board.md),
[native adapter](skills/swarm/references/native-tools.md), and
[release notes](CHANGELOG.md). Primary guidance:
[model selection](https://developers.openai.com/api/docs/guides/model-selection)
and [subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents).
Live host tool schemas take precedence over examples.
