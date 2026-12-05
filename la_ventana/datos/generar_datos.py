from __future__ import annotations

import csv
from pathlib import Path


def generar_csv_muestra(destino: Path, total_registros: int = 320) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    nombres_base = [
        "Sofía Herrera", "Mateo Garza", "Valentina Treviño", "Sebastián Morales",
        "Camila Lozano", "Diego Cantú", "Regina Villarreal", "Emiliano Salinas",
        "Valeria Peña", "Santiago Flores",
    ]
    with destino.open("w", encoding="utf-8", newline="") as f:
        escritor = csv.writer(f)
        escritor.writerow(["nombre", "whatsapp", "puntos"])
        for i in range(1, total_registros + 1):
            nombre = f"{nombres_base[i % len(nombres_base)]} #{i}"
            whatsapp = f"81{10000000 + i:08d}"
            puntos = (i * 15) % 250
            escritor.writerow([nombre, whatsapp, puntos])
    return destino


if __name__ == "__main__":
    salida = generar_csv_muestra(Path(__file__).with_name("clientes_historicos.csv"), 320)
    print(f"Archivo generado en: {salida}")