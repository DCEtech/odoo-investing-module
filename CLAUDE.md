# CLAUDE.md — odoo-investing (RemontiaLabs)

Contexto para Claude Code (VS Code / CLI). Léelo entero antes de tocar código.

## 1. Qué es este proyecto

Módulo Odoo **`investing`** para seguir una cartera de inversión (acciones, ETF, cripto)
y estimar la fiscalidad española de las ventas:

- Precios y su histórico vía `yfinance` (cron diario + botón de sincronizar).
- Compras/ventas con **FIFO obligatorio** (art. 37.2 LIRPF):
  `investing.buy.sell.history`.
- **Estimación del impuesto anual** por inversiones (`investing.tax.year`) con escalas
  **parametrizables** por régimen y ejercicio (`investing.tax.scale`).

Es a la vez un proyecto de aprendizaje y una base para venderlo como servicio de la
consultora: prioriza código mantenible, migrable y fiscalmente defendible.

| Parámetro      | Valor                                                                |
| -------------- | -------------------------------------------------------------------- |
| Odoo           | **19.0** Community (`version` del manifest: `19.0.x.y.z`)            |
| Python         | 3.12+                                                                |
| Licencia       | LGPL-3                                                               |
| Nombre técnico | `investing` → la carpeta del módulo **debe** llamarse `investing`    |
| Repositorio    | `remontialabs/odoo-investing`, plantilla OCA, módulo en `investing/` |
| Autor          | RemontiaLabs (mantenedor DCEtech); publicado gratis en Odoo Apps     |
| Dependencias   | `base` · Python: `yfinance` (declarada en `external_dependencies`)   |

## 2. Mapa del código

Rutas relativas a `investing/` (la raíz del repo es la plantilla OCA:
`.pre-commit-config.yaml`, `.github/`, `requirements.txt` generado, `scripts/`).

```
models/
  company.py           investing.company  (activo: ticker, precio, divisa como Char)
  price_history.py     investing.price.history
  portfolio.py         investing.portfolio (posición) + sell() FIFO
  buy_sell_history.py  investing.buy.sell.history (lotes de compra y ventas)
  tax_scale.py         investing.tax.scale(+.line)  escalas por régimen/año
  tax_year.py          investing.tax.year(+.line)   estimación fiscal anual
  dividend.py          investing.dividend (bruto, retención, neto)
  import_batch.py      investing.import.batch(+.line): ficheros, vista previa, importación
services/
  importers/           parsers PUROS por bróker y formato (registro en __init__.py)
    trade_republic.py      CSV "Transaction export" (columnas por nombre)
    trade_republic_pdf.py  PDF por operación (estructura, multi-idioma)
  performance.py       series diarias capital aportado / invertido (puro)
  tax_engine.py        aritmética fiscal PURA (sin Odoo) → testeable aislada
  yfinance_service.py  integración externa (import protegido)
wizards/               nueva operación (compra/venta) e importación de extractos
readme/                fragmentos de la ficha (inglés): generan README.rst e index.html
static/description/    icon.png, main_screenshot.png (portada; fuente en scripts/store_cover.html)
data/investing_tax_scale_data.xml   tipos vigentes (noupdate) — revisar cada año
tests/                 test_tax_engine, test_fifo, test_tax_year
```

## 3. Reglas de dominio (no negociables)

1. **FIFO**: una venta solo consume lotes con `date <= fecha venta`, ordenados por
   `date, id`. Vender más de lo poseído ⇒ `UserError`. Cantidades con `float_compare` /
   `float_is_zero` y `QTY_DIGITS = 8` (cripto fraccionada).
2. **Los tipos impositivos NUNCA van en código**. Viven en `investing.tax.scale`. Para
   un ejercicio nuevo: duplicar la escala (el `copy()` sube el año) o añadir un registro
   en `data/investing_tax_scale_data.xml`. Antes, verificar la norma con la skill
   `hacienda-inversiones`.
3. `services/tax_engine.py` no importa Odoo. Si añades una regla fiscal, va primero ahí
   con su test unitario y después se conecta desde el modelo.
4. Fechas: Odoo guarda `Datetime` en UTC; el ejercicio fiscal se corta en hora local
   (`_get_utc_bounds`). No compares años con `date.year` sobre el valor UTC.
5. **Importaciones idempotentes**: `(source, external_id)` único en historial y
   dividendos, y huella `match_key` (ISIN o CRYPTO:<símbolo> | tipo) +
   cantidad/importe + fecha ±3 días entre fuentes (CSV vs PDF). Nunca crear operaciones
   de bróker sin pasar por `investing.import.batch`.
6. Comisiones: forman parte del coste de adquisición (compra) y restan del valor de
   transmisión (venta), art. 35 LIRPF; ya entran en el `realized_profit` del FIFO.
7. Toda cifra fiscal mostrada al usuario es **estimación orientativa**, nunca
   asesoramiento. Mantén los avisos de la vista.
8. **Precio en tiempo real** (`static/src/live_price/`): solo cripto en EUR, canal
   público de Kraken `wss://ws.kraken.com/v2` (sin cuenta ni claves), abierto **desde el
   navegador**. Es solo visual: nunca se guarda ni toca el FIFO/impuestos. Reglas de
   seguridad: URL fija en código, cero librerías de terceros (WebSocket nativo),
   mensajes validados (`parseTickerMessage`: canal, símbolo pedido, número finito > 0) y
   descartados si saltan más de un 25 % sobre el precio guardado (primer valor) o un 10
   % sobre el anterior. Lo persistido viene del cron "Investing: Refresh Prices" (cada
   15 min, Yahoo).

### Limitaciones conocidas (documentadas a propósito, no "arreglarlas" sin plan)

- Compras/ventas en divisa extranjera no se convierten a EUR (los dividendos PDF sí).
- Reglas de recompra (art. 33.5 LIRPF) en `services/tax_engine.repurchase_adjustments`,
  según DGT V0913-08 (texto oficial verificado; sus ejemplos son tests con las cifras de
  la DGT): rehace el FIFO por activo, difiere la pérdida de las ÚLTIMAS unidades
  vendidas y la libera al vender las recompradas en una venta definitiva (menos lo que
  esa venta recompra). Ventana por activo (`investing.company._get_repurchase_window`):
  `listing` regulado o equivalente (UE/EEE, NYSE, Nasdaq: DGT V0778-25) 2 meses; `other`
  (y fondos por defecto) 1 año antes/después (33.5.g). Cripto: sin 33.5.f/g;
  `crypto_rule` del ejercicio (prudente 33.5.e: 1 año después / sin regla). Criterio
  cripto NO consolidado.
- Tipos de activo: `stock`, `etf`, `fund`, `crypto`. El importador adivina por el nombre
  (`services/asset_type.py`) y la resolución del ticker lo confirma con el quoteType de
  Yahoo.
- Operaciones manuales: solo por el asistente `investing.operation.wizard` (botón "Nueva
  operación": primero Compra/Venta). La posición de Cartera es de solo lectura (se
  deriva del historial). La vista previa de la venta usa
  `investing.portfolio._fifo_plan`, el mismo cálculo que `sell()`: nunca dupliques el
  FIFO en otro sitio.
- Odoo 19, decimales de cantidades: las listas leen `minDigits` y los formularios
  `min_display_digits`; pon ambas opciones
  (`{'digits': [16, 8], 'minDigits': 2, 'min_display_digits': 2}`).
- Los dividendos registrados no entran solos en la estimación: van a mano en "Otros
  rendimientos del ahorro".
- Escenario de referencia calculado a mano: `tests/reference_scenario.py` (lo usan el
  test y `scripts/load_reference_scenario.py`). Si cambias una regla fiscal, recalcula
  ahí a mano primero; nunca copies el resultado del código como "esperado".
- Sin titular (`owner`) ni `company_id`/`ir.rule`: todo se calcula sobre todos los
  datos.
- `investing.portfolio` duplica estado (shares/purchase_price) y su `create()` fusiona
  posiciones existentes; deuda heredada.
- Regímenes soportados: IRPF territorio común y IRNR sin EP. Forales y sociedades (IS)
  no.

## 4. Hoja de ruta acordada

1. **Estructura OCA** (hecha en 19.0.1.9.1 y 19.0.1.10.0): plantilla `copier` v1.49,
   módulo en `investing/`, `readme/`, `wizards/`, pre-commit y XML IDs
   `<modelo>_view_list|form|search`, `<modelo>_action`, `<modelo>_menu`. Al renombrar un
   XML ID existente, pre-migración en `ir_model_data` (ver `migrations/19.0.1.10.0`).
2. **Motor FIFO recalculable**: `investing.transaction` + `investing.fifo.match`
   (venta↔compra, cantidad, coste EUR, valor transmisión EUR). Posición calculada, no
   editable. Titular + multi-compañía + record rules.
3. **Fiscalidad completa**: comisiones, EUR con `res.currency`, regla 2 meses exacta con
   reintegro, tipo de activo (cotizado/no cotizado/cripto), informe para Renta Web.
4. Importadores CSV de brókers, dashboard, alertas.

No mezcles fases en un mismo PR.

## 5. Convenciones (resumen OCA)

- Código, nombres y docstrings en **inglés**; textos de UI en inglés + traducción en
  `i18n/es.po` (el módulo está en inglés y español). Al añadir o cambiar textos:
  `odoo-bin i18n export -c <conf> -d <bd> -l pot -o i18n/investing.pot investing`,
  traduce las entradas nuevas en `es.po` y ejecuta `tests/test_i18n.py` con es_ES
  cargado. Los parsers (`services/importers`) no traducen: sus mensajes se traducen en
  `investing.import.batch._localize_message`; si añades uno, añádelo allí también.
- Orden en la clase: atributos privados → `_default_*` → campos → `_compute_*` →
  constraints/onchange → CRUD → `action_*` → `_metodos_negocio`.
- `string=` solo si difiere del nombre autogenerado (pylint-odoo W8113).
- Type hints en métodos públicos y de negocio; `self.env._("...", **kw)` para traducir
  (nunca f-strings dentro de la cadena traducible).
- Constraints SQL con `models.Constraint(...)` (19.0), no `_sql_constraints`.
- Vistas: `<list>`, `invisible="expr"`, nada de `attrs`.
- Todo modelo nuevo ⇒ líneas en `security/ir.model.access.csv` (user lectura, manager
  CRUD).
- Sin `search()` dentro de bucles; sin `cr.commit()`; excepciones concretas, nunca
  `except Exception: pass`. En crons que iteran registros:
  `with self.env.cr.savepoint():`.
- Commits: `[ADD]|[IMP]|[FIX]|[REF]|[MIG] investing: descripción en inglés`. Ramas:
  `19.0-imp-investing-<tema>`.

## 6. Comandos

```bash
# Instalar/actualizar y ejecutar SOLO los tests del módulo
#  -u: actualiza el módulo · --test-tags=/investing: filtra por módulo
#  --stop-after-init: termina al acabar (útil en CI)
odoo-bin -c odoo.conf -d test_investing -u investing \
  --test-enable --test-tags=/investing --stop-after-init

# Linters que usa la OCA
pylint --load-plugins=pylint_odoo --disable=all --enable=odoolint \
  --valid-odoo-versions=19.0 investing
ruff check . && ruff format --check .
```

```bash
# Antes de cada commit (genera README.rst, index.html y requirements.txt; formatea)
pre-commit run -a
```

El módulo está en `investing/`: en el `addons_path` va la raíz del repo, o un symlink
`ln -s /ruta/odoo-investing/investing /ruta/addons/investing`. JS: módulos ES con
extensión `.esm.js` (convención OCA de eslint); su nombre Odoo incluye `.esm`.

## 7. Skills de este repo

- `/odoo-module-generator` — scaffolding y revisión de módulos/modelos con convención
  OCA.
- `/hacienda-inversiones` — verificar la normativa fiscal vigente según el tipo de
  inversor y traducirla a escalas/reglas del módulo.

## 8. Cómo debes trabajar aquí

1. Antes de desarrollar: ¿lo resuelve el estándar de Odoo o un módulo OCA? Dilo.
2. Si una API de Odoo 19 no te consta, compruébala en el código fuente de la rama 19.0
   antes de usarla. No inventes métodos.
3. Con alternativas técnicas, tabla con: _Impacto en tiempos de entrega · Mantenibilidad
   a largo plazo · Coste de desarrollo · Cuándo elegirla_.
4. Ningún cambio en lógica FIFO o fiscal sin test que lo cubra. Ejecuta los tests antes
   de dar algo por terminado.
5. Normativa fiscal: jamás de memoria. Usa la skill `hacienda-inversiones`, cita fuente
   oficial (BOE, AEAT, DGT) y fecha de verificación.
