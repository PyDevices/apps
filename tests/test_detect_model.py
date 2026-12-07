# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Object detection's model fetch: the file lands under its name when its
bytes match, progress is reported as it comes, a folder without room is
refused before anything is fetched, and a wrong or failed download leaves
nothing behind. No network: ``get`` is a stand-in serving fixed bytes.
"""

import hashlib
import importlib.util
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("detect_model", os.path.join(ROOT, "apps", "detect", "model.py"))
model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(model)

BODY = b"weights" * 1000


class Fetch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (model.SHA256, model.BYTES, model.free)
        model.SHA256 = hashlib.sha256(BODY).hexdigest()
        model.BYTES = len(BODY)
        self.asked = []

    def tearDown(self):
        model.SHA256, model.BYTES, model.free = self.saved
        self.tmp.cleanup()

    def get(self, body, status=200):
        def get(url, write):
            self.asked.append(url)
            if status == 200:
                for i in range(0, len(body), 1000):
                    write(body[i : i + 1000])
            return status

        return get

    def test_the_model_lands_under_its_name(self):
        seen = []
        path = model.fetch(self.tmp.name, lambda done, total: seen.append((done, total)), get=self.get(BODY))
        self.assertEqual(path, self.tmp.name + "/" + model.NAME)
        self.assertEqual(os.listdir(self.tmp.name), [model.NAME])
        with open(path, "rb") as f:
            self.assertEqual(f.read(), BODY)
        self.assertEqual(seen[-1], (len(BODY), len(BODY)))
        self.assertEqual(len(seen), len(BODY) // 1000)

    def test_no_room_fetches_nothing(self):
        model.free = lambda folder: 1000
        with self.assertRaisesRegex(OSError, "KB free"):
            model.fetch(self.tmp.name, get=self.get(BODY))
        self.assertEqual(self.asked, [])
        self.assertEqual(os.listdir(self.tmp.name), [])

    def test_wrong_bytes_leave_nothing(self):
        with self.assertRaisesRegex(OSError, "SHA-256"):
            model.fetch(self.tmp.name, get=self.get(b"something else"))
        self.assertEqual(os.listdir(self.tmp.name), [])

    def test_http_error_leaves_nothing(self):
        with self.assertRaisesRegex(OSError, "HTTP 404"):
            model.fetch(self.tmp.name, get=self.get(BODY, 404))
        self.assertEqual(os.listdir(self.tmp.name), [])

    def test_yolox_for_a_computer_is_named_and_checked_by_its_own_hash(self):
        name, url, sha256, size = model.ONNX
        which = (name, url, hashlib.sha256(BODY).hexdigest(), len(BODY))
        path = model.fetch(self.tmp.name, get=self.get(BODY), which=which)
        self.assertEqual(path, self.tmp.name + "/yolox_nano.onnx")
        self.assertEqual(os.listdir(self.tmp.name), [name])
        # The board's hash doesn't accept it, nor the other way round.
        with self.assertRaisesRegex(OSError, "SHA-256"):
            model.fetch(self.tmp.name, get=self.get(BODY), which=(name, url, sha256, len(BODY)))

    def test_the_yolox_file_is_the_documented_one(self):
        name, url, sha256, size = model.ONNX
        with open(os.path.join(ROOT, "docs", "reference", "models.md"), encoding="utf-8") as f:
            doc = f.read()
        self.assertIn("`%s`" % name, doc)
        self.assertIn(url, doc)
        self.assertIn(sha256, doc)
        self.assertIn("{:,} bytes".format(size), doc)

    def test_the_real_file_is_the_documented_one(self):
        # The hash, link and size here and in docs/reference/models.md are the same file.
        sha256, size, _ = self.saved
        with open(os.path.join(ROOT, "docs", "reference", "models.md"), encoding="utf-8") as f:
            doc = f.read()
        self.assertIn("| `%s` | `%s` |" % (model.NAME, sha256), doc)
        self.assertIn(model.URL, doc)
        self.assertIn("{:,} bytes".format(size), doc)


if __name__ == "__main__":
    unittest.main()
