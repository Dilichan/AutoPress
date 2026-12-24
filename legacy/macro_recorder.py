# -*- coding: utf-8 -*-
"""Windows local keyboard/mouse macro recorder. Python 3.10+, no pip packages."""
import sys
if sys.platform != 'win32':
    raise SystemExit('This script requires Windows.')

import ctypes as C
from ctypes import wintypes as W
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog
from pathlib import Path
from datetime import datetime
import json
import math
import os

U = C.WinDLL('user32', use_last_error=True)
K = C.WinDLL('kernel32', use_last_error=True)
PTR = C.c_size_t
LRESULT = C.c_ssize_t
HOOKPROC = C.WINFUNCTYPE(LRESULT, C.c_int, W.WPARAM, W.LPARAM)
CTRL = {0x11, 0xA2, 0xA3}

class KBD(C.Structure):
    _fields_ = [('vk', W.DWORD), ('scan', W.DWORD), ('flags', W.DWORD),
                ('time', W.DWORD), ('extra', PTR)]

class MS(C.Structure):
    _fields_ = [('pt', W.POINT), ('data', W.DWORD), ('flags', W.DWORD),
                ('time', W.DWORD), ('extra', PTR)]

class MI(C.Structure):
    _fields_ = [('dx', W.LONG), ('dy', W.LONG), ('data', W.DWORD),
                ('flags', W.DWORD), ('time', W.DWORD), ('extra', PTR)]

class KI(C.Structure):
    _fields_ = [('vk', W.WORD), ('scan', W.WORD), ('flags', W.DWORD),
                ('time', W.DWORD), ('extra', PTR)]

class IU(C.Union):
    _fields_ = [('mi', MI), ('ki', KI)]

class INPUT(C.Structure):
    _fields_ = [('type', W.DWORD), ('u', IU)]

U.SetWindowsHookExW.argtypes = (C.c_int, HOOKPROC, W.HINSTANCE, W.DWORD)
U.SetWindowsHookExW.restype = W.HHOOK
U.CallNextHookEx.argtypes = (W.HHOOK, C.c_int, W.WPARAM, W.LPARAM)
U.CallNextHookEx.restype = LRESULT
U.UnhookWindowsHookEx.argtypes = (W.HHOOK,)
U.GetMessageW.argtypes = (C.POINTER(W.MSG), W.HWND, W.UINT, W.UINT)
U.GetMessageW.restype = C.c_int
U.PostThreadMessageW.argtypes = (W.DWORD, W.UINT, W.WPARAM, W.LPARAM)
U.SendInput.argtypes = (W.UINT, C.POINTER(INPUT), C.c_int)
U.SendInput.restype = W.UINT
U.GetCursorPos.argtypes = (C.POINTER(W.POINT),)
U.GetKeyNameTextW.argtypes = (W.LONG, W.LPWSTR, C.c_int)
U.GetAncestor.argtypes = (W.HWND, W.UINT)
U.GetAncestor.restype = W.HWND
K.GetModuleHandleW.argtypes = (W.LPCWSTR,)
K.GetModuleHandleW.restype = W.HMODULE
K.GetCurrentThreadId.restype = W.DWORD
try:
    U.SetProcessDpiAwarenessContext.argtypes = (C.c_void_p,)
    U.SetProcessDpiAwarenessContext(C.c_void_p(-4))
except AttributeError:
    U.SetProcessDPIAware()

Q = queue.SimpleQueue()
RECORDINGS = Path(__file__).resolve().parent / "recordings"


def cursor():
    p = W.POINT()
    U.GetCursorPos(C.byref(p))
    return p.x, p.y


def send(inp):
    if U.SendInput(1, C.byref(inp), C.sizeof(INPUT)) != 1:
        raise OSError('SendInput blocked (check application privileges).')


def mouse_input(flags, data=0, dx=0, dy=0):
    inp = INPUT(type=0)
    inp.u.mi = MI(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
    send(inp)


def move(x, y):
    # Absolute coordinates on the entire virtual desktop (all monitors).
    vx, vy = U.GetSystemMetrics(76), U.GetSystemMetrics(77)
    vw, vh = U.GetSystemMetrics(78), U.GetSystemMetrics(79)
    ax = max(0, min(65535, int((x-vx+0.5)*65536/max(1, vw))))
    ay = max(0, min(65535, int((y-vy+0.5)*65536/max(1, vh))))
    mouse_input(0x8000 | 0x4000 | 0x0001, dx=ax, dy=ay)


BUTTON_FLAGS = {'ЛКМ': (0x0002, 0x0004, 0), 'ПКМ': (0x0008, 0x0010, 0),
                'СКМ': (0x0020, 0x0040, 0), 'X1': (0x0080, 0x0100, 1),
                'X2': (0x0080, 0x0100, 2)}


def inject(e):
    kind = e[0]
    if kind == 'key':
        _, vk, scan, ext, down = e
        # Pause has a special scan sequence; use its virtual key instead.
        use_scan = bool(scan) and vk != 0x13
        flags = (0 if down else 2) | (1 if ext else 0) | (8 if use_scan else 0)
        inp = INPUT(type=1)
        inp.u.ki = KI(0 if use_scan else vk, scan if use_scan else 0, flags, 0, 0)
        send(inp)
    elif kind == 'move':
        move(e[1], e[2])
    elif kind == 'button':
        _, name, down, x, y = e
        if cursor() != (x, y):
            move(x, y)
        fdown, fup, data = BUTTON_FLAGS[name]
        mouse_input(fdown if down else fup, data)
    elif kind == 'wheel':
        _, horizontal, delta, x, y = e
        if cursor() != (x, y):
            move(x, y)
        mouse_input(0x1000 if horizontal else 0x0800, delta)


def key_name(e):
    _, vk, scan, ext, _ = e
    special = {0x11: 'Ctrl', 0xA2: 'L Ctrl', 0xA3: 'R Ctrl',
               0xA0: 'L Shift', 0xA1: 'R Shift', 0xA4: 'L Alt', 0xA5: 'R Alt',
               0x5B: 'L Win', 0x5C: 'R Win', 0x20: 'Space', 0x0D: 'Enter',
               0x1B: 'Esc', 0x09: 'Tab', 0x08: 'Backspace'}
    if vk in special:
        return special[vk]
    buf = C.create_unicode_buffer(128)
    U.GetKeyNameTextW((scan << 16) | (int(ext) << 24), buf, len(buf))
    return buf.value or (chr(vk) if 0x30 <= vk <= 0x5A else f'VK {vk:02X}')


def identity(e):
    if e[0] == 'key':
        return ('key', e[1], e[2], e[3])
    if e[0] == 'button':
        return ('button', e[1])
    return None


def is_down(e):
    return e[4] if e[0] == 'key' else e[2]


def name(e):
    return key_name(e) if e[0] == 'key' else e[1]


class Hooks(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.tid = None
        self.ctrl = set()
        self.swallowed = set()
        self.kcb = HOOKPROC(self.keyboard)
        self.mcb = HOOKPROC(self.mouse)

    def keyboard(self, code, msg, ptr):
        if code >= 0 and msg in (0x100, 0x101, 0x104, 0x105):
            a = C.cast(ptr, C.POINTER(KBD)).contents
            if not a.flags & 0x10:  # Ignore synthetic events, including our own playback.
                vk, down = int(a.vk), msg in (0x100, 0x104)
                if vk in CTRL:
                    (self.ctrl.add if down else self.ctrl.discard)(vk)
                if vk in self.swallowed:
                    if not down:
                        self.swallowed.discard(vk)
                        Q.put((time.perf_counter(), ('hotup', vk)))
                    return 1
                if down and (vk in (0x79, 0x7B) or (self.ctrl and vk in (0x58, 0x42))):
                    self.swallowed.add(vk)
                    Q.put((time.perf_counter(), ('hotdown', vk)))
                    return 1
                Q.put((time.perf_counter(), ('key', vk, int(a.scan), bool(a.flags & 1), down)))
        return U.CallNextHookEx(None, code, msg, ptr)

    def mouse(self, code, msg, ptr):
        if code >= 0:
            a = C.cast(ptr, C.POINTER(MS)).contents
            if not a.flags & 1:
                x, y = int(a.pt.x), int(a.pt.y)
                e = None
                if msg == 0x200:
                    e = ('move', x, y)
                elif msg in (0x20A, 0x20E):
                    e = ('wheel', msg == 0x20E, C.c_short(a.data >> 16).value, x, y)
                elif msg in (0x20B, 0x20C):
                    e = ('button', 'X1' if a.data >> 16 == 1 else 'X2', msg == 0x20B, x, y)
                else:
                    buttons = {0x201: ('ЛКМ', True), 0x202: ('ЛКМ', False),
                               0x204: ('ПКМ', True), 0x205: ('ПКМ', False),
                               0x207: ('СКМ', True), 0x208: ('СКМ', False)}
                    if msg in buttons:
                        e = ('button', *buttons[msg], x, y)
                if e:
                    Q.put((time.perf_counter(), e))
        return U.CallNextHookEx(None, code, msg, ptr)

    def run(self):
        self.tid = K.GetCurrentThreadId()
        module = K.GetModuleHandleW(None)
        kh = U.SetWindowsHookExW(13, self.kcb, module, 0)
        mh = U.SetWindowsHookExW(14, self.mcb, module, 0)
        if not kh or not mh:
            err = C.get_last_error()
            if kh: U.UnhookWindowsHookEx(kh)
            if mh: U.UnhookWindowsHookEx(mh)
            Q.put((time.perf_counter(), ('error', f'Не удалось установить перехват ввода ({err})')))
            return
        try:
            msg = W.MSG()
            while U.GetMessageW(C.byref(msg), None, 0, 0) > 0:
                pass
        finally:
            U.UnhookWindowsHookEx(kh)
            U.UnhookWindowsHookEx(mh)

    def stop(self):
        if self.tid:
            U.PostThreadMessageW(self.tid, 0x12, 0, 0)


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title('Macro Recorder')
        self.root.overrideredirect(True)
        self.root.attributes('-topmost', True)
        self.root.configure(bg='#171a20')
        self.root.geometry(f'340x190+{max(0, self.root.winfo_screenwidth()-360)}+20')
        self.status = tk.Label(self.root, font=('Segoe UI', 12, 'bold'), bg='#171a20', anchor='w')
        self.details = tk.Label(self.root, font=('Segoe UI', 10), bg='#171a20', fg='#d8dee9', anchor='w')
        self.last_label = tk.Label(self.root, font=('Segoe UI', 11), bg='#171a20', fg='white', anchor='w')
        self.held_label = tk.Label(self.root, font=('Segoe UI', 9), bg='#171a20', fg='#aab4c4', anchor='w')
        self.coords = tk.Label(self.root, font=('Segoe UI', 9), bg='#171a20', fg='#aab4c4', anchor='w')
        for w in (self.status, self.details, self.last_label, self.held_label, self.coords):
            w.pack(fill='x', padx=12, pady=(2, 0))
        tk.Label(self.root, text='Ctrl+X запись  |  Ctrl+B цикл  |  F10 выбор  |  F12 выход',
                 font=('Segoe UI', 9), bg='#171a20', fg='#aab4c4', anchor='w').pack(fill='x', padx=12, pady=5)
        self.root.update_idletasks()
        # Click-through, non-activating overlay: does not consume macro clicks.
        hwnd = U.GetAncestor(self.root.winfo_id(), 2) or self.root.winfo_id()
        get_style = getattr(U, 'GetWindowLongPtrW', U.GetWindowLongW)
        set_style = getattr(U, 'SetWindowLongPtrW', U.SetWindowLongW)
        get_style.argtypes = (W.HWND, C.c_int)
        get_style.restype = C.c_ssize_t
        set_style.argtypes = (W.HWND, C.c_int, C.c_ssize_t)
        set_style.restype = C.c_ssize_t
        style = get_style(hwnd, -20)
        set_style(hwnd, -20, style | 0x80000 | 0x20 | 0x08000000 | 0x80)
        U.SetLayeredWindowAttributes.argtypes = (W.HWND, W.DWORD, W.BYTE, W.DWORD)
        U.SetLayeredWindowAttributes(hwnd, 0, 245, 2)
        self.mode = 'idle'
        self.selected = None
        self.events = []
        self.previous = None
        self.duration = 0.0
        self.started = 0.0
        self.index = 0
        self.loops = 0
        self.last = 'Нет действий'
        self.held = {}
        self.physical_ctrl = set()
        self.hot_held = set()
        self.pos = cursor()
        self.closed = False
        self.error = None
        self.last_render = 0.0
        self.file_label = tk.Label(self.root, bg="#171a20", fg="#aab4c4", anchor="w", font=("Segoe UI", 9))
        self.file_label.pack(fill="x", padx=12)
        try:
            RECORDINGS.mkdir(exist_ok=True)
            files = sorted(RECORDINGS.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            if files: self.load_recording(files[0])
        except (OSError, ValueError, TypeError, KeyError) as err:
            self.error = str(err)
        self.hooks = Hooks()
        self.hooks.start()
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.root.after(1, self.tick)

    def show_event(self, e):
        kind = e[0]
        if kind == 'move':
            self.pos = (e[1], e[2])
        elif kind == 'wheel':
            _, horizontal, delta, x, y = e
            self.pos = (x, y)
            direction = ('вправо' if delta > 0 else 'влево') if horizontal else ('вверх' if delta > 0 else 'вниз')
            self.last = f'Колесо {direction} ({abs(delta)/120:g})'
        else:
            if kind == 'button': self.pos = (e[3], e[4])
            self.last = f'{name(e)}: {"нажата" if is_down(e) else "отпущена"}'

    def update_held(self, e):
        ident = identity(e)
        if ident:
            if is_down(e): self.held[ident] = e
            else: self.held.pop(ident, None)

    def start_record(self, t):
        self.previous = (self.events, self.duration)
        self.events = [(0.0, ('move', *cursor()))]
        self.duration = 0.0
        self.started = t
        self.held.clear()
        self.mode = 'record'
        self.error = None
        self.last = 'Запись началась'

    def stop_record(self, t):
        # Remove trailing Ctrl down used to stop the recorder, not intentional shortcuts.
        remove = set()
        for i in range(len(self.events)-1, -1, -1):
            _, e = self.events[i]
            if e[0] == 'move': continue
            if e[0] == 'key' and e[1] in CTRL and e[4]:
                if identity(e) in self.held: remove.add(i)
                continue
            break
        if remove:
            self.events = [item for i, item in enumerate(self.events) if i not in remove]
        self.duration = max(0.08, t-self.started, self.events[-1][0])
        self.held.clear()
        self.mode = 'idle'
        if len(self.events) <= 1:
            self.events, self.duration = self.previous or ([], 0.0)
            self.last = 'Пустая запись. Предыдущая сохранена в памяти.'
        else:
            self.last = 'Запись завершена'
            try:
                self.save_recording()
            except OSError as err:
                self.error = f'Ошибка сохранения: {err}'
        self.previous = None

    def save_recording(self):
        RECORDINGS.mkdir(exist_ok=True)
        stem = datetime.now().strftime('%Y-%m-%d_%H-%M-%S') + f'_{self.duration:.2f}s'
        path = RECORDINGS / (stem + '.json')
        n = 2
        while path.exists():
            path = RECORDINGS / f'{stem}_{n}.json'
            n += 1
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps({'version': 1, 'duration': self.duration, 'events': self.events}, ensure_ascii=False), encoding='utf-8')
        os.replace(temp, path)
        self.selected = path
        self.last = 'Запись сохранена'

    def load_recording(self, path):
        data = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(data, dict) or data.get('version') != 1:
            raise ValueError('Неизвестный формат записи')
        duration = float(data['duration'])
        if not math.isfinite(duration) or duration < 0.08:
            raise ValueError('Некорректная длительность')
        events = []
        previous = 0.0
        for t, e in data['events']:
            t = float(t)
            if not math.isfinite(t) or not previous <= t <= duration:
                raise ValueError('Некорректное время события')
            if not isinstance(e, list) or not e:
                raise ValueError('Некорректное событие')
            kind = e[0]
            integer = lambda x: type(x) is int
            boolean = lambda x: type(x) is bool
            valid = (kind == 'move' and len(e) == 3 and all(map(integer, e[1:]))) or (kind == 'key' and len(e) == 5 and all(integer(x) and 0 <= x <= 65535 for x in e[1:3]) and all(map(boolean, e[3:]))) or (kind == 'button' and len(e) == 5 and e[1] in BUTTON_FLAGS and boolean(e[2]) and all(map(integer, e[3:]))) or (kind == 'wheel' and len(e) == 5 and boolean(e[1]) and all(map(integer, e[2:])))
            if not valid: raise ValueError('Некорректное событие')
            events.append((t, tuple(e)))
            previous = t
        if not events: raise ValueError('Пустая запись')
        self.events, self.duration, self.selected = events, duration, path
        self.last = 'Запись загружена'
        self.error = None

    def choose_recording(self):
        if self.mode != 'idle':
            self.last = 'Сначала остановите запись или цикл'
            return
        try:
            RECORDINGS.mkdir(exist_ok=True)
            path = filedialog.askopenfilename(parent=self.root, initialdir=RECORDINGS, title='Выберите макрос', filetypes=[('Макросы JSON', '*.json')])
            if path: self.load_recording(Path(path))
        except (OSError, ValueError, TypeError, KeyError, OverflowError) as err:
            self.error = f'Ошибка загрузки: {err}'

    def start_play(self):
        if not self.events:
            self.mode = 'idle'
            self.last = 'Сначала запишите действия'
            return
        self.mode = 'play'
        self.started = time.perf_counter()
        self.index = 0
        self.loops = 0
        self.held.clear()
        self.error = None
        self.last = 'Воспроизведение началось'

    def release_playback(self):
        for e in reversed(list(self.held.values())):
            try:
                if e[0] == 'key': inject((*e[:4], False))
                else: inject(('button', e[1], False, *cursor()))
            except OSError:
                self.error = 'Не удалось отпустить часть клавиш'
        self.held.clear()

    def stop_play(self):
        if self.mode == 'play': self.release_playback()
        self.mode = 'idle'
        self.last = 'Воспроизведение остановлено'

    def on_event(self, t, e):
        kind = e[0]
        if kind == 'error':
            self.error = e[1]
            self.mode = 'idle'
            return
        if kind == 'hotdown':
            vk = e[1]
            self.hot_held.add(vk)
            if vk == 0x7B:
                self.close()
                return
            if vk == 0x79:
                self.choose_recording()
                return
            if vk == 0x58:
                if self.mode == 'record': self.stop_record(t)
                elif self.mode == 'arm_record': self.mode = 'idle'
                else:
                    if self.mode in ('play', 'arm_play'): self.stop_play()
                    self.mode = 'arm_record'
                    self.last = 'Отпустите Ctrl+X'
            elif vk == 0x42:
                if self.mode in ('play', 'arm_play'): self.stop_play()
                elif self.mode in ('record', 'arm_record'):
                    self.last = 'Сначала остановите запись Ctrl+X'
                elif self.events:
                    self.mode = 'arm_play'
                    self.last = 'Отпустите Ctrl+B'
                else: self.last = 'Нет записанного макроса'
        elif kind == 'hotup':
            self.hot_held.discard(e[1])
        else:
            if kind == 'key' and e[1] in CTRL:
                (self.physical_ctrl.add if e[4] else self.physical_ctrl.discard)(e[1])
            if self.mode == 'record':
                ident = identity(e)
                # Ignore releases for keys/buttons already held when recording began.
                if not ident or is_down(e) or ident in self.held:
                    self.events.append((max(0.0, t-self.started), e))
                    self.update_held(e)
                    self.show_event(e)
        if not self.physical_ctrl and not self.hot_held:
            if self.mode == 'arm_record': self.start_record(t)
            elif self.mode == 'arm_play': self.start_play()

    def advance(self):
        if self.mode != 'play': return
        elapsed = time.perf_counter()-self.started
        try:
            # Limit a batch so emergency hotkeys remain responsive even after a stall.
            end = min(len(self.events), self.index+500)
            while self.index < end and self.events[self.index][0] <= elapsed:
                e = self.events[self.index][1]
                inject(e)
                self.update_held(e)
                self.show_event(e)
                self.index += 1
            if self.index == len(self.events) and elapsed >= self.duration:
                self.release_playback()
                self.loops += 1
                self.index = 0
                self.started = time.perf_counter()
        except OSError as err:
            self.stop_play()
            self.error = str(err)

    def render(self):
        states = {'idle': ('ГОТОВ', '#aab4c4'), 'record': ('● ЗАПИСЬ', '#ff6b6b'),
                  'play': ('▶ ВОСПРОИЗВЕДЕНИЕ', '#62d6a4'),
                  'arm_record': ('ПОДГОТОВКА К ЗАПИСИ', '#f0c674'),
                  'arm_play': ('ПОДГОТОВКА К ЦИКЛУ', '#f0c674')}
        title, color = states[self.mode]
        self.status.config(text=title, fg=color)
        seconds = time.perf_counter()-self.started if self.mode == 'record' else self.duration
        self.details.config(text=f'Событий: {max(0,len(self.events)-1)}  |  {seconds:.2f} с  |  Циклов: {self.loops if self.mode == "play" else 0}')
        self.last_label.config(text=(self.error or self.last)[:49], fg='#ff6b6b' if self.error else 'white')
        self.held_label.config(text=('Удерживаются: ' + (' + '.join(name(e) for e in self.held.values()) or 'нет'))[:57])
        if self.mode == 'idle': self.pos = cursor()
        self.file_label.config(text=(self.selected.name if self.selected else "Файл не выбран")[:48])
        self.coords.config(text=f'Мышь: X {self.pos[0]}   Y {self.pos[1]}')

    def tick(self):
        if self.closed: return
        for _ in range(4000):
            try: t, e = Q.get_nowait()
            except queue.Empty: break
            self.on_event(t, e)
            if self.closed: return
        self.advance()
        now = time.perf_counter()
        if now-self.last_render >= 0.033:
            self.render()
            self.last_render = now
        self.root.after(1 if self.mode == 'play' else 8, self.tick)

    def close(self):
        if self.closed: return
        self.closed = True
        if self.mode == 'play': self.release_playback()
        self.hooks.stop()
        self.root.destroy()

    def run(self):
        try: self.root.mainloop()
        finally:
            if not self.closed:
                if self.mode == 'play': self.release_playback()
                self.hooks.stop()


if __name__ == '__main__':
    App().run()
