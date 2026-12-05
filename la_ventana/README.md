# La Ventana Rewards

Sistema de fidelización en Python 3.11+ para **La Ventana** con SQLite, `config.toml`, códigos QR con vigencia y reintegro automático, y reportes analíticos.

## Instalación y ejecución (5 pasos)

1. Verifica tener instalado **Python 3.11 o superior** (`python --version`).
2. Descarga o descomprime la carpeta del proyecto y abre una terminal en `la_ventana_rewards/`.
3. *(Opcional)* Crea y activa un entorno virtual: `python -m venv .venv` y actívalo.
4. Genera los datos de muestra (320 registros): `python datos/generar_datos.py`.
5. Ejecuta el sistema: `python -m app.main`.