import asyncio
import enum
import importlib.util
import pathlib
import sys
import types
import unittest

from aiohttp import WSMsgType, web
from aiohttp.test_utils import TestClient, TestServer


def _stub(name, **attrs):
    module = sys.modules.setdefault(name, types.ModuleType(name))
    for key, value in attrs.items():
        setattr(module, key, value)
    return module


class _ApiError(Exception):
    rspCode = None


class _EncType(enum.Enum):
    AES = "aes"
    BC = "bc"


_stub("homeassistant")
_stub("homeassistant.components")
_stub(
    "homeassistant.components.websocket_api",
    websocket_command=lambda schema: lambda fn: fn,
    async_register_command=lambda hass, fn: None,
)
_stub("homeassistant.components.http", HomeAssistantView=object)
_stub("homeassistant.config_entries", ConfigEntry=object)
_stub("homeassistant.core", HomeAssistant=object, callback=lambda fn: fn)
_stub("homeassistant.util", slugify=lambda value: value.lower().replace(" ", "_"))
_stub("homeassistant.helpers")
_stub("homeassistant.helpers.aiohttp_client", async_get_clientsession=None)
_stub("homeassistant.helpers.network", get_url=None)
_stub("reolink_aio")
_stub("reolink_aio.baichuan")
_stub("reolink_aio.baichuan.util", EncType=_EncType)
_stub("reolink_aio.exceptions", ApiError=_ApiError)
sys.modules["reolink_aio.baichuan"].util = sys.modules["reolink_aio.baichuan.util"]

_component_dir = (
    pathlib.Path(__file__).parent.parent / "custom_components/reolink_talk"
)
_package_name = "reolink_talk_live_test"
_package = types.ModuleType(_package_name)
_package.__path__ = [str(_component_dir)]
sys.modules[_package_name] = _package
_spec = importlib.util.spec_from_file_location(
    f"{_package_name}.talk_live_view",
    _component_dir / "talk_live_view.py",
)
live_view = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = live_view
_spec.loader.exec_module(live_view)

_ABILITY_XML = (
    "<body><TalkAbility><duplexList><duplex>FDX</duplex></duplexList>"
    "<audioStreamModeList><audioStreamMode>mixAudioStream</audioStreamMode></audioStreamModeList>"
    "<audioConfigList><audioConfig><audioType>adpcm</audioType><sampleRate>16000</sampleRate>"
    "<lengthPerEncoder>1024</lengthPerEncoder></audioConfig></audioConfigList>"
    "</TalkAbility></body>"
)


class FakeBaichuan:
    def __init__(self):
        self.commands = []

    async def send(self, cmd_id, channel=None, body="", enc_type=None, **kwargs):
        self.commands.append(cmd_id)
        return _ABILITY_XML if cmd_id == 10 else ""


class LiveSessionEndTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.baichuan = FakeBaichuan()
        entry = types.SimpleNamespace(
            runtime_data=types.SimpleNamespace(
                host=types.SimpleNamespace(
                    api=types.SimpleNamespace(baichuan=self.baichuan)
                )
            )
        )
        self._saved = {
            name: getattr(live_view, name)
            for name in (
                "_consume_token",
                "_resolve_camera",
                "send_talk_binary",
                "LIVE_TALK_HEARTBEAT_SECONDS",
                "LIVE_TALK_MAX_SECONDS",
            )
        }
        live_view._consume_token = lambda hass, token, camera: True
        live_view._resolve_camera = lambda hass, camera: (entry, 0)

        async def no_send(*args, **kwargs):
            return None

        live_view.send_talk_binary = no_send

        app = web.Application()
        app["hass"] = object()
        app.router.add_get("/live", live_view.ReolinkTalkLiveWebSocketView().get)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        for name, value in self._saved.items():
            setattr(live_view, name, value)

    async def _wait_for_stop(self, seconds=2):
        for _ in range(int(seconds / 0.05)):
            if 11 in self.baichuan.commands:
                return True
            await asyncio.sleep(0.05)
        return False

    async def test_normal_client_close_sends_camera_stop(self):
        websocket = await self.client.ws_connect("/live?camera=front_door&token=t")
        self.assertEqual((await websocket.receive_json())["status"], "ready")
        await websocket.close()
        self.assertTrue(await self._wait_for_stop())

    async def test_max_duration_closes_socket_and_sends_camera_stop(self):
        live_view.LIVE_TALK_MAX_SECONDS = 0.5
        websocket = await self.client.ws_connect("/live?camera=front_door&token=t")
        self.assertEqual((await websocket.receive_json())["status"], "ready")
        message = await websocket.receive(timeout=2)
        self.assertEqual(message.type, WSMsgType.CLOSE)
        self.assertEqual(message.data, 4004)
        self.assertTrue(await self._wait_for_stop())

    async def test_unresponsive_client_is_closed_and_stopped(self):
        live_view.LIVE_TALK_HEARTBEAT_SECONDS = 0.4
        websocket = await self.client.ws_connect(
            "/live?camera=front_door&token=t",
            autoping=False,
        )
        self.assertEqual((await websocket.receive_json())["status"], "ready")
        self.assertTrue(await self._wait_for_stop(seconds=3))


if __name__ == "__main__":
    unittest.main()
