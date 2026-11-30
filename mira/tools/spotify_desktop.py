"""Spotify masaüstü uygulamasını Windows üzerinden yönetme: açma, pencereyi bulma, Oynat düğmesine tıklama.

mira/tools/spotify.py içinden ayrıldı (Web API ve arama orada kalır); adlar oradan da içe aktarılır.
"""
from __future__ import annotations

import ctypes
import json
import os
import platform
import re
import subprocess
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

from mira.tools import _winproc
from mira.tools._proc import PS_UTF8

# Win32 SendInput fare sabitleri
INPUT_MOUSE = 0


MOUSEEVENTF_LEFTDOWN = 0x0002


MOUSEEVENTF_LEFTUP = 0x0004


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


def _click_screen_point(x: int, y: int) -> None:
    """64-bit Win32 SendInput ile belirtilen ekran koordinatına gerçek sol tıklama gönderir."""
    if platform.system() != "Windows":
        return
    user32 = ctypes.windll.user32
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.SetCursorPos.restype = wintypes.BOOL
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL

    # Kullanıcının imlecini kaybetmemek için tıklamadan önceki yeri hatırla, sonra geri koy
    before = wintypes.POINT()
    had_pos = bool(user32.GetCursorPos(ctypes.byref(before)))

    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.04)

    down = _INPUT(type=INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=MOUSEEVENTF_LEFTDOWN)))
    up = _INPUT(type=INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=MOUSEEVENTF_LEFTUP)))
    arr = (_INPUT * 2)(down, up)
    user32.SendInput(2, arr, ctypes.sizeof(_INPUT))

    if had_pos:
        time.sleep(0.05)
        user32.SetCursorPos(int(before.x), int(before.y))


def _is_spotify_running() -> bool:
    return _winproc.is_running("spotify")


def _find_spotify_desktop_exe() -> str | None:
    """Windows'ta Spotify masaüstü uygulamasının çalıştırılabilir dosyasını bulur."""
    if platform.system() != "Windows":
        return None
    import shutil

    found = shutil.which("spotify") or shutil.which("Spotify.exe")
    if found:
        return found
    candidates = [
        Path(os.environ.get("APPDATA", "")) / "Spotify" / "Spotify.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WindowsApps" / "Spotify.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Spotify" / "Spotify.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Spotify" / "Spotify.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Spotify" / "Spotify.exe",
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return None


def _launch_spotify_background() -> bool:
    """Spotify masaüstünü pencereyi öne getirmeden, simge durumunda başlatır (API'nin çalacağı cihaz için)."""
    if _is_spotify_running():
        return True
    exe = _find_spotify_desktop_exe()
    if exe:
        try:
            si = subprocess.STARTUPINFO()  # type: ignore[attr-defined]
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW  # type: ignore[attr-defined]
            si.wShowWindow = 7  # SW_SHOWMINNOACTIVE
            subprocess.Popen([exe, "--minimized"], startupinfo=si)
            return True
        except OSError:
            pass
    try:
        os.startfile("spotify:")  # type: ignore[attr-defined]
        return True
    except OSError:
        return False


def _minimize_spotify_windows() -> None:
    """Az önce başlatılan Spotify penceresi yine de açıldıysa odağı çalmadan simge durumuna küçültür."""
    if platform.system() != "Windows":
        return
    import ctypes

    from mira.tools.windows import _enumerate_windows

    for w in _enumerate_windows():
        if (w.get("process") or "").lower().startswith("spotify") and w.get("state") != "minimized":
            try:
                ctypes.windll.user32.ShowWindowAsync(int(w["hwnd"]), 7)  # SW_SHOWMINNOACTIVE
            except Exception:
                pass


def _ensure_spotify_desktop_open(wait_timeout: float = 12.0) -> tuple[bool, bool]:
    """
    Spotify masaüstü uygulaması kapalıysa önce uygulamayı başlatır ve
    ana penceresi görünür olana kadar bekler.
    Dönüş: (acik_mi, yeni_mi_baslatildi)
    """
    if platform.system() != "Windows":
        return False, False

    from mira.tools.windows import _enumerate_windows, manage_window

    def _has_spotify_window() -> bool:
        for w in _enumerate_windows():
            proc = (w.get("process") or "").lower()
            title = (w.get("title") or "").lower()
            if proc.startswith("spotify") or "spotify" in title:
                if "chrome" not in proc and "msedge" not in proc and "firefox" not in proc:
                    return True
        return False

    already_running = _is_spotify_running()
    if already_running and _has_spotify_window():
        manage_window("spotify", "restore")
        manage_window("spotify", "focus")
        return True, False

    # Masaüstü uygulamasını başlat (EXE -> spotify: protokolü -> Store AppsFolder)
    launched = False
    exe = _find_spotify_desktop_exe()
    if exe:
        try:
            subprocess.Popen([exe])
            launched = True
        except OSError:
            pass
    if not launched:
        try:
            os.startfile("spotify:")  # type: ignore[attr-defined]
            launched = True
        except OSError:
            pass
    if not launched:
        try:
            subprocess.Popen(["explorer.exe", r"shell:AppsFolder\SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"])
            launched = True
        except OSError:
            return False, False

    # Pencere gerçekten açılıp görünür olana kadar bekle
    deadline = time.time() + wait_timeout
    while time.time() < deadline:
        if _has_spotify_window():
            # Soğuk açılışta CEF/UI bileşenlerinin oturması için kısa ek bekleme
            time.sleep(1.8)
            manage_window("spotify", "focus")
            return True, True
        time.sleep(0.4)

    # Süreç başladıysa ama pencere gizliyse yine de devam et
    return _is_spotify_running(), True


def get_windows_media_session(prefer_spotify: bool = True) -> dict[str, Any]:
    """
    Windows 10/11 Global System Media Transport Controls (GSMTC) üzerinden
    Spotify (veya aktif medya oynatıcının) şu an çaldığı şarkıyı ve durumunu okur.
    """
    if platform.system() != "Windows":
        return {"ok": False, "error": "GSMTC yalnızca Windows'ta desteklenir."}

    ps_script = r"""
$ErrorActionPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(3000) | Out-Null
    return $netTask.Result
}
[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime] | Out-Null
$mgr = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
if (-not $mgr) { Write-Output '{}'; exit 0 }
$sessions = $mgr.GetSessions()
$chosen = $null
foreach ($s in $sessions) {
    $aid = ($s.SourceAppUserModelId -as [string])
    if ($aid -and $aid.ToLower().Contains("spotify")) { $chosen = $s; break }
}
if (-not $chosen) { $chosen = $mgr.GetCurrentSession() }
if (-not $chosen) { Write-Output '{}'; exit 0 }
$props = Await ($chosen.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
$pb = $chosen.GetPlaybackInfo()
$out = [ordered]@{
    ok = $true
    app_id = ($chosen.SourceAppUserModelId -as [string])
    title = ($props.Title -as [string])
    artist = ($props.Artist -as [string])
    album = ($props.AlbumTitle -as [string])
    status = ($pb.PlaybackStatus.ToString())
    playing = ($pb.PlaybackStatus.ToString() -eq "Playing")
}
$out | ConvertTo-Json -Compress
"""
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", PS_UTF8 + ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=6,
        )
        raw = (res.stdout or "").strip()
        if not raw or raw == "{}":
            return {"ok": False, "playing": False, "note": "Aktif Windows medya oturumu bulunamadı."}
        data = json.loads(raw)
        if not isinstance(data, dict) or not data.get("ok"):
            return {"ok": False, "playing": False}
        data["source"] = "windows_gsmtc"
        return data
    except Exception as exc:
        return {"ok": False, "playing": False, "error": str(exc)}


def find_green_play_button_in_image(img: Any) -> tuple[int, int] | None:
    """
    Verilen PIL Image (Spotify penceresinin ana içerik kırpması) içinde
    Spotify'ın parlak yeşil yuvarlak Çal/Play butonunun (#1ED760 / #1DB954)
    görüntü içi (x, y) merkez koordinatını döner.
    Alt oynatıcı barı bu fonksiyona hiç gönderilmediği için eski şarkıyı tıklama riski SIFIRDIR.
    """
    rgb = img.convert("RGB")
    w, h = rgb.size
    if w < 40 or h < 40:
        return None

    # Hız için 2x küçült (1000x700 -> 500x350, ~10ms'de taranır)
    step = 2
    sw, sh = max(1, w // step), max(1, h // step)
    small = rgb.resize((sw, sh))
    px = small.load()

    # 4x4 hücreli ızgarada yeşil yoğunluğu haritası çıkar
    cell = 4
    gw, gh = sw // cell, sh // cell
    if gw < 3 or gh < 3:
        return None

    grid = [[False] * gw for _ in range(gh)]
    for gy in range(gh):
        y0 = gy * cell
        for gx in range(gw):
            x0 = gx * cell
            green_hits = 0
            for dy in range(cell):
                for dx in range(cell):
                    r, g, b = px[x0 + dx, y0 + dy]
                    if 15 <= r <= 85 and 160 <= g <= 250 and 55 <= b <= 145 and (g - r) >= 95 and (g - b) >= 60:
                        green_hits += 1
            if green_hits >= 6:  # 16 pikselden en az 6'sı Spotify yeşili
                grid[gy][gx] = True

    # Bağlı bileşenler (BFS) ile en uygun dairesel yeşil butonu bul
    visited = [[False] * gw for _ in range(gh)]
    best_score = -1.0
    best_center: tuple[int, int] | None = None

    for gy in range(gh):
        for gx in range(gw):
            if not grid[gy][gx] or visited[gy][gx]:
                continue
            stack = [(gx, gy)]
            visited[gy][gx] = True
            cells: list[tuple[int, int]] = []
            while stack:
                cx, cy = stack.pop()
                cells.append((cx, cy))
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < gw and 0 <= ny < gh and grid[ny][nx] and not visited[ny][nx]:
                        visited[ny][nx] = True
                        stack.append((nx, ny))

            xs = [c[0] for c in cells]
            ys = [c[1] for c in cells]
            bw = (max(xs) - min(xs) + 1) * cell * step
            bh = (max(ys) - min(ys) + 1) * cell * step
            # Gerçek Spotify Play butonu genellikle 36px..96px çapında yuvarlaktır
            if bw < 26 or bh < 26 or bw > 140 or bh > 140:
                continue
            ratio = bw / max(1, bh)
            if not (0.62 <= ratio <= 1.6):
                continue
            # Üst-orta alandaki büyük ana Play butonunu tercih et
            area_score = len(cells) * (1.0 - abs(1.0 - ratio) * 0.5)
            # Sayfanın daha yukarısındaki (track header) butona hafif öncelik ver
            top_bonus = max(0.5, 1.4 - (min(ys) / max(1, gh)))
            score = area_score * top_bonus
            if score > best_score:
                best_score = score
                mid_x = int(((min(xs) + max(xs) + 1) / 2.0) * cell * step)
                mid_y = int(((min(ys) + max(ys) + 1) / 2.0) * cell * step)
                best_center = (mid_x, mid_y)

    return best_center


def _get_window_rect_for_target(process_prefix: str, title_keyword: str = "") -> tuple[int, int, int, int] | None:
    """Hedef uygulama penceresinin (left, top, right, bottom) ekran koordinatlarını döner."""
    if platform.system() != "Windows":
        return None
    from mira.tools.windows import _enumerate_windows

    wins = _enumerate_windows()
    pref = process_prefix.lower()
    kw = title_keyword.lower()

    chosen_hwnd = None
    for w in wins:
        proc = (w.get("process") or "").lower()
        title = (w.get("title") or "").lower()
        if pref and proc.startswith(pref):
            if not kw or kw in title:
                chosen_hwnd = int(w["hwnd"])
                break
            if chosen_hwnd is None:
                chosen_hwnd = int(w["hwnd"])
    if chosen_hwnd is None and kw:
        for w in wins:
            if kw in (w.get("title") or "").lower():
                chosen_hwnd = int(w["hwnd"])
                break
    if chosen_hwnd is None:
        return None

    rect = wintypes.RECT()
    user32 = ctypes.windll.user32
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    if not user32.GetWindowRect(wintypes.HWND(chosen_hwnd), ctypes.byref(rect)):
        return None
    if rect.right - rect.left < 200 or rect.bottom - rect.top < 200:
        return None
    return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))


def _click_green_play_in_window(process_prefix: str, title_keyword: str = "") -> tuple[bool, tuple[int, int] | None]:
    """Hedef pencerenin ana içerik alanından (alt 155px ve sol sidebar HARİÇ) yeşil Play butonunu bulup tıklar."""
    if platform.system() != "Windows":
        return False, None
    rect = _get_window_rect_for_target(process_prefix, title_keyword)
    if not rect:
        return False, None
    left, top, right, bottom = rect
    width = right - left

    crop_left = left + min(220, int(width * 0.16))
    crop_top = top + 110
    crop_right = right - 20
    crop_bottom = bottom - 155
    if crop_right - crop_left < 120 or crop_bottom - crop_top < 120:
        return False, None

    try:
        import mss
        from PIL import Image

        with mss.mss() as sct:
            mon = {
                "left": crop_left,
                "top": crop_top,
                "width": crop_right - crop_left,
                "height": crop_bottom - crop_top,
            }
            shot = sct.grab(mon)
            img = Image.frombytes("RGB", shot.size, shot.rgb)
    except Exception:
        return False, None

    local_pt = find_green_play_button_in_image(img)
    if not local_pt:
        return False, None
    sx = crop_left + local_pt[0]
    sy = crop_top + local_pt[1]
    _click_screen_point(sx, sy)
    return True, (sx, sy)


def _clean_title(title: str) -> str:
    """Arama sonucundan gelen başlığı sadeleştirir: 'Dans Et - song and lyrics by Hayko Cepkin' -> 'Dans Et'."""
    t = (title or "").strip()
    t = re.split(r"\s+[-–|]\s+(?:song and lyrics by|song by|şarkı sözleri|spotify)\b", t, maxsplit=1, flags=re.IGNORECASE)[0]
    return t.strip()


def _click_play_button_uia_strict(
    process_prefix: str,
    title_keyword: str = "Spotify",
    exclude_bottom_bar: bool = True,
    expected_title: str = "",
    expected_artist: str = "",
) -> bool:
    """Yalnızca hedef uygulamanın (Spotify veya Chrome) ana içerik alanındaki Çal/Play butonuna UIA ile tıklar."""
    if platform.system() != "Windows":
        return False

    ps_script = r"""
$kw = $env:MIRA_WIN_KW
$exclBottom = ($env:MIRA_EXCL_BOTTOM -eq "1")
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class MiraMouse2 {
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint dwFlags, uint dx, uint dy, uint dwData, UIntPtr dwExtraInfo);
    [StructLayout(LayoutKind.Sequential)] public struct PT { public int X; public int Y; }
    [DllImport("user32.dll")] public static extern bool GetCursorPos(out PT p);
    public static void Click(int x, int y) {
        PT before; bool had = GetCursorPos(out before);
        SetCursorPos(x, y);
        System.Threading.Thread.Sleep(40);
        mouse_event(0x0002, 0, 0, 0, UIntPtr.Zero);
        System.Threading.Thread.Sleep(35);
        mouse_event(0x0004, 0, 0, 0, UIntPtr.Zero);
        System.Threading.Thread.Sleep(40);
        if (had) { SetCursorPos(before.X, before.Y); }
    }
}
"@

$root = [System.Windows.Automation.AutomationElement]::RootElement
$targetWin = $null
# Önce işlem adına göre bul: Spotify çalarken pencere başlığı "Sanatçı - Şarkı" olur, "Spotify" geçmez
$procName = $env:MIRA_WIN_PROC
if ($procName) {
    foreach ($p in (Get-Process -Name $procName -ErrorAction SilentlyContinue)) {
        if ($p.MainWindowHandle -ne 0) {
            $targetWin = [System.Windows.Automation.AutomationElement]::FromHandle($p.MainWindowHandle)
            if ($targetWin) { break }
        }
    }
}
$wins = if ($targetWin) { @() } else { $root.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition) }
foreach ($w in $wins) {
    $nm = $w.Current.Name
    if ($nm -and $nm.ToLower().Contains($kw.ToLower())) {
        $targetWin = $w
        break
    }
}
if (-not $targetWin) { Write-Output "NO_WIN"; exit 0 }

$winRect = $targetWin.Current.BoundingRectangle
$minLeft = $winRect.Left + 180
$minTop = $winRect.Top + 120
$maxBottom = if ($exclBottom) { $winRect.Bottom - 155 } else { $winRect.Bottom }

$btnCond = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Button
)
$expect = ([string]$env:MIRA_EXPECT).Trim().ToLower()
$artist = ([string]$env:MIRA_ARTIST).Trim().ToLower()
# 1) Arama/şarkı listesi satırları: satır adı = şarkı adı, satırdaki bağlantılarda sanatçı geçmeli.
#    Spotify en üstteki satırın butonunu "Çal: <ad>" yerine yalnız "Çal" diye adlandırır; bu yüzden
#    eski buton taraması Metro'nun orijinalini atlayıp aynı adlı başka sanatçının şarkısına basıyordu.
if ($expect -and $artist) {
    $rowCond = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::DataItem
    )
    $linkCond = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::Hyperlink
    )
    $rowHit = $null; $rowTop = [double]::MaxValue
    foreach ($row in $targetWin.FindAll([System.Windows.Automation.TreeScope]::Descendants, $rowCond)) {
        $rn = ([string]$row.Current.Name).Trim().ToLower()
        # Arama sayfasında satır adı = şarkı adı; albüm sayfasında "Çal <ad> <sanatçı> <dinlenme> ..." gelir
        if ($rn -ne $expect -and -not (" $rn ").Contains(" $expect ")) { continue }
        $rr = $row.Current.BoundingRectangle
        if ($rr.Top -lt $minTop -or $rr.Bottom -gt $maxBottom) { continue }
        $links = ($row.FindAll([System.Windows.Automation.TreeScope]::Descendants, $linkCond) | ForEach-Object { ([string]$_.Current.Name).ToLower() }) -join " | "
        if (-not $links.Contains($artist) -and -not $rn.Contains($artist)) { continue }
        if ($rr.Top -lt $rowTop) { $rowHit = $row; $rowTop = $rr.Top }
    }
    if ($rowHit) {
        $playBtn = $null
        foreach ($b in $rowHit.FindAll([System.Windows.Automation.TreeScope]::Descendants, $btnCond)) {
            $bl = ([string]$b.Current.Name).Trim().ToLower()
            if ($bl -eq "çal" -or $bl -eq "play" -or $bl.StartsWith("çal:") -or $bl.StartsWith("play:")) { $playBtn = $b; break }
            if ($bl.StartsWith("duraklat") -or $bl.StartsWith("pause")) { Write-Output "ALREADY:$($rowHit.Current.Name)"; exit 0 }
        }
        $target = if ($playBtn) { $playBtn } else { $rowHit }
        if ($env:MIRA_DRY -eq "1") { Write-Output "WOULD_ROW:$($rowHit.Current.Name) [$artist]"; exit 0 }
        try {
            $target.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
            Write-Output "INVOKED_ROW:$($rowHit.Current.Name)"
            exit 0
        } catch { }
    }
}

# Sanatçı biliniyorsa ama satır henüz yoksa (sayfa yükleniyor) rastgele bir Çal butonuna basma:
# aynı adlı başka sanatçının şarkısı çalardı. Çağıran taraf kısa bir süre sonra tekrar dener.
if ($expect -and $artist) { Write-Output "NO_ROW"; exit 0 }
$btns = $targetWin.FindAll([System.Windows.Automation.TreeScope]::Descendants, $btnCond)
# 2) Satır bulunamazsa buton adına göre seç: "Çal: <şarkı>" tam eşleşme > adı içeren > sayfanın tek büyük "Çal" butonu.
# Eskiden bölgedeki İLK Çal butonuna basılıyordu; arama sayfasında bu yanlış şarkı demekti.
$best = $null; $bestScore = 0; $bestTop = [double]::MaxValue
foreach ($b in $btns) {
    $bn = ($b.Current.Name -as [string])
    if (-not $bn) { continue }
    $low = $bn.Trim().ToLower()
    $score = 0
    if ($low -eq "çal" -or $low -eq "play" -or $low -eq "oynat") { $score = 1 }
    elseif ($expect -and ($low.StartsWith("çal:") -or $low.StartsWith("play:"))) {
        $label = $low.Substring($low.IndexOf(":") + 1).Trim()
        if ($label -eq $expect) { $score = 3 }
        elseif ($label.Contains($expect) -or $expect.Contains($label)) { $score = 2 }
    }
    if ($score -eq 0) { continue }
    $rect = $b.Current.BoundingRectangle
    if ($rect.Width -lt 24 -or $rect.Height -lt 24) { continue }
    if ($rect.Left -lt $minLeft -or $rect.Top -lt $minTop -or $rect.Bottom -gt $maxBottom) { continue }
    if ($score -gt $bestScore -or ($score -eq $bestScore -and $rect.Top -lt $bestTop)) {
        $best = $b; $bestScore = $score; $bestTop = $rect.Top
    }
}
if ($best) {
    $bn = $best.Current.Name
    if ($env:MIRA_DRY -eq "1") { Write-Output "WOULD:$bn"; exit 0 }
    try {
        $pat = $best.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
        $pat.Invoke()
        Write-Output "INVOKED:$bn"
        exit 0
    } catch {
        $rect = $best.Current.BoundingRectangle
        [MiraMouse2]::Click([int]($rect.Left + $rect.Width / 2), [int]($rect.Top + $rect.Height / 2))
        Write-Output "CLICKED:$bn"
        exit 0
    }
}
Write-Output "NO_BTN"
"""
    try:
        env = {
            **os.environ,
            "MIRA_WIN_KW": title_keyword or process_prefix,
            # Tarayıcıda (chrome/msedge) aynı işlemde onlarca pencere olabilir; işlemle arama yalnız uygulama için
            "MIRA_WIN_PROC": process_prefix if process_prefix.lower() == "spotify" else "",
            "MIRA_EXCL_BOTTOM": "1" if exclude_bottom_bar else "0",
            "MIRA_EXPECT": _clean_title(expected_title),
            "MIRA_ARTIST": (expected_artist or "").strip(),
        }
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", PS_UTF8 + ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            env=env,
        )
        out = (res.stdout or "").strip()
        return out.startswith(("INVOKED", "CLICKED", "ALREADY"))
    except Exception:
        return False
