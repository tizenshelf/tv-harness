"""Runs one command as root inside a TV (guest-agent.sh is the other end and explains the lines)."""
import base64, re, socket, time, uuid
from typing import Callable


TABLE = []
for value in range(256):
    value <<= 24
    for _ in range(8):
        value = (value << 1 ^ 0x04C11DB7 if value & 0x80000000 else value << 1) & 0xFFFFFFFF
    TABLE.append(value)


def cksum(data):
    """POSIX cksum, which every TV has."""
    crc, size = 0, len(data)
    while size:
        data += bytes([size & 0xFF])
        size >>= 8
    for byte in data:
        crc = (crc << 8 & 0xFFFFFFFF) ^ TABLE[crc >> 24 ^ byte]
    return crc ^ 0xFFFFFFFF


def run(path: str, command: str, seconds: float = 60, same: Callable[[], bool] = lambda: True) -> tuple[str, int]:
    """Returns what the command printed and its exit code. TimeoutError: the TV ends the command by itself.

    same: is it still the start of the TV that the command was for? A line that is sent again would run in the next one too."""
    end, ident = time.monotonic() + seconds, uuid.uuid4().hex[:8]
    limit, code = max(1, int(seconds)), base64.b64encode(command.encode()).decode()
    line = "\nQ %s %d %d %s\n" % (ident, limit, cksum(("%s %d %s" % (ident, limit, code)).encode()), code)
    answer = re.compile(rb"\nB%s\n(.*?)\nE%s:(\d+):(\d+)\n" % (ident.encode(), ident.encode()), re.S)
    heard, again, pause = bytearray(), 0, 2
    with socket.socket(socket.AF_UNIX) as link:
        link.settimeout(seconds)  # nobody listens in a TV that hangs, and then even this waits
        link.connect(path)
        while (now := time.monotonic()) < end:
            if not same():
                raise ConnectionResetError("the TV was started again")
            if now >= again:  # nobody listened yet, or the line or the answer was lost
                link.sendall(line.encode())
                again, pause = now + pause, pause * 2
                link.settimeout(0.2)
            try:
                part = link.recv(65536)
            except socket.timeout:
                continue
            if not part:
                break
            heard += part
            again = now + pause  # the TV answers a line that comes again with the whole answer again, and the next command waits for that
            if not part.endswith(b"\n"):  # QEMU gives one byte at a time, so this runs for each byte of the answer
                continue
            found = answer.search(heard) if b"\nE%s:" % ident.encode() in heard[-80:] else None
            if found and cksum(found.group(1)) == int(found.group(3)):
                return found.group(1).decode("utf-8", "replace"), int(found.group(2))
            if found or heard.endswith(b"\nN\n"):
                heard, again = bytearray(), 0  # damaged
    raise TimeoutError("the TV did not answer in %g seconds" % seconds)
