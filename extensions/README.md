# Authoring Superpowers Extensions

A superpowers extension is a directory containing a manifest (`extension.yml` or
`extension.md` with YAML frontmatter) plus one or more markdown fragments
describing storage adapters, lifecycle hooks, or injection points.

Extensions are pure-markdown overlays — they are not compiled and do not run
inside any runtime. The superpowers session-start hook reads them, composes a
single `.superpowers/EXTENSIONS.md` file in the consuming repo, and the
superpowers agent reads that file at session start. Adapter operations and hook
steps are markdown instructions the agent follows by invoking CLI tools (and
sometimes editing files) directly.

## Layout

```
your-extension/
├── extension.yml           # or extension.md with YAML frontmatter
├── README.md
├── adapters/
│   └── plan.md             # one file per adapter, type ∈ {plan, spec, task, note}
├── hooks/
│   └── after-brainstorm.md # one file per lifecycle hook
└── inject/
    └── tech-stack.md       # one file per injection point
```

## Manifest

See `extensions/schema/extension.schema.md` for the full schema. Minimum:

```yaml
name: my-extension
version: 0.1.0
description: One-line summary.
adapters:
  - type: plan
    instructions: adapters/plan.md
```

At least one of `adapters`, `hooks`, or `injection_points` is required.

## Storage Adapter Instructions

An adapter fragment is read verbatim into `EXTENSIONS.md`. Write it as if
explaining to a skilled engineer who knows the underlying CLI but does not
know your project. Document each operation in the typed contract for that
artifact type:

- `plan`: `save_plan`, `load_plan`, `list_plans`, `update_task_status`
- `spec`: `save_spec`, `load_spec`, `list_specs`
- `task`: `save_task`, `update_task`, `list_tasks`
- `note`: `save_note`, `load_note` (generic catch-all)

For each operation, document:

1. The exact CLI invocation, including all flags.
2. Inputs the operation expects (slug, content, meta).
3. Outputs the operation returns (id, content, list rows).
4. Any error paths the agent should handle.

## Lifecycle Hooks

Recognized events: `before_brainstorm`, `after_brainstorm`, `before_plan_write`,
`after_plan_write`, `before_task_execute`, `after_task_execute`,
`before_implementation`, `after_implementation`. A hook fragment describes
exactly what the agent should do at that point. Keep hooks side-effect-scoped
and idempotent where possible.

## Injection Points

Recognized initial points: `tech-stack-hints`, `project-conventions`,
`review-checklist-additions`, `commit-message-extras`. An injection fragment is
plain context — facts, rules, conventions — that gets inlined into a skill at
the marked location.

## Distribution

- Pin tags or commit SHAs for reproducibility (`source: github.com/owner/repo@v0.1.0`).
- Declare every required CLI binary in `requires.cli`. If any binary is missing
  on PATH at session start, the loader logs a warning and skips the extension —
  the session continues with default behavior.
- Treat each version as a published interface. Breaking changes go in major
  version bumps.
