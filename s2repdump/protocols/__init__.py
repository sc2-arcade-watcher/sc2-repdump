"""Vendored protocol modules that upstream `s2protocol` (PyPI) does not ship, or ships broken.

Two groups, both taken from the original Blizzard release tree (2013 for WoL, 2015 for
the 3.x builds) rather than upstream's regenerated copies:

- builds < 24944 (WoL, HotS beta): upstream's regenerations set
  `replay_userid_typeid = None` for these, so `decode_replay_game_events` throws on the
  first event. The originals carry `replay_playerid_typeid = 8` (`m_playerId`, a 5-bit
  1-based id) and emit `_playerid` per game event — the shape `reader.setup_banks`
  consumes when `ProtoFeatures.user_id_driven` is off.
- builds 34784–57218 (3.0–3.17): simply absent from the PyPI package, so a replay from
  that era fell back to the nearest build and decoded by luck.
- `ALIASES`: builds that have no module anywhere because their spec is identical to an
  older build's; resolved to that build before any lookup.

`reader.load_protocol` prefers these for the first group and upstream for everything
else, using this directory only to fill upstream's gaps. Only `from decoders import *`,
`iteritems()` and a bytes `strip()` were touched. See LICENSE alongside (MIT, Blizzard
Entertainment).
"""
import importlib
import os
import re

_PATTERN = re.compile(r'^protocol([0-9]+)\.py$')

# Base builds whose protocol spec is byte-identical to an older build's, so Blizzard never
# published a module for them. Newer build → the build whose module to use. Taken from
# icza/s2prot's `build/Duplicates` (https://github.com/icza/s2prot/tree/master/build),
# which derives them by diffing the generated specs.
ALIASES = {
    57490: 54724,
    76811: 75800,
    79998: 77379,
    80188: 77379,
    81102: 80949,
    81433: 80949,
    89165: 80949,
    91046: 80949,
    92138: 80949,
    94137: 80949,
    95841: 80949,
}


def list_builds():
    """Base builds resolvable here — vendored modules plus aliases — ascending."""
    files = {
        int(m.group(1))
        for m in (_PATTERN.match(f) for f in os.listdir(os.path.dirname(__file__)))
        if m
    }
    return sorted(files | set(ALIASES))


def resolve(build_version):
    """The build whose module actually serves `build_version` (itself unless aliased)."""
    return ALIASES.get(build_version, build_version)


def build(build_version):
    """Import the vendored module for `build_version`; ImportError if absent."""
    return importlib.import_module(f'{__name__}.protocol{resolve(build_version):05d}')
