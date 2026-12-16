# Link

Talk, listen or share pictures with another device. Set each device's role, names
and address in **Settings → Link**. Open Link on each device and pick the same
mode. Link remembers the last mode you opened. Use **Change mode** to pick
another.

| Mode | What you can do |
| --- | --- |
| Walkie-talkie | Hold the button to talk. Set the same hotspot password on two Wi-Fi boards to talk over a hotspot. |
| Hands free | Speak to take a turn. Set a [wake word model](../../docs/reference/models.md) to start a turn only with that word. |
| Baby monitor | Set the device in the room to Monitor and the other to Listener. The monitor sends voice and other sounds. |
| Doorbell | At the door, press Ring and then speak. In the house, listen for the chime and hold the button to answer. The door listens for speech for one minute after each ring. |
| Video doorbell | At the door, send pictures from a camera. Hold the button on either side to talk. |
| Videophone | See the other side's camera and hold the button to talk. |
| Surveillance camera | Set one device to Camera and the other to Watching it. The camera sends pictures and sound while the watcher is connected. |

To listen while you use another app, turn on the mode's switch in
**Settings → Link**. Tap its alert to open Link in that mode, even when the app hides the status bar.
The listener resumes when you leave the mode.

- Walkie-talkie and Hands free play incoming speech over your local network.
- Doorbell plays the chime and the visitor's voice. Baby monitor plays sounds from the room.
- Video doorbell alerts the Inside device when the first picture arrives.
- Videophone alerts you when the other phone connects.
- Surveillance camera alerts the Camera device when a watcher connects.

If you enter an address for an older device that still uses port 47800 for video,
include the port, such as `192.168.1.20:47800`. For an older watcher that uses a
saved address, include the camera's port on that device.

Use the on-screen button, a key or mouse button, or set a GPIO button in
Settings where the mode has one. Video modes can send JPEG files from the
Pictures folder instead of a camera. The receiving screen needs a JPEG decoder.
You can pair Link with a device still running the corresponding earlier app.
