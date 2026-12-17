# Copyright 2026 aceleradora.la
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
{
    "name": "Fundación - Rendición de fondos",
    "summary": "Anexo I (fondos) y Anexo II (viajes) sobre Gastos, con aprobación "
    "por niveles, revisión de Administración y factura del proveedor",
    "version": "18.0.1.12.0",
    "category": "Human Resources/Expenses",
    "website": "https://github.com/aceleradora-la/fund-expense",
    "author": "aceleradora.la",
    "license": "AGPL-3",
    "installable": True,
    "depends": [
        "hr_expense",
        "hr_expense_tier_validation",
        "hr_expense_advance_clearing",
        # La factura precargada va a un diario con documentos (localización
        # argentina): ver views/account_move_views.xml.
        "l10n_latam_invoice_document",
    ],
    "data": [
        "security/fund_expense_security.xml",
        "security/ir.model.access.csv",
        "views/account_journal_views.xml",
        "views/account_move_views.xml",
        "views/account_payment_views.xml",
        "views/hr_expense_views.xml",
        "views/hr_expense_sheet_views.xml",
        "views/product_views.xml",
        "views/tier_definition_views.xml",
        "views/fund_expense_type_views.xml",
        "report/fund_expense_report_templates.xml",
        "report/fund_expense_travel_templates.xml",
        "data/fund_expense_type_data.xml",
    ],
}
