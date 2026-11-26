# Copyright 2026 aceleradora.la
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import fields, models


class TierDefinition(models.Model):
    _inherit = "tier.definition"

    # Qué paso del Anexo I es cada nivel. El PDF completa las firmas 2 y 3
    # con quien aprobó ese nivel, y el puente decide cuándo aplica cada uno.
    # Así no depende del orden ni del nombre.
    fund_expense_signature = fields.Selection(
        selection=[
            ("admin", "1. Revisión de Administración (no va en el PDF)"),
            ("area", "2. Responsable del área"),
            ("afm", "3. Gerencia Adm. y Fin."),
        ],
        string="Paso del Anexo I",
        help="En las rendiciones de fondos (hojas de gastos), qué paso es este "
        "nivel.\n"
        "- Revisión de Administración: se saltea si el Anexo lo creó alguien "
        "del grupo Rendiciones: Administración.\n"
        "- Responsable del área: solo si Administración tildó «Requiere "
        "aprobación del área».\n"
        "- Gerencia Adm. y Fin.: según el dominio del nivel.",
    )
