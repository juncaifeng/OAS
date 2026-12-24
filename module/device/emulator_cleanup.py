"""关闭所有模拟器进程及后台服务（Windows）。

用于清理 MuMu / Nemu / Nox / BlueStacks / LDPlayer 等模拟器残留进程与
Windows 服务（例如 MuMuRemoteService），避免退出模拟器后后台进程卡住导致
再次启动失败。需要管理员权限的服务操作会自动请求 UAC 提权。
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from module.device.env import IS_WINDOWS

# 模拟器进程名前缀（不区分大小写，去掉 .exe 后匹配）
EMULATOR_PROCESS_PREFIXES = (
    'mumu', 'nemu',
    'nox', 'bignox',
    'hd-player', 'bstk', 'bluestacks',
    'dnplayer', 'ldplayer', 'ldvbox', 'ld9boxheadless',
)

# Windows 服务名 / 显示名 / 可执行路径中包含这些片段时视为模拟器服务
EMULATOR_SERVICE_TOKENS = (
    'mumu', 'nemu', 'nox', 'bluestacks', 'ldplayer', 'dnplayer',
)


def is_emulator_process_name(name: str) -> bool:
    stem = os.path.splitext(os.path.basename(str(name or '').strip()))[0].lower()
    return bool(stem and stem.startswith(EMULATOR_PROCESS_PREFIXES))


def is_emulator_service(name: str, display_name: str = '', binpath: str = '') -> bool:
    text = ' '.join((str(name or ''), str(display_name or ''), str(binpath or ''))).lower()
    return any(token in text for token in EMULATOR_SERVICE_TOKENS)


def _load_psutil(psutil_module=None):
    if psutil_module is not None:
        return psutil_module
    try:
        import psutil
        return psutil
    except Exception:
        return None


def _is_admin() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def list_emulator_processes(psutil_module=None) -> list[dict[str, Any]]:
    ps = _load_psutil(psutil_module)
    if ps is None:
        return []
    current_pid = os.getpid()
    result = []
    try:
        iterator = ps.process_iter(['pid', 'name'])
    except Exception:
        return []
    for proc in iterator:
        try:
            info = getattr(proc, 'info', {}) or {}
            pid = int(info.get('pid') if info.get('pid') is not None else proc.pid)
            name = str(info.get('name') or '')
        except Exception:
            continue
        if pid == current_pid or not is_emulator_process_name(name):
            continue
        result.append({'pid': pid, 'name': name})
    return sorted(result, key=lambda item: (item['name'].lower(), item['pid']))


def list_emulator_services(psutil_module=None) -> list[dict[str, Any]]:
    ps = _load_psutil(psutil_module)
    if ps is None or not IS_WINDOWS or not hasattr(ps, 'win_service_iter'):
        return []
    result = []
    try:
        services = list(ps.win_service_iter())
    except Exception:
        return []
    for service in services:
        try:
            info = service.as_dict()
            name = str(info.get('name') or service.name() or '')
            display_name = str(info.get('display_name') or name)
            binpath = str(info.get('binpath') or '')
            status = str(info.get('status') or '')
        except Exception:
            continue
        if not is_emulator_service(name, display_name, binpath):
            continue
        result.append({
            'name': name,
            'display_name': display_name or name,
            'binpath': binpath,
            'status': status,
        })
    return sorted(result, key=lambda item: item['name'].lower())


def _decode_output(data: bytes | None) -> str:
    return (data or b'').decode(errors='ignore').strip()


def stop_emulator_services(service_names: list[str]) -> tuple[list[dict], list[dict]]:
    if not IS_WINDOWS or not service_names:
        return [], []
    stopped = []
    errors = []
    for name in service_names:
        try:
            completed = subprocess.run(
                ['sc.exe', 'stop', name],
                capture_output=True,
                timeout=15,
            )
            code = completed.returncode
            output = _decode_output(completed.stdout) + ' ' + _decode_output(completed.stderr)
            output = output.strip()
            if code in (0, 1062):
                stopped.append({'name': name})
            else:
                message = '需要管理员权限' if code == 5 else (output or f'exit code {code}')
                errors.append({'target': f'service:{name}', 'error': message})
        except Exception as error:
            errors.append({'target': f'service:{name}', 'error': str(error)})
    if stopped:
        time.sleep(1)
    return stopped, errors


def kill_emulator_processes(psutil_module=None) -> tuple[list[dict], list[dict]]:
    if not IS_WINDOWS:
        return [], []
    ps = _load_psutil(psutil_module)
    if ps is None:
        return [], []
    current_pid = os.getpid()
    targets = {}
    try:
        iterator = ps.process_iter(['pid', 'name'])
    except Exception:
        return [], []
    for proc in iterator:
        try:
            info = getattr(proc, 'info', {}) or {}
            pid = int(info.get('pid') if info.get('pid') is not None else proc.pid)
            name = str(info.get('name') or '')
        except Exception:
            continue
        if pid == current_pid or not is_emulator_process_name(name):
            continue
        targets[pid] = proc
        try:
            for child in proc.children(recursive=True):
                if child.pid != current_pid:
                    targets[int(child.pid)] = child
        except Exception:
            pass

    infos = {}
    for pid, proc in targets.items():
        try:
            infos[pid] = str((getattr(proc, 'info', {}) or {}).get('name') or proc.name())
        except Exception:
            infos[pid] = ''

    errors = []
    active = []
    no_such = getattr(ps, 'NoSuchProcess', None)
    access_denied = getattr(ps, 'AccessDenied', None)

    def _failed(pid: int, error: Exception):
        if no_such is not None and isinstance(error, no_such):
            return
        if access_denied is not None and isinstance(error, access_denied):
            message = '需要管理员权限'
        else:
            message = str(error)
        errors.append({'pid': pid, 'name': infos.get(pid, ''), 'error': message})

    for pid, proc in targets.items():
        if not proc.is_running():
            continue
        try:
            proc.terminate()
            active.append(proc)
        except Exception as error:
            _failed(pid, error)

    if active:
        try:
            gone, alive = ps.wait_procs(active, timeout=2)
        except Exception:
            gone, alive = [], active
        for proc in alive:
            try:
                proc.kill()
            except Exception as error:
                _failed(int(proc.pid), error)
        if alive:
            try:
                ps.wait_procs(alive, timeout=2)
            except Exception:
                pass
    return [], errors


def _build_elevated_script(service_names: list[str]) -> str:
    safe_names = ','.join("'" + str(name).replace("'", "''") + "'" for name in service_names)
    prefixes = ','.join("'" + prefix + "'" for prefix in EMULATOR_PROCESS_PREFIXES)
    return f"""
$ErrorActionPreference = 'SilentlyContinue'
$services = @({safe_names})
foreach ($name in $services) {{
    & sc.exe stop $name | Out-Null
}}
Start-Sleep -Milliseconds 1200
$prefixes = @({prefixes})
Get-CimInstance Win32_Process | ForEach-Object {{
    $processName = [string]$_.Name
    $stem = [System.IO.Path]::GetFileNameWithoutExtension($processName).ToLowerInvariant()
    foreach ($prefix in $prefixes) {{
        if ($stem.StartsWith($prefix)) {{
            & taskkill.exe /F /T /PID $_.ProcessId | Out-Null
            break
        }}
    }}
}}
"""


def _run_elevated_cleanup(service_names: list[str]) -> tuple[bool, str]:
    if not IS_WINDOWS:
        return False, '仅支持 Windows'
    script_path = None
    try:
        fd, path = tempfile.mkstemp(prefix='oas-emulator-cleanup-', suffix='.ps1')
        os.close(fd)
        script_path = Path(path)
        script_path.write_text(_build_elevated_script(service_names), encoding='utf-8-sig')
        quoted = str(script_path).replace("'", "''")
        command = (
            "try { "
            "Start-Process -FilePath 'powershell.exe' -Verb RunAs -Wait -ErrorAction Stop "
            f"-ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File','{quoted}'); "
            "exit 0 "
            "} catch { Write-Error $_.Exception.Message; exit 1 }"
        )
        completed = subprocess.run(
            ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', command],
            capture_output=True,
            timeout=60,
        )
        output = (_decode_output(completed.stdout) + ' ' + _decode_output(completed.stderr)).strip()
        if completed.returncode == 0:
            return True, ''
        lowered = output.lower()
        if 'cancel' in lowered or '取消' in output or '1223' in output:
            return False, '已取消管理员授权'
        return False, output or f'管理员清理退出码 {completed.returncode}'
    except Exception as error:
        return False, str(error)
    finally:
        if script_path is not None:
            try:
                script_path.unlink()
            except OSError:
                pass


def cleanup_emulators(*, allow_elevate: bool = True, psutil_module=None) -> dict[str, Any]:
    """停止所有匹配的模拟器服务并结束残留进程。

    返回结构：
        success: 是否没有失败项且没有残留进程
        elevated: 是否触发了 UAC 提权清理
        stopped_services: 本次从运行中变为停止的服务
        killed_processes: 清理前存在、清理后已消失的进程
        failed: 失败项列表 [{target, error}]
        remaining_processes: 清理后仍存在的模拟器进程
    """
    if not IS_WINDOWS:
        return {
            'success': True,
            'elevated': False,
            'stopped_services': [],
            'killed_processes': [],
            'failed': [],
            'remaining_processes': [],
        }

    initial_processes = list_emulator_processes(psutil_module)
    initial_services = list_emulator_services(psutil_module)
    running_service_names = [
        item['name'] for item in initial_services
        if str(item.get('status') or '') != 'stopped'
    ]
    _, service_step_errors = stop_emulator_services(running_service_names)
    _, process_step_errors = kill_emulator_processes(psutil_module)
    if initial_processes or running_service_names:
        time.sleep(1)

    remaining = list_emulator_processes(psutil_module)
    services_after = {item['name']: item for item in list_emulator_services(psutil_module)}
    still_running = [
        item['name'] for item in initial_services
        if item.get('status') != 'stopped'
        and services_after.get(item['name'], {}).get('status') not in (None, 'stopped')
    ]

    elevated = False
    elevation_error = ''
    if allow_elevate and not _is_admin() and (still_running or remaining):
        elevated = True
        ok, error = _run_elevated_cleanup([item['name'] for item in initial_services])
        if ok:
            time.sleep(1)
            remaining = list_emulator_processes(psutil_module)
            services_after = {item['name']: item for item in list_emulator_services(psutil_module)}
            still_running = [
                item['name'] for item in initial_services
                if item.get('status') != 'stopped'
                and services_after.get(item['name'], {}).get('status') not in (None, 'stopped')
            ]
        else:
            elevation_error = error

    failed = []
    if elevation_error:
        failed.append({'target': '管理员授权', 'error': elevation_error})
    for name in still_running:
        error = next(
            (item['error'] for item in service_step_errors if item.get('target') == f'service:{name}'),
            '服务仍在运行',
        )
        failed.append({'target': f'service:{name}', 'error': error})
    for item in remaining:
        error = next(
            (err['error'] for err in process_step_errors if err.get('pid') == item['pid']),
            '进程仍在运行',
        )
        failed.append({'target': f"process:{item['name']} ({item['pid']})", 'error': error})

    remaining_pids = {item['pid'] for item in remaining}
    killed_processes = [item for item in initial_processes if item['pid'] not in remaining_pids]
    stopped_services = [
        {'name': item['name'], 'display_name': item.get('display_name') or item['name']}
        for item in initial_services
        if item.get('status') != 'stopped'
        and services_after.get(item['name'], {}).get('status') in (None, 'stopped')
    ]

    return {
        'success': not failed and not remaining,
        'elevated': elevated,
        'stopped_services': stopped_services,
        'killed_processes': killed_processes,
        'failed': failed,
        'remaining_processes': remaining,
    }
