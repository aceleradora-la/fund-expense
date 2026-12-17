# Copyright 2026 aceleradora.la
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import api, fields, models
from odoo.exceptions import UserError


class FundExpenseLeg(models.Model):
    """Tramo del itinerario (Sección V del Anexo II). Solo informa.

    Fecha y hora van separadas: es la hora local de cada ciudad, que no hay que
    convertir a la zona horaria de quien mira o imprime.
    """

    _name = "fund.expense.leg"
    _description = "Tramo del itinerario de una rendición"
    _order = "departure_date, departure_hour, id"

    sheet_id = fields.Many2one(
        comodel_name="hr.expense.sheet",
        string="Anexo",
        required=True,
        ondelete="cascade",
        index=True,
    )
    origin = fields.Char(string="Partida", required=True)
    destination = fields.Char(string="Llegada", required=True)
    travel_mode = fields.Selection(
        selection=[
            ("plane", "Avión"),
            ("bus", "Micro"),
            ("train", "Tren"),
            ("car", "Auto"),
            ("ship", "Barco"),
            ("other", "Otro"),
        ],
        string="Modo de viaje",
    )
    departure_date = fields.Date(string="Fecha de partida", required=True)
    departure_hour = fields.Float(string="Hora de partida")
    arrival_date = fields.Date(string="Fecha de llegada")
    arrival_hour = fields.Float(string="Hora de llegada")

    _sql_constraints = [
        (
            "arrival_after_departure",
            "CHECK(arrival_date IS NULL OR arrival_date >= departure_date)",
            "La llegada no puede ser anterior a la partida.",
        ),
    ]

    @api.onchange("departure_date")
    def _onchange_departure_date(self):
        if self.departure_date and not self.arrival_date:
            self.arrival_date = self.departure_date

    def _check_sheet_editable(self):
        """Con el Anexo enviado, lo corrige solo quien lo está revisando."""
        if self.env.su:
            return
        for sheet in self.sheet_id:
            if sheet.approval_state and not sheet._fund_expense_reviewer_can_edit():
                raise UserError(
                    self.env._(
                        "El Anexo «%s» ya fue enviado: no se puede cambiar el "
                        "itinerario.",
                        sheet.name,
                    )
                )

    @api.model_create_multi
    def create(self, vals_list):
        legs = super().create(vals_list)
        legs._check_sheet_editable()
        return legs

    def write(self, vals):
        self._check_sheet_editable()
        res = super().write(vals)
        if "sheet_id" in vals:
            self._check_sheet_editable()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_sent(self):
        self._check_sheet_editable()
