"""Simulación experimental causal de destellos con rejilla y referencia manual."""

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from simulate_tempo import simulate_capture

REFRACTORY = 0.150


def simulate_flashes(rows: list[dict]) -> list[tuple[float, str]]:
    """Schedule ideal timers using only tracker states already observed."""
    flashes: list[tuple[float, str]] = []
    next_tick: float | None = None
    phase: float | None = None
    period: float | None = None
    previous_time = -math.inf

    def emit(timestamp: float, source: str) -> None:
        if not flashes or timestamp - flashes[-1][0] >= REFRACTORY:
            flashes.append((timestamp, source))

    for row in rows:
        timestamp = float(row["segundos"])
        if not math.isfinite(timestamp) or timestamp <= previous_time:
            raise ValueError("Tiempos de ventanas inválidos o fuera de orden.")
        previous_time = timestamp
        if row["salto"]:
            phase = period = next_tick = None
        while next_tick is not None and next_tick <= timestamp:
            emit(next_tick, "predicho")
            assert period is not None
            next_tick += period
        if row["candidato"]:
            emit(timestamp, "detector")
        if row["enganche"]:
            bpm = float(row["bpm"])
            new_phase = float(row["fase"])
            if not math.isfinite(bpm) or bpm <= 0 or not math.isfinite(new_phase):
                raise ValueError("Tempo o fase inválidos.")
            new_period = 60.0 / bpm
            if period != new_period or phase != new_phase:
                phase, period = new_phase, new_period
                next_tick = phase + (math.floor((timestamp - phase) / period) + 1) * period
    return flashes


def match_pairs(reference: list[float], events: list[float], tolerance: float) -> list[tuple[int, int]]:
    pairs = []
    i = j = 0
    while i < len(reference) and j < len(events):
        if events[j] < reference[i] - tolerance:
            j += 1
        elif reference[i] < events[j] - tolerance:
            i += 1
        else:
            pairs.append((i, j))
            i += 1
            j += 1
    return pairs


def evaluate(capture: Path, reference: Path, tolerance: float = 0.1) -> dict:
    if not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("La tolerancia debe ser positiva y finita.")
    ref = json.loads(reference.read_text(encoding="utf-8"))
    if ref["version"] != 1 or hashlib.sha256(capture.read_bytes()).hexdigest() != ref["capture_sha256"]:
        raise ValueError("Referencia incompatible con la captura.")
    start, end = float(ref["capture_start_seconds"]), float(ref["capture_end_seconds"])
    markers = np.asarray(ref["beat_times_seconds"], dtype=float)
    if (not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start
            or markers.ndim != 1 or np.any(~np.isfinite(markers))
            or np.any(markers < start) or np.any(markers >= end) or np.any(np.diff(markers) <= 0)):
        raise ValueError("Intervalo o marcas de referencia inválidos.")
    rows, _ = simulate_capture(capture)
    if end > rows[-1]["segundos"]:
        raise ValueError("Referencia fuera de la captura.")
    if any(row["salto"] and row["segundos"] <= end for row in rows):
        raise ValueError("Hay pérdidas antes del final de la referencia; no se puede evaluar este fragmento.")
    marks = [float(t) for t in markers if start + tolerance <= t < end - tolerance]
    original = [row["segundos"] for row in rows
                if row["deteccion_original"] and start <= row["segundos"] < end]
    flashes = [(t, source) for t, source in simulate_flashes(rows) if start <= t < end]
    baseline_pairs = match_pairs(marks, original, tolerance)
    hybrid_pairs = match_pairs(marks, [t for t, _ in flashes], tolerance)
    old_matched = {i for i, _ in baseline_pairs}
    new_matched = {i for i, _ in hybrid_pairs}
    old_matched_events = {j for _, j in baseline_pairs}
    new_matched_events = {j for _, j in hybrid_pairs}
    return {
        "marcas": len(marks), "excluidas": len(markers) - len(marks),
        "original": len(original), "original_coinciden": len(baseline_pairs),
        "original_sin_pareja_interior": sum(
            j not in old_matched_events and start + tolerance <= t < end - tolerance
            for j, t in enumerate(original)),
        "hibrido": len(flashes), "hibrido_coinciden": len(hybrid_pairs),
        "hibrido_sin_pareja": len(flashes) - len(hybrid_pairs),
        "hibrido_sin_pareja_interior": sum(
            j not in new_matched_events and start + tolerance <= t < end - tolerance
            for j, (t, _) in enumerate(flashes)),
        "predichos": sum(source == "predicho" for _, source in flashes),
        "recuperadas": len(new_matched - old_matched),
        "perdidas": len(old_matched - new_matched),
        "errores_original_ms": [1000 * (original[j] - marks[i]) for i, j in baseline_pairs],
        "errores_hibrido_ms": [1000 * (flashes[j][0] - marks[i]) for i, j in hybrid_pairs],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Comparar destellos predichos con marcas manuales.")
    parser.add_argument("capture", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--tolerancia", type=float, default=0.1)
    args = parser.parse_args()
    try:
        result = evaluate(args.capture, args.reference, args.tolerancia)
    except (OSError, ValueError, KeyError) as error:
        print(f"Error: {error}")
        return 1
    print(f"Marcas evaluables: {result['marcas']} | excluidas por borde: {result['excluidas']}")
    print(f"Detector: {result['original']} eventos, {result['original_coinciden']} coinciden, "
          f"{result['original_sin_pareja_interior']} sin pareja en el interior")
    print(f"Híbrido: {result['hibrido']} destellos ({result['predichos']} por temporizador), "
          f"{result['hibrido_coinciden']} coinciden, "
          f"{result['hibrido_sin_pareja_interior']} sin pareja en el interior")
    print(f"Marcas recuperadas: {result['recuperadas']} | antes coincidentes y ahora perdidas: {result['perdidas']}")
    for label, key in (("Detector", "errores_original_ms"), ("Híbrido", "errores_hibrido_ms")):
        if result[key]:
            print(f"{label}: desfase mediano de coincidencias: {np.median(result[key]):+.1f} ms "
                  "(positivo = después de la marca)")
    print("Eventos sin pareja: solo interior evaluable; no son necesariamente errores.")
    print("Aviso: temporizadores ideales; fase derivada de ventanas; la rejilla continúa sin bombos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
