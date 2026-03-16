import logging
import sys
from typing import Callable
import structlog
from structlog.typing import FilteringBoundLogger

def setup_logger(verbosity: int = 0, quiet=False):
    if quiet:
        verbosity = 0
    else:
        verbosity = verbosity + 1
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.StackInfoRenderer(),
            structlog.dev.set_exc_info,
            structlog.processors.TimeStamper(fmt="%Y-%m-%d %H:%M:%S", utc=False),
            structlog.dev.ConsoleRenderer()
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            [logging.ERROR, logging.WARN, logging.INFO, logging.DEBUG, logging.NOTSET][verbosity]
        ),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(sys.stderr),
        cache_logger_on_first_use=False,
    )


log = structlog.get_logger() # type: FilteringBoundLogger


# import sys
# import logging
# from colorlog import ColoredFormatter


# def setup_logger(verbosity: int = 0, quiet=False):
#     log_formatter = ColoredFormatter(
#         "%(asctime)s,%(msecs)-3d %(log_color)s%(levelname)-8s%(reset)s %(blue)s%(filename)s:%(lineno)s%(reset)s %(message)s",
#         datefmt='%H:%M:%S',
#         reset=True,
#         log_colors={
#             'DEBUG':    'cyan',
#             'INFO':     'green',
#             'WARNING':  'yellow',
#             'ERROR':    'red',
#             'CRITICAL': 'bg_red,fg_white',
#         },
#         secondary_log_colors={},
#         style='%'
#     )
#     console_handler = logging.StreamHandler(sys.stderr)
#     console_handler.setFormatter(log_formatter)
#     logging.getLogger().addHandler(console_handler)

#     assert(0 <= verbosity <= 3)
#     logging.getLogger().setLevel(
#         [logging.WARN, logging.INFO, logging.DEBUG, logging.NOTSET][verbosity]
#     )
#     if quiet:
#         logging.getLogger().setLevel(logging.CRITICAL)

#     return logging.getLogger()
