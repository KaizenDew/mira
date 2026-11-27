"""Süreç listesi: Windows'ta tek sistem çağrısıyla.

psutil her süreci tek tek açıp sorgular; güvenlik yazılımı bu erişimleri denetlediğinde bir tarama
onlarca saniye sürüp bir çekirdeği meşgul ediyordu. WTSEnumerateProcessesExW hepsini tek seferde verir.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from typing import NamedTuple

import psutil


class Proc(NamedTuple):
    pid: int
    name: str
    rss: int  # bellekte kapladığı bayt (4 GB üstünde eksik görünür)


def _list_psutil() -> list[Proc]:
    out: list[Proc] = []
    for p in psutil.process_iter(["name", "memory_info"]):
        info = p.info
        if info["name"]:
            mem = info["memory_info"]
            out.append(Proc(p.pid, info["name"], mem.rss if mem else 0))
    return out


if sys.platform == "win32":

    class _Info(ctypes.Structure):  # WTS_PROCESS_INFO_EXW
        _fields_ = [
            ("SessionId", wintypes.DWORD), ("ProcessId", wintypes.DWORD), ("pProcessName", wintypes.LPWSTR),
            ("pUserSid", ctypes.c_void_p), ("NumberOfThreads", wintypes.DWORD), ("HandleCount", wintypes.DWORD),
            ("PagefileUsage", wintypes.DWORD), ("PeakPagefileUsage", wintypes.DWORD),
            ("WorkingSetSize", wintypes.DWORD), ("PeakWorkingSetSize", wintypes.DWORD),
            ("UserTime", ctypes.c_longlong), ("KernelTime", ctypes.c_longlong),
        ]

    _wts = ctypes.WinDLL("wtsapi32", use_last_error=True)
    _wts.WTSEnumerateProcessesExW.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD), wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(_Info)), ctypes.POINTER(wintypes.DWORD),
    ]
    _wts.WTSEnumerateProcessesExW.restype = wintypes.BOOL
    _wts.WTSFreeMemoryExW.argtypes = [ctypes.c_int, ctypes.c_void_p, wintypes.ULONG]
    _ANY_SESSION = 0xFFFFFFFE

    def list_processes() -> list[Proc]:
        level, count, rows = wintypes.DWORD(1), wintypes.DWORD(), ctypes.POINTER(_Info)()
        if not _wts.WTSEnumerateProcessesExW(None, ctypes.byref(level), _ANY_SESSION, ctypes.byref(rows), ctypes.byref(count)):
            return _list_psutil()
        try:
            return [
                Proc(rows[i].ProcessId, rows[i].pProcessName, rows[i].WorkingSetSize)
                for i in range(count.value)
                if rows[i].pProcessName
            ]
        finally:
            _wts.WTSFreeMemoryExW(1, rows, count.value)  # 1: WTSTypeProcessInfoLevel1

else:
    list_processes = _list_psutil


def is_running(prefix: str) -> bool:
    target = prefix.lower()
    return any(p.name.lower().startswith(target) for p in list_processes())
