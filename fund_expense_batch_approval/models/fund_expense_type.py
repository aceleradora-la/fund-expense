# Copyright 2026 aceleradora.la
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import fields, models


class FundExpenseType(models.Model):
    _inherit = "fund.expense.type"

    batch_conformity = fields.Boolean(
        string="Lleva conformidad del Gerente",
        default=True,
        help="Los Anexos aprobados de este tipo entran en la conformidad "
        "periódica. Los anticipos no entran nunca.",
    )
