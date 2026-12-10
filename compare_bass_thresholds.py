"""Comparación exploratoria con métricas TRACE, no reproducción exacta del firmware."""

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from visualize_audio import UINT32


def replay(times, rms, noise, onset, threshold, bass_share, minimum):
    """Replay decisions while holding the recorded adaptive measurements fixed."""
    times = np.asarray(times, dtype=float)
    if not len(times):
        return np.zeros(0, dtype=bool)
    result = np.zeros(len(times), dtype=bool)
    last_beat = times[0]
    for i in range(1, len(times)):
        if (times[i] - times[0] >= 0.5
                and times[i] - last_beat >= 0.150
                and rms[i] > max(8.0, noise[i] * 1.5)
                and bass_share[i] >= minimum
                and onset[i] > threshold[i] and onset[i] > 1.0):
            result[i] = True
            last_beat = times[i]
    return result


def match_count(reference, events, tolerance):
    """Maximum number of one-to-one matches of ordered timestamps."""
    i = j = matches = 0
    while i < len(reference) and j < len(events):
        if events[j] < reference[i] - tolerance:
            j += 1
        elif reference[i] < events[j] - tolerance:
            i += 1
        else:
            matches += 1
            i += 1
            j += 1
    return matches


def compare(capture: Path, reference: Path, tolerance: float = 0.1) -> dict:
    if not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("La tolerancia debe ser positiva y finita.")
    data_ref = json.loads(reference.read_text(encoding="utf-8"))
    if data_ref["version"] != 1:
        raise ValueError("Versión de referencia no compatible.")
    if hashlib.sha256(capture.read_bytes()).hexdigest() != data_ref["capture_sha256"]:
        raise ValueError("La referencia no corresponde al contenido de la captura.")
    start = float(data_ref["capture_start_seconds"])
    end = float(data_ref["capture_end_seconds"])
    marks = np.asarray(data_ref["beat_times_seconds"], dtype=float)
    if (not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start
            or marks.ndim != 1 or np.any(~np.isfinite(marks))
            or np.any(marks < start) or np.any(marks >= end)
            or np.any(np.diff(marks) <= 0)):
        raise ValueError("Intervalo o marcas de referencia inválidos.")
    eligible = marks[(marks >= start + tolerance) & (marks < end - tolerance)]
    with np.load(capture, allow_pickle=False) as data:
        fields = ("sequence", "first_us", "last_us", "rms", "noise", "onset", "threshold", "bass_share", "beat")
        missing = [key for key in fields if key not in data.files]
        if missing:
            raise ValueError(f"Faltan campos de captura: {', '.join(missing)}")
        arrays = [np.asarray(data[key]) for key in fields]
        count = len(arrays[0])
        if not count or any(x.ndim != 1 or len(x) != count for x in arrays):
            raise ValueError("Longitudes de captura inválidas.")
        seq, first, last = (np.asarray(x, dtype=np.int64) for x in arrays[:3])
        rms, noise, onset, threshold, bass = (np.asarray(x, dtype=float) for x in arrays[3:8])
        observed = np.asarray(arrays[8], dtype=bool)
    if any(np.any(~np.isfinite(a)) or np.any(a < 0) for a in (rms, noise, onset, threshold, bass)):
        raise ValueError("Mediciones inválidas.")
    seq_delta = np.diff(seq) % UINT32
    clock_delta = np.diff(first) % UINT32
    duration = (last - first) % UINT32
    if (any(np.any((a < 0) | (a >= UINT32)) for a in (seq, first, last))
            or np.any(seq_delta != 1) or np.any(clock_delta >= UINT32 // 2)
            or np.any(duration > 1_000_000)):
        raise ValueError("La captura tiene saltos de secuencia o tiempos inválidos; no se puede reproducir.")
    times = (np.r_[0, np.cumsum(clock_delta)] + duration) / 1e6
    if np.any(np.diff(times) <= 0) or end > times[-1]:
        raise ValueError("Tiempos inválidos o referencia fuera de la captura.")
    selected = (times >= start) & (times < end)
    observed_events = times[selected & observed]
    observed_matches = match_count(eligible, observed_events, tolerance)
    variants = []
    for minimum in (0.55, 0.50, 0.40, 0.30, 0.20):
        predicted = replay(times, rms, noise, onset, threshold, bass, minimum)
        events = times[selected & predicted]
        matched = match_count(eligible, events, tolerance)
        variants.append({
            "umbral": minimum, "eventos": len(events), "coincidencias": matched,
            "sin_marca": len(events) - matched, "sin_deteccion": len(eligible) - matched,
            "desacuerdos_baseline_hasta_fin": int(np.count_nonzero((predicted != observed) & (times < end))),
        })
    return {"marcas": len(eligible), "excluidas_borde": len(marks) - len(eligible),
            "observado_eventos": len(observed_events), "observado_coincidencias": observed_matches,
            "observado_sin_marca": len(observed_events) - observed_matches, "variantes": variants}


def main() -> int:
    parser = argparse.ArgumentParser(description="Comparar umbrales de graves con una referencia manual.")
    parser.add_argument("capture", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--tolerancia", type=float, default=0.1, help="Tolerancia de emparejamiento en segundos")
    args = parser.parse_args()
    try:
        result = compare(args.capture, args.reference, args.tolerancia)
    except (OSError, ValueError, KeyError) as error:
        print(f"Error: {error}")
        return 1
    print(f"Marcas evaluables: {result['marcas']} | excluidas por borde: {result['excluidas_borde']}")
    print(f"Original registrado: {result['observado_eventos']} eventos, "
          f"{result['observado_coincidencias']} coincidencias, "
          f"{result['observado_sin_marca']} sin pareja")
    print("Umbral | eventos | coincidencias | marcas sin detección | eventos sin pareja")
    for item in result["variantes"]:
        print(f"{item['umbral']:.2f} | {item['eventos']} | {item['coincidencias']} | "
              f"{item['sin_deteccion']} | {item['sin_marca']}")
    print(f"Desacuerdos entre simulación 0,55 y original hasta el fin: "
          f"{result['variantes'][0]['desacuerdos_baseline_hasta_fin']}")
    print("Aviso: métricas originales redondeadas y ruido fijado; variantes no son reproducción exacta.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
