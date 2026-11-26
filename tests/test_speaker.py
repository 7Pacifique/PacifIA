import unittest

from voice.speaker import MAX_TTS_CHUNK_CHARS, _split_tts_text


class SplitTtsTextTests(unittest.TestCase):
    def test_splits_long_text_without_dropping_words(self):
        text = "Premiere phrase. " + "un mot " * 80 + "Fin."

        chunks = _split_tts_text(text)

        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= MAX_TTS_CHUNK_CHARS for chunk in chunks))
        self.assertEqual(" ".join(chunks), " ".join(text.split()))

    def test_ignores_blank_lines(self):
        self.assertEqual(_split_tts_text("  \n\n"), [])


if __name__ == "__main__":
    unittest.main()
