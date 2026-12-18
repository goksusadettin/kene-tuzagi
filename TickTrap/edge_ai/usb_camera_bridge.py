"""
TickTrap Edge AI - Doğrudan USB Seri Port (COM7 @ 921600) ESP32-S3 Kamera Köprüsü

Harici kütüphane (pyserial) gerektirmeden doğrudan Windows Win32 API (kernel32)
üzerinden COM7 portuna bağlanır; internet bağlantısını hiç koparmadan ESP32-S3
üzerindeki OV5640 kameradan hem canlı önizleme (QVGA) hem de yüksek çözünürlüklü
test fotoğrafı (VGA 640x480) çeker.
"""

import ctypes
import re
import threading
import time
from ctypes import wintypes

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
PURGE_RXCLEAR = 0x0008
PURGE_TXCLEAR = 0x0004


class DCB(ctypes.Structure):
    _fields_ = [
        ("DCBlength", wintypes.DWORD),
        ("BaudRate", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("wReserved", wintypes.WORD),
        ("XonLim", wintypes.WORD),
        ("XoffLim", wintypes.WORD),
        ("ByteSize", wintypes.BYTE),
        ("Parity", wintypes.BYTE),
        ("StopBits", wintypes.BYTE),
        ("XonChar", ctypes.c_char),
        ("XoffChar", ctypes.c_char),
        ("ErrorChar", ctypes.c_char),
        ("EofChar", ctypes.c_char),
        ("EvtChar", ctypes.c_char),
        ("wReserved1", wintypes.WORD),
    ]


class COMMTIMEOUTS(ctypes.Structure):
    _fields_ = [
        ("ReadIntervalTimeout", wintypes.DWORD),
        ("ReadTotalTimeoutMultiplier", wintypes.DWORD),
        ("ReadTotalTimeoutConstant", wintypes.DWORD),
        ("WriteTotalTimeoutMultiplier", wintypes.DWORD),
        ("WriteTotalTimeoutConstant", wintypes.DWORD),
    ]


class Esp32UsbCamera:
    HEADER_RE = re.compile(rb"<<JPG:(\d+)>>\r?\n")

    def __init__(self, port: str = "COM7", baud: int = 921600):
        self.port = port
        self.baud = baud
        self._handle = None
        self._lock = threading.Lock()
        self._k32 = ctypes.windll.kernel32 if hasattr(ctypes, "windll") else None

    def _ensure_open(self):
        if self._handle is not None:
            return
        if self._k32 is None:
            raise RuntimeError("Win32 seri port API mevcut degil")

        dev_path = f"\\\\.\\{self.port}"
        h = self._k32.CreateFileW(
            dev_path,
            GENERIC_READ | GENERIC_WRITE,
            0,
            None,
            OPEN_EXISTING,
            0,
            None,
        )
        if h == INVALID_HANDLE_VALUE or h == -1:
            err = self._k32.GetLastError()
            raise RuntimeError(f"{self.port} acilamadi (Win32 hata kodu: {err})")

        self._k32.SetupComm(h, 65536, 4096)

        dcb = DCB()
        dcb.DCBlength = ctypes.sizeof(DCB)
        if not self._k32.GetCommState(h, ctypes.byref(dcb)):
            self._k32.CloseHandle(h)
            raise RuntimeError(f"{self.port} GetCommState basarisiz")

        dcb.BaudRate = self.baud
        dcb.ByteSize = 8
        dcb.Parity = 0
        dcb.StopBits = 0
        # fBinary=1 (bit 0); DTR ve RTS kapalı tutularak kartın reset atması önlenir
        dcb.flags = 0x00000001
        if not self._k32.SetCommState(h, ctypes.byref(dcb)):
            self._k32.CloseHandle(h)
            raise RuntimeError(f"{self.port} SetCommState basarisiz")

        timeouts = COMMTIMEOUTS(
            ReadIntervalTimeout=10,
            ReadTotalTimeoutMultiplier=0,
            ReadTotalTimeoutConstant=120,
            WriteTotalTimeoutMultiplier=0,
            WriteTotalTimeoutConstant=500,
        )
        self._k32.SetCommTimeouts(h, ctypes.byref(timeouts))
        self._k32.PurgeComm(h, PURGE_RXCLEAR | PURGE_TXCLEAR)
        self._handle = h

    def close(self):
        with self._lock:
            if self._handle is not None and self._k32 is not None:
                try:
                    self._k32.CloseHandle(self._handle)
                except Exception:
                    pass
                self._handle = None

    def _write_bytes(self, data: bytes):
        written = wintypes.DWORD(0)
        ok = self._k32.WriteFile(self._handle, data, len(data), ctypes.byref(written), None)
        if not ok or written.value != len(data):
            raise RuntimeError("Seri porta yazma basarisiz")

    def _read_chunk(self, max_bytes: int = 16384) -> bytes:
        buf = ctypes.create_string_buffer(max_bytes)
        read_n = wintypes.DWORD(0)
        ok = self._k32.ReadFile(self._handle, buf, max_bytes, ctypes.byref(read_n), None)
        if not ok:
            raise RuntimeError("Seri porttan okuma basarisiz")
        return buf.raw[: read_n.value]

    def set_param(self, name: str, value: int, timeout_s: float = 1.2) -> bool:
        cmd = f"SET:{name}={int(value)}\n".encode("ascii")
        with self._lock:
            try:
                self._ensure_open()
                self._k32.PurgeComm(self._handle, PURGE_RXCLEAR | PURGE_TXCLEAR)
                self._write_bytes(cmd)
                deadline = time.monotonic() + timeout_s
                acc = bytearray()
                while time.monotonic() < deadline:
                    chunk = self._read_chunk(1024)
                    if chunk:
                        acc.extend(chunk)
                        if b"<<SET_OK:" in acc:
                            return True
                    else:
                        time.sleep(0.01)
                return False
            except Exception:
                self._safe_reset_handle()
                return False

    def _safe_reset_handle(self):
        if self._handle is not None and self._k32 is not None:
            try:
                self._k32.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None

    def grab_jpeg(self, mode: str = "CAPTURE", timeout_s: float = 3.5) -> bytes:
        mode_u = mode.upper()
        if mode_u == "PREVIEW":
            cmd = b"PREVIEW\n"
        elif mode_u == "CAPTURE_HD":
            cmd = b"CAPTURE_HD\n"
        else:
            cmd = b"CAPTURE\n"
        with self._lock:
            try:
                self._ensure_open()
                self._k32.PurgeComm(self._handle, PURGE_RXCLEAR | PURGE_TXCLEAR)
                self._write_bytes(cmd)

                acc = bytearray()
                deadline = time.monotonic() + timeout_s
                expected_len = None
                payload_start = 0

                while time.monotonic() < deadline:
                    chunk = self._read_chunk(16384)
                    if chunk:
                        acc.extend(chunk)
                        if b"<<ERR:" in acc:
                            raise RuntimeError(f"ESP32 kamera hatasi: {bytes(acc).decode('latin1', 'ignore').strip()}")
                        if expected_len is None:
                            m = self.HEADER_RE.search(acc)
                            if m:
                                expected_len = int(m.group(1))
                                payload_start = m.end()
                        if expected_len is not None and len(acc) >= payload_start + expected_len:
                            jpg = bytes(acc[payload_start : payload_start + expected_len])
                            if len(jpg) > 512 and jpg[:2] == b"\xff\xd8":
                                return jpg
                            raise RuntimeError("Alinan veri gecerli bir JPEG degil")
                    else:
                        time.sleep(0.005)
                raise TimeoutError(f"{self.port} uzerinden kamera karesi zaman asimina ugradi")
            except Exception:
                self._safe_reset_handle()
                raise
