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
| Edit the highlighted note | `Ctrl-E` in the message index | Open the configured Notebook folder |
| Edit the displayed note | `Enter` to view it, then `Ctrl-E` | Open the configured Notebook folder |
| Save | `Ctrl-X` | Save to Notebook; never sends or postpones |

There is no New/Edit prompt and no Notebook-specific picker. Select the note
in the normal index. The `=` shortcut setting is independent of the alternate
compose menu; editing does not require either feature switch. The original
`+` shortcut is gone. The index and message view show **Edit Note** only in
the configured mailbox. Outside Notebook, `Ctrl-E` retains its usual behavior,
including S/MIME Security when that binding is available.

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

- Editable layouts are plain text and `multipart/mixed` with a plain-text
  first part. This is not a rich-text Evernote client.
- An IMAP replacement is two operations, not an atomic update. If append
  succeeds but the old version cannot be marked deleted, the saved copy is
  retained and Alpine reports the cleanup failure. An old version can be
  undeleted until normal folder expunge removes it. Concurrent edits are
  not merged.
- The patch was validated with local mailboxes in a TLS-enabled build. It
  was not exercised against live Gmail or another live IMAP server.
