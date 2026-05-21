# Extension Manifest Schema

Extensions provide either `extension.yml` or `extension.md` (with YAML frontmatter). Loader tries `extension.yml` first, falls back to `extension.md` frontmatter.

## Fields

| Field         | Required | Type       | Description                                                              |
|---------------|----------|------------|--------------------------------------------------------------------------|
| `name`        | yes      | string     | Unique slug. Lowercase, hyphens allowed. Must match `^[a-z][a-z0-9-]*$`.  |
| `version`     | yes      | string     | Semantic version (e.g. `0.1.0`).                                          |
| `description` | yes      | string     | One-line summary.                                                         |
| `requires`    | no       | object     | `{cli: [string]}` — binaries that must be on PATH.                        |
| `adapters`    | no       | list       | Each: `{type: plan|spec|task, instructions: path}`.                        |
| `hooks`       | no       | list       | Each: `{event: string, instructions: path}`.                              |
| `injection_points` | no  | list       | Each: `{name: string, instructions: path}`.                                |

At least one of `adapters`, `hooks`, or `injection_points` is required.

All `instructions` paths are resolved relative to the manifest file. Every referenced file must exist.

## Lifecycle Events (recognized)

- `before_brainstorm`, `after_brainstorm`
- `before_plan_write`, `after_plan_write`
- `before_task_execute`, `after_task_execute`
- `before_implementation`, `after_implementation`

Hooks subscribing to other event names are allowed but will only fire if some skill emits them.

## Example

```yaml
name: example
version: 0.1.0
description: Example extension
requires:
  cli: [example-cli]
adapters:
  - type: plan
    instructions: adapters/plan.md
hooks:
  - event: after_brainstorm
    instructions: hooks/after-brainstorm.md
injection_points:
  - name: tech-stack-hints
    instructions: inject/tech-stack.md
```
