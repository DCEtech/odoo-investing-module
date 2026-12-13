"""Synthetic Trade Republic documents (invented data, real document structure).

Replace or extend with anonymized real documents when available.
"""

from io import BytesIO

HEADER = """TRADE REPUBLIC BANK GMBH BRUNNENSTRASSE 19-21 10119 BERLIN
Nombre Apellido PÁGINA 1 de 1
Calle Inventada 1FECHA {doc_date}
28000 Ciudad ORDEN aaaa-0001
EJECUCIÓN {exec_id}
CUENTA DE VALORES 0000000000
"""

FOOTER = """Este documento ha sido creado automáticamente y por lo tanto no necesita firma.
Trade Republic Bank GmbH www.traderepublic.com
ABRE / {doc_date} / 12345678 / ffff-0000"""

BUY_APPLE = (
    HEADER.format(doc_date="03.02.2025", exec_id="b001-0001")
    + """LIQUIDACIÓN DE VALORES
RESUMEN
Market-OrderCompra el día 03.02.2025 a las 11:15 (Europe/Berlin).
POSICIÓN CANTIDAD COTIZACIÓN IMPORTE
Apple Inc. 1 tít. 180,00 EUR 180,00 EUR
Registered Shares o.N.
ISIN: US0378331005
TOTAL 180,00 EUR
CUENTA
POSICIÓN IMPORTE
Tarifa plana por costes del servicio de ejecución de terceros -1,00 EUR
TOTAL 181,00 EUR
RESERVA
CUENTA DE EFECTIVO FECHA VALOR IMPORTE
ES0000000000000000000000 05.02.2025 -181,00 EUR
"""
    + FOOTER.format(doc_date="03.02.2025")
)

SELL_WORLD = (
    HEADER.format(doc_date="15.09.2025", exec_id="5e11-0002")
    + """LIQUIDACIÓN DE VALORES
RESUMEN
Market-OrderVenta a día 15.09.2025, a las 16:15 (Europe/Berlin) en Lang & Schwarz Exchange.
POSICIÓN CANTIDAD COTIZACIÓN IMPORTE
iShsIII-Core MSCI World U.ETF 1 tít. 95,50 EUR 95,50 EUR
ISIN: IE00B4L5Y983
TOTAL 95,50 EUR
CUENTA
POSICIÓN IMPORTE
Tarifa plana por costes del servicio de ejecución de terceros -1,00 EUR
TOTAL 94,50 EUR
"""
    + FOOTER.format(doc_date="15.09.2025")
)

SAVINGS_PLAN_2026 = """TRADE REPUBLIC BANK GMBH
Nombre Apellido PÁGINA 1 de 1
28000 Ciudad EJECUCIÓN 9a9a-0003
PLAN DE INVERSIÓN 1234-abcd
CUENTA DE VALORES 0000000000
LIQUIDACIÓN DE VALORES DEL PLAN DE INVERSIÓN
DESCRIPCIÓN
Ejecución del plan de inversión el 02.02.2026 en Lang und Schwarz Exchange.
POSICIÓN CANTIDAD COTIZACIÓN PROMEDIO IMPORTE
FTSE All-World USD (Acc) 13,812155 7,240 EUR 100,00 EUR
ISIN: IE000716YHJ7
TOTAL 100,00 EUR
RESERVA
CUENTA DE EFECTIVO FECHA VALOR IMPORTE
ES0000000000000000000000 2026-02-04 -100,00 EUR
Trade Republic Bank GmbH, Sucursal en España www.traderepublic.es"""

DIVIDEND_USD = """TRADE REPUBLIC BANK GMBH
Nombre Apellido PÁGINA 1 de 1
Calle Inventada 1FECHA 14.03.2025
CUENTA DE VALORES 0000000000
DIVIDENDO
RESUMEN
Dividendo con fecha ex-cupón 10.03.2025.
POSICIÓN CANTIDAD RENDIMIENTO IMPORTE
Coca-Cola Co. 40 tít. 0,25 USD 10,00 USD
ISIN: US1912161007
TOTAL 10,00 USD
CUENTA
POSICIÓN IMPORTE
Retención en origen -1,50 USD
Subtotal 8,50 USD
Subtotal 1,25 EUR/USD 6,80 EUR
TOTAL 6,80 EUR
RESERVA
CUENTA DE EFECTIVO FECHA VALOR IMPORTE
ES0000000000000000000000 14.03.2025 6,80 EUR
ABRE / 14.03.2025 / 87654321 / d1d1-0004"""


CRYPTO_BUY_BTC = """TRADE REPUBLIC BANK GMBH, SUCURSAL EN ESPAÑA C/ INVENTADA 1, MADRID
FECHA 01.07.2025
ORDEN cccc-0001
EJECUCIÓN c0c0-0005
CARTERA DE
CRIPTOMONEDAS
CUENTA DE VALORES 0000000000
Página 1 de 1
LIQUIDACIÓN DE TRANSACCIÓN CON CRIPTOMONEDAS
DESCRIPCIÓN
Orden de mercado Comprar el 01.07.2025, a las 12:00 (Europe/Berlin) en operaciones extrabursátiles.
POSICIÓN CANTIDAD PRECIO IMPORTE
Bitcoin (BTC) 0,001 tít. 60.000,00 EUR 60,00 EUR
TOTAL 60,00 EUR
FACTURA
POSICIÓN IMPORTE
Costes del servicio de ejecución de terceros -1,00 EUR
TOTAL -61,00 EUR
RESERVA
CUENTA DE EFECTIVO FECHA VALOR IMPORTE
ES0000000000000000000000 01.07.2025 -61,00 EUR"""


def to_pdf(text: str) -> bytes:
    """Render text into a real PDF (reportlab ships with Odoo)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    y = 800
    for line in text.splitlines():
        pdf.drawString(30, y, line)
        y -= 14
    pdf.save()
    return buffer.getvalue()
