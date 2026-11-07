"""Exercise the actual command reader and renderer through a pseudo-terminal."""
import fcntl
import os
import pty
import select
import struct
import subprocess
import termios
import time

master, slave = pty.openpty()
original = termios.tcgetattr(slave)
fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
process = subprocess.Popen(
    [".build/checks/terminal-harness", "--meters"],
    stdin=slave, stdout=slave, stderr=slave,
)
received = bytearray()


def expect(text):
    deadline = time.monotonic() + 3
    while text not in received:
        assert time.monotonic() < deadline, (text, received[-1000:])
        if select.select([master], [], [], 0.1)[0]:
            received.extend(os.read(master, 65536))


try:
    expect(b"READY")
    # Type slowly enough for multiple redraws between characters.
    for character in b"mic":
        os.write(master, bytes([character]))
        time.sleep(0.08)
    expect(b" > mic")
    os.write(master, b"\n")
    expect(b"ACCEPTED mic")

    os.write(master, b"systex\x7fm\n")
    expect(b"ACCEPTED system")
    os.write(master, b"bad\x15status\n")
    expect(b"ACCEPTED status")
    os.write(master, b"wrong word\x17\x15off\n")
    expect(b"ACCEPTED off")

    # Arrow-key sequences must not become command characters.
    received.clear()
    os.write(master, b"\x1b[A\x1b[Dmic\n")
    expect(b"ACCEPTED mic")
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 30, 0, 0))
    received.clear()
    os.write(master, b"sta")
    expect(b" > sta")
    os.write(master, b"tus\nstop\n")
    expect(b"ACCEPTED status")
    expect(b"ACCEPTED stop")
    assert process.wait(timeout=3) == 0
    restored = termios.tcgetattr(slave)
    # macOS sets PENDIN when returning to canonical input to reprocess pending bytes.
    restored[3] &= ~termios.PENDIN
    original[3] &= ~termios.PENDIN
    assert restored == original, "Terminal settings were not restored"
finally:
    if process.poll() is None:
        process.kill()
        process.wait()
    os.close(master)
    os.close(slave)

plain = subprocess.run(
    [".build/checks/terminal-harness"], input="mic\nstatus\noff\nstop\n",
    text=True, capture_output=True, timeout=3, check=True,
)
for command in ("mic", "status", "off", "stop"):
    assert "ACCEPTED " + command in plain.stdout
print("Terminal checks passed: repeated commands, editing, redraw, resize, restoration, plain input.")
