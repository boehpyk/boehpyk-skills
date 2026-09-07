---
name: php-memory-audit
description: Audits a PHP codebase (Symfony/Doctrine or Laravel/Eloquent) for the patterns that cause memory exhaustion and OOM crashes in production - full entity hydration, identity maps never cleared in loops, N+1 lazy loads, unescaped LIKE wildcards that let a query parameter match every row, uncached per-request queries, flush() inside Doctrine post-events, and whole files buffered into strings. Produces a prioritized findings report, not edits. Use this skill whenever the user mentions memory exhaustion, "allowed memory size exhausted", OOM, max_children, workers dying, containers crashing or restarting, a slow or heavy endpoint, high memory usage in PHP-FPM or a queue worker, or asks for a performance, hydration, N+1, or pre-launch load review of PHP code - and also when they just ask "why does my Symfony/Laravel app keep crashing" without naming memory at all.
---

# PHP memory audit

Production PHP rarely dies of a classic leak. It dies of **fat requests**: a
handful of requests or one loop iteration each holding hundreds of megabytes,
arriving at the same time, filling every worker. The fix is almost never "raise
the limit". It is finding the few places where the code loads far more into
memory than it uses.

This skill finds those places and reports them. It does not edit code unless
the user asks afterwards.

## The frame that makes the findings ranked correctly

A memory finding is not interesting because of how much memory it uses. It is
interesting because of **memory cost × how often it runs × who can trigger it**.

| Trigger | Weight | Why |
|---|---|---|
| Anonymous HTTP request, result size influenced by user input | Critical | This is a denial of service primitive, not a bug. One GET, no botnet. |
| Route crawlers hammer (`/sitemap.xml`, feeds, A-Z indexes) | Critical | Bots hit it in parallel and take every worker at once. |
| Every page render (Twig globals, middleware, event subscribers) | High | Small waste × all traffic is a big number, and it stacks with everything else. |
| Long-running command, queue job, cron | High | Unbounded loops grow linearly and always eventually cross the limit. |
| Admin-only or rarely called path | Low | Real, but it will not wake you up at night. |

Keep this in the report. A ranked list of five findings a person will actually
fix beats forty grep hits nobody reads.

## Workflow

### 1. Get the numbers first

Before reading any application code, find the budget. Without it you cannot say
whether a 300 MB request is fine or fatal.

```bash
grep -rn "memory_limit" --include="*.ini" --include="*.conf" --include="Dockerfile*" .
grep -rn "pm.max_children\|pm = \|pm.max_requests" --include="*.conf" .
grep -rn "restart:\|--memory=\|--max-jobs\|deploy:" docker-compose*.y*ml 2>/dev/null
```

Report the ceiling as a sentence: *"512 MB per worker × 5 workers = 2.5 GB before
the pool is full."* Then note two things that are separate bugs from the code:

- **No restart policy** on the app or worker container. A crash is a bug. A crash
  that stays down until someone wakes up is an incident. `restart: unless-stopped`
  and a healthcheck are the difference.
- **No memory instrumentation.** If nothing logs peak memory per request, the team
  is diagnosing blind. Recommend a kernel event subscriber (Symfony) or middleware
  (Laravel) that logs when `memory_get_peak_usage(true)` crosses ~75% of the limit,
  with the route name. That single change turns "the site is slow sometimes" into
  a list of guilty routes.

### 2. Detect the framework, then sweep for candidates

```bash
bash <skill-dir>/scripts/scan.sh <project-root>
```

The script auto-detects Doctrine vs Eloquent from `composer.json` and prints
grouped candidate hits. It is deliberately noisy: grep cannot tell a 20-row
lookup from a 200,000-row one. Its job is to shrink the search space from the
whole repo to a few dozen lines worth reading.

If the script is unavailable, the greps are listed in the reference files and
can be run by hand.

### 3. Verify every candidate by reading it

This is the step that separates a useful report from a linter. For each
candidate, open the file and answer three questions:

1. **How many rows can this return?** Is there a `LIMIT` / `setMaxResults` /
   `paginate`? Is the table one that grows forever (articles, logs, orders) or one
   that stays small (countries, roles)? An unbounded query over a table capped at
   40 rows is not a finding.
2. **How much of each row is actually used?** If the code touches three fields and
   the query hydrates whole entities, that is the finding. Doctrine entities cost
   roughly 3× the raw row size once the identity map and unit of work are counted.
3. **Who calls it, and how often?** Trace up to the route, command or job. This is
   what fills in the severity column from the table above.

Drop anything that fails all three. Reporting noise trains people to ignore the
report.

### 4. Read the pattern reference for the stack in play

- **Symfony / Doctrine** → `references/doctrine.md`
- **Laravel / Eloquent** → `references/eloquent.md`

Each file has the pattern, why it explodes, the fix with code, and how to tell a
real hit from a false positive. Read the one that matches; skip the other.

### 5. Write the report

Use this structure. It is ordered so a reader can stop after the first section
and still know what to do on Monday.

```markdown
# Memory audit: <project>

## The budget
<limit per worker × workers = ceiling. Restart policy: yes/no. Instrumentation: yes/no.>

## Findings

### 1. <One line naming the pattern and the place> — Critical
**Where:** `path/to/File.php:120`
**Triggered by:** <route / command / job, and who can call it>
**What happens:** <the mechanism, in two or three sentences. Row counts if you can get them.>
**Fix:**
```php
// before
...
// after
...
```

### 2. ...

## Not findings (checked, fine)
<Short list of things that looked suspicious in grep but are bounded. This tells
the reader the audit was actually done and saves them re-checking.>

## Suggested guardrails
<The instrumentation, the restart policy, the CI grep - whatever is missing.>
```

Severity uses the trigger table: **Critical** for anything anonymous, attacker
influenced, or crawler facing; **High** for every-request and unbounded loops;
**Medium** for heavy but authenticated or infrequent; **Low** for the rest.

### 6. Offer the guardrail, not just the fix

A report that gets acted on once and forgotten is worth less than a check that
runs forever. Close by offering to add `scripts/scan.sh` (or the greps that
mattered) to CI, so the next instance of the pattern shows up in a pull request
instead of in the logs at 3 a.m.

## Things worth saying out loud in the report

These are the conclusions people consistently get wrong, and stating them plainly
is often the most valuable part of the audit:

- **`max_children` reached does not mean you need more children.** It means
  requests are not finishing. Raising it multiplies the memory demand and turns a
  crash into swap death.
- **Fatal errors in different files each time means it is not a leak.** A real leak
  dies in the same place. Randomness means memory was already gone and the fatal
  error just picked whichever allocation came next.
- **Parameter binding does not escape LIKE wildcards.** `setParameter` stops SQL
  injection and does nothing about `%` and `_` inside the bound value. Escaping for
  LIKE is a separate step, and forgetting it hands an anonymous caller a query that
  matches every row.
- **When result set size is attacker influenced, a row limit is a security control**,
  not a performance tweak. Say this in the report when you find one. It changes who
  prioritizes the fix.
