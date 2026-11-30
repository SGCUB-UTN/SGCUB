import csv
from io import StringIO

BOM = "﻿".encode("utf-8")
CSV_HEADERS = [
    "Apellido y Nombre", "DNI", "N° Socio", "Tipo", "Categoría", "Estado del socio", "Email",
    "Cuotas vencidas", "Monto adeudado", "Capital", "Recargos", "Días de mora", "Cuotas del período", "Deuda del período",
]


def delinquency_csv_filename(report):
    return f"reporte-morosidad-{report['fecha']:%Y%m%d-%H%M}.csv"


def csv_amount(value):
    return f"{value:.2f}".replace(".", ",")


def render_delinquency_csv(report):
    buffer = StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(CSV_HEADERS)
    for row in report["filas"]:
        writer.writerow([
            f"{row['apellido']}, {row['nombre']}", row["dni"], row["numero_socio"] or "", row["tipo"],
            row["categorias"] if row["tipo"] == "Jugador" else "",
            "Activo" if row["socio_activo"] else "De baja", row["email"],
            row["cuotas_vencidas"], csv_amount(row["monto_adeudado"]), csv_amount(row["capital"]),
            csv_amount(row["recargos"]), row["dias_mora"], row["cuotas_periodo"], csv_amount(row["monto_periodo"]),
        ])
    return BOM + buffer.getvalue().encode("utf-8")
