# Naming Claude sessions in Cursor

A named session is easy to find again in the session list. Use one short name per job, written the same way each time, for example "QA ticket 101" or "Excel report fix".

## Simple way: rename after opening

Open a Claude tab in Cursor as usual. Type this as the very first thing:

```
/rename QA ticket 101
```

The tab and the session take that name. If you skip this, Claude names the session itself from your first message, and those names come out vague.

## Opening a tab that is already named

This takes two steps: create the named session in the background, then open it as a Cursor tab.

1. Make the session with a fixed ID and a name. The short `-p` message just starts it.
2. Open that session in Cursor with the `cursor://` link.

Windows PowerShell:

```powershell
$name = "QA ticket 101"
$id = [guid]::NewGuid().ToString()
claude -p "Session start: $name. Wait for my first message." --session-id $id --name "$name"
Start-Process "cursor://anthropic.claude-code/open?session=$id"
```

Mac or Linux:

```bash
NAME="QA ticket 101"
ID=$(uuidgen | tr 'A-Z' 'a-z')
claude -p "Session start: $NAME. Wait for my first message." --session-id "$ID" --name "$NAME"
open "cursor://anthropic.claude-code/open?session=$ID"
```

The Mac version is what we use every day. The Windows version has not been tested yet: if the tab doesn't open, check that Cursor is installed with the Claude Code extension and that `claude` runs in PowerShell.
