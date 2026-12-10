# Copyright 2026 aceleradora.la
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import api, fields, models

# Nombres que entran en el cartel antes de resumir con "y N más".
HOLDER_NAMES_LIMIT = 6


class FundExpenseApprovalHolder(models.AbstractModel):
    """Cartel "quién tiene la firma" de los documentos con aprobación por niveles.

    Mismo criterio que el cartel de Expedientes: al abrir el documento se ve
    qué paso falta y quiénes lo tienen que firmar. Con "Aprobar en secuencia"
    firma solo el nivel en turno (el de menor secuencia entre los abiertos),
    igual que `tier.validation._get_sequences_to_approve`.
    """

    _name = "fund.expense.approval.holder"
    _description = "Quién tiene la firma (aprobación por niveles)"

    fund_approval_holder_state = fields.Selection(
        selection=[("pending", "Esperando aprobación"), ("rejected", "Rechazado")],
        string="Situación de la aprobación",
        compute="_compute_fund_approval_holder",
    )
    fund_approval_holder_summary = fields.Char(
        string="Quién tiene la firma",
        compute="_compute_fund_approval_holder",
    )

    def _fund_approval_turn_reviews(self):
        """Revisiones a las que les toca firmar ahora."""
        self.ensure_one()
        open_reviews = self.review_ids.filtered(
            lambda r: r.status in ("waiting", "pending")
        )
        if not open_reviews:
            return open_reviews
        turn = min(open_reviews.mapped("sequence"))
        return open_reviews.filtered(
            lambda r: not r.approve_sequence or r.sequence == turn
        )

    @api.model
    def _fund_approval_names(self, users):
        names = users.mapped("name")
        if len(names) > HOLDER_NAMES_LIMIT:
            return self.env._(
                "%(names)s y %(extra)s más",
                names=", ".join(names[:HOLDER_NAMES_LIMIT]),
                extra=len(names) - HOLDER_NAMES_LIMIT,
            )
        return ", ".join(names)

    @api.model
    def _fund_approval_steps(self, reviews):
        """«Paso 1» y «Paso 2», en el orden en que se firman."""
        steps = reviews.sorted("sequence").mapped(
            lambda r: r.name or r.definition_id.name or ""
        )
        steps = [step for step in dict.fromkeys(steps) if step]
        return self.env._(" y ").join(f"«{step}»" for step in steps)

    @api.depends(
        "review_ids.status",
        "review_ids.sequence",
        "review_ids.reviewer_ids",
        "review_ids.done_by",
    )
    def _compute_fund_approval_holder(self):
        for rec in self:
            state = summary = False
            rejected = rec.review_ids.filtered(lambda r: r.status == "rejected")
            turn = rec._fund_approval_turn_reviews()
            if rejected:
                state = "rejected"
                summary = self.env._(
                    "Rechazado en %(steps)s por: %(users)s",
                    steps=rec._fund_approval_steps(rejected),
                    users=rec._fund_approval_names(rejected.mapped("done_by"))
                    or "-",
                )
            elif turn:
                state = "pending"
                summary = self.env._(
                    "Esperando aprobación de %(steps)s: %(users)s",
                    steps=rec._fund_approval_steps(turn),
                    users=rec._fund_approval_names(turn.mapped("reviewer_ids"))
                    or self.env._("sin aprobadores asignados"),
                )
            rec.fund_approval_holder_state = state
            rec.fund_approval_holder_summary = summary
