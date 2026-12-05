from __future__ import annotations

import sqlite3
import tomllib
from datetime import datetime
from pathlib import Path
from typing import Any

from dominio.modelos import Cliente, CodigoQR, Recompensa


def cargar_configuracion(ruta_config: Path) -> dict[str, Any]:
    with ruta_config.open("rb") as f:
        return tomllib.load(f)


class RepositorioRewards:
    def __init__(self, ruta_db: Path) -> None:
        self.ruta_db = ruta_db
        self.ruta_db.parent.mkdir(parents=True, exist_ok=True)
        self._inicializar_tablas()

    def _conectar(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.ruta_db)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _inicializar_tablas(self) -> None:
        with self._conectar() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS clientes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nombre TEXT NOT NULL,
                    whatsapp TEXT NOT NULL UNIQUE,
                    puntos INTEGER NOT NULL DEFAULT 0 CHECK (puntos >= 0),
                    activo INTEGER NOT NULL DEFAULT 1,
                    creado_en TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS compras (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cliente_id INTEGER NOT NULL,
                    monto REAL NOT NULL CHECK (monto > 0),
                    puntos_otorgados INTEGER NOT NULL CHECK (puntos_otorgados >= 0),
                    fecha TEXT NOT NULL,
                    FOREIGN KEY (cliente_id) REFERENCES clientes (id)
                );

                CREATE TABLE IF NOT EXISTS recompensas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nombre TEXT NOT NULL UNIQUE,
                    costo_puntos INTEGER NOT NULL CHECK (costo_puntos > 0),
                    activa INTEGER NOT NULL DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS codigos_qr (
                    codigo TEXT PRIMARY KEY,
                    cliente_id INTEGER NOT NULL,
                    recompensa_id INTEGER NOT NULL,
                    puntos_reservados INTEGER NOT NULL CHECK (puntos_reservados > 0),
                    estado TEXT NOT NULL CHECK (estado IN ('pendiente', 'utilizado', 'expirado')),
                    expira_en TEXT NOT NULL,
                    creado_en TEXT NOT NULL,
                    FOREIGN KEY (cliente_id) REFERENCES clientes (id),
                    FOREIGN KEY (recompensa_id) REFERENCES recompensas (id)
                );

                CREATE TABLE IF NOT EXISTS movimientos_puntos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cliente_id INTEGER NOT NULL,
                    tipo TEXT NOT NULL CHECK (tipo IN ('compra', 'canje', 'reintegro')),
                    delta_puntos INTEGER NOT NULL,
                    detalle TEXT NOT NULL,
                    fecha TEXT NOT NULL,
                    FOREIGN KEY (cliente_id) REFERENCES clientes (id)
                );
                """
            )

    def _fila_a_cliente(self, fila: sqlite3.Row) -> Cliente:
        return Cliente(
            id_usuario=fila["id"],
            nombre=fila["nombre"],
            whatsapp=fila["whatsapp"],
            puntos=fila["puntos"],
            activo=bool(fila["activo"]),
        )

    def crear_cliente(self, nombre: str, whatsapp: str, puntos: int = 0) -> Cliente:
        digitos = "".join(ch for ch in whatsapp if ch.isdigit())
        if len(digitos) != 10:
            raise ValueError("El WhatsApp debe contener exactamente 10 dígitos.")
        ahora = datetime.now().isoformat(timespec="seconds")
        with self._conectar() as conn:
            cursor = conn.execute(
                """
                INSERT INTO clientes (nombre, whatsapp, puntos, activo, creado_en)
                VALUES (?, ?, ?, 1, ?)
                """,
                (nombre.strip(), digitos, int(puntos), ahora),
            )
            return Cliente(
                id_usuario=int(cursor.lastrowid),
                nombre=nombre.strip(),
                whatsapp=digitos,
                puntos=int(puntos),
                activo=True,
            )

    def obtener_cliente_por_whatsapp(self, whatsapp: str) -> Cliente | None:
        digitos = "".join(ch for ch in whatsapp if ch.isdigit())
        with self._conectar() as conn:
            fila = conn.execute(
                "SELECT id, nombre, whatsapp, puntos, activo FROM clientes WHERE whatsapp = ?",
                (digitos,),
            ).fetchone()
            return self._fila_a_cliente(fila) if fila else None

    def obtener_cliente_por_id(self, cliente_id: int) -> Cliente | None:
        with self._conectar() as conn:
            fila = conn.execute(
                "SELECT id, nombre, whatsapp, puntos, activo FROM clientes WHERE id = ?",
                (int(cliente_id),),
            ).fetchone()
            return self._fila_a_cliente(fila) if fila else None

    def buscar_clientes(self, termino: str) -> list[Cliente]:
        limpio = termino.strip()
        if not limpio:
            return []
        digitos = "".join(ch for ch in limpio if ch.isdigit())
        solo_numero = bool(digitos) and len(digitos) == len(
            "".join(ch for ch in limpio if not ch.isspace() and ch not in "-()")
        )
        with self._conectar() as conn:
            if solo_numero:
                filas = conn.execute(
                    "SELECT id, nombre, whatsapp, puntos, activo FROM clientes WHERE whatsapp LIKE ? ORDER BY nombre ASC",
                    (f"%{digitos}%",),
                ).fetchall()
            else:
                patron_wa = f"%{digitos}%" if digitos else f"%{limpio}%"
                filas = conn.execute(
                    """
                    SELECT id, nombre, whatsapp, puntos, activo
                    FROM clientes
                    WHERE LOWER(nombre) LIKE LOWER(?) OR whatsapp LIKE ?
                    ORDER BY nombre ASC
                    """,
                    (f"%{limpio}%", patron_wa),
                ).fetchall()
            return [self._fila_a_cliente(f) for f in filas]

    def consultar_historial_cliente(self, cliente_id: int) -> list[dict[str, Any]]:
        with self._conectar() as conn:
            filas = conn.execute(
                """
                SELECT tipo, delta_puntos, detalle, fecha
                FROM movimientos_puntos
                WHERE cliente_id = ?
                ORDER BY id DESC
                """,
                (int(cliente_id),),
            ).fetchall()
            return [dict(f) for f in filas]

    def registrar_compra(self, cliente: Cliente, monto: float, puntos_ganados: int) -> None:
        ahora = datetime.now().isoformat(timespec="seconds")
        with self._conectar() as conn:
            conn.execute(
                "INSERT INTO compras (cliente_id, monto, puntos_otorgados, fecha) VALUES (?, ?, ?, ?)",
                (cliente.id_usuario, float(monto), int(puntos_ganados), ahora),
            )
            conn.execute(
                "UPDATE clientes SET puntos = ? WHERE id = ?",
                (int(cliente.puntos), int(cliente.id_usuario)),
            )
            conn.execute(
                """
                INSERT INTO movimientos_puntos (cliente_id, tipo, delta_puntos, detalle, fecha)
                VALUES (?, 'compra', ?, ?, ?)
                """,
                (cliente.id_usuario, int(puntos_ganados), f"Compra por ${monto:.2f}", ahora),
            )

    def crear_recompensa(self, nombre: str, costo_puntos: int, activa: bool = True) -> Recompensa:
        with self._conectar() as conn:
            cursor = conn.execute(
                "INSERT INTO recompensas (nombre, costo_puntos, activa) VALUES (?, ?, ?)",
                (nombre.strip(), int(costo_puntos), 1 if activa else 0),
            )
            return Recompensa(
                id_recompensa=int(cursor.lastrowid),
                nombre=nombre.strip(),
                costo_puntos=int(costo_puntos),
                activa=activa,
            )

    def listar_recompensas(self, solo_activas: bool = False) -> list[Recompensa]:
        sql = "SELECT id, nombre, costo_puntos, activa FROM recompensas"
        if solo_activas:
            sql += " WHERE activa = 1"
        sql += " ORDER BY costo_puntos ASC"
        with self._conectar() as conn:
            filas = conn.execute(sql).fetchall()
            return [
                Recompensa(
                    id_recompensa=f["id"],
                    nombre=f["nombre"],
                    costo_puntos=f["costo_puntos"],
                    activa=bool(f["activa"]),
                )
                for f in filas
            ]

    def cambiar_estado_recompensa(self, id_recompensa: int, activa: bool) -> bool:
        with self._conectar() as conn:
            cur = conn.execute(
                "UPDATE recompensas SET activa = ? WHERE id = ?",
                (1 if activa else 0, int(id_recompensa)),
            )
            return cur.rowcount > 0

    def eliminar_recompensa(self, id_recompensa: int) -> tuple[bool, str]:
        with self._conectar() as conn:
            existe = conn.execute(
                "SELECT id, nombre FROM recompensas WHERE id = ?",
                (int(id_recompensa),),
            ).fetchone()
            if existe is None:
                return False, "No se encontró la recompensa."

            en_uso = conn.execute(
                "SELECT COUNT(1) AS total FROM codigos_qr WHERE recompensa_id = ?",
                (int(id_recompensa),),
            ).fetchone()
            if en_uso and int(en_uso["total"]) > 0:
                return (
                    False,
                    f"No se puede eliminar '{existe['nombre']}' porque tiene códigos QR asociados. Puedes desactivarla.",
                )

            conn.execute("DELETE FROM recompensas WHERE id = ?", (int(id_recompensa),))
            return True, f"Recompensa '{existe['nombre']}' eliminada correctamente."

    def guardar_qr(self, qr: CodigoQR, cliente: Cliente | None = None) -> None:
        ahora = datetime.now().isoformat(timespec="seconds")
        with self._conectar() as conn:
            conn.execute(
                """
                INSERT INTO codigos_qr (codigo, cliente_id, recompensa_id, puntos_reservados, estado, expira_en, creado_en)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    qr.codigo,
                    qr.cliente_id,
                    qr.recompensa_id,
                    qr.puntos_reservados,
                    qr.estado,
                    qr.expira_en.isoformat(timespec="seconds"),
                    ahora,
                ),
            )
            if cliente is not None:
                conn.execute(
                    "UPDATE clientes SET puntos = ? WHERE id = ?",
                    (int(cliente.puntos), int(cliente.id_usuario)),
                )
            conn.execute(
                """
                INSERT INTO movimientos_puntos (cliente_id, tipo, delta_puntos, detalle, fecha)
                VALUES (?, 'canje', ?, ?, ?)
                """,
                (qr.cliente_id, -int(qr.puntos_reservados), f"Reserva QR {qr.codigo}", ahora),
            )

    def obtener_qr(self, codigo: str) -> CodigoQR | None:
        with self._conectar() as conn:
            fila = conn.execute(
                """
                SELECT codigo, cliente_id, recompensa_id, puntos_reservados, estado, expira_en
                FROM codigos_qr WHERE codigo = ?
                """,
                (codigo.strip(),),
            ).fetchone()
            if fila is None:
                return None
            return CodigoQR(
                codigo=fila["codigo"],
                cliente_id=fila["cliente_id"],
                recompensa_id=fila["recompensa_id"],
                puntos_reservados=fila["puntos_reservados"],
                expira_en=datetime.fromisoformat(fila["expira_en"]),
                estado=fila["estado"],
            )

    def actualizar_estado_qr_y_saldo(
        self,
        qr: CodigoQR,
        cliente: Cliente,
        reintegrar: bool,
        detalle: str,
        registrar_movimiento: bool = False,
    ) -> None:
        ahora = datetime.now().isoformat(timespec="seconds")
        with self._conectar() as conn:
            conn.execute(
                "UPDATE codigos_qr SET estado = ? WHERE codigo = ?",
                (qr.estado, qr.codigo),
            )
            conn.execute(
                "UPDATE clientes SET puntos = ? WHERE id = ?",
                (int(cliente.puntos), int(cliente.id_usuario)),
            )
            if reintegrar:
                conn.execute(
                    """
                    INSERT INTO movimientos_puntos (cliente_id, tipo, delta_puntos, detalle, fecha)
                    VALUES (?, 'reintegro', ?, ?, ?)
                    """,
                    (cliente.id_usuario, int(qr.puntos_reservados), detalle, ahora),
                )
            elif registrar_movimiento:
                conn.execute(
                    """
                    INSERT INTO movimientos_puntos (cliente_id, tipo, delta_puntos, detalle, fecha)
                    VALUES (?, 'canje', 0, ?, ?)
                    """,
                    (cliente.id_usuario, detalle, ahora),
                )

    def consultar_canjes_por_recompensa(self) -> list[dict[str, Any]]:
        with self._conectar() as conn:
            filas = conn.execute(
                """
                SELECT
                    r.id AS recompensa_id,
                    r.nombre AS recompensa,
                    COUNT(q.codigo) AS total_canjes,
                    COALESCE(SUM(q.puntos_reservados), 0) AS puntos_canjeados
                FROM recompensas r
                LEFT JOIN codigos_qr q
                    ON q.recompensa_id = r.id AND q.estado = 'utilizado'
                GROUP BY r.id, r.nombre
                ORDER BY total_canjes DESC, r.nombre ASC
                """
            ).fetchall()
            return [dict(f) for f in filas]

    def consultar_movimientos(self) -> list[dict[str, Any]]:
        with self._conectar() as conn:
            filas = conn.execute(
                "SELECT cliente_id, tipo, delta_puntos, detalle, fecha FROM movimientos_puntos ORDER BY id ASC"
            ).fetchall()
            return [dict(f) for f in filas]