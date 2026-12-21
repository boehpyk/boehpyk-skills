# phishing-link-scan

A [Claude Code](https://claude.com/claude-code) skill that scans incoming mail
for phishing links and tells you which messages to distrust, and why.

It starts from one question: **does this link have anything to do with the
sender?** On its own that rule flags half of all newsletters, so the skill
combines it with stronger signals and has Claude judge the result.

## Install

```
/plugin install phishing-link-scan --marketplace boehpyk/boehpyk-skills
```

Works on Windows, macOS and Linux. Needs Python 3.9 or later, no packages.

## What it looks for

- Links to domains unrelated to the sender
- Link text that shows one address and opens another
- Brand names on domains the brand does not own (`paypal.com.evil.ru`)
- Lookalike (punycode) domains, IP-address links, `user@host` tricks, shorteners
- Forms inside mail, `javascript:` and `data:` links
- Failed SPF, DKIM or DMARC, and a Reply-To on another domain

Outlook Safe Links, Google redirects and Proofpoint v3 links are unwrapped first.

## Use

```
Check my inbox for phishing from the last week.
Is ~/Downloads/message.eml legit?
```

To scan a mailbox, save its login once. Ask Claude for the setup command, or run
this in your own terminal (`py -3` instead of `python3` on Windows):

```bash
python3 skills/phishing-link-scan/scripts/scan_mail.py --setup
```

It tests the login, then stores it as plain text in `~/.netrc`. Use an app
password, not your main one: you can revoke it at any time.

Outlook.com and Microsoft 365 no longer accept passwords over IMAP. For those,
save messages as `.eml` and scan the files. `.emlx` (Apple Mail) and `.mbox`
(Apple Mail, Thunderbird) work too.

## Safety

The scanner opens the mailbox read-only, leaves messages unread, and never
visits a link. The script itself talks only to your mail server. Its results
(senders, subjects, link addresses without their parameters) are read by Claude.

## Limits

It cannot read `.msg` files from classic Outlook, and says so when it meets one.
It does not see QR codes, links inside attachments, or scams without links.
The brand list is short: add your own bank to `BRANDS` in `scripts/scan_mail.py`.

## Test

```bash
python3 skills/phishing-link-scan/scripts/test_scan_mail.py    # Windows: py -3
```
