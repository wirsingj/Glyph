"""Bounded local receiver readiness helpers, never capability qualification."""

import hashlib
import os


def read_status_bytes(path, limit=8192):
    """Read one bounded old/new snapshot without blocking Windows replacement.

    JSON parsing, allowed paths, session binding and freshness stay with callers.
    On Windows the handle permits delete sharing, so an atomic replacement can
    proceed while this handle finishes reading the unchanged earlier file.
    """
    if type(limit) is not int or not 0 < limit <= 8192:
        raise ValueError("Readiness status exceeds its supported read bound.")
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        import msvcrt
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                      wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL
        # GENERIC_READ; FILE_SHARE_READ | WRITE | DELETE; OPEN_EXISTING.
        handle = kernel.CreateFileW(os.fspath(path), 0x80000000, 0x7, None, 3, 0x80, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            kernel.CloseHandle(handle)
            raise
        try:
            stream = os.fdopen(descriptor, "rb")
        except BaseException:
            os.close(descriptor)
            raise
    else:
        stream = open(path, "rb")
    with stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Readiness status exceeds its supported read bound.")
    return raw


READINESS_CODES = frozenset({
    "checking_sign_in", "ready", "software_missing", "sign_in_required",
    "check_timed_out", "software_incompatible", "startup_failed", "offline",
    "delivery_unconfirmed",
})
VIDEO_CODES = frozenset({"not_checked", "checking", "ready", "unavailable"})


def session_fingerprint(token):
    """Bind local status to one reader session without copying its credential."""
    if type(token) is not str or not token or len(token.encode("utf-8")) > 8192:
        raise ValueError("Invalid reader session identity.")
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def project_readiness(value):
    """Return only recognized fixed codes; callers separately check the session."""
    if (type(value) is not dict or set(value) != {"code", "video"}
            or type(value["code"]) is not str or value["code"] not in READINESS_CODES
            or type(value["video"]) is not str or value["video"] not in VIDEO_CODES):
        return None
    return {"code": value["code"], "video": value["video"]}
