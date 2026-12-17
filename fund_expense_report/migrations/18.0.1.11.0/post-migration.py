# Copyright 2026 aceleradora.la
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Los Anexos y gastos que ya existían son del tipo Fondo fijo.

    Por SQL: los Anexos enviados o aprobados no se pueden escribir.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    fixed_fund = env.ref("fund_expense_report.fund_expense_type_fixed_fund")
    env.flush_all()
    for table in ("hr_expense_sheet", "hr_expense"):
        cr.execute(
            f"UPDATE {table} SET fund_type_id = %s WHERE fund_type_id IS NULL",
            (fixed_fund.id,),
        )
    env.invalidate_all()
