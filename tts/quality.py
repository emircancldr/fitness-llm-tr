"""Üretilen seste uzun sessizlik arar. yazgı bazen susup metnin bir parçasını atlıyor (E15, Sonuç 2); uzun sessizlik bunun işaretidir."""
import numpy as np


def quiet_gaps(audio: np.ndarray, rate: int, minimum: float = 2.0) -> list[tuple[float, float]]:
    """(başlangıç, süre) listesi: 50 ms'lik pencerelerde RMS, en yüksek RMS'in %1'inin altında kalan ve en az `minimum` sn süren iç boşluklar."""
    frame = rate // 20
    rms = np.sqrt(np.add.reduceat(audio ** 2, np.arange(0, len(audio), frame)) / frame)
    out, start = [], None
    for k, quiet in enumerate([*(rms < 0.01 * rms.max()), False]):
        if quiet and start is None:
            start = k
        elif not quiet and start is not None:
            if start and k < len(rms) and (k - start) * frame / rate >= minimum:
                out.append((round(start * frame / rate, 1), round((k - start) * frame / rate, 1)))
            start = None
    return out
