"""Inferred battle-lobby layouts for older replay builds.

These are patches to the vendored 94137 BSN table, not extracted BSN schemas.
They were inferred by checking full bit consumption, map IDs, and participant
identities across replay builds 47185–84643. Profile IDs are the first observed
replay base builds using each layout. Keep them separate from
``battlelobby_types.py`` so re-vendoring cannot erase them.
"""

from s2repdump.battlelobby_types import PROTOCOL_ROOTS, PROTOCOL_TYPES


ROOT = PROTOCOL_ROOTS[94137]


def _omit(table: dict, type_id: int, names: tuple[str, ...]) -> None:
    kind, args = table[type_id]
    if kind != '_struct':
        raise ValueError(f'expected a struct at type {type_id}')
    fields = args[0]
    found = {field[0] for field in fields}
    if not set(names) <= found:
        raise ValueError(f'missing fields in type {type_id}: {set(names) - found}')
    table[type_id] = ('_struct', [[field for field in fields if field[0] not in names]])


def _profile(*, premium: bool, scaled_rating: bool, client_tail: int,
             license_bits: int, brutal_retry: bool) -> dict:
    table = dict(PROTOCOL_TYPES[94137])
    _omit(table, 8085, ('m_teamNames',))
    _omit(table, 8035, ('m_versionUploadTime', 'm_firstPublicPublishTime'))
    if not premium:
        _omit(table, 8085, ('m_premiumInfo',))
    if not scaled_rating:
        _omit(table, 976, ('m_scaledRating',))
    if client_tail:
        _, args = table[976]
        _omit(table, 976, tuple(field[0] for field in args[0][-client_tail:]))
    table[4569] = ('_array', [(0, license_bits), 1203])
    if not brutal_retry:
        _omit(table, 8108, ('m_brutalPlusRetryData',))
    return table


PROFILES = {
    47185: _profile(premium=False, scaled_rating=False, client_tail=6,
                    license_bits=9, brutal_retry=False),
    54518: _profile(premium=False, scaled_rating=True, client_tail=6,
                    license_bits=9, brutal_retry=False),
    64469: _profile(premium=True, scaled_rating=True, client_tail=6,
                    license_bits=9, brutal_retry=False),
    70154: _profile(premium=True, scaled_rating=True, client_tail=6,
                    license_bits=13, brutal_retry=False),
    75689: _profile(premium=True, scaled_rating=True, client_tail=5,
                    license_bits=13, brutal_retry=False),
    77379: _profile(premium=True, scaled_rating=True, client_tail=0,
                    license_bits=16, brutal_retry=True),
    # The 94137 layout already fits these records, but early instances contain
    # all-zero cache-handle sentinels rejected by the strict vendored decoder.
    81009: dict(PROTOCOL_TYPES[94137]),
}


# Ranges with real replay samples. Builds in gaps have no preferred profile;
# a failed hint also triggers a search of the remaining profiles.
OBSERVED_RANGES = (
    (47185, 53644, 47185),
    (54518, 63454, 54518),
    (64469, 69232, 64469),
    (70154, 75025, 70154),
    (75689, 76114, 75689),
    (77379, 78285, 77379),
    (81009, 84643, 81009),
)


def profile_for_replay_build(replay_build: int) -> int | None:
    for first, last, profile in OBSERVED_RANGES:
        if first <= replay_build <= last:
            return profile
    return None
