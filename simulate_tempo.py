"""Simulación causal de seguimiento de tempo sobre capturas TRACE guardadas."""

import argparse
import csv
import math
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from visualize_audio import UINT32, estimate_tempo

HISTORY_SECONDS = 12.0
UPDATE_SECONDS = 1.0
UNLOCK_SECONDS = 1.8
ALIGN_SECONDS = 0.075
LOCK_STRENGTH = 0.60
KEEP_STRENGTH = 0.40
MISMATCH_WINDOW = 5
MISMATCH_LIMIT = 4
MISMATCH_SECONDS = 3.0


@dataclass(frozen=True)
class Decision:
    locked: bool
    bpm: float | None
    strength: float | None
    phase_error: float | None
    candidate: bool
    phase: float | None = None


class TempoTracker:
    """Experimental causal grid; it never creates predicted detections."""

    def __init__(self, retain_history: bool = True, detect_mismatch: bool = True) -> None:
        self.retain_history = retain_history
        self.detect_mismatch = detect_mismatch
        self.reset()

    def reset(self) -> None:
        self.beats: deque[float] = deque()
        self.bpm: float | None = None
        self.strength: float | None = None
        self.phase: float | None = None
        self.last_update: float | None = None
        self.last_time: float | None = None
        self.alignment: deque[tuple[float, bool]] = deque(maxlen=MISMATCH_WINDOW)

    def process(self, timestamp: float, beat: bool, gap: bool = False) -> Decision:
        if not math.isfinite(timestamp) or (self.last_time is not None and timestamp <= self.last_time):
            raise ValueError("Tiempos de ventanas inválidos o fuera de orden")
        if gap:
            self.reset()
        elif self.beats and timestamp - self.beats[-1] > UNLOCK_SECONDS:
            if self.retain_history:
                self.bpm = self.strength = self.phase = None
                self.alignment.clear()
            else:
                self.reset()
        self.last_time = timestamp
        while self.beats and timestamp - self.beats[0] > HISTORY_SECONDS:
            self.beats.popleft()

        locked = self.bpm is not None
        error = None
        if locked and beat:
            assert self.bpm is not None and self.phase is not None
            period = 60.0 / self.bpm
            error = (timestamp - self.phase + period / 2) % period - period / 2
            if self.detect_mismatch:
                while self.alignment and timestamp - self.alignment[0][0] > MISMATCH_SECONDS:
                    self.alignment.popleft()
                self.alignment.append((timestamp, abs(error) > ALIGN_SECONDS))
                if (len(self.alignment) == MISMATCH_WINDOW
                        and sum(mismatch for _, mismatch in self.alignment) >= MISMATCH_LIMIT):
                    recent = [t for t, _ in self.alignment if t != timestamp]
                    self.reset()
                    self.beats.extend(recent)
                    self.last_time = timestamp
                    locked = False
                    error = None
        candidate = beat and (not locked or (error is not None and abs(error) <= ALIGN_SECONDS))
        decision = Decision(locked, self.bpm, self.strength, error, candidate, self.phase)

        if beat:
            self.beats.append(timestamp)
        if ((beat or not self.retain_history)
                and (self.last_update is None or timestamp - self.last_update >= UPDATE_SECONDS)):
            self.last_update = timestamp
            estimate = estimate_tempo(self.beats)
            minimum = KEEP_STRENGTH if locked else LOCK_STRENGTH
            if estimate is not None and estimate[1] >= minimum:
                bpm, strength = estimate
                period = 60.0 / bpm
                anchor = self.beats[-1]
                phases = np.exp(2j * np.pi * (np.asarray(self.beats) - anchor) / period)
                self.phase = anchor + float(np.angle(np.mean(phases))) * period / (2 * np.pi)
                self.bpm, self.strength = bpm, strength
            else:
                self.bpm = self.strength = self.phase = None
                self.alignment.clear()
        return decision


def simulate_capture(path: Path, retain_history: bool = True,
                     detect_mismatch: bool = True) -> tuple[list[dict], dict]:
    with np.load(path, allow_pickle=False) as data:
        required = ("sequence", "first_us", "last_us", "beat", "rms", "clipped")
        missing = [key for key in required if key not in data.files]
        if missing:
            raise ValueError(f"{path.name}: faltan campos: {', '.join(missing)}")
        seq, first, last = (np.asarray(data[key], dtype=np.int64) for key in required[:3])
        beats = np.asarray(data["beat"], dtype=bool)
        rms = np.asarray(data["rms"], dtype=float)
        clipped = np.asarray(data["clipped"])
        count = len(seq)
        if count == 0 or any(a.ndim != 1 or len(a) != count for a in (seq, first, last, beats, rms, clipped)):
            raise ValueError(f"{path.name}: longitudes de ventanas inconsistentes o vacías")
        if np.any(~np.isfinite(rms)) or np.any(rms < 0):
            raise ValueError(f"{path.name}: RMS inválido")
        if any(np.any((a < 0) | (a >= UINT32)) for a in (seq, first, last)):
            raise ValueError(f"{path.name}: reloj o secuencia fuera de rango")
        sequence_delta = np.diff(seq) % UINT32
        clock_delta = np.diff(first) % UINT32
        durations = (last - first) % UINT32
        if (np.any(sequence_delta == 0) or np.any(sequence_delta >= UINT32 // 2)
                or np.any(clock_delta >= UINT32 // 2) or np.any(durations > 1_000_000)):
            raise ValueError(f"{path.name}: secuencia o reloj reiniciado o fuera de orden")
        times = (np.r_[0, np.cumsum(clock_delta)] + durations) / 1_000_000
        if np.any(np.diff(times) <= 0):
            raise ValueError(f"{path.name}: tiempos de fin fuera de orden")
        song = str(data["song_name"]) if "song_name" in data.files else ""
        reference = float(data["real_bpm"]) if "real_bpm" in data.files else math.nan

    tracker = TempoTracker(retain_history=retain_history, detect_mismatch=detect_mismatch)
    rows = []
    for i, timestamp in enumerate(times):
        gap = i > 0 and sequence_delta[i - 1] > 1
        decision = tracker.process(float(timestamp), bool(beats[i]), bool(gap))
        rows.append({
            "segundos": float(timestamp), "secuencia": int(seq[i]), "salto": bool(gap),
            "rms": float(rms[i]), "recortadas": int(clipped[i]), "deteccion_original": bool(beats[i]),
            "enganche": decision.locked, "bpm": decision.bpm, "coherencia": decision.strength,
            "fase": decision.phase, "error_fase_segundos": decision.phase_error,
            "candidato": decision.candidate,
        })
    locked_beats = [row for row in rows if row["deteccion_original"] and row["enganche"]]
    locked_bpms = [row["bpm"] for row in rows if row["enganche"]]
    return rows, {
        "archivo": path.name, "cancion": song, "bpm_referencia": reference,
        "duracion": float(times[-1]), "ventanas": count,
        "perdidas": int(np.sum(sequence_delta - 1)), "recortadas": int(np.count_nonzero(clipped)),
        "originales": int(np.count_nonzero(beats)), "ventanas_enganchadas": sum(row["enganche"] for row in rows),
        "originales_en_enganche": len(locked_beats),
        "fuera_rejilla": sum(not row["candidato"] for row in locked_beats),
        "candidatos": sum(row["candidato"] for row in rows),
        "primer_enganche": next((row["segundos"] for row in rows if row["enganche"]), None),
        "bpm_mediano": float(np.median(locked_bpms)) if locked_bpms else None,
        "dentro_1_bpm": sum(abs(bpm - reference) <= 1 for bpm in locked_bpms)
        if math.isfinite(reference) else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Simular seguimiento causal de tempo sin controlar las luces.")
    parser.add_argument("captures", nargs="+", type=Path, help="Archivos de captura .npz")
    parser.add_argument("--csv", type=Path, help="Guardar detalle por ventana; requiere un solo archivo")
    parser.add_argument("--tracker", choices=("actual", "estable", "anterior"), default="actual",
                        help="Versión de seguimiento para comparar (predeterminada: actual)")
    args = parser.parse_args()
    if args.csv and len(args.captures) != 1:
        parser.error("--csv requiere exactamente una captura")
    try:
        for path in args.captures:
            rows, summary = simulate_capture(path, retain_history=args.tracker != "anterior",
                                             detect_mismatch=args.tracker == "actual")
            print(f"\n{summary['archivo']} | {summary['cancion'] or 'sin nombre'} | {args.tracker}")
            print(f"Duración: {summary['duracion']:.1f} s | ventanas: {summary['ventanas']} | "
                  f"perdidas: {summary['perdidas']} | con posible recorte: {summary['recortadas']}")
            print(f"Detecciones originales: {summary['originales']} | candidatas: {summary['candidatos']} | "
                  f"fuera de rejilla durante enganche: {summary['fuera_rejilla']} "
                  f"de {summary['originales_en_enganche']}")
            print(f"Ventanas con enganche previo: {summary['ventanas_enganchadas']} de {summary['ventanas']}")
            if summary["primer_enganche"] is not None:
                print(f"Primer enganche: {summary['primer_enganche']:.2f} s | "
                      f"BPM mediano durante enganche: {summary['bpm_mediano']:.2f}")
            if summary["dentro_1_bpm"] is not None:
                print(f"Ventanas enganchadas dentro de ±1 BPM de la referencia: "
                      f"{summary['dentro_1_bpm']} de {summary['ventanas_enganchadas']}")
            if args.csv:
                with args.csv.open("x", encoding="utf-8-sig", newline="") as output:
                    writer = csv.DictWriter(output, fieldnames=rows[0].keys())
                    writer.writeheader()
                    writer.writerows(rows)
                print(f"Detalle guardado: {args.csv.resolve()}")
        return 0
    except (OSError, ValueError, KeyError) as error:
        print(f"Error: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
