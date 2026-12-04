# Notebook implementation handoff

This is the project memory for patch `0006-notebook`, started on December 3,
2026 and updated with the Apple Notes work on December 4, 2026. For the
original requirements see [prompt.txt](prompt.txt); for the current contract
and safety model see [DESIGN.md](DESIGN.md).

## Source and patch

- `~/alpine-note/alpine` is the upstream Alpine checkout. Its baseline for
  this patch is `d491a58dc67bb1cd61d5997df7e670ef3b9cf7cd` (Alpine `2.29.99`).
- `~/alpine-note/alpine-patches` is a separate patch archive repository.
  [0006-notebook.patch](0006-notebook.patch) is the single, self-contained
  implementation patch against that upstream baseline: it includes both
  the original Notebook feature and the Apple Notes changes, with no
  separate add-on patch. [notebook-smoke.py](notebook-smoke.py) is
  kept beside the patch and is not installed into the Alpine source tree
  by `git apply`. The source checkout's real index was not changed. The
  archive does not include a compiled binary, caches, credentials, or
  machine-local logs.
- Patch SHA-256:
  `4a1f6518b49a98d11937b24b9098554be7c596eeb3f9500bc56c5c443c34f991`.
- This is a patch for the source revision above, not a backport to the
  Homebrew formula's stable Alpine `2.26` tarball. Neither the formula nor
  the existing patches `0001`–`0005` were modified by the Notebook work.

To check and apply from a **clean** checkout at the baseline:

```sh
git apply --check ~/alpine-note/alpine-patches/0006-notebook/0006-notebook.patch
git apply ~/alpine-note/alpine-patches/0006-notebook/0006-notebook.patch
```

Do not apply it a second time to the local checkout if it already contains
the Notebook edits.

## Decisions worth preserving

1. The first implementation used `+` to open a New/Edit menu. The final UX
   deliberately removed both the menu and picker: `C` → `B` or `=` starts
   a blank note; `Ctrl-E` edits the current message only in Notebook.
2. Do not wire `Ctrl-X` in Notebook to normal mail send or postponed drafts.
   The independent editor keeps recipient defaults, roles, send filters,
   SMTP, and postponed-folder behavior out of the note workflow.
3. Never flag the old version before append succeeds. Use the recorded UID
   with a UIDVALIDITY check rather than reusing the old message sequence
   number. Do not expunge as part of edit. Keep the editor open on failure.
4. Compare the configured mailbox to the open stream, not the display name;
   two collections can contain a folder with the same name. Preserve
   `Ctrl-E` outside Notebook and normal email `C` and `#` behavior.
5. Use `FT_PEEK` for note body and attachment reads, skip display filters,
   and leave the source intact if MIME loading fails. Pico normally
   substitutes `?` for undisplayable text; Notebook uses strict loading
   so an edit does not silently save that damaged text.
6. Apple Notes headers are opt-in. The references in `reference-repo/` serve
   different purposes: ImapNotes3 writes `text/html` with Apple mail-note
   type and UUID headers, and the supplied `imapsync.py` writes plain text
   while retaining identifying headers. Alpine follows the plain-text format
   requested here: keep the note UUID and creation date, generate a new
   `Message-ID` per revision, and flatten HTML only when editing in that mode.
   Replace `<img>` with `[Image removed]` and drop inline image parts; keep
   explicit file attachments. No standalone Apple Notes service is needed.
7. `=` at an empty **Goto** prompt opens the configured Notebook folder. This
   shortcut depends only on a nonempty **Notebook Folder** setting, not on
   **Alternate Notebook (=) Menu**. A relative folder name uses the default
   save collection, not the collection currently shown in Goto. An explicit
   path bypasses collection lookup. Once a folder name is being entered, `=`
   remains a literal character, so manual IMAP specs such as `/user=...`
   still work.

## Build and validation

The tested arm64 macOS build used the Command Line Tools and Homebrew
`openssl@3`. The installed OpenSSL 4 was incompatible with this upstream
revision (`ASN1_IA5STRING` was opaque to the bundled mail library). A trial
without SSL also failed because the checkout still includes OpenSSL headers
elsewhere. The working build used OpenSSL 3 without changing upstream TLS
code. Build the bundled c-client serially before running the parallel make:

```sh
ssl=$(brew --prefix openssl@3)
./configure --with-ssl-dir="$ssl" \
  --with-ssl-certs-dir="$(brew --prefix)/etc/openssl@3" \
  --without-ldap --without-krb5
make c-client
make -j6
python3 ../alpine-patches/0006-notebook/notebook-smoke.py alpine/alpine
```

These commands run from the Alpine source root. The dev binary is
`~/alpine-note/alpine/alpine/alpine`; it was built in place, not installed over
the existing Alpine. A macOS build can generate the empty, untracked
`imap/osxok` marker; it is not part of the patch.

The smoke test runs a real Alpine process in a PTY with temporary local
mailboxes and a temporary pinerc. It checks direct creation through `C` → `B`
and `=`, `=` in the index and message view, `Ctrl-E` on the selected note in
both modes, exclusion of a different mailbox with the same basename, cancel,
an intentionally failed append followed by retry without retyping, and
replacement without expunge. It also checks that unquoted text, UTF-8, and
attachment bytes survive, and that recipient/Fcc headers or postponed output
are not carried into saved notes. Apple Notes tests check opt-in metadata,
new and preserved UUIDs, original creation dates, Unicode HTML conversion,
image placeholders and dropped inline data, preserved ordinary attachments,
and cancellation of an HTML edit. No live IMAP account or Notes.app instance
was used in these tests.

The Goto tests verify that `= Notebook` is shown when configured, that it
opens the default save collection's folder even from a different collection
with a same-named mailbox, that it honors an explicit pathname, and that
`=` remains ordinary folder-name input when Notebook is unset or when a
folder name has already been started.

### Open interoperability check

The tests verify what Alpine writes, not whether Notes.app recognizes it.
An Alpine-created note in compatibility mode has the Apple mail-note type,
a UUID, and a creation date, but uses `text/plain`; the supplied Apple
sample uses `text/html`. Do not claim Notes.app accepts the plain-text form
until it is checked with a live IMAP Notes mailbox.

To verify, enable compatibility mode in Alpine, create a note with a unique
subject, save it with `Ctrl-X`, and look for it in Notes.app under the same
IMAP account. If it does not appear despite being in the correct mailbox,
test a minimal, HTML-escaped `text/html` body on disk while retaining
plain-text editing and `[Image removed]` placeholders in Alpine. That
alternative is not implemented in this patch.
