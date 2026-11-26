# Copyright 2026 aceleradora.la
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    fund_expense_vendor_id = fields.Many2one(
        comodel_name="res.partner",
        string="Proveedor por defecto (rendiciones)",
        company_dependent=True,
        help="En un Anexo pagado por la empresa, la factura de un gasto de esta "
        "categoría sin proveedor se carga a este.",
    )
