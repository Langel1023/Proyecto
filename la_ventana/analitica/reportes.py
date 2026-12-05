from __future__ import annotations

from dataclasses import dataclass
from functools import reduce
from typing import Callable


@dataclass(frozen=True)
class MovimientoInmutable:
    cliente_id: int
    tipo: str
    delta_puntos: int


@dataclass(frozen=True)
class ResumenCanjeInmutable:
    recompensa: str
    total_canjes: int
    puntos_canjeados: int


def aplicar_funcion_reporte(
    datos: tuple[MovimientoInmutable, ...],
    funcion: Callable[[tuple[MovimientoInmutable, ...]], int],
) -> int:
    # Función de alto orden propia sobre estructura inmutable
    return funcion(datos)


def convertir_movimientos(filas: list[dict[str, object]]) -> tuple[MovimientoInmutable, ...]:
    return tuple(
        MovimientoInmutable(
            cliente_id=int(f["cliente_id"]),
            tipo=str(f["tipo"]),
            delta_puntos=int(f["delta_puntos"]),
        )
        for f in filas
    )


def total_puntos_emitidos(movimientos: tuple[MovimientoInmutable, ...]) -> int:
    compras = tuple(filter(lambda m: m.tipo == "compra" and m.delta_puntos > 0, movimientos))
    valores = tuple(map(lambda m: m.delta_puntos, compras))
    return reduce(lambda acc, v: acc + v, valores, 0)


def total_puntos_redimidos(movimientos: tuple[MovimientoInmutable, ...]) -> int:
    canjes = tuple(filter(lambda m: m.tipo == "canje", movimientos))
    valores = tuple(map(lambda m: abs(m.delta_puntos), canjes))
    return reduce(lambda acc, v: acc + v, valores, 0)


def total_puntos_reintegrados(movimientos: tuple[MovimientoInmutable, ...]) -> int:
    reintegros = tuple(filter(lambda m: m.tipo == "reintegro" and m.delta_puntos > 0, movimientos))
    valores = tuple(map(lambda m: m.delta_puntos, reintegros))
    return reduce(lambda acc, v: acc + v, valores, 0)


def ranking_recompensas_inmutable(filas_canjes: list[dict[str, object]]) -> tuple[ResumenCanjeInmutable, ...]:
    items = tuple(
        ResumenCanjeInmutable(
            recompensa=str(f["recompensa"]),
            total_canjes=int(f["total_canjes"]),
            puntos_canjeados=int(f["puntos_canjeados"]),
        )
        for f in filas_canjes
    )
    return tuple(sorted(items, key=lambda r: (r.total_canjes, r.puntos_canjeados), reverse=True))