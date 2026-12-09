"""Windows per-user DPAPI protection for the locally paired collector key.

The encrypted blob is stored under %LOCALAPPDATA% and can only be decrypted
by the same Windows user profile. It is deliberately not kept in project files.
"""
from __future__ import annotations
import base64
import os


def _dpapi(data: bytes, decrypt: bool) -> bytes:
    if os.name != 'nt':
        raise RuntimeError('Secure pairing-key storage requires Windows DPAPI')
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_byte))]

    crypt32 = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    protect = crypt32.CryptUnprotectData if decrypt else crypt32.CryptProtectData
    protect.argtypes = [ctypes.POINTER(DATA_BLOB), ctypes.POINTER(wintypes.LPWSTR),
                        ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
                        wintypes.DWORD, ctypes.POINTER(DATA_BLOB)] if decrypt else [
                        ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR,
                        ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
                        wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
    protect.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    raw = ctypes.create_string_buffer(data)
    src = DATA_BLOB(len(data), ctypes.cast(raw, ctypes.POINTER(ctypes.c_byte)))
    out = DATA_BLOB()
    if decrypt:
        ok = protect(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out))
    else:
        ok = protect(ctypes.byref(src), 'RailOps Intelligence bridge token', None, None, None, 0, ctypes.byref(out))
    if not ok:
        err = ctypes.get_last_error()
        raise OSError(err, 'Windows could not securely ' + ('read' if decrypt else 'save') + ' the pairing key')
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))


def encrypt_token(token: str) -> str:
    return base64.b64encode(_dpapi(token.encode('utf-8'), False)).decode('ascii')


def decrypt_token(blob: str) -> str:
    return _dpapi(base64.b64decode(blob, validate=True), True).decode('utf-8')
