import json
import dataclasses


def enum(cls):
    keys = dict((getattr(cls, i), i) for i in dir(cls) if not i.startswith('__'))
    values = dict((i, getattr(cls, i)) for i in dir(cls) if not i.startswith('__'))

    def attr(_self, v):
        return values[v]

    def item(_self, v):
        return keys[v]

    cls.__getattr__ = attr
    cls.__getitem__ = item
    self = cls()
    return self


def to_json(data):
    def defs(d):
        if dataclasses.is_dataclass(d) and not isinstance(d, type):
            return dataclasses.asdict(d)
        else:
            return str(d)
    return json.dumps(data, indent=4, sort_keys=False, ensure_ascii=False, default=defs)
