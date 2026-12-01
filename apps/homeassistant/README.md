![Home Assistant on an 800 x 480 screen: nine tiles in three columns, lit ones in teal (Bedroom fan On, Kitchen On, Living room TV Playing), off ones in grey, sensors with their readings (38 %, 41.2 °F), a scene saying Tap to run, and a porch light marked unavailable](docs/images/panel.png)

# Home Assistant

Home Assistant is a PyDevices app that turns a touch screen into a wall panel
for your Home Assistant. Each light, switch, fan, cover, media player, scene,
script and sensor gets a tile with its state, and a tap toggles it, plays or
pauses it, or runs it.

## On a board

```python
import omip

omip.install("github:PyDevices/apps/apps/homeassistant")
```

Home shows it on the Desk page. It needs Wi-Fi and two files in its data
folder, `/data/homeassistant`:

- `config.json` with Home Assistant's address, such as
  `{"url": "http://homeassistant.local:8123"}`. That name is Home Assistant
  OS's. Where Home Assistant runs in a container or on its own, use the name
  or address of the computer it runs on, such as `http://raspberrypi.local:8123`.
- `token`, holding a long-lived access token and nothing else. Make one in
  Home Assistant: open your profile, then the Security tab, then "Create
  token" under Long-lived access tokens.

Copy them on with `mcuctl put config.json /data/homeassistant/config.json`
and `mcuctl put token /data/homeassistant/token`. Until both are there, the
app says what's missing.

## Choosing the tiles

Without a list, the panel shows every entity a tap can act on, and every
sensor that has a unit, sorted by name. To choose the tiles and their order,
list the entity ids in `config.json`:

```json
{"url": "http://homeassistant.local:8123", "entities": ["light.kitchen", "sensor.outdoor_temperature", "scene.movie_night"]}
```

The tiles refresh every 5 seconds, and right after a tap. `"every": 10` in
the same file makes that 10.

Made by [PyDevices](https://pydevices.com).
