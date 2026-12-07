# Play through a Bluetooth speaker

An app that plays sound, such as the MP3 player, can play through a Bluetooth
speaker or headphones instead of the board's own output. You choose the
speaker once, from any app, and every app after that plays through it. The
board needs a firmware with `btclassic`.

## Choose the speaker

1. Put the speaker in pairing mode. You only need to do this the first time.
2. Open an app that plays sound, and tap the connections button at the right
   end of the status bar.
3. Choose **Audio out**.
4. Tap the refresh button, the circular arrow at the top. The board looks for
   speakers for about 10 seconds, and yours appears in the list by name.
5. Tap the speaker. The board pairs with it and connects, and the speaker
   shows a tick and **Connected**.
6. Close the picker. The app plays through the speaker.

The board remembers the speaker. After a restart it connects again without
pairing mode, as long as the speaker is on.

## Go back to the board's own output

Open **Audio out** again, tap the speaker to untick it, and tap
**Built-in audio**.

## Change to another speaker

Tap the speaker that's ticked to untick it first, then tap the other one.
If you tap the second speaker first, cancel the dialog that appears and
untick the first.

## If something isn't right

If the speaker doesn't appear after a refresh, it isn't in pairing mode, or
it's still connected to a phone or a computer. Disconnect it there and
refresh again.

While a speaker plays, the board's page and WebREPL answer a little more
slowly over Wi-Fi. The board shares one radio between Wi-Fi and Bluetooth, and
gives Bluetooth more of it while a stream runs, so that the speaker doesn't
lose audio. They're back to normal when the stream stops.
