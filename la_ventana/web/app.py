from __future__ import annotations

import os
import uuid
from functools import wraps
from pathlib import Path

from flask import Flask, redirect, render_template, request, session, url_for

from analitica.reportes import (
    aplicar_funcion_reporte,
    convertir_movimientos,
    ranking_recompensas_inmutable,
    total_puntos_emitidos,
    total_puntos_redimidos,
    total_puntos_reintegrados,
)
from datos.importador import importar_clientes_csv
from dominio.modelos import Administrador, CodigoQR
from persistencia.repositorio import RepositorioRewards, cargar_configuracion

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG = cargar_configuracion(BASE_DIR / "config.toml")
REPO = RepositorioRewards(BASE_DIR / "persistencia" / "la_ventana_rewards.db")


def _cargar_catalogo_inicial() -> None:
    if not REPO.listar_recompensas(solo_activas=False):
        REPO.crear_recompensa("Café americano chico", 50, activa=True)
        REPO.crear_recompensa("Galleta o pan dulce", 80, activa=True)
        REPO.crear_recompensa("Bebida especial de temporada", 140, activa=True)


_cargar_catalogo_inicial()

app = Flask(__name__, template_folder="templates")
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "la-ventana-local-clave-2026")

ADMIN_USER = str(CONFIG.get("admin", {}).get("usuario", "admin"))
ADMIN_PASS = str(CONFIG.get("admin", {}).get("contrasena", "1234"))


def _admin_autenticado() -> bool:
    return session.get("admin_logueado") is True


def admin_requerido(func):
    @wraps(func)
    def envoltura(*args, **kwargs):
        if not _admin_autenticado():
            return _render_login(error="Inicia sesión con tu usuario y contraseña de administrador.")
        return func(*args, **kwargs)

    return envoltura


def _validar_acceso_cliente(nombre_ingresado: str, whatsapp: str):
    digitos = "".join(ch for ch in whatsapp if ch.isdigit())
    if not nombre_ingresado.strip() or len(digitos) != 10:
        return None, "Ingresa tu nombre y tu número de WhatsApp a 10 dígitos."

    cliente = REPO.obtener_cliente_por_whatsapp(digitos)
    if cliente is None:
        return None, "No encontramos una cuenta con ese WhatsApp. Verifica el número o solicita tu alta en sucursal."

    if nombre_ingresado.strip().lower() != cliente.nombre.strip().lower():
        return None, "El nombre y el número de WhatsApp no coinciden con el registro."

    return cliente, None


def _render_cliente(
    mensaje: str | None = None,
    error: str | None = None,
    cliente_portal=None,
    qr_generado=None,
    nombre_ingresado: str = "",
    whatsapp_ingresado: str = "",
):
    recompensas_activas = REPO.listar_recompensas(solo_activas=True)
    return render_template(
        "cliente.html",
        negocio=CONFIG["negocio"]["nombre"],
        vigencia_horas=CONFIG["negocio"]["vigencia_qr_horas"],
        mensaje=mensaje,
        error=error,
        cliente_portal=cliente_portal,
        qr_generado=qr_generado,
        nombre_ingresado=nombre_ingresado or (cliente_portal.nombre if cliente_portal else ""),
        whatsapp_ingresado=whatsapp_ingresado or (cliente_portal.whatsapp if cliente_portal else ""),
        recompensas_activas=recompensas_activas,
    )


def _render_login(error: str | None = None, mensaje: str | None = None):
    return render_template(
        "admin_login.html",
        negocio=CONFIG["negocio"]["nombre"],
        error=error,
        mensaje=mensaje,
    )


def _render_admin(
    mensaje: str | None = None,
    error: str | None = None,
    notificacion_previa: str | None = None,
    termino_busqueda: str = "",
    resultados_busqueda=None,
    cliente_detalle=None,
    historial_cliente=None,
):
    movs = convertir_movimientos(REPO.consultar_movimientos())
    emitidos = aplicar_funcion_reporte(movs, total_puntos_emitidos)
    redimidos = aplicar_funcion_reporte(movs, total_puntos_redimidos)
    reintegrados = aplicar_funcion_reporte(movs, total_puntos_reintegrados)
    ranking = ranking_recompensas_inmutable(REPO.consultar_canjes_por_recompensa())
    recompensas_todas = REPO.listar_recompensas(solo_activas=False)
    admin = Administrador(id_usuario=1, nombre="Administración La Ventana")

    return render_template(
        "admin.html",
        negocio=CONFIG["negocio"]["nombre"],
        tasa=CONFIG["negocio"]["tasa_puntos_por_peso"],
        vigencia_horas=CONFIG["negocio"]["vigencia_qr_horas"],
        permisos_admin=", ".join(admin.obtener_permisos()),
        usuario_admin=session.get("admin_usuario", ADMIN_USER),
        mensaje=mensaje,
        error=error,
        notificacion_previa=notificacion_previa,
        recompensas_todas=recompensas_todas,
        emitidos=emitidos,
        redimidos=redimidos,
        reintegrados=reintegrados,
        balance_neto=emitidos - redimidos,
        ranking=ranking,
        termino_busqueda=termino_busqueda,
        resultados_busqueda=resultados_busqueda or [],
        cliente_detalle=cliente_detalle,
        historial_cliente=historial_cliente or [],
    )


# --- RUTAS INDEPENDIENTES DEL CLIENTE ---


@app.route("/", methods=["GET"])
@app.route("/cliente", methods=["GET"])
def portal_cliente():
    return _render_cliente()


@app.post("/cliente/acceso")
def cliente_acceso():
    nombre_ingresado = request.form.get("nombre", "").strip()
    whatsapp = request.form.get("whatsapp", "").strip()

    cliente, error = _validar_acceso_cliente(nombre_ingresado, whatsapp)
    if error:
        return _render_cliente(
            error=error,
            nombre_ingresado=nombre_ingresado,
            whatsapp_ingresado=whatsapp,
        )

    return _render_cliente(
        cliente_portal=cliente,
        nombre_ingresado=cliente.nombre,
        whatsapp_ingresado=cliente.whatsapp,
        mensaje=f"Hola, {cliente.nombre}. Aquí puedes ver tus puntos y canjear una recompensa.",
    )


@app.post("/cliente/generar-qr")
def cliente_generar_qr():
    nombre_ingresado = request.form.get("nombre", "").strip()
    whatsapp = request.form.get("whatsapp", "").strip()
    id_rec_txt = request.form.get("id_recompensa", "").strip()

    cliente, error = _validar_acceso_cliente(nombre_ingresado, whatsapp)
    if error:
        return _render_cliente(
            error=error,
            nombre_ingresado=nombre_ingresado,
            whatsapp_ingresado=whatsapp,
        )

    try:
        id_rec = int(id_rec_txt)
    except ValueError:
        return _render_cliente(
            cliente_portal=cliente,
            error="Selecciona una recompensa válida.",
        )

    recompensas_activas = REPO.listar_recompensas(solo_activas=True)
    seleccion = next((r for r in recompensas_activas if r.id_recompensa == id_rec), None)
    if seleccion is None:
        return _render_cliente(
            cliente_portal=cliente,
            error="La recompensa seleccionada no está activa.",
        )

    try:
        cliente.descontar_puntos(seleccion.costo_puntos)
    except ValueError as exc:
        return _render_cliente(
            cliente_portal=cliente,
            error=f"No se pudo generar el código: {exc}",
        )

    horas_vigencia = int(CONFIG["negocio"]["vigencia_qr_horas"])
    expira_en = CodigoQR.calcular_expiracion(horas_vigencia)
    codigo_unico = f"LV-{uuid.uuid4().hex[:8].upper()}"
    qr = CodigoQR(
        codigo=codigo_unico,
        cliente_id=cliente.id_usuario,
        recompensa_id=seleccion.id_recompensa,
        puntos_reservados=seleccion.costo_puntos,
        expira_en=expira_en,
        estado="pendiente",
    )
    REPO.guardar_qr(qr, cliente)

    return _render_cliente(
        cliente_portal=cliente,
        qr_generado=qr,
        mensaje=f"Código {qr.codigo} generado para '{seleccion.nombre}'. Se descontaron {seleccion.costo_puntos} pts; preséntalo en sucursal.",
    )


# --- LOGIN Y RUTAS PROTEGIDAS DE ADMINISTRACIÓN Y OPERACIÓN ---


@app.route("/admin", methods=["GET"])
def panel_admin():
    if not _admin_autenticado():
        return _render_login()
    consulta = request.args.get("q", "").strip()
    resultados = REPO.buscar_clientes(consulta) if consulta else []
    cliente_detalle = resultados[0] if len(resultados) == 1 else None
    historial = REPO.consultar_historial_cliente(cliente_detalle.id_usuario) if cliente_detalle else []
    error = "No se encontró ningún cliente con ese nombre o WhatsApp." if (consulta and not resultados) else None
    return _render_admin(
        termino_busqueda=consulta,
        resultados_busqueda=resultados,
        cliente_detalle=cliente_detalle,
        historial_cliente=historial,
        error=error,
    )


@app.post("/admin/login")
def admin_login():
    usuario = request.form.get("usuario", "").strip()
    contrasena = request.form.get("contrasena", "").strip()

    if usuario == ADMIN_USER and contrasena == ADMIN_PASS:
        session["admin_logueado"] = True
        session["admin_usuario"] = usuario
        return redirect(url_for("panel_admin"))

    return _render_login(error="Usuario o contraseña incorrectos.")


@app.post("/admin/logout")
def admin_logout():
    session.clear()
    return _render_login(mensaje="Sesión cerrada correctamente.")


@app.post("/admin/registrar-cliente")
@admin_requerido
def admin_registrar_cliente():
    nombre = request.form.get("nombre", "").strip()
    whatsapp = request.form.get("whatsapp", "").strip()
    if REPO.obtener_cliente_por_whatsapp(whatsapp) is not None:
        return _render_admin(error="Aviso: ya existe un cliente registrado con ese número de WhatsApp.")
    try:
        cliente = REPO.crear_cliente(nombre=nombre, whatsapp=whatsapp, puntos=0)
        return _render_admin(
            mensaje=f"Cliente registrado: #{cliente.id_usuario} - {cliente.nombre} ({cliente.whatsapp}) | Saldo: {cliente.puntos} pts."
        )
    except ValueError as exc:
        return _render_admin(error=f"Error de validación: {exc}")


@app.post("/admin/registrar-compra")
@admin_requerido
def admin_registrar_compra():
    whatsapp = request.form.get("whatsapp", "").strip()
    monto_txt = request.form.get("monto", "").strip()
    cliente = REPO.obtener_cliente_por_whatsapp(whatsapp)
    if cliente is None:
        return _render_admin(error="Cliente no encontrado. Regístralo primero en Kiosco.")

    try:
        monto = float(monto_txt)
        if monto <= 0:
            return _render_admin(error="Error: el monto debe ser mayor a 0.")
    except ValueError:
        return _render_admin(error="Error: ingresa un monto numérico válido.")

    tasa = float(CONFIG["negocio"]["tasa_puntos_por_peso"])
    puntos_ganados = max(1, int(round(monto * tasa)))
    cliente.acumular_puntos(puntos_ganados)
    REPO.registrar_compra(cliente, monto=monto, puntos_ganados=puntos_ganados)

    texto_msg = CONFIG["notificaciones"]["plantilla_compra"].format(
        nombre=cliente.nombre,
        puntos_ganados=puntos_ganados,
        negocio=CONFIG["negocio"]["nombre"],
        saldo=cliente.puntos,
    )

    return _render_admin(
        mensaje=f"Compra registrada (+{puntos_ganados} pts) para {cliente.nombre}.",
        notificacion_previa=f"Mensaje generado en sistema según config.toml: {texto_msg}",
    )


@app.post("/admin/validar-qr")
@admin_requerido
def admin_validar_qr():
    codigo_str = request.form.get("codigo_qr", "").strip().upper()
    qr = REPO.obtener_qr(codigo_str)
    if qr is None:
        return _render_admin(error="Código inexistente.")

    cliente = REPO.obtener_cliente_por_id(qr.cliente_id)
    if cliente is None:
        return _render_admin(error="Error: cliente asociado no encontrado.")

    if qr.estado == "utilizado":
        return _render_admin(error="Bloqueado: este código ya fue utilizado.")

    if qr.estado == "expirado" or qr.esta_vencido():
        if qr.estado != "expirado":
            qr.marcar_expirado()
            cliente.reintegrar_puntos(qr.puntos_reservados)
            REPO.actualizar_estado_qr_y_saldo(
                qr, cliente, reintegrar=True, detalle=f"Reintegro automático por código vencido {qr.codigo}"
            )
            texto_reintegro = CONFIG["notificaciones"]["plantilla_reintegro"].format(
                nombre=cliente.nombre,
                codigo=qr.codigo,
                puntos=qr.puntos_reservados,
                saldo=cliente.puntos,
            )
            return _render_admin(
                mensaje=f"Código {qr.codigo} vencido: se reintegraron {qr.puntos_reservados} pts a {cliente.nombre}.",
                notificacion_previa=f"Mensaje de reintegro generado en sistema según config.toml: {texto_reintegro}",
            )
        return _render_admin(error="Este código ya estaba marcado como expirado.")

    qr.marcar_utilizado()
    REPO.actualizar_estado_qr_y_saldo(
        qr,
        cliente,
        reintegrar=False,
        detalle=f"Canje confirmado {qr.codigo}",
        registrar_movimiento=True,
    )
    return _render_admin(
        mensaje=f"Canje confirmado para {cliente.nombre}. Entrega autorizada ({qr.puntos_reservados} pts). Saldo actual: {cliente.puntos} pts."
    )


@app.post("/admin/crear-recompensa")
@admin_requerido
def admin_crear_recompensa():
    nombre = request.form.get("nombre_recompensa", "").strip()
    costo_txt = request.form.get("costo_puntos", "").strip()
    try:
        costo = int(costo_txt)
        rec = REPO.crear_recompensa(nombre, costo, activa=True)
        return _render_admin(
            mensaje=f"Recompensa creada: #{rec.id_recompensa} - {rec.nombre} ({rec.costo_puntos} pts)."
        )
    except ValueError as exc:
        return _render_admin(error=f"Error: {exc}")


@app.post("/admin/toggle-recompensa/<int:id_rec>")
@admin_requerido
def admin_toggle_recompensa(id_rec: int):
    activa_actual = request.form.get("activa_actual") == "1"
    REPO.cambiar_estado_recompensa(id_rec, not activa_actual)
    return redirect(url_for("panel_admin"))


@app.post("/admin/eliminar-recompensa/<int:id_rec>")
@admin_requerido
def admin_eliminar_recompensa(id_rec: int):
    ok, msg = REPO.eliminar_recompensa(id_rec)
    if ok:
        return _render_admin(mensaje=msg)
    return _render_admin(error=msg)


@app.post("/admin/importar-csv")
@admin_requerido
def admin_importar_csv():
    ruta_csv = BASE_DIR / "datos" / "clientes_historicos.csv"
    res = importar_clientes_csv(ruta_csv, REPO)
    msg = (
        f"Importación CSV -> Procesados: {res['procesados']} | "
        f"Insertados: {res['insertados']} | Rechazados: {res['rechazados']}"
    )
    return _render_admin(mensaje=msg)


if __name__ == "__main__":
    app.run(debug=True, port=5000)