import ctypes as C
from ctypes import wintypes as W

user32 = C.WinDLL("user32", use_last_error=True)
kernel32 = C.WinDLL("kernel32", use_last_error=True)

ULONG_PTR = C.c_size_t

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_XDOWN = 0x0080
MOUSEEVENTF_XUP = 0x0100
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


class MouseInput(C.Structure):
    _fields_ = [
        ("dx", W.LONG),
        ("dy", W.LONG),
        ("mouseData", W.DWORD),
        ("dwFlags", W.DWORD),
        ("time", W.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KeyboardInput(C.Structure):
    _fields_ = [
        ("wVk", W.WORD),
        ("wScan", W.WORD),
        ("dwFlags", W.DWORD),
        ("time", W.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HardwareInput(C.Structure):
    _fields_ = [
        ("uMsg", W.DWORD),
        ("wParamL", W.WORD),
        ("wParamH", W.WORD),
    ]


class InputUnion(C.Union):
    _fields_ = [
        ("mouse", MouseInput),
        ("keyboard", KeyboardInput),
        ("hardware", HardwareInput),
    ]


class Input(C.Structure):
    _fields_ = [
        ("type", W.DWORD),
        ("data", InputUnion),
    ]


user32.SendInput.argtypes = [
    W.UINT,
    C.POINTER(Input),
    C.c_int,
]
user32.SendInput.restype = W.UINT

user32.GetSystemMetrics.argtypes = [C.c_int]
user32.GetSystemMetrics.restype = C.c_int

user32.GetCursorPos.argtypes = [C.POINTER(W.POINT)]
user32.GetCursorPos.restype = W.BOOL


WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
HC_ACTION = 0

WM_QUIT = 0x0012
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105

WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_MOUSEWHEEL = 0x020A
WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C
WM_MOUSEHWHEEL = 0x020E

LLKHF_EXTENDED = 0x01
LLKHF_INJECTED = 0x10
LLMHF_INJECTED = 0x01

PM_NOREMOVE = 0x0000

LRESULT = C.c_ssize_t
HOOKPROC = C.WINFUNCTYPE(
    LRESULT, C.c_int, W.WPARAM, W.LPARAM
)


class KeyboardHookData(C.Structure):
    _fields_ = [
        ("vkCode", W.DWORD),
        ("scanCode", W.DWORD),
        ("flags", W.DWORD),
        ("time", W.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MouseHookData(C.Structure):
    _fields_ = [
        ("pt", W.POINT),
        ("mouseData", W.DWORD),
        ("flags", W.DWORD),
        ("time", W.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


user32.SetWindowsHookExW.argtypes = [
    C.c_int,
    HOOKPROC,
    W.HINSTANCE,
    W.DWORD,
]
user32.SetWindowsHookExW.restype = W.HANDLE

user32.UnhookWindowsHookEx.argtypes = [W.HANDLE]
user32.UnhookWindowsHookEx.restype = W.BOOL

user32.CallNextHookEx.argtypes = [
    W.HANDLE,
    C.c_int,
    W.WPARAM,
    W.LPARAM,
]
user32.CallNextHookEx.restype = LRESULT

user32.GetMessageW.argtypes = [
    C.POINTER(W.MSG),
    W.HWND,
    W.UINT,
    W.UINT,
]
user32.GetMessageW.restype = C.c_int

user32.PeekMessageW.argtypes = [
    C.POINTER(W.MSG),
    W.HWND,
    W.UINT,
    W.UINT,
    W.UINT,
]
user32.PeekMessageW.restype = W.BOOL

user32.PostThreadMessageW.argtypes = [
    W.DWORD,
    W.UINT,
    W.WPARAM,
    W.LPARAM,
]
user32.PostThreadMessageW.restype = W.BOOL

kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = W.DWORD

kernel32.GetModuleHandleW.argtypes = [W.LPCWSTR]
kernel32.GetModuleHandleW.restype = W.HMODULE

WM_HOTKEY = 0x0312

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

user32.RegisterHotKey.argtypes = [
    W.HWND,
    C.c_int,
    W.UINT,
    W.UINT,
]
user32.RegisterHotKey.restype = W.BOOL

user32.UnregisterHotKey.argtypes = [
    W.HWND,
    C.c_int,
]
user32.UnregisterHotKey.restype = W.BOOL

VK_F12 = 0x7B

user32.GetAsyncKeyState.argtypes = [C.c_int]
user32.GetAsyncKeyState.restype = C.c_short
