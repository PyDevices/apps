# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Ask a chat server one question and print its reply.

Sends one message to any server that speaks the OpenAI chat completions
API, such as a llama.cpp server on your own computer or a hosted one, and
prints the reply as text. Success is the server's answer printing after
the question.

Needs: CPython or MicroPython, and an OpenAI-compatible server you can
reach. Set SERVER to its address and MODEL to a model it serves; for a
server that wants an API key, put the key in a file and name it in
KEY_FILE.

Run it:

    python chatclient_simpletest.py

Tested on: CPython 3.12 and the unix port of MicroPython on Linux, each
against a local test server.

Also on stock firmware: MicroPython 1.29.0 on an Ai-Thinker
ESP32-Audio-Kit.

Also on OmniPython 0.8.2.dev9: micropython on Linux and micropython.exe on
Windows 11.
"""

from chatclient import Client, read_key

# Change these to match your setup.
SERVER = "http://localhost:8080/v1"  # where the server's /chat/completions is
MODEL = "gemma-4-E2B-it"
KEY_FILE = ""  # a file holding the API key, or "" for a server that wants none
QUESTION = "Say hello in five words."

# Connect to the server, with the key if it needs one.
client = Client(SERVER, read_key(KEY_FILE), timeout=60)

# Ask the question and wait for the whole reply.
print("question:", QUESTION)
reply = client.chat([{"role": "user", "content": QUESTION}], MODEL, max_tokens=64)
print("reply:", reply)
