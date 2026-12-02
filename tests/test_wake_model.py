# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Wake word's model fetch: both files land under their names when their
bytes match, the manifest last, and a wrong or failed download leaves
nothing behind. No network: ``get`` is a stand-in serving fixed bytes.
"""

import hashlib
import importlib.util
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("wake_model", os.path.join(ROOT, "apps", "wake", "model.py"))
model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(model)

BODIES = {"m.tflite": b"weights" * 100, "m.json": b'{"model": "m.tflite"}'}


def _files(bodies):
    return tuple((name, hashlib.sha256(body).hexdigest(), len(body)) for name, body in bodies.items())


class Fetch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = model.FILES
        model.FILES = _files(BODIES)
        self.asked = []

    def tearDown(self):
        model.FILES = self.saved
        self.tmp.cleanup()

    def get(self, serve):
        def get(url, write):
            name = url.rpartition("/")[2]
            self.asked.append(name)
            body = serve.get(name)
            if body is None:
                return 404
            for i in range(0, len(body), 100):
                write(body[i : i + 100])
            return 200

        return get

    def test_both_files_land_manifest_last(self):
        path = model.fetch(self.tmp.name, base="https://example.invalid/", get=self.get(BODIES))
        self.assertEqual(path, self.tmp.name + "/m.json")
        self.assertEqual(self.asked, ["m.tflite", "m.json"])
        self.assertEqual(sorted(os.listdir(self.tmp.name)), ["m.json", "m.tflite"])
        with open(path, "rb") as f:
            self.assertEqual(f.read(), BODIES["m.json"])

    def test_wrong_bytes_leave_nothing(self):
        bad = dict(BODIES, **{"m.json": b"something else"})
        with self.assertRaisesRegex(OSError, "SHA-256"):
            model.fetch(self.tmp.name, base="https://example.invalid/", get=self.get(bad))
        # The model before it is kept; the manifest that would name it isn't there.
        self.assertEqual(os.listdir(self.tmp.name), ["m.tflite"])

    def test_http_error_leaves_nothing(self):
        with self.assertRaisesRegex(OSError, "HTTP 404"):
            model.fetch(self.tmp.name, base="https://example.invalid/", get=self.get({}))
        self.assertEqual(os.listdir(self.tmp.name), [])

    def test_the_real_files_are_the_documented_ones(self):
        # The hashes here and in docs/reference/models.md are the same files.
        with open(os.path.join(ROOT, "docs", "reference", "models.md"), encoding="utf-8") as f:
            doc = f.read()
        for name, sha256, size in self.saved:
            self.assertIn("| `%s` | `%s` |" % (name, sha256), doc)
            self.assertIn(model.BASE + name, doc)
            self.assertIn("{:,} bytes".format(size), doc)


if __name__ == "__main__":
    unittest.main()
