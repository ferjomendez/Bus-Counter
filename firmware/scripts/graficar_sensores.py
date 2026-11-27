"""Grafica en tiempo real las distancias de los sensores A y B leidas por USB.

Sirve para ubicar los sensores: cada uno debe quedar sobre su linea "base"
con la puerta vacia y cruzar su linea "umbral" solo cuando algo pasa.

Uso (desde la carpeta del proyecto, con el monitor serie cerrado):
    .\\.venv\\Scripts\\python.exe firmware\\scripts\\graficar_sensores.py --port COM3
    ... --reiniciar     reinicia la placa para que vuelva a medir la distancia base
"""
import argparse
import collections
import re
import threading
import time
import tkinter as tk

import serial

LECTURA = re.compile(r"^\s*(-?\d+),\s*(-?\d+)\s*$")   # -1 = sin lectura
BASE = re.compile(r"Distancia base: A=(\d+) mm, B=(\d+) mm \(margen (\d+) mm\)")
COLOR = {"A": "#1f77b4", "B": "#e8710a"}
ANCHO, ALTO, MARGEN_IZQ, MARGEN_INF = 900, 480, 60, 30


class Lector(threading.Thread):
    """Lee el puerto serie y guarda lecturas, distancia base y eventos."""

    def __init__(self, puerto, reiniciar, segundos):
        super().__init__(daemon=True)
        self.s = serial.Serial()
        self.s.port, self.s.baudrate, self.s.timeout = puerto, 115200, 0.2
        self.s.dtr = self.s.rts = False      # abrir el puerto sin reiniciar la placa
        self.s.open()
        if reiniciar:
            self.s.rts = True
            time.sleep(0.15)
            self.s.rts = False
        self.segundos = segundos
        self.datos = collections.deque()     # (t, a, b)
        self.eventos = collections.deque()   # (t, texto)
        self.base = None                     # (base_a, base_b, margen)
        self.lock = threading.Lock()

    def run(self):
        while True:
            linea = self.s.readline().decode("utf-8", "replace").strip()
            if not linea:
                continue
            t = time.monotonic()
            m = LECTURA.match(linea)
            with self.lock:
                if m:
                    self.datos.append((t, int(m[1]), int(m[2])))
                else:
                    print(linea, flush=True)
                    b = BASE.search(linea)
                    if b:
                        self.base = tuple(int(x) for x in b.groups())
                    elif "Subio" in linea or "Bajo" in linea:
                        self.eventos.append((t, "SUBIO" if "Subio" in linea else "BAJO"))
                for cola in (self.datos, self.eventos):
                    while cola and cola[0][0] < t - self.segundos:
                        cola.popleft()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--segundos", type=float, default=10, help="ventana visible (por defecto 10)")
    ap.add_argument("--max-mm", type=int, default=0, help="tope del eje (por defecto, automatico)")
    ap.add_argument("--reiniciar", action="store_true", help="reinicia la placa para medir la base")
    args = ap.parse_args()

    lector = Lector(args.port, args.reiniciar, args.segundos)
    lector.start()

    root = tk.Tk()
    root.title(f"Sensores VL53L0X - {args.port}")
    info = tk.Label(root, font=("Consolas", 16), justify="left", anchor="w")
    info.pack(fill="x", padx=10, pady=(8, 0))
    c = tk.Canvas(root, width=ANCHO, height=ALTO, bg="white")
    c.pack(fill="both", expand=True, padx=10, pady=10)

    def dibujar():
        with lector.lock:
            datos, eventos, base = list(lector.datos), list(lector.eventos), lector.base
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        x0, y0, x1, y1 = MARGEN_IZQ, 10, w - 10, h - MARGEN_INF
        ahora = time.monotonic()
        tope = args.max_mm or max([1000] + [max(a, b) for _, a, b in datos if max(a, b) < 3000]
                                  + ([max(base[:2]) + 200] if base else []))
        tope = (tope // 100 + 1) * 100

        def px(t):
            return x1 - (ahora - t) / args.segundos * (x1 - x0)

        def py(mm):
            return y1 - min(mm, tope) / tope * (y1 - y0)

        # ejes y cuadricula
        paso = 100 if tope <= 1000 else 200
        for mm in range(0, tope + 1, paso):
            c.create_line(x0, py(mm), x1, py(mm), fill="#eeeeee")
            c.create_text(x0 - 5, py(mm), text=str(mm), anchor="e", font=("Consolas", 9))
        c.create_text(x0 - 5, y0, text="mm", anchor="se", font=("Consolas", 9))
        for s in range(int(args.segundos) + 1):
            c.create_text(px(ahora - s), y1 + 12, text=f"-{s}s", font=("Consolas", 9))
        c.create_rectangle(x0, y0, x1, y1, outline="#999999")

        # base y umbral de cada sensor
        if base:
            for i, s in enumerate("AB"):
                umbral = base[i] - base[2]
                c.create_line(x0, py(base[i]), x1, py(base[i]), fill=COLOR[s], dash=(6, 4))
                c.create_text(x0 + 5 + 120 * i, py(base[i]) - 8, text=f"base {s}", fill=COLOR[s], anchor="w")
                if umbral > 0:
                    c.create_line(x0, py(umbral), x1, py(umbral), fill=COLOR[s], dash=(2, 3), width=2)
                    c.create_text(x0 + 5 + 120 * i, py(umbral) + 8, text=f"umbral {s}", fill=COLOR[s], anchor="w")

        # eventos de conteo
        for t, texto in eventos:
            c.create_line(px(t), y0, px(t), y1, fill="green", width=2)
            c.create_text(px(t) + 3, y0 + 10, text=texto, fill="green", anchor="w", font=("Consolas", 10, "bold"))

        # curvas (se cortan donde no hubo lectura)
        for i, s in enumerate("AB"):
            tramo = []
            for t, *ab in datos + [(ahora, -1, -1)]:
                if ab[i] >= 0:
                    tramo += [px(t), py(ab[i])]
                    continue
                if ab[i] < 0 and t != ahora:
                    c.create_text(px(t), y1 - 6, text="x", fill=COLOR[s], font=("Consolas", 8))
                if len(tramo) >= 4:
                    c.create_line(*tramo, fill=COLOR[s], width=2)
                tramo = []

        # texto superior
        if datos:
            _, a, b = datos[-1]
            partes = []
            for i, (s, v) in enumerate((("A", a), ("B", b))):
                estado = ""
                if v < 0:
                    partes.append(f"{s}:  SIN LECTURA (fuera de rango o falla I2C)")
                    continue
                if base:
                    umbral = base[i] - base[2]
                    estado = "TAPADO" if v < umbral else "libre "
                    if umbral <= 0:
                        estado = "UMBRAL < 0: no detecta"
                partes.append(f"{s}: {v:5d} mm {estado}")
            texto = "    ".join(partes)
        else:
            texto = "Esperando lecturas... (el monitor serie debe estar cerrado)"
        if not base:
            texto += "\nSin distancia base: usa --reiniciar para que la placa la mida."
        else:
            texto += f"\nBase A={base[0]} B={base[1]}  margen {base[2]} mm"
        info.config(text=texto)
        root.after(50, dibujar)

    dibujar()
    root.mainloop()


if __name__ == "__main__":
    main()
