import os, sys, subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
NO_WINDOW=getattr(subprocess,'CREATE_NO_WINDOW',0) if os.name=='nt' else 0

def python_console():
    exe=Path(sys.executable)
    alt=exe.with_name('python.exe') if os.name=='nt' else exe
    return str(alt if alt.is_file() else exe)

def python_gui():
    exe=Path(sys.executable)
    alt=exe.with_name('pythonw.exe') if os.name=='nt' else exe
    return str(alt if alt.is_file() else exe)

def brand_window(root):
    if os.name=='nt':
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('RailOps.Intelligence.Desktop')
            root.iconbitmap(default=str(ROOT/'RailOps.ico'))
        except Exception: pass
