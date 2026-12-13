# s2repdump: agent instructions

StarCraft II replay parser on Blizzard's s2protocol. Reads `.SC2Replay` files and prints JSON. User documentation is [README.md](README.md); keep it in step with behaviour changes.

## Layout
- `s2repdump/reader.py`: loads a replay, picks the protocol module, builds participants, banks and the battle lobby.
- `s2repdump/parser.py`: `parse_replay()` and the lazily computed sections (`ReplayDump` in `types.py`).
- `s2repdump/battlelobby.py`, `battlelobby_fallback.py`: decoder for `replay.server.battlelobby`; `handles.py`: FourCC and cache handles.
- `s2repdump/bank.py`: bank rebuild. `s2repdump/bin/dump.py`: the CLI.
- `tests/`: pytest; `tests/conftest.py` holds the replay helpers.

## Setup and tests
```bash
python3.14 -m venv .venv && .venv/bin/pip install -e ".[tests]"
.venv/bin/python -m pytest                                    # offline tests
S2REPDUMP_REPLAYS=/path/to/replays .venv/bin/python -m pytest # plus replay-based tests
```
CI (`.github/workflows/tests.yml`) runs the offline suite on Python 3.14 for pushes to `master` and for pull requests.

## Rules
- Never commit replays, dumps, bank files or anything containing BattleTags, toon handles, player names or chat. Keep local output under `scratchpad/` (ignored).
- Log messages must not include player names, handles or BattleTags; use uids or slot numbers.
- `s2repdump/protocols/` (Blizzard's modules) and `s2repdump/battlelobby_types.py` (generated) are vendored. Do not edit them by hand.
- Do not tighten the `s2protocol ~= 5.0.14` pin: newer 5.0.x releases add newer SC2 builds.
- Tests that need replays must go through `replay_path()`, `any_replay()` or the `replay_file` parameter so they skip without `S2REPDUMP_REPLAYS`.

## Conventions
- Commit subjects use conventional types without a scope: `feat: ...`, `fix: ...`, `chore: ...`.
- Add an offline test for every behaviour change that can be tested without a replay.
