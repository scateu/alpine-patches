"""Exercise Notebook using temporary local mboxes and a terminal.

Pass the path to the built Alpine binary: python3 notebook-smoke.py /path/to/alpine
"""

import errno
from email.message import EmailMessage
import fcntl
import mailbox
import os
from pathlib import Path
import pty
import re
import select
import signal
import struct
import sys
import tempfile
import termios
import time
import uuid


class Alpine:
    def __init__(self, binary, home, folder=None):
        self.pending = b""
        self.pid, self.fd = pty.fork()
        if not self.pid:
            os.chdir(home)
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
            args = [binary, "-p", str(home / ".pinerc")]
            if folder is not None:
                args += ["-i", "-f", str(folder)]
            os.execve(binary, args,
                      {**os.environ, "HOME": str(home), "TERM": "xterm", "LC_ALL": "C"})

    def keys(self, text):
        os.write(self.fd, text)

    def expect(self, text, timeout=15):
        end = time.monotonic() + timeout
        while True:
            # Alpine may change colors or move the cursor around text in the status line.
            self.pending = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", self.pending)
            pos = self.pending.find(text)
            if pos >= 0:
                self.pending = self.pending[pos + len(text):]
                return
            left = end - time.monotonic()
            if left <= 0 or not select.select([self.fd], [], [], left)[0]:
                break
            try:
                chunk = os.read(self.fd, 65536)
            except OSError as exc:
                if exc.errno != errno.EIO:
                    raise
                break
            if not chunk:
                break
            self.pending += chunk
        raise AssertionError(f"Expected {text!r}; last terminal output: {self.pending[-1800:]!r}")

    def stop(self):
        if self.pid is not None:
            os.kill(self.pid, signal.SIGHUP)
            os.waitpid(self.pid, 0)
        os.close(self.fd)

    def quit(self):
        self.keys(b"q")
        end = time.monotonic() + 10
        while time.monotonic() < end:
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                self.pid = None
                assert status == 0, f"Alpine exited with status {status}"
                return
            if select.select([self.fd], [], [], 0.1)[0]:
                try:
                    os.read(self.fd, 65536)
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
        raise AssertionError("Alpine did not quit")


def main(binary):
    with tempfile.TemporaryDirectory(prefix="alpine-notebook-") as temp:
        home = Path(temp).resolve()
        collection = home / "mail"
        collection.mkdir()
        notebook = collection / "Research"
        notebook.touch()
        decoy = home / notebook.name  # Same folder name, different mailbox.
        (home / "INBOX").touch()
        (home / "Drafts").touch()
        (home / ".pinerc").write_text(
            f"inbox-path={home / 'INBOX'}\nnotebook-folder={notebook.name}\n"
            f"folder-collections=Test {collection}/[]\n"
            f"postponed-folder={home / 'Drafts'}\n"
            "last-version-used=9.99\nuser-domain=example.invalid\n"
            "sendmail-path=/usr/bin/false\n"
            "display-character-set=UTF-8\nkeyboard-character-set=UTF-8\n"
            "feature-list=alternate-compose-menu,alternate-notebook-menu,quit-without-confirm,"
            "no-use-system-translation,expunge-only-manually\n"
        )
        client = Alpine(binary, home)
        try:
            client.expect(b"MAIN MENU")
            client.keys(b"c")
            client.expect(b"Choose a compose method")
            client.keys(b"b")
            client.expect(b"NEW NOTE")
            client.keys(b"Notebook smoke test\r\rfirst line\r> literal quote\x18")
            client.expect(b"MAIN MENU")

            client.keys(b"=")
            client.expect(b"NEW NOTE")
            client.keys(b"Other note\r\rnot the selected note\x18")
            client.expect(b"MAIN MENU")
            client.quit()
        finally:
            client.stop()

        client = Alpine(binary, home, notebook)
        try:
            client.expect(b"MESSAGE INDEX")
            client.keys(b"pp\x05")
            client.expect(b"EDIT NOTE")
            client.expect(b"> literal quote")
            client.keys(b"\x03")
            client.expect(b"Cancel message")
            client.keys(b"y")
            client.expect(b"Note not saved")
            assert len(mailbox.mbox(notebook, create=False)) == 2

            client.keys(b"\x05")
            client.expect(b"EDIT NOTE")
            parked = home / "ParkedNotebook"
            notebook.rename(parked)
            notebook.mkdir()
            client.keys(b"\x16\x05\rsecond version\x18")
            client.expect(b"EDIT NOTE")  # failed append must reopen the editor
            persisted = list(mailbox.mbox(parked, create=False))
            assert len(persisted) == 2 and all("D" not in msg.get_flags() for msg in persisted)
            notebook.rmdir()
            parked.rename(notebook)
            client.keys(b"\x18")  # retry without retyping the edit
            client.expect(b"MESSAGE INDEX")
            client.quit()
        finally:
            client.stop()

        messages = list(mailbox.mbox(notebook, create=False))
        assert len(messages) == 3, "save must append, not expunge"
        old, other, new = messages
        assert old["Subject"] == new["Subject"] == "Notebook smoke test"
        assert "D" in old.get_flags() and "D" not in new.get_flags()
        assert other["Subject"] == "Other note" and "D" not in other.get_flags()
        assert b"first line\n> literal quote" in new.get_payload(decode=True)
        assert b"second version" in new.get_payload(decode=True)
        assert all(msg["To"] is None and msg["Fcc"] is None for msg in messages)
        assert all(msg["X-Uniform-Type-Identifier"] is None for msg in messages)
        assert not (home / "Drafts").stat().st_size

        # An existing Fcc-style MIME message should edit without losing its data.
        fixture = EmailMessage()
        fixture["From"] = "notes@example.invalid"
        fixture["To"] = "notes@example.invalid"
        fixture["Subject"] = "Existing MIME note"
        fixture.set_content("Plain body: caf\N{LATIN SMALL LETTER E WITH ACUTE}\n")
        fixture.add_attachment(b"\x00\x01\xff", maintype="application", subtype="octet-stream",
                               filename="sample.bin")
        box = mailbox.mbox(notebook, create=False)
        box.add(fixture)
        box.close()

        box = mailbox.mbox(decoy)
        box.add(fixture)
        box.close()
        client = Alpine(binary, home, decoy)
        try:
            client.expect(b"MESSAGE INDEX")
            client.keys(b"\x05")
            client.expect(b"not defined for this screen")
            for screen in (b"MESSAGE INDEX", b"MESSAGE TEXT"):
                if screen == b"MESSAGE TEXT":
                    client.keys(b"\r")
                    client.expect(screen)
                client.keys(b"=")
                client.expect(b"NEW NOTE")
                client.keys(b"\x03")
                client.expect(b"Cancel message")
                client.keys(b"y")
                client.expect(screen)
            client.quit()
        finally:
            client.stop()

        client = Alpine(binary, home, notebook)
        try:
            client.expect(b"MESSAGE INDEX")
            client.keys(b"nnnn\r")
            client.expect(b"MESSAGE TEXT")
            client.keys(b"\x05")
            client.expect(b"EDIT NOTE")
            client.keys(b"\x18")
            client.expect(b"MESSAGE TEXT")
            client.quit()
        finally:
            client.stop()

        messages = list(mailbox.mbox(notebook, create=False))
        assert len(messages) == 5
        old, new = messages[-2:]
        assert old["Subject"] == new["Subject"] == "Existing MIME note"
        assert "D" in old.get_flags() and "D" not in new.get_flags()
        assert new["To"] is None
        text, attachment = new.get_payload()
        actual_text = text.get_payload(decode=True).decode(text.get_content_charset()).strip()
        expected_text = fixture.get_body().get_content().strip()
        assert actual_text == expected_text, (actual_text, expected_text)
        assert attachment.get_filename() == "sample.bin"
        assert attachment.get_payload(decode=True) == b"\x00\x01\xff"
        print("Notebook smoke test passed")


def apple_notes_smoke(binary):
    type_field = "X-Uniform-Type-Identifier"
    uuid_field = "X-Universally-Unique-Identifier"
    created_field = "X-Mail-Created-Date"
    created_date = "Tue, 29 Aug 2023 19:50:37 +0800"
    modified_date = "Tue, 29 Aug 2023 19:50:49 +0800"
    apple_uuid = "0AB01715-09B5-4925-A75D-DE9CCC03D8EA"
    with tempfile.TemporaryDirectory(prefix="alpine-apple-notes-") as temp:
        home = Path(temp).resolve()
        notebook = home / "Notes"
        notebook.touch()
        (home / "INBOX").touch()
        (home / ".pinerc").write_text(
            f"inbox-path={home / 'INBOX'}\nnotebook-folder={notebook}\n"
            "last-version-used=9.99\nuser-domain=example.invalid\n"
            "sendmail-path=/usr/bin/false\n"
            "display-character-set=UTF-8\nkeyboard-character-set=UTF-8\n"
            "feature-list=alternate-notebook-menu,notebook-apple-notes-compatible,"
            "quit-without-confirm,no-use-system-translation,expunge-only-manually\n"
        )

        client = Alpine(binary, home)
        try:
            client.expect(b"MAIN MENU")
            for title in (b"First Apple note", b"Second Apple note"):
                client.keys(b"=")
                client.expect(b"NEW NOTE")
                client.keys(title + b"\r\rMade in Alpine\x18")
                client.expect(b"MAIN MENU")
            client.quit()
        finally:
            client.stop()

        messages = list(mailbox.mbox(notebook, create=False))
        assert len(messages) == 2
        for msg in messages:
            assert msg[type_field] == "com.apple.mail-note"
            value = uuid.UUID(msg[uuid_field])
            assert value.version == 4 and value.variant == uuid.RFC_4122
            assert msg[created_field] == msg["Date"]
            assert msg.get_content_type() == "text/plain"
        assert messages[0][uuid_field] != messages[1][uuid_field]

        fixture = EmailMessage()
        fixture["Subject"] = "Apple HTML fixture"
        fixture["From"] = "Apple Notes <apple@example.invalid>"
        fixture["To"] = "ignored@example.invalid"
        fixture["Message-ID"] = "<apple-fixture@example.invalid>"
        fixture["Date"] = modified_date
        fixture[type_field] = "com.apple.mail-note"
        fixture[uuid_field] = apple_uuid
        fixture[created_field] = created_date
        fixture.set_content(
            '<html><head><style>.discarded{color:red}</style></head>'
            '<body><div><b>第一行 &amp; café</b></div>'
            '<div>第二行 &lt;literal&gt; &#x4E09;</div>'
            '<div><img src="https://example.invalid/private.png" alt="hidden alt"></div>'
            '</body></html>',
            subtype="html", charset="utf-8", cte="quoted-printable",
        )
        box = mailbox.mbox(notebook, create=False)
        box.add(fixture)
        box.close()

        client = Alpine(binary, home, notebook)
        try:
            client.expect(b"MESSAGE INDEX")
            client.keys(b"nnnn\x05")
            client.expect(b"EDIT NOTE")
            client.keys(b"\x03")
            client.expect(b"Cancel message")
            client.keys(b"y")
            client.expect(b"Note not saved")
            messages = list(mailbox.mbox(notebook, create=False))
            assert len(messages) == 3 and "D" not in messages[-1].get_flags()
            assert messages[-1].get_content_type() == "text/html"
            client.keys(b"\x05")
            client.expect(b"EDIT NOTE")
            client.keys(b"\x18")
            client.expect(b"MESSAGE INDEX")
            client.quit()
        finally:
            client.stop()

        messages = list(mailbox.mbox(notebook, create=False))
        assert len(messages) == 4
        old, new = messages[-2:]
        assert old["Subject"] == new["Subject"] == str(fixture["Subject"])
        assert old.get_content_type() == "text/html" and "D" in old.get_flags()
        assert new.get_content_type() == "text/plain" and "D" not in new.get_flags()
        assert new[type_field] == "com.apple.mail-note"
        assert new[uuid_field] == apple_uuid and new[created_field] == created_date
        assert new["Date"] != modified_date and new["Message-ID"] != old["Message-ID"]
        assert new["From"] == old["From"] and new["To"] is None
        text = new.get_payload(decode=True).decode(new.get_content_charset())
        assert "第一行 & café\n" in text and "第二行 <literal> 三" in text, text
        assert "<b>" not in text and "discarded" not in text
        assert text.count("[Image removed]") == 1 and "hidden alt" not in text
        assert "example.invalid" not in text

        # Prefer an explicit plain alternative; retain actual mixed attachments.
        fixture = EmailMessage()
        fixture["Subject"] = "Legacy multipart note"
        fixture["Date"] = modified_date
        fixture.set_content("Original plain alternative")
        fixture.add_alternative("<b>Do not use this alternative</b>", subtype="html")
        fixture.add_attachment(b"\x00\xab", maintype="application", subtype="octet-stream",
                               filename="legacy.bin")
        box = mailbox.mbox(notebook, create=False)
        box.add(fixture)
        box.close()

        client = Alpine(binary, home, notebook)
        try:
            client.expect(b"MESSAGE INDEX")
            client.keys(b"nnnnnn\x05")
            client.expect(b"EDIT NOTE")
            client.keys(b"\x18")
            client.expect(b"MESSAGE INDEX")
            client.quit()
        finally:
            client.stop()

        messages = list(mailbox.mbox(notebook, create=False))
        assert len(messages) == 6
        old, new = messages[-2:]
        assert "D" in old.get_flags() and "D" not in new.get_flags()
        assert new[type_field] == "com.apple.mail-note" and new[created_field] == modified_date
        assert uuid.UUID(new[uuid_field]).version == 4
        text, attachment = new.get_payload()
        assert text.get_content_type() == "text/plain"
        assert text.get_payload(decode=True).strip() == b"Original plain alternative"
        assert attachment.get_filename() == "legacy.bin"
        assert attachment.get_payload(decode=True) == b"\x00\xab"

        # The related root is not first. Drop the inline image without changing
        # the fetch section for the ordinary attachment that follows it.
        fixture = EmailMessage()
        fixture["Subject"] = "Apple inline image note"
        fixture.make_related()
        fixture.set_param("type", "text/html")
        fixture.set_param("start", "<root@example.invalid>")
        image = EmailMessage()
        image.set_content(b"image-contents", maintype="image", subtype="png",
                          cid="<image@example.invalid>", disposition="inline")
        fixture.attach(image)
        attachment = EmailMessage()
        attachment.set_content(b"ordinary attachment", maintype="application",
                               subtype="octet-stream", disposition="attachment",
                               filename="keep.bin")
        fixture.attach(attachment)
        html = EmailMessage()
        html.set_content('<div>Before <img src="cid:image@example.invalid"> after</div>',
                         subtype="html", cid="<root@example.invalid>")
        fixture.attach(html)
        box = mailbox.mbox(notebook, create=False)
        box.add(fixture)
        box.close()

        client = Alpine(binary, home, notebook)
        try:
            client.expect(b"MESSAGE INDEX")
            client.keys(b"nnnnnnnn\x05")
            client.expect(b"EDIT NOTE")
            client.keys(b"\x18")
            client.expect(b"MESSAGE INDEX")
            client.quit()
        finally:
            client.stop()

        messages = list(mailbox.mbox(notebook, create=False))
        assert len(messages) == 8
        old, new = messages[-2:]
        assert old.get_content_type() == "multipart/related" and "D" in old.get_flags()
        assert new.get_content_type() == "multipart/mixed" and "D" not in new.get_flags()
        text, attachment = new.get_payload()
        assert text.get_content_type() == "text/plain"
        assert text.get_payload(decode=True).strip() == b"Before [Image removed] after"
        assert attachment.get_filename() == "keep.bin"
        assert attachment.get_payload(decode=True) == b"ordinary attachment"
        print("Apple Notes compatibility smoke test passed")


def goto_notebook_smoke(binary):
    with tempfile.TemporaryDirectory(prefix="alpine-goto-notebook-") as temp:
        home = Path(temp).resolve()
        mail, rss = home / "mail", home / "rss"
        mail.mkdir()
        rss.mkdir()
        (home / "INBOX").touch()
        for path, subject in (
            (mail / "Research", "Default save destination"),
            (rss / "Research", "Explicit Notebook pathname"),
            (rss / "=literal", "Literal equals folder"),
            (mail / "literal=folder", "Equals within a folder name"),
        ):
            box = mailbox.mbox(path)
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = "test@example.invalid"
            msg.set_content(subject)
            box.add(msg)
            box.close()

        for setting, expected in (
            ("Research", b"Default save destination"),
            (str(rss / "Research"), b"Explicit Notebook pathname"),
            ("", b"Literal equals folder"),
        ):
            (home / ".pinerc").write_text(
                f"inbox-path={home / 'INBOX'}\nnotebook-folder={setting}\n"
                f"folder-collections=Mail {mail}/[],RSS {rss}/[]\n"
                "last-version-used=9.99\nuser-domain=example.invalid\n"
                "feature-list=quit-without-confirm,expunge-only-manually\n"
            )
            client = Alpine(binary, home)
            try:
                client.expect(b"MAIN MENU")
                client.keys(b"g")
                if setting:
                    # Alpine draws the keymenu before it prints the prompt.
                    client.expect(b"Notebook")
                client.expect(b"<Mail>")
                client.keys(b"\x0e")  # Next collection, not the save collection.
                client.expect(b"<RSS>")
                if setting:
                    client.keys(b"=")
                else:
                    # With no configured notebook, '=' is ordinary folder-name input.
                    client.keys(b"=literal\r")
                client.expect(b"MESSAGE INDEX")
                client.expect(expected)
                if setting:
                    client.keys(b"g")
                    client.expect(b"GOTO")
                    client.keys(os.fsencode(mail / "literal=folder") + b"\r")
                    client.expect(b"MESSAGE INDEX")
                    client.expect(b"Equals within a folder name")
                client.quit()
            finally:
                client.stop()
        print("Goto Notebook smoke test passed")


if __name__ == "__main__":
    binary = str(Path(sys.argv[1]).resolve())
    main(binary)
    apple_notes_smoke(binary)
    goto_notebook_smoke(binary)
