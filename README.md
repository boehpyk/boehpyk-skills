# boehpyk-skills

A [Claude Code](https://claude.com/claude-code) plugin marketplace — skills I
built for my own work and kept because they earned their place. Mostly PHP,
Symfony, and the kind of production debugging that happens at 3 a.m.

## Install

```
/plugin marketplace add boehpyk/boehpyk-skills
```

Then install whichever you want:

```
/plugin install php-memory-audit
```

## Skills

| Plugin | What it does |
|---|---|
| [**php-memory-audit**](plugins/php-memory-audit) | Audits a Symfony/Doctrine or Laravel/Eloquent codebase for the patterns that cause memory exhaustion and OOM crashes — full entity hydration, identity maps never cleared in loops, N+1 lazy loads, unescaped `LIKE` wildcards, `flush()` inside post-events. Produces a ranked findings report, not edits. |
| [**phishing-link-scan**](plugins/phishing-link-scan) | Scans incoming mail (IMAP or `.eml`/`.mbox` files) for phishing links — domains unrelated to the sender, link text that hides the real target, brand impersonation, lookalike domains. Produces a report, never opens links or changes the mailbox. |

## Installing a skill by hand

If you'd rather not use the plugin system, any skill here is a plain directory
you can drop into `~/.claude/skills/`:

```bash
git clone https://github.com/boehpyk/boehpyk-skills.git
cp -r boehpyk-skills/plugins/php-memory-audit/skills/php-memory-audit ~/.claude/skills/
```

## Layout

```
.claude-plugin/marketplace.json    the marketplace manifest
plugins/<plugin>/
├── .claude-plugin/plugin.json     the plugin manifest
├── README.md
└── skills/<skill>/SKILL.md        the skill itself
```

## License

MIT
