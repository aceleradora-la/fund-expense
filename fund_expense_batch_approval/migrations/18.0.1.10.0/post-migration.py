# Copyright 2026 aceleradora.la
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Los viajes no llevan la conformidad del Gerente."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    travel = env.ref(
        "fund_expense_report.fund_expense_type_travel", raise_if_not_found=False
    )
    if travel:
        travel.batch_conformity = False
