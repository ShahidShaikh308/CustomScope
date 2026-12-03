"""Runs ONLY in 32-bit Windows Python. No third-party dependencies.
Protocol: one JSON request and response per line over private process pipes.
The SDK is never loaded into the GUI process.
"""
import argparse
import base64
import ctypes as C
import json
import os
from pathlib import Path
import sys
import time

WORD, SHORT, INT, ULONG = C.c_uint16, C.c_int16, C.c_int32, C.c_uint32
PS, PU = C.POINTER(SHORT), C.POINTER(ULONG)
READ_LEN, DISPLAY_LEN = 10240, 10000
RATES = {10: 48_000_000, 11: 16_000_000, 12: 8_000_000, 13: 4_000_000,
         14: 1_000_000, 25: 500_000, 26: 200_000, 27: 100_000}
VOLT_DIV = (.02, .05, .1, .2, .5, 1., 2., 5.)

class Scope:
    def __init__(self, path):
        if os.name != "nt" or C.sizeof(C.c_void_p) != 4:
            raise RuntimeError("Hardware worker requires 32-bit Windows Python.")
        path = Path(path).resolve(strict=True)
        self.directory = os.add_dll_directory(str(path.parent))
        self.dll = C.WinDLL(str(path))
        def bind(name, types, result):
            f = getattr(self.dll, name)
            f.argtypes, f.restype = types, result
            return f
        self.open_device = bind("dsoOpenDevice", [WORD], SHORT)
        self.get_cal = bind("dsoGetCalLevel", [WORD, PS, SHORT], WORD)
        self.set_volt = bind("dsoSetVoltDIV", [WORD, INT, INT], SHORT)
        self.set_time = bind("dsoSetTimeDIV", [WORD, INT], SHORT)
        self.read = bind("dsoReadHardData", [
            WORD, PS, PS, ULONG, PS, INT, INT, SHORT, SHORT, SHORT,
            SHORT, INT, SHORT, ULONG, PU, SHORT], SHORT)
        self.index = 0
        if self.open_device(self.index) != 1:
            raise RuntimeError("dsoOpenDevice(0) did not return 1. Close Hantek software and check USB.")
        self.cal = (SHORT * 32)()
        if not self.get_cal(self.index, self.cal, 32):
            raise RuntimeError("dsoGetCalLevel failed (0). No calibration writes attempted.")
        self.settings = None

    def capture(self, s):
        v1, v2, rate = (int(s[k]) for k in ("v1", "v2", "rate"))
        sweep, source, level, slope, pos = (int(s[k]) for k in
            ("sweep", "source", "level", "slope", "position"))
        if not (v1 in range(8) and v2 in range(8) and rate in RATES
                and sweep in range(3) and source in (0, 1) and 0 <= level <= 255
                and slope in (0, 1) and 0 <= pos <= 100):
            raise ValueError("Invalid SDK settings")
        key = (v1, v2, rate)
        if key != self.settings:
            for ch, v in enumerate((v1, v2)):
                if self.set_volt(self.index, ch, v) != 1:
                    raise RuntimeError(f"dsoSetVoltDIV CH{ch+1} failed")
            if self.set_time(self.index, rate) != 1:
                raise RuntimeError("dsoSetTimeDIV failed")
            self.settings = key
        # Allocate a fresh buffer for each SDK call, detect unwritten samples.
        sentinel = -32768
        a = (SHORT * READ_LEN)(*[sentinel] * READ_LEN)
        b = (SHORT * READ_LEN)(*[sentinel] * READ_LEN)
        trigger = ULONG(0)
        status = self.read(self.index, a, b, READ_LEN, self.cal, v1, v2, sweep,
                           source, level, slope, rate, pos, DISPLAY_LEN, C.byref(trigger), 0)
        if status < 0:
            raise RuntimeError(f"dsoReadHardData returned {status}")
        if status == 0:
            # Vendor examples draw only on positive result; never reuse a previous frame.
            return {"kind": "waiting", "sdk_result": int(status)}
        if sentinel in a[:DISPLAY_LEN] or sentinel in b[:DISPLAY_LEN]:
            raise RuntimeError("SDK did not fill the expected sample buffers.")
        def encode(buf):
            return base64.b64encode(C.string_at(C.addressof(buf), DISPLAY_LEN * 2)).decode("ascii")
        return {"kind": "frame", "a": encode(a), "b": encode(b),
                "n": DISPLAY_LEN, "fs": RATES[rate], "trigger": int(trigger.value),
                "sdk_result": int(status), "settings": s, "timestamp": time.time()}

def send(obj):
    print(json.dumps(obj, allow_nan=False, separators=(",", ":")), flush=True)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dll")
    args = parser.parse_args()
    try:
        scope = Scope(args.dll)
        send({"kind": "ready", "calibration": list(scope.cal)})
        for line in sys.stdin:
            try:
                req = json.loads(line)
                if req.get("cmd") == "exit":
                    break
                if req.get("cmd") != "capture":
                    raise ValueError("Unknown command")
                send(scope.capture(req["settings"]))
            except Exception as exc:
                send({"kind": "error", "message": str(exc)})
                break
    except Exception as exc:
        send({"kind": "error", "message": str(exc)})
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
