"""Explorar umbrales en un tramo etiquetado sin bombos, usando métricas registradas."""

import argparse
import math
from pathlib import Path

import numpy as np

from compare_bass_thresholds import replay
from visualize_audio import UINT32


def compare_negative(capture: Path, start: float, end: float) -> dict:
    if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start:
        raise ValueError("El intervalo debe tener inicio y fin finitos, con 0 <= inicio < fin.")
    with np.load(capture, allow_pickle=False) as data:
        keys = ("sequence", "first_us", "last_us", "rms", "noise", "onset", "threshold", "bass_share", "beat")
        missing = [key for key in keys if key not in data.files]
        if missing:
            raise ValueError(f"Faltan campos de captura: {', '.join(missing)}")
        arrays = [np.asarray(data[key]) for key in keys]
    if not arrays[0].size or any(a.ndim != 1 or len(a) != len(arrays[0]) for a in arrays):
        raise ValueError("Longitudes de captura inválidas.")
    seq, first, last = (np.asarray(a, dtype=np.int64) for a in arrays[:3])
    rms, noise, onset, threshold, bass = (np.asarray(a, dtype=float) for a in arrays[3:8])
    observed = np.asarray(arrays[8], dtype=bool)
    if any(np.any((a < 0) | (a >= UINT32)) for a in (seq, first, last)):
        raise ValueError("Secuencia o tiempos fuera de rango.")
    if any(np.any(~np.isfinite(a)) or np.any(a < 0) for a in (rms, noise, onset, threshold, bass)):
        raise ValueError("Mediciones inválidas.")
    seq_delta = np.diff(seq) % UINT32
    clock_delta = np.diff(first) % UINT32
    durations = (last - first) % UINT32
    if (np.any(seq_delta == 0) or np.any(seq_delta >= UINT32 // 2)
            or np.any(clock_delta >= UINT32 // 2) or np.any(durations > 1_000_000)):
        raise ValueError("Secuencia o reloj inválido.")
    times = (np.r_[0, np.cumsum(clock_delta)] + durations) / 1e6
    if np.any(np.diff(times) <= 0) or end > times[-1]:
        raise ValueError("Tiempos inválidos o intervalo fuera de la captura.")
    if np.any((seq_delta != 1) & (times[1:] < end)):
        raise ValueError("Hay ventanas perdidas antes del fin del intervalo; la simulación no es fiable.")
    selected = (times >= start) & (times < end)
    if not np.any(selected):
        raise ValueError("El intervalo no contiene ventanas recibidas.")
    simulations = {
        minimum: replay(times, rms, noise, onset, threshold, bass, minimum)
        for minimum in (0.55, 0.50, 0.40, 0.30, 0.20)
    }
    baseline = simulations[0.55]
    return {
        "ventanas": int(np.count_nonzero(selected)),
        "original": int(np.count_nonzero(observed & selected)),
        "desacuerdos_baseline": int(np.count_nonzero((baseline != observed) & (times < end))),
        "variantes": [
            {
                "umbral": minimum,
                "eventos": int(np.count_nonzero(simulated & selected)),
                "nuevos": int(np.count_nonzero(simulated & ~baseline & selected)),
                "omitidos": int(np.count_nonzero(baseline & ~simulated & selected)),
            }
            for minimum, simulated in simulations.items()
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Comparar umbrales en un tramo sin bombos etiquetado.")
    parser.add_argument("capture", type=Path)
    parser.add_argument("--inicio", type=float, required=True)
    parser.add_argument("--fin", type=float, required=True)
    args = parser.parse_args()
    try:
        result = compare_negative(args.capture, args.inicio, args.fin)
    except (OSError, ValueError, KeyError) as error:
        print(f"Error: {error}")
        return 1
    print(f"Intervalo [{args.inicio}, {args.fin}) s: {result['ventanas']} ventanas, "
          f"{result['original']} detecciones originales.")
    print(f"Desacuerdos de la simulación 0,55 desde el inicio: {result['desacuerdos_baseline']}")
    print("Umbral | eventos aproximados | nuevos frente a 0,55 | omitidos frente a 0,55")
    for row in result["variantes"]:
        print(f"{row['umbral']:.2f} | {row['eventos']} | {row['nuevos']} | {row['omitidos']}")
    print("Aviso: el intervalo sin bombo debe ser confirmado por el usuario; "
          "los datos redondeados y el ruido fijo no reproducen exactamente el firmware.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
