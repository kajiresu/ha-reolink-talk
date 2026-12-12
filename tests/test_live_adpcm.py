import importlib.util
import math
import pathlib
import struct
import sys
import types
import unittest


def _stub(name, **attrs):
    module = sys.modules.setdefault(name, types.ModuleType(name))
    for key, value in attrs.items():
        setattr(module, key, value)
    return module


_stub("homeassistant")
_stub("homeassistant.core", HomeAssistant=object)
_stub("homeassistant.helpers")
_stub("homeassistant.helpers.aiohttp_client", async_get_clientsession=None)
_stub("homeassistant.helpers.network", get_url=None)

_talk_path = (
    pathlib.Path(__file__).parent.parent
    / "custom_components/reolink_talk/talk.py"
)
_spec = importlib.util.spec_from_file_location("talk_under_test", _talk_path)
talk = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = talk
_spec.loader.exec_module(talk)


def _pcm_sine(sample_count, frequency=440, sample_rate=16000):
    return [
        int(12000 * math.sin(2 * math.pi * frequency * i / sample_rate))
        for i in range(sample_count)
    ]


class LiveAdpcmEncoderTest(unittest.TestCase):
    def _encode(self, pcm, chunk_bytes):
        pcm_bytes = struct.pack("<" + "h" * len(pcm), *pcm)
        encoder = talk.LiveAdpcmEncoder(full_block_size=260)
        blocks = []
        for offset in range(0, len(pcm_bytes), chunk_bytes):
            blocks.extend(encoder.feed(pcm_bytes[offset : offset + chunk_bytes]))
        return blocks

    def test_carries_step_index_across_blocks(self):
        blocks = self._encode(_pcm_sine(16000), 8192)
        self.assertGreater(len(blocks), 1)
        self.assertTrue(any(block[2] != 0 for block in blocks[1:]))

    def test_output_is_independent_of_websocket_chunk_boundaries(self):
        pcm = _pcm_sine(16000)
        self.assertEqual(self._encode(pcm, 8192), self._encode(pcm, 667))

    def test_handles_pcm_sample_split_across_messages(self):
        pcm = _pcm_sine(16000)
        self.assertEqual(self._encode(pcm, 1), self._encode(pcm, 8192))


if __name__ == "__main__":
    unittest.main()
