"""FourCC values and Battle.net cache handles.

Both follow s2protocol's `s2_cli.convert_fourcc` / `cache_handle_uri`: a FourCC is
four bytes read as characters with NULs dropped (`b'\\0\\0EU'` -> `EU`), and a cache
handle is 40 bytes: a purpose FourCC (`s2ma`, `s2mh`, ...), a region FourCC, then
the 32-byte SHA-256 of the file in the Battle.net depot.
"""

from dataclasses import dataclass
from typing import Optional


def convert_fourcc(raw: bytes) -> str:
    """The FourCC's characters with NUL bytes dropped, as s2protocol renders them."""
    return ''.join(chr(byte) for byte in raw if byte)


class FourCC(int):
    """A FourCC decoded from a bit-packed stream, kept as its big-endian u32 value.

    Not every field the BSN schema types as FourCC holds ASCII: a program id reads
    `\\0\\0S2`, but locale ids and map labels hold values that are not printable.
    `text` is the readable form when there is one.
    """

    @classmethod
    def from_raw(cls, raw: bytes) -> 'FourCC':
        if len(raw) != 4:
            raise ValueError(f'FourCC needs 4 bytes, got {len(raw)}')
        return cls(int.from_bytes(raw, 'big'))

    @property
    def raw(self) -> bytes:
        return int(self).to_bytes(4, 'big')

    @property
    def text(self) -> Optional[str]:
        """`convert_fourcc` of the value, or None unless that is printable ASCII."""
        text = convert_fourcc(self.raw)
        return text if text and text.isascii() and text.isprintable() else None

    def __repr__(self) -> str:
        return f'FourCC({self.text!r})' if self.text is not None else f'FourCC(0x{int(self):08x})'


# Depot hosts by region code, as reader.parse_resource_handle has always used them.
_DEPOT_HOST = 'https://%s-s2-depot.classic.blizzard.com/'
_DEPOT_HOST_CN = 'https://%s-s2-depot.necdn.leihuo.netease.com/'


def depot_url(region: str, content_hash: str, purpose: str) -> str:
    host = _DEPOT_HOST_CN if region.upper() == 'CN' else _DEPOT_HOST
    return f'{host % region.lower()}{content_hash}.{purpose}'


@dataclass(frozen=True)
class CacheHandle:
    """A 40-byte Battle.net cache handle: purpose, region and content hash."""
    purpose: str
    region: str
    hash: str
    raw: bytes

    SIZE = 40

    @classmethod
    def parse(cls, raw: bytes) -> 'CacheHandle':
        if len(raw) != cls.SIZE:
            raise ValueError(f'Cache handle needs {cls.SIZE} bytes, got {len(raw)}')
        purpose = convert_fourcc(raw[0:4])
        region = convert_fourcc(raw[4:8])
        if not (purpose.isascii() and purpose.isalnum() and region.isascii() and region.isalnum()):
            raise ValueError(f'Cache handle prefix is not two FourCCs: {raw[:8].hex()}')
        return cls(purpose=purpose, region=region, hash=raw[8:].hex(), raw=bytes(raw))

    @property
    def url(self) -> str:
        """Download URL in this handle's own region's depot."""
        return depot_url(self.region, self.hash, self.purpose)
