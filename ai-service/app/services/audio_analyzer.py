"""Digital Signal Processing (DSP) audio delivery & pause analyzer using Librosa.

Runs entirely on CPU (0 MB VRAM) over the already-decoded 16 kHz mono waveform
to compute pause count, speaking ratio, volume energy, and pitch variation.
"""

from dataclasses import dataclass
from typing import Dict, List, Tuple

import numpy as np

MIN_PAUSE_SECONDS = 0.8
MIN_SPEECH_GAP_MERGE_SECONDS = 0.25


@dataclass
class AudioDeliveryMetrics:
    """Transparent speech clarity and pacing indicators derived from audio."""

    total_duration_sec: float
    active_speech_sec: float
    speech_ratio_pct: float
    pause_count: int
    longest_pause_sec: float
    mean_rms_db: float
    pitch_std_hz: float
    clarity_label: str

    def to_dict(self) -> Dict[str, object]:
        return {
            "total_duration_sec": self.total_duration_sec,
            "active_speech_sec": self.active_speech_sec,
            "speech_ratio_pct": self.speech_ratio_pct,
            "pause_count": self.pause_count,
            "longest_pause_sec": self.longest_pause_sec,
            "mean_rms_db": self.mean_rms_db,
            "pitch_std_hz": self.pitch_std_hz,
            "clarity_label": self.clarity_label,
        }


def _merge_close_speech_intervals(
    intervals: List[Tuple[float, float]], max_gap_sec: float = MIN_SPEECH_GAP_MERGE_SECONDS
) -> List[Tuple[float, float]]:
    """Merge tiny consonant/breath gaps so normal articulation isn't counted as pauses."""
    if not intervals:
        return []
    merged = [intervals[0]]
    for start, end in intervals[1:]:
        prev_start, prev_end = merged[-1]
        if start - prev_end <= max_gap_sec:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def _classify_delivery(
    speech_ratio_pct: float,
    pause_count: int,
    mean_rms_db: float,
    pitch_std_hz: float,
) -> str:
    """Classify audio delivery transparently from measurable thresholds."""
    if mean_rms_db < -42.0 or speech_ratio_pct < 15.0:
        return "Low Volume / Quiet"
    if pause_count >= 3 and speech_ratio_pct < 60.0:
        return "Frequent Hesitation Pauses"
    if pitch_std_hz > 0.0 and pitch_std_hz < 12.0:
        return "Steady / Low Pitch Variation"
    return "Clear & Expressive"


def analyze_audio_waveform(
    waveform: np.ndarray,
    sample_rate: int = 16000,
    top_db: float = 28.0,
) -> AudioDeliveryMetrics:
    """Compute pause intervals, energy, and pitch variation from 16 kHz mono float32 audio."""
    import librosa

    if waveform is None or len(waveform) == 0 or sample_rate <= 0:
        return AudioDeliveryMetrics(
            total_duration_sec=0.0,
            active_speech_sec=0.0,
            speech_ratio_pct=0.0,
            pause_count=0,
            longest_pause_sec=0.0,
            mean_rms_db=-60.0,
            pitch_std_hz=0.0,
            clarity_label="Low Volume / Quiet",
        )

    y = np.asarray(waveform, dtype=np.float32)
    total_duration = round(len(y) / float(sample_rate), 2)

    rms = librosa.feature.rms(y=y, frame_length=1024, hop_length=256)[0]
    rms_db = librosa.amplitude_to_db(rms, ref=1.0, top_db=80.0)
    mean_rms_db = round(float(np.mean(rms_db)), 1)

    peak = float(np.max(np.abs(y)))
    if peak < 1e-4:
        return AudioDeliveryMetrics(
            total_duration_sec=total_duration,
            active_speech_sec=0.0,
            speech_ratio_pct=0.0,
            pause_count=0,
            longest_pause_sec=0.0,
            mean_rms_db=mean_rms_db,
            pitch_std_hz=0.0,
            clarity_label="Low Volume / Quiet",
        )

    raw_intervals = librosa.effects.split(y, top_db=top_db, frame_length=1024, hop_length=256)
    sec_intervals = [
        (start / float(sample_rate), end / float(sample_rate))
        for start, end in raw_intervals
    ]
    merged = _merge_close_speech_intervals(sec_intervals)

    active_speech = round(sum(end - start for start, end in merged), 2)
    speech_ratio = round(min(100.0, (active_speech / max(0.01, total_duration)) * 100.0), 1)

    pauses: List[float] = []
    for idx in range(1, len(merged)):
        gap = merged[idx][0] - merged[idx - 1][1]
        if gap >= MIN_PAUSE_SECONDS:
            pauses.append(gap)

    pause_count = len(pauses)
    longest_pause = round(max(pauses), 2) if pauses else 0.0

    # Estimate fundamental frequency variation across voiced speech frames only
    pitch_std_hz = 0.0
    try:
        f0 = librosa.yin(y, fmin=75.0, fmax=400.0, sr=sample_rate, frame_length=1024, hop_length=256)
        # Keep voiced frames aligned with energy above -38 dB and plausible vocal bounds
        min_len = min(len(f0), len(rms_db))
        voiced = f0[:min_len][(rms_db[:min_len] > -38.0) & (f0[:min_len] > 80.0) & (f0[:min_len] < 380.0)]
        if len(voiced) >= 5:
            pitch_std_hz = round(float(np.std(voiced)), 1)
    except Exception:
        pitch_std_hz = 0.0

    clarity_label = _classify_delivery(speech_ratio, pause_count, mean_rms_db, pitch_std_hz)

    return AudioDeliveryMetrics(
        total_duration_sec=total_duration,
        active_speech_sec=active_speech,
        speech_ratio_pct=speech_ratio,
        pause_count=pause_count,
        longest_pause_sec=longest_pause,
        mean_rms_db=mean_rms_db,
        pitch_std_hz=pitch_std_hz,
        clarity_label=clarity_label,
    )
