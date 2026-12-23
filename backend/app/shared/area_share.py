"""Udział pola przecięcia w polu działki, odporny na szum zmiennoprzecinkowy."""

from __future__ import annotations

from typing import Final

# Przecięcie nie może być większe od działki, ale węzły wyznaczane przez GEOS są zaokrąglane, więc iloraz pól bywa
# minimalnie większy od 1 (np. 1.0000000000000002). Tolerancja 1e-6 (0,0001% działki) obejmuje ten szum także dla
# wąskich i małych działek; większe przekroczenie oznacza błąd danych albo obliczeń.
AREA_SHARE_NOISE_TOLERANCE: Final[float] = 1e-6


def area_share(part_area: float, whole_area: float) -> float:
    """Udział ``part_area`` w ``whole_area`` w skali 0–1.

    Przekroczenie 1 mieszczące się w ``AREA_SHARE_NOISE_TOLERANCE`` jest sprowadzane do dokładnie 1. Większe
    przekroczenie jest zwracane bez zmian, aby kontrakt wyniku (``le=1`` / ``le=100``) je odrzucił, zamiast
    pokazać błędny udział jako prawidłowe 100%.
    """
    share = part_area / whole_area
    return 1.0 if 1.0 < share <= 1.0 + AREA_SHARE_NOISE_TOLERANCE else share
