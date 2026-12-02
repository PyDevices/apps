# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A stand-in for ``usdl2``'s joystick calls, for the Gamepad tests.

`FakeSdl.plug` adds a pad and `unplug` takes it away again; the pad's
``buttons``, ``axes`` and ``hats`` lists are what SDL reads from it.
"""

SDL_INIT_JOYSTICK = 0x200
SDL_INIT_VIDEO = 0x20


class FakeJoystick:
    def __init__(self, name, axes=6, buttons=11, hats=1):
        self.name = name
        self.axes = [0] * axes
        self.buttons = [0] * buttons
        self.hats = [0] * hats
        self.attached = True


class FakeSdl:
    SDL_INIT_JOYSTICK = SDL_INIT_JOYSTICK
    SDL_INIT_VIDEO = SDL_INIT_VIDEO
    SDL_IGNORE = 0
    SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS = "SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"

    def __init__(self, video=False, fail=False):
        self.pads = []
        self.inited = SDL_INIT_VIDEO if video else 0
        self.fail = fail
        self.hints = {}
        self.events = 1
        self.updates = 0
        self.opened = []

    def plug(self, pad):
        self.pads.append(pad)
        return pad

    def unplug(self, pad):
        pad.attached = False
        self.pads.remove(pad)

    def SDL_SetHint(self, name, value):
        self.hints[name] = value

    def SDL_GetError(self):
        return "no joystick driver"

    def SDL_InitSubSystem(self, flags):
        if self.fail:
            return -1
        self.inited |= flags
        return 0

    def SDL_QuitSubSystem(self, flags):
        self.inited &= ~flags

    def SDL_WasInit(self, flags):
        return self.inited & flags

    def SDL_JoystickEventState(self, state):
        self.events = state
        return state

    def SDL_JoystickUpdate(self):
        self.updates += 1

    def SDL_NumJoysticks(self):
        return len(self.pads)

    def SDL_JoystickOpen(self, index):
        pad = self.pads[index]
        self.opened.append(pad)
        return pad

    def SDL_JoystickClose(self, pad):
        self.opened.remove(pad)

    def SDL_JoystickName(self, pad):
        return pad.name

    def SDL_JoystickGetAttached(self, pad):
        return 1 if pad.attached else 0

    def SDL_JoystickNumAxes(self, pad):
        return len(pad.axes)

    def SDL_JoystickNumButtons(self, pad):
        return len(pad.buttons)

    def SDL_JoystickNumHats(self, pad):
        return len(pad.hats)

    def SDL_JoystickGetAxis(self, pad, i):
        return pad.axes[i]

    def SDL_JoystickGetButton(self, pad, i):
        return pad.buttons[i]

    def SDL_JoystickGetHat(self, pad, i):
        return pad.hats[i]
