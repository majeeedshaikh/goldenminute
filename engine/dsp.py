from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Optional

import numpy as np
from scipy.signal import butter, sosfiltfilt, welch, find_peaks
from scipy.signal import detrend as _detrend

LO_HZ = 0.4
HI_HZ = 1.6
TARGET_LO_BPM = 40.0
TARGET_HI_BPM = 60.0


def in_target_band(bpm: Optional[float]) -> bool:
    return bpm is not None and TARGET_LO_BPM <= bpm <= TARGET_HI_BPM


@dataclass
class RateEstimate:
    bpm: float
    psd_bpm: float
    peak_bpm: Optional[float]
    confidence: float
    agreement: bool
    amplitude: float

    @property
    def in_band(self) -> bool:
        return in_target_band(self.bpm)


class RateEstimator:
    def __init__(self, window_s=5.0, fs=30.0, lo_hz=LO_HZ, hi_hz=HI_HZ, min_fill=0.6):
        self.window_s = window_s
        self.fs = fs
        self.lo_hz = lo_hz
        self.hi_hz = hi_hz
        self.min_fill = min_fill
        cap = int(window_s * fs * 4)
        self._t = deque(maxlen=cap)
        self._v = deque(maxlen=cap)

    def push(self, t, v):
        if v is None:
            return
        v = float(v)
        if not np.isfinite(v):
            return
        self._t.append(float(t))
        self._v.append(v)

    def reset(self):
        self._t.clear()
        self._v.clear()

    def _resampled(self):
        if len(self._t) < 8:
            return None
        t = np.asarray(self._t, dtype=float)
        v = np.asarray(self._v, dtype=float)
        mask = t >= (t[-1] - self.window_s)
        t, v = t[mask], v[mask]
        if len(t) < 8:
            return None
        span = float(t[-1] - t[0])
        if span < self.window_s * self.min_fill:
            return None
        n = max(int(round(span * self.fs)), 24)
        grid = np.linspace(t[0], t[-1], n)
        return grid, np.interp(grid, t, v)

    def estimate(self):
        got = self._resampled()
        if got is None:
            return None
        grid, v = got

        dt = float(np.mean(np.diff(grid)))
        if dt <= 0:
            return None
        fs = 1.0 / dt
        nyq = fs / 2.0
        hi = min(self.hi_hz, nyq * 0.95)
        if hi <= self.lo_hz:
            return None

        v = _detrend(v, type="linear")
        if float(np.std(v)) < 1e-7:
            return None

        sos = butter(4, [self.lo_hz, hi], btype="bandpass", fs=fs, output="sos")
        try:
            filt = sosfiltfilt(sos, v)
        except ValueError:
            return None

        amplitude = float(np.std(filt))
        if amplitude < 1e-7:
            return None

        # Use the whole window as one segment and zero-pad heavily. Without
        # nfft padding the bin width is fs/nperseg = 0.25 Hz = 15 bpm, which is
        # coarser than the entire 40-60 target band -- the peak would snap to a
        # grid and produce a systematic several-bpm error at every noise level.
        nper = int(min(len(filt), max(64, len(filt))))
        nfft = int(2 ** np.ceil(np.log2(max(nper * 8, 512))))
        f, p = welch(filt, fs=fs, nperseg=nper, nfft=nfft)
        band = (f >= self.lo_hz) & (f <= hi)
        if not band.any():
            return None
        fb, pb = f[band], p[band]
        k = int(np.argmax(pb))
        f_peak = float(fb[k])

        # Parabolic interpolation on log-power for sub-bin resolution.
        if 0 < k < len(pb) - 1:
            a, b, c = (float(np.log(pb[k - 1] + 1e-20)),
                       float(np.log(pb[k] + 1e-20)),
                       float(np.log(pb[k + 1] + 1e-20)))
            denom = a - 2.0 * b + c
            if abs(denom) > 1e-12:
                delta = 0.5 * (a - c) / denom
                if -1.0 < delta < 1.0:
                    f_peak = f_peak + delta * float(fb[1] - fb[0])

        if f_peak <= 0:
            return None
        psd_bpm = f_peak * 60.0

        # Confidence = share of in-band power concentrated within +/-0.15 Hz
        # (+/-9 bpm) of the peak. Defined over a fixed FREQUENCY neighbourhood,
        # not a bin count, so it is invariant to the nfft zero-padding above.
        # A plain peak-bin/total-power ratio silently collapses by ~8x the
        # moment you zero-pad -- that is exactly how this broke once already,
        # and it made ventilation undetectable while the rate itself was
        # accurate to 0.1 bpm. Do not "simplify" this back.
        near = np.abs(fb - f_peak) <= 0.15
        confidence = float(np.sum(pb[near]) / (float(np.sum(pb)) + 1e-12))

        peak_bpm = None
        expected_period = 1.0 / f_peak
        min_dist = max(int(0.6 * expected_period * fs), 1)
        idx, _ = find_peaks(filt, distance=min_dist, prominence=amplitude * 0.5)
        if len(idx) >= 3:
            ibi = np.diff(grid[idx])
            ibi = ibi[ibi > 1e-3]
            if ibi.size:
                peak_bpm = float(60.0 / float(np.median(ibi)))

        # When both agree, lean on the time-domain estimate: median inter-peak
        # interval is unbiased, while the spectral peak still carries some
        # windowing bias even after interpolation.
        agreement = peak_bpm is not None and abs(peak_bpm - psd_bpm) < 0.35 * psd_bpm
        bpm = (0.35 * psd_bpm + 0.65 * peak_bpm) if agreement else psd_bpm

        return RateEstimate(
            bpm=float(bpm),
            psd_bpm=float(psd_bpm),
            peak_bpm=peak_bpm,
            confidence=confidence,
            agreement=bool(agreement),
            amplitude=amplitude,
        )


class RollingMean:
    """Time-windowed mean -- display this, log the instantaneous value.

    The instantaneous estimate is what you validate against a metronome; the
    smoothed one is what a human should read off a screen, because a number
    that twitches every frame is unusable as feedback.
    """

    def __init__(self, window_s: float = 10.0):
        self.window_s = window_s
        self._t: deque = deque()
        self._v: deque = deque()

    def push(self, t, v) -> None:
        if v is None or not np.isfinite(v):
            return
        self._t.append(t)
        self._v.append(float(v))
        while self._t and (t - self._t[0]) > self.window_s:
            self._t.popleft()
            self._v.popleft()

    def value(self):
        if not self._v:
            return None
        return float(np.mean(self._v))

    def reset(self) -> None:
        self._t.clear()
        self._v.clear()
