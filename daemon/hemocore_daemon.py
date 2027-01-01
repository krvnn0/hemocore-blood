#!/usr/bin/env python3
"""HEMOCORE daemon: privileged fan + keyboard RGB controller for HP OMEN laptops.

Listens on /run/hemocore.sock (JSON lines). Must run as root.
"""
import colorsys
import glob
import json
import math
import os
import signal
import socket
import socketserver
import subprocess
import sys
import threading
import time

SOCK = os.environ.get("HEMOCORE_SOCK", "/run/hemocore.sock")
STATE_FILE = os.environ.get("HEMOCORE_STATE", "/var/lib/hemocore/state.json")
RGB_DIR = "/sys/devices/platform/hp_omen_rgb"
PROFILE = "/sys/firmware/acpi/platform_profile"
PROFILE_CHOICES = "/sys/firmware/acpi/platform_profile_choices"
REFRESH_S = 15.0  # OMEN EC reverts manual fan after ~120s; refresh well before

DEFAULT_CURVE = [[40, 0], [50, 25], [60, 40], [70, 60], [80, 85], [90, 100]]

DEFAULT_STATE = {
    "profile": None,
    "fan_mode": "auto",          # auto | manual | max | curve
    "fan_pct": [50, 50],
    "curve": DEFAULT_CURVE,
    "rgb": {
        "state": True,
        "effect": "static",      # static pulse wave thermal rainbow strobe
        "zones": ["c80815", "c80815", "c80815", "c80815"],
        "brightness": 100,
        "speed": 5,
    },
}

lock = threading.RLock()
state = json.loads(json.dumps(DEFAULT_STATE))
stop_evt = threading.Event()
wake_fan = threading.Event()
wake_rgb = threading.Event()
temps = {"cpu": 0.0, "gpu": 0.0}


# ---------- helpers ----------
def rd(path, default=None):
    try:
        with open(path) as f:
            return f.read().strip()
    except Exception:
        return default


def wr(path, val):
    try:
        with open(path, "w") as f:
            f.write(str(val))
        return True
    except Exception:
        return False


def find_hp_hwmon():
    for d in glob.glob("/sys/class/hwmon/hwmon*"):
        if rd(d + "/name") == "hp":
            return d
    return None


def find_cpu_hwmon():
    for d in glob.glob("/sys/class/hwmon/hwmon*"):
        if rd(d + "/name") in ("k10temp", "coretemp"):
            return d
    return None


def find_nvidia_pci():
    for d in glob.glob("/sys/bus/pci/devices/*"):
        if rd(d + "/vendor") == "0x10de" and (rd(d + "/class", "") or "").startswith("0x03"):
            return d
    return None


NV_PCI = find_nvidia_pci()


def read_cpu_temp():
    d = find_cpu_hwmon()
    if d:
        v = rd(d + "/temp1_input")
        if v:
            return int(v) / 1000.0
    return 0.0


_gpu_cache = [0.0, 0.0]


def read_gpu_temp():
    """Read NVIDIA temp only when dGPU is awake (never wake it up)."""
    now = time.time()
    if now - _gpu_cache[1] < 3.0:
        return _gpu_cache[0]
    _gpu_cache[1] = now
    t = None
    if NV_PCI and rd(NV_PCI + "/power/runtime_status") == "active":
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=2).stdout.strip()
            t = float(out.splitlines()[0])
        except Exception:
            t = None
    if t is None:
        for d in glob.glob("/sys/class/hwmon/hwmon*"):
            if rd(d + "/name") == "amdgpu":
                v = rd(d + "/temp1_input")
                if v:
                    t = int(v) / 1000.0
    _gpu_cache[0] = t if t is not None else 0.0
    return _gpu_cache[0]


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def interp_curve(curve, t):
    pts = sorted(([float(a), float(b)] for a, b in curve), key=lambda p: p[0])
    if not pts:
        return 0
    if t <= pts[0][0]:
        return pts[0][1]
    if t >= pts[-1][0]:
        return pts[-1][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= t <= x1:
            return y0 + (y1 - y0) * ((t - x0) / (x1 - x0) if x1 != x0 else 0)
    return pts[-1][1]


def hex_to_rgb(h):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def rgb_to_hex(c):
    return "%02x%02x%02x" % tuple(int(clamp(round(x), 0, 255)) for x in c)


def valid_hex(h):
    try:
        return len(h.lstrip("#")) == 6 and int(h.lstrip("#"), 16) >= 0
    except Exception:
        return False


# ---------- persistence ----------
def save_state():
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(state, f)
        os.replace(tmp, STATE_FILE)
    except Exception as e:
        print("save_state failed:", e, file=sys.stderr)


def load_state():
    try:
        with open(STATE_FILE) as f:
            s = json.load(f)
        for k, v in s.items():
            if k == "rgb" and isinstance(v, dict):
                state["rgb"].update(v)
            else:
                state[k] = v
    except Exception:
        pass


# ---------- fan control ----------
class Fan:
    def __init__(self):
        self.last_write = 0.0
        self.last_pct = None
        self.last_mode = None
        self.eff_temp = 0.0

    def hw(self):
        return find_hp_hwmon()

    def set_enable(self, hw, v):
        wr(hw + "/pwm1_enable", v)

    def write_pwm(self, hw, p1, p2):
        a = int(clamp(p1, 0, 100) * 255 / 100)
        b = int(clamp(p2, 0, 100) * 255 / 100)
        wr(hw + "/pwm1", a)
        if os.path.exists(hw + "/pwm2"):
            wr(hw + "/pwm2", b)

    def tick(self):
        hw = self.hw()
        if not hw:
            return
        with lock:
            mode = state["fan_mode"]
            pct = list(state["fan_pct"])
            curve = state["curve"]
        now = time.time()
        changed_mode = mode != self.last_mode
        if mode == "auto":
            if changed_mode:
                self.set_enable(hw, 2)
        elif mode == "max":
            if changed_mode or now - self.last_write > REFRESH_S:
                self.set_enable(hw, 0)
                self.last_write = now
        elif mode == "manual":
            if changed_mode or pct != self.last_pct or now - self.last_write > REFRESH_S:
                self.set_enable(hw, 1)
                self.write_pwm(hw, pct[0], pct[1])
                self.last_write = now
        elif mode == "curve":
            t = max(temps["cpu"], temps["gpu"])
            if t > self.eff_temp or t < self.eff_temp - 2.0:
                self.eff_temp = t
            target = interp_curve(curve, self.eff_temp)
            tp = [target, target]
            if changed_mode or tp != self.last_pct or now - self.last_write > REFRESH_S:
                self.set_enable(hw, 1)
                self.write_pwm(hw, target, target)
                self.last_write = now
                pct = tp
        self.last_pct = pct if mode != "curve" else [target, target]
        self.last_mode = mode

    def restore_auto(self):
        hw = self.hw()
        if hw:
            self.set_enable(hw, 2)


fan = Fan()


def fan_thread():
    while not stop_evt.is_set():
        try:
            temps["cpu"] = read_cpu_temp()
            temps["gpu"] = read_gpu_temp()
            fan.tick()
        except Exception as e:
            print("fan error:", e, file=sys.stderr)
        wake_fan.wait(1.5)
        wake_fan.clear()


# ---------- RGB ----------
def rgb_available():
    return os.path.isdir(RGB_DIR) and rd(RGB_DIR + "/supported") == "1"


def write_zones(cols):
    return wr(RGB_DIR + "/zones_all", " ".join(rgb_to_hex(c) for c in cols))


def scale(c, k):
    return [x * k for x in c]


def heartbeat(ph):
    """Lub-dub envelope, ph in [0,1)."""
    def bump(x, c, w):
        return math.exp(-((x - c) ** 2) / (2 * w * w))
    return clamp(bump(ph, 0.10, 0.035) + 0.7 * bump(ph, 0.27, 0.04), 0, 1)


def thermal_color(t):
    # cool: deep maroon -> scarlet -> orange-white hot
    k = clamp((t - 35) / 55.0, 0, 1)
    if k < 0.6:
        a = k / 0.6
        return [60 + 160 * a, 0 + 8 * a, 5 + 5 * a]
    a = (k - 0.6) / 0.4
    return [220 + 35 * a, 8 + 140 * a, 10 + 90 * a]


def frame(effect, base, tnow, speed):
    sp = 0.3 + speed * 0.25
    ph = (tnow * sp * 0.4) % 1.0
    if effect == "pulse":
        e = 0.06 + 0.94 * heartbeat(ph)
        return [scale(c, e) for c in base]
    if effect == "wave":
        out = []
        for i, c in enumerate(base):
            e = 0.5 + 0.5 * math.sin(2 * math.pi * (ph - i * 0.16))
            out.append(scale(c, 0.08 + 0.92 * e * e))
        return out
    if effect == "thermal":
        t = max(temps["cpu"], temps["gpu"])
        c = thermal_color(t)
        e = 0.75 + 0.25 * math.sin(2 * math.pi * ph * 2)
        return [scale(c, e * (0.85 + 0.05 * i)) for i in range(4)]
    if effect == "rainbow":
        out = []
        for i in range(4):
            r, g, b = colorsys.hsv_to_rgb((ph + i * 0.08) % 1.0, 1.0, 1.0)
            out.append([r * 255, g * 255, b * 255])
        return out
    if effect == "strobe":
        on = (tnow * sp * 2.0) % 1.0 < 0.5
        return [scale(c, 1.0 if on else 0.0) for c in base]
    return base


class Rgb:
    def __init__(self):
        self.last = None
        self.last_state = None

    def tick(self):
        """Returns sleep time."""
        if not rgb_available():
            return 1.5
        with lock:
            r = json.loads(json.dumps(state["rgb"]))
        if r["state"] != self.last_state:
            wr(RGB_DIR + "/state", 1 if r["state"] else 0)
            self.last_state = r["state"]
            self.last = None
        if not r["state"]:
            return 0.5
        base = [hex_to_rgb(z) for z in r["zones"]]
        k = clamp(r["brightness"], 0, 100) / 100.0
        eff = r["effect"]
        if eff == "static":
            cols = [scale(c, k) for c in base]
            key = " ".join(rgb_to_hex(c) for c in cols)
            if self.last != key:
                write_zones(cols)
                self.last = key
            return 0.3
        t0 = time.time()
        cols = [scale(c, k) for c in frame(eff, base, t0, r["speed"])]
        write_zones(cols)
        self.last = None
        dt = time.time() - t0
        return max(0.01, 0.055 - dt)  # aim ~18 fps, adapt to WMI latency


rgb = Rgb()


def rgb_thread():
    while not stop_evt.is_set():
        try:
            s = rgb.tick()
        except Exception as e:
            print("rgb error:", e, file=sys.stderr)
            s = 1.0
        wake_rgb.wait(s)
        wake_rgb.clear()


# ---------- commands ----------
def status():
    hw = find_hp_hwmon()
    fans, pwm = [0, 0], [0, 0]
    enable = None
    if hw:
        for i in (1, 2):
            v = rd("%s/fan%d_input" % (hw, i))
            fans[i - 1] = int(v) if v and v.isdigit() else 0
            p = rd("%s/pwm%d" % (hw, i))
            pwm[i - 1] = int(p) if p and p.isdigit() else 0
        enable = rd(hw + "/pwm1_enable")
    with lock:
        st = json.loads(json.dumps(state))
    return {
        "ok": True,
        "temps": dict(temps),
        "fans": fans,
        "pwm": pwm,
        "pwm_enable": enable,
        "profile": rd(PROFILE),
        "profiles": (rd(PROFILE_CHOICES, "") or "").split(),
        "rgb_available": rgb_available(),
        "rgb_live": rd(RGB_DIR + "/zones_all") if False else None,
        "state": st,
    }


def handle(req):
    cmd = req.get("cmd")
    a = req.get("args", {}) or {}
    if cmd == "get_status":
        return status()
    with lock:
        if cmd == "set_profile":
            p = a.get("profile")
            if p not in (rd(PROFILE_CHOICES, "") or "").split():
                return {"ok": False, "error": "bad profile"}
            wr(PROFILE, p)
            state["profile"] = p
            fan.last_mode = None  # reapply fan config after profile change
            wake_fan.set()
        elif cmd == "set_fan_mode":
            if a.get("mode") not in ("auto", "manual", "max", "curve"):
                return {"ok": False, "error": "bad mode"}
            state["fan_mode"] = a["mode"]
            wake_fan.set()
        elif cmd == "set_fan_pct":
            f = a.get("pct")
            if not (isinstance(f, list) and len(f) == 2):
                return {"ok": False, "error": "bad pct"}
            state["fan_pct"] = [int(clamp(float(x), 0, 100)) for x in f]
            wake_fan.set()
        elif cmd == "set_fan_curve":
            c = a.get("curve")
            try:
                c = [[float(x), float(clamp(float(y), 0, 100))] for x, y in c]
            except Exception:
                return {"ok": False, "error": "bad curve"}
            if len(c) < 2:
                return {"ok": False, "error": "need >=2 points"}
            state["curve"] = sorted(c)
            wake_fan.set()
        elif cmd == "set_rgb":
            r = state["rgb"]
            if "state" in a:
                r["state"] = bool(a["state"])
            if "effect" in a:
                if a["effect"] not in ("static", "pulse", "wave", "thermal", "rainbow", "strobe"):
                    return {"ok": False, "error": "bad effect"}
                r["effect"] = a["effect"]
            if "zones" in a:
                z = a["zones"]
                if not (isinstance(z, list) and len(z) == 4 and all(valid_hex(x) for x in z)):
                    return {"ok": False, "error": "bad zones"}
                r["zones"] = [x.lstrip("#").lower() for x in z]
            if "brightness" in a:
                r["brightness"] = int(clamp(float(a["brightness"]), 0, 100))
            if "speed" in a:
                r["speed"] = int(clamp(float(a["speed"]), 1, 10))
            rgb.last = None
            wake_rgb.set()
        elif cmd == "apply_preset":
            p = a.get("preset", {})
            for k in ("fan_mode", "fan_pct", "curve", "profile"):
                if k in p and p[k] is not None:
                    state[k] = p[k]
            if "rgb" in p:
                state["rgb"].update(p["rgb"])
            if state.get("profile") in (rd(PROFILE_CHOICES, "") or "").split():
                wr(PROFILE, state["profile"])
            fan.last_mode = None
            rgb.last = None
            wake_fan.set()
            wake_rgb.set()
        else:
            return {"ok": False, "error": "unknown cmd"}
        save_state()
    return {"ok": True}


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        for line in self.rfile:
            try:
                resp = handle(json.loads(line))
            except Exception as e:
                resp = {"ok": False, "error": str(e)}
            try:
                self.wfile.write((json.dumps(resp) + "\n").encode())
                self.wfile.flush()
            except Exception:
                return


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def main():
    if os.geteuid() != 0 and "HEMOCORE_SOCK" not in os.environ:
        print("must run as root", file=sys.stderr)
        sys.exit(1)
    load_state()
    if os.path.exists(SOCK):
        os.unlink(SOCK)
    srv = Server(SOCK, Handler)
    try:
        import grp
        os.chown(SOCK, 0, grp.getgrnam("wheel").gr_gid)
    except Exception:
        pass
    os.chmod(SOCK, 0o660)

    def bye(*_):
        stop_evt.set()
        wake_fan.set()
        wake_rgb.set()
        threading.Thread(target=srv.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    if state.get("profile") in (rd(PROFILE_CHOICES, "") or "").split():
        wr(PROFILE, state["profile"])
    threading.Thread(target=fan_thread, daemon=True).start()
    threading.Thread(target=rgb_thread, daemon=True).start()
    try:
        srv.serve_forever()
    finally:
        fan.restore_auto()
        try:
            os.unlink(SOCK)
        except Exception:
            pass


if __name__ == "__main__":
    main()
