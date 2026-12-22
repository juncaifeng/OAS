from module.server.device_router import ADB_AUTO_SERIALS, dedupe_device_serials
from module.device.adb_devices import select_adb_device


def test_mumu_multi_instance_ports_are_auto_connected():
    for serial in ("127.0.0.1:16384", "127.0.0.1:16416", "127.0.0.1:16448", "127.0.0.1:7555"):
        assert serial in ADB_AUTO_SERIALS


def test_dedupe_keeps_first_serial_for_same_emulator():
    identities = {
        "127.0.0.1:16384": "boot-a",
        "127.0.0.1:7555": "boot-a",
        "127.0.0.1:16416": "boot-b",
    }
    serials = ["127.0.0.1:16384", "127.0.0.1:7555", "127.0.0.1:16416"]
    assert dedupe_device_serials(serials, identities) == ["127.0.0.1:16384", "127.0.0.1:16416"]


def test_dedupe_keeps_unknown_identities_separate():
    assert dedupe_device_serials(["a", "b"], {"a": "", "b": ""}) == ["a", "b"]


def test_bound_device_tracks_identity_across_port_change():
    devices = [
        {"serial": "127.0.0.1:16384", "device_id": "android-a", "name": "MuMu安卓设备"},
        {"serial": "127.0.0.1:16448", "device_id": "android-b", "name": "MuMu安卓设备-2"},
    ]
    # 即使保存的端口不对/设备换了端口，也按稳定 device_id 找到当前端口
    assert select_adb_device(devices, "127.0.0.1:16416", "android-b") == "127.0.0.1:16448"
    # 绑定设备离线时不会误选第一个设备
    assert select_adb_device(devices, "127.0.0.1:16416", "android-offline") is None


def test_unbound_selection_auto_or_explicit_serial():
    devices = [
        {"serial": "127.0.0.1:16384", "device_id": "android-a"},
        {"serial": "127.0.0.1:16416", "device_id": "android-b"},
    ]
    assert select_adb_device(devices, "auto", "") == "127.0.0.1:16384"
    assert select_adb_device(devices, "127.0.0.1:16416", "") == "127.0.0.1:16416"
    assert select_adb_device(devices, "127.0.0.1:16448", "") is None


def test_device_config_has_stable_binding_fields():
    from tasks.Script.config_device import Device
    device = Device()
    assert device.bound_device_id == ""
    assert device.bound_device_name == ""


def test_legacy_explicit_serial_migrates_to_stable_binding():
    from types import SimpleNamespace
    from module.server.device_router import _migrate_explicit_binding

    device = SimpleNamespace(serial="127.0.0.1:16384", bound_device_id="", bound_device_name="")
    saved = []
    config = SimpleNamespace(
        script=SimpleNamespace(device=device),
        save=lambda: saved.append(True),
    )
    _migrate_explicit_binding(config, [
        {"serial": "127.0.0.1:16384", "device_id": "android-a", "name": "MuMu安卓设备"}
    ])
    assert device.bound_device_id == "android-a"
    assert device.bound_device_name == "MuMu安卓设备"
    assert saved == [True]
