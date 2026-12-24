"""Trames DJI DUML v1 : 55 | len+ver(2) | crc8 | src | dst | seq(2) | type | set | id | data | crc16."""
import struct
from collections import namedtuple

Frame = namedtuple("Frame", "src dst seq type set id data raw")


def _table(poly):
    out = []
    for v in range(256):
        for _ in range(8):
            v = (v >> 1) ^ poly if v & 1 else v >> 1
        out.append(v)
    return out


_T8, _T16 = _table(0x8C), _table(0x8408)


def crc8(data, v=0x77):
    for b in data:
        v = _T8[v ^ b]
    return v


def crc16(data, v=0x3692):
    for b in data:
        v = (v >> 8) ^ _T16[(v ^ b) & 0xFF]
    return v


def build(dst, cmd_set, cmd_id, data=b"", seq=0, src=0x0A, cmd_type=0x40):
    p = struct.pack("<BH", 0x55, (13 + len(data)) | 0x0400)
    p += bytes([crc8(p)]) + struct.pack("<BBHBBB", src, dst, seq & 0xFFFF, cmd_type, cmd_set, cmd_id)
    p += data
    return p + struct.pack("<H", crc16(p))


class Parser:
    """Reassemble les trames depuis un flux d'octets ; ignore celles au CRC faux."""

    def __init__(self):
        self.buf = bytearray()

    def feed(self, chunk):
        self.buf += chunk
        while True:
            i = self.buf.find(0x55)
            if i < 0:
                self.buf.clear()
                return
            del self.buf[:i]
            if len(self.buf) < 4:
                return
            n = struct.unpack_from("<H", self.buf, 1)[0] & 0x3FF
            if n < 13 or crc8(self.buf[:3]) != self.buf[3]:
                del self.buf[0]
                continue
            if len(self.buf) < n:
                return
            raw = bytes(self.buf[:n])
            if crc16(raw[:-2]) != struct.unpack_from("<H", raw, n - 2)[0]:
                del self.buf[0]
                continue
            del self.buf[:n]
            yield Frame(raw[4], raw[5], struct.unpack_from("<H", raw, 6)[0],
                        raw[8], raw[9], raw[10], raw[11:-2], raw)
