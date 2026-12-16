from module.server.device_router import ADB_AUTO_SERIALS, dedupe_device_serials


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
