# Copyright 2026 aceleradora.la
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import fields, models

# Secciones I a III del Anexo II (la IV son los adelantos y la V, el itinerario).
FUND_EXPENSE_SECTIONS = [
    ("lodging", "I. Alojamiento"),
    ("food", "II. Alimento"),
    ("transport", "III. Pasajes, tasa de embarque, otros"),
]


class ProductTemplate(models.Model):
    _inherit = "product.template"

    fund_expense_vendor_id = fields.Many2one(
        comodel_name="res.partner",
        string="Proveedor por defecto (rendiciones)",
        company_dependent=True,
        help="En un Anexo pagado por la empresa, la factura de un gasto de esta "
        "categoría sin proveedor se carga a este.",
    )
    fund_expense_section = fields.Selection(
        selection=FUND_EXPENSE_SECTIONS,
        string="Sección del Anexo II",
        help="En qué sección de la rendición de viajes van los gastos de esta "
        "categoría. Sin definir, en la III.",
    )
