from importlib.metadata import version, PackageNotFoundError


def s2repdump_version() -> str:
    try:
        return version('s2repdump')
    except PackageNotFoundError:
        return 'dev'


def s2protocol_version():
    import s2protocol.build
    return s2protocol.build.game_version()
