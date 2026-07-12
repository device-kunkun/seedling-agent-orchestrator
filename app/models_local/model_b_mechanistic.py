from typing import Dict
import math

AMAX = 28.523
RDAY = -0.794
K = 0.898
PSI = 0.028


def photosynthesis_rate(
    par: float, amax: float = AMAX, rday: float = RDAY, k: float = K, psi: float = PSI
) -> float:
    """Mechanistic model: photosynthesis rate A."""
    t = psi * par + amax
    disc = t * t - 4.0 * psi * amax * k * par
    if disc < 0:
        disc = 0.0
    A = (t - math.sqrt(disc)) / (2.0 * k) - rday
    return A


def predict_mechanistic(state: Dict) -> Dict:
    par = float(state.get("par_umol", 0.0))
    A = photosynthesis_rate(par)
    return {"par_umol": par, "photosynthesis_A": A}
