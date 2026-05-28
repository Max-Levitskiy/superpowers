# Using Superpowers Extensions

Superpowers extensions let you augment the default skills without forking them.
An extension can:

- Replace where plans, specs, and tasks are stored (e.g. swap markdown files for
  an issue tracker like beads).
- Inject project-specific context (tech-stack hints, conventions, review
  checklist items, commit-message rules) into the right skill at the right
  moment.
- Insert extra steps at lifecycle events (e.g. run a knowledge-graph indexer
  after brainstorming).

## Enabling an extension

Create `.superpowers.yml` in the root of your repo:

```yaml
extensions:
  - name: beads
    source: github.com/example/superpowers-beads@v0.1.0
  - name: techstack
    source: ./.superpowers/local-techstack
```

For per-user defaults that apply across all your repos, create
`~/.superpowers/config.yml` with the same shape. If both files reference an
extension by the same `name`, the repo's `.superpowers.yml` wins.

### Source forms

- `github.com/<owner>/<repo>[@<ref>]` — cloned and cached under
  `~/.superpowers/cache/`. Pinned refs (tags, commit SHAs) are immutable;
  branch refs are refetched once per session.
- Absolute or `~`-prefixed path — used directly.
- Relative path — resolved relative to the config file that declared it.

### Required CLI binaries

Each extension declares the binaries it depends on (e.g. `bd` for beads). If a
binary is missing on PATH, the loader logs a warning and skips that extension.
Other extensions continue to load.

## What happens at session start

1. The session-start hook reads `~/.superpowers/config.yml` and
   `<repo>/.superpowers.yml`.
2. Each declared extension is resolved, validated, and recorded.
3. The loader composes `<repo>/.superpowers/EXTENSIONS.md` listing every active
   adapter, hook, and injection point along with the inlined instructions for
   each.
4. The `using-superpowers` bootstrap reads `EXTENSIONS.md` and treats its
   content as authoritative overrides for default skill behavior.

`.superpowers/EXTENSIONS.md` and `.superpowers/cache/` are generated and should
be gitignored (the superpowers repo's own `.gitignore` already excludes them).

## Disabling an extension

Remove the entry from `.superpowers.yml` (or `~/.superpowers/config.yml`). With
no configured extensions, superpowers behavior is byte-identical to the default.

## Writing your own extension

See `extensions/README.md` in the superpowers repo for the author guide.
