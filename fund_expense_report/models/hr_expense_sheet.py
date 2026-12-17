# Copyright 2026 aceleradora.la
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from collections import defaultdict

from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.misc import clean_context, format_amount, format_date

from .account_journal import FUND_SOURCES
from .product_template import FUND_EXPENSE_SECTIONS

AFM_GROUP = "fund_expense_report.group_fund_expense_afm"
ADMIN_GROUP = "fund_expense_report.group_fund_expense_admin"
# Lo que Administración define sobre la firma del área, también con el Anexo
# en aprobación.
AREA_FIELDS = {"fund_area_approval", "department_manager_user_id"}
# El pedido de fondos, y lo que se imprime si el tipo no dice otra cosa.
ANEXO_I_REPORT = "fund_expense_report.action_report_fund_expense_anexo"


class HrExpenseSheet(models.Model):
    _name = "hr.expense.sheet"
    _inherit = ["hr.expense.sheet", "fund.expense.approval.holder"]

    fund_type_id = fields.Many2one(
        comodel_name="fund.expense.type",
        string="Tipo de rendición",
        default=lambda self: self.env["fund.expense.type"]._get_default(),
        ondelete="restrict",
        tracking=True,
        help="Define qué PDF imprime el Anexo y qué admite.",
    )
    fund_allow_prepaid = fields.Boolean(related="fund_type_id.allow_prepaid")
    fund_allow_no_receipt = fields.Boolean(related="fund_type_id.allow_no_receipt")
    fund_use_approved_amount = fields.Boolean(
        related="fund_type_id.use_approved_amount"
    )
    fund_use_itinerary = fields.Boolean(related="fund_type_id.use_itinerary")
    fund_report_id = fields.Many2one(
        comodel_name="ir.actions.report",
        string="PDF del Anexo",
        compute="_compute_fund_report_id",
        help="De los Anexos, el menú Imprimir ofrece solo este.",
    )
    fund_leg_ids = fields.One2many(
        comodel_name="fund.expense.leg",
        inverse_name="sheet_id",
        string="Itinerario",
        copy=False,
    )
    fund_travel_days = fields.Integer(
        string="Total de días",
        compute="_compute_fund_travel_days",
        help="De la primera partida a la última llegada, contando ambos días.",
    )
    fund_advance_amount = fields.Monetary(
        string="Adelanto recibido",
        compute="_compute_fund_advance_amount",
        store=True,
        compute_sudo=True,
        help="Lo que faltaba rendir del anticipo al aprobarse este Anexo.",
    )
    fund_to_reimburse = fields.Monetary(
        string="A reintegrar al empleado", compute="_compute_fund_balance"
    )
    fund_to_return = fields.Monetary(
        string="A devolver por el empleado", compute="_compute_fund_balance"
    )
    fund_open_advance_notice = fields.Char(
        string="Anticipos sin rendir", compute="_compute_fund_open_advance_notice"
    )
    # hr_expense_advance_clearing la llama "Clear Advance", igual que el botón.
    advance_sheet_id = fields.Many2one(string="Anticipo a rendir")
    department_manager_user_id = fields.Many2one(
        comodel_name="res.users",
        string="Responsable del área",
        compute="_compute_department_manager_user_id",
        store=True,
        readonly=False,
        index=True,
        tracking=True,
        domain=[("share", "=", False)],
        help="Quién firma como responsable del área, si Administración lo pide. "
        "Se propone el responsable del departamento del empleado (vacío si pide "
        "el propio responsable) y Administración lo puede cambiar.",
    )
    fund_area_approval = fields.Boolean(
        string="Requiere aprobación del área",
        tracking=True,
        copy=False,
        help="Lo decide Administración: si está tildado, firma el responsable "
        "del área antes que Gerencia de Administración y Finanzas.",
    )
    fund_created_by_admin = fields.Boolean(
        string="Creado por Administración",
        compute="_compute_fund_created_by_admin",
        store=True,
        help="Lo creó alguien del grupo Rendiciones: Administración: se saltea "
        "la revisión de Administración.",
    )
    fund_expense_can_edit = fields.Boolean(
        compute="_compute_fund_expense_can_edit",
        help="Al usuario le toca ahora un nivel que permite editar el Anexo.",
    )
    fund_journal_id = fields.Many2one(
        comodel_name="account.journal",
        string="Fondo de pago",
        domain="[('type', 'in', ('bank', 'cash', 'credit')), "
        "('company_id', '=', company_id)]",
        check_company=True,
        tracking=True,
        help="Diario desde el que paga Administración: banco (fondo fijo, por "
        "transferencia), efectivo (caja chica) o tarjeta de crédito. Se propone al "
        "registrar el pago.",
    )
    fund_source = fields.Selection(
        selection=FUND_SOURCES,
        string="Fondos",
        compute="_compute_fund_source",
        store=True,
        help="Lo determina el diario desde el que se pagó (el «Fondo del Anexo I» "
        "de cada diario). Mientras no se pague, el Fondo de pago previsto. Si se "
        "pagó desde varios fondos, el de mayor importe.",
    )
    fund_bill_ids = fields.One2many(
        comodel_name="account.move",
        inverse_name="fund_expense_sheet_id",
        string="Facturas de proveedor",
        copy=False,
        help="Facturas precargadas al aprobar una hoja pagada por la empresa.",
    )
    fund_bill_count = fields.Integer(
        string="Facturas",
        compute="_compute_fund_bill_count",
        compute_sudo=True,
    )

    @api.depends("fund_type_id.report_id", "advance")
    def _compute_fund_report_id(self):
        anexo_i = self.env.ref(ANEXO_I_REPORT)
        for sheet in self:
            sheet.fund_report_id = (
                not sheet.advance and sheet.fund_type_id.report_id
            ) or anexo_i

    @api.depends("fund_leg_ids.departure_date", "fund_leg_ids.arrival_date")
    def _compute_fund_travel_days(self):
        for sheet in self:
            dates = [
                date
                for leg in sheet.fund_leg_ids
                for date in (leg.departure_date, leg.arrival_date)
                if date
            ]
            sheet.fund_travel_days = (max(dates) - min(dates)).days + 1 if dates else 0

    @api.depends("advance_sheet_id.clearing_residual", "approval_state")
    def _compute_fund_advance_amount(self):
        for sheet in self:
            if sheet.advance_sheet_id and sheet.approval_state in ("approve", "cancel"):
                # Al contabilizar, el saldo del anticipo baja: queda el que había.
                sheet.fund_advance_amount = sheet.fund_advance_amount
                continue
            sheet.fund_advance_amount = sheet.advance_sheet_id.clearing_residual

    @api.depends("fund_advance_amount", "total_amount")
    def _compute_fund_balance(self):
        for sheet in self:
            balance = sheet.total_amount - sheet.fund_advance_amount
            sheet.fund_to_reimburse = max(balance, 0.0)
            sheet.fund_to_return = max(-balance, 0.0)

    @api.depends(
        "employee_id", "advance", "advance_sheet_id", "payment_mode", "approval_state"
    )
    def _compute_fund_open_advance_notice(self):
        """Aviso (no bloquea): hay un anticipo sin rendir y no se lo vinculó."""
        for sheet in self:
            sheet.fund_open_advance_notice = False
            if (
                sheet.advance
                or sheet.advance_sheet_id
                or sheet.payment_mode == "company_account"
                or sheet.approval_state not in (False, "submit")
                or not sheet.employee_id
            ):
                continue
            advances = self.sudo().search(
                [
                    ("advance", "=", True),
                    ("employee_id", "in", sheet.employee_id._origin.ids),
                    ("clearing_residual", ">", 0.0),
                ]
            )
            sheet.fund_open_advance_notice = ", ".join(
                "%s (%s)"
                % (
                    advance.name,
                    format_amount(
                        self.env,
                        advance.clearing_residual,
                        advance.company_id.currency_id,
                    ),
                )
                for advance in advances
            )

    @api.onchange("fund_type_id")
    def _onchange_fund_type_id(self):
        payment_mode = self.fund_type_id.payment_mode
        if not payment_mode or self.advance or self.state != "draft":
            return
        for expense in self.expense_line_ids:
            if expense.payment_mode != payment_mode:
                expense.payment_mode = payment_mode

    def open_clear_advance(self):
        # La rendición es del mismo tipo que el anticipo.
        result = super().open_clear_advance()
        if self.fund_type_id:
            result["context"]["default_fund_type_id"] = self.fund_type_id.id
        return result

    def _get_default_sheet_name(self, expenses_to_report):
        """Concepto del Anexo armado con *Crear reporte*: el viaje o evento si
        todos los gastos tienen el mismo, o «Gastos de <mes>» si son de un mismo
        mes."""
        events = expenses_to_report.mapped(
            lambda expense: (expense.fund_event or "").strip()
        )
        if all(events) and len(set(events)) == 1:
            return events[0]
        dates = expenses_to_report.mapped("date")
        if (
            len(expenses_to_report) > 1
            and all(dates)
            and len({(date.year, date.month) for date in dates}) == 1
        ):
            month = format_date(self.env, dates[0], date_format="MMMM y")
            return self.env._("Gastos de %(month)s", month=month)
        return super()._get_default_sheet_name(expenses_to_report)

    @api.depends(
        "employee_id.department_id.manager_id.user_id",
        "employee_id.department_id.manager_id.user_id.groups_id",
    )
    def _compute_department_manager_user_id(self):
        for sheet in self:
            if sheet.approval_state and sheet.department_manager_user_id:
                # Enviado: queda el que eligió o confirmó Administración.
                sheet.department_manager_user_id = sheet.department_manager_user_id
                continue
            sheet.department_manager_user_id = (
                False
                if sheet._fund_expense_area_skip_reason()
                else sheet.employee_id.department_id.manager_id.user_id
            )

    def _fund_expense_area_skip_reason(self):
        """Por qué no firma el responsable del área (nivel 1), o False.

        - Pide el propio responsable: firma solo Gerencia AyF.
        - El responsable es de Gerencia AyF: firma una sola vez, por AyF.
        - El área no tiene responsable con usuario.
        """
        self.ensure_one()
        employee = self.employee_id
        manager = employee.department_id.manager_id
        if not manager or manager == employee:
            return "own"
        if not manager.user_id:
            return "no_user"
        if manager.user_id.has_group(AFM_GROUP):
            return "afm"
        return False

    @api.depends("create_uid")
    def _compute_fund_created_by_admin(self):
        for sheet in self:
            sheet.fund_created_by_admin = bool(
                sheet.create_uid and sheet.create_uid.has_group(ADMIN_GROUP)
            )

    @api.depends_context("uid")
    @api.depends("review_ids.status", "approval_state")
    def _compute_fund_expense_can_edit(self):
        for sheet in self:
            sheet.fund_expense_can_edit = sheet._fund_expense_reviewer_can_edit()

    def _fund_expense_reviewer_can_edit(self):
        """Le toca al usuario un nivel con «Permitir editar a los revisores».

        En OCA esa opción vale solo si la tienen todos los niveles y para
        cualquier revisor de cualquiera de ellos: acá vale por nivel, mientras
        es su turno.
        """
        self.ensure_one()
        if self.approval_state != "submit" or not self.review_ids:
            return False
        sequences = self._get_sequences_to_approve(self.env.user)
        return any(
            review.sequence in sequences
            and review.definition_id.allow_write_for_reviewer
            for review in self.review_ids
        )

    def _fund_expense_area_note(self):
        """Leyenda de la firma 2 del Anexo I cuando ese nivel no aplica."""
        self.ensure_one()
        reason = (
            not self.department_manager_user_id
            and self._fund_expense_area_skip_reason()
        )
        if not reason and not self.fund_area_approval:
            return self.env._("No aplica: Administración no la requirió")
        return {
            "own": self.env._("No aplica: solicita el responsable del área"),
            "afm": self.env._(
                "No aplica: el responsable del área firma por Gerencia de Adm. y Fin."
            ),
            "no_user": self.env._("No aplica: el área no tiene responsable con usuario"),
        }.get(reason, False)

    @api.depends(
        "fund_journal_id.fund_expense_source",
        "payment_state",
        "fund_bill_ids.payment_state",
        "fund_bill_ids.fund_expense_payment_ids.state",
        "fund_bill_ids.fund_expense_payment_ids.journal_id",
        "account_move_ids.payment_state",
    )
    def _compute_fund_source(self):
        for sheet in self:
            payments = sheet._fund_expense_payments()
            if not payments:
                sheet.fund_source = sheet.fund_journal_id.fund_expense_source
                continue
            by_source = defaultdict(float)
            for payment in payments:
                source = payment.journal_id.fund_expense_source
                if source:
                    by_source[source] += payment.amount
            sheet.fund_source = (
                max(by_source, key=by_source.get) if by_source else False
            )

    def _fund_expense_payments(self):
        """Pagos hechos del Anexo: de las facturas del proveedor (también los
        pagos sin factura) o del asiento del reintegro."""
        self.ensure_one()
        moves = self._fund_expense_active_bills() or self.account_move_ids
        moves = moves.filtered(lambda move: move.state != "cancel")
        payments = moves.reconciled_payment_ids | moves.fund_expense_payment_ids
        return payments.filtered(
            lambda payment: payment.state not in ("draft", "canceled", "rejected")
        )

    def _fund_expense_sources(self):
        """Casillas del recuadro Fondos del Anexo I.

        Las de los diarios desde los que se pagó (todas, si fueron varios); sin
        pagos, la del Fondo de pago previsto.
        """
        self.ensure_one()
        payments = self._fund_expense_payments()
        if payments:
            sources = set(payments.journal_id.mapped("fund_expense_source"))
        else:
            sources = {self.fund_journal_id.fund_expense_source}
        return sources - {False}

    @api.depends("fund_bill_ids")
    def _compute_fund_bill_count(self):
        for sheet in self:
            sheet.fund_bill_count = len(sheet.fund_bill_ids)

    @api.depends(
        "fund_bill_ids.state",
        "fund_bill_ids.payment_state",
        "fund_bill_ids.amount_residual",
    )
    def _compute_from_account_move_ids(self):
        res = super()._compute_from_account_move_ids()
        for sheet in self:
            bills = sheet._fund_expense_active_bills()
            if not bills:
                continue
            sheet.amount_residual = sum(
                bills.filtered(lambda bill: bill.state == "posted").mapped(
                    "amount_residual"
                )
            )
            states = set(bills.mapped("payment_state"))
            if len(states) == 1:
                sheet.payment_state = states.pop()
            elif states & {"partial", "paid", "in_payment"}:
                sheet.payment_state = "partial"
            else:
                sheet.payment_state = "not_paid"
        return res

    def _fund_expense_nothing_to_pay(self):
        """Todo lo pagó antes la empresa (o no se reconoció nada)."""
        self.ensure_one()
        lines = self.expense_line_ids
        return bool(lines) and all(line._fund_expense_is_zero() for line in lines)

    @api.depends("fund_bill_ids.state", "expense_line_ids.total_amount")
    def _compute_state(self):
        # La hoja pagada por la empresa no tiene asientos propios: avanza con
        # las facturas del proveedor.
        res = super()._compute_state()
        for sheet in self.filtered(lambda s: s.approval_state == "approve"):
            if not sheet.account_move_ids and sheet._fund_expense_nothing_to_pay():
                # Sin asiento ni pago: la aprobación lo cierra.
                sheet.state = "done"
                continue
            bills = sheet._fund_expense_active_bills()
            if not bills:
                continue
            if sheet.payment_state in ("paid", "in_payment"):
                sheet.state = "done"
            elif any(bill.state == "posted" for bill in bills):
                sheet.state = "post"
        return res

    def _fund_expense_active_bills(self):
        return self.fund_bill_ids.filtered(lambda bill: bill.state != "cancel")

    @api.model_create_multi
    def create(self, vals_list):
        if any(vals.get("fund_area_approval") for vals in vals_list):
            self._fund_expense_check_area_rights()
        return super().create(vals_list)

    def write(self, vals):
        if (
            "fund_journal_id" in vals
            and not self.env.su
            and not self.env.user.has_group(AFM_GROUP)
        ):
            raise AccessError(
                self.env._(
                    "Solo Gerencia de Administración y Finanzas puede elegir el "
                    "fondo de pago."
                )
            )
        if "fund_area_approval" in vals and any(
            sheet.fund_area_approval != bool(vals["fund_area_approval"])
            for sheet in self
        ):
            self._fund_expense_check_area_rights()
        res = super().write(vals)
        if AREA_FIELDS & set(vals):
            self._fund_expense_sync_reviews()
        return res

    @api.model
    def _fund_expense_check_area_rights(self):
        if self.env.su or self.env.user.has_group(ADMIN_GROUP):
            return
        raise AccessError(
            self.env._(
                "Solo Administración decide si el Anexo requiere la aprobación del "
                "área."
            )
        )

    # Pasos: revisión de Administración y firma del área a demanda

    def evaluate_tier(self, tier):
        res = super().evaluate_tier(tier)
        kind = tier.fund_expense_signature
        if kind == "area":
            res = res.filtered(
                lambda sheet: sheet.fund_area_approval
                and sheet.department_manager_user_id
            )
        elif kind == "admin":
            res = res.filtered(lambda sheet: not sheet.fund_created_by_admin)
        return res

    def _check_allow_write_under_validation(self, vals):
        if self._fund_expense_reviewer_can_edit():
            return True
        # Administración puede cambiar la firma del área hasta el final.
        if set(vals) <= AREA_FIELDS and self.env.user.has_group(ADMIN_GROUP):
            return True
        return super()._check_allow_write_under_validation(vals)

    def _get_tier_validation_readonly_domain(self):
        return (
            f"({super()._get_tier_validation_readonly_domain()}) "
            "and not fund_expense_can_edit"
        )

    def _fund_expense_sync_reviews(self):
        """Reajustar la firma del área de un Anexo en aprobación.

        OCA crea todas las revisiones al enviar. Cuando Administración pide o
        deja de pedir la firma del área, o cambia quién firma, se crea o se
        borra esa revisión (solo si está pendiente), se actualiza a quién le
        toca y se renumeran los pasos: firma primero el nivel de mayor
        secuencia.
        """
        Definition = self.env["tier.definition"].sudo()
        Review = self.env["tier.review"].sudo()
        for sheet in self.sudo().filtered(
            lambda s: s.approval_state == "submit" and s.review_ids
        ):
            definitions = Definition.search(
                [
                    ("model", "=", sheet._name),
                    ("company_id", "in", [False] + sheet._get_company().ids),
                    ("fund_expense_signature", "=", "area"),
                ]
            )
            area_reviews = sheet.review_ids.filtered(
                lambda r, defs=definitions: r.definition_id in defs
            )
            open_area = area_reviews.filtered(
                lambda r: r.status in ("waiting", "pending")
            )
            wanted = definitions.filtered(lambda d, s=sheet: s.evaluate_tier(d))
            removed = open_area.filtered(lambda r, w=wanted: r.definition_id not in w)
            missing = wanted - area_reviews.definition_id
            removed.unlink()
            created = Review.create(
                [sheet._prepare_tier_review_vals(d, 0) for d in missing]
            )
            (open_area - removed)._compute_reviewer_ids()
            sheet.invalidate_recordset(["review_ids"])
            reviews = sheet.review_ids.sorted(
                lambda r: (-r.definition_id.sequence, r.sequence, r.id)
            )
            for number, review in enumerate(reviews, start=1):
                if review.sequence != number:
                    review.sequence = number
            pending = reviews.filtered(lambda r: r.status in ("waiting", "pending"))
            pending.status = "waiting"
            pending._compute_can_review()
            if created:
                sheet._notify_review_requested(created)

    @api.model
    def _get_validation_exceptions(self, extra_domain=None, add_base_exceptions=True):
        # Administración elige el fondo durante la aprobación o después, sin
        # reiniciar la validación. department_id lo escribe el núcleo al
        # recalcular el Manager (_compute_from_employee_id), también con la
        # hoja en aprobación: si estuviera bloqueado fallaría ese cálculo.
        res = super()._get_validation_exceptions(
            extra_domain=extra_domain, add_base_exceptions=add_base_exceptions
        )
        if add_base_exceptions:
            res = list(set(res) | {"department_id", "fund_journal_id", "fund_source"})
        return res

    # Envío: comprobantes y pedido de aprobación

    def _do_submit(self):
        self._fund_expense_check_type()
        self._fund_expense_check_receipts()
        self._fund_expense_check_advance_account()
        # Lo que carga Administración se saltea su revisión.
        if self.env.user.has_group(ADMIN_GROUP):
            self.filtered("fund_created_by_admin")._fund_expense_check_analytic()
        self._fund_expense_store_claimed()
        res = super()._do_submit()
        # Al enviar se piden las aprobaciones, sin el paso manual de
        # "Solicitar validación".
        self.filtered("need_validation").request_validation()
        # need_validation no declara dependencias en base_tier_validation: sin
        # esto queda en caché como True y, al aprobar la hoja en la misma
        # transacción, OCA vuelve a pedir las aprobaciones (duplicadas).
        self.invalidate_recordset(["need_validation"])
        return res

    def activity_update(self):
        # Quien firma ya tiene su aprobación por niveles: la actividad del
        # núcleo le llegaría a otra persona (el Manager de la hoja).
        in_tiers = self.filtered(
            lambda sheet: sheet.state == "submit"
            and (sheet.need_validation or sheet.review_ids)
        )
        return super(HrExpenseSheet, self - in_tiers).activity_update()

    def _fund_expense_check_type(self):
        """Lo que admite el tipo, y los importes en 0."""
        for sheet in self:
            lines = sheet.expense_line_ids
            flags = (
                (
                    "fund_prepaid",
                    sheet.fund_allow_prepaid,
                    self.env._("ya pagados por la empresa"),
                ),
                (
                    "fund_no_receipt",
                    sheet.fund_allow_no_receipt,
                    self.env._("sin comprobante fiscal"),
                ),
            )
            for flag, allowed, label in flags:
                flagged = lines.filtered(flag)
                if flagged and not allowed:
                    raise UserError(
                        self.env._(
                            "El tipo «%(type)s» no admite gastos %(label)s: %(lines)s.",
                            type=sheet.fund_type_id.name or "",
                            label=label,
                            lines=", ".join(flagged.mapped("name")),
                        )
                    )
            zero = lines.filtered(
                lambda line: not line.fund_prepaid and line._fund_expense_is_zero()
            )
            if zero:
                names = ", ".join(zero.mapped("name"))
                if sheet.fund_allow_prepaid:
                    raise UserError(
                        self.env._(
                            "Hay gastos sin importe: %s. Si los pagó la empresa, "
                            "tildá «Ya pagado por la empresa».",
                            names,
                        )
                    )
                raise UserError(self.env._("Hay gastos sin importe: %s.", names))

    def _fund_expense_store_claimed(self):
        """Guardar lo que rindió el empleado antes de que Administración ajuste
        el importe aprobado."""
        for sheet in self:
            use = sheet.fund_use_approved_amount and not sheet.advance
            for line in sheet.expense_line_ids.sudo():
                line.write(
                    {
                        "fund_claimed_amount_currency": (
                            line.total_amount_currency if use else 0.0
                        ),
                        "fund_claimed_amount": line.total_amount if use else 0.0,
                    }
                )

    def _fund_expense_restore_claimed(self):
        """De vuelta en borrador, el empleado ve lo que rindió."""
        for line in self.filtered("fund_use_approved_amount").expense_line_ids.sudo():
            claimed, claimed_company = (
                line.fund_claimed_amount_currency,
                line.fund_claimed_amount,
            )
            if not claimed or (
                line.currency_id.compare_amounts(claimed, line.total_amount_currency)
                == 0
                and line.company_currency_id.compare_amounts(
                    claimed_company, line.total_amount
                )
                == 0
            ):
                continue
            line.write({"total_amount_currency": claimed})
            if line.is_multiple_currency:
                line.write({"total_amount": claimed_company})

    def _fund_expense_check_analytic(self):
        """Distribución analítica obligatoria según la cuenta de cada gasto, como
        en la factura o el asiento que va a generar."""
        missing = self.expense_line_ids._fund_expense_missing_analytic()
        if missing:
            raise UserError(
                self.env._(
                    "La cuenta contable de estos gastos exige la distribución "
                    "analítica completa:\n%s\n\nCargala en cada renglón. Si el Anexo "
                    "ya pasó la revisión de Administración, hay que volverlo a "
                    "borrador.",
                    "\n".join(
                        f"- {expense.name} ({expense._get_base_account().display_name})"
                        for expense in missing.sudo()
                    ),
                )
            )

    def _validate_analytic_distribution(self):
        # El núcleo la controla con las reglas para Gastos, y solo desde su botón
        # de aprobar. Si paga la empresa, la exige la factura al confirmarla; el
        # asiento del reintegro se registra sin ese control.
        res = super()._validate_analytic_distribution()
        self.filtered(
            lambda sheet: sheet.payment_mode == "own_account"
        )._fund_expense_check_analytic()
        return res

    def _fund_expense_check_advance_account(self):
        """El asiento del anticipo se crea con la última aprobación, y Odoo no
        admite en él una cuenta por cobrar: mejor avisar al enviar."""
        for account in self.sudo().expense_line_ids.filtered("advance").account_id:
            if account.account_type == "asset_receivable":
                raise UserError(
                    self.env._(
                        "La cuenta del anticipo (%s) es de tipo «Por cobrar» y no se "
                        "puede usar. Pedile a Contabilidad que la pase a activo "
                        "corriente o que elija otra en el producto del anticipo.",
                        account.display_name,
                    )
                )

    def _fund_expense_check_receipts(self):
        """Cada gasto (salvo el anticipo) con N° de comprobante y fecha.

        También se controla en el formulario, pero los gastos subidos desde el
        celular o por correo se crean sin pasar por él. El proveedor es
        opcional: si falta, la factura usa el de la categoría del gasto.
        """
        lines = self.expense_line_ids.filtered(lambda line: not line.advance)
        no_date = lines.filtered(lambda line: line.fund_prepaid and not line.date)
        if no_date:
            raise UserError(
                self.env._("Falta la fecha en: %s", ", ".join(no_date.mapped("name")))
            )
        # Los que ya pagó la empresa solo se informan.
        lines = lines.filtered(lambda line: not line.fund_prepaid)
        no_proof = lines.filtered(
            lambda line: line.fund_no_receipt and not line.sudo().attachment_ids
        )
        if no_proof:
            raise UserError(
                self.env._(
                    "Los gastos sin comprobante fiscal tienen que tener el recibo "
                    "adjunto. Falta en: %s",
                    ", ".join(no_proof.mapped("name")),
                )
            )
        missing = lines.filtered(
            lambda line: not line.date
            or not (line.receipt_number or line.fund_no_receipt)
        )
        if missing:
            raise UserError(
                self.env._(
                    "Cada gasto tiene que tener N° de comprobante y fecha. Falta en: %s",
                    ", ".join(missing.mapped("name")),
                )
            )
        no_vendor = lines.filtered(
            lambda line: line.payment_mode == "company_account"
            and not line._fund_expense_vendor()
        )
        if no_vendor:
            raise UserError(
                self.env._(
                    "Hay gastos sin proveedor y su categoría no tiene proveedor por "
                    "defecto: %(lines)s. Cargá el proveedor o configuralo en la "
                    "categoría (%(categories)s).",
                    lines=", ".join(no_vendor.mapped("name")),
                    categories=", ".join(no_vendor.product_id.mapped("display_name")),
                )
            )

    # Aprobación: al validarse el último nivel se aprueba la hoja

    def _validate_tier(self, tiers=False):
        # La completa quien revisa y puede editar los renglones (Administración):
        # no se le pide al empleado ni se frena en la última firma.
        if self._fund_expense_reviewer_can_edit():
            self._fund_expense_check_analytic()
        res = super()._validate_tier(tiers=tiers)
        self._fund_expense_approve_if_validated()
        return res

    def _fund_expense_approve_if_validated(self):
        """Aprobar la hoja (y crear sus asientos) cuando ya firmaron todos.

        En sudo: quien aprueba el último nivel (p. ej. el responsable del área)
        no necesita ser aprobador de Gastos. Se mantienen los controles del
        núcleo y del anticipo (_check_can_approve) y de la analítica.
        """
        to_approve = self.filtered(
            lambda sheet: sheet.approval_state == "submit" and sheet.validated
        )
        if not to_approve:
            return
        to_approve = to_approve.sudo()
        # Mismo motivo que en _do_submit: que el control de OCA al escribir
        # approval_state recalcule need_validation.
        to_approve.invalidate_recordset(["need_validation"])
        to_approve._check_can_approve()
        to_approve._validate_analytic_distribution()
        to_approve._do_approve()

    # Rechazo: un nivel que rechaza deja la hoja rechazada, con las firmas

    def reject_tier(self):
        # Siempre con motivo, sin exigir comentario también al aprobar: es lo
        # que lee el empleado para corregir la hoja.
        self.ensure_one()
        sequences = self._get_sequences_to_approve(self.env.user)
        reviews = self.review_ids.filtered(lambda x: x.sequence in sequences)
        action = self._add_comment("reject", reviews)
        action["name"] = self.env._("Motivo del rechazo")
        return action

    def _rejected_tier(self, tiers=False):
        res = super()._rejected_tier(tiers=tiers)
        self._fund_expense_refuse_if_rejected()
        return res

    def _fund_expense_refuse_if_rejected(self):
        """Rechazar la hoja cuando un nivel la rechaza.

        En sudo, como al aprobar: quien rechaza no necesita ser aprobador de
        Gastos.
        """
        for sheet in self.sudo().filtered(lambda s: s.approval_state == "submit"):
            rejected = sheet.review_ids.filtered(lambda r: r.status == "rejected")
            if rejected:
                sheet._do_refuse(rejected[-1].comment or "")

    def _do_refuse(self, reason):
        self._fund_expense_remove_bills()
        res = super()._do_refuse(reason)
        self.sudo().review_ids.filtered(
            lambda review: review.status in ("waiting", "pending")
        ).status = "cancel"
        return res

    def _allow_to_remove_reviews(self, values):
        # Por defecto OCA borra las revisiones al cancelar: la hoja rechazada
        # conserva quién firmó y quién rechazó. Se borran al pasarla a borrador.
        if values.get(self._state_field) == self._cancel_state:
            return False
        return super()._allow_to_remove_reviews(values)

    # Pago por la empresa: al aprobar se precarga la factura del proveedor

    def _do_create_moves(self):
        # El núcleo crearía un pago por renglón, sin factura. La deuda es con el
        # proveedor: Administración completa la factura, la confirma (Libro IVA)
        # y la paga por el circuito habitual.
        company_sheets = self.filtered(
            lambda sheet: sheet.payment_mode == "company_account"
        )
        # Sin nada que pagar no hay asiento.
        own_sheets = (self - company_sheets).filtered(
            lambda sheet: not sheet._fund_expense_nothing_to_pay()
        )
        moves = super(HrExpenseSheet, own_sheets)._do_create_moves()
        company_sheets._fund_expense_create_bills()
        return moves

    def _prepare_bills_vals(self):
        # Los gastos en 0 (ya pagados o no reconocidos) no van al asiento.
        res = super()._prepare_bills_vals()
        zero_ids = set(
            self.expense_line_ids.filtered(lambda e: e._fund_expense_is_zero()).ids
        )
        if zero_ids:
            res["line_ids"] = [
                command
                for command in res["line_ids"]
                if command[2].get("expense_id") not in zero_ids
            ]
        return res

    def _get_move_line_vals(self):
        """Rendición de un anticipo con gastos en otra moneda: todo en la moneda
        de la compañía, que es en la que se rinde.

        hr_expense_advance_clearing escribe el importe en pesos como si fuera
        en la otra moneda cuando el anticipo se agota en ese gasto, y la
        cotización del asiento pisaría los pesos corregidos en el gasto.
        """
        vals_list = super()._get_move_line_vals()
        company_currency = self.company_id.currency_id
        for vals in vals_list:
            if vals.get("currency_id") == company_currency.id:
                continue
            vals["currency_id"] = company_currency.id
            if "credit" in vals:
                vals["amount_currency"] = (vals["debit"] or 0.0) - (
                    vals["credit"] or 0.0
                )
            else:
                expense = self.env["hr.expense"].browse(vals["expense_id"])
                original = format_amount(
                    self.env, expense.total_amount_currency, expense.currency_id
                )
                vals["amount_currency"] = expense.total_amount
                vals["name"] = f"{vals['name']} ({original})"
        return vals_list

    def action_sheet_move_post(self):
        # Sin esto el núcleo vería la hoja sin asientos y volvería a generarlos.
        company_sheets = self.filtered(
            lambda sheet: sheet.payment_mode == "company_account"
        )
        return super(HrExpenseSheet, self - company_sheets).action_sheet_move_post()

    def _fund_expense_create_bills(self):
        """Precargar un borrador de factura por comprobante.

        En sudo, como los asientos del núcleo: quien aprueba puede no tener
        permisos contables. No usa expense_sheet_id: con ese campo el núcleo
        trata el asiento como gasto y no como factura normal.
        """
        Move = (
            self.env["account.move"]
            .sudo()
            .with_context(clean_context(self.env.context))
        )
        for sheet in self.filtered(lambda s: not s.fund_bill_ids):
            vals_list = sheet._fund_expense_prepare_bills_vals()
            bills = Move.with_company(sheet.company_id).create(vals_list)
            for bill, vals in zip(bills, vals_list):
                bill._message_set_main_attachment_id(
                    bill.attachment_ids, force=True, filter_xml=False
                )
                bill._fund_expense_set_document_number(vals.get("ref"))

    def _fund_expense_prepare_bills_vals(self):
        """Una factura por comprobante: proveedor (o el de la categoría),
        número y moneda. Lleva el número y la fecha del comprobante."""
        self.ensure_one()
        journal = self._fund_expense_bill_journal()
        groups = defaultdict(lambda: self.env["hr.expense"])
        for expense in self.expense_line_ids:
            if expense._fund_expense_is_zero():
                continue
            vendor = expense._fund_expense_vendor()
            if not vendor:
                raise UserError(
                    self.env._(
                        "El gasto «%(expense)s» no tiene proveedor y la categoría "
                        "«%(category)s» no tiene proveedor por defecto.",
                        expense=expense.name,
                        category=expense.product_id.display_name,
                    )
                )
            number = (expense.receipt_number or "").strip()
            # Sin número no se sabe si es el mismo comprobante: uno por gasto.
            single = not number and expense
            groups[vendor, expense.currency_id, number, single] |= expense
        vals_list = []
        for (vendor, currency, number, _single), expenses in groups.items():
            dates = [date for date in expenses.mapped("date") if date]
            vals = {
                "move_type": "in_invoice",
                "partner_id": vendor.id,
                "currency_id": currency.id,
                "company_id": self.company_id.id,
                "invoice_origin": self.name,
                "fund_expense_sheet_id": self.id,
                "ref": number or False,
                "invoice_date": min(dates) if dates else False,
                "invoice_line_ids": [
                    Command.create(expense._fund_expense_prepare_bill_line_vals())
                    for expense in expenses
                ],
                "attachment_ids": [
                    Command.create(
                        attachment.copy_data(
                            {
                                "res_model": "account.move",
                                "res_id": False,
                                "raw": attachment.raw,
                            }
                        )[0]
                    )
                    for attachment in expenses.attachment_ids
                ],
            }
            if journal:
                vals["journal_id"] = journal.id
            vals_list.append(vals)
        return vals_list

    def _fund_expense_bill_journal(self):
        """Diario de compras para la factura: no el de reintegros a empleados.

        Con la localización argentina se prefiere uno con documentos, para que
        la factura entre al Libro IVA.
        """
        self.ensure_one()
        Journal = self.env["account.journal"].sudo()
        journals = Journal.search(
            [
                *Journal._check_company_domain(self.company_id),
                ("type", "=", "purchase"),
                ("id", "!=", self.employee_journal_id.id),
            ]
        )
        if "l10n_latam_use_documents" in Journal._fields:
            journals = journals.filtered("l10n_latam_use_documents") or journals
        return journals[:1]

    def _fund_expense_remove_bills(self):
        """Al rechazar o volver a borrador no quedan facturas sueltas."""
        bills = self.sudo().fund_bill_ids
        locked = bills.filtered(
            lambda bill: bill.state == "posted"
            or bill.fund_expense_payment_ids.filtered(
                lambda payment: payment.state not in ("draft", "canceled", "rejected")
            )
        )
        if locked:
            raise UserError(
                self.env._(
                    "Primero hay que anular la factura o el pago de: %s",
                    ", ".join(locked.mapped("display_name")),
                )
            )
        drafts = bills.filtered(lambda bill: bill.state == "draft")
        (bills - drafts).fund_expense_sheet_id = False
        drafts.unlink()

    def action_reset_expense_sheets(self):
        self._fund_expense_remove_bills()
        res = super().action_reset_expense_sheets()
        self._fund_expense_restore_claimed()
        return res

    def action_open_fund_bills(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "account.action_move_in_invoice_type"
        )
        action["domain"] = [("id", "in", self.fund_bill_ids.ids)]
        action["context"] = {"default_move_type": "in_invoice"}
        if len(self.fund_bill_ids) == 1:
            action["views"] = [(False, "form")]
            action["res_id"] = self.fund_bill_ids.id
        return action

    # Pago: se propone el fondo elegido por Administración

    def action_register_payment(self):
        action = super().action_register_payment()
        journal = self.fund_journal_id
        if len(journal) == 1 and isinstance(action, dict):
            action["context"] = dict(
                action.get("context") or {}, default_journal_id=journal.id
            )
        return action

    # Anexo II

    def _fund_expense_sections(self):
        """Secciones I a III del Anexo II, con sus gastos y subtotales."""
        self.ensure_one()
        sections = []
        for key, label in FUND_EXPENSE_SECTIONS:
            lines = self.expense_line_ids.filtered(
                lambda line, k=key: k
                == (line.product_id.fund_expense_section or "transport")
            ).sorted(lambda line: (line.date or fields.Date.today(), line.id))
            number, title = label.split(". ", 1)
            sections.append(
                {
                    "number": number,
                    "title": title.upper(),
                    "lines": lines,
                    "claimed": sum(line._fund_expense_claimed() for line in lines),
                    "approved": sum(lines.mapped("total_amount")),
                }
            )
        return sections

    def _fund_expense_amounts_approved(self):
        """Si ya se puede completar la columna «Importe aprobado»."""
        self.ensure_one()
        return self.approval_state == "approve" or bool(
            self._fund_expense_signature("admin")
        )

    # Anexo I

    def _fund_expense_signature(self, kind):
        """Revisión aprobada que firma el Anexo I como `kind` (area / afm)."""
        self.ensure_one()
        return self.review_ids.filtered(
            lambda review: review.definition_id.fund_expense_signature == kind
            and review.status == "approved"
        ).sorted("reviewed_date")[-1:]
