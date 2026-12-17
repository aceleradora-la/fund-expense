# Copyright 2026 aceleradora.la
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from lxml import etree, html

from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, new_test_user, tagged

from .test_fund_expense_report import FundExpenseCommon


@tagged("post_install", "-at_install")
class TestFundExpenseTravel(FundExpenseCommon):
    """Tipos de rendición y Anexo II (viajes)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.fixed_fund = cls.env.ref("fund_expense_report.fund_expense_type_fixed_fund")
        cls.travel = cls.env.ref("fund_expense_report.fund_expense_type_travel")
        cls.admin_user = new_test_user(
            cls.env,
            login="fund_travel_admin",
            name="Administración",
            groups="base.group_user,fund_expense_report.group_fund_expense_admin",
            company_id=cls.company.id,
            company_ids=[Command.set(cls.company.ids)],
        )
        cls.env["tier.definition"].create(
            {
                "name": "Revisión ADM",
                "model_id": cls.env["ir.model"]._get("hr.expense.sheet").id,
                "review_type": "group",
                "reviewer_group_id": cls.env.ref(
                    "fund_expense_report.group_fund_expense_admin"
                ).id,
                "sequence": 30,
                "approve_sequence": True,
                "allow_write_for_reviewer": True,
                "fund_expense_signature": "admin",
                "company_id": cls.company.id,
            }
        )
        cls.lodging, cls.food = cls.env["product.product"].create(
            [
                {
                    "name": name,
                    "type": "service",
                    "can_be_expensed": True,
                    "supplier_taxes_id": [Command.clear()],
                    "fund_expense_section": section,
                }
                for name, section in (("Alojamiento", "lodging"), ("Alimento", "food"))
            ]
        )

    def _travel_line(self, name, amount=0.0, product=None, **vals):
        line = self._line_vals(self.expense_employee, False, "own_account")
        line.update(
            {
                "name": name,
                "product_id": (product or self.product).id,
                "total_amount_currency": amount,
                "receipt_number": f"0001-{abs(hash(name)) % 10**8:08d}",
            }
        )
        line.update(vals)
        return line

    def _travel_sheet(self, lines, **vals):
        return self.env["hr.expense.sheet"].create(
            {
                "name": "Viaje a Buenos Aires",
                "employee_id": self.expense_employee.id,
                "company_id": self.company.id,
                "employee_journal_id": self.expense_journal.id,
                "fund_type_id": self.travel.id,
                "expense_line_ids": [Command.create(line) for line in lines],
                **vals,
            }
        )

    def _attach(self, expense):
        self.env["ir.attachment"].create(
            {
                "name": "recibo.txt",
                "raw": b"recibo",
                "res_model": "hr.expense",
                "res_id": expense.id,
            }
        )

    def _approve(self, sheet):
        for user in (self.admin_user, self.afm_user):
            sheet.with_user(user).validate_tier()
        self.assertEqual(sheet.approval_state, "approve")

    def _silva_lines(self):
        """El Anexo II de referencia: $206.597,99 y tres gastos ya pagados."""
        return [
            self._travel_line("Hotel", product=self.lodging, fund_prepaid=True),
            self._travel_line("Desayuno", 18700.00, self.food),
            self._travel_line("Almuerzo", 68400.00, self.food),
            self._travel_line("Cena", 38000.00, self.food),
            self._travel_line("Parrilla", 76399.99, self.food),
            self._travel_line("Micro", fund_prepaid=True),
            self._travel_line("Avión", fund_prepaid=True),
            self._travel_line("Uber", 5098.00),
        ]

    def _advance(self, amount, fund_type=None):
        """Anticipo aprobado y contabilizado."""
        account = self.env["account.account"].create(
            {
                "name": "Anticipos al personal (test)",
                "code": "118899",
                "account_type": "asset_current",
                "reconcile": True,
            }
        )
        product = self.env.ref("hr_expense_advance_clearing.product_emp_advance")
        product.with_company(self.company).property_account_expense_id = account
        product.supplier_taxes_id = [Command.clear()]
        self.company.clearing_journal_id = self.env["account.journal"].create(
            {
                "name": "Compensación de anticipos (test)",
                "code": "TCOMP",
                "type": "general",
                "company_id": self.company.id,
            }
        )
        advance = self._travel_sheet(
            [
                self._travel_line(
                    "Adelanto",
                    amount,
                    product,
                    advance=True,
                    receipt_number=False,
                    account_id=account.id,
                )
            ],
            name="Adelanto viaje",
            advance=True,
            fund_type_id=(fund_type or self.travel).id,
        )
        self._submit(advance)
        self._approve(advance)
        advance.sudo().action_sheet_move_post()
        self.assertEqual(advance.clearing_residual, amount)
        return advance

    # Pantallas

    def test_reviewer_edits_amount_in_list(self):
        # La columna es la de la moneda del gasto: la ve quien tiene multimoneda.
        multi_currency = self.env.ref("base.group_multi_currency")
        (self.admin_user | self.afm_user).groups_id = [Command.link(multi_currency.id)]
        sheet = self._travel_sheet(
            [
                self._travel_line("Cena", 1000),
                self._travel_line("Hotel", fund_prepaid=True),
            ]
        )
        self._submit(sheet)
        dinner = sheet.expense_line_ids.filtered(lambda line: not line.fund_prepaid)
        index = sheet.expense_line_ids.ids.index(dinner.id)
        with Form(sheet.with_user(self.admin_user)) as form:
            with form.expense_line_ids.edit(index) as line:
                line.total_amount_currency = 700
            # Ya pagado por la empresa: siempre 0.
            with form.expense_line_ids.edit(1 - index) as line:
                with self.assertRaises(AssertionError):
                    line.total_amount_currency = 10
        self.assertEqual(dinner.total_amount, 700)
        self.assertEqual(dinner.price_unit, 700)
        self.assertEqual(dinner.fund_claimed_amount, 1000)
        # A quien no le toca, el renglón le queda bloqueado.
        form = Form(sheet.with_user(self.afm_user))
        with self.assertRaises(AssertionError):
            with form.expense_line_ids.edit(index) as line:
                line.total_amount_currency = 500

    def test_receipt_can_be_attached_from_annex(self):
        def receipt(xmlid):
            arch = self.env["hr.expense"].get_view(self.env.ref(xmlid).id)["arch"]
            return etree.fromstring(arch).xpath("//div[@name='fund_receipt']")[0]

        # El formulario propio ya tiene el botón en la cabecera.
        own = receipt("hr_expense.hr_expense_view_form")
        self.assertEqual(own.get("invisible"), "1")
        annex = receipt("hr_expense.hr_expense_view_form_without_header")
        self.assertEqual(annex.get("invisible"), "advance")
        self.assertTrue(annex.xpath("widget[@name='attach_document']"))

    def test_advance_account_cannot_be_receivable(self):
        product = self.env.ref("hr_expense_advance_clearing.product_emp_advance")
        account = self.env["account.account"].create(
            {
                "name": "Adelantos por cobrar (test)",
                "code": "118898",
                "account_type": "asset_receivable",
                "reconcile": True,
            }
        )
        product.with_company(self.company).property_account_expense_id = account
        advance = self._travel_sheet(
            [
                self._travel_line(
                    "Adelanto",
                    100,
                    product,
                    advance=True,
                    receipt_number=False,
                    account_id=account.id,
                )
            ],
            advance=True,
        )
        with self.assertRaisesRegex(UserError, "Por cobrar"):
            self._submit(advance)

    # Analítica obligatoria según la cuenta

    def _mandatory_plan(self, *domains):
        """Plan obligatorio en estos comprobantes para la cuenta de los gastos."""
        account = self.product.property_account_expense_id
        (self.food | self.lodging).property_account_expense_id = account
        plan = self.env["account.analytic.plan"].create(
            {
                "name": "Partida (test)",
                "default_applicability": "optional",
                "applicability_ids": [
                    Command.create(
                        {
                            "business_domain": domain,
                            "applicability": "mandatory",
                            "account_prefix": account.code,
                        }
                    )
                    for domain in domains
                ],
            }
        )
        return self.env["account.analytic.account"].create(
            {"name": "Viáticos", "plan_id": plan.id, "company_id": False}
        )

    def test_analytic_required_in_admin_review(self):
        budget = self._mandatory_plan("bill")
        sheet = self._travel_sheet(
            [
                self._travel_line("Cena", 1000, self.food),
                self._travel_line("Taxi", 500, self.food),
                self._travel_line("Hotel", product=self.lodging, fund_prepaid=True),
            ]
        )
        # Al empleado no se le pide.
        self._submit(sheet)
        dinner, taxi, hotel = (
            sheet.expense_line_ids.filtered(lambda line, n=name: line.name == n)
            for name in ("Cena", "Taxi", "Hotel")
        )
        dinner.with_user(self.admin_user).analytic_distribution = {budget.id: 100}
        with self.assertRaisesRegex(UserError, "Taxi") as error:
            sheet.with_user(self.admin_user).validate_tier()
        self.assertNotIn("Cena", str(error.exception))
        # Ya pagado por la empresa: no se contabiliza, no hace falta.
        self.assertNotIn("Hotel", str(error.exception))
        # Incompleta tampoco alcanza.
        taxi.with_user(self.admin_user).analytic_distribution = {budget.id: 60}
        with self.assertRaisesRegex(UserError, "Taxi"):
            sheet.with_user(self.admin_user).validate_tier()
        taxi.with_user(self.admin_user).analytic_distribution = {budget.id: 100}
        self._approve(sheet)
        self.assertFalse(hotel.analytic_distribution)
        expense_lines = sheet.account_move_ids.line_ids.filtered(
            lambda line: line.account_id == self.product.property_account_expense_id
        )
        self.assertTrue(expense_lines)
        for line in expense_lines:
            self.assertEqual(line.analytic_distribution, {str(budget.id): 100})

    def test_analytic_follows_account(self):
        # Otra cuenta, fuera de la regla del plan: no se exige.
        self._mandatory_plan("bill")
        self.food.property_account_expense_id = self.env["account.account"].create(
            {"name": "Otros gastos (test)", "code": "998877", "account_type": "expense"}
        )
        sheet = self._travel_sheet([self._travel_line("Cena", 1000, self.food)])
        self._submit(sheet)
        self._approve(sheet)

    def test_analytic_clearing_uses_entry_rules(self):
        # Rindiendo un anticipo sale un asiento: valen las reglas de asientos.
        advance = self._advance(1000)
        self._mandatory_plan("general")
        plain = self._travel_sheet([self._travel_line("Cena", 300, self.food)])
        clearing = self._travel_sheet(
            [self._travel_line("Almuerzo", 300, self.food)],
            advance_sheet_id=advance.id,
        )
        self._submit(plain)
        plain.with_user(self.admin_user).validate_tier()
        self._submit(clearing)
        with self.assertRaisesRegex(UserError, "Almuerzo"):
            clearing.with_user(self.admin_user).validate_tier()

    def test_analytic_required_on_submit_by_admin(self):
        # Lo que carga Administración se saltea su revisión.
        self._mandatory_plan("bill")
        sheet = self._travel_sheet([self._travel_line("Cena", 1000, self.food)])
        sheet.fund_created_by_admin = True
        with self.assertRaisesRegex(UserError, "Cena"):
            sheet.with_user(self.admin_user).action_submit_sheet()

    def test_analytic_checked_on_last_approval(self):
        # Si nadie la completó (p. ej. ya estaba en la última firma).
        sheet = self._travel_sheet([self._travel_line("Cena", 1000, self.food)])
        self._submit(sheet)
        sheet.with_user(self.admin_user).validate_tier()
        self._mandatory_plan("bill")
        sheet.expense_line_ids.sudo().with_context(
            skip_validation_check=True
        ).account_id = self.product.property_account_expense_id
        with self.assertRaisesRegex(UserError, "Cena"):
            sheet.with_user(self.afm_user).validate_tier()

    # Tipos

    def test_default_type(self):
        sheet = self._sheet()
        self.assertEqual(sheet.fund_type_id, self.fixed_fund)
        self.assertEqual(sheet.expense_line_ids.fund_type_id, self.fixed_fund)
        # El renglón lleva el tipo del Anexo.
        sheet.fund_type_id = self.travel
        self.assertEqual(sheet.expense_line_ids.fund_type_id, self.travel)

    def test_type_proposes_payer(self):
        # Administración carga lo que paga la empresa, salvo en los viajes.
        Expense = self.env["hr.expense"].with_user(self.admin_user)
        self.assertEqual(Expense._default_payment_mode(), "company_account")
        self.assertEqual(
            Expense.with_context(
                default_fund_type_id=self.travel.id
            )._default_payment_mode(),
            "own_account",
        )

    def test_print_menu_offers_only_its_annex(self):
        annex_1 = self.env.ref("fund_expense_report.action_report_fund_expense_anexo")
        annex_2 = self.env.ref(
            "fund_expense_report.action_report_fund_expense_anexo_travel"
        )
        both = annex_1 | annex_2
        fixed = self._sheet()
        travel = self._travel_sheet([self._travel_line("Cena", 100)])
        self.assertEqual(
            both.get_valid_action_reports("hr.expense.sheet", fixed.ids), annex_1.ids
        )
        self.assertEqual(
            both.get_valid_action_reports("hr.expense.sheet", travel.ids), annex_2.ids
        )
        # El pedido del anticipo es una solicitud de fondos: Anexo I.
        self.assertEqual(self._advance(1000).fund_report_id, annex_1)

    def test_create_report_one_per_type(self):
        vals = self._travel_line("Cena", 100, fund_type_id=self.travel.id)
        dinner = self.env["hr.expense"].create(vals)
        hotel = self.env["hr.expense"].create(
            self._travel_line(
                "Hotel",
                fund_prepaid=True,
                fund_type_id=self.travel.id,
                payment_mode="company_account",
            )
        )
        stationery = self.env["hr.expense"].create(self._travel_line("Librería", 50))
        self.assertEqual(stationery.fund_type_id, self.fixed_fund)
        sheets = (dinner | hotel | stationery)._create_sheets_from_expense()
        self.assertEqual(len(sheets), 2)
        travel = sheets.filtered(lambda s: s.fund_type_id == self.travel)
        self.assertEqual(travel.expense_line_ids, dinner | hotel)
        self.assertEqual(hotel.payment_mode, "own_account")
        self.assertEqual(
            (sheets - travel).fund_type_id,
            self.fixed_fund,
        )
        self.assertTrue(all(sheets.mapped("name")))

    def test_create_report_only_prepaid(self):
        hotel = self.env["hr.expense"].create(
            self._travel_line("Hotel", fund_prepaid=True, fund_type_id=self.travel.id)
        )
        sheet = hotel._create_sheets_from_expense()
        self.assertEqual(sheet.expense_line_ids, hotel)
        self.assertEqual(sheet.fund_type_id, self.travel)

    # Renglones

    def test_prepaid_always_zero(self):
        sheet = self._travel_sheet(
            [
                self._travel_line("Hotel", 9999, fund_prepaid=True),
                self._travel_line("Cena", 100),
            ]
        )
        hotel, dinner = sheet.expense_line_ids.sorted("name", reverse=True)
        self.assertEqual(hotel.total_amount, 0)
        self.assertEqual(sheet.total_amount, 100)
        with self.assertRaises(ValidationError):
            hotel.total_amount_currency = 10
        dinner.fund_prepaid = True
        self.assertEqual(dinner.total_amount, 0)

    def test_prepaid_without_receipt_number(self):
        sheet = self._travel_sheet(
            [
                self._travel_line("Hotel", fund_prepaid=True, receipt_number=False),
                self._travel_line("Cena", 100),
            ]
        )
        self._submit(sheet)
        self._approve(sheet)
        move = sheet.account_move_ids
        self.assertEqual(move.amount_total, 100)
        self.assertEqual(move.invoice_line_ids.mapped("expense_id.name"), ["Cena"])

    def test_no_receipt_requires_attachment(self):
        sheet = self._travel_sheet(
            [
                self._travel_line(
                    "Uber", 5098, fund_no_receipt=True, receipt_number=False
                )
            ]
        )
        with self.assertRaisesRegex(UserError, "recibo"):
            self._submit(sheet)
        self._attach(sheet.expense_line_ids)
        self._submit(sheet)
        self.assertEqual(sheet.approval_state, "submit")

    def test_number_still_required(self):
        sheet = self._travel_sheet([self._travel_line("Cena", 1, receipt_number="")])
        with self.assertRaisesRegex(UserError, "comprobante"):
            self._submit(sheet)

    def test_zero_without_flag(self):
        sheet = self._travel_sheet([self._travel_line("Cena")])
        with self.assertRaisesRegex(UserError, "Ya pagado por la empresa"):
            self._submit(sheet)

    def test_type_must_allow_flags(self):
        sheet = self._travel_sheet(
            [self._travel_line("Hotel", fund_prepaid=True)],
            fund_type_id=self.fixed_fund.id,
        )
        with self.assertRaisesRegex(UserError, "no admite"):
            self._submit(sheet)

    def test_only_prepaid_closes_without_entry(self):
        sheet = self._travel_sheet([self._travel_line("Hotel", fund_prepaid=True)])
        self._submit(sheet)
        self._approve(sheet)
        self.assertFalse(sheet.account_move_ids)
        self.assertEqual(sheet.state, "done")
        self.assertEqual(sheet.expense_line_ids.state, "done")

    def test_paid_by_company_skips_prepaid(self):
        sheet = self._travel_sheet(
            [
                self._travel_line(
                    "Hotel", fund_prepaid=True, payment_mode="company_account"
                ),
                self._travel_line(
                    "Cena",
                    100,
                    payment_mode="company_account",
                    vendor_id=self.vendor.id,
                ),
            ]
        )
        self._submit(sheet)
        self._approve(sheet)
        self.assertEqual(len(sheet.fund_bill_ids), 1)
        self.assertEqual(sheet.fund_bill_ids.amount_untaxed, 100)

    # Importe aprobado

    def test_admin_adjusts_approved_amount(self):
        sheet = self._travel_sheet(
            [self._travel_line("Cena", 100), self._travel_line("Bar", 40)]
        )
        self._submit(sheet)
        dinner = sheet.expense_line_ids.filtered(lambda e: e.name == "Cena")
        bar = sheet.expense_line_ids - dinner
        self.assertFalse(sheet._fund_expense_amounts_approved())
        # Administración reconoce una parte de uno y nada del otro.
        dinner.with_user(self.admin_user).total_amount_currency = 80
        bar.with_user(self.admin_user).total_amount_currency = 0
        self.assertEqual(dinner.fund_claimed_amount, 100)
        self.assertEqual(bar.fund_claimed_amount, 40)
        sheet.with_user(self.admin_user).validate_tier()
        self.assertTrue(sheet._fund_expense_amounts_approved())
        with self.assertRaises(UserError):
            dinner.with_user(self.afm_user).total_amount_currency = 100
        sheet.with_user(self.afm_user).validate_tier()
        self.assertEqual(sheet.account_move_ids.amount_total, 80)
        self.assertEqual(sheet.account_move_ids.invoice_line_ids.expense_id, dinner)

    def test_back_to_draft_restores_claimed(self):
        sheet = self._travel_sheet([self._travel_line("Cena", 100)])
        self._submit(sheet)
        line = sheet.expense_line_ids
        line.with_user(self.admin_user).total_amount_currency = 60
        self._reject(sheet, self.admin_user)
        sheet.with_user(self.employee_user).action_reset_expense_sheets()
        self.assertEqual(line.total_amount, 100)
        self.assertEqual(line.price_unit, 100)

    def test_admin_edit_reaches_bill(self):
        """También en el Anexo I: la factura lleva el importe corregido."""
        sheet = self._travel_sheet(
            [
                self._travel_line(
                    "Librería",
                    100,
                    payment_mode="company_account",
                    vendor_id=self.vendor.id,
                )
            ],
            fund_type_id=self.fixed_fund.id,
        )
        self._submit(sheet)
        with Form(
            sheet.expense_line_ids.with_user(self.admin_user),
            "hr_expense.hr_expense_view_form_without_header",
        ) as form:
            form.total_amount_currency = 70
        self._approve(sheet)
        self.assertEqual(sheet.fund_bill_ids.amount_untaxed, 70)

    def test_fixed_fund_has_no_claimed_amount(self):
        sheet = self._sheet()
        self._submit(sheet)
        self.assertFalse(sheet.expense_line_ids.fund_claimed_amount)

    # Anticipo

    def test_advance_clearing_reimburses_difference(self):
        advance = self._advance(200000)
        context = advance.open_clear_advance()["context"]
        self.assertEqual(context["default_fund_type_id"], self.travel.id)
        sheet = self._travel_sheet(self._silva_lines(), advance_sheet_id=advance.id)
        self.assertEqual(sheet.total_amount, 206597.99)
        self.assertEqual(sheet.fund_advance_amount, 200000)
        self.assertAlmostEqual(sheet.fund_to_reimburse, 6597.99)
        self._submit(sheet)
        self._approve(sheet)
        sheet.sudo().action_sheet_move_post()
        self.assertEqual(advance.clearing_residual, 0)
        # Al contabilizar, el Anexo sigue mostrando el adelanto que había.
        self.assertEqual(sheet.fund_advance_amount, 200000)
        self.assertAlmostEqual(sheet.amount_residual, 6597.99)
        self.assertAlmostEqual(sheet.amount_payable, 6597.99)

        page = self._render(sheet)
        for text in (
            "ANEXO II",
            "ALOJAMIENTO",
            "Pagado por la empresa",
            "201,499.99",
            "206,597.99",
            "6,597.99",
            "TOTAL A REINTEGRAR",
            "Gerencia AyF",
        ):
            self.assertIn(text, page)
        self.assertNotIn("RESPONSABLE ÁREA", page)

    def test_advance_clearing_return(self):
        advance = self._advance(1000)
        sheet = self._travel_sheet(
            [self._travel_line("Cena", 300)], advance_sheet_id=advance.id
        )
        self.assertEqual(sheet.fund_to_return, 700)
        self.assertEqual(sheet.fund_to_reimburse, 0)
        self.assertIn("TOTAL A DEVOLVER", self._render(sheet))
        self._submit(sheet)
        self._approve(sheet)
        sheet.sudo().action_sheet_move_post()
        self.assertEqual(advance.clearing_residual, 700)
        self.assertEqual(sheet.fund_to_return, 700)

    def test_advance_clearing_foreign_currency(self):
        """El anticipo se agota en un gasto en otra moneda: todo en pesos."""
        company_currency = self.company.currency_id
        foreign = self.env.ref(
            "base.EUR" if company_currency != self.env.ref("base.EUR") else "base.USD"
        )
        foreign.active = True
        advance = self._advance(1000)
        sheet = self._travel_sheet(
            [self._travel_line("Taxi", 10, currency_id=foreign.id)],
            advance_sheet_id=advance.id,
        )
        # Los pesos que corrigió la persona, no los de la cotización.
        sheet.expense_line_ids.total_amount = 1500
        self.assertEqual(sheet.total_amount, 1500)
        self._submit(sheet)
        self._approve(sheet)
        move = sheet.account_move_ids
        self.assertEqual(move.line_ids.currency_id, company_currency)
        self.assertEqual(sum(move.line_ids.mapped("debit")), 1500)
        self.assertEqual(
            sorted(move.line_ids.mapped("balance")), [-1000.0, -500.0, 1500.0]
        )
        sheet.sudo().action_sheet_move_post()
        self.assertEqual(advance.clearing_residual, 0)
        self.assertEqual(sheet.amount_residual, 500)

    def test_open_advance_notice(self):
        advance = self._advance(1000)
        sheet = self._travel_sheet([self._travel_line("Cena", 300)])
        self.assertIn(advance.name, sheet.fund_open_advance_notice)
        # Se puede vincular después de guardar.
        sheet.advance_sheet_id = advance
        self.assertFalse(sheet.fund_open_advance_notice)
        # No bloquea.
        self._submit(self._travel_sheet([self._travel_line("Otra cena", 100)]))

    # Itinerario

    def test_itinerary(self):
        sheet = self._travel_sheet(
            [self._travel_line("Cena", 300)],
            fund_leg_ids=[
                Command.create(
                    {
                        "origin": "Mendoza",
                        "destination": "Buenos Aires",
                        "travel_mode": "bus",
                        "departure_date": "2026-10-19",
                        "departure_hour": 21.5,
                        "arrival_date": "2026-10-20",
                    }
                ),
                Command.create(
                    {
                        "origin": "Buenos Aires",
                        "destination": "Mendoza",
                        "travel_mode": "plane",
                        "departure_date": "2026-10-22",
                    }
                ),
            ],
        )
        self.assertEqual(sheet.fund_travel_days, 4)
        page = self._render(sheet)
        self.assertIn("P: Mendoza", page)
        self.assertIn("21:30", page)
        leg = sheet.fund_leg_ids[0]
        leg.with_user(self.employee_user).departure_hour = 22
        self._submit(sheet)
        with self.assertRaises(UserError):
            leg.with_user(self.employee_user).departure_hour = 23
        leg.with_user(self.admin_user).departure_hour = 23
        # Quien aprueba lo ve.
        self.assertEqual(len(sheet.with_user(self.afm_user).fund_leg_ids), 2)

    # Formularios

    def test_forms(self):
        self.admin_user.groups_id += self.env.ref("account.group_account_invoice")
        with Form(
            self.env["hr.expense"].with_user(self.employee_user),
            "hr_expense.hr_expense_view_form",
        ) as form:
            form.name = "Hotel"
            form.product_id = self.lodging
            form.fund_type_id = self.travel
            form.fund_prepaid = True
        expense = form.record
        self.assertEqual(expense.total_amount, 0)
        self.assertEqual(expense.payment_mode, "own_account")
        sheet = self._travel_sheet([self._travel_line("Cena", 300)])
        with Form(sheet.with_user(self.admin_user)) as form:
            form.fund_type_id = self.fixed_fund
            form.fund_type_id = self.travel
            with form.fund_leg_ids.new() as leg:
                leg.origin = "Mendoza"
                leg.destination = "Salta"
                leg.departure_date = fields.Date.today()
        self.assertEqual(sheet.fund_travel_days, 1)

    def _render(self, sheet):
        content = self.env["ir.actions.report"]._render_qweb_html(
            "fund_expense_report.report_fund_expense_anexo_travel", sheet.ids
        )[0]
        text = html.fromstring(content).text_content()
        return " ".join(text.replace("\xa0", " ").split())
