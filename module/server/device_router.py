"""设备绑定与心跳检测。

只做轻量探测：枚举桌面客户端窗口、读取窗口状态、查询 ADB 设备，
不实例化 Device（避免启动模拟器/客户端等副作用）。
"""
from __future__ import annotations

import re
import subprocess
import time
from datetime import datetime

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from module.device import pkg_resources as _pkg_resources  # noqa: F401  (patch adbutils import)
from module.device.env import IS_WINDOWS
from module.server.main_manager import mm
from module.server.setting import State

device_app = APIRouter(prefix="/device", tags=["device"])

TARGET_SIZE = (1280, 720)

# MuMu 12/15 多开端口：实例 0 = 16384，实例 1 = 16416，每多开一个 +32；
# 后面是旧版 MuMu 6 / 通用 / 夜神端口。
from module.device.adb_devices import (
    ADB_AUTO_SERIALS,
    get_adb_device_info,
    list_adb_devices,
    select_adb_device,
)
_ADB_LAST_ATTEMPT = 0.0


def _adb_identity(serial: str) -> str:
    """获取设备稳定标识（android_id 优先，boot_id/serial 兜底）。"""
    try:
        return str(get_adb_device_info(serial).get('device_id') or '')
    except Exception:
        return ''


def dedupe_device_serials(serials: list[str], identities: dict[str, str]) -> list[str]:
    """按设备稳定身份去重，保留列表靠前 serial（只留 MuMu 16xxx 主端口）。"""
    seen = set()
    result = []
    for serial in serials:
        key = identities.get(serial) or serial
        if key in seen:
            continue
        seen.add(key)
        result.append(serial)
    return result


def _migrate_explicit_binding(config, devices: list[dict] | None = None) -> None:
    """把旧版显式 serial 绑定迁移为稳定 device_id 绑定。"""
    try:
        device = config.script.device
        serial = str(getattr(device, 'serial', '') or '')
        if not serial or serial == 'auto' or str(getattr(device, 'bound_device_id', '') or '').strip():
            return
        devices = devices if devices is not None else list_adb_devices(config=config, auto_connect=True)
        match = next((item for item in devices if item.get('serial') == serial), None)
        if not match or not match.get('device_id'):
            return
        device.bound_device_id = str(match.get('device_id') or '')
        device.bound_device_name = str(match.get('name') or match.get('model') or '')
        config.save()
    except Exception:
        pass


def _config(instance: str):
    if instance not in mm.all_script_files():
        raise HTTPException(status_code=404, detail=f"Instance {instance} not found")
    return mm.config_cache(instance)


def _is_admin() -> bool:
    if not IS_WINDOWS:
        return False
    import ctypes

    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _can_open_process(pid: int) -> bool:
    if not IS_WINDOWS:
        return True
    import ctypes

    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    ctypes.windll.kernel32.CloseHandle(handle)
    return True


def _window_detail(hwnd: int) -> dict:
    if not IS_WINDOWS:
        return {"width": 0, "height": 0, "foreground": False}
    try:
        from win32gui import GetClientRect, GetForegroundWindow

        from module.device.method.desktop_impl import dpi_awareness

        with dpi_awareness():
            left, top, right, bottom = GetClientRect(hwnd)
        return {
            "width": right - left,
            "height": bottom - top,
            "foreground": GetForegroundWindow() == hwnd,
        }
    except Exception:
        return {"width": 0, "height": 0, "foreground": False}


def _desktop_windows(config) -> list[dict]:
    if not IS_WINDOWS:
        return []
    try:
        from module.device.method.desktop_impl import desktop_window_titles, list_desktop_windows

        return list_desktop_windows(desktop_window_titles(config))
    except Exception:
        return []


def _install_root(game_path: str) -> str:
    if not IS_WINDOWS:
        return ""
    try:
        from module.device.method.desktop_impl import desktop_install_root

        return desktop_install_root(game_path)
    except Exception:
        return ""


def _auto_connect_enabled() -> bool:
    try:
        return bool(State.deploy_config.AutoConnect)
    except Exception:
        return True


def _adb_devices(config=None, auto_connect: bool = False) -> list[dict]:
    """列出 ADB 设备（含名称/型号/稳定 ID），自动连接 MuMu 多开端口并按设备去重。"""
    return list_adb_devices(config=config, auto_connect=auto_connect)


def _desktop_state(config) -> dict:
    desktop = config.script.desktop
    device = config.script.device
    windows = _desktop_windows(config)
    install_root = _install_root(str(getattr(desktop, "game_path", "") or ""))
    configured = str(getattr(device, "handle", "") or "").strip()
    input_mode = getattr(getattr(desktop, "control_method", None), "value", "real_input")

    detail_by_hwnd = {}
    for window in windows:
        detail_by_hwnd[window["hwnd"]] = _window_detail(window["hwnd"])

    matched = [window for window in windows if configured and window["title"] == configured]
    candidates = matched or windows
    bound = candidates[0] if candidates else None
    bound_detail = detail_by_hwnd.get(bound["hwnd"], {}) if bound else None
    access = {
        "oas_admin": _is_admin(),
        "can_access": _can_open_process(bound["pid"]) if bound else True,
    }

    blocking: list[str] = []
    warnings: list[str] = []
    if not windows:
        blocking.append("未检测到阴阳师桌面客户端窗口")
    if not install_root:
        warnings.append("未找到游戏安装目录，无法自动拉起客户端")
    if bound:
        if input_mode == "real_input" and not bound_detail.get("foreground"):
            blocking.append("窗口不在前台，真实输入会被系统阻止")
        size = (bound_detail.get("width"), bound_detail.get("height"))
        if size != TARGET_SIZE:
            warnings.append(f"客户端尺寸 {size[0]}x{size[1]}，建议 1280x720")
        if not access["oas_admin"] and not access["can_access"]:
            blocking.append("游戏窗口权限高于 OAS，请以管理员身份运行 OAS")

    return {
        "enabled": bool(desktop.enable),
        "input_mode": input_mode,
        "game_path": str(getattr(desktop, "game_path", "") or ""),
        "configured_handle": configured,
        "install_root": install_root,
        "windows": [
            {**window, **detail_by_hwnd.get(window["hwnd"], {})}
            for window in windows
        ],
        "bound": {**bound, **bound_detail} if bound else None,
        "access": access,
        "blocking": blocking,
        "warnings": warnings,
        "ready": bool(bound) and not blocking,
    }


def _adb_resolution(serial: str) -> str | None:
    """读取 Android 分辨率，统一成宽x高（横屏）。"""
    try:
        from adbutils import AdbClient

        client = AdbClient(host="127.0.0.1", port=5037)
        output = str(client.device(serial).shell("wm size"))
        matches = re.findall(r"(\d+)x(\d+)", output)
        if not matches:
            return None
        width, height = (int(part) for part in matches[-1])
        return f"{max(width, height)}x{min(width, height)}"
    except Exception:
        return None


def _adb_selection(config) -> tuple[str, list[dict], str | None]:
    serial = str(getattr(config.script.device, "serial", "") or "")
    bound_device_id = str(getattr(config.script.device, "bound_device_id", "") or "")
    devices = _adb_devices(config, auto_connect=_auto_connect_enabled())
    selected = select_adb_device(devices, serial, bound_device_id)
    return serial, devices, selected


def _adb_state(config) -> dict:
    serial, devices, selected = _adb_selection(config)
    bound_device_id = str(getattr(config.script.device, "bound_device_id", "") or "")
    bound_device_name = str(getattr(config.script.device, "bound_device_name", "") or "")
    selected_info = next((item for item in devices if item.get("serial") == selected), None)
    found = selected is not None
    resolution = _adb_resolution(selected) if selected else None
    resolution_ok = resolution in (None, "1280x720")

    issues = []
    if not found:
        if bound_device_id:
            issues.append(f"绑定的设备未连接：{bound_device_name or bound_device_id}（不会自动改用其他设备，请启动该模拟器或重新绑定）")
        elif serial == "auto":
            issues.append("未检测到 ADB 设备（serial=auto）")
        else:
            issues.append(f"未找到 ADB 设备 {serial}")
    if resolution and not resolution_ok:
        issues.append(f"模拟器分辨率 {resolution}，请在 MuMu 设置改为 1280x720")

    return {
        "serial": serial,
        "bound_device_id": bound_device_id,
        "bound_device_name": bound_device_name,
        "selected": selected,
        "selected_name": (selected_info or {}).get("name", ""),
        "selected_model": (selected_info or {}).get("model", ""),
        "devices": devices,
        "resolution": resolution,
        "resolution_ok": resolution_ok,
        "ready": found and resolution_ok,
        "issues": issues,
    }


def _status(instance: str, config) -> dict:
    desktop = _desktop_state(config)
    mode = "desktop" if config.script.desktop.enable else "adb"
    adb = _adb_state(config) if mode == "adb" else {
        "serial": str(getattr(config.script.device, "serial", "") or ""),
        "selected": None,
        "devices": [],
        "resolution": None,
        "resolution_ok": True,
        "ready": False,
        "issues": [],
        "skipped": True,
    }
    ready = desktop["ready"] if mode == "desktop" else adb["ready"]
    blocking = desktop["blocking"] if mode == "desktop" else adb["issues"]
    warnings = desktop["warnings"] if mode == "desktop" else []
    return {
        "instance": instance,
        "mode": mode,
        "ready": ready,
        "launchable": bool(desktop["install_root"]),
        "blocking": blocking,
        "warnings": warnings,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "desktop": desktop,
        "adb": adb,
    }


def _options(config) -> dict:
    _migrate_explicit_binding(config)
    desktop = _desktop_state(config)
    return {
        "desktop": desktop,
        "adb": _adb_state(config),
        "mode": "desktop" if config.script.desktop.enable else "adb",
    }


@device_app.get("/bindings")
async def device_bindings():
    """所有实例的设备绑定，用于在设备页显示“哪个端口属于哪个实例”。"""
    def collect():
        result = []
        devices = _adb_devices(None, auto_connect=_auto_connect_enabled())
        for name in mm.all_script_files():
            try:
                config = mm.config_cache(name)
            except Exception:
                continue
            process = mm.script_process.get(name)
            if not config.script.desktop.enable:
                _migrate_explicit_binding(config, devices)
            serial = str(getattr(config.script.device, "serial", "") or "")
            bound_id = str(getattr(config.script.device, "bound_device_id", "") or "")
            bound_name = str(getattr(config.script.device, "bound_device_name", "") or "")
            mode = "desktop" if config.script.desktop.enable else "adb"
            match = None
            if mode == "adb":
                if bound_id:
                    match = next((item for item in devices if item.get("device_id") == bound_id
                                  or item.get("android_id") == bound_id or item.get("boot_id") == bound_id), None)
                elif serial and serial != "auto":
                    match = next((item for item in devices if item.get("serial") == serial), None)
            device_id = bound_id or (str(match.get("device_id") or "") if match else "")
            device_name = (str(match.get("name") or "") if match else "") or bound_name
            resolved_serial = str(match.get("serial") or "") if match else (serial if serial != "auto" else "")
            result.append({
                "config": name,
                "mode": mode,
                "serial": serial,
                "device_id": device_id,
                "device_name": device_name or ("自动选择" if mode == "adb" and serial == "auto" and not bound_id else ""),
                "resolved_serial": resolved_serial,
                "model": str(match.get("model") or "") if match else "",
                "online": bool(match) if mode == "adb" and (bound_id or serial != "auto") else False,
                "desktop_handle": str(getattr(config.script.device, "handle", "") or ""),
                "desktop_title": str(getattr(config.script.desktop, "window_title", "") or ""),
                "state": int(process.state) if process is not None else 0,
            })
        return result

    return await run_in_threadpool(collect)


@device_app.get("/status")
async def device_status(instance: str):
    config = _config(instance)
    return await run_in_threadpool(_status, instance, config)


@device_app.get("/options")
async def device_options(instance: str):
    config = _config(instance)
    return await run_in_threadpool(_options, config)


@device_app.get("/frame")
async def device_frame(instance: str):
    """抓取一张当前 ADB 画面，用于设备页确认分辨率/HDR/黑屏等问题。"""
    config = _config(instance)
    if config.script.desktop.enable:
        raise HTTPException(status_code=400, detail="桌面模式请使用素材标注页面预览画面")

    def capture():
        _, _, selected = _adb_selection(config)
        if not selected:
            return None
        import subprocess

        import adbutils

        # exec-out 才是二进制安全的；AdbDevice.shell() 会做换行转换，PNG 会损坏
        result = subprocess.run(
            [adbutils.adb_path(), "-s", selected, "exec-out", "screencap", "-p"],
            capture_output=True,
            timeout=20,
        )
        data = result.stdout
        return data if data.startswith(b"\x89PNG\r\n\x1a\n") else None

    data = await run_in_threadpool(capture)
    if not data:
        raise HTTPException(status_code=400, detail="No ADB device")
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "no-store"})


@device_app.post("/launch")
async def device_launch(instance: str):
    config = _config(instance)

    def launch() -> bool:
        from module.device.method.desktop_impl import desktop_launch_instance

        return desktop_launch_instance(config)

    success = await run_in_threadpool(launch)
    return {"success": bool(success)}


@device_app.post("/emulators/stop-all")
async def device_stop_all_emulators():
    """全局关闭所有模拟器：先停止运行中的 OAS 实例，再结束模拟器进程与服务。"""
    from module.device.emulator_cleanup import cleanup_emulators
    from module.server.script_process import ScriptState

    stopped_instances: list[str] = []
    instance_errors: list[dict] = []
    for name, process in list(mm.script_process.items()):
        child = getattr(process, "_process", None)
        is_running = process.state != ScriptState.INACTIVE or bool(child is not None and child.is_alive())
        if not is_running:
            continue
        try:
            await process.stop()
            stopped_instances.append(name)
        except Exception as error:
            instance_errors.append({"target": f"instance:{name}", "error": str(error)})

    try:
        result = await run_in_threadpool(cleanup_emulators)
    except Exception as error:
        result = {
            "success": False,
            "elevated": False,
            "stopped_services": [],
            "killed_processes": [],
            "failed": [],
            "remaining_processes": [],
        }
        instance_errors.append({"target": "emulator-cleanup", "error": str(error)})

    result["stopped_instances"] = stopped_instances
    result["failed"] = instance_errors + list(result.get("failed") or [])
    result["success"] = bool(result.get("success")) and not instance_errors
    return result
