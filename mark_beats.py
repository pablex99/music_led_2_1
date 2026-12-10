"""Marcado manual independiente de bombos en un fragmento WAV."""

import argparse
import hashlib
import io
import json
import math
import tempfile
import time
import wave
from pathlib import Path

import numpy as np


def load_audio(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as audio:
        rate = audio.getframerate()
        if audio.getnchannels() != 1 or audio.getsampwidth() != 2 or rate <= 0:
            raise ValueError("Se necesita un WAV mono de 16 bits.")
        values = np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2").copy()
    if not values.size:
        raise ValueError("El archivo de audio está vacío.")
    return values, rate


def wav_bytes(samples: np.ndarray, rate: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes(samples.astype("<i2", copy=False).tobytes())
    return buffer.getvalue()


def make_reference(capture: Path, audio: Path, offset: float, duration: float,
                   markers: list[float]) -> dict:
    if not math.isfinite(offset) or offset < 0 or not math.isfinite(duration) or duration <= 0:
        raise ValueError("El inicio y la duración deben ser valores válidos.")
    if any(not math.isfinite(t) or not 0 <= t < duration for t in markers):
        raise ValueError("Hay marcas fuera del fragmento.")
    if any(a >= b for a, b in zip(markers, markers[1:])):
        raise ValueError("Las marcas deben estar ordenadas y no repetidas.")
    return {
        "version": 1,
        "capture_name": capture.name,
        "capture_sha256": hashlib.sha256(capture.read_bytes()).hexdigest(),
        "audio_name": audio.name,
        "audio_sha256": hashlib.sha256(audio.read_bytes()).hexdigest(),
        "capture_start_seconds": offset,
        "capture_end_seconds": offset + duration,
        "beat_times_seconds": [offset + t for t in markers],
        "method": "manual_blind_from_reconstructed_audio",
        "limitations": "Muestras discontinuas; huecos como silencio; marcas manuales aproximadas.",
    }


def mark_audio(capture: Path, audio: Path, offset: float, destination: Path) -> None:
    import tkinter as tk
    import winsound
    from tkinter import messagebox, ttk
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure

    samples, rate = load_audio(audio)
    duration = len(samples) / rate
    make_reference(capture, audio, offset, duration, [])
    root = tk.Tk()
    root.title("Marcado manual de bombos")
    root.geometry("1150x640")
    frame = ttk.Frame(root, padding=8)
    frame.pack(fill=tk.BOTH, expand=True)
    ttk.Label(
        frame,
        text="Escucha cada tramo. Clic izquierdo: marcar un bombo; clic derecho cerca de una marca: borrarla.\n"
             "Marca solo golpes que escuches, sin completar por BPM. El cursor de reproducción es aproximado.",
        justify=tk.LEFT,
    ).pack(anchor="w")
    fig = Figure(figsize=(10, 4))
    ax = fig.subplots()
    canvas = FigureCanvasTkAgg(fig, master=frame)
    canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
    controls = ttk.Frame(frame)
    controls.pack(fill=tk.X)
    status = tk.StringVar()
    ttk.Label(frame, textvariable=status).pack(anchor="w", pady=6)
    markers: list[float] = []
    start = [0.0]
    playing = [False]
    play_start = [0.0]
    segment = 4.0
    cursor = [None]
    temporary = tempfile.TemporaryDirectory(prefix="music_led_beat_")
    playback_path = Path(temporary.name) / "segment.wav"

    def redraw() -> None:
        ax.clear()
        finish = min(duration, start[0] + segment)
        first, last = int(start[0] * rate), min(len(samples), int(finish * rate))
        times = np.arange(first, last) / rate
        ax.plot(times, samples[first:last], linewidth=0.5, color="tab:blue")
        for marker in markers:
            if start[0] <= marker < finish:
                ax.axvline(marker, color="red")
                ax.text(marker, 0.96, f"{marker:.2f}", rotation=90, color="red",
                        transform=ax.get_xaxis_transform(), va="top", fontsize=8)
        cursor[0] = ax.axvline(start[0], color="green", alpha=0.7)
        ax.set_xlim(start[0], finish)
        ax.set_ylim(-32768, 32767)
        ax.set_xlabel("Segundos desde el inicio del fragmento WAV")
        ax.grid(True, alpha=0.3)
        status.set(f"Tramo {start[0]:.1f}–{finish:.1f} s del WAV | "
                   f"Marcas: {len(markers)} | Captura: {offset + start[0]:.1f}–{offset + finish:.1f} s")
        fig.tight_layout()
        canvas.draw_idle()

    def stop() -> None:
        winsound.PlaySound(None, winsound.SND_PURGE)
        playing[0] = False

    def tick() -> None:
        if not playing[0]:
            return
        position = start[0] + time.monotonic() - play_start[0]
        if position >= min(duration, start[0] + segment):
            playing[0] = False
            return
        cursor[0].set_xdata([position, position])
        canvas.draw_idle()
        root.after(30, tick)

    def play() -> None:
        stop()
        first, last = int(start[0] * rate), min(len(samples), int((start[0] + segment) * rate))
        try:
            playback_path.write_bytes(wav_bytes(samples[first:last], rate))
            winsound.PlaySound(str(playback_path),
                               winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except (OSError, RuntimeError) as error:
            messagebox.showerror("Error de reproducción", str(error), parent=root)
            return
        playing[0] = True
        play_start[0] = time.monotonic()
        tick()

    def move(step: int) -> None:
        stop()
        last_start = max(0.0, math.ceil(duration / segment - 1) * segment)
        start[0] = min(last_start, max(0.0, start[0] + step * segment))
        redraw()

    def click(event) -> None:
        if event.inaxes != ax or event.xdata is None:
            return
        value = float(event.xdata)
        if not 0 <= value < duration:
            return
        if event.button == 1 and not any(abs(t - value) < 0.04 for t in markers):
            markers.append(value)
            markers.sort()
        elif event.button == 3 and markers:
            nearest = min(markers, key=lambda t: abs(t - value))
            if abs(nearest - value) <= 0.15:
                markers.remove(nearest)
        redraw()

    def save() -> None:
        if not messagebox.askyesno(
            "Confirmar referencia",
            f"¿Revisaste todo el fragmento y marcaste todos los bombos?\n"
            f"Se guardarán {len(markers)} marcas. Si tienes dudas, vuelve al resumen "
            "y comunícalo antes de usarlo como referencia.",
            parent=root,
        ):
            return
        try:
            reference = make_reference(capture, audio, offset, duration, markers)
            with destination.open("x", encoding="utf-8") as file:
                json.dump(reference, file, ensure_ascii=False, indent=2)
                file.write("\n")
        except (OSError, ValueError) as error:
            messagebox.showerror("No se pudo guardar", str(error), parent=root)
            return
        stop()
        messagebox.showinfo("Referencia guardada", str(destination.resolve()), parent=root)
        root.destroy()

    def close() -> None:
        if messagebox.askyesno("Cerrar", "¿Salir sin guardar las marcas?", parent=root):
            stop()
            root.destroy()

    for label, action in (("◀ Anterior", lambda: move(-1)), ("▶ Reproducir tramo", play),
                          ("Detener", stop), ("Siguiente ▶", lambda: move(1)),
                          ("Guardar referencia", save)):
        ttk.Button(controls, text=label, command=action).pack(side=tk.LEFT, padx=4)
    canvas.mpl_connect("button_press_event", click)
    root.protocol("WM_DELETE_WINDOW", close)
    redraw()
    root.update_idletasks()
    print("Marcador listo.", flush=True)
    try:
        root.mainloop()
    finally:
        stop()
        temporary.cleanup()


def main() -> int:
    parser = argparse.ArgumentParser(description="Marcar bombos sin mostrar detecciones del firmware.")
    parser.add_argument("capture", type=Path)
    parser.add_argument("audio", type=Path)
    parser.add_argument("--offset", type=float, required=True, help="Inicio del WAV en segundos de la captura")
    parser.add_argument("--output", type=Path, required=True, help="Referencia JSON nueva")
    args = parser.parse_args()
    try:
        mark_audio(args.capture, args.audio, args.offset, args.output)
    except (OSError, ValueError, wave.Error) as error:
        print(f"Error: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
