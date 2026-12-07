# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A Python prompt on a vtterm terminal, for CPython, which has no ``os.dupterm``.

`Prompt` takes the bytes typed on a keyboard, edits the line, and runs what
is entered in ``__main__``'s globals, as CPython's own interactive prompt
does (``code.InteractiveInterpreter``): ``>>>`` and ``...``, the value of an
expression, tracebacks, ``input()``, and Tab to complete a name. Up and Down
bring back earlier lines.

What's entered runs on a thread of its own, so the screen keeps drawing and
Ctrl-C interrupts a program that's running: at once in Python code, and when
the call it's waiting in returns otherwise (``time.sleep``). What that
thread prints is drawn on the terminal; what the rest of the program prints
goes where it went before.

A browser page (Pyodide) can't start a thread, so there what's entered runs
at once, on the page's own thread: the screen waits for it, Ctrl-C can't
stop it, and ``input()`` reads end of input.

Only CPython runs it.
"""

import code
import rlcompleter
import sys
import threading
import traceback

import __main__

#: Whether what's entered runs on a thread of its own: not in a page.
THREADS = sys.platform != "emscripten"
if THREADS:
    import ctypes  # to interrupt that thread
else:
    ctypes = None

PS1 = ">>> "
PS2 = "... "
#: How many entered lines Up and Down page through.
HISTORY = 100


class _Stream:
    """``sys.stdout``, ``sys.stderr`` or ``sys.stdin`` while the prompt is
    open: the prompt's own thread reads and writes the terminal, every other
    thread the stream it had."""

    def __init__(self, prompt, real):
        self._prompt = prompt
        self._real = real

    def _ours(self):
        return threading.get_ident() == self._prompt._ident

    def write(self, text):
        if self._ours():
            self._prompt._emit(text)
            return len(text)
        return self._real.write(text)

    def flush(self):
        if not self._ours() and self._real is not None:
            self._real.flush()

    def readline(self, size=-1):
        if self._ours():
            return self._prompt._read_line()
        return self._real.readline(size)

    def isatty(self):
        return False

    def __getattr__(self, name):
        return getattr(self._real, name)


class _Interpreter(code.InteractiveInterpreter):
    """Tracebacks on the terminal even where the program has its own
    ``sys.excepthook``, and without this module's own frame."""

    def showtraceback(self):
        kind, value, tb = sys.exc_info()
        self.write("".join(traceback.format_exception(kind, value, tb.tb_next)))

    def showsyntaxerror(self, filename=None):
        kind, value, _ = sys.exc_info()
        self.write("".join(traceback.format_exception_only(kind, value)))


class Prompt:
    """CPython's interactive prompt, drawn on a terminal.

    Args:
        terminal (Terminal): Where the prompt and what runs at it are drawn.
        namespace (dict): The globals what's entered runs in;
            ``__main__``'s when None.
    """

    def __init__(self, terminal, namespace=None):
        self.terminal = terminal
        terminal.parser.onlcr = True
        self.namespace = __main__.__dict__ if namespace is None else namespace
        self.interpreter = _Interpreter(self.namespace)
        self.interpreter.write = self._emit  # tracebacks and syntax errors
        self._completer = rlcompleter.Completer(self.namespace)
        self._lock = threading.Lock()
        self._out = []
        self._source = []
        self._line = ""
        self._pos = 0
        self._history = []
        self._back = 0
        self._esc = b""
        self._thread = None
        self._ident = None
        self._lines = []  # lines entered while the program waits in input()
        self._wanted = threading.Condition(self._lock)
        self._streams = None

    # -- the terminal ------------------------------------------------------------

    def start(self, banner=None):
        """Take over ``sys.stdout``, ``sys.stderr`` and ``sys.stdin`` for the
        prompt's thread, and show the banner and the first prompt."""
        self._streams = (sys.stdout, sys.stderr, sys.stdin)
        sys.stdout = _Stream(self, sys.stdout)
        sys.stderr = _Stream(self, sys.stderr)
        sys.stdin = _Stream(self, sys.stdin)
        if banner is None:
            banner = "Python %s on %s\n" % (sys.version.split()[0], sys.platform)
        self._emit(banner)
        self._emit(PS1)

    def stop(self):
        """Give the streams back and stop what's running."""
        self.interrupt()
        if self._streams is not None:
            sys.stdout, sys.stderr, sys.stdin = self._streams
            self._streams = None

    @property
    def running(self):
        """True while something entered at the prompt runs."""
        return self._thread is not None

    def _emit(self, text):
        with self._lock:
            self._out.append(text)

    def refresh(self):
        """Draw what's been printed since the last call; give the prompt back
        once a program has finished. Call it from a timer on the main thread."""
        thread = self._thread
        if thread is not None and not thread.is_alive():
            self._thread = self._ident = None
            self._emit(PS1)
        with self._lock:
            out, self._out = self._out, []
        if out:
            self.terminal.feed("".join(out).encode("utf-8", "replace"))
        self.terminal.answers()  # what a program asked the terminal: nothing here reads it
        self.terminal.render()

    # -- typing --------------------------------------------------------------------

    def push(self, data):
        """Take bytes typed on the keyboard."""
        for b in bytes(data):
            if self._esc:
                self._esc += bytes((b,))
                if b >= 0x40 and len(self._esc) > 2 or (len(self._esc) == 2 and b not in b"[O"):
                    self._escape(self._esc)
                    self._esc = b""
            elif b == 0x1B:
                self._esc = b"\x1b"
            elif b == 0x03:
                self._ctrl_c()
            elif b == 0x04:
                self._ctrl_d()
            elif b in (0x0D, 0x0A):
                self._enter()
            elif b in (0x7F, 0x08):
                self._backspace()
            elif b == 0x09:
                self._tab()
            elif b >= 0x20:
                self._insert(chr(b))

    def _redraw(self, old_tail=0):
        # From the cursor: the rest of the line, blanks over what it was,
        # then back to the cursor.
        tail = self._line[self._pos :]
        extra = max(0, old_tail - len(tail))
        out = tail + " " * extra
        back = len(out)
        if back:
            out += "\x1b[%dD" % back
        self._emit(out)

    def _insert(self, text):
        old = len(self._line) - self._pos
        self._line = self._line[: self._pos] + text + self._line[self._pos :]
        self._pos += len(text)
        self._emit(text)
        if old:
            self._redraw(old)

    def _backspace(self):
        if not self._pos:
            return
        old = len(self._line) - self._pos
        self._line = self._line[: self._pos - 1] + self._line[self._pos :]
        self._pos -= 1
        self._emit("\b")
        self._redraw(old + 1)

    def _replace(self, line):
        """Put *line* in place of the one being typed."""
        self._emit("\b" * self._pos + "\x1b[K" + line)
        self._line, self._pos = line, len(line)

    def _escape(self, seq):
        last = seq[-1:]
        if last == b"A":
            if self._back < len(self._history):
                self._back += 1
                self._replace(self._history[-self._back])
        elif last == b"B":
            if self._back > 0:
                self._back -= 1
                self._replace(self._history[-self._back] if self._back else "")
        elif last == b"C":
            if self._pos < len(self._line):
                self._pos += 1
                self._emit("\x1b[C")
        elif last == b"D":
            if self._pos > 0:
                self._pos -= 1
                self._emit("\b")
        elif last == b"H":
            self._emit("\b" * self._pos)
            self._pos = 0
        elif last == b"F":
            self._emit(self._line[self._pos :])
            self._pos = len(self._line)
        elif seq == b"\x1b[3~" and self._pos < len(self._line):
            old = len(self._line) - self._pos
            self._line = self._line[: self._pos] + self._line[self._pos + 1 :]
            self._redraw(old)

    def _tab(self):
        if self.running:
            return
        head = self._line[: self._pos]
        start = len(head)
        while start and (head[start - 1].isalnum() or head[start - 1] in "_."):
            start -= 1
        word = head[start:]
        if not word:
            self._insert("    ")  # indent, as at CPython's own prompt
            return
        found = []
        while len(found) < 200:
            match = self._completer.complete(word, len(found))
            if match is None:
                break
            found.append(match)
        if not found:
            return
        common = found[0]
        for match in found[1:]:
            while not match.startswith(common):
                common = common[:-1]
        if len(common) > len(word):
            self._insert(common[len(word) :])
        elif len(found) > 1:
            self._emit("\n" + "  ".join(sorted(set(found))) + "\n" + (PS2 if self._source else PS1) + self._line)
            self._emit("\b" * (len(self._line) - self._pos))

    def _take_line(self):
        line = self._line
        self._line, self._pos, self._back = "", 0, 0
        self._emit("\n")
        return line

    def _enter(self):
        line = self._take_line()
        if self.running:
            with self._wanted:
                self._lines.append(line + "\n")
                self._wanted.notify()
            return
        if line.strip() and (not self._history or self._history[-1] != line):
            self._history = self._history[-(HISTORY - 1) :] + [line]
        self._source.append(line)
        source = "\n".join(self._source)
        try:
            compiled = self.interpreter.compile(source, "<stdin>", "single")
        except (OverflowError, SyntaxError, ValueError):
            self._source = []
            self.interpreter.showsyntaxerror("<stdin>")
            self._emit(PS1)
            return
        if compiled is None:
            self._emit(PS2)
            return
        self._source = []
        if not THREADS:
            # The page's thread is the only one: run here, and the prompt
            # comes back when it's done.
            self._ident = threading.get_ident()
            try:
                self._run(compiled)
            finally:
                self._ident = None
            self._emit(PS1)
            return
        thread = threading.Thread(target=self._run, args=(compiled,), daemon=True)
        self._thread = thread
        thread.start()
        self._ident = thread.ident

    def _run(self, compiled):
        self._ident = threading.get_ident()
        try:
            self.interpreter.runcode(compiled)
        except SystemExit:
            self._emit("SystemExit: the prompt stays open\n")

    def _ctrl_c(self):
        if self.running:
            self.interrupt()
            return
        self._line, self._pos, self._back, self._source = "", 0, 0, []
        self._emit("\nKeyboardInterrupt\n" + PS1)

    def _ctrl_d(self):
        if self.running and not self._line:
            with self._wanted:
                self._lines.append("")  # end of input
                self._wanted.notify()

    def interrupt(self):
        """Raise KeyboardInterrupt in what's running, if anything is."""
        ident = self._ident
        if ident is not None and self._thread is not None:
            ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(ident), ctypes.py_object(KeyboardInterrupt))
            with self._wanted:
                self._wanted.notify_all()

    def _read_line(self):
        """The next line typed, for ``input()`` in the prompt's thread."""
        if not THREADS:
            return ""  # nothing can be typed while the page's thread waits here
        with self._wanted:
            while not self._lines:
                self._wanted.wait(0.1)
            return self._lines.pop(0)
