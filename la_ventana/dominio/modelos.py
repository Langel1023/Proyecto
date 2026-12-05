from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timedelta


class UsuarioSistema(ABC):
    def __init__(self, id_usuario: int, nombre: str, activo: bool = True) -> None:
        if not nombre.strip():
            raise ValueError("El nombre no puede estar vacío.")
        self._id_usuario: int = id_usuario
        self._nombre: str = nombre.strip()
        self._activo: bool = bool(activo)

    @property
    def id_usuario(self) -> int:
        return self._id_usuario

    @property
    def nombre(self) -> str:
        return self._nombre

    @property
    def activo(self) -> bool:
        return self._activo

    @abstractmethod
    def obtener_permisos(self) -> list[str]:
        raise NotImplementedError


class Cliente(UsuarioSistema):
    def __init__(
        self,
        id_usuario: int,
        nombre: str,
        whatsapp: str,
        puntos: int = 0,
        activo: bool = True,
    ) -> None:
        super().__init__(id_usuario=id_usuario, nombre=nombre, activo=activo)
        digitos = "".join(ch for ch in whatsapp if ch.isdigit())
        if len(digitos) != 10:
            raise ValueError("El número de WhatsApp debe tener exactamente 10 dígitos.")
        if puntos < 0:
            raise ValueError("El saldo inicial de puntos no puede ser negativo.")
        self._whatsapp: str = digitos
        self._puntos: int = int(puntos)

    @property
    def whatsapp(self) -> str:
        return self._whatsapp

    @property
    def puntos(self) -> int:
        return self._puntos

    def acumular_puntos(self, cantidad: int) -> int:
        if cantidad <= 0:
            raise ValueError("Los puntos a sumar deben ser mayores a cero.")
        self._puntos += int(cantidad)
        return self._puntos

    def descontar_puntos(self, cantidad: int) -> int:
        if cantidad <= 0:
            raise ValueError("Los puntos a descontar deben ser mayores a cero.")
        if cantidad > self._puntos:
            raise ValueError("Saldo insuficiente para realizar la operación.")
        self._puntos -= int(cantidad)
        return self._puntos

    def reintegrar_puntos(self, cantidad: int) -> int:
        if cantidad <= 0:
            raise ValueError("Los puntos a reintegrar deben ser mayores a cero.")
        self._puntos += int(cantidad)
        return self._puntos

    def obtener_permisos(self) -> list[str]:
        return ["consultar_saldo", "ver_catalogo", "generar_qr"]


class Administrador(UsuarioSistema):
    def __init__(self, id_usuario: int, nombre: str, rol: str = "admin", activo: bool = True) -> None:
        super().__init__(id_usuario=id_usuario, nombre=nombre, activo=activo)
        self._rol: str = rol

    @property
    def rol(self) -> str:
        return self._rol

    def obtener_permisos(self) -> list[str]:
        return [
            "consultar_saldo",
            "ver_catalogo",
            "generar_qr",
            "gestionar_catalogo",
            "importar_datos",
            "ver_reportes",
        ]


class Recompensa:
    def __init__(self, id_recompensa: int, nombre: str, costo_puntos: int, activa: bool = True) -> None:
        if costo_puntos <= 0:
            raise ValueError("El costo en puntos debe ser mayor a cero.")
        self.id_recompensa: int = id_recompensa
        self.nombre: str = nombre.strip()
        self._costo_puntos: int = int(costo_puntos)
        self._activa: bool = bool(activa)

    @property
    def costo_puntos(self) -> int:
        return self._costo_puntos

    @property
    def activa(self) -> bool:
        return self._activa

    def activar(self) -> None:
        self._activa = True

    def desactivar(self) -> None:
        self._activa = False


class CodigoQR:
    ESTADOS_VALIDOS = ("pendiente", "utilizado", "expirado")

    def __init__(
        self,
        codigo: str,
        cliente_id: int,
        recompensa_id: int,
        puntos_reservados: int,
        expira_en: datetime,
        estado: str = "pendiente",
    ) -> None:
        if estado not in self.ESTADOS_VALIDOS:
            raise ValueError(f"Estado inválido: {estado}")
        if puntos_reservados <= 0:
            raise ValueError("Los puntos reservados deben ser mayores a cero.")
        self.codigo: str = codigo
        self.cliente_id: int = cliente_id
        self.recompensa_id: int = recompensa_id
        self.puntos_reservados: int = int(puntos_reservados)
        self.expira_en: datetime = expira_en
        self._estado: str = estado

    @property
    def estado(self) -> str:
        return self._estado

    def esta_vencido(self, referencia: datetime | None = None) -> bool:
        ahora = referencia or datetime.now()
        return self._estado == "pendiente" and ahora > self.expira_en

    def marcar_utilizado(self, referencia: datetime | None = None) -> None:
        if self._estado == "utilizado":
            raise ValueError("El código QR ya fue utilizado.")
        if self._estado == "expirado" or self.esta_vencido(referencia):
            raise ValueError("El código QR ha expirado y no puede canjearse.")
        self._estado = "utilizado"

    def marcar_expirado(self) -> None:
        if self._estado == "utilizado":
            raise ValueError("No se puede expirar un código QR ya utilizado.")
        self._estado = "expirado"

    @staticmethod
    def calcular_expiracion(horas: int, desde: datetime | None = None) -> datetime:
        base = desde or datetime.now()
        return base + timedelta(hours=max(1, horas))