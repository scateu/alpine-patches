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


if __name__ == "__main__":
    main(str(Path(sys.argv[1]).resolve()))
