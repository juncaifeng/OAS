"""ADB / MuMu 设备发现与稳定绑定辅助。

设备名称优先使用 MuMu 管理器里的实例名（如 "MuMu安卓设备-1"），
否则回退到 Android 型号；绑定身份优先使用 android_id（跨重启稳定），
再回退到 boot_id / serial。
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from module.device.env import IS_WINDOWS
from module.logger import logger

# MuMu 12/15 多开端口：实例 0 = 16384，实例 1 = 16416，每多开一个 +32
# 以及旧版 MuMu 6 / 通用 / 夜神端口。
ADB_AUTO_SERIALS = (
    tuple(f"127.0.0.1:{16384 + 32 * index}" for index in range(8))
    + ("127.0.0.1:7555", "127.0.0.1:5555", "127.0.0.1:62001")
)
_ADB_LAST_ATTEMPT = 0.0
_ADB_INFO_CACHE: dict[str, tuple[dict, float]] = {}
_MUMU_INFO_CACHE: dict[str, tuple[dict, float]] = {}
_PROBE_TTL = 60.0
_MUMU_TTL = 15.0


def _run(args, timeout: float = 4.0) -> str:
    kwargs = {'capture_output': True, 'timeout': timeout}
    if IS_WINDOWS:
        kwargs['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    result = subprocess.run(args, **kwargs)
    return result.stdout.decode('utf-8', errors='ignore')


def _adb_binary() -> str:
    import adbutils

    return adbutils.adb_path()


def _find_mumu_manager(config=None) -> Path | None:
    candidates: list[Path] = []
    if config is not None:
        device_cfg = getattr(getattr(config, 'script', None), 'device', None)
        emu_path = str(getattr(device_cfg, 'emulatorinfo_path', '') or '')
        if emu_path:
            parent = Path(emu_path).parent
            candidates.append(parent / 'MuMuManager.exe')
            candidates.append(parent.parent / 'nx_main' / 'MuMuManager.exe')
    for env_key in ('ProgramFiles', 'ProgramFiles(x86)'):
        root = os.environ.get(env_key)
        if root:
            candidates.append(Path(root) / 'MuMuPlayer' / 'nx_main' / 'MuMuManager.exe')
            candidates.append(Path(root) / 'Netease' / 'MuMuPlayer' / 'nx_main' / 'MuMuManager.exe')
    try:
        import psutil

        for proc in psutil.process_iter(['name', 'exe']):
            try:
                name = str(proc.info.get('name') or '').lower()
                exe = str(proc.info.get('exe') or '')
                if name in ('mumunxmain.exe', 'mumuplayer.exe') and exe:
                    candidates.append(Path(exe).parent / 'MuMuManager.exe')
            except Exception:
                continue
    except Exception:
        pass
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except Exception:
            continue
    return None


def get_mumu_instances(config=None) -> dict[int, dict]:
    """返回 {adb_port: {index, name, port, pid}}，失败或未安装返回空字典。"""
    manager = _find_mumu_manager(config)
    if manager is None:
        return {}
    key = str(manager)
    cached = _MUMU_INFO_CACHE.get(key)
    if cached and time.time() - cached[1] < _MUMU_TTL:
        return cached[0]
    result: dict[int, dict] = {}
    try:
        text = _run([str(manager), 'info', '-v', 'all'], timeout=4.0)
        data = json.loads(text.strip() or '{}')
        if isinstance(data, dict):
            for index, item in data.items():
                if not isinstance(item, dict):
                    continue
                try:
                    idx = int(item.get('index', index))
                except (TypeError, ValueError):
                    try:
                        idx = int(index)
                    except (TypeError, ValueError):
                        continue
                try:
                    port = int(item.get('adb_port') or (16384 + 32 * idx))
                except (TypeError, ValueError):
                    port = 16384 + 32 * idx
                result[port] = {
                    'index': idx,
                    'port': port,
                    'name': str(item.get('name') or '').strip() or f'MuMu安卓设备-{idx}',
                    'pid': item.get('pid'),
                    'state': item.get('player_state', ''),
                }
    except Exception:
        result = {}
    _MUMU_INFO_CACHE[key] = (result, time.time())
    return result


def _probe_adb_device(serial: str) -> dict:
    """读取设备型号与稳定标识（android_id 优先，boot_id 兜底）。"""
    cached = _ADB_INFO_CACHE.get(serial)
    if cached and time.time() - cached[1] < _PROBE_TTL:
        return dict(cached[0])
    info = {
        'serial': serial,
        'model': '',
        'device': '',
        'android_id': '',
        'boot_id': '',
    }
    command = (
        "getprop ro.product.model; echo __OAS_SEP__; "
        "getprop ro.product.device; echo __OAS_SEP__; "
        "settings get secure android_id; echo __OAS_SEP__; "
        "cat /proc/sys/kernel/random/boot_id"
    )
    try:
        output = _run([_adb_binary(), '-s', serial, 'shell', command], timeout=4.0)
        parts = output.split('__OAS_SEP__')
        def clean(value: str) -> str:
            lines = [line.strip() for line in value.splitlines() if line.strip()]
            return lines[-1] if lines else ''
        info['model'] = clean(parts[0]) if len(parts) > 0 else ''
        info['device'] = clean(parts[1]) if len(parts) > 1 else ''
        info['android_id'] = clean(parts[2]) if len(parts) > 2 else ''
        info['boot_id'] = clean(parts[3]) if len(parts) > 3 else ''
    except Exception:
        pass
    _ADB_INFO_CACHE[serial] = (dict(info), time.time())
    return info


def get_adb_device_info(serial: str, config=None) -> dict:
    info = _probe_adb_device(serial)
    identity = info.get('android_id') or info.get('boot_id') or serial
    mumu = {}
    for port, item in get_mumu_instances(config).items():
        if str(port) == str(serial).split(':')[-1]:
            mumu = item
            break
    model = info.get('model') or info.get('device') or ''
    name = mumu.get('name') or model or serial
    info.update({
        'name': name,
        'model': model,
        'device_id': identity,
        'android_id': info.get('android_id', ''),
        'boot_id': info.get('boot_id', ''),
        'mumu_name': mumu.get('name', ''),
        'mumu_index': mumu.get('index'),
    })
    return info


def dedupe_device_infos(infos: list[dict]) -> list[dict]:
    seen = set()
    result = []
    for info in infos:
        key = info.get('device_id') or info.get('serial')
        if key in seen:
            continue
        seen.add(key)
        result.append(info)
    return result


def select_adb_device(devices: list[dict], serial: str, bound_device_id: str = '') -> str | None:
    """按稳定绑定身份选择设备；绑定失效时返回 None，不会误选其它设备。"""
    bound = str(bound_device_id or '').strip()
    if bound:
        for device in devices:
            if device.get('device_id') == bound or device.get('android_id') == bound or device.get('boot_id') == bound:
                return device.get('serial')
        return None
    configured = str(serial or '').strip()
    if not configured or configured == 'auto':
        return devices[0].get('serial') if devices else None
    for device in devices:
        if device.get('serial') == configured:
            return configured
    return None


def list_adb_devices(config=None, auto_connect: bool = False, min_interval: float = 10.0) -> list[dict]:
    """列出 ADB 设备（含名称/稳定 ID），绑定设备存在时优先保留其当前端口。"""
    try:
        from adbutils import AdbClient

        client = AdbClient(host='127.0.0.1', port=5037)
        current = [device.serial for device in client.device_list()]
        device_cfg = getattr(getattr(config, 'script', None), 'device', None)
        configured = str(getattr(device_cfg, 'serial', '') or '')
        bound_id = str(getattr(device_cfg, 'bound_device_id', '') or '')
        mumu = get_mumu_instances(config)

        global _ADB_LAST_ATTEMPT
        now = time.time()
        if auto_connect and now - _ADB_LAST_ATTEMPT >= min_interval:
            _ADB_LAST_ATTEMPT = now
            candidates: list[str] = []
            if configured and configured != 'auto' and ':' in configured and not configured.startswith('emulator-'):
                candidates.append(configured)
            for port in sorted(mumu):
                candidates.append(f'127.0.0.1:{port}')
            candidates.extend(ADB_AUTO_SERIALS)
            seen = set()
            for serial in candidates:
                if serial in seen:
                    continue
                seen.add(serial)
                if serial in current:
                    continue
                try:
                    client.connect(serial)
                except Exception:
                    continue
            current = [device.serial for device in client.device_list()]

        preferred: list[str] = []
        if configured and configured != 'auto':
            preferred.append(configured)
        for port in sorted(mumu):
            serial = f'127.0.0.1:{port}'
            if serial not in preferred:
                preferred.append(serial)
        for serial in ADB_AUTO_SERIALS:
            if serial not in preferred:
                preferred.append(serial)
        ordered = [serial for serial in preferred if serial in current]
        ordered += [serial for serial in current if serial not in ordered]

        infos = [get_adb_device_info(serial, config=config) for serial in ordered]
        if bound_id:
            infos.sort(key=lambda item: 0 if (
                item.get('device_id') == bound_id or item.get('android_id') == bound_id or item.get('boot_id') == bound_id
            ) else 1)
        return dedupe_device_infos(infos)
    except Exception:
        return []


def resolve_bound_serial(config) -> str | None:
    """解析当前配置绑定设备的实际 ADB serial；未绑定则返回原 serial。"""
    try:
        device = config.script.device
    except Exception:
        return None
    serial = str(getattr(device, 'serial', '') or '')
    bound = str(getattr(device, 'bound_device_id', '') or '').strip()
    if serial == 'auto' and not bound:
        return None
    if not bound and serial == 'auto':
        return None
    devices = list_adb_devices(config=config, auto_connect=True, min_interval=0.0)
    if bound:
        selected = select_adb_device(devices, serial, bound)
        if selected:
            if selected != serial:
                logger.info(f'Bound device resolved to current port: {serial} -> {selected}')
            return selected
        fallback = serial if serial and serial != 'auto' else None
        if fallback:
            logger.warning(f'Bound device {bound} not found, fallback to last serial {fallback}')
        return fallback
    return serial if serial and serial != 'auto' else None
