# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
# castdisplay's MicroPython manifest. From a board's manifest.py:
#
#   include("/path/to/apps/lib/castdisplay")
#
# Every module is pure Python. The displays build on displaydev's FBDisplay
# and uibcinput on keys, both in OmniPython. On a board, CastDisplay and
# HlsDisplay stream through the firmware's castio module (ESP32-P4, with
# h264enc and tsmux); pycast is CPython's stand-in and is never imported on a
# board. The endpoints need endpointkit, which a mip install of applibs brings.

package("castdisplay", base_path="..")  # this folder is castdisplay itself; its parent holds the package
