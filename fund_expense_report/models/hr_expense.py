# Copyright 2026 aceleradora.la
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import Command, api, fields, models
from odoo.exceptions import UserError, ValidationError


# Gastos / Todos los aprobadores (lo tiene Administración): carga lo que paga
# la empresa.
FUND_ADMIN_GROUP = "hr_expense.group_hr_expense_user"


class HrExpense(models.Model):
    _inherit = "hr.expense"

    def _default_payment_mode(self):
        # El anticipo es siempre al empleado (lo exige hr_expense_advance_clearing).
        if self.env.context.get("default_advance"):
            return "own_account"
        # Renglón nuevo en un Anexo que ya tiene renglones: el mismo pagador
        # (el núcleo no deja mezclar).
        sheet_payment_mode = self.env.context.get("fund_sheet_payment_mode")
        if sheet_payment_mode:
            return sheet_payment_mode
        # El que propone el tipo de rendición (p. ej. Viajes, el empleado).
        type_id = self.env.context.get("default_fund_type_id")
        type_payment_mode = (
            type_id and self.env["fund.expense.type"].browse(type_id).payment_mode
        )
        if type_payment_mode:
            return type_payment_mode
        # Administración carga lo que paga la empresa; el empleado que sube sus
        # tickets (también desde el celular), lo que pagó él.
        if self.env.user.has_group(FUND_ADMIN_GROUP):
            return "company_account"
        return "own_account"

    payment_mode = fields.Selection(default=_default_payment_mode)
    fund_type_id = fields.Many2one(
        comodel_name="fund.expense.type",
        string="Tipo de rendición",
        compute="_compute_fund_type_id",
        store=True,
        readonly=False,
        ondelete="restrict",
        help="En un Anexo, el del Anexo. *Crear reporte* arma uno por tipo.",
    )
    fund_allow_prepaid = fields.Boolean(related="fund_type_id.allow_prepaid")
    fund_allow_no_receipt = fields.Boolean(related="fund_type_id.allow_no_receipt")
    fund_prepaid = fields.Boolean(
        string="Ya pagado por la empresa",
        tracking=True,
        help="La empresa lo pagó antes del viaje (p. ej. hotel o pasajes): se "
        "informa con importe 0, sin comprobante, y no genera factura ni asiento.",
    )
    fund_no_receipt = fields.Boolean(
        string="Sin comprobante fiscal",
        tracking=True,
        help="No hay factura ni ticket con número (p. ej. Uber). Hay que adjuntar "
        "el recibo.",
    )
    fund_claimed_amount_currency = fields.Monetary(
        string="Importe rendido",
        currency_field="currency_id",
        readonly=True,
        copy=False,
        help="Lo que rindió el empleado al enviar el Anexo. El total del gasto es "
        "el importe aprobado.",
    )
    fund_claimed_amount = fields.Monetary(
        string="Rendido",
        currency_field="company_currency_id",
        readonly=True,
        copy=False,
    )
    fund_event = fields.Char(
        string="Viaje o evento",
        help="Para juntar en un mismo Anexo los gastos de un viaje o un evento. "
        "Si todos los gastos de un reporte tienen el mismo, es su concepto.",
    )
    receipt_number = fields.Char(
        string="N° de comprobante",
        copy=False,
        help="Número del comprobante (factura, ticket o recibo) que respalda el gasto.",
    )
    # vendor_id ya existe en el núcleo; en las rendiciones se usa siempre,
    # no solo cuando paga la empresa.
    vendor_vat = fields.Char(
        string="CUIT del proveedor",
        related="vendor_id.vat",
    )

    @api.depends("sheet_id.fund_type_id")
    def _compute_fund_type_id(self):
        default_type = self.env["fund.expense.type"]._get_default()
        for expense in self:
            expense.fund_type_id = (
                expense.sheet_id.fund_type_id or expense.fund_type_id or default_type
            )

    @api.onchange("fund_type_id")
    def _onchange_fund_type_id(self):
        if not self.advance and not self.sheet_id and self.fund_type_id.payment_mode:
            self.payment_mode = self.fund_type_id.payment_mode
        if not self.fund_type_id.allow_prepaid:
            self.fund_prepaid = False
        if not self.fund_type_id.allow_no_receipt:
            self.fund_no_receipt = False

    @api.onchange("fund_prepaid")
    def _onchange_fund_prepaid(self):
        if self.fund_prepaid:
            self.fund_no_receipt = False
            self.receipt_number = False
            self.total_amount_currency = 0.0
            self.total_amount = 0.0

    @api.onchange("fund_no_receipt")
    def _onchange_fund_no_receipt(self):
        if self.fund_no_receipt:
            self.receipt_number = False

    @api.constrains("fund_prepaid", "total_amount_currency")
    def _check_fund_prepaid(self):
        for expense in self.filtered("fund_prepaid"):
            if not expense.currency_id.is_zero(expense.total_amount_currency):
                raise ValidationError(
                    self.env._(
                        "«%s» ya lo pagó la empresa: va con importe 0. Si su "
                        "categoría tiene un costo fijo, usá otra.",
                        expense.name,
                    )
                )

    @api.model
    def _fund_expense_prepaid_vals(self, vals):
        """Ya pagado por la empresa: siempre en 0, venga de donde venga."""
        if not vals.get("fund_prepaid"):
            return vals
        vals = dict(vals, total_amount_currency=0.0)
        vals.pop("total_amount", None)
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        return super().create(
            [self._fund_expense_prepaid_vals(vals) for vals in vals_list]
        )

    @api.depends("total_amount", "total_amount_currency")
    def _compute_price_unit(self):
        # El núcleo no recalcula el precio de un gasto ya enviado: si lo corrige
        # quien lo está revisando, el asiento saldría con el importe viejo.
        res = super()._compute_price_unit()
        for expense in self.filtered(lambda expense: expense.state == "submitted"):
            if expense.quantity and not expense._needs_product_price_computation():
                expense.price_unit = expense.company_currency_id.round(
                    expense.total_amount / expense.quantity
                )
        return res

    def check_amount_not_zero(self, vals):
        # El núcleo no admite un gasto en 0 dentro de un reporte. Acá sí, si ya
        # lo pagó la empresa o si Administración no reconoce lo rendido.
        allowed = self.filtered(
            lambda expense: vals.get("fund_prepaid", expense.fund_prepaid)
            or (
                expense.sheet_id.approval_state == "submit"
                and expense.fund_claimed_amount_currency
            )
        )
        return super(HrExpense, self - allowed).check_amount_not_zero(vals)

    def _fund_expense_is_zero(self):
        self.ensure_one()
        return self.company_currency_id.is_zero(self.total_amount)

    def _fund_expense_missing_analytic(self):
        """Gastos sin la distribución analítica que exige su cuenta contable.

        Con las reglas de los planes para el comprobante que generan (factura, o
        asiento si rinden un anticipo), no con las de Gastos. Los que están en 0
        no se contabilizan.
        """
        missing = self.browse()
        for expense in self.sudo():
            if expense._fund_expense_is_zero():
                continue
            sheet = expense.sheet_id
            is_entry = sheet.advance_sheet_id and sheet.payment_mode == "own_account"
            try:
                expense.with_context(validate_analytic=True)._validate_distribution(
                    company_id=expense.company_id.id,
                    product=expense.product_id.id,
                    account=expense._get_base_account().id,
                    business_domain="general" if is_entry else "bill",
                )
            except ValidationError:
                missing |= expense
        return missing

    def _fund_expense_claimed(self):
        """Importe rendido, en la moneda de la compañía. Un gasto que agregó
        Administración después del envío vale lo mismo en las dos columnas."""
        self.ensure_one()
        return self.fund_claimed_amount or self.total_amount

    def write(self, vals):
        vals = self._fund_expense_prepaid_vals(vals)
        # Administración, en su paso de revisión, corrige también los renglones:
        # hr_expense_tier_validation los bloquea mientras el Anexo está en
        # aprobación.
        editable = self.filtered(
            lambda expense: expense.sheet_id
            and expense.sheet_id._fund_expense_reviewer_can_edit()
        )
        if not editable:
            return super().write(vals)
        res = super(HrExpense, editable.with_context(skip_validation_check=True)).write(
            vals
        )
        if self - editable:
            res = super(HrExpense, self - editable).write(vals) and res
        return res

    def _fund_expense_vendor(self):
        """Proveedor de la factura: el del gasto o el de su categoría."""
        self.ensure_one()
        return self.vendor_id or self.product_id.fund_expense_vendor_id

    @api.depends("sheet_id.fund_bill_ids")
    def _compute_state(self):
        # El núcleo marca "hecho" solo si la hoja tiene asientos propios.
        res = super()._compute_state()
        for expense in self:
            if expense.sheet_id.state == "done":
                expense.state = "done"
        return res

    @api.onchange("advance")
    def onchange_advance(self):
        res = super().onchange_advance()
        if self.advance:
            self.payment_mode = "own_account"
        return res

    def _get_default_expense_sheet_values(self):
        """Un Anexo por tipo de rendición, con los gastos ya pagados por la
        empresa (el núcleo deja afuera los que están en 0)."""
        types = self.fund_type_id.sorted()
        values = []
        for fund_type in types or [types]:
            expenses = self.filtered(
                lambda expense, t=fund_type: (expense.fund_type_id or types[:1]) == t
            )
            prepaid = expenses.filtered("fund_prepaid")
            type_values = (
                (expenses - prepaid)._fund_expense_paid_sheet_values()
                if expenses - prepaid
                else []
            )
            if prepaid:
                prepaid._fund_expense_add_prepaid(type_values)
            for vals in type_values:
                if fund_type:
                    vals["fund_type_id"] = fund_type.id
                if len(types) > 1 and not vals.get("name"):
                    # Con un solo Anexo, el concepto lo pide el formulario.
                    vals["name"] = fund_type.name
            values += type_values
        return values

    def _fund_expense_add_prepaid(self, values):
        """Sumar estos gastos (ya pagados) al primer Anexo de `values` (el del
        empleado, si hay dos), o a uno nuevo si no hay otros gastos."""
        if any(expense.state != "draft" or expense.sheet_id for expense in self):
            raise UserError(self.env._("Hay gastos que ya están en otro Anexo."))
        if len(self.employee_id) != 1 or len(self.company_id) != 1:
            raise UserError(
                self.env._("Un Anexo es de un solo empleado y una sola compañía.")
            )
        if not values:
            values.append(
                {
                    "company_id": self.company_id.id,
                    "employee_id": self.employee_id.id,
                    "name": self.env["hr.expense.sheet"]._get_default_sheet_name(self),
                    "expense_line_ids": [Command.set([])],
                    "state": "draft",
                }
            )
        # El núcleo no deja mezclar pagadores: llevan el del resto.
        target = values[0]
        expense_ids = target["expense_line_ids"][0][2]
        payment_mode = self.browse(expense_ids[:1]).payment_mode or "own_account"
        self.filtered(
            lambda expense: expense.payment_mode != payment_mode
        ).payment_mode = payment_mode
        target["expense_line_ids"] = [Command.set([*expense_ids, *self.ids])]

    def _fund_expense_paid_sheet_values(self):
        # Si los gastos elegidos mezclan pagadores, el núcleo arma dos Anexos:
        # se los distingue en el concepto.
        values = super()._get_default_expense_sheet_values()
        if len(values) > 1:
            labels = {
                "company_account": self.env._("Paga la empresa"),
                "own_account": self.env._("Reintegro"),
            }
            for vals in values:
                expense_ids = vals["expense_line_ids"][0][2]
                payment_mode = self.browse(expense_ids[:1]).payment_mode
                if vals.get("name") and payment_mode in labels:
                    vals["name"] = f"{vals['name']} - {labels[payment_mode]}"
        return values

    def _fund_expense_prepare_bill_line_vals(self):
        """Renglón de la factura del proveedor.

        Sin expense_id: con ese campo el núcleo toma el precio como impuesto
        incluido, y Administración tiene que poder corregir precio e impuestos
        como en cualquier factura. Por eso va el importe sin impuestos.
        """
        self.ensure_one()
        return {
            "name": self.name,
            "product_id": self.product_id.id,
            "account_id": self._get_base_account().id,
            "quantity": 1,
            "price_unit": self.untaxed_amount_currency,
            "tax_ids": [Command.set(self.tax_ids.ids)],
            "analytic_distribution": self.analytic_distribution,
        }
