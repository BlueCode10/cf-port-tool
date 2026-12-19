"""NBA 2K20 Mobile .iff (png####.iff): the 2K14 IFF layout with 64-bit header fields.

Header (u64 fields): magic FF3BEF94 | header size (0x310) in the high half of the first u64, BE file size at 0x08,
then records. Chunk records: [ulen, type, file offset, compressed length] (chunk0 at 0x40, chunk1 at 0x78 after its
hash pair). Records of the TOC: [u32 name crc, u32 type, u64 n, n x u64 offsets]. Each chunk is
'ZLIB' + BE ulen + BE clen (incl. this 16-byte prefix) + 4 pad + zlib data; chunks follow each other directly.
No name table at the end (2K14 has one).
"""
import struct, zlib

MAGIC = bytes.fromhex('94EF3BFF')
TEX, MESH, OTHER = 0x5C369069, 0xE26C9B5D, 0xB69815A5


class Iff64:
    def __init__(self, path_or_bytes):
        d = path_or_bytes if isinstance(path_or_bytes, (bytes, bytearray)) else open(path_or_bytes, 'rb').read()
        self.d = bytearray(d)
        if self.d[:4] != MAGIC:
            raise ValueError('not a 2K .iff file')
        self.hdr_end = struct.unpack_from('<I', self.d, 4)[0]
        if self.hdr_end < 0x100 or self.hdr_end >= len(self.d) or self.d[self.hdr_end:self.hdr_end + 4] != b'ZLIB':
            raise ValueError('not a 64-bit (2K20 Mobile) .iff file')
        p = self.hdr_end; self.chain = []
        while self.d[p:p + 4] == b'ZLIB':
            u, c = struct.unpack_from('>II', self.d, p + 4); self.chain.append((p, u, c)); p += c
        self.tail_pos = p
        self.chunks = [bytearray(zlib.decompress(bytes(self.d[a + 16:a + c]))) for a, u, c in self.chain]

    def records(self):
        """{crc: (type, [offsets], header position)}"""
        out = {}; d = self.d
        for o in range(0x20, self.hdr_end - 24, 8):
            crc, typ = struct.unpack_from('<II', d, o)
            n = struct.unpack_from('<Q', d, o + 8)[0]
            if typ in (TEX, MESH, OTHER) and 1 <= n <= 3:
                out[crc] = (typ, [struct.unpack_from('<Q', d, o + 16 + 8 * i)[0] for i in range(n)], o)
        return out

    def rebuild(self, level=9):
        """Recompress the chunks; patch each chunk record's (file offset, compressed length) and the file size."""
        head = bytearray(self.d[:self.hdr_end]); body = bytearray(); pos = self.hdr_end
        for (p, u, c), data in zip(self.chain, self.chunks):
            comp = zlib.compress(bytes(data), level); clen = len(comp) + 16
            k = head.find(struct.pack('<QQ', p, c), 0x20)
            if k < 0:
                raise ValueError('chunk record not found in the header')
            struct.pack_into('<QQ', head, k, pos, clen)
            struct.pack_into('<Q', head, k - 16, len(data))          # the chunk's size: [ulen, type, offset, clen]
            body += b'ZLIB' + struct.pack('>II', len(data), clen) + b'\0\0\0\0' + comp
            pos += clen
        out = head + body + self.d[self.tail_pos:]
        struct.pack_into('>I', out, 8, len(out))
        return bytes(out)
