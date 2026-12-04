# Alpine Notebook — design and usage

Notebook turns one Alpine mail folder into a plain-text notebook backed by a
local mailbox or IMAP. It replaces the old role-based workaround: no To
address, SMTP server, or custom role is needed. The original request and its
shortcut revision are preserved in [prompt.txt](prompt.txt). This document
describes the final behavior, not the earlier `+`/picker prototype.

## Setup and keys

In **Setup → Config**, set **Notebook Folder** (`notebook-folder`) to a
dedicated mailbox. A simple name uses the default save collection; an absolute
path or a fully qualified IMAP mailbox selects an explicit destination. For
example, use `Notebook` or
`{imap.gmail.com:993/ssl/user=you@example.com}Notebook`. Use the actual mailbox
name on your server. Leaving the setting empty disables Notebook.

| Action | Keys | Requirement |
| --- | --- | --- |
| Start a blank note | `C` → `B New Note` | **Alternate Compose Menu** |
| Start a blank note directly | `=` | **Alternate Notebook (=) Menu** (`alternate-notebook-menu`); available where `#` Role is active |
| Open the Notebook folder | `G` → `= Notebook` | **Notebook Folder** is set; no feature switch needed |
| Edit the highlighted note | `Ctrl-E` in the message index | Open the configured Notebook folder |
| Edit the displayed note | `Enter` to view it, then `Ctrl-E` | Open the configured Notebook folder |
| Save | `Ctrl-X` | Save to Notebook; never sends or postpones |

There is no New/Edit prompt and no Notebook-specific picker. Select the note
in the normal index. The `=` shortcut setting is independent of the alternate
compose menu; editing does not require either feature switch. The original
`+` shortcut is gone. The index and message view show **Edit Note** only in
the configured mailbox. Outside Notebook, `Ctrl-E` retains its usual behavior,
including S/MIME Security when that binding is available.

The `=` shortcut at an empty Goto prompt opens the Notebook instead of
starting a note. It uses the configured folder and its default save
collection even if the prompt is currently showing a different collection.
Once a folder name has been started, typing `=` inserts it literally.

### Apple Notes compatibility (opt-in)

Set **Notebook Folder** to the IMAP mailbox used by the account's Notes app,
then enable **Notebook Headers Compatible with Apple Notes**
(`notebook-apple-notes-compatible`). This is for IMAP-backed notes, not native
iCloud sync.

Compatible saves write `X-Uniform-Type-Identifier: com.apple.mail-note`,
`X-Universally-Unique-Identifier`, and `X-Mail-Created-Date`. A valid existing
UUID and creation date survive edits. If the creation date is missing, Alpine
uses the original message date, when valid. Each replacement has a fresh
`Date` and `Message-ID`, regardless of whether the note's UUID changes.

Alpine converts the editable HTML body to plain text before it opens Pico.
It uses an existing plain-text alternative when available. Each HTML image
becomes `[Image removed]`, and inline image MIME parts are dropped without
fetching them separately. Explicit file attachments are preserved. Canceling
an edit leaves the original HTML and image data in place. The replacement is
plain text, alongside any retained attachments, and no mail is sent.

## Implementation

- **Configuration and help:** `pith/conf.*` registers the folder and feature;
  `pith/pine.hlp` documents both settings, the compose menu, and edit in the
  normal index and message view.
- **Dispatch:** `alpine/keymenu.*` defines new-note and edit-note commands.
  The main, index, and view menus expose the direct shortcut. Other menus
  with an active `#` binding recognize `=` through the role-menu fallback.
  Edit routing resolves the configured save location against the open stream
  and takes the selected message from Alpine's normal message map. It does
  not use the folder's display name as proof of identity.
- **Editor:** `alpine/send.c` runs a dedicated Pico editor with a subject,
  text body, and attachments. Loading extracts the content rather than
  replying or redrafting, so there is no reply quoting or delivery metadata.
  It peeks at source data and bypasses display filters. Notebook rejects
  unsupported MIME layouts or text Pico would have to replace with `?` rather
  than saving a lossy replacement. Pico labels `Ctrl-X` **Save** and disables
  postponing in this mode.
- **Storage:** Alpine's RFC 822/Fcc serialization and append helpers write
  the note to the mailbox. This path does not call the outbound mailer.
  For an edit, Alpine records the source UID and UIDVALIDITY, appends the
  replacement to the same mailbox, and only then marks the original
  `\Deleted` by UID if the mailbox identity is still valid. It never
  expunges as part of saving. A failed append returns to the editor with
  the changes intact; canceling leaves the original alone.

## Boundaries

- The default mode edits plain text and `multipart/mixed` with a plain-text
  first part. Apple Notes mode also handles HTML, plain/HTML alternatives,
  and related MIME where it can identify a supported editable root. It
  refuses unsupported MIME layouts rather than guessing which part to save.
- An IMAP replacement is two operations, not an atomic update. If append
  succeeds but the old version cannot be marked deleted, the saved copy is
  retained and Alpine reports the cleanup failure. An old version can be
  undeleted until normal folder expunge removes it. Concurrent edits are
  not merged.
- The patch was validated with local mailboxes in a TLS-enabled build. It
  was not exercised against live Gmail or another live IMAP server.
