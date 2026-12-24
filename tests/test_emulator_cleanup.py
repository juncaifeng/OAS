import module.device.emulator_cleanup as cleanup


def test_emulator_process_name_matching():
    assert cleanup.is_emulator_process_name("MuMuNxMain.exe")
    assert cleanup.is_emulator_process_name("MuMuRemoteService.exe")
    assert cleanup.is_emulator_process_name("MumuRemoteHealthd.exe")
    assert cleanup.is_emulator_process_name("NemuPlayer.exe")
    assert cleanup.is_emulator_process_name("HD-Player.exe")
    assert cleanup.is_emulator_process_name("dnplayer.exe")
    assert not cleanup.is_emulator_process_name("python.exe")
    assert not cleanup.is_emulator_process_name("adb.exe")
    assert not cleanup.is_emulator_process_name("onmyoji.exe")


def test_emulator_service_matching():
    assert cleanup.is_emulator_service("MuMuRemoteService", "", r'"E:\\Program Files\\MuMuPlayer\\nx_main\\MuMuRemoteService.exe" --service')
    assert cleanup.is_emulator_service("SomeName", "LDPlayer Service", r"C:\\LDPlayer\\LdVBoxSVC.exe")
    assert not cleanup.is_emulator_service("OASBackend", "OAS Backend", r"C:\\OAS\\server.exe")


def test_cleanup_elevates_when_service_process_remains(monkeypatch):
    events = {"elevated": [], "procs": [{"pid": 100, "name": "MuMuNxMain.exe"}, {"pid": 200, "name": "MuMuRemoteService.exe"}], "service_status": "running"}

    monkeypatch.setattr(cleanup.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(cleanup, "_is_admin", lambda: False)
    monkeypatch.setattr(cleanup, "list_emulator_processes", lambda *a, **k: list(events["procs"]))
    monkeypatch.setattr(cleanup, "list_emulator_services", lambda *a, **k: [
        {"name": "MuMuRemoteService", "display_name": "MuMuRemoteService", "binpath": "MuMuRemoteService.exe", "status": events["service_status"]}
    ])

    def stop_services(names):
        return [], [{"target": f"service:{name}", "error": "需要管理员权限"} for name in names]

    def kill_processes(*args, **kwargs):
        events["procs"] = [item for item in events["procs"] if item["name"] != "MuMuNxMain.exe"]
        return [], [{"pid": 200, "name": "MuMuRemoteService.exe", "error": "需要管理员权限"}]

    def elevate(names):
        events["elevated"].append(names)
        events["procs"] = []
        events["service_status"] = "stopped"
        return True, ""

    monkeypatch.setattr(cleanup, "stop_emulator_services", stop_services)
    monkeypatch.setattr(cleanup, "kill_emulator_processes", kill_processes)
    monkeypatch.setattr(cleanup, "_run_elevated_cleanup", elevate)

    result = cleanup.cleanup_emulators()

    assert events["elevated"] == [["MuMuRemoteService"]]
    assert result["success"] is True
    assert result["elevated"] is True
    assert {item["name"] for item in result["killed_processes"]} == {"MuMuNxMain.exe", "MuMuRemoteService.exe"}
    assert result["stopped_services"] == [{"name": "MuMuRemoteService", "display_name": "MuMuRemoteService"}]
    assert result["failed"] == []
    assert result["remaining_processes"] == []


def test_cleanup_reports_failure_when_elevation_cancelled(monkeypatch):
    events = {"procs": [{"pid": 200, "name": "MuMuRemoteService.exe"}]}

    monkeypatch.setattr(cleanup.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(cleanup, "_is_admin", lambda: False)
    monkeypatch.setattr(cleanup, "list_emulator_processes", lambda *a, **k: list(events["procs"]))
    monkeypatch.setattr(cleanup, "list_emulator_services", lambda *a, **k: [
        {"name": "MuMuRemoteService", "display_name": "MuMuRemoteService", "binpath": "MuMuRemoteService.exe", "status": "running"}
    ])
    monkeypatch.setattr(cleanup, "stop_emulator_services", lambda names: ([], [{"target": f"service:{name}", "error": "需要管理员权限"} for name in names]))
    monkeypatch.setattr(cleanup, "kill_emulator_processes", lambda *a, **k: ([], [{"pid": 200, "name": "MuMuRemoteService.exe", "error": "需要管理员权限"}]))
    monkeypatch.setattr(cleanup, "_run_elevated_cleanup", lambda names: (False, "已取消管理员授权"))

    result = cleanup.cleanup_emulators()

    assert result["success"] is False
    assert result["elevated"] is True
    assert result["remaining_processes"] == [{"pid": 200, "name": "MuMuRemoteService.exe"}]
    targets = {item["target"] for item in result["failed"]}
    assert "管理员授权" in targets
    assert "service:MuMuRemoteService" in targets
    assert "process:MuMuRemoteService.exe (200)" in targets


def test_stop_all_emulators_route_stops_instances_and_cleans(monkeypatch):
    import asyncio

    import module.device.emulator_cleanup as cleanup_module
    import module.server.device_router as router
    from module.server.script_process import ScriptState

    stopped = []

    class FakeProcess:
        state = ScriptState.RUNNING
        _process = None

        async def stop(self):
            self.state = ScriptState.INACTIVE
            stopped.append("oas1")

    class FakeMM:
        script_process = {"oas1": FakeProcess()}

    monkeypatch.setattr(router, "mm", FakeMM())
    monkeypatch.setattr(cleanup_module, "cleanup_emulators", lambda: {
        "success": True,
        "elevated": False,
        "stopped_services": [],
        "killed_processes": [],
        "failed": [],
        "remaining_processes": [],
    })

    result = asyncio.run(router.device_stop_all_emulators())

    assert stopped == ["oas1"]
    assert result["stopped_instances"] == ["oas1"]
    assert result["success"] is True
