#!/usr/bin/env python3
"""disk.py split <image.qcow2> <folder>    writes the image as files: head, p1 and p2 (its two partitions)
disk.py join <folder> <disk.raw>         makes one raw disk of them

The file tools of ext4 work on a partition in a file of its own. Nobody has to install qemu-img."""
import concurrent.futures, errno, fcntl, os, struct, sys, zlib

SECTOR = 512
FICLONERANGE = 0x4020940D  # Linux: share a range of a file with another one (btrfs, xfs)


def parts(head):
    """(name, first byte, size) of each piece, from the partition table in the first sector."""
    table = [struct.unpack("<II", head[454 + 16 * n:462 + 16 * n]) for n in (0, 1)]
    return [("head", 0, table[0][0] * SECTOR)] + [("p%d" % (n + 1), first * SECTOR, count * SECTOR) for n, (first, count) in enumerate(table)]


def split(image, folder):
    source = os.open(image, os.O_RDONLY)
    magic, version, backing, _, bits, size, crypt, entries, table = struct.unpack(">4sIQIIQIIQ", os.pread(source, 48, 0))
    if magic != b"QFI\xfb" or backing or crypt:
        sys.exit("this qcow2 image has a form that disk.py does not know")
    cluster = 1 << bits

    def content(entry):
        """The data of one cluster, or None where the image has none."""
        if entry & (1 << 62):  # compressed
            width = 62 - (bits - 8)
            first = entry & ((1 << width) - 1)
            sectors = ((entry >> width) & ((1 << (bits - 8)) - 1)) + 1
            return zlib.decompressobj(-15).decompress(os.pread(source, sectors * SECTOR - first % SECTOR, first))[:cluster]
        first = entry & 0x00FFFFFFFFFFFE00
        return os.pread(source, cluster, first) if first and not (version >= 3 and entry & 1) else None

    def tables():
        for number, (entry,) in enumerate(struct.iter_unpack(">Q", os.pread(source, 8 * entries, table))):
            if entry & 0x00FFFFFFFFFFFE00:
                yield number * (cluster // 8) * cluster, os.pread(source, cluster, entry & 0x00FFFFFFFFFFFE00)

    first_table = next(tables())
    pieces = parts(content(struct.unpack(">Q", first_table[1][:8])[0])[:SECTOR])
    if any(first % cluster for _, first, _ in pieces):
        sys.exit("the partitions of this image do not start where disk.py expects them")
    files = []
    for name, first, length in pieces:
        out = os.open(os.path.join(folder, name), os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        os.ftruncate(out, length)
        files.append((out, first, length))

    zeros = bytes(cluster)

    def copy(job):
        start, entries_here = job
        for number, (entry,) in enumerate(struct.iter_unpack(">Q", entries_here)):
            data = content(entry) if entry else None
            if data and data != zeros[:len(data)]:
                at = start + number * cluster
                for out, first, length in files:
                    if first <= at < first + length:
                        os.pwrite(out, data[:first + length - at], at - first)
                        if number % 256 == 255:  # the disk writes while the next ones are read: e2fsck waits until all is written
                            os.posix_fadvise(out, max(0, at - first - 255 * cluster), 256 * cluster, os.POSIX_FADV_DONTNEED)

    with concurrent.futures.ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:  # zlib lets the threads run side by side
        list(pool.map(copy, tables()))


def share(source, out, at, length):
    """Puts a file into another one at a place: shared where the file system can, else copied without its holes."""
    try:
        fcntl.ioctl(out, FICLONERANGE, struct.pack("qQQQ", source, 0, length, at))
        return
    except OSError as error:
        if error.errno not in (errno.EOPNOTSUPP, errno.EINVAL, errno.EXDEV, errno.ENOTTY, errno.ENOSYS):
            raise
    place = 0
    while place < length:
        try:
            place = os.lseek(source, place, os.SEEK_DATA)
        except OSError:
            return  # only a hole is left
        end = os.lseek(source, place, os.SEEK_HOLE)
        while place < end:
            data = os.pread(source, min(end - place, 1 << 20), place)
            os.pwrite(out, data, at + place)
            place += len(data)


def join(folder, path):
    with open(os.path.join(folder, "head"), "rb") as file:
        pieces = parts(file.read(SECTOR))
    out = os.open(path, os.O_RDWR | os.O_CREAT | os.O_TRUNC)
    os.ftruncate(out, max(first + length for _, first, length in pieces))
    for name, first, length in pieces:
        source = os.open(os.path.join(folder, name), os.O_RDONLY)
        share(source, out, first, length)
        os.close(source)
    os.close(out)


if __name__ == "__main__":
    {"split": split, "join": join}[sys.argv[1]](*sys.argv[2:4])
