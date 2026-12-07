# Share the board's files with your computer

You can plug the board into a computer and copy files on and off it, while the
app on its screen keeps running. The board shows up the way a phone or a camera
does, as a portable device named after the board, and you browse its flash in
your file manager.

## Turn it on

1. Plug the board's own USB socket into your computer ([which one](#if-the-board-doesnt-appear)).
2. Tap the connections button at the right end of the status bar.
3. Choose **Share over USB**, then **Files, as a portable device**.

The board appears on your computer a moment later, under This PC in Windows
Explorer, or wherever your computer shows a phone. Open it and you'll find
**Flash**, the board's own files, and **SD card** or **USB drive** when one is
in.

Copy files on and off as you would with a phone. A file you copy to the board
appears there only once the copy is finished, so an app never reads half of
one. When an app writes a file, the computer's window shows the change within a
couple of seconds.

To stop sharing, open the picker again and choose **Not shared** under
**Share over USB**. The choice doesn't survive a restart, so the board starts
with nothing shared.

## Sharing an SD card as a drive instead

On a board with an SD card, **Share over USB** also offers **SD card, as a
drive**. The card then appears as an ordinary USB drive. While it's shared
that way the board can't use the card: the board has to have it unmounted
first, and leaves it alone until you turn sharing off. Sharing files as a
portable device has no such limit, so it's the one to choose unless something
on your computer needs a drive.

## If the board doesn't appear

The cable has to reach the board's own USB, not a USB-to-serial chip beside
it. Boards with an ESP32-S2, ESP32-S3, ESP32-P4, RP2040 or RP2350 have one; on a
board with two USB sockets, use the one the chip drives itself. If **Share
over USB** isn't in the picker at all, the board's firmware doesn't have the
USB device packages.

For the programming side, sharing files from your own program, see the
[USB guide](https://github.com/PyDevices/omnipython/blob/main/docs/guides/usb.md).
