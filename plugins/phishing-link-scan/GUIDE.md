# Step-by-step guide for beginners

This guide assumes you have never used a terminal. It takes you from nothing to a
first scan of your mailbox. If you get stuck, see [Problems](#if-something-goes-wrong)
near the end, or paste the error message into Claude and ask what it means.
Never paste your password.

- [What this tool does](#what-this-tool-does)
- [Step 1: Open a terminal](#step-1-open-a-terminal)
- [Step 2: Check that you have Python](#step-2-check-that-you-have-python)
- [Step 3: Install the skill](#step-3-install-the-skill)
- [Step 4: Create an app password](#step-4-create-an-app-password)
- [Step 5: Connect your mailbox](#step-5-connect-your-mailbox)
- [Step 6: Run your first scan](#step-6-run-your-first-scan)
- [Using Claude Desktop](#using-claude-desktop)
- [Understanding the report](#understanding-the-report)
- [If you already clicked a bad link](#if-you-already-clicked-a-bad-link)
- [Checking one message without connecting a mailbox](#checking-one-message-without-connecting-a-mailbox)
- [If something goes wrong](#if-something-goes-wrong)
- [Removing access](#removing-access)

## What this tool does

A phishing mail pretends to be from someone you trust, such as your bank, and
tries to make you click a link to a fake site. This tool looks at where the links
in your mail really go and tells you which messages look dishonest.

It only looks. It does not delete, move or answer mail, does not mark anything as
read, and never opens a link.

**What Claude sees:** the sender, subject and link addresses of your messages, but
not their full text. (A [Gmail connector](#with-a-gmail-connector-quick-first-look) is
different: with that, Claude reads the text too.) If you are not comfortable with that, do not connect your
mailbox.

**Which mailboxes work:** Gmail, iCloud, and most others. Outlook.com, Hotmail and
Microsoft 365 do not allow this kind of connection. With those, skip steps 4 to 6
and use [single messages](#checking-one-message-without-connecting-a-mailbox).

## Step 1: Open a terminal

A terminal is a window where you type commands instead of clicking.

- **Windows:** press the Windows key, type `PowerShell`, press Enter.
- **macOS:** press Cmd + Space, type `Terminal`, press Enter.
- **Linux:** look for "Terminal" in your applications.

To run a command, type or paste it and press Enter.

## Step 2: Check that you have Python

Python is a free program that this tool needs. In the terminal, run:

- **Windows:** `py --version`
- **macOS and Linux:** `python3 --version`

You want to see `Python 3.9` or a higher number, such as `Python 3.12.3`.

If you get an error or a lower number:

- **Windows and macOS:** download it from https://www.python.org/downloads/ and run
  the installer. On a Mac, then open the Python folder in Applications and
  double-click "Install Certificates.command".
- **Linux:** install `python3` with your system's software manager.

Close the terminal, open a new one, and check again.

## Step 3: Install the skill

You need Claude Code. If you do not have it yet, follow the official instructions:
https://code.claude.com/docs

Start it by typing `claude` in the terminal. Then enter these two lines, one at a
time, inside Claude Code:

```
/plugin marketplace add boehpyk/boehpyk-skills
```

```
/plugin install phishing-link-scan@boehpyk-skills
```

Close Claude Code and start it again so that it notices the new skill.

## Step 4: Create an app password

An app password is a separate password for one program. Your main password stays
private, and you can cancel the app password whenever you like.

**Gmail**

1. Turn on 2-Step Verification in your Google account, if it is not on already.
2. Open https://myaccount.google.com/apppasswords
3. Type a name, such as `phishing scan`, and click Create.
4. Google shows 16 letters. Keep that window open for the next step.

**iCloud**

1. Sign in at https://account.apple.com
2. Open "Sign-In and Security", then "App-Specific Passwords".
3. Create one and keep it visible for the next step.

**Another provider:** search its help pages for "app password" and "IMAP server".
Write down the server name, which often looks like `imap.example.com` or
`mail.example.com`. Some providers have no app passwords and use your normal
mailbox password.

## Step 5: Connect your mailbox

1. In Claude Code, ask:

   ```
   Give me the setup command for phishing-link-scan
   ```

2. Copy the command Claude gives you.
3. Open a **second** terminal window, as in step 1. Paste the command there and
   press Enter. Do not run it inside Claude: this keeps your password out of the chat.
4. Answer the three questions:

   | Question | What to enter |
   |---|---|
   | `Mail address:` | Your full address, such as `anna@gmail.com` |
   | `IMAP server [imap.gmail.com]:` | Press Enter if the name in brackets is right. Otherwise type your provider's server name. |
   | `App password (not shown):` | Paste the app password and press Enter |

   **Nothing appears while you type or paste the password.** That is on purpose, so
   nobody can read it over your shoulder.

5. Wait for `It works.` If the login fails, nothing is saved and you can try again.

Your login is now stored on your computer in a file called `.netrc`, in your
personal folder. It is not encrypted, so do this only on a computer you trust.

## Step 6: Run your first scan

Go back to Claude Code and ask in your own words:

```
Check my inbox for phishing from the last week.
```

Claude may ask for permission to run the scanner. That is normal. The scan usually
takes from a few seconds to a few minutes, depending on how much mail you have.

Other things you can ask:

```
Check my mail from the last 30 days for suspicious links.
Check my Spam folder too.
Why did you flag the message from DHL?
```

One scan covers up to 200 of the newest messages. If you get more mail than that,
ask Claude to raise the limit.

## Using Claude Desktop

You can use the desktop app instead of typing `claude` in a terminal. The report and
the questions you ask are the same.

### With the scanner (most thorough)

1. Open the **Code** tab and start a **local** session. A cloud session runs on another
   computer and cannot use your saved login.
2. If you installed the skill in step 3 for your user account, it should be there
   already: the app and the terminal version share their settings on one computer.
   To install it from the app, first add the marketplace as in step 3, then click
   **+** next to the message box, then **Add plugins** (or **Plugins**, then
   **Browse plugins**).
3. Connect your mailbox as in step 5. The setup command must run in a terminal window.
   The app has one built in: press Ctrl + ` (the key above Tab on many keyboards).
4. Ask Claude to check your inbox, as in step 6.

The Chat and Cowork tabs may not be able to reach your mailbox or saved login. Use the
Code tab for mailbox scans.

### With a Gmail connector (quick first look)

If you have already connected Gmail to Claude, you can start without an app password:

```
Use my Gmail connector for a first phishing check of the last week.
```

Know the difference:

- **It may not see where buttons and links really go.** That is the most important sign
  of phishing. Claude will tell you if link targets were not checked.
- **Claude reads the text of your messages.** The scanner shows it only senders,
  subjects and link addresses.

So a quiet first look does not prove that your mail is safe. If a message looks
doubtful, save it as a file and have it checked properly, as described in
[single messages](#checking-one-message-without-connecting-a-mailbox).

## Understanding the report

| Group | Meaning | What to do |
|---|---|---|
| **Phishing** | Strong signs of a fake | Do not click anything. Report it as phishing in your mail program, then delete it. |
| **Unclear** | Something is odd, but there may be an innocent reason | Do not use its links. Open the company's site by typing its address yourself, or call a number you already know. |
| **Probably fine** | Flagged for a harmless reason, such as a newsletter service | Usually nothing |

Bad links are written like `hxxps://evil[.]ru`. The odd spelling is deliberate: it
stops you from opening one by accident. Do not "repair" it.

**No tool catches everything.** This one cannot see QR codes, links inside attached
files, or scams that have no link. If a message pushes you to hurry, pay or log in,
be careful even when the report says nothing.

## If you already clicked a bad link

Only opening the page is often harmless, but act quickly if you did more:

- **You typed a password:** go to the real site by typing its address, and change the
  password there. Change it everywhere else you used it, and turn on two-step login.
- **You entered card or bank details:** call your bank now, using the number on your card.
- **You opened or installed a file:** disconnect from the internet, run a virus scan,
  and ask someone experienced for help.
- **It was a work account:** tell your IT department, even if you are not sure.

## Checking one message without connecting a mailbox

1. Save the message as a file:
   - **Gmail in the browser:** open the message, click the three dots, "Download original".
   - **Apple Mail:** drag the message onto the desktop.
   - **Thunderbird:** File > Save As.
   - **Outlook:** save it from new Outlook or Outlook in the browser. You need a file
     ending in `.eml`. Files ending in `.msg` do not work.
2. Drag the saved file into the Claude window, next to where you type.
3. Add a question and press Enter:

   ```
   Is this legit?
   ```

You can drop several messages at once. If dropping does not work in your app, tell
Claude where the file is instead:

```
Is the message in my Downloads folder called message.eml legit?
```

Saving and dropping the file is safe. Just do not click anything inside the message.

A PDF, a screenshot or copied text is not enough, because the real link addresses are
missing from it.

## If something goes wrong

| What you see | What to do |
|---|---|
| `python3` or `py` is not found, or the Microsoft Store opens | Python is missing. Go back to step 2. On Windows use `py -3` in place of `python3`. |
| `Login failed` | Use the app password, not your main one. Check the address and server name. For iCloud, try only the part of your address before the @. Some providers need IMAP switched on in the mailbox settings. |
| `Microsoft no longer accepts passwords over IMAP` | Your mailbox cannot be connected. Check [single messages](#checking-one-message-without-connecting-a-mailbox) instead. |
| `CERTIFICATE_VERIFY_FAILED` on a Mac | Open the Python folder in Applications and double-click "Install Certificates.command". |
| `Run --setup yourself in a normal terminal window` | You ran it inside Claude. Use a separate terminal window, and on Windows use PowerShell. |
| `already has an entry` | A login for this server is saved already. To replace it, remove the old line first, as described below. |
| `No login saved` | Setup was not finished. Repeat step 5. |
| `Several logins are saved` | Tell Claude which of the listed servers is your mail. |
| Claude does not seem to know the skill | Restart Claude Code, or ask "Use the phishing-link-scan skill to check my inbox". |

## Removing access

1. Delete the app password on the page where you created it. From then on, the saved
   login is useless.
2. Remove the saved login from your computer. Open the file:
   - **Windows (PowerShell):** `notepad $HOME\.netrc`
   - **macOS:** `open -e ~/.netrc`
   - **Linux:** `nano ~/.netrc`

   Delete the line that contains your mail server, then save. Leave other lines alone,
   because other programs may use them.
3. To remove the skill as well, enter this in Claude Code:

   ```
   /plugin uninstall phishing-link-scan@boehpyk-skills
   ```
