from __future__ import annotations

import uuid
from pathlib import Path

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


def construir_notificacion_pantalla(plantilla: str, datos: dict[str, object]) -> str:
    return plantilla.format(**datos)


def cargar_catalogo_inicial(repo: RepositorioRewards) -> None:
    if not repo.listar_recompensas(solo_activas=False):
        repo.crear_recompensa("Café americano chico", 50, activa=True)
        repo.crear_recompensa("Galleta o pan dulce", 80, activa=True)
        repo.crear_recompensa("Bebida especial de temporada", 140, activa=True)


def registrar_cliente_kiosco(repo: RepositorioRewards) -> None:
    nombre = input("Nombre del cliente: ").strip()
    whatsapp = input("WhatsApp (10 dígitos): ").strip()
    if repo.obtener_cliente_por_whatsapp(whatsapp) is not None:
        print("Aviso: ya existe un cliente registrado con ese número de WhatsApp.")
        return
    try:
        cliente = repo.crear_cliente(nombre=nombre, whatsapp=whatsapp, puntos=0)
        print(
            f"Cliente registrado: #{cliente.id_usuario} - {cliente.nombre} ({cliente.whatsapp}) | Saldo: {cliente.puntos} pts"
        )
    except ValueError as exc:
        print(f"Error de validación: {exc}")


def registrar_compra_flujo(repo: RepositorioRewards, config: dict) -> None:
    whatsapp = input("WhatsApp del cliente (10 dígitos): ").strip()
    cliente = repo.obtener_cliente_por_whatsapp(whatsapp)
    if cliente is None:
        print("Cliente no encontrado. Regístralo primero en la opción de kiosco.")
        return

    try:
        monto = float(input("Monto de la compra ($): ").strip())
        if monto <= 0:
            print("Error: el monto debe ser mayor a 0.")
            return
    except ValueError:
        print("Error: ingresa un monto numérico válido.")
        return

    tasa = float(config["negocio"]["tasa_puntos_por_peso"])
    puntos_ganados = max(1, int(round(monto * tasa)))
    cliente.acumular_puntos(puntos_ganados)
    repo.registrar_compra(cliente, monto=monto, puntos_ganados=puntos_ganados)

    mensaje = construir_notificacion_pantalla(
        config["notificaciones"]["plantilla_compra"],
        {
            "nombre": cliente.nombre,
            "puntos_ganados": puntos_ganados,
            "negocio": config["negocio"]["nombre"],
            "saldo": cliente.puntos,
        },
    )
    print(f"Compra registrada (+{puntos_ganados} pts). Mensaje en pantalla -> {mensaje}")


def portal_cliente_y_codigo(repo: RepositorioRewards, config: dict) -> None:
    termino = input("Tu nombre o WhatsApp (10 dígitos): ").strip()
    coincidencias = repo.buscar_clientes(termino)
    if not coincidencias:
        print("No se encontró ninguna cuenta con ese nombre o WhatsApp.")
        return

    if len(coincidencias) == 1:
        cliente = coincidencias[0]
    else:
        print("Coincidencias encontradas:")
        for idx, c in enumerate(coincidencias, start=1):
            print(f"  {idx}) {c.nombre} ({c.whatsapp}) - {c.puntos} pts")
        try:
            sel_idx = int(input("Elige el número de cliente: ").strip())
            cliente = coincidencias[sel_idx - 1]
        except (ValueError, IndexError):
            print("Selección inválida.")
            return

    print(f"\n--- Portal de {cliente.nombre} | Saldo disponible: {cliente.puntos} pts ---")
    recompensas = repo.listar_recompensas(solo_activas=True)
    if not recompensas:
        print("No hay recompensas activas por el momento.")
        return

    for rec in recompensas:
        print(f"ID {rec.id_recompensa}: {rec.nombre} ({rec.costo_puntos} pts)")

    opcion = input("Ingresa el ID de la recompensa a canjear (o Enter para salir): ").strip()
    if not opcion:
        return

    try:
        id_rec = int(opcion)
    except ValueError:
        print("Error: ID de recompensa inválido.")
        return

    seleccion = next((r for r in recompensas if r.id_recompensa == id_rec), None)
    if seleccion is None:
        print("Error: recompensa no encontrada o inactiva.")
        return

    try:
        cliente.descontar_puntos(seleccion.costo_puntos)
    except ValueError as exc:
        print(f"No se pudo generar el código: {exc}")
        return

    horas_vigencia = int(config["negocio"]["vigencia_qr_horas"])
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
    repo.guardar_qr(qr)
    print(
        f"Código generado: {qr.codigo} | Recompensa: {seleccion.nombre} | Vigente hasta: {qr.expira_en.isoformat(timespec='seconds')}"
    )


def validar_codigo_en_sucursal(repo: RepositorioRewards, config: dict) -> None:
    codigo_str = input("Código a validar: ").strip().upper()
    qr = repo.obtener_qr(codigo_str)
    if qr is None:
        print("Código inexistente.")
        return

    cliente = repo.obtener_cliente_por_id(qr.cliente_id)
    if cliente is None:
        print("Error: cliente asociado no encontrado.")
        return

    if qr.estado == "utilizado":
        print("Bloqueado: este código ya fue utilizado.")
        return

    if qr.estado == "expirado" or qr.esta_vencido():
        if qr.estado != "expirado":
            qr.marcar_expirado()
            cliente.reintegrar_puntos(qr.puntos_reservados)
            detalle = f"Reintegro automático por código vencido {qr.codigo}"
            repo.actualizar_estado_qr_y_saldo(qr, cliente, reintegrar=True, detalle=detalle)
            mensaje = construir_notificacion_pantalla(
                config["notificaciones"]["plantilla_reintegro"],
                {
                    "nombre": cliente.nombre,
                    "codigo": qr.codigo,
                    "puntos": qr.puntos_reservados,
                    "saldo": cliente.puntos,
                },
            )
            print(f"Código vencido. Mensaje en pantalla -> {mensaje}")
        else:
            print("Este código ya estaba marcado como expirado.")
        return

    qr.marcar_utilizado()
    repo.actualizar_estado_qr_y_saldo(
        qr,
        cliente,
        reintegrar=False,
        detalle=f"Canje confirmado {qr.codigo}",
    )
    print(f"Canje confirmado para {cliente.nombre}. Entrega autorizada ({qr.puntos_reservados} pts).")


def buscar_cliente_e_historial(repo: RepositorioRewards) -> None:
    termino = input("Nombre o WhatsApp del cliente a buscar: ").strip()
    resultados = repo.buscar_clientes(termino)
    if not resultados:
        print("No se encontraron clientes con ese criterio.")
        return

    if len(resultados) == 1:
        cliente = resultados[0]
    else:
        for idx, c in enumerate(resultados, start=1):
            print(f"  {idx}) {c.nombre} ({c.whatsapp}) | Saldo: {c.puntos} pts")
        try:
            sel = int(input("Selecciona el número de cliente: ").strip())
            cliente = resultados[sel - 1]
        except (ValueError, IndexError):
            print("Selección inválida.")
            return

    print(f"\nCliente: {cliente.nombre} | WhatsApp: {cliente.whatsapp} | Saldo actual: {cliente.puntos} pts")
    historial = repo.consultar_historial_cliente(cliente.id_usuario)
    if not historial:
        print("Sin movimientos registrados.")
        return
    for mov in historial:
        print(f"  - [{mov['fecha']}] {mov['tipo']}: {mov['delta_puntos']} pts ({mov['detalle']})")


def panel_administrativo_y_reportes(repo: RepositorioRewards) -> None:
    admin = Administrador(id_usuario=1, nombre="Administración La Ventana")
    print(f"\n--- Panel Administrativo ({', '.join(admin.obtener_permisos())}) ---")
    print("1) Crear recompensa")
    print("2) Activar / desactivar recompensa")
    print("3) Importar clientes desde CSV")
    print("4) Ver reportes funcionales")
    print("5) Buscar cliente e historial")
    sub = input("Elige opción: ").strip()

    if sub == "1":
        nombre_rec = input("Nombre de la recompensa: ").strip()
        try:
            costo = int(input("Costo en puntos: ").strip())
            rec = repo.crear_recompensa(nombre_rec, costo, activa=True)
            print(f"Recompensa creada: #{rec.id_recompensa} - {rec.nombre} ({rec.costo_puntos} pts)")
        except ValueError as exc:
            print(f"Error: {exc}")
    elif sub == "2":
        for r in repo.listar_recompensas(solo_activas=False):
            print(f"ID {r.id_recompensa}: {r.nombre} | {r.costo_puntos} pts | Activa={r.activa}")
        try:
            id_r = int(input("ID de recompensa: ").strip())
            estado_txt = input("¿Activar? (s/n): ").strip().lower()
            ok = repo.cambiar_estado_recompensa(id_r, estado_txt == "s")
            print("Estado actualizado." if ok else "No se encontró esa recompensa.")
        except ValueError:
            print("Error: ID inválido.")
    elif sub == "3":
        ruta_default = Path(__file__).resolve().parent.parent / "datos" / "clientes_historicos.csv"
        ruta_txt = input(f"Ruta CSV [{ruta_default}]: ").strip()
        ruta_csv = Path(ruta_txt) if ruta_txt else ruta_default
        res = importar_clientes_csv(ruta_csv, repo)
        print(
            f"Importación -> Procesados: {res['procesados']} | Insertados: {res['insertados']} | Rechazados: {res['rechazados']}"
        )
        for err in res["errores"][:5]:
            print(f"  - {err}")
    elif sub == "4":
        movs = convertir_movimientos(repo.consultar_movimientos())
        emitidos = aplicar_funcion_reporte(movs, total_puntos_emitidos)
        redimidos = aplicar_funcion_reporte(movs, total_puntos_redimidos)
        reintegrados = aplicar_funcion_reporte(movs, total_puntos_reintegrados)
        print(
            f"Puntos emitidos: {emitidos} | Redimidos: {redimidos} | Reintegrados: {reintegrados} | Balance neto: {emitidos - redimidos}"
        )
        print("Ranking de recompensas canjeadas:")
        for item in ranking_recompensas_inmutable(repo.consultar_canjes_por_recompensa()):
            print(f"  * {item.recompensa}: {item.total_canjes} canjes ({item.puntos_canjeados} pts)")
    elif sub == "5":
        buscar_cliente_e_historial(repo)
    else:
        print("Opción inválida.")


def ejecutar_app() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    config = cargar_configuracion(base_dir / "config.toml")
    repo = RepositorioRewards(base_dir / "persistencia" / "la_ventana_rewards.db")
    cargar_catalogo_inicial(repo)

    while True:
        print(f"\n=== {config['negocio']['nombre']} Rewards ===")
        print("1. Kiosco: Registrar cliente")
        print("2. Caja: Registrar compra y mostrar mensaje")
        print("3. Portal Cliente: Consultar puntos, historial y generar código")
        print("4. Sucursal: Validar código o reintegrar vencido")
        print("5. Administración y Reportes")
        print("0. Salir")
        opcion = input("Selecciona una opción: ").strip()

        if opcion == "1":
            registrar_cliente_kiosco(repo)
        elif opcion == "2":
            registrar_compra_flujo(repo, config)
        elif opcion == "3":
            portal_cliente_y_codigo(repo, config)
        elif opcion == "4":
            validar_codigo_en_sucursal(repo, config)
        elif opcion == "5":
            panel_administrativo_y_reportes(repo)
        elif opcion == "0":
            print("Cerrando sistema. ¡Hasta luego!")
            break
        else:
            print("Opción no válida, intenta de nuevo.")


if __name__ == "__main__":
    ejecutar_app()