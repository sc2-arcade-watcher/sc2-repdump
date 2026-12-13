"""Command-line parsing. Offline: no replay is opened."""

import pytest

from s2repdump.bin.dump import ALL, ALL_SECTIONS, EDataSection, build_parser, resolve_sections


def parse(*argv):
    args = build_parser().parse_args(['game.SC2Replay', *argv])
    return resolve_sections(args.decode)


def test_default_is_info():
    assert parse() == [EDataSection.INFO]


def test_all_selects_every_section():
    assert set(parse('-d', ALL)) == set(EDataSection)
    assert set(parse('-d', 'info', ALL)) == set(EDataSection)


def test_section_groups_cover_the_enum():
    assert ALL_SECTIONS == set(EDataSection)


def test_named_sections():
    assert parse('-d', 'players', 'battlelobby', '-d', 'chat') == [
        EDataSection.PLAYERS, EDataSection.BATTLELOBBY, EDataSection.CHAT]


def test_unknown_section_is_rejected(capsys):
    with pytest.raises(SystemExit):
        parse('-d', 'match')
    assert "invalid choice: 'match'" in capsys.readouterr().err
