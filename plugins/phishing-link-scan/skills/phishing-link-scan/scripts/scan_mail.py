#!/usr/bin/env python3
"""Flag phishing links in mail. Read-only, never opens a link. Stdlib only.

  scan_mail.py FILE_OR_DIR...                 .eml, .emlx, .mbox, or a directory of them
  scan_mail.py --imap [HOST] [--days 7] [--limit 200] [--folder INBOX]

  scan_mail.py --setup                        save an IMAP login (asks for it, then tests it)

The login is kept in ~/.netrc (or _netrc on Windows):
  machine HOST login USER password PASS
"""
import argparse
import datetime
import email
import getpass
import imaplib
import json
import mailbox
import netrc
import os
import re
import ssl
import sys
import tempfile
from email.header import decode_header, make_header
from email.utils import parseaddr
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

# ponytail: small hand-picked list instead of the full Public Suffix List.
# A missing entry merges unrelated sites (a.co.xx and b.co.xx look like one owner).
# Swap in the PSL if that causes real misses.
SUFFIXES = set("""
co.uk org.uk ac.uk gov.uk me.uk com.au net.au org.au gov.au co.nz org.nz govt.nz
co.jp ne.jp or.jp co.kr co.in com.br com.mx com.ar com.co com.pe com.tr com.cn com.hk
com.tw com.sg com.my com.ph com.vn com.ua com.pl com.pt com.es com.ru co.za co.il co.id
co.th com.cy com.gr com.mt com.eg com.sa com.ng co.ke

blogspot.com wordpress.com
""".split())

# Free page and file hosting: anyone can publish here, so the well-known name proves nothing.
HOSTING = set("""
github.io gitlab.io pages.dev workers.dev r2.dev web.app firebaseapp.com netlify.app
vercel.app herokuapp.com onrender.com glitch.me weebly.com wixsite.com webflow.io
azurewebsites.net web.core.windows.net blob.core.windows.net cloudfront.net
s3.amazonaws.com storage.googleapis.com firebasestorage.googleapis.com sites.google.com
ngrok.io ngrok-free.app trycloudflare.com duckdns.org
""".split())
SUFFIXES |= HOSTING  # every subdomain there belongs to a different person

SHORTENERS = set("""bit.ly tinyurl.com t.co goo.gl ow.ly is.gd buff.ly rebrand.ly cutt.ly
rb.gy shorturl.at t.ly tiny.cc s.id qrco.de""".split())

FREEMAIL = set("""gmail.com googlemail.com outlook.com hotmail.com live.com yahoo.com
icloud.com me.com aol.com proton.me protonmail.com gmx.de gmx.net web.de mail.ru
yandex.ru""".split())

# Brand word -> domains it really uses. Edit freely: add your bank and your post office.
BRANDS = {
    "paypal": "paypal.com paypal.me paypal-communications.com",
    "microsoft": "microsoft.com microsoftonline.com office.com live.com outlook.com",
    "apple": "apple.com icloud.com",
    "google": "google.com youtube.com gmail.com",
    "amazon": "amazon.com amazon.co.uk amazon.de amazon.fr amazon.es amazon.it amazon.nl amazonaws.com",
    "netflix": "netflix.com",
    "facebook": "facebook.com facebookmail.com meta.com",
    "instagram": "instagram.com",
    "linkedin": "linkedin.com",
    "dropbox": "dropbox.com dropboxmail.com",
    "docusign": "docusign.com docusign.net",
    "dhl": "dhl.com dhl.de",
    "fedex": "fedex.com",
    "coinbase": "coinbase.com",
    "binance": "binance.com",
}

WEIGHTS = {
    "link_text_shows_other_domain": 4,  # reads paypal.com, goes elsewhere
    "dangerous_scheme": 4,              # javascript: or data:
    "brand_impersonation": 3,
    "dmarc_failed": 3,
    "userinfo_in_url": 3,               # https://paypal.com@evil.example
    "form_in_mail": 3,
    "ip_address_link": 3,
    "malformed_url": 2,
    "public_hosting_link": 2,           # storage.googleapis.com, github.io...
    "spf_and_dkim_failed": 2,
    "display_name_shows_other_domain": 2,
    "punycode_domain": 2,
    "all_links_unrelated_to_sender": 2,
    "link_text_shows_sender_but_goes_elsewhere": 1,  # normal for click trackers
    "some_links_unrelated_to_sender": 1,
    "shortened_link": 1,
    "reply_to_other_domain": 1,
}

DOMAIN = r"(?:[^\W_](?:[\w-]*[^\W_])?\.)+[^\W\d_]{2,}"
URL_IN_TEXT = re.compile(r"\bhttps?://[^\s<>\"']+", re.I)
SHOWN = re.compile(rf"(?:https?://|\bwww\.)({DOMAIN})", re.I)
BARE = re.compile(rf"({DOMAIN})(?:/\S*)?", re.I)
FILE_EXT = set("pdf doc docx xls xlsx ppt pptx txt csv zip jpg jpeg png gif js ts php html htm".split())


def registrable(host):
    """The part of a hostname someone actually bought: a.b.example.co.uk -> example.co.uk"""
    labels = host.lower().strip(".").split(".")
    for n in range(len(labels) - 1, 1, -1):
        if ".".join(labels[-n:]) in SUFFIXES:
            return ".".join(labels[-n - 1:])
    return ".".join(labels[-2:])


def public_hosting(host):
    return (any(host == h or host.endswith("." + h) for h in HOSTING)
            or bool(re.search(r"(^|\.)s3[.-][a-z0-9.-]+\.amazonaws\.com$", host)))


def to_ascii(host):
    try:
        return host.encode("idna").decode()
    except UnicodeError:
        return host


def clean(text, limit=120):
    """Mail text is attacker-controlled: strip control/format characters and shorten."""
    text = "".join(c if c.isprintable() else " " for c in str(text))
    return " ".join(text.split())[:limit]


def defang(text):
    return re.sub(r"^http", "hxxp", text, flags=re.I).replace(".", "[.]")


def decoded(value):
    try:
        return str(make_header(decode_header(str(value or ""))))
    except (LookupError, ValueError, email.errors.HeaderParseError):
        return str(value or "")


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.forms, self.href, self.text = [], [], None, []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            self.flush()
            self.href = attrs.get("href")
        elif tag == "area" and attrs.get("href"):
            self.links.append((attrs["href"], ""))
        elif tag == "form":
            self.forms.append(attrs.get("action") or "")

    def handle_endtag(self, tag):
        if tag == "a":
            self.flush()

    def handle_data(self, data):
        if self.href:
            self.text.append(data)

    def flush(self):
        if self.href:
            self.links.append((self.href, "".join(self.text)))
        self.href, self.text = None, []


def normalise(url):
    """Read a URL the way a browser does, so odd spellings cannot hide the host."""
    url = re.sub(r"[\t\r\n]", "", url).strip()
    if re.match(r"[\\/]{2}", url):
        url = "https:" + url
    head, sep, tail = url.partition("?")
    head = head.replace("\\", "/")
    return re.sub(r"^(https?):/*", r"\1://", head, flags=re.I) + sep + tail


def unwrap(url):
    """Undo link wrappers that hide the real target behind a well-known host."""
    for _ in range(3):
        parts = urlsplit(url)
        host, query = (parts.hostname or ""), parse_qs(parts.query)
        inner = None
        if host.endswith(".safelinks.protection.outlook.com"):
            inner = query.get("url")
        elif re.fullmatch(r"(www\.)?google\.[a-z.]+", host) and parts.path == "/url":
            inner = query.get("q") or query.get("url")
        elif host == "urldefense.com" and "/v3/__" in url:
            inner = [unquote(url.split("/v3/__", 1)[1].split("__;", 1)[0])]
        if not inner or not re.match(r"https?:", inner[0], re.I):
            break
        url = normalise(inner[0])
    return url


def shown_domain(text):
    """Domain the reader sees in the link text, if it looks like an address."""
    text = "".join(c for c in text if c.isprintable()).strip()
    if "@" in text:
        return None
    match = SHOWN.search(text) or BARE.fullmatch(text)
    if not match or match[1].rsplit(".", 1)[-1].lower() in FILE_EXT:
        return None
    return registrable(to_ascii(match[1]))


def impersonated(words, domain):
    """Brand named in `words` while `domain` is not one of that brand's own domains."""
    tokens = set(re.split(r"[\W_]+", words.lower()))
    return next((b for b, own in BRANDS.items() if b in tokens and domain not in own.split()), None)


def body_links(msg):
    links, forms, plain = [], [], []
    for part in msg.walk():
        kind = part.get_content_type()
        if kind not in ("text/html", "text/plain") or part.is_multipart():
            continue
        raw = part.get_payload(decode=True) or b""
        try:
            text = raw.decode(part.get_content_charset() or "utf-8", "replace")
        except LookupError:
            text = raw.decode("utf-8", "replace")
        if kind == "text/html":
            parser = Links()
            parser.feed(text)
            parser.close()
            parser.flush()
            links += parser.links
            forms += parser.forms
        else:
            plain += [(u.rstrip(".,;:!?)]}>"), "") for u in URL_IN_TEXT.findall(text)]
    return links + plain, forms


def analyse(msg, ident):
    name, addr = parseaddr(str(msg.get("From", "")))
    name = decoded(name)
    sender = registrable(to_ascii(addr.rpartition("@")[2])) if "@" in addr else ""
    signals, shown_links, unrelated, related = {}, [], set(), 0

    def signal(kind, detail=""):
        details = signals.setdefault(kind, [])
        if detail and detail not in details and len(details) < 5:
            details.append(detail)

    links, forms = body_links(msg)
    for href, text in links + [(action, "") for action in forms]:
        why = []
        url = normalise(href)
        scheme = url.partition(":")[0].lower()
        if scheme in ("javascript", "data", "vbscript"):
            signal("dangerous_scheme", scheme)
            continue
        if scheme not in ("http", "https"):
            continue
        try:
            url = unwrap(url)
            parts = urlsplit(url)
            host = to_ascii(unquote(parts.hostname or "").rstrip("."))
        except ValueError:
            host = ""
        if not host:
            signal("malformed_url", defang(clean(url, 80)))
            continue
        # A numeric last label makes browsers read the host as an IPv4 address.
        is_ip = ":" in host or re.fullmatch(r"\d+|0x[0-9a-f]*", host.rsplit(".", 1)[-1])
        domain = host if is_ip else registrable(host)
        if is_ip:
            why.append("ip_address_link")
        if "@" in parts.netloc:
            why.append("userinfo_in_url")
        if "xn--" in host:
            why.append("punycode_domain")
        if domain in SHORTENERS:
            why.append("shortened_link")
        if public_hosting(host) and domain != sender:
            why.append("public_hosting_link")
        if impersonated(host, domain):
            why.append("brand_impersonation")
        shown = shown_domain(text)
        if shown and shown != domain:
            why.append("link_text_shows_sender_but_goes_elsewhere" if shown == sender
                       else "link_text_shows_other_domain")
        if domain == sender:
            related += 1
        else:
            unrelated.add(domain)
        for kind in why:
            signal(kind, defang(host if kind == "public_hosting_link" else domain))
        if why or domain != sender:
            entry = {"goes_to": defang(clean(f"{parts.scheme}://{host}{parts.path}", 100)), "why": why}
            if shown:
                entry["text_shows"] = defang(clean(shown))
            if entry not in shown_links:
                shown_links.append(entry)

    if unrelated:
        # A friend on Gmail linking to YouTube is normal, so freemail counts for less.
        everything = not related and sender not in FREEMAIL
        signal("all_links_unrelated_to_sender" if everything else "some_links_unrelated_to_sender")
    if forms:
        signal("form_in_mail")
    if links or forms:
        brand = impersonated(name, sender)
        if brand:
            signal("brand_impersonation", f"sender name says {brand}, address is {defang(sender)}")
        named = re.search(DOMAIN, name)
        if named and registrable(to_ascii(named[0])) != sender:
            signal("display_name_shows_other_domain", defang(clean(named[0])))
        reply = parseaddr(str(msg.get("Reply-To", "")))[1].rpartition("@")[2]
        if reply and registrable(to_ascii(reply)) != sender:
            signal("reply_to_other_domain", defang(clean(reply)))
        # Only the topmost header was written by the receiving server. Lower ones can be forged.
        auth = str(msg.get("Authentication-Results", "")).lower()
        result = {k: v for k, v in reversed(re.findall(r"\b(spf|dkim|dmarc)=(\w+)", auth))}
        if result.get("dmarc") == "fail":
            signal("dmarc_failed")
        elif (result.get("dmarc") != "pass" and result.get("spf") in ("fail", "softfail")
              and result.get("dkim") != "pass"):
            signal("spf_and_dkim_failed")
    else:
        result = {}

    score = sum(WEIGHTS[k] for k in signals)
    return {
        "level": "high" if score >= 5 else "medium" if score >= 2 else "low" if score else "clean",
        "score": score,
        "id": ident,
        "date": clean(msg.get("Date", ""), 40),
        "from_name": clean(name),
        "from_address": clean(addr),
        "subject": clean(decoded(msg.get("Subject"))),
        "auth": result or "unknown",
        "signals": signals,
        "links": sorted(shown_links, key=lambda e: -len(e["why"]))[:10],
        "unrelated_domains": [defang(clean(d)) for d in sorted(unrelated)[:15]],
    }


def read_file(f):
    """Yield (id, raw message) for each mail in a file, whichever program saved it."""
    with open(f, "rb") as fh:
        start = fh.read(8)
    if f.suffix.lower() == ".msg" or start == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        yield str(f), None  # Outlook's binary format. Never let it pass as a clean mail.
    elif start.startswith(b"From "):  # mbox, with or without the extension (Thunderbird has none)
        for key, msg in mailbox.mbox(f, create=False).iteritems():
            yield f"{f}#{key}", msg.as_bytes()
    elif f.suffix.lower() == ".emlx":  # Apple Mail: byte count, message, then a plist
        size, _, rest = f.read_bytes().partition(b"\n")
        yield str(f), rest[:int(size)]
    else:
        yield str(f), f.read_bytes()


def from_files(paths):
    for path in (Path(p).expanduser() for p in paths):
        if not path.exists():
            raise SystemExit(f"No such file: {path}")
        files = sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
        for f in files:
            # Apple Mail exports a folder "X.mbox" holding a file named just "mbox".
            if f == path or f.name == "mbox" or f.suffix.lower() in (".eml", ".emlx", ".mbox", ".msg"):
                yield from read_file(f)


def netrc_path():
    dot, windows = Path.home() / ".netrc", Path.home() / "_netrc"
    return windows if windows.exists() and not dot.exists() else dot


def load_netrc():
    path = netrc_path()
    if not path.exists():
        return None
    # Without a path, Python also checks that nobody else can read ~/.netrc.
    return netrc.netrc() if path.name == ".netrc" else netrc.netrc(str(path))


def credentials(host):
    saved = load_netrc()
    return saved and saved.authenticators(host)


def saved_host():
    """The only server with a saved login. With several, ask: some may not be mail servers."""
    saved = load_netrc()
    hosts = sorted(set(saved.hosts) - {"default"}) if saved else []
    if not hosts:
        raise SystemExit(f"No login saved in {netrc_path()}. Run this script with --setup.")
    if len(hosts) > 1:
        raise SystemExit(f"Several logins are saved. Pick the mail server with --imap HOST: {', '.join(hosts)}")
    print(f"Using the saved login for {hosts[0]}", file=sys.stderr)
    return hosts[0]


def connect(host, user, password):
    box = imaplib.IMAP4_SSL(host, ssl_context=ssl.create_default_context(), timeout=60)
    try:
        box.login(user, password)
    except BaseException:
        box.shutdown()
        raise
    return box


def save_login(host, user, password):
    """Append one login to the netrc file, leaving whatever is already there alone."""
    path = netrc_path()
    if path.exists() and {host, "default"} & set(netrc.netrc(str(path)).hosts):
        raise SystemExit(f"{path} already has an entry for {host} or a default one. Edit it by hand.")

    def word(value):
        if re.fullmatch(r"[\w.@+-]+", value):
            return value
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'

    line = f"machine {host} login {word(user)} password {word(password)}\n"
    # Read the line back first: older Pythons cannot represent every password.
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "netrc"
        probe.write_text(line, encoding="utf-8")
        try:
            saved = netrc.netrc(str(probe)).authenticators(host)
        except netrc.NetrcParseError:
            saved = None
    if not saved or (saved[0], saved[2]) != (user, password):
        raise SystemExit("This password has characters the netrc format cannot store. Nothing was saved.")
    with open(os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600), "a", encoding="utf-8") as fh:
        if os.name == "posix":
            os.chmod(path, 0o600)
        fh.write(("\n" if path.stat().st_size else "") + line)
    return path


def setup():
    if not sys.stdin.isatty():
        raise SystemExit("Run --setup yourself in a normal terminal window (PowerShell on Windows).")
    user = input("Mail address: ").strip()
    domain = user.rpartition("@")[2].lower()
    if domain.split(".")[0] in ("outlook", "hotmail", "live", "msn"):
        raise SystemExit("Microsoft no longer accepts passwords over IMAP. Save messages as .eml instead.")
    guess = {"gmail.com": "imap.gmail.com", "googlemail.com": "imap.gmail.com", "icloud.com": "imap.mail.me.com",
             "me.com": "imap.mail.me.com", "mac.com": "imap.mail.me.com"}.get(domain, f"imap.{domain}")
    host = input(f"IMAP server [{guess}]: ").strip().lower() or guess
    password = getpass.getpass("App password (not shown): ").strip()
    if host == "imap.gmail.com":
        password = password.replace(" ", "")  # Google displays it in groups of four
    print("Testing the login...")
    try:
        connect(host, user, password).logout()
    except (imaplib.IMAP4.error, OSError, UnicodeError) as e:
        raise SystemExit(f"Login failed, nothing was saved: {e}")
    print(f"It works. Saved as plain text in {save_login(host, user, password)}, for your user account.")
    print(f"Scan with: --imap {host}")


def from_imap(host, folder, days, limit):
    host = host or saved_host()
    login = credentials(host)
    if not login:
        raise SystemExit(f"No entry for {host} in {netrc_path()}. Run this script with --setup.")
    since = (datetime.date.today() - datetime.timedelta(days=days)).strftime("%d-%b-%Y")
    with connect(host, login[0], login[2]) as box:
        status, _ = box.select('"' + folder.replace("\\", "\\\\").replace('"', '\\"') + '"', readonly=True)
        if status != "OK":
            raise SystemExit(f"Cannot open folder {folder}")
        uids = box.uid("SEARCH", "SINCE", since)[1][0].split()
        if len(uids) > limit:
            print(f"{len(uids)} messages match, scanning only the newest {limit}", file=sys.stderr)
        for uid in reversed(uids[-limit:]):
            data = box.uid("FETCH", uid, "(BODY.PEEK[])")[1]  # PEEK leaves it unread
            yield f"uid {uid.decode()}", next((d[1] for d in data if isinstance(d, tuple)), None)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--imap", metavar="HOST", nargs="?", const="",
                    help="scan a mailbox; HOST may be left out if only one login is saved")
    ap.add_argument("--setup", action="store_true")
    ap.add_argument("--folder", default="INBOX")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--limit", type=int, default=200)
    args = ap.parse_args()
    if args.setup:
        try:
            return setup()
        except (KeyboardInterrupt, EOFError):
            raise SystemExit("\nCancelled, nothing was saved.")
        except (OSError, netrc.NetrcParseError) as e:
            raise SystemExit(f"Could not save the login: {e}")
    if bool(args.paths) == (args.imap is not None):
        ap.error("give either files or --imap")
    if args.days < 0 or args.limit < 1:
        ap.error("--days must be 0 or more and --limit at least 1")

    # Windows consoles default to a legacy code page that cannot print most subjects.
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    source = from_imap(args.imap, args.folder, args.days, args.limit) if args.imap is not None else from_files(args.paths)
    results, errors = [], []
    try:
        for ident, raw in source:
            if raw is None:
                errors.append({"id": ident, "error": "unreadable; an Outlook .msg must be saved as .eml first"})
                continue
            try:
                msg = email.message_from_bytes(raw)
                if not any(msg.get(h) for h in ("From", "Subject", "Date", "Received")):
                    # A PDF, screenshot or saved web page must not come out as a clean mail.
                    errors.append({"id": ident, "error": "not a mail file: it has no mail headers"})
                    continue
                results.append(analyse(msg, ident))
            except Exception as e:  # one broken mail must not hide the rest
                errors.append({"id": ident, "error": clean(repr(e))})
    except (imaplib.IMAP4.error, OSError, netrc.NetrcParseError) as e:
        raise SystemExit(f"Reading mail failed after {len(results)} messages: {e}")
    results.sort(key=lambda r: -r["score"])
    json.dump({
        "scanned": len(results),
        "counts": {lv: sum(r["level"] == lv for r in results) for lv in ("high", "medium", "low", "clean")},
        "suspicious": [r for r in results if r["level"] in ("high", "medium")],
        "low": [{k: r[k] for k in ("id", "from_address", "subject", "unrelated_domains")}
                for r in results if r["level"] == "low"],
        "could_not_scan": errors,
    }, sys.stdout, indent=1, ensure_ascii=False)
    print()


if __name__ == "__main__":
    main()
