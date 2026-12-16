![Huey, a chameleon turned the colour of snow, on a log at a winter coast with a mug in his hand, saying "Winter, easily. Come and see the coast with me, I turn the colour of snow." in a speech bubble, over the question he was asked](docs/images/huey.png)

# Huey

Huey is a PyDevices app: Huey the chameleon as someone to talk to. Hold him,
ask something out loud and let go. He answers through the board's speaker and
in a speech bubble, and acts the answer out: a mood, a change of colours,
something to hold, another place or season.

## On a board

```python
import omip
omip.install("github:PyDevices/apps/apps/huey")
```

That installs [Huey's Perch](../perch) too, whose stage and drawings this app
uses. Home shows Huey on the Desk page. It needs a display with touch, LVGL,
a firmware whose `svgio` has `expand` and `Buffer`, a microphone, Wi-Fi and
a board with PSRAM; a speaker is for hearing the answer, and without one
Huey's words are only shown. It runs on MicroPython-compatible boards.

Huey thinks on a server: any that speaks OpenAI's API for speech to text,
chat and text to speech. As installed he asks
[lite-assistant](https://github.com/PyDevices/lite-assistant) running on a
computer on your network, and needs two things from you: where that computer
is, and a key for the board.

Give the board its own key on the computer that runs lite-assistant:

```bash
lite-assistant users add my-board   # prints the board's key, once
```

Save the key on one line in a file, and put it on the board:

```bash
mcuctl put lite-assistant.key /lite-assistant.key
```

Then list the server in `/data/assistants.json` on the board, the device's
list of assistant servers, which every app that talks to one shares. Its
`base_url` is the computer's address on your network, lite-assistant's
port, and `/v1`:

```json
{"servers": [{"name": "Desk box", "base_url": "http://192.168.0.10:5000/v1",
              "key_file": "/lite-assistant.key", "chat_model": "gemma-4-E2B-it",
              "stt_model": "moonshine", "tts_model": "kokoro", "voice": "am_puck"}]}
```

Choose it in the device's picker, under Assistant, and Huey talks to it from
his next question. Until a server is chosen, Huey says in his bubble what's
missing and where. On Windows with lite-assistant running in WSL, the board
reaches it at the Windows computer's address when WSL's networking mode is
`mirrored`.

You can also choose the example server at the REPL, without the picker:

```python
import endpointkit
from applibs.app import assistants
assistants.register()
endpointkit.registry.refresh("assistant")
endpointkit.registry.select("assistant", "assistants:desk-box")
```

For a different server, use its endpoint ID from
`endpointkit.registry.endpoints("assistant")`.

## Talk to him

Touch Huey and keep your finger there while you speak; a ring round his head
shows what the microphone hears. Let go, and the line at the bottom says
what he is waiting for: the words, the reply, the voice. Your question shows
there as Huey understood it. Hold him again at any time to stop him and ask
something else.

Whatever stands in the way is said in the bubble: no server chosen, no
Wi-Fi, no key file, settings that don't read, no microphone, a server that
refuses.

## Servers

Each server in `assistants.json` has a `name` and a `base_url`, and Huey
needs three models from it:

| Setting | What it is |
|---|---|
| `base_url` | The server: the address its `chat/completions` is under |
| `key_file` | A file with the API key on one line; leave it out for a server that asks for none |
| `stt_model` | The model that turns your question into text |
| `chat_model` | The model that answers |
| `tts_model` | The model that speaks the answer |
| `voice` | A voice of that model's, a man's since Huey is a he; leave it out for the model's own |
| `speech_rate` | The rate of speech sent as bare PCM, 24000 when it's left out; WAV carries its own |

The key stays in its own file, never in `assistants.json`. To ask
[DeepInfra](https://deepinfra.com) too, copy
[`assistants.example.json`](assistants.example.json), which lists a
lite-assistant server and DeepInfra, change the first one's `base_url` to
your computer's, and put your DeepInfra key in `/deepinfra.key`:

```bash
mcuctl put assistants.example.json /data/assistants.json
mcuctl put deepinfra.key /deepinfra.key
```

The picker lists both by name. The [applibs.app README](../../lib/applibs/app/README.md#assistant-servers)
has the rest of the file's rules.

On an ESP32-P4 board a turn through DeepInfra takes about 3 to 4 s from letting go
to Huey's first word, and one through lite-assistant about 5 to 7 s, most of
it the chat model on the computer. Huey keeps his connections to the server
open between questions and starts speaking as soon as the words of his
answer are in, before the rest of it.

## Settings

Huey's own settings are one JSON file, `settings.json` in the app's data
folder (`/data/huey` on a board). It holds only what differs from these
([`settings.example.json`](settings.example.json) is one):

| Setting | As installed | What it is |
|---|---|---|
| `model` | `""` | A chat model to ask in place of the server's `chat_model` |
| `voice` | `""` | A voice in place of the server's |
| `speech_rate` | `0` | A rate of bare PCM in place of the server's |
| `volume` | `80` | How loud Huey speaks, 0 to 100 |
| `listen_seconds` | `12` | The longest question |
| `place` | `desk` | Where Huey is when the app opens: `coast`, `bench` or `desk` |

A `settings.json` from before `assistants.json` still loads. The first time
the device starts without `assistants.json`, the servers in Huey's settings
are written into it, with a line saying so, and from then on the server
settings in Huey's file aren't read.

Over `https` the connection is encrypted, but MicroPython doesn't check the
server's certificate.

## See him without a board

[`tools/film.py`](tools/film.py) runs a whole conversation on a display in
memory, against a stand-in server, and writes a picture of each moment. It
needs a MicroPython unix port with LVGL and svgio. This made the picture
above:

```bash
cd apps/huey
mkdir out
micropython -X heapsize=128M tools/film.py out
```

[Roadmap](../../ROADMAP.md)

Made by [PyDevices](https://pydevices.com).
