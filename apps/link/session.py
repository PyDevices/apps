# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run one Link mode on the app's scope."""

import lvgl as lv
import medialink
import multimer
from audiodev import AudioFormat
from omnipython import events, keys

from applibs.app import connections, linkapps, linklisten, services
from applibs.app.shell import is_round
from applibs.app.worker import shared, threads
from applibs.ui import look as ui

from .modes import RATE, TALK_MS, hands_free_voice, roles, room_voice

LOOK_MS = 3000
ACTIVATE_KEYS = (keys.K_RETURN, keys.K_KP_ENTER, keys.K_RETURN2, keys.K_SPACE)
MODIFIER_KEYS = tuple(key for _, key in keys.HID_MODIFIERS)
BUTTONS = {
    "talk": "Hold to talk", "door_video": "Hold to talk", "inside": "Hold to answer",
    "ring": "Ring", "answer": "Hold to answer",
}
HINTS = {
    "ring": "Ring, then speak.",
    "answer": "A ring plays a chime.",
}


def close_device(device):
    if device is not None:
        close = getattr(device, "deinit", None) or getattr(device, "close", None)
        if close is not None:
            try:
                close()
            except Exception as exc:
                print("Link couldn't close a device:", exc)


def _close_finder(finder):
    try:
        close_device(finder)
    finally:
        linkapps._closing_finders.remove(finder)


class SilentSpeaker:
    """Discard sound on a sender without audio output.

    Older Intercoms clear the whole media inbox with no speaker. Using a
    sink discards just audio and leaves the picture and event queues intact.
    """

    def open(self):
        pass

    def close(self):
        pass

    def try_write(self, pcm):
        return len(pcm)

    def queued_size(self):
        return 0


class Session:
    """Own one mode's peer search, media and controls until its scope closes."""

    def __init__(self, scope, mode, title, setup, status, area, group, change):
        self.scope = scope
        self.mode = mode
        self.title = title
        self.setup = setup
        self.status = status
        self.group = group
        self.change = change
        self.name, self.peer, self.control = roles(mode, setup)
        self.with_video = mode in ("video_doorbell", "videophone", "surveillance_camera")
        self.link = self.finder = self.intercom = self.video = None
        self.sound = self.voice = self.chime = self.pin = None
        self.worker = self.found = self.search_lock = None
        self.finder_pending = True
        self.discovery_claimed = False
        self.searching = self.closed = False
        self.window_key = self.keypad = None
        self.pressed = self.window_held = self.touch_held = self.refused = False
        self.alive = self.floor = self.rang = self.sound_started = None
        self.mic_error = False
        self.sent = self.played = self.spurts = 0
        self.looked = multimer.ticks_add(multimer.ticks_ms(), -LOOK_MS)
        self.area = area

    def start(self):
        scope = self.scope
        x, y, w, h = self.area
        self.talk = None
        self.notice_height = 0
        round_screen = is_round()
        receives_video = self.with_video and self.control not in ("stream", "door_video")
        if self.control in BUTTONS:
            self.talk, _ = ui.hold_button(scope.root, BUTTONS[self.control], self.touch,
                                          h=32, font=ui.small, color=ui.PANEL)
            button_width = min(w, 136 if round_screen and receives_video else 180)
            self.talk.set_width(button_width)
            self.talk.set_pos(x + (w - button_width) // 2, y + h - 32)
            self.group.add_obj(self.talk)
            lv.group_focus_obj(self.talk)
            h -= 36

        # Leave space outside the display driver's drawing rectangle for text.
        rect = (x, y, w, h)
        if receives_video:
            if w >= 440:
                cut = w * 3 // 5
                rect = (x, y, cut, h)
                x, w = x + cut + 8, w - cut - 8
            else:
                cut = max(h // 2, min(68, h - 16))
                rect = (x, y, w, cut)
                y, h = y + cut + 2, h - cut - 2

        self.picture_rect = rect
        dense = receives_video and h < 90
        if dense:
            line_height = ui.tiny.line_height + 3
            h = max(ui.tiny.line_height, ((h + 3) // line_height) * line_height - 3)
        panel = ui.column(scope, y=y, h=h, scroll=True)
        panel.set_x(x)
        panel.set_width(w)
        panel.set_style_pad_all(0, 0)
        panel.set_style_pad_row(3, 0)
        title_font = ui.tiny if dense else (ui.small if ui.compact(scope) else ui.big)
        ui.line(panel, self.title, title_font, ui.WHITE)
        party = self.peer or self.name
        side = self.setup.get("side")
        who = ("%s: %s" % (side[0].upper() + side[1:], party)) if side else ("%s / %s" % (self.name, self.peer))
        ui.line(panel, who, ui.tiny, ui.MUTED)
        self.info = ui.line(panel, HINTS.get(self.control, ""), ui.tiny if dense else ui.small, ui.ACCENT)
        self.stats = ui.line(panel, "", ui.tiny, ui.MUTED)
        if self.with_video:
            self.notice = ui.label(scope.root, "", ui.tiny, ui.WARN)
            self.notice.set_style_bg_color(ui.BG, 0)
            self.notice.set_style_bg_opa(lv.OPA.COVER, 0)
            if round_screen:
                self.notice.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
            self.notice.add_flag(lv.obj.FLAG.HIDDEN)
        else:
            self.notice = ui.line(panel, "", ui.tiny, ui.WARN)
        self.notices = ""
        tight_header = round_screen and getattr(scope, "header", None) is not None
        self.connected = "Live" if tight_header else "Connected"
        if round_screen:
            self.waiting = "Wait" if tight_header else "Waiting"
        else:
            self.waiting = "Waiting for %s" % self.peer if self.peer else "Waiting for a peer"
        self.status.set_text(self.waiting)

        user = "medialink_" + self.mode
        service_name = linkapps.LISTENERS[user]
        listening = services.get(service_name)
        port = self.setup["port"]
        for name in linkapps.LISTENERS.values():
            other = services.get(name)
            if other is not None and other is not listening and other.link is not None and other.setup["port"] == port:
                self.note("Port %d is in use by %s. Choose a different port." % (port, other.title))
                return
        if listening is not None:
            scope.on_close(lambda: listening.release(user))
        scope.on_close(self.close)

        transport = None
        try:
            if listening is not None:
                self.link = listening.handoff(user)
            if self.link is None:
                with getattr(multimer, "uninterrupted", multimer.hold)():
                    transport = medialink.UDPTransport(port)
                    self.link = medialink.Link(transport, retries=3 if self.mode == "doorbell" else 2)
        except Exception as exc:
            close_device(transport)
            missing = "No network sockets" if isinstance(exc, ImportError) else "No network port"
            self.note("%s. %s" % (missing, exc))
            return

        if not self.open_audio():
            self.close()
            return
        if self.with_video:
            from .video import Pictures

            try:
                self.video = Pictures(self, receives_video)
            except Exception as exc:
                self.note("No video. %s" % exc)
            if self.control == "stream" and (self.video is None or self.video.camera is None):
                self.close()
                return
        self.open_finder()
        if self.talk is not None and self.intercom is not None:
            self.bind_button()
        scope.foreground(self.step)

    def note(self, text):
        self.notices += "\n" + text if self.notices else text
        self.notice.set_text(self.notices)
        if self.with_video:
            x, y, w, h = self.picture_rect
            self.notice.set_width(w)
            self.notice.set_height(lv.SIZE_CONTENT)
            self.notice.set_long_mode(lv.label.LONG_MODE.WRAP)
            self.notice.remove_flag(lv.obj.FLAG.HIDDEN)
            self.notice.update_layout()
            self.notice_height = min(h, self.notice.get_height())
            self.notice.set_height(self.notice_height)
            self.notice.set_long_mode(lv.label.LONG_MODE.DOTS)
            self.notice.set_pos(x, y + h - self.notice_height)
            self.notice.move_foreground()
        print("%s: %s" % (self.title, text))

    def picture_area(self):
        x, y, w, h = self.picture_rect
        return x, y, w, h - self.notice_height

    def open_audio(self):
        control = self.control
        needs_mic = control not in ("listen", "watch")
        needs_speaker = control not in ("room", "stream")
        self.sound = connections.Sound(self.scope, AudioFormat(RATE, 1, 16),
                                       mic=needs_mic, speaker=needs_speaker, on_error=self.note)
        mic = speaker = voice = None
        try:
            if control == "room":
                voice = room_voice(medialink)
            elif control == "voice":
                voice = hands_free_voice(medialink, self.setup.get("wake_word"))
            elif control == "ring":
                self.voice = medialink.VoiceActivity(RATE)
            elif control == "answer":
                from applibs.app.linklisten import chime

                self.chime = chime(RATE)
        except Exception as exc:
            self.note("No voice trigger. %s" % exc)
            return False
        if voice is not None:
            self.info.set_text("Quiet")
            self.stats.set_text("Listening with %s" % voice.detector)
        elif control == "listen":
            self.info.set_text("Quiet")

        try:
            if needs_mic:
                mic = self.sound.open_mic()
        except Exception as exc:
            self.note("No microphone. %s" % exc)
        try:
            if needs_speaker:
                speaker = self.sound.open_speaker()
        except Exception as exc:
            self.note("No speaker. %s" % exc)
        missing = (needs_mic and mic is None) or (needs_speaker and speaker is None and control != "ring")
        if missing and (not self.with_video or self.mode == "video_doorbell"):
            close_device(mic)
            close_device(speaker)
            return self.with_video
        if mic is not None or speaker is not None:
            speaker = speaker if speaker is not None else SilentSpeaker()
            try:
                if voice is None:
                    self.intercom = medialink.Intercom(self.link, mic, speaker)
                else:
                    self.intercom = medialink.Intercom(self.link, mic, speaker, voice=voice)
                self.sound.attach(self.intercom)
            except Exception as exc:
                close_device(mic)
                close_device(speaker)
                self.note("No sound. %s" % exc)
                return self.with_video
        return True

    def open_finder(self):
        # A video door advertises once it can send pictures.
        if self.control == "door_video" and (self.video is None or self.video.camera is None):
            self.finder_pending = False
            return
        if not self.discovery_claimed:
            self.discovery_claimed = True
            linklisten._suspend_discovery()
        if linkapps._closing_finders:
            return
        self.finder_pending = False
        password = self.setup.get("hotspot_password")
        try:
            self.finder = medialink.Hotspot(password) if password else medialink.Network()
            if self.name is not None:
                self.finder.advertise(self.name, self.setup["port"])
        except Exception as exc:
            close_device(self.finder)
            self.finder = None
            if self.peer and not self.setup.get("peer_address"):
                self.note("Set the peer's address in Settings if name search is unavailable.")
            print("%s: peer search: %s" % (self.title, exc))

    def _find(self):
        return self.finder.find(self.peer, timeout=1)

    def _found(self, peers, error):
        if self.closed:
            return
        if error is not None:
            print("%s: peer search: %s" % (self.title, error))
        else:
            self.found = peers

    def _search_ended(self):
        finder = None
        with self.search_lock:
            self.searching = False
            if self.closed:
                finder, self.finder = self.finder, None
        if finder is not None:
            self._retire_finder(finder)

    def _retire_finder(self, finder):
        # A hotspot can take time to rejoin Wi-Fi even between searches.
        # The job outlives this scope, including when cancel ran release here.
        if self.setup.get("hotspot_password"):
            try:
                shared().submit(lambda: _close_finder(finder))
                return
            except Exception as exc:
                print("Link couldn't queue finder cleanup:", exc)
        _close_finder(finder)

    def discover(self, now):
        if self.finder_pending:
            self.open_finder()
        found, self.found = self.found, None
        if self.peer is None or self.link.alive:
            return
        if multimer.ticks_diff(now, self.looked) >= LOOK_MS:
            address = self.setup.get("peer_address")
            if self.finder_pending and not address:
                return
            self.looked = now
            if address:
                found = ((self.peer, address),)
            elif self.finder is not None and not self.searching:
                with multimer.hold():
                    if threads():
                        self.worker = self.scope.worker
                        if self.search_lock is None:
                            from _thread import allocate_lock

                            self.search_lock = allocate_lock()
                        self.searching = True
                        try:
                            self.worker.submit(self._find, self._found, key="link-find",
                                               release=self._search_ended)
                        except Exception:
                            self.searching = False
                            raise
                    else:
                        try:
                            found = self._find()
                        except Exception as exc:
                            self._found(None, exc)
        if not self.closed:
            for _name, address in found or ():
                try:
                    self.link.connect(address)
                    break
                except medialink.PeerUnreachable:
                    pass

    def touch(self, held):
        indev = lv.indev_active()
        if indev is None or indev.get_type() != lv.INDEV_TYPE.KEYPAD:
            self.touch_held = held

    def talk_key(self, event):
        # LVGL has already routed this key to the focused talk button.
        # Read the keypad state in button() so Space has a release, too.
        keypad = lv.indev_active()
        if (keypad is not None and keypad.get_type() == lv.INDEV_TYPE.KEYPAD
                and event.get_key() in (lv.KEY.ENTER, keys.K_SPACE)):
            self.keypad = keypad
            if self.window_key in ACTIVATE_KEYS:
                self.window_key = None

    def bind_button(self):
        pin = self.setup.get("button_pin")
        if pin is not None:
            try:
                from machine import Pin

                self.pin = Pin(pin, Pin.IN, Pin.PULL_UP)
            except (ImportError, OSError, ValueError) as exc:
                self.note("Can't use the button pin. %s" % exc)
        self.talk.add_event_cb(self.talk_key, lv.EVENT.KEY, None)
        if self.pin is None:
            self.scope.on((events.KEYDOWN, events.MOUSEBUTTONDOWN), self.down)
            self.scope.on((events.KEYUP, events.MOUSEBUTTONUP), self.up)

    def down(self, event):
        if event.type == events.KEYDOWN:
            key = event.key
            if key == keys.K_TAB or event.name == "Tab" or key in MODIFIER_KEYS:
                return
            if key in ACTIVATE_KEYS:
                if self.group.get_focused() == self.change or self.keypad is not None:
                    return
            self.window_key = key
            return
        if getattr(event, "pos", None) is not None:
            x, y = event.pos
            area = lv.area_t()
            self.change.get_coords(area)
            if area.x1 <= x <= area.x2 and area.y1 <= y <= area.y2:
                return
        self.window_held = True

    def up(self, event):
        if event.type == events.KEYUP:
            if event.key == self.window_key:
                self.window_key = None
        else:
            self.window_held = False

    def button(self, now):
        if self.keypad is not None:
            if (self.keypad.get_state() != lv.INDEV_STATE.PRESSED
                    or self.keypad.get_key() not in (lv.KEY.ENTER, keys.K_SPACE)
                    or self.group.get_focused() != self.talk):
                self.keypad = None
        key = self.window_key
        if key in ACTIVATE_KEYS and self.group.get_focused() == self.change:
            key = None
            self.window_key = None
        pressed = (self.touch_held or self.window_held or key is not None or self.keypad is not None
                   or (self.pin is not None and not self.pin.value()))
        link, intercom = self.link, self.intercom
        if self.control == "ring":
            if pressed and not self.pressed and link.alive:
                try:
                    link.send_event("ring")
                    self.rang = now
                    intercom.voice = self.voice
                    self.info.set_text("Ring! Speak when ready")
                except medialink.PeerUnreachable:
                    self.info.set_text("The house didn't answer")
            if self.rang is not None and multimer.ticks_diff(now, self.rang) >= TALK_MS:
                self.rang = None
                intercom.voice = None
                self.voice.reset()
                if intercom.talking:
                    intercom.release()
        elif self.control != "answer" or not pressed or not self.pressed:
            self.push_to_talk(pressed)
        self.pressed = pressed

    def push_to_talk(self, pressed):
        intercom = self.intercom
        if not pressed:
            self.refused = False
            if intercom.talking:
                intercom.release()
                if self.mode == "walkie_talkie":
                    self.info.set_text("Sent %d frames" % (intercom.stats["sent"] - self.sent))
                else:
                    self.info.set_text(HINTS.get(self.control, ""))
        elif (self.link.alive and intercom.mic is not None
              and not intercom.talking and not self.refused):
            try:
                self.refused = not intercom.press()
                if self.talk is not None:
                    self.info.set_text("They're talking" if self.refused else "Talking...")
                self.sent = intercom.stats["sent"]
            except medialink.PeerUnreachable:
                self.refused = True
                self.info.set_text("No answer from the peer")
            except OSError as exc:
                self.refused = True
                self.no_mic(exc)

    def no_mic(self, error):
        if not self.mic_error:
            self.mic_error = True
            self.info.set_text("No microphone")
            self.note(str(error))

    def show_sound(self, now):
        link, intercom = self.link, self.intercom
        floor, previous = link.floor, self.floor
        self.floor = floor
        if self.control == "voice":
            if not self.mic_error and floor != previous:
                self.info.set_text({medialink.TALKING: "You're talking",
                                    medialink.LISTENING: "They're talking"}.get(floor, "Quiet"))
        elif self.control in ("room", "listen") and not self.mic_error:
            sound = intercom.talking if self.control == "room" else floor == medialink.LISTENING
            if sound and self.sound_started is None:
                self.sound_started = now
                self.info.set_text("Sound")
                self.info.set_style_text_color(ui.GOOD, 0)
            elif not sound and self.sound_started is not None:
                self.stats.set_text("Last sound lasted %d ms" % multimer.ticks_diff(now, self.sound_started))
                self.sound_started = None
                self.info.set_text("Quiet")
                self.info.set_style_text_color(ui.ACCENT, 0)
        elif intercom.stats["spurts"] != self.spurts and floor == medialink.IDLE:
            self.spurts = intercom.stats["spurts"]
            if self.mode == "walkie_talkie":
                played = intercom.stats["played"]
                self.info.set_text("Heard %d frames" % (played - self.played))
                self.played = played
                self.stats.set_text("%s ms mouth to ear, %d underruns, %s ms round trip"
                                    % (intercom.stats["latency_ms"], intercom.stats["underruns"], link.rtt_ms))
            elif self.mode == "doorbell":
                self.info.set_text("Heard " + ("the visitor" if self.control == "answer" else "the house"))

    def step(self):
        if self.closed:
            return
        # A launcher request can run from a timer. Finish using the media
        # devices before that timer closes them and starts another mode.
        with multimer.hold():
            self.move_media()
        if self.intercom is None or not self.intercom.talking:
            multimer.sleep_ms(1 if self.with_video else 2)

    def move_media(self):
        now = multimer.ticks_ms()
        self.discover(now)
        if self.closed:
            return
        link, intercom = self.link, self.intercom
        if self.alive != link.alive:
            self.alive = link.alive
            self.status.set_text(self.connected if self.alive else self.waiting)
        if intercom is not None:
            if self.talk is not None:
                self.button(now)
            elif self.control == "stream":
                self.refused = False
                self.push_to_talk(link.alive)
            if self.control == "answer":
                for event in link.events():
                    if event == b"ring":
                        intercom.play(self.chime)
                        self.info.set_text("Ding dong: someone is at the door")
            try:
                intercom.service()
            except OSError as exc:
                if intercom.voice is None:
                    raise
                intercom.voice = None
                self.no_mic(exc)
            if getattr(intercom, "mic_error", None):
                self.no_mic(intercom.mic_error)
            if not self.mic_error and self.mode == "video_doorbell" and self.floor != link.floor:
                if link.floor == medialink.LISTENING:
                    self.info.set_text("Inside is answering" if self.control == "door_video" else "Someone at the door is talking")
            self.show_sound(now)
        else:
            link.poll()
        if self.video is not None:
            self.video.step(now)

    def close(self):
        if self.closed:
            return
        finder = None
        if self.search_lock is None:
            self.closed = True
            finder, self.finder = self.finder, None
        else:
            # Closing a scope drops queued work. The release callback still
            # runs, and restores Wi-Fi if the job owned the finder.
            with self.search_lock:
                self.closed = True
                if self.searching:
                    linkapps._closing_finders.append(self.finder)
                else:
                    finder, self.finder = self.finder, None
            self.worker.cancel()
            if finder is not None and self.setup.get("hotspot_password"):
                linkapps._closing_finders.append(finder)
                self._retire_finder(finder)
                finder = None
        if self.sound is not None:
            self.sound.attach(None)
        close_device(self.intercom)
        close_device(self.link)
        close_device(finder)
        if self.discovery_claimed:
            linklisten._resume_discovery()
        if self.video is not None:
            self.video.close()
        if self.pin is not None:
            if hasattr(self.pin, "deinit"):
                close_device(self.pin)
            else:
                self.pin.init(self.pin.IN)
            self.pin = None
