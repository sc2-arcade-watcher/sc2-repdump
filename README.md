# s2repdump

StarCraft II replay parser built on Blizzard's [s2protocol](https://github.com/Blizzard/s2protocol).
It reads a `.SC2Replay` (an MPQ archive of bit-packed sections) and prints structured JSON:
players, lobby, chat, banks, and the server's battle lobby record. It does not launch the game.

⚠️ **Intended as a reference implementation and for prototyping. It is slow, so it is not
recommended for production use on large replay sets.**

The 1.x line is in this repository's history; 2.x changes the command-line interface and
outputs JSON only.

## Install

Requires Python 3.14, the only version tested.

```bash
pip install git+https://github.com/sc2-arcade-watcher/sc2-repdump
```

## Usage

```bash
s2repdump <file.SC2Replay> -d <section>...   # file first, then sections
```

```bash
s2repdump game.SC2Replay                                  # info (the default)
s2repdump game.SC2Replay -q -J -d players battlelobby     # identities + server lobby
s2repdump game.SC2Replay -q -J -d battlelobby --metadata  # + bit ranges and raw bytes
```

| Option | Effect |
|---|---|
| `-d`, `--decode` | Sections to output. Repeatable; takes several names. |
| `-J`, `--json-compact` | Compact JSON, one object per line. |
| `-q`, `--quiet` / `-v` | Errors only / more verbose log (`-vv` for debug). |
| `--metadata` | Add decode diagnostics to `battlelobby`. |
| `--strict` | Turn lenient fallbacks into errors (see below). |
| `--sc2bank-compact` | Emit `sc2banks` as compact XML. |

JSON goes to stdout and the log to stderr.

From Python:

```python
from s2repdump.parser import parse_replay

rep = parse_replay("game.SC2Replay", strict=False)
rep.info, rep.players, rep.chat, rep.battle_lobby
```

## Sections

| Section | Contents |
|---|---|
| `info` | Map title, client version, `base_build`, region, duration, start time (Unix). |
| `players` | Participants: handle, clan, BattleTag, toon name, colour, result, team. |
| `lobby` | Resource handles (depot URLs) found in the battle lobby record. |
| `battlelobby` | The decoded battle lobby record; see below. |
| `attributes` | Game attributes: game-wide and per-player, keyed `namespace/attribute-id`. Ids are not resolved to names. |
| `chat` | Chat messages with gameloop, game time (H:MM:SS), author uid and recipient. |
| `banks` / `sc2banks` | `banks`: per-bank summary (name, owner uid, sizes, section and key counts, signed). `sc2banks`: each bank rebuilt from game events as `SC2Bank` XML, with expected and computed signature. |
| `fingerprint` | Deterministic hash for deduplicating re-uploads. |

Raw protocol sections, undecorated: `r_header`, `r_details`, `r_initdata`, `r_attributes`,
`r_tracker`, `r_game`, `r_message`. `all` selects every section, raw ones included.

Structured sections print as one JSON object keyed by section name. Raw sections follow as
separate JSON documents, and event streams print one document per event (one per line with
`-J`).

`--strict` turns two lenient paths into errors: the nearest-build fallback for a replay
build with no protocol module, and a battle lobby record that does not decode.

## Battle lobby

`replay.server.battlelobby` holds one bit-packed
`Battlenet::Event::S2GameEngine::OnlineStartGameRequest`: what the Battle.net server sent
every client at game start. `-d battlelobby` prints it as JSON with the record's own nesting:

```
StartGameRequest
  StartRequest        m_map (local cache paths), m_mapCacheHandles, m_definitionList, m_workingSet, m_debugFlags
  m_mapLink           m_extraEntries[]: {m_handle: {m_id, m_version}, m_type}  (DEPENDENCY = 2, map = 0)
  m_mapInfoList[]     per document: m_handle, m_mapVersion, m_authorToonName/Handle,
                      m_versionUploadTime, m_firstPublicPublishTime, m_extraDependencies, ...
  m_headerCacheHandles, m_resourceMap, m_accessMatrix
m_randomSeed, m_clientId, m_instanceHandle {m_instanceId, m_serverLabel, m_serverEpoch}, ...
m_clientInfoList[]    per client: m_playerScope, m_clientId, m_toonHandle, m_toonName,
                      m_accountNickname (BattleTag), m_clanTag, m_clientBuildVersion, leagues, ...
```

The format is described in
[battlelobby-schema.md](https://github.com/sc2-arcade-watcher/sc2-file-format-docs/blob/main/battlelobby-schema.md).

A map handle's `m_version` packs `m_major << 16 | m_minor`. Times are Unix epochs. In JSON:

- Readable bytes are text. Other bytes are `{"base64": "..."}`.
- A cache handle is `{purpose, region, hash, url}`.
- An all-zero cache-handle sentinel in an older record is `null`.
- A FourCC is text when it is printable ASCII (`"S2"`), and its integer value otherwise.
  Locale ids, map labels and the program id inside client toon handles are not ASCII.

`--metadata` wraps the section as `{data, metadata}`:

```json
{
  "data": { "StartGameRequest": {}, "m_clientInfoList": [] },
  "metadata": {
    "schema": 96883,
    "schema_source": "vendored BSN",
    "length_bytes": 4096,
    "field_ranges": {
      "StartGameRequest.StartRequest": { "offset_bits": 0, "length_bits": 1234 }
    },
    "padding_bits": 3,
    "raw_hex": "..."
  }
}
```

`field_ranges` goes two levels deep. `schema_source` is `vendored BSN` or `inferred fallback`.

Clients are matched to participants by toon handle (also recorded in `replay.details`); the
names must then agree or nothing is copied. That match fills `battle_tag` and `toon_name` in `players`. If the record does
not decode, a warning is logged, `battlelobby` is `null`, and a byte-pattern scan supplies
BattleTags instead. With `--strict` this is an error.

### Schema selection

The record's layout comes from the game's BSN protocol tables (BSN is Battle.net's internal
protocol; its build numbers are client builds, such as 94137). They differ between Battle.net
builds, and nothing in a replay says which build wrote it. The decoder therefore
searches:

1. Every vendored schema. `s2repdump/battlelobby_types.py` holds them, extracted from the
   game client's protocol tables: BSN builds 94137 and 96883 (96921 is an alias of 96883).
2. If none fits, the inferred older profiles in `battlelobby_fallback.py`. The replay's
   base build picks the first profile to try.

A schema fits when it decodes without error, consumes the record to its last byte and leaves
fewer than 8 padding bits, all zero. Exactly one vendored schema must fit; two is an error.
Fallback profiles must also pass basic map and client checks.

Fallback profiles are inferred from observed replays, not taken from the client. They cover
replay base builds 47185–78285, and 81009–84643 through the 94137 layout read leniently (an
all-zero cache handle is accepted and becomes `null`). Builds between 78285 and 81009 are
unobserved. Older records omit
some later map-info fields, including upload timestamps, so check for field presence.

`decode_battle_lobby(content, protocol_build=N)` selects a vendored schema explicitly and
skips the search.

## Vendored replay protocols

`s2protocol` from PyPI selects a module by the replay's `base_build`. `s2repdump/protocols/`
fills three gaps:

- **Builds below 24944 (Wings of Liberty and the Heart of the Swarm beta).** Upstream's modules cannot decode game events;
  the original Blizzard ones can, and are preferred there.
- **Builds 34784–57218 (3.0–3.17).** Missing from PyPI.
- **Aliases.** Builds whose spec equals an older one's, so no module exists for them (from
  [icza/s2prot](https://github.com/icza/s2prot/tree/master/build)).

A build with no module falls back to the nearest one (the next newer one for builds above
70000), unless `--strict` is set.
Wings of Liberty replays have no battle lobby record (so no BattleTags) and no tracker events.

## Privacy

Replays contain BattleTags, account handles, chat and bank data of every player in the game.
Treat the output as personal data. Do not publish replays or dumps without the players' consent.

## Testing

```bash
pip install -e ".[tests]"
python -m pytest                                    # offline tests only
S2REPDUMP_REPLAYS=/path/to/replays python -m pytest # plus replay-based tests
```

No replay fixtures ship with the repository, because replays contain player data.
Replay-based tests run only when `S2REPDUMP_REPLAYS` points at a local directory of
replays. Otherwise they skip. Tests parametrized over `replay_file` run on any replays found;
a few name specific files and skip unless those are present.

## Known warts

- **`-d header` prints nothing.** It is listed as a section but has no handler. Use `r_header`.
- **`lobby.players` is always `null`.** Identities are in `players` and `battlelobby`.
- **`s2protocol ~= 5.0.14` is deliberately not an exact pin.** It admits later 5.0.x releases,
  which are what add newer SC2 builds.
- **`_imp_compat.py`** exists because `s2protocol` calls `imp.find_module`, which was removed
  in Python 3.12. Importing `s2repdump` installs the shim as `sys.modules['imp']`; a script
  that imports `s2protocol` first, or without `s2repdump`, needs its own.

## License

MIT; see [LICENSE](LICENSE). The protocol modules in `s2repdump/protocols/` come from
Blizzard's s2protocol and keep its MIT notice (Copyright (c) 2013 Blizzard Entertainment);
see [s2repdump/protocols/LICENSE](s2repdump/protocols/LICENSE).
