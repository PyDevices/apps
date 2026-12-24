# Use Camera

Open **Camera** from Home. Tap the current mode to choose **Photo**,
**Security** or **Detect**. Camera opens in the last mode you chose. Use the
controls next to the mode picker to set light, flip, mirror and brightness.
The modes share those settings and use the camera selected in Connections.

## Photo

Tap **Shoot** to save a JPEG. Camera uses the photo folders on your USB
drive, SD card or internal storage. On a computer it uses Pictures/OmniPython.
When a sharing service is available, tap **Share** to send the last photo.

On Wi-Fi, open the web address shown in Camera to view or delete photos.

## Security

Open the address shown in Security in a browser. In VLC, open the
`/security/stream` URL as a network stream. Add `?q=40` for smaller
JPEGs. Quality ranges from 10 to 95.

On a device with an H.264 encoder, tap **RTSP: Off** to turn it on for
VLC or a network video recorder. On a round or small screen, tap
**Stream details** first. The stream uses the microphone selected in Connections
when one is available.

## Detect

Detect draws boxes around the objects it recognises and lists their names
and confidence. It looks for a [model file](../reference/models.md) in the
existing model folders and downloads a copy if it needs one and has a network.
On a computer, install the runtime with `pip install --pre "omnipython-apps[detect]"`.

## Web addresses

| Mode | Address | What it serves |
|---|---|---|
| Photo | `/camera/` | JPEG photo gallery |
| Security | `/security/` | Live view in a browser, or MJPEG for players that request a stream |
| Security | `/security/stream` | Live MJPEG |
| Security | `rtsp://<device>:8554/` | H.264 with optional microphone audio, while RTSP is on |

Switching modes closes the previous mode's streams. Detect works on the
device's screen. To open a specific mode from another app, call
`scope.switch("camera", at="detect")` with `photo`, `security` or `detect`.
