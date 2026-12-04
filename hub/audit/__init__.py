"""Audit logging. Use `from hub.audit import record`."""


def record(*args, **kwargs):
    from hub.audit.service import record as _record

    return _record(*args, **kwargs)
