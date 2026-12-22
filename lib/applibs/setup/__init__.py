# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Share setup steps and their current state between a screen and a web page."""

import os as _os
import sys as _sys

try:
    from _thread import allocate_lock as _allocate_lock
except ImportError:
    _allocate_lock = None


class Field:
    """Describe an input, its current value and any available choices."""

    def __init__(self, id, label, kind="text", value=None, choices=None, web_only=False):
        self.id, self.label, self.kind = id, label, kind
        self.value, self.choices, self.web_only = value, choices, web_only


class Step:
    """Describe one step. Read its fields and completion from its real store."""

    def __init__(self, id, title, *, fields, apply, done, available=lambda: True):
        self.id, self.title = id, title
        self.fields, self.apply, self.done, self.available = fields, apply, done, available


class Result:
    """Report an outcome. For a waiting result, call then once after replying."""

    def __init__(self, ok=True, message="", *, wait=False, then=None):
        if (wait and not callable(then)) or (not wait and then is not None):
            raise ValueError("Give a callback for a waiting result")
        self.ok, self.message, self.wait, self.then = ok, message, wait, then


_steps = {}
_skipped = set()
_busy = None
_lock = _allocate_lock() if _allocate_lock else None


def register(step):
    """Register a step by its ID, keeping its position if it replaces another."""
    _steps[step.id] = step


def unregister(id):
    """Remove a step and clear its skip for this session."""
    _steps.pop(id, None)
    _skipped.discard(id)


def snapshot():
    """Return the visible steps in registration order, with fresh store state."""
    return [{"id": s.id, "title": s.title, "fields": s.fields(), "done": s.done(),
             "skipped": s.id in _skipped, "busy": _busy == s.id}
            for s in tuple(_steps.values()) if s.available()]


def pending():
    """Return whether any visible step is unfinished and unskipped."""
    return any(s.id not in _skipped and s.available() and not s.done() for s in _steps.values())


def skip(id):
    """Skip a registered step for this session."""
    if id not in _steps:
        raise KeyError(id)
    _skipped.add(id)


def _release():
    global _busy
    _busy = None
    if _lock is not None:
        _lock.release()


def submit(id, values):
    """Apply a visible step, holding off other changes until its work ends."""
    global _busy
    if (_lock is not None and not _lock.acquire(False)) or _busy is not None:
        return Result(False, "Setup is busy")
    _busy = id
    deferred = False
    try:
        step = _steps.get(id)
        if step is None or not step.available():
            return Result(False, "This step is unavailable")
        result = step.apply(values)
        if result.wait:
            callback = [result.then]

            def finish():
                try:
                    work = callback.pop()
                except IndexError:
                    return Result(False, "This change has already run")
                try:
                    return work()
                except (OSError, ValueError) as exc:
                    return Result(False, str(exc))
                finally:
                    _release()

            result.then = finish
            deferred = True
        return result
    except (KeyError, OSError, ValueError) as exc:
        return Result(False, str(exc))
    finally:
        if not deferred:
            _release()


def discover(launcher):
    """Register setup steps for apps in the launcher's catalog."""
    try:
        import _appkit_apps
        frozen = getattr(_appkit_apps, "_SETUP_STEPS", ())
    except ImportError:
        frozen = ()
    for name in launcher.names:
        if launcher.is_script(name):
            continue
        path = launcher.module(name) + ".setupstep"
        if path in frozen or _on_disk(path):
            register(__import__(path, None, None, ("step",)).step())


def _on_disk(module):
    relative = module.replace(".", "/")
    for root in _sys.path:
        path = (root + "/" if root else "") + relative
        for suffix in (".py", ".mpy"):
            try:
                _os.stat(path + suffix)
                return True
            except OSError:
                pass
    return False


from . import steps

for _factory in (steps.wifi, steps.name, steps.assistant):
    register(_factory())
