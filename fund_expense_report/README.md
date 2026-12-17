# Fundación - Rendición de fondos

Lleva a Odoo el **Anexo I: Solicitud de fondos** y el **Anexo II: Rendición de gastos de
viaje y viáticos** sobre la app Gastos (`hr_expense`), con
aprobación por niveles (`hr_expense_tier_validation`) y anticipos
(`hr_expense_advance_clearing`) de OCA.

## Qué agrega

- **El Anexo I es el reporte de gastos.** Se arma de dos maneras:
  - Administración crea el reporte y le agrega los renglones.
  - Se suben **gastos sueltos** (*Mis gastos*, la app del celular o *Subir* con la foto del
    ticket), los sube Administración o cada empleado, y después se tildan y se usa **Crear
    reporte**. Un reporte es de un solo empleado; si se mezclan *Empresa* y *Empleado*, el
    núcleo arma dos y el concepto lo aclara (*- Paga la empresa* / *- Reintegro*).
  - **Viaje o evento** (`fund_event`) en cada gasto, para agruparlos. *Crear reporte* propone
    como concepto el viaje o evento si es el mismo en todos, o *Gastos de <mes>* si son de un
    mismo mes.
  - **Gastos por reportar** (*Reportes de gastos*, solo para *Gastos / Todos los aprobadores*):
    los gastos sueltos de todos los empleados, agrupados por empleado. *Reportes de gastos*
    pasa a ser un desplegable con *Todos los reportes* primero.
  - No usa la lectura automática de tickets (OCR con créditos de Odoo).
- **Quién tiene la firma:** como en Expedientes, el Anexo en aprobación muestra arriba un cartel
  amarillo *Esperando aprobación de «paso»: nombres* con el nivel en turno y sus aprobadores, o uno
  rojo con quién lo rechazó. La conformidad del Gerente (`fund_expense_batch_approval`) muestra el
  mismo cartel (modelo abstracto `fund.expense.approval.holder`).
- **Revisión de Administración** (paso 1, grupo *Rendiciones: Administración*): revisa el
  Anexo antes de las firmas y, mientras le toca, **edita** la hoja y sus renglones. Se saltea si
  el Anexo lo creó alguien del grupo.
  - La opción *Permitir editar a los revisores* de OCA solo sirve si la tienen todos los niveles.
    Acá vale por nivel: edita quien tiene ese nivel pendiente y le toca ahora.
- **Distribución analítica obligatoria según la cuenta contable** (p. ej. *Partida
  Presupuestaria*): valen las reglas de los planes para **facturas**, o para **asientos varios**
  si se rinde un anticipo. No hace falta una regla para *Gastos*.
  - Se controla cuando Administración valida su revisión (o al enviar, si el Anexo lo creó
    Administración) y, en los reintegros al empleado, otra vez con la última firma. Al empleado
    no se le pide. El mensaje nombra los gastos y sus cuentas.
  - Los gastos en 0 no se controlan: no se contabilizan.
- **Firma del responsable del área a demanda:** la pide Administración con **Requiere aprobación
  del área**, antes de enviar o durante el Anexo en aprobación.
  - **Responsable del área** (`department_manager_user_id`): se propone el responsable del
    departamento del empleado y Administración lo puede cambiar. La propuesta queda vacía si
    pide el propio responsable o si es de *Gerencia de Administración y Finanzas*.
  - Si cambia con el Anexo en aprobación, se crea o se borra la revisión del área (solo si está
    pendiente), se actualiza a quién le toca y se renumeran los pasos.
- **Al enviar** una hoja:
  - controla que cada gasto (salvo el anticipo) tenga **N° de comprobante y fecha**; el
    **proveedor es opcional**;
  - si paga la empresa y un gasto no tiene proveedor, su categoría tiene que tener **proveedor
    por defecto**;
  - **pide las aprobaciones solo**, sin el paso manual de "Solicitar validación".
- **Al aprobarse el último nivel**, la hoja queda **aprobada sola** y se crean sus asientos. Quien
  aprueba no necesita ser aprobador de Gastos. Se mantienen los controles del núcleo y del
  anticipo.
- **Una sola aprobación en pantalla:** mientras la hoja está en niveles, el formulario oculta
  *Aprobar* y *Rechazar* del núcleo, y no se crea la actividad estándar. El campo *Manager* no se
  muestra: el que firma es el Responsable del área.
- **Al rechazar un nivel** se pide siempre el motivo y la hoja pasa a **Rechazado**, con el motivo
  en el historial. Se conservan las firmas hechas, las aprobaciones que faltaban quedan canceladas
  y el empleado la pasa a borrador para corregirla y reenviarla (ahí se piden las firmas de nuevo).
- **Pagado por** se propone según quién carga: *Empresa* si es Administración (*Gastos / Todos
  los aprobadores*), *Empleado* si es el propio empleado subiendo sus tickets. Un renglón nuevo
  en un Anexo que ya tiene renglones toma el pagador del Anexo.
- **Pagado por la empresa** (el caso normal). Al aprobarse el último nivel, en lugar de los
  pagos del núcleo se precarga **un borrador de factura por comprobante** (proveedor y número),
  con renglones, cuentas, analítica y adjuntos, vinculado al Anexo:
  - Lleva el **número del comprobante** (en *Número de documento* si el diario usa documentos y
    el formato es válido; siempre en *Referencia*) y su **fecha** como fecha de factura.
  - Si el gasto no tiene proveedor, va al **proveedor por defecto de su categoría**
    (*Configuración → Categorías de gastos → Rendiciones*).
  - Administración completa el comprobante, confirma (entra al Libro IVA) y paga por el circuito
    habitual. La hoja pasa sola a *Contabilizado* y a *Pagado*.
  - **Si la factura llega después**, el botón *Pagar sin factura* del borrador abre el pago al
    proveedor. Al confirmar la factura, ese pago se concilia solo.
  - Rechazar o volver a borrador la hoja borra los borradores. Si hay una factura confirmada o un
    pago hecho, primero hay que anularlos.
- **Pagado por el empleado** queda para reintegros y anticipos, como en el núcleo.
- **Fondo de pago** (`fund_journal_id`): diario de banco (**fondo fijo**, transferencia), de
  efectivo (**caja chica**) o de **tarjeta de crédito**. Solo lo elige el grupo *Gerencia de
  Administración y Finanzas*, también durante la aprobación. Se propone al registrar el pago.
- **Comprobante** en cada gasto: número y fecha (obligatorios), proveedor (opcional, siempre
  visible) y CUIT. El proveedor no se da de alta rápida desde el gasto: *Crear y editar* abre el
  formulario, para cargar el CUIT.
- **Español para los anticipos de OCA:** `hr_expense_advance_clearing` no trae traducción; la
  carga este módulo desde `i18n_extra/es.po` (menús, campos y vistas).
- **Aprobadores:** quien tiene que aprobar una rendición la ve y la aprueba aunque no tenga
  permisos de Gastos.
- **PDF "Anexo I - Solicitud de fondos"** (*Imprimir* en la hoja), con las tres firmas tomadas
  de las aprobaciones y el recuadro de fondos.
- **Tipos de rendición** (*Gastos → Configuración → Tipos de rendición*, modelo
  `fund.expense.type`). Cada Anexo y cada gasto tiene el suyo. El tipo define qué PDF imprime el
  Anexo, quién paga y qué admite. Vienen dos: *Fondo fijo* (Anexo I, el que se propone) y
  *Viajes* (Anexo II). *Crear reporte* arma un Anexo por tipo.
- **Rendición de viajes (Anexo II).** Mismo circuito de firmas que el Anexo I, y además:
  - **Ya pagado por la empresa:** el hotel o el pasaje que se compró antes va con importe 0, sin
    N° de comprobante ni asiento. Solo se informa; la factura sigue su circuito aparte. Un
    Anexo que solo tiene estos gastos se cierra al aprobarse, sin asiento.
  - **Sin comprobante fiscal:** para gastos sin número (p. ej. Uber). No pide el número, pero
    para enviar hay que **adjuntar el recibo** (botón *Adjuntar recibo* en la ventana del gasto).
  - Un gasto en 0 sin *Ya pagado por la empresa* no se puede enviar.
  - **Importe rendido y aprobado:** al enviar se guarda lo que rindió el empleado.
    Administración, en su revisión, corrige el importe en el mismo renglón (hasta 0): ese es el
    importe aprobado, el que se contabiliza y se paga. Si el Anexo vuelve a borrador, se repone
    lo rendido.
  - **Adelanto:** se pide con un Anexo con anticipo (imprime el Anexo I) y se vincula en
    *Anticipo a rendir*. El Anexo muestra cuánto hay que reintegrar o devolver. Si el empleado
    tiene un anticipo sin rendir y no se lo vinculó, sale un aviso que no bloquea.
  - **Moneda:** los gastos se cargan en su moneda y se rinden en la de la compañía. El PDF
    muestra las dos.
  - **Itinerario** (informativo y opcional): tramos con partida, llegada, modo de viaje, fechas y
    horas locales. El total de días cuenta el primero y el último.
  - **Secciones del PDF:** salen de la categoría del gasto (*Sección del Anexo II*).
- En las **definiciones de aprobación**, el campo *Paso del Anexo I* indica qué paso es cada
  nivel: revisión de Administración, responsable del área o Gerencia AyF.
- Las rendiciones aparecen en la app **Mis aprobaciones**
  ([tier-validation-apps](https://github.com/aceleradora-la/tier-validation-apps)) sin
  configuración extra.

## Configuración después de instalar

1. **Grupos:**
   - *Gastos → Gerencia de Administración y Finanzas* a quienes firman el nivel 3. Incluye
     *Gastos / Administrador*.
   - *Rendiciones: Administración* (en *Otros*) a quienes revisan los Anexos. Incluye *Gastos /
     Todos los aprobadores*.
2. **Definiciones de aprobación** del modelo *Informe de gastos*:

   | Nivel | Validado por | Dominio | Secuencia | Paso del Anexo I | Permitir editar |
   |---|---|---|---|---|---|
   | Revisión ADM | Grupo → **Rendiciones: Administración** | `[]` | **30** | 1. Revisión de Administración | **Sí** |
   | Responsable del área | Campo → **Responsable del área** | `[]` | **20** | 2. Responsable del área | No |
   | Gerencia AyF | Grupo → **Gerencia de Administración y Finanzas** | `[]` | **10** | 3. Gerencia Adm. y Fin. | No |

   Cuándo aplica cada paso lo decide el *Paso del Anexo I*: la revisión ADM se saltea si el
   Anexo lo creó Administración, y el área solo firma si se tildó *Requiere aprobación del área*.
   Todas con *Aprobar en secuencia*. **Ojo con el orden:** en `base_tier_validation` 18 firma
   primero la definición de **mayor** secuencia (`request_validation` las recorre en orden
   descendente y numera las revisiones 1, 2, ...).
3. **Departamentos:** cada área con su **responsable**, y ese empleado con su usuario.
4. **Diario de gastos de empleados** (*Ajustes → Gastos*): un diario de compras propio (p. ej.
   "Rendiciones de gastos") **sin "Usa documentos"**. Con la localización argentina, un diario de
   compras con documentos exige tipo y número de comprobante fiscal al contabilizar la hoja, y el
   reintegro al empleado no es una factura: los comprobantes de terceros van en cada renglón.
5. **Facturas de proveedor:** un diario de compras con documentos, distinto del anterior. Las
   facturas del Anexo van a ese diario.
6. **Tarjeta de crédito:** para que el Anexo tilde *Tarjeta*, el diario tiene que ser de tipo
   *Tarjeta de crédito*. Un diario de tipo banco se muestra como *Fondo fijo*.
7. **Con la aprobación de pago de facturas** (`account_move_payment_tier_validation`): sumar
   `("fund_expense_sheet_id", "=", False)` al dominio de su definición, para que las facturas de
   un Anexo no pidan una segunda aprobación.
8. **Para los viajes:**
   - En cada **categoría de gasto**, *Rendiciones → Sección del Anexo II*. Sin definir, va a la
     III. Las categorías de viaje, sin impuestos de compra (todo es gasto, sin IVA crédito) y
     sin costo fijo.
   - **Anticipos:** la cuenta de gasto del producto *Employee Advance* (de tipo **activo
     corriente** y conciliable; *por cobrar* no sirve: Odoo no la admite en el asiento del
     anticipo, y se avisa al enviarlo) y el **diario de compensación** de la compañía.

## Límites

- Un Anexo rinde un solo anticipo (límite de `hr_expense_advance_clearing`).
- Todos los gastos de un Anexo tienen el mismo pagador (límite del núcleo).

- El control de proveedor con CUIT aplica a todas las hojas de gastos de la compañía.
- Aprobar el último nivel crea los asientos o las facturas: si falta configuración contable
  (diario, cuentas), el error aparece al aprobar.
- Pagar antes de la factura se concilia solo si el pago tiene asiento. Si la factura está
  bloqueada por otra aprobación, se concilia a mano desde sus créditos pendientes.
