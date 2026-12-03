"""Signal analysis: physical units are available only after reference scaling."""
from dataclasses import dataclass
import base64
import numpy as np

VOLT_DIV = (.02, .05, .1, .2, .5, 1., 2., 5.)
RATES = {10: 48_000_000, 11: 16_000_000, 12: 8_000_000, 13: 4_000_000,
         14: 1_000_000, 25: 500_000, 26: 200_000, 27: 100_000}
METRICS = ("maximum", "minimum", "peak_to_peak", "rms", "average",
           "frequency_hz", "period_s", "rise_s", "fall_s", "duty_pct", "pulse_width_s")

@dataclass
class Frame:
    raw: np.ndarray
    meta: dict
    @classmethod
    def from_message(cls, msg, references, validated_rates, probes, sdk_cal):
        n = int(msg["n"])
        if n != 10000:
            raise ValueError("Unexpected sample count")
        raw = np.stack([np.frombuffer(base64.b64decode(msg[k], validate=True), dtype="<i2")
                        for k in ("a", "b")])
        if raw.shape != (2, n):
            raise ValueError("Invalid SDK frame")
        settings = msg["settings"]
        keys = [ref_key(ch, settings, probes[ch]) for ch in range(2)]
        meta = {k: msg[k] for k in ("timestamp", "fs", "settings", "trigger", "sdk_result")}
        meta.update({"references": [references.get(k) for k in keys],
                     "probes": list(probes), "timing_verified": str(settings["rate"]) in validated_rates,
                     "sdk_calibration": list(sdk_cal), "source": "Hantek 6022BE SDK"})
        return cls(raw, meta)
    @property
    def t(self):
        return np.arange(self.raw.shape[1]) / self.meta["fs"]
    def channel(self, ch):
        ref = self.meta["references"][ch]
        raw = self.raw[ch].astype(float)
        return (raw * ref["gain"] + ref["offset"], "V") if ref else (raw, "count")
    def metrics(self):
        result = {}
        for i in range(2):
            vals, unit = self.channel(i)
            m = measure(vals, self.meta["fs"])
            lo, hi = np.percentile(self.raw[i], [5,95])
            if hi-lo < 5:
                for metric in METRICS[5:]:
                    m[metric] = None
            result[f"CH{i+1}"] = {"unit":unit, **m}
        return result

def ref_key(ch, settings, probe):
    return f"{ch}:{settings['v'+str(ch+1)]}:{settings['rate']}:{probe}"

def two_point(raw1, volts1, raw2, volts2):
    if not all(np.isfinite([raw1, volts1, raw2, volts2])) or abs(raw2-raw1) < 5 or volts1 == volts2:
        raise ValueError("Reference points must differ by at least five counts and have distinct voltages.")
    gain = (volts2-volts1)/(raw2-raw1)
    return {"gain": gain, "offset": volts1-gain*raw1,
            "points": [[raw1, volts1], [raw2, volts2]]}

def crossings(y, level, rising=True):
    idx = np.flatnonzero((y[:-1] < level) & (y[1:] >= level) if rising
                         else (y[:-1] > level) & (y[1:] <= level))
    return idx + (level-y[idx])/(y[idx+1]-y[idx])

def measure(y, fs):
    y = np.asarray(y, dtype=float)
    if y.size < 4 or not np.all(np.isfinite(y)) or fs <= 0:
        raise ValueError("Invalid signal")
    out = dict.fromkeys(METRICS)
    out.update(maximum=float(y.max()), minimum=float(y.min()), peak_to_peak=float(np.ptp(y)),
               rms=float(np.sqrt(np.mean(y*y))), average=float(y.mean()))
    lo, hi = np.percentile(y, [5, 95])
    if hi-lo <= max(1e-12, abs(hi)*1e-9):
        return out
    mid = (hi+lo)/2
    # Schmitt-style decision to reject chatter around the midpoint.
    low_gate, high_gate = lo+.2*(hi-lo), lo+.8*(hi-lo)
    state = None
    rises, falls = [], []
    mid_up, mid_dn = crossings(y, mid), crossings(y, mid, False)
    for i, val in enumerate(y):
        if val <= low_gate:
            if state is True:
                j = np.searchsorted(mid_dn, i, side="right")-1
                if j >= 0: falls.append(mid_dn[j])
            state = False
        elif val >= high_gate:
            if state is False:
                j = np.searchsorted(mid_up, i, side="right")-1
                if j >= 0: rises.append(mid_up[j])
            state = True
    rises, falls = np.asarray(rises), np.asarray(falls)
    if len(rises) >= 3:
        periods = np.diff(rises)
        period = float(np.median(periods))
        # Reject highly irregular or under-resolved edge sequences.
        if period >= 4 and np.median(abs(periods-period)) <= .15*period:
            out["period_s"] = period/fs
            out["frequency_hz"] = fs/period
            widths = []
            for start, end in zip(rises[:-1], rises[1:]):
                f = falls[(falls > start) & (falls < end)]
                if len(f) == 1: widths.append((f[0]-start, end-start))
            if widths:
                widths = np.array(widths)
                out["pulse_width_s"] = float(np.median(widths[:,0])/fs)
                out["duty_pct"] = float(np.median(widths[:,0]/widths[:,1])*100)
    def transition(start, finish, rising):
        a = crossings(y, start, rising)
        b = crossings(y, finish, rising)
        reverse = crossings(y, mid, not rising)
        delays = []
        for i, x in enumerate(a):
            j = np.searchsorted(b, x)
            if j < len(b) and (i+1 == len(a) or b[j] < a[i+1]):
                if not np.any((reverse > x) & (reverse < b[j])):
                    delays.append(b[j]-x)
        if delays and np.median(delays) >= 2:
            return float(np.median(delays)/fs)
        return None
    if out["frequency_hz"] is not None:
        v10, v90 = lo+.1*(hi-lo), lo+.9*(hi-lo)
        out["rise_s"] = transition(v10, v90, True)
        out["fall_s"] = transition(v90, v10, False)
    return out

def fft(y, fs):
    y = np.asarray(y, dtype=float)
    w = np.hanning(len(y))
    z = 2*np.abs(np.fft.rfft((y-y.mean())*w))/w.sum()
    z[0] /= 2
    if len(y)%2 == 0: z[-1] /= 2
    return np.fft.rfftfreq(len(y), 1/fs), z

def parse_limits(text):
    limits = []
    for line in text.splitlines():
        if not line.strip() or line.strip().startswith("#"): continue
        key, low, high = (x.strip() for x in line.split(","))
        ch, metric = key.split(".")
        if ch not in ("CH1", "CH2") or metric not in METRICS:
            raise ValueError(f"Unknown limit: {key}")
        low, high = (float(x) if x else None for x in (low,high))
        if (low is None and high is None or
            any(x is not None and not np.isfinite(x) for x in (low, high)) or
            low is not None and high is not None and low > high):
            raise ValueError(f"Invalid limits: {key}")
        limits.append((key, low, high))
    return limits

def evaluate(frame, limits, metrics=None):
    metrics = metrics or frame.metrics()
    if not limits: return "NOT TESTED", []
    details = []
    for key, lo, hi in limits:
        ch, name = key.split(".")
        row = metrics[ch]
        val = row[name]
        voltage = name in METRICS[:5]
        qualified = (row["unit"] == "V" if voltage else
                     frame.meta.get("timing_verified", False) and row["unit"] == "V")
        # Both amplitude and timing qualification required for edge-based customer tests.
        if not qualified or val is None:
            result = "UNVERIFIED"
        elif (lo is not None and val < lo) or (hi is not None and val > hi):
            result = "FAIL"
        else:
            result = "PASS"
        details.append({"key":key, "value":val, "min":lo, "max":hi, "result":result})
    results = {r["result"] for r in details}
    return ("FAIL" if "FAIL" in results else "UNVERIFIED" if "UNVERIFIED" in results else "PASS"), details
