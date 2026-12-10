"""Visualizador serial de las ventanas de audio del ESP32."""

import argparse
import math
import queue
import re
import threading
import time
from array import array
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import BinaryIO

import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from matplotlib.figure import Figure
import numpy as np
import serial
from serial.tools import list_ports

BAUD = 115200
SAMPLES = 256
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
VALUES = {character: index for index, character in enumerate(ALPHABET)}
WINDOW_SECONDS = 5.0
UINT32 = 1 << 32
SAMPLE_RATE = 4000
BANDS = (
    ("Graves 62–250 Hz", 4, 16, "tab:red"),
)
HAMMING = np.hamming(SAMPLES)
FFT_SCALE = 2.0 / (SAMPLES * np.sum(HAMMING ** 2))


def band_levels(samples: tuple[int, ...]) -> tuple[float, ...]:
    signal = np.asarray(samples, dtype=float)
    spectrum = np.fft.rfft((signal - signal.mean()) * HAMMING)
    power = np.abs(spectrum) ** 2
    return tuple(
        float(np.sqrt(FFT_SCALE * np.sum(power[first:last])))
        for _, first, last, _ in BANDS
    )


class ScrollClock:
    """Advance the visible timeline smoothly without extrapolating indefinitely."""

    def __init__(self) -> None:
        self.end: float | None = None
        self.updated_at: float | None = None
        self.received_at: float | None = None
        self.latest: float | None = None

    def update(self, latest: float, now: float) -> float:
        if self.latest != latest:
            self.latest = latest
            self.received_at = now
        if self.end is None or self.updated_at is None:
            self.end = latest
        else:
            elapsed = max(0.0, now - self.updated_at)
            target = latest + min(max(0.0, now - self.received_at), 0.075)
            self.end = min(max(self.end, target), self.end + elapsed * 1.25)
        self.updated_at = now
        return self.end

    def reset(self) -> None:
        self.end = None
        self.updated_at = None
        self.received_at = None
        self.latest = None


@dataclass(frozen=True)
class TraceFrame:
    sequence: int
    first_us: int
    last_us: int
    device_dropped: int
    late_samples: int
    mode: str
    beat: bool
    rms: float
    noise: float
    onset: float
    threshold: float
    bass_share: float
    clipped: int
    samples: tuple[int, ...]


def parse_trace(line: str) -> TraceFrame:
    parts = line.strip().split()
    if len(parts) != 15 or parts[0] != "[TRACE1]":
        raise ValueError("trama TRACE1 incompleta")
    payload = parts[14]
    if len(payload) != SAMPLES * 2:
        raise ValueError("cantidad de muestras incorrecta")
    try:
        values = tuple(
            (VALUES[payload[i]] << 6) | VALUES[payload[i + 1]]
            for i in range(0, len(payload), 2)
        )
        sequence, first, last, dropped, late = (int(value) for value in parts[1:6])
        mode = parts[6]
        beat = int(parts[7])
        rms, noise, onset, threshold, bass = (float(value) for value in parts[8:13])
        clipped = int(parts[13])
    except (ValueError, KeyError) as error:
        raise ValueError("trama TRACE1 inválida") from error
    if (
        any(not 0 <= value < UINT32 for value in (sequence, first, last, dropped))
        or not 0 <= late <= SAMPLES
        or mode not in {"MUSIC", "MANUAL", "RAINBOW", "IDLE"}
        or beat not in (0, 1)
        or any(not math.isfinite(value) or value < 0 for value in (rms, noise, onset, threshold, bass))
        or bass > 1
        or not 0 <= clipped <= SAMPLES
        or (last - first) % UINT32 > 1_000_000
    ):
        raise ValueError("valores TRACE1 fuera de rango")
    return TraceFrame(
        sequence, first, last, dropped, late, mode, bool(beat),
        rms, noise, onset, threshold, bass, clipped, values,
    )


class TraceHistory:
    def __init__(self, complete: bool = False) -> None:
        def series(limit: int):
            return array("d") if complete else deque(maxlen=limit)

        self.wave_times = series(24000)
        self.wave_values = series(24000)
        self.times = series(500)
        self.rms = series(500)
        self.noise = series(500)
        self.onset = series(500)
        self.threshold = series(500)
        self.band_levels = [series(500) for _ in BANDS]
        self.beats = series(500)
        self.clips = series(500)
        self.gaps: list[tuple[float, float]] = []
        self.warnings: list[str] = []
        self.host_dropped = 0
        self.frames: list[TraceFrame] | None = [] if complete else None
        self.previous_us: int | None = None
        self.previous_sequence: int | None = None
        self.start_time = 0.0
        self.missing_frames = 0
        self.latest: TraceFrame | None = None

    def add(self, frame: TraceFrame, levels: tuple[float, ...] | None = None) -> None:
        elapsed = 0
        if self.previous_us is not None:
            elapsed = (frame.first_us - self.previous_us) % UINT32
            if elapsed >= UINT32 // 2:
                raise ValueError("reloj del ESP32 reiniciado o trama fuera de orden")
        if self.previous_sequence is not None:
            delta = (frame.sequence - self.previous_sequence) % UINT32
            if delta == 0 or delta >= UINT32 // 2:
                raise ValueError("secuencia reiniciada o trama fuera de orden")
            self.missing_frames += delta - 1
            if delta > 1:
                self.gaps.append((self.times[-1], self.start_time + elapsed / 1_000_000))
                self.times.append(math.nan)
                self.rms.append(math.nan)
                self.noise.append(math.nan)
                self.onset.append(math.nan)
                self.threshold.append(math.nan)
                for values in self.band_levels:
                    values.append(math.nan)
        self.start_time += elapsed / 1_000_000
        self.previous_us = frame.first_us
        self.previous_sequence = frame.sequence

        duration = ((frame.last_us - frame.first_us) % UINT32) / 1_000_000
        self.wave_times.append(math.nan)
        self.wave_values.append(math.nan)
        for index, sample in enumerate(frame.samples):
            self.wave_times.append(self.start_time + duration * index / (SAMPLES - 1))
            self.wave_values.append(sample)
        end_time = self.start_time + duration
        self.times.append(end_time)
        self.rms.append(frame.rms)
        self.noise.append(frame.noise)
        self.onset.append(frame.onset)
        self.threshold.append(frame.threshold)
        if levels is None:
            levels = band_levels(frame.samples)
        for values, level in zip(self.band_levels, levels):
            values.append(level)
        if frame.beat:
            self.beats.append(end_time)
        if frame.clipped:
            self.clips.append(end_time)
        self.latest = frame
        if self.frames is not None:
            self.frames.append(frame)


def save_capture(history: TraceHistory, path: Path | BinaryIO, label: str, real_bpm: float | None,
                 song_name: str = "") -> None:
    """Store raw windows and device measurements so the detector can be replayed offline."""
    frames = history.frames or []
    if not frames:
        raise ValueError("no hay ventanas que guardar")
    np.savez_compressed(
        path,
        label=label,
        song_name=song_name,
        real_bpm=np.nan if real_bpm is None else real_bpm,
        sample_rate=SAMPLE_RATE,
        sequence=np.array([f.sequence for f in frames], dtype=np.uint32),
        first_us=np.array([f.first_us for f in frames], dtype=np.uint32),
        last_us=np.array([f.last_us for f in frames], dtype=np.uint32),
        beat=np.array([f.beat for f in frames], dtype=bool),
        rms=np.array([f.rms for f in frames], dtype=np.float32),
        noise=np.array([f.noise for f in frames], dtype=np.float32),
        onset=np.array([f.onset for f in frames], dtype=np.float32),
        threshold=np.array([f.threshold for f in frames], dtype=np.float32),
        bass_share=np.array([f.bass_share for f in frames], dtype=np.float32),
        clipped=np.array([f.clipped for f in frames], dtype=np.uint16),
        late_samples=np.array([f.late_samples for f in frames], dtype=np.uint16),
        samples=np.array([f.samples for f in frames], dtype=np.uint16),
    )


def parse_capture_metadata(song_name: str, bpm_text: str) -> tuple[str, float | None]:
    name = song_name.strip()
    value = bpm_text.strip()
    if not value:
        return name, None
    try:
        bpm = float(value.replace(",", "."))
    except ValueError as error:
        raise ValueError("El BPM real debe ser un número entre 30 y 300, o quedar vacío.") from error
    if not math.isfinite(bpm) or not 30 <= bpm <= 300:
        raise ValueError("El BPM real debe ser un número entre 30 y 300, o quedar vacío.")
    return name, bpm


def capture_filename(timestamp: str, song_name: str, real_bpm: float | None) -> str:
    if not re.fullmatch(r"\d{8}_\d{6}_\d{6}", timestamp):
        raise ValueError("Fecha de captura no válida para el nombre del archivo.")
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in song_name)
    safe_name = safe_name.strip("_")[:80] or "sin_nombre"
    bpm = "sin_bpm" if real_bpm is None else f"{str(real_bpm).removesuffix('.0')}_BPM"
    return f"{timestamp}_{safe_name}_{bpm}.npz"


def update_capture_metadata(history: TraceHistory, path: Path, label: str,
                            song_name: str, real_bpm: float | None) -> Path:
    timestamp = path.name[:22]
    target = path.with_name(capture_filename(timestamp, song_name, real_bpm))
    if not path.is_file():
        raise FileNotFoundError(f"No se encuentra la captura original: {path}")
    candidate = target
    suffix = 1
    while True:
        try:
            file = candidate.open("xb")
            break
        except FileExistsError:
            candidate = target.with_name(f"{target.stem}_{suffix}{target.suffix}")
            suffix += 1
    try:
        with file:
            save_capture(history, file, label, real_bpm, song_name)
    except (OSError, ValueError):
        candidate.unlink(missing_ok=True)
        raise
    try:
        path.unlink()
    except OSError as error:
        raise OSError(f"Se guardó {candidate}, pero no se pudo retirar la copia anterior {path}: {error}") from error
    return candidate


@dataclass(frozen=True)
class DetectionInterval:
    start: float
    end: float
    crosses_gap: bool

    @property
    def seconds(self) -> float:
        return self.end - self.start


def detection_summary(history: TraceHistory) -> tuple[list[DetectionInterval], float | None]:
    beats = list(history.beats)
    intervals = [
        DetectionInterval(start, end, any(gap_start < end and gap_end > start
                                          for gap_start, gap_end in history.gaps))
        for start, end in zip(beats, beats[1:])
    ]
    valid = [item.seconds for item in intervals if not item.crosses_gap and item.seconds > 0]
    return intervals, 60.0 / median(valid) if valid else None


def estimate_tempo(beats, low: float = 70.0, high: float = 180.0) -> tuple[float, float] | None:
    """Return (BPM, strength 0-1) from the phase coherence of detections on a periodic grid."""
    times = np.asarray(beats, dtype=float)
    if times.size < 8 or times[-1] - times[0] < 4.0:
        return None
    times = times - times[0]

    def strength(bpm: float) -> float:
        return float(abs(np.mean(np.exp(2j * np.pi * times * bpm / 60.0))))

    coarse = np.arange(low, high + 0.05, 0.1)
    scores = np.fromiter((strength(bpm) for bpm in coarse), dtype=float, count=coarse.size)
    best = float(coarse[int(np.argmax(scores))])
    fine = np.arange(best - 0.2, best + 0.2001, 0.01)
    fine_scores = np.fromiter((strength(bpm) for bpm in fine), dtype=float, count=fine.size)
    index = int(np.argmax(fine_scores))
    return float(fine[index]), float(fine_scores[index])


def select_port(requested: str | None) -> str:
    if requested:
        return requested
    ports = list(list_ports.comports())
    if len(ports) == 1:
        return ports[0].device
    available = ", ".join(port.device for port in ports) or "ninguno"
    raise ValueError(f"Indica el puerto con --port. Puertos detectados: {available}")


class SerialLineReader:
    def __init__(self, connection: serial.Serial) -> None:
        self.connection = connection
        self.pending = bytearray()

    def read_line(self) -> str:
        self.pending.extend(self.connection.read_until(b"\n", 2048))
        if len(self.pending) > 2048:
            self.pending.clear()
            raise ValueError("línea serie demasiado larga")
        if not self.pending.endswith(b"\n"):
            return ""
        line = self.pending.decode("ascii", errors="replace")
        self.pending.clear()
        return line


def start_trace(connection: serial.Serial, reader: SerialLineReader) -> TraceFrame:
    time.sleep(2)
    connection.reset_input_buffer()
    connection.write(b"TRACE 1\n")
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        line = reader.read_line()
        if line.startswith("[TRACE1]"):
            return parse_trace(line)
    raise RuntimeError(
        "No llegaron datos TRACE1. Comprueba el puerto y carga el firmware "
        "que incluye el comando TRACE; cierra otros monitores serie."
    )


def run_visualizer(reader: SerialLineReader, first: TraceFrame) -> TraceHistory:
    frames: queue.Queue[TraceFrame] = queue.Queue(maxsize=256)
    messages: queue.Queue[str] = queue.Queue()
    stopped = threading.Event()
    host_dropped = [0]
    history = TraceHistory()
    first_levels = band_levels(first.samples)
    history.add(first, first_levels)
    complete_history = TraceHistory(complete=True)
    complete_history.add(first, first_levels)

    def consume_frames() -> None:
        while True:
            try:
                frame = frames.get_nowait()
            except queue.Empty:
                break
            try:
                levels = band_levels(frame.samples)
                history.add(frame, levels)
                complete_history.add(frame, levels)
            except ValueError as error:
                last_error[0] = str(error)

    def read_frames() -> None:
        try:
            while not stopped.is_set():
                try:
                    line = reader.read_line()
                except ValueError as error:
                    messages.put(f"Datos serie inválidos: {error}")
                    continue
                if not line.startswith("[TRACE1]"):
                    continue
                try:
                    frame = parse_trace(line)
                except ValueError as error:
                    messages.put(f"Trama inválida: {error}")
                    continue
                try:
                    frames.put_nowait(frame)
                except queue.Full:
                    host_dropped[0] += 1
        except (serial.SerialException, OSError) as error:
            messages.put(f"Conexión serie interrumpida: {error}")

    thread = threading.Thread(target=read_frames, daemon=True)
    thread.start()
    fig, axes = plt.subplots(4, 1, sharex=True, figsize=(12, 10))
    fig.canvas.manager.set_window_title("Music LED - Visualizador de audio")
    wave, = axes[0].plot([], [], linewidth=0.7, color="tab:blue")
    rms_line, = axes[1].plot([], [], label="RMS", color="tab:orange")
    noise_line, = axes[1].plot([], [], label="Ruido estimado", color="tab:gray")
    gate_line, = axes[1].plot([], [], label="Umbral de actividad", linestyle="--", color="tab:red")
    onset_line, = axes[2].plot([], [], label="Ataque de graves", color="tab:purple")
    threshold_line, = axes[2].plot([], [], label="Umbral de ataque", linestyle="--", color="tab:red")
    band_lines = [
        axes[3].plot([], [], label=label, color=color, linewidth=1.2)[0]
        for label, _, _, color in BANDS
    ]
    beat_marks = [ax.scatter([], [], marker="|", color="limegreen", s=150,
                             transform=ax.get_xaxis_transform(), label="Detección") for ax in axes]
    clipped_marks = axes[0].scatter([], [], marker="x", color="red", s=20,
                                    transform=axes[0].get_xaxis_transform(), label="Posible saturación")
    axes[0].set_ylabel("ADC (0–4095)")
    axes[0].set_ylim(-100, 4195)
    axes[1].set_ylabel("RMS (ADC)")
    axes[2].set_ylabel("Ataque graves")
    axes[3].set_ylabel("Graves\n(ADC RMS)")
    axes[3].set_xlabel("Segundos respecto al presente")
    for ax in axes:
        ax.grid(True, alpha=0.3)
        ax.legend(loc="upper right", fontsize=8)
    axes[-1].set_xlim(-WINDOW_SECONDS, 0)
    for ax in axes[1:]:
        ax.set_ylim(0, 800)
    fig.suptitle("Music LED — audio y detección")
    status = axes[0].text(
        0.01, 0.03, "Esperando datos...", transform=axes[0].transAxes,
        fontsize=8, verticalalignment="bottom",
        bbox={"facecolor": "white", "alpha": 0.8, "edgecolor": "none"},
    )
    artists = [wave, rms_line, noise_line, gate_line, onset_line, threshold_line,
               *band_lines, *beat_marks, clipped_marks, status]
    paused = [False]
    last_error = [""]
    scroll = ScrollClock()
    last_scale_update = [0.0]

    def update(_frame: int):
        consume_frames()
        while not messages.empty():
            last_error[0] = messages.get_nowait()
        if paused[0] or history.latest is None:
            return artists
        latest = history.latest
        now = time.monotonic()
        end = scroll.update(history.times[-1], now)
        start = end - WINDOW_SECONDS
        wave_times = np.asarray(history.wave_times)
        wave_values = np.asarray(history.wave_values)
        visible = np.isnan(wave_times) | ((wave_times >= start) & (wave_times <= end))
        wave.set_data(wave_times[visible] - end, wave_values[visible])
        times = np.asarray(history.times) - end
        rms_line.set_data(times, history.rms)
        noise_line.set_data(times, history.noise)
        gate_line.set_data(times, [
            max(8.0, value * 1.5) if math.isfinite(value) else math.nan
            for value in history.noise
        ])
        onset_line.set_data(times, history.onset)
        threshold_line.set_data(times, history.threshold)
        for line, values in zip(band_lines, history.band_levels):
            line.set_data(times, values)
        for marks in beat_marks:
            marks.set_offsets([(t - end, 0.95) for t in history.beats if start <= t <= end]
                              or [[math.nan, math.nan]])
        clipped_marks.set_offsets([(t - end, 0.85) for t in history.clips if start <= t <= end]
                                  or [[math.nan, math.nan]])
        if now - last_scale_update[0] >= 2.0:
            last_scale_update[0] = now
            visible_frames = np.isfinite(times) & (times >= -WINDOW_SECONDS) & (times <= 0)
            changed = False
            for ax, lines in ((axes[1], (rms_line, noise_line, gate_line)),
                              (axes[2], (onset_line, threshold_line)),
                              (axes[3], band_lines)):
                data = np.concatenate([np.asarray(line.get_ydata())[visible_frames] for line in lines])
                data = data[np.isfinite(data)]
                if data.size:
                    maximum = float(np.max(data))
                    current = ax.get_ylim()[1]
                    if maximum > current * 0.9 or maximum < current * 0.25:
                        ax.set_ylim(0, max(10.0, maximum * 1.25))
                        changed = True
            if changed:
                fig.canvas.draw()
        status.set_text(
            f"{latest.mode} | proporción graves: {latest.bass_share:.2f}"
            f" | recortes: {latest.clipped}/256 | tardías: {latest.late_samples}/256\n"
            f"Omitidas ESP32: {latest.device_dropped} | perdidas: {history.missing_frames}"
            f" | cola PC: {host_dropped[0]}"
            + (f"\n{last_error[0]}" if last_error[0] else "")
        )
        return artists

    def on_key(event) -> None:
        if event.key == "p":
            paused[0] = not paused[0]
            if not paused[0]:
                scroll.reset()
                axes[-1].set_xlim(-WINDOW_SECONDS, 0)
                fig.canvas.draw()
            print("Gráfico en pausa" if paused[0] else "Gráfico reanudado")

    fig.canvas.mpl_connect("key_press_event", on_key)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    animation = FuncAnimation(fig, update, interval=33, blit=True, cache_frame_data=False)
    try:
        plt.show()
    finally:
        stopped.set()
        thread.join(timeout=1)
        if thread.is_alive():
            raise RuntimeError("No se pudo detener el lector serie")
        consume_frames()
        while not messages.empty():
            last_error[0] = messages.get_nowait()
        if last_error[0]:
            print(f"Aviso de captura: {last_error[0]}")
            complete_history.warnings.append(last_error[0])
        if host_dropped[0]:
            print(f"Aviso: {host_dropped[0]} ventanas omitidas por la cola del PC.")
        complete_history.host_dropped = host_dropped[0]
        del animation
    return complete_history


def build_summary_figure(history: TraceHistory) -> Figure:
    fig = Figure(figsize=(12, 9), constrained_layout=True)
    axes = fig.subplots(4, 1, sharex=True)
    axes[0].plot(history.wave_times, history.wave_values, color="tab:blue", linewidth=0.5)
    axes[0].set_ylabel("ADC (0–4095)")
    axes[0].set_ylim(-100, 4195)
    axes[1].plot(history.times, history.rms, color="tab:orange", label="RMS")
    axes[1].plot(history.times, history.noise, color="tab:gray", label="Ruido estimado")
    axes[1].plot(history.times, [max(8.0, value * 1.5) if math.isfinite(value) else math.nan
                                for value in history.noise],
                 color="tab:red", linestyle="--", label="Umbral de actividad")
    axes[1].set_ylabel("RMS (ADC)")
    axes[2].plot(history.times, history.onset, color="tab:purple", label="Ataque de graves")
    axes[2].plot(history.times, history.threshold, color="tab:red", linestyle="--", label="Umbral")
    axes[2].set_ylabel("Ataque graves")
    axes[3].plot(history.times, history.band_levels[0], color="tab:red", label=BANDS[0][0])
    axes[3].set_ylabel("Graves\n(ADC RMS)")
    axes[3].set_xlabel("Segundos desde el inicio de la captura")

    for ax in axes:
        ax.grid(True, alpha=0.3)
        ax.vlines(history.beats, 0, 1, transform=ax.get_xaxis_transform(),
                  color="limegreen", alpha=0.55, linewidth=0.8, label="Detección")
        ax.legend(loc="upper right", fontsize=8)
    for index, timestamp in enumerate(history.beats):
        axes[3].annotate(
            f"{timestamp:.2f}", (timestamp, 1), xycoords=axes[3].get_xaxis_transform(),
            xytext=(0, 2 + (index % 2) * 10), textcoords="offset points",
            rotation=90, fontsize=6, color="darkgreen", ha="center",
        )
    if history.clips:
        axes[0].scatter(history.clips, [0.85] * len(history.clips), marker="x",
                        color="red", s=20, transform=axes[0].get_xaxis_transform(),
                        label="Posible saturación")
        axes[0].legend(loc="upper right", fontsize=8)
    if history.times:
        axes[-1].set_xlim(0, max(0.1, history.times[-1]))
    return fig


def show_summary(history: TraceHistory, capture_path: Path | None = None,
                 label: str = "captura", real_bpm: float | None = None) -> None:
    import tkinter as tk
    from tkinter import messagebox, scrolledtext, ttk
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk

    intervals, bpm = detection_summary(history)
    root = tk.Tk()
    root.title("Music LED - Resumen de captura")
    root.geometry("1500x900")
    plot_panel = ttk.Frame(root)
    plot_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    report_panel = ttk.Frame(root, padding=8, width=350)
    report_panel.pack(side=tk.RIGHT, fill=tk.Y)
    report_panel.pack_propagate(False)

    fig = build_summary_figure(history)
    canvas = FigureCanvasTkAgg(fig, master=plot_panel)
    toolbar = NavigationToolbar2Tk(canvas, plot_panel)
    toolbar.update()
    canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
    canvas.draw()

    tempo = estimate_tempo(history.beats)
    if tempo is None:
        bpm_text = "No disponible (faltan detecciones)"
    else:
        quality = "alta" if tempo[1] >= 0.6 else "media" if tempo[1] >= 0.35 else "baja"
        bpm_text = f"{tempo[0]:.1f} (confianza {quality}, {tempo[1]:.2f})"
    median_text = f"{bpm:.1f}" if bpm is not None else "no disponible"
    ttk.Label(report_panel, text=f"BPM estimado: {bpm_text}",
              font=("Segoe UI", 13, "bold")).pack(anchor="w")
    device_dropped = history.latest.device_dropped if history.latest else 0
    warning_text = ""
    if history.missing_frames or history.host_dropped or device_dropped or history.warnings:
        warning_text = "\nAVISO: captura incompleta; pueden faltar detecciones.\n"
        warning_text += "\n".join(history.warnings)
    ttk.Label(
        report_panel,
        text=f"Detecciones: {len(history.beats)}\n"
             f"Saltos de secuencia: {history.missing_frames}\n"
             f"Omitidas ESP32: {device_dropped} | cola PC: {history.host_dropped}\n"
             f"BPM por mediana de intervalos: {median_text}\n"
             "BPM estimado: busca el tempo (70–180) con el que mejor encajan todas las "
             "detecciones; no es necesariamente el ritmo real."
             + warning_text,
        wraplength=320, justify=tk.LEFT,
    ).pack(anchor="w", pady=8)
    text = scrolledtext.ScrolledText(report_panel, wrap=tk.WORD, width=38)
    text.pack(fill=tk.BOTH, expand=True)
    if not history.beats:
        text.insert(tk.END, "No se registraron detecciones.\n")
    elif not intervals:
        text.insert(tk.END, f"Primera detección: {history.beats[0]:.3f} s\n"
                            "Se necesitan al menos dos detecciones para calcular un intervalo.\n")
    else:
        text.insert(tk.END, f"Primera detección: {history.beats[0]:.3f} s\n\n")
        for index, interval in enumerate(intervals, 1):
            warning = "  [datos perdidos: excluido del BPM]" if interval.crosses_gap else ""
            text.insert(tk.END, f"{index}. {interval.start:.3f} → {interval.end:.3f} s\n"
                                f"    Diferencia: {interval.seconds:.3f} s{warning}\n")
    text.configure(state=tk.DISABLED)

    def close_summary() -> None:
        if capture_path is None:
            root.destroy()
            return

        dialog = tk.Toplevel(root)
        dialog.title("Datos de la captura")
        dialog.transient(root)
        dialog.grab_set()
        dialog.resizable(False, False)
        content = ttk.Frame(dialog, padding=12)
        content.pack(fill=tk.BOTH, expand=True)
        ttk.Label(content, text="Identifica la canción de esta captura. "
                  "El BPM real no afecta al BPM estimado.", wraplength=380).grid(
                      row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
        ttk.Label(content, text="Nombre de la canción:").grid(row=1, column=0, sticky="w")
        name_entry = ttk.Entry(content, width=35)
        name_entry.grid(row=1, column=1, pady=4)
        ttk.Label(content, text="BPM real (opcional):").grid(row=2, column=0, sticky="w")
        bpm_entry = ttk.Entry(content, width=35)
        bpm_entry.grid(row=2, column=1, pady=4)
        if real_bpm is not None:
            bpm_entry.insert(0, str(real_bpm))
        ttk.Label(content, text="Para silencio u otro sonido puedes indicarlo como nombre. "
                  "Deja el BPM vacío si no lo conoces.", wraplength=380).grid(
                      row=3, column=0, columnspan=2, sticky="w", pady=6)

        def finish() -> None:
            try:
                song_name, bpm_value = parse_capture_metadata(name_entry.get(), bpm_entry.get())
                final_path = update_capture_metadata(history, capture_path, label, song_name, bpm_value)
            except (ValueError, OSError) as error:
                messagebox.showerror("No se pudo guardar", str(error), parent=dialog)
                return
            print(f"Datos guardados: {final_path.resolve()}")
            dialog.destroy()
            root.destroy()

        buttons = ttk.Frame(content)
        buttons.grid(row=4, column=0, columnspan=2, sticky="e", pady=(8, 0))
        ttk.Button(buttons, text="Volver al resumen", command=dialog.destroy).pack(side=tk.LEFT, padx=4)
        ttk.Button(buttons, text="Guardar y cerrar", command=finish).pack(side=tk.LEFT)
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        name_entry.focus_set()

    root.protocol("WM_DELETE_WINDOW", close_summary)
    root.mainloop()


def main() -> int:
    parser = argparse.ArgumentParser(description="Visualizar audio y detecciones del ESP32 por USB.")
    parser.add_argument("--port", help="Puerto serie, por ejemplo COM3; automático si hay uno solo")
    parser.add_argument("--label", default="captura", help="Nombre de la toma, p. ej. cancion_vol_medio")
    parser.add_argument("--bpm", type=float, help="BPM real conocido de la canción")
    parser.add_argument("--save-dir", default="capturas", help="Carpeta donde guardar la captura (.npz)")
    parser.add_argument("--no-save", action="store_true", help="No guardar la captura")
    args = parser.parse_args()
    if args.bpm is not None and not 30 <= args.bpm <= 300:
        parser.error("--bpm debe estar entre 30 y 300")
    try:
        port = select_port(args.port)
        history = None
        with serial.Serial(port, BAUD, timeout=0.2, write_timeout=1) as connection:
            try:
                reader = SerialLineReader(connection)
                first = start_trace(connection, reader)
                print("Conectado. P pausa/reanuda el gráfico; cierra la ventana para salir.")
                print("El modo se selecciona con la app o por consola antes de abrir el visualizador.")
                history = run_visualizer(reader, first)
            finally:
                try:
                    connection.write(b"TRACE 0\n")
                except (serial.SerialException, OSError) as error:
                    message = f"No se pudo detener TRACE: {error}"
                    print(f"Aviso: {message}")
                    if history is not None:
                        history.warnings.append(message)
        target = None
        if not args.no_save:
            folder = Path(args.save_dir)
            folder.mkdir(parents=True, exist_ok=True)
            safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in args.label)
            target = folder / f"{datetime.now():%Y%m%d_%H%M%S_%f}_{safe}.npz"
            try:
                with target.open("xb") as file:
                    save_capture(history, file, args.label, args.bpm)
                print(f"Captura guardada: {target.resolve()}")
            except (ValueError, OSError) as error:
                raise RuntimeError(f"No se pudo guardar la captura: {error}") from error
        if args.no_save:
            show_summary(history)
        else:
            show_summary(history, target, args.label, args.bpm)
        return 0
    except (ValueError, RuntimeError, serial.SerialException, OSError) as error:
        print(f"Error: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
