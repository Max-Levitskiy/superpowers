## Adapter: plan (mock)

This is a test fixture. Operations write to and read from
`/tmp/superpowers-mock-plans/<slug>.md`.

### save_plan(slug, content_md, meta)
1. `mkdir -p /tmp/superpowers-mock-plans`
2. Write `content_md` to `/tmp/superpowers-mock-plans/<slug>.md`.
3. Return the literal id `mock-<slug>`.

### load_plan(id_or_slug)
Strip a leading `mock-` if present, then read
`/tmp/superpowers-mock-plans/<slug>.md` and return its contents.

### list_plans(filter)
List files under `/tmp/superpowers-mock-plans/` and return them as
`{id: "mock-<slug>", slug, title: <first markdown heading>}`.

### update_task_status(plan_id, task_idx, status)
Edit the plan file: locate the `task_idx`-th `- [ ]` or `- [x]` checkbox and
update it. `status="in_progress"` uses `- [~]`; `status="completed"` uses `- [x]`;
`status="pending"` uses `- [ ]`.
