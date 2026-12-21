"""A QR code for a short address, so that nobody has to type it on a phone: always version 4, error
correction L, mask 0, which holds 78 bytes."""

SIZE, DATA, CHECK, LONGEST = 33, 80, 20, 78
FORMAT = 0b111011111000100  # the standard's bits for "L, mask 0"


def check_words(data):
    """Reed-Solomon over GF(256) with the polynomial 0x11D."""
    powers, logs, value = [0] * 512, [0] * 256, 1
    for n in range(255):
        powers[n] = powers[n + 255] = value
        logs[value] = n
        value = value << 1 ^ (0x11D if value & 0x80 else 0)
    generator = [1]
    for n in range(CHECK):
        longer = generator + [0]
        for i, factor in enumerate(generator):
            longer[i + 1] ^= powers[logs[factor] + n] if factor else 0
        generator = longer
    rest = list(data) + [0] * CHECK
    for i in range(len(data)):
        if rest[i]:
            for j, factor in enumerate(generator):
                rest[i + j] ^= powers[logs[rest[i]] + logs[factor]] if j else 0
    return rest[len(data):]


def matrix(text: str) -> "list[list[int | None]]":
    """The code as rows of 0 and 1 (1 is dark), without the quiet border."""
    raw = text.encode()
    if len(raw) > LONGEST:
        raise ValueError("too long for this QR code: " + text)
    bits = "0100" + format(len(raw), "08b") + "".join(format(b, "08b") for b in raw) + "0000"
    data = [int(bits[i:i + 8].ljust(8, "0"), 2) for i in range(0, len(bits), 8)][:DATA]
    data += [0xEC if n % 2 == 0 else 0x11 for n in range(DATA - len(data))]
    stream = "".join(format(word, "08b") for word in data + check_words(data)) + "0" * 7
    cells: "list[list[int | None]]" = [[None] * SIZE for _ in range(SIZE)]

    def square(row, column, rings, half):
        for r in range(-half, half + 1):
            for c in range(-half, half + 1):
                if 0 <= row + r < SIZE and 0 <= column + c < SIZE:
                    cells[row + r][column + c] = int(max(abs(r), abs(c)) in rings)

    for row, column in ((3, 3), (3, SIZE - 4), (SIZE - 4, 3)):
        square(row, column, (0, 1, 3), 4)
    square(26, 26, (0, 2), 2)
    for n in range(8, SIZE - 8):
        cells[6][n] = cells[n][6] = (n + 1) % 2
    for n in range(15):
        bit = FORMAT >> n & 1
        cells[n if n < 6 else n + 1 if n < 8 else SIZE - 15 + n][8] = bit
        cells[8][SIZE - 1 - n if n < 8 else 15 - n if n < 9 else 14 - n] = bit
    cells[SIZE - 8][8] = 1
    place, up = iter(stream), True
    for right in (c if c > 6 else c - 1 for c in range(SIZE - 1, 0, -2)):
        for row in range(SIZE - 1, -1, -1) if up else range(SIZE):
            for column in (right, right - 1):
                if cells[row][column] is None:
                    cells[row][column] = int(next(place)) ^ ((row + column) % 2 == 0)
        up = not up
    return cells


def terminal(text):
    """The code for a terminal, light on dark as on paper: two rows in one line."""
    border = 2
    wide = [[0] * (SIZE + 2 * border)] * border
    rows = wide + [[0] * border + row + [0] * border for row in matrix(text)] + wide + [[0] * (SIZE + 2 * border)]
    lines = ("".join(" ▄▀█"[(not a) * 2 + (not b)] for a, b in zip(rows[n], rows[n + 1])) for n in range(0, len(rows) - 1, 2))
    return "\n".join("\033[97;40m%s\033[0m" % line for line in lines)


def svg(text):
    path = "".join("M%d %dh1v1h-1z" % (c + 4, r + 4) for r, row in enumerate(matrix(text)) for c, dark in enumerate(row) if dark)
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d"><path fill="#fff" d="M0 0h99v99H0z"/><path d="%s"/></svg>' % (SIZE + 8, SIZE + 8, path)
