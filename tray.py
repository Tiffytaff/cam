"""Icon next to the clock for cam_bridge (Windows only).

The console is hidden at start. A click on the icon shows or hides it.
Needs a classic console window, so start.bat uses conhost.exe.
"""
import ctypes
import os
import subprocess
import threading
from ctypes import wintypes

import pystray
from PIL import Image, ImageDraw

SW_HIDE, SW_RESTORE = 0, 9
SC_CLOSE = 0xF060                 # the X button of a window
STD_INPUT_HANDLE = -10
ENABLE_QUICK_EDIT, ENABLE_EXTENDED_FLAGS = 0x0040, 0x0080

kernel32 = ctypes.WinDLL("kernel32")
user32 = ctypes.WinDLL("user32")
# declare the types, otherwise 64 bit window handles can get cut off
kernel32.GetConsoleWindow.restype = wintypes.HWND
kernel32.GetStdHandle.restype = wintypes.HANDLE
kernel32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
kernel32.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.GetSystemMenu.argtypes = [wintypes.HWND, wintypes.BOOL]
user32.GetSystemMenu.restype = wintypes.HMENU
user32.DeleteMenu.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]

_icon = None


def show_console():
    window = kernel32.GetConsoleWindow()
    user32.ShowWindow(window, SW_RESTORE)
    user32.SetForegroundWindow(window)


def hide_console():
    user32.ShowWindow(kernel32.GetConsoleWindow(), SW_HIDE)


def toggle_console():
    if user32.IsWindowVisible(kernel32.GetConsoleWindow()):
        hide_console()
    else:
        show_console()


def protect_console():
    """Closing the window or clicking into it must not stop the bridge."""
    # no X button: the bridge is ended with "Quit" in the menu
    menu = user32.GetSystemMenu(kernel32.GetConsoleWindow(), False)
    user32.DeleteMenu(menu, SC_CLOSE, 0)
    # no "quick edit": a mouse click would pause all output and with it the bridge
    handle = kernel32.GetStdHandle(STD_INPUT_HANDLE)
    mode = wintypes.DWORD()
    if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
        kernel32.SetConsoleMode(handle, (mode.value & ~ENABLE_QUICK_EDIT) | ENABLE_EXTENDED_FLAGS)


def draw_icon():
    """A small camera."""
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((4, 16, 60, 52), radius=8, fill=(30, 144, 255))
    draw.ellipse((20, 22, 44, 46), fill="white")
    draw.ellipse((26, 28, 38, 40), fill=(30, 144, 255))
    return image


def start(log_file, folder):
    """Hide the console and show the icon. Return an event that is set by "Quit"."""
    global _icon
    quit_requested = threading.Event()
    menu = pystray.Menu(
        # default=True: this entry is also used for a click on the icon
        pystray.MenuItem("Show/hide console", lambda: toggle_console(), default=True),
        pystray.MenuItem("Open log file", lambda: subprocess.Popen(["notepad.exe", str(log_file)])),
        pystray.MenuItem("Open folder", lambda: os.startfile(folder)),
        pystray.MenuItem("Quit", lambda: quit_requested.set()),
    )
    _icon = pystray.Icon("cam_bridge", draw_icon(), "cam_bridge", menu)
    _icon.run_detached()          # the icon runs in its own thread
    protect_console()
    hide_console()
    return quit_requested


def stop():
    if _icon is not None:
        _icon.stop()
