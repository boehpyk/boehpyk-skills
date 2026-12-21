"""Self-check: python3 test_scan_mail.py"""
import email
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

from scan_mail import analyse, credentials, from_files, normalise, registrable, save_login, saved_host, unwrap


def scan(html, sender="Shop <news@shop.com>", **headers):
    head = "".join(f"{k.replace('_', '-')}: {v}\n" for k, v in headers.items())
    raw = f"From: {sender}\nSubject: x\n{head}Content-Type: text/html; charset=utf-8\n\n{html}"
    return analyse(email.message_from_bytes(raw.encode()), "t")


assert registrable("a.b.shop.co.uk") == "shop.co.uk"
assert registrable("evil.github.io") == "evil.github.io"
assert normalise("https:\\\\evil.ru\\x") == "https://evil.ru/x"
assert unwrap("https://eur01.safelinks.protection.outlook.com/?url=https%3A%2F%2Fevil.ru%2Fx&data=1") == "https://evil.ru/x"
assert unwrap("https://urldefense.com/v3/__https://evil.ru/x__;!!abc") == "https://evil.ru/x"

# Legitimate mail stays quiet
assert scan('<a href="https://www.shop.com/sale">Sale</a>')["level"] == "clean"
assert scan('<a href="mailto:a@b.com">a@b.com</a>')["level"] == "clean"
assert scan('<a href="https://shop.com/x">report.pdf</a>')["level"] == "clean"
assert scan('<a href="https://shop.com">s</a><a href="https://facebook.com/shop">f</a>')["level"] == "low"
assert scan('<a href="https://youtube.com/x">look</a>', "Ann <ann@gmail.com>")["level"] == "low"
assert scan('<a href="https://www.paypal.com/x">Log in</a>', "PayPal <service@paypal.com>")["level"] == "clean"

# The basic rule: links have nothing to do with the sender
r = scan('<a href="https://evil.ru/x">Log in</a>')
assert r["level"] == "medium" and r["unrelated_domains"] == ["evil[.]ru"], r
assert r["links"] == [{"goes_to": "hxxps://evil[.]ru/x", "why": []}], r

# A fake login page on public storage: the full host must be visible, not just googleapis.com
r = scan('<a href="https://storage.googleapis.com/bucket/Webmail.html#a@shop.com">Allow Messages</a>')
assert r["signals"]["public_hosting_link"] == ["storage[.]googleapis[.]com"], r
assert r["links"][0]["goes_to"] == "hxxps://storage[.]googleapis[.]com/bucket/Webmail[.]html", r
for host in ("evil.github.io", "b.s3.eu-west-1.amazonaws.com", "s3-us-west-2.amazonaws.com"):
    assert "public_hosting_link" in scan(f'<a href="https://{host}/x">x</a>')["signals"], host
assert "public_hosting_link" not in scan('<a href="https://maps.googleapis.com/x">x</a>')["signals"]
assert scan('<a href="https://me.github.io/x">x</a>', "Me <a@me.github.io>")["level"] == "clean"

# Stronger tricks
r = scan('<a href="https://evil.ru/x">https://www.paypal.com/login</a>')
assert r["level"] == "high" and "link_text_shows_other_domain" in r["signals"], r
r = scan('<a href="https://paypal-help.ru/x">Log in</a>', "PayPal <info@paypal-help.ru>")
assert "brand_impersonation" in r["signals"] and r["level"] != "low", r  # links DO match the sender here
for url, kind in [("https://paypal.com@evil.ru/", "userinfo_in_url"), ("http://0x7f.1/", "ip_address_link"),
                  ("http://2130706433/", "ip_address_link"), ("https://xn--pypal-4ve.com/", "punycode_domain"),
                  ("https://pаypal.com/", "punycode_domain"), ("https://bit.ly/x", "shortened_link"),
                  ("https://paypal.com.evil.ru/", "brand_impersonation"), ("java\nscript:x()", "dangerous_scheme"),
                  ("http://[bad/", "malformed_url")]:
    assert kind in scan(f'<a href="{url}">x</a>')["signals"], (url, kind)
assert "form_in_mail" in scan('<form action="https://evil.ru/p"><input name="password"></form>')["signals"]

# Only the topmost Authentication-Results header counts
link = '<a href="https://shop.com">x</a>'
raw = f"Authentication-Results: mx; dmarc=fail\nAuthentication-Results: fake; dmarc=pass\nFrom: a@shop.com\nContent-Type: text/html\n\n{link}"
assert "dmarc_failed" in analyse(email.message_from_string(raw), "t")["signals"]

# Files as saved by different mail programs
mail = b"From: a@shop.com\nSubject: hi\n\nbody\n"
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    (d / "Export.mbox").mkdir()
    (d / "Export.mbox" / "mbox").write_bytes(b"From x Mon Dec 21 10:00:00 2026\n" + mail)  # Apple Mail export
    (d / "a.emlx").write_bytes(str(len(mail)).encode() + b"\n" + mail + b"<?xml plist")
    (d / "b.eml").write_bytes(mail.replace(b"\n", b"\r\n"))
    (d / "c.msg").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    (d / "notes.txt").write_bytes(b"not mail")
    got = {Path(i.partition("#")[0]).name: raw for i, raw in from_files([tmp])}
    assert set(got) == {"mbox", "a.emlx", "b.eml", "c.msg"}, got
    assert got["c.msg"] is None and got["a.emlx"] == mail
    assert all(email.message_from_bytes(r)["Subject"] == "hi" for r in got.values() if r)

# Dropped files: any name or extension works for real mail, anything else is never "clean"
with tempfile.TemporaryDirectory() as tmp:
    good, bad = Path(tmp) / "Pay now (1).txt", Path(tmp) / "mail.pdf"
    good.write_bytes(mail)
    bad.write_bytes(b"%PDF-1.7\njunk")
    script = Path(__file__).with_name("scan_mail.py")
    out = json.loads(subprocess.run([sys.executable, str(script), str(good), str(bad)],
                                    stdout=subprocess.PIPE, check=True).stdout)
    assert out["scanned"] == 1 and "mail.pdf" in out["could_not_scan"][0]["id"], out

# Saving a login keeps existing entries and refuses to add a second one for the same host
with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", HOME=tmp, USERPROFILE=tmp):
    file = Path(tmp) / ".netrc"

    def host_or_error():
        try:
            return saved_host()
        except SystemExit as e:
            return str(e)

    assert "--setup" in host_or_error()
    file.write_text("machine other login a password b")  # no newline at the end
    file.chmod(0o600)
    assert host_or_error() == "other"
    save_login("imap.x.com", "me@x.com", "p-1")
    assert credentials("imap.x.com")[::2] == ("me@x.com", "p-1") and credentials("other")[::2] == ("a", "b")
    assert "imap.x.com, other" in host_or_error() and "p-1" not in host_or_error()
    before = file.read_text()
    try:
        save_login("imap.x.com", "me@x.com", "p-2")
        raise AssertionError("duplicate entry accepted")
    except SystemExit:
        assert file.read_text() == before
print("ok")
