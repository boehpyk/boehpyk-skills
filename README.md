# php-memory-audit

A [Claude Code](https://claude.com/claude-code) skill that audits a PHP codebase
for the patterns behind memory exhaustion and OOM crashes in production.

Production PHP rarely dies of a classic leak. It dies of **fat requests** — a
handful of requests, or one loop iteration, each holding hundreds of megabytes,
arriving at the same time and filling every worker. The fix is almost never
"raise the limit". It is finding the few places where the code loads far more
into memory than it uses.

This skill finds those places and reports them. It does not edit code unless you
ask afterwards.

## What it looks for

| Pattern | Why it explodes |
|---|---|
| Full entity hydration where three fields are used | Doctrine entities cost ~3× the raw row size once the identity map and unit of work are counted |
| Identity map never cleared in a loop | Memory grows linearly until the limit is crossed |
| N+1 lazy loads | One query becomes ten thousand, each hydrating an object |
| Unescaped `LIKE` wildcards | Parameter binding stops SQL injection and does nothing about `%` and `_` — an anonymous caller gets a query matching every row |
| Uncached per-request queries | Small waste × all traffic is a big number |
| `flush()` inside a Doctrine post-event | Re-entrant unit of work |
| Whole files buffered into strings | `file_get_contents` on something that grows |

Findings are ranked by **memory cost × how often it runs × who can trigger it** —
so anything anonymous, attacker-influenced, or crawler-facing lands at the top,
and an admin-only path lands at the bottom. The output is a short report someone
will actually act on, not forty grep hits nobody reads.

It also checks two things that are separate bugs from the code: whether the app
and worker containers have a restart policy, and whether anything logs peak
memory per request. Without the latter, "the site is slow sometimes" never
becomes a list of guilty routes.

## Stacks supported

- **Symfony / Doctrine**
- **Laravel / Eloquent**

The framework is auto-detected from `composer.json`.

## Install

As a plugin (recommended):

```
/plugin marketplace add boehpyk/php-memory-audit
/plugin install php-memory-audit
```

Or drop the skill in by hand:

```bash
git clone https://github.com/boehpyk/php-memory-audit.git
cp -r php-memory-audit/plugins/php-memory-audit/skills/php-memory-audit ~/.claude/skills/
```

## Use

The skill triggers on its own when you mention memory exhaustion, `allowed
memory size exhausted`, OOM, `max_children`, workers dying, containers
restarting, a heavy endpoint, or ask for a pre-launch load review — and also on
a plain "why does my Symfony app keep crashing", which is usually how it starts.

Or ask for it directly:

```
Audit this codebase for memory problems.
```

## What's inside

```
skills/php-memory-audit/
├── SKILL.md               the workflow and the report format
├── scripts/scan.sh        framework detection + grouped candidate sweep
└── references/
    ├── doctrine.md        Symfony/Doctrine patterns, fixes, false positives
    └── eloquent.md        Laravel/Eloquent patterns, fixes, false positives
```

`scan.sh` is deliberately noisy — grep cannot tell a 20-row lookup from a
200,000-row one. Its job is to shrink the search space from the whole repo to a
few dozen lines worth reading; the skill then verifies each candidate by
actually reading it.

## License

MIT
