from __future__ import annotations

import csv
from pathlib import Path

from persistencia.repositorio import RepositorioRewards


def importar_clientes_csv(ruta_csv: Path, repo: RepositorioRewards) -> dict[str, object]:
    procesados: int = 0
    insertados: int = 0
    rechazados: int = 0
    errores: list[str] = []

    if not ruta_csv.exists():
        return {
            "procesados": 0,
            "insertados": 0,
            "rechazados": 0,
            "errores": [f"No se encontró el archivo: {ruta_csv}"],
        }

    with ruta_csv.open("r", encoding="utf-8", newline="") as archivo:
        lector = csv.DictReader(archivo)
        for num_fila, fila in enumerate(lector, start=2):
            procesados += 1
            nombre = (fila.get("nombre") or "").strip()
            whatsapp_raw = (fila.get("whatsapp") or "").strip()
            digitos = "".join(ch for ch in whatsapp_raw if ch.isdigit())
            puntos_raw = (fila.get("puntos") or "0").strip()

            if len(nombre) < 2 or len(digitos) != 10:
                rechazados += 1
                errores.append(f"Fila {num_fila}: nombre o WhatsApp inválido ({nombre!r}, {whatsapp_raw!r})")
                continue

            try:
                puntos_iniciales = int(puntos_raw)
                if puntos_iniciales < 0:
                    raise ValueError("Puntos negativos")
            except ValueError:
                rechazados += 1
                errores.append(f"Fila {num_fila}: puntos inválidos ({puntos_raw!r})")
                continue

            if repo.obtener_cliente_por_whatsapp(digitos) is not None:
                rechazados += 1
                errores.append(f"Fila {num_fila}: WhatsApp duplicado ({digitos})")
                continue

            repo.crear_cliente(nombre=nombre, whatsapp=digitos, puntos=puntos_iniciales)
            insertados += 1

    return {
        "procesados": procesados,
        "insertados": insertados,
        "rechazados": rechazados,
        "errores": errores,
    }