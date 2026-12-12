import asyncio
import hashlib
import importlib.util
import pathlib
import sys
import types
import unittest


def _stub(name, **attrs):
    module = sys.modules.setdefault(name, types.ModuleType(name))
    for key, value in attrs.items():
        setattr(module, key, value)
    return module


_stub("homeassistant")
_stub("homeassistant.components")
_stub("homeassistant.components.http", StaticPathConfig=object)
_stub("homeassistant.config_entries", ConfigEntry=object)
_stub("homeassistant.core", HomeAssistant=object, callback=lambda fn: fn)

_component_dir = (
    pathlib.Path(__file__).parent.parent / "custom_components/reolink_talk"
)
_package_name = "reolink_talk_init_under_test"
_package = types.ModuleType(_package_name)
_package.__path__ = [str(_component_dir)]
sys.modules[_package_name] = _package
_stub(f"{_package_name}.talk_live_view", async_register_views=None)
_spec = importlib.util.spec_from_file_location(
    f"{_package_name}.__init__",
    _component_dir / "__init__.py",
    submodule_search_locations=[str(_component_dir)],
)
init = importlib.util.module_from_spec(_spec)
init.__package__ = _package_name
_spec.loader.exec_module(init)


class FakeResources:
    loaded = True

    def __init__(self, items):
        self.items = items
        self.created = []
        self.updated = []

    def async_items(self):
        return self.items

    async def async_create_item(self, data):
        self.created.append(data)

    async def async_update_item(self, item_id, updates):
        self.updated.append((item_id, updates))


class FakeHass:
    def __init__(self, resources):
        self.data = {"lovelace": types.SimpleNamespace(resources=resources)}
        self.config = types.SimpleNamespace(
            path=lambda relative: str(_component_dir.parent.parent / relative)
        )

    async def async_add_executor_job(self, function, *args):
        return function(*args)


def _run(items):
    resources = FakeResources(items)
    asyncio.run(init._async_register_lovelace_resource(FakeHass(resources)))
    return resources


def _expected_url():
    frontend = _component_dir / init.FRONTEND_FILE
    digest = hashlib.sha256(frontend.read_bytes()).hexdigest()[:12]
    return f"{init.FRONTEND_URL}?v={digest}"


class FrontendResourceTest(unittest.TestCase):
    def test_new_resource_uses_content_hash(self):
        resources = _run([])
        self.assertEqual(
            resources.created,
            [{"res_type": "module", "url": _expected_url()}],
        )

    def test_stale_resource_url_is_updated_in_place(self):
        resources = _run(
            [{"id": "resource-1", "url": f"{init.FRONTEND_URL}?v=old"}]
        )
        self.assertEqual(
            resources.updated,
            [("resource-1", {"url": _expected_url()})],
        )
        self.assertEqual(resources.created, [])

    def test_current_resource_url_is_unchanged(self):
        resources = _run(
            [{"id": "resource-1", "url": _expected_url()}]
        )
        self.assertEqual(resources.updated, [])
        self.assertEqual(resources.created, [])


if __name__ == "__main__":
    unittest.main()
