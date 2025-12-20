import sys
import logging
from colorlog import ColoredFormatter


def setup_logger(verbosity: int = 0, quiet=False):
    log_formatter = ColoredFormatter(
        "%(asctime)s,%(msecs)-3d %(log_color)s%(levelname)-8s%(reset)s %(blue)s%(filename)s:%(lineno)s%(reset)s %(message)s",
        datefmt='%H:%M:%S',
        reset=True,
        log_colors={
            'DEBUG':    'cyan',
            'INFO':     'green',
            'WARNING':  'yellow',
            'ERROR':    'red',
            'CRITICAL': 'bg_red,fg_white',
        },
        secondary_log_colors={},
        style='%'
    )
    console_handler = logging.StreamHandler(sys.stderr)
    console_handler.setFormatter(log_formatter)
    logging.getLogger().addHandler(console_handler)

    assert(0 <= verbosity <= 3)
    logging.getLogger().setLevel(
        [logging.WARN, logging.INFO, logging.DEBUG, logging.NOTSET][verbosity]
    )
    if quiet:
        logging.getLogger().setLevel(logging.CRITICAL)

    return logging.getLogger()
