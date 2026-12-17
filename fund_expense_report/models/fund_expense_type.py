# Copyright 2026 aceleradora.la
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import api, fields, models


class FundExpenseType(models.Model):
    """Tipo de rendición: qué PDF imprime el Anexo y qué admite."""

    _name = "fund.expense.type"
    _description = "Tipo de rendición"
    _order = "sequence, id"

    name = fields.Char(string="Nombre", required=True, translate=True)
    sequence = fields.Integer(
        string="Secuencia",
        default=10,
        help="El primero de la lista es el que se propone.",
    )
    active = fields.Boolean(string="Activo", default=True)
    report_id = fields.Many2one(
        comodel_name="ir.actions.report",
        string="PDF del Anexo",
        required=True,
        ondelete="restrict",
        domain=[("model", "=", "hr.expense.sheet")],
        help="El pedido de un anticipo imprime siempre el Anexo I.",
    )
    payment_mode = fields.Selection(
        selection=[
            ("own_account", "Empleado (a reembolsar)"),
            ("company_account", "Empresa"),
        ],
        string="Pagado por",
        help="Lo que se propone en los gastos. Vacío: según quién carga "
        "(Administración, la empresa; el empleado, él).",
    )
    allow_prepaid = fields.Boolean(
        string="Admite gastos ya pagados por la empresa",
        help="Gastos que solo se informan, con importe 0 y sin comprobante: la "
        "empresa los pagó antes (p. ej. hotel o pasajes).",
    )
    allow_no_receipt = fields.Boolean(
        string="Admite gastos sin comprobante fiscal",
        help="No piden N° de comprobante, pero sí el recibo adjunto.",
    )
    use_approved_amount = fields.Boolean(
        string="Importe rendido y aprobado",
        help="Al enviar se guarda el importe rendido. Administración, en su "
        "revisión, ajusta el aprobado, que es el que se paga.",
    )
    use_itinerary = fields.Boolean(string="Lleva itinerario")

    @api.model
    def _get_default(self):
        return self.search([], limit=1)
