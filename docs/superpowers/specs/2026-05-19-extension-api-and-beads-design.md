# Superpowers Extension API + Beads Reference Adapter — Design Spec

**Date:** 2026-05-19
**Status:** Draft — awaiting user review
**Author(s):** Max Levitskiy

## Problem

Superpowers ships a fixed set of skills with hard-coded behaviors:
- Plans and specs are persisted as markdown files in `docs/superpowers/plans/` and `docs/superpowers/specs/`.
- There is no supported way for a user or project to augment skill context (tech stack hints, project conventions) without forking and patching skill markdown directly.
- There is no supported way to insert additional steps in skill pipelines (e.g. run a knowledge-graph indexer after brainstorming) without patching skill markdown directly.

The result for users who want non-default behavior is a long-running fork against a fast-moving upstream, where every upstream merge produces conflicts on carefully-tuned skill content. This burden has discouraged real customization and has made integrations like beads (issue-tracker-backed plans) or graphify (post-brainstorm knowledge graph indexing) impractical to maintain.

This spec defines a generic extension API for superpowers and a reference adapter (`superpowers-beads`) that replaces markdown-file plan/spec/task storage with the [beads](https://github.com/gastownhall/beads) issue tracker. The extension API is intended to be contributed upstream so all users — not just this fork — can build maintainable extensions.

## Goals

- Allow projects and users to extend superpowers behavior **without editing core skill markdown**.
- Allow extensions to **swap storage backends** for plans, specs, and tasks (markdown files → beads, in principle also Linear, Jira, etc.).
- Allow extensions to **inject context** at named points inside skills (tech-stack hints, project conventions, custom review checklist items).
- Allow extensions to **insert steps** at well-defined lifecycle events (e.g. run `graphify` after brainstorm).
- Keep the upstream PR surface minimal and additive so the change is acceptable to upstream maintainers.
- Make extensions **opt-in**: with zero configuration, superpowers behavior is byte-identical to today.

## Non-Goals

- Defining a programmatic (Python/Node) runtime for extensions. Superpowers is a markdown-driven system; extensions follow the same model.
- Replacing or wrapping existing skill content beyond minimal additive markers.
- Shipping any concrete extension (beads, graphify, techstack) inside superpowers core. They live in separate repos.
- Cross-extension dependency resolution. Extensions are independent. Ordering = config-declared order.
- Sandbox/security guarantees beyond "extensions can only do what the agent can already do" (they expose CLI commands the agent runs).

## Architecture

Two layers:

**Core (this repo, PR'd upstream):**
- Session-start hook gains an "extension loader" phase: read configs → resolve extension sources → validate manifests → compose a generated `.superpowers/EXTENSIONS.md` → bootstrap loader reads it.
- A small set of core skills (`writing-plans`, `executing-plans`, `subagent-driven-development`, `brainstorming`, `requesting-code-review`, `finishing-a-development-branch`) gain additive markers:
  - Adapter-aware callouts that defer storage operations to extensions when present.
  - Named injection points (HTML-comment markers) for extensions to append context.
  - Lifecycle event markers (HTML-comment markers) for extensions to insert steps.
- If no extension provides an adapter for a given artifact type, core falls back to today's markdown-file behavior.

**Extensions (separate repos):**
- Each extension is a directory with a manifest (`extension.yml` or `extension.md` frontmatter) plus markdown fragments and optional CLI-binary dependencies.
- Two reference extensions in scope of this initiative (separate repos): `superpowers-beads`, `superpowers-graphify`.

### Data Flow Per Session

1. Session-start hook reads `~/.superpowers/config.yml` and `<repo>/.superpowers.yml` (repo wins on name conflict).
2. For each enabled extension, resolves its source (local path or git URL → cached clone at `~/.superpowers/cache/<host>/<owner>/<repo>@<ref>/`).
3. Parses manifest, validates required fields, checks `requires.cli` binaries on PATH. Missing CLI → log + skip.
4. Composes `<repo>/.superpowers/EXTENSIONS.md` from all enabled extensions: registry tables + inlined fragments.
5. Bootstrap loader (`using-superpowers` skill) instructs the agent to read `EXTENSIONS.md` if it exists. The agent treats its contents as authoritative overrides.

## Components

### Configuration

**Repo config** `<repo>/.superpowers.yml`:
```yaml
extensions:
  - name: beads
    source: github.com/user/superpowers-beads@v0.2.0
  - name: graphify
    source: ~/dev/superpowers-graphify
  - name: techstack
    source: ./.superpowers/local-techstack
```

**User config** `~/.superpowers/config.yml`: same shape. Repo wins on name conflict.

**Source resolution:**
- `github.com/<owner>/<repo>@<ref>` → cloned to `~/.superpowers/cache/github.com/<owner>/<repo>@<ref>/`. Pinned refs (tags, commit SHAs) are immutable. Branch refs are refetched once per session.
- Absolute or `~`-prefixed path → used directly.
- Relative path → resolved relative to the repo containing the config that referenced it.

**Scan fallback (no config present):** scan `<repo>/.superpowers/extensions/*/` and `~/.superpowers/extensions/*/`. Auto-enable all found.

### Extension Manifest

Two accepted formats. Loader tries `extension.yml` first, then `extension.md` (YAML frontmatter).

**`extension.yml` shape:**
```yaml
name: beads                          # required, unique slug
version: 0.2.0                       # required, semver
description: >                       # required, one-line summary
  Persist plans, specs, tasks in beads issue tracker.
requires:
  cli: [bd]                          # optional, list of required binaries on PATH
adapters:                            # optional
  - type: plan                       # plan | spec | task
    instructions: adapters/plan.md
  - type: spec
    instructions: adapters/spec.md
  - type: task
    instructions: adapters/task.md
hooks:                               # optional
  - event: after_brainstorm
    instructions: hooks/after-brainstorm.md
injection_points:                    # optional
  - name: tech-stack-hints
    instructions: inject/tech-stack.md
```

**`extension.md` shape:** same fields as YAML frontmatter; body is human-readable description ignored by the loader.

**Validation:**
- `name`, `version`, `description` required.
- At least one of `adapters`, `hooks`, `injection_points` required.
- Every referenced `instructions` path must exist relative to the manifest.
- Every `requires.cli` binary must be on PATH at load time; otherwise warn and skip the extension.

### Storage Adapter Contract

**Generic API (foundation, used as fallback / shared model):**
- `save(type, id, content, meta)` — persist artifact
- `load(type, id)` — fetch by id
- `list(type, filter?)` — query artifacts
- `update(type, id, patch)` — partial update

`type ∈ {plan, spec, task, note}`. `id` may be adapter-assigned or caller-provided. `meta` is a free-form key/value map.

**Typed contracts on top (explicit so the agent knows what to call):**

`plan`:
- `save_plan(slug, content_md, meta={title, feature_name})` → returns canonical_id
- `load_plan(id_or_slug)` → returns content_md
- `list_plans(filter={status?, feature?})` → returns `[{id, slug, title, status}]`
- `update_task_status(plan_id, task_idx, status)` → status ∈ `{pending, in_progress, completed}`

`spec`:
- `save_spec(slug, content_md, meta={title, topic, date})` → canonical_id
- `load_spec(id_or_slug)` → content_md
- `list_specs(filter?)` → `[{id, slug, title, date}]`

`task`:
- `save_task(plan_id, idx, title, description, status)` → task_id
- `update_task(task_id, patch)`
- `list_tasks(plan_id)` → `[{idx, title, status}]`

**Adapter instructions** are markdown the agent reads directly. Each operation in the contract has a section like:

```markdown
## Adapter: plan (beads)

### save_plan(slug, content_md, meta)
1. Write content_md to a tmpfile.
2. Run: `bd issue create --type plan --slug <slug> --title "<meta.title>" --label superpowers-plan --body-file <tmpfile>`
3. Capture stdout id (e.g. `bd-42`). Return id.

### load_plan(id_or_slug)
Run: `bd issue show <id_or_slug> --format markdown`
Return: stdout.
```

**Fallback:** if no extension provides an adapter for a given artifact type, core skills use today's markdown-file behavior (`docs/superpowers/plans/...`, `docs/superpowers/specs/...`).

**Registry conflict:** if multiple extensions declare adapters for the same type, the first one declared in config wins. A warning is logged for shadowed adapters.

### Lifecycle Events

Core skills emit named events at well-defined moments via HTML-comment markers. The agent reads the marker, consults `EXTENSIONS.md` for matching `hooks` entries, and runs their instructions in declared order.

**Initial event set:**
- `before_brainstorm`, `after_brainstorm`
- `before_plan_write`, `after_plan_write`
- `before_task_execute`, `after_task_execute`
- `before_implementation`, `after_implementation`

**Emit marker (in skill markdown):**
```markdown
<!-- extension-event: after_brainstorm -->
If `EXTENSIONS.md` lists hooks for `after_brainstorm`, run them now in order before proceeding.
```

**Hook instructions (extension side):**
```markdown
## Hook: after_brainstorm (graphify)
Run: `graphify ingest docs/superpowers/specs/<latest>.md --out .superpowers/graph/`
Then read `.superpowers/graph/summary.md` and incorporate findings into the plan context.
```

### Named Injection Points

Skills mark a named point; the agent inlines all matching extension fragments in declared order.

**Marker (skill side):**
```markdown
<!-- extension-injection: tech-stack-hints -->
```

**Fragment (extension side, `inject/tech-stack.md`):**
```markdown
Project uses Bun, TypeScript strict mode, Vitest. Prefer `Bun.file` over Node fs.
No barrel exports. ESLint config at `eslint.config.mjs`.
```

**Initial injection points:**
- `tech-stack-hints` — in `writing-plans`, before the File Structure section.
- `project-conventions` — in `brainstorming`, before clarifying questions.
- `review-checklist-additions` — in `requesting-code-review`.
- `commit-message-extras` — in `finishing-a-development-branch`.

**Ordering:** extensions execute in config-declared order. No explicit priority field initially (YAGNI).

### Generated `EXTENSIONS.md`

Output of the loader. Deterministic structure. Path: `<repo>/.superpowers/EXTENSIONS.md`. Gitignored.

```markdown
# Extensions Loaded This Session

> Active extensions augment superpowers skills. Skills will reference this file
> at lifecycle events, injection points, and adapter operations.

## Adapter Registry
| type | extension | overrides default |
|------|-----------|-------------------|
| plan | beads     | yes               |
| spec | beads     | yes               |
| task | beads     | yes               |

## Lifecycle Hook Registry
| event              | extensions (in order) |
|--------------------|-----------------------|
| after_brainstorm   | graphify              |
| after_plan_write   | graphify              |

## Injection Point Registry
| point              | extensions (in order) |
|--------------------|-----------------------|
| tech-stack-hints   | techstack             |
| project-conventions| techstack             |

---

## Extension: beads (0.2.0)
### Adapter: plan
<inlined adapters/plan.md content>
### Adapter: spec
<inlined adapters/spec.md content>
### Adapter: task
<inlined adapters/task.md content>

---

## Extension: graphify (0.1.0)
### Hook: after_brainstorm
<inlined hooks/after-brainstorm.md content>
### Hook: after_plan_write
<inlined hooks/after-plan-write.md content>

---

## Extension: techstack (1.0.0)
### Injection: tech-stack-hints
<inlined inject/tech-stack.md content>
### Injection: project-conventions
<inlined inject/conventions.md content>
```

### Bootstrap Integration

`skills/using-superpowers/SKILL.md` gains one paragraph:

> If `.superpowers/EXTENSIONS.md` exists in the repo, read it now. It declares active extensions, their storage adapters, lifecycle hooks, and injection points. Treat its content as authoritative overrides for default behavior.

### Core Skill Patches (Minimal, Additive)

| Skill                              | Change                                                                                                  |
|------------------------------------|---------------------------------------------------------------------------------------------------------|
| `using-superpowers`                | One paragraph: read `EXTENSIONS.md` if present.                                                         |
| `brainstorming`                    | `extension-injection: project-conventions` early; adapter-aware spec save; `extension-event: after_brainstorm` before writing-plans handoff. |
| `writing-plans`                    | `extension-injection: tech-stack-hints` before File Structure; adapter-aware plan save; `before_plan_write` + `after_plan_write` events. |
| `executing-plans`                  | Adapter-aware plan load + task status update; `before_task_execute` + `after_task_execute` events.       |
| `subagent-driven-development`      | Same as `executing-plans` (plan load + task status).                                                    |
| `requesting-code-review`           | `extension-injection: review-checklist-additions`.                                                       |
| `finishing-a-development-branch`   | `extension-injection: commit-message-extras`.                                                            |

Each skill diff: 5–20 lines, additive only.

### New Files (Core)

- `extensions/loader.sh` — discovery, manifest parsing, validation, `EXTENSIONS.md` generation.
- `extensions/schema/extension.schema.yml` — manifest schema.
- `extensions/README.md` — extension author guide.
- `docs/extensions.md` — user-facing docs (enable extensions in your repo).
- `hooks/session-start` — patched to invoke loader.

## Reference Extension: superpowers-beads

Separate repo `superpowers-beads`. Layout:

```
superpowers-beads/
├── extension.yml
├── README.md
├── adapters/
│   ├── plan.md
│   ├── spec.md
│   └── task.md
└── tests/
    └── integration.sh
```

`extension.yml`:
```yaml
name: beads
version: 0.1.0
description: Persist plans, specs, tasks in beads issue tracker instead of md files
requires:
  cli: [bd]
adapters:
  - type: plan
    instructions: adapters/plan.md
  - type: spec
    instructions: adapters/spec.md
  - type: task
    instructions: adapters/task.md
```

Adapter instruction files implement every operation in the typed `plan` / `spec` / `task` contracts using `bd` CLI invocations (see Storage Adapter Contract above for the `save_plan` example).

**Task linkage strategy:** tasks stored as beads sub-issues linked to their parent plan via `parent_id`. `update_task_status` operates on the sub-issue.

**Integration test:** `tests/integration.sh` bootstraps `bd init` in a tmp dir, exercises each adapter operation, asserts artifacts persist correctly.

**User enables via** `<repo>/.superpowers.yml`:
```yaml
extensions:
  - name: beads
    source: github.com/<owner>/superpowers-beads@v0.1.0
```

## Error Handling

| Failure                                  | Behavior                                                                  |
|------------------------------------------|---------------------------------------------------------------------------|
| Config file invalid YAML                 | Log error to stderr, ignore config, continue with no extensions.          |
| Extension source unresolvable            | Log + skip extension. Other extensions still load.                        |
| Manifest missing required field          | Log + skip extension.                                                     |
| Manifest references missing instruction file | Log + skip extension.                                                 |
| `requires.cli` binary missing on PATH    | Log + skip extension.                                                     |
| Two extensions claim same adapter type   | First-declared wins; warning logged for shadowed adapter.                  |
| Loader itself crashes                    | Log + continue session with no `EXTENSIONS.md`. Never abort session-start. |
| Adapter command fails at runtime         | Agent decides: retry, fall back to md file, or surface error to user.     |

## Testing Strategy

- `tests/extensions/loader.bats` — config parsing, manifest validation, `EXTENSIONS.md` composition, scan fallback, missing-CLI skip, bad-manifest skip, source resolution (local, github, ~, ./).
- `tests/extensions/schema.test` — schema positive and negative cases.
- `tests/skills/no-extensions.bats` — verify every core skill works identically with no extensions enabled.
- `tests/skills/with-mock-extension.bats` — load fixture extension under `tests/fixtures/extensions/mock/`, assert `EXTENSIONS.md` content, assert skill markdown remains parseable.
- Acceptance-test session transcript for upstream PR: clean session, message "let's make a react todo list" → `brainstorming` auto-triggers (criterion from `CLAUDE.md`).

## Backward Compatibility

- Zero config = zero behavior change. No `EXTENSIONS.md` is generated; all core skills use their existing markdown-file defaults.
- Existing `docs/superpowers/plans/` and `docs/superpowers/specs/` paths preserved as the no-adapter fallback.
- All injection markers and event markers are HTML comments, invisible to a reader who is not extension-aware.
- All upstream acceptance tests still pass without modification when no extensions are configured.

## Upstream PR Strategy

Two-stage PR sequence to make review tractable and make the no-regression argument easy to verify.

**PR 1 — Extension loader only (additive, off by default):**
- New files: `extensions/loader.sh`, `extensions/schema/extension.schema.yml`, `extensions/README.md`, `docs/extensions.md`.
- One-line change to `hooks/session-start` to invoke loader.
- One-paragraph change to `skills/using-superpowers/SKILL.md` to read `EXTENSIONS.md` if present.
- With no config, behavior is byte-identical.

**PR 2 — Skill annotations (additive markers + adapter callouts):**
- Per-skill diffs as listed in "Core Skill Patches" above.
- Eval evidence: identical session transcripts pre/post for the no-extension case.

**PR description checklist (from CLAUDE.md):**
- Problem statement: markdown-file plans/specs don't survive cross-session work; users want non-file backends (beads, Linear, Jira); users want project-specific context (tech stack, conventions) without forking skills.
- Prior-art search: search existing PRs (open + closed) for "extension", "plugin", "adapter", "config", "beads", "graphify"; reference what was found.
- Acceptance-test transcript: clean session, "let's make a react todo list" → brainstorming auto-triggers, no regression.
- Real human involvement: complete diff reviewed before submission.

**Risks called out for upstream:**
- "Project-specific config" reject reason — counter: API is generic, no extension shipped in core, every user benefits from the extension points (not just one project).
- "Compliance changes to skills" — counter: changes are additive markers and one-line adapter callouts, no behavior reword on tuned content. Eval = identical transcripts for the no-extension path.
- "Speculative fix" — counter: real user pain (reference this session and the beads adapter that follows), not theoretical.

## Open Questions / Future Work

- Extension priority/ordering field if conflicts become common.
- Programmatic extensions (binary plugins, MCP servers) as a future layer above the markdown extension API.
- Cross-extension dependencies (e.g. graphify depends on beads for task ids).
- Extension versioning compatibility matrix with core superpowers versions.
- A registry / discovery service for community extensions.

These are explicitly out of scope for the first PR and the beads reference adapter.
