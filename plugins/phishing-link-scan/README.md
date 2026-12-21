# phishing-link-scan

A [Claude Code](https://claude.com/claude-code) skill that scans incoming mail
for phishing links and tells you which messages to distrust, and why.

It starts from one question: **does this link have anything to do with the
sender?** On its own that rule flags half of all newsletters, so the skill
combines it with stronger signals and has Claude judge the result.

## Getting started

**New to terminals or app passwords?** Follow the [step-by-step guide for
beginners](GUIDE.md) instead. It explains every step, the report, and common errors.

Works on Windows, macOS and Linux. Needs Python 3.9 or later, no packages.

**1. Install the skill** in Claude Code:

```
/plugin marketplace add boehpyk/boehpyk-skills
/plugin install phishing-link-scan@boehpyk-skills
```

**2. Connect your mailbox** (skip this if you only want to check saved messages).
Create an app password with your mail provider, then ask Claude:

```
Give me the setup command for phishing-link-scan
```

Run that command in your own terminal, not through Claude, so your password stays
out of the chat. It asks for your address and app password, tests the login, and
saves it as plain text in `~/.netrc`. Use an app password, not your main one:
you can revoke it at any time.

If you cloned this repo, the command from its root is (on Windows, `py -3`
instead of `python3`):

```bash
python3 plugins/phishing-link-scan/skills/phishing-link-scan/scripts/scan_mail.py --setup
```

**3. Ask Claude to scan:**

```
Check my inbox for phishing from the last week.
```

Claude uses the login you saved. If `~/.netrc` holds several, name the mail server
to use.

You get a report that sorts flagged messages into phishing, unclear and probably
fine, with the reasons. Nothing in your mailbox is changed.

### Claude Desktop and mail connectors

The scanner is meant for the desktop app's Code tab, in a local session. If no login is
saved but a mail connector such as Gmail is available, Claude can offer a first pass
through that. A first pass may not see real link targets, so it never clears a message.
See the [guide](GUIDE.md#using-claude-desktop).

## Checking a single message

Save the message as a file, drop it into the Claude window and ask "Is this legit?".
Naming the file works too:

```
Is ~/Downloads/message.eml legit?
```

- **Gmail on the web:** message menu, "Download original"
- **Apple Mail:** drag the message to the desktop
- **Thunderbird:** File > Save As
- **Outlook:** save as `.eml` from new Outlook or the web version

`.emlx` (Apple Mail) and `.mbox` (Apple Mail, Thunderbird) files work too.

## Which mailboxes work

| Provider | Mailbox scan |
|---|---|
| Gmail, iCloud | Yes, with an app password |
| Other providers with IMAP | Yes, if they accept a password or app password |
| Outlook.com, Microsoft 365 | No, Microsoft no longer accepts passwords over IMAP. Save messages as `.eml` instead |

## What it looks for

- Links to domains unrelated to the sender
- Link text that shows one address and opens another
- Brand names on domains the brand does not own (`paypal.com.evil.ru`)
- Lookalike (punycode) domains, IP-address links, `user@host` tricks, shorteners
- Pages on free hosting and public file storage (`storage.googleapis.com`, `github.io`)
- Forms inside mail, `javascript:` and `data:` links
- Failed SPF, DKIM or DMARC, and a Reply-To on another domain

Outlook Safe Links, Google redirects and Proofpoint v3 links are unwrapped first.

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
