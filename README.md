# Prospect Cleaner 2.0

Procesa campañas de cuentas, oportunidades abiertas, contactos y Active Leads. Genera un Excel con candidatos, filas listas para exportar y auditorías, además de un informe JSON. El procesamiento habitual funciona **sin Gemini, credenciales ni conexión de búsqueda**.

La extensión opcional analiza fichas profesionales previamente autorizadas por TI. Cualquier dato nuevo requiere revisión local. La búsqueda comercial en internet, Google Search Grounding, URL Context y ZoomInfo están deshabilitados. No hay un conector de descubrimiento web autorizado en esta entrega.

## Windows con doble clic

1. Coloca los archivos de tu campaña en las rutas indicadas en su manifiesto. El ejemplo [campana_a.json](campaigns/campana_a.json) espera `inputs/campana_a/datos.xlsx`. Los datos comerciales no se distribuyen aquí.
2. Comprueba los nombres de hojas, columnas y hojas adicionales de Active Leads en el manifiesto. Revisa también [los ajustes](campaigns/campana_a.settings.json) y [la política de cargos](campaigns/job_title_rules.json).
3. Cierra el Excel de salida y haz doble clic en **intro.bat**. El lanzador comprueba Python 3.12, prepara el entorno e instala o verifica las dependencias base. La instalación puede requerir acceso al gestor de paquetes. Al terminar abre la carpeta de resultados.

El doble clic conserva la opción histórica de permitir oportunidades externas sin coincidencia para la campaña predeterminada. Una campaña indicada por ruta aplica la comparación conservadora salvo que se pase `--allow-unmatched-outside-campaign`. Esta opción nunca concede autorización de búsqueda.

Para preparar el entorno y ejecutar las pruebas sin procesar archivos de negocio, usa `intro.bat --setup-only`. Para ejecutar una campaña concreta sin enriquecimiento, usa `intro.bat "campaigns\campana_a.json" --offline`.

## Terminal en macOS, Linux o Windows

Desde la raíz del repositorio, con Python 3.12, crea y activa un entorno virtual.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

En Windows PowerShell usa `py -3.12 -m venv .venv` y `.\.venv\Scripts\Activate.ps1`. Con el entorno activo, ejecuta

```bash
python -m pip install -r requirements.txt
python -m pip check
python -B -m pytest tests -q -p no:cacheprovider
python -B -m prospect_cleaner.cli --campaign campaigns/campana_a.json --offline
```

Las rutas de entradas y salida se resuelven desde el JSON de campaña. Se admiten XLSX, XLSM y CSV. Para CSV omite la hoja. Define las fuentes `accounts`, `opportunities`, `contacts` y `active_leads`. Solo Active Leads admite `additional_sheets`. Ajusta `opportunities_are_open_only` según el contenido real. Si es falso, proporciona la columna de etapa. Las oportunidades ambiguas o sin verificar pueden impedir la exportación de filas listas.

## Resultados y revisión

- **LEADS** conserva las 19 columnas comerciales e incluye filas con advertencias. Amarillo indica revisión y gris indica que falta un contacto.
- **LEADS_READY** contiene únicamente filas que superaron las reglas locales. Revisa las auditorías de cuentas, oportunidades, contactos, Active Leads y selección antes de cargar datos en otro sistema.
- **LEADS.report.json** registra recuentos y estados. Los nombres se derivan de `output_path`. Cada ejecución reemplaza el Excel y el informe de esa ruta. Usa una ruta propia para evitar reemplazar el informe de ejemplo ya versionado.

### Análisis externo opcional

TI debe revisar primero la [guía de seguridad y puesta en servicio](docs/SEGURIDAD.md). Solo en un equipo autorizado instala las dependencias adicionales con `python -m pip install -r requirements-enrichment.txt` y ejecuta `python -m pip check`. El BAT no instala esas dependencias. Sin ellas las pruebas específicas del módulo se omiten.

Copia únicamente la sección `online_enrichment` de [los ajustes de ejemplo](campaigns/enrichment.example.settings.json) a `<campaña>.settings.json`. El valor inicial de `enabled` es falso. Tras obtener las autorizaciones, habilita esa preferencia y revisa los cargos objetivo. La CLI muestra el plan en la terminal. Solo **S** o **sí** confirman el lote mostrado. Enter, una negativa, Ctrl+C en el diálogo o una entrada sin terminal conservan el resultado local. Un fallo del proveedor tampoco impide exportar la campaña local.

| Opción | Comportamiento |
|---|---|
| Sin opción | Procesamiento habitual. Si la campaña y TI habilitaron el módulo, ofrece confirmar el plan. |
| `--offline` | Omite el análisis externo y la pregunta. |
| `--online` | Solicita el plan. Mantiene los controles de campaña, TI, terminal, credencial y presupuesto. |
| `--decisions archivo.json` | Revalida decisiones locales sin llamadas. Compatible con `--offline` e incompatible con `--online`. |

1. Revisa **Propuestas_Enriquecimiento** por `proposal_id`. Contrasta cada valor, identidad, dominio, tipo de fuente y fecha con la ficha autorizada identificada por `source_id`. Consulta también **Auditoria_Enriquecimiento** y **Resumen_Enriquecimiento**. Solo se incluyen hojas con información disponible.
2. Si hay propuestas con identidad corroborada, el informe identifica el archivo `*.review-<id>.json` en `enrichment.review_path`. Guarda una copia de trabajo en la carpeta protegida. Cambia solo `action` de `PENDING` a `APPROVE` o `REJECT` por candidato. No añadas datos personales. Una identidad ambigua exige corregir la fuente y obtener una nueva propuesta.
3. Cierra el libro. Aplica las decisiones con el mismo manifiesto y la misma política de oportunidades. Sustituye la ruta de revisión en el ejemplo por la de tu copia.

```bash
python -B -m prospect_cleaner.cli --campaign campaigns/campana_a.json --offline --decisions revision.json
```

En Windows también puedes usar `intro.bat "campaigns\campana_a.json" --decisions "revision.json"`. Si usaste doble clic para generar la propuesta de campana_a, añade `--allow-unmatched-outside-campaign` para conservar ese criterio.

4. Comprueba las decisiones `APPROVED`, `BLOCKED`, `REJECTED` y `PENDING` y el contador `obsolete_decisions`. Cada ejecución parte de los originales. Vuelve a pasar el archivo de decisiones cuando quieras reproducir esa revisión. El sistema no edita las entradas ni utiliza como entrada el Excel de resultados.

## Problemas habituales

| Síntoma | Acción |
|---|---|
| Falta un archivo, hoja o columna | Verifica las rutas relativas, `sheet`, `header_row`, `columns` y `additional_sheets`. |
| Excel bloqueado | Cierra el libro y comprueba los permisos de la carpeta antes de repetir. |
| No aparece el plan | Revisa la preferencia, la instalación opcional, los objetivos elegibles, la política de TI y el estado de la comparación de oportunidades. |
| No hay propuestas | Consulta `statuses`, `errors` y `attempts`. Cero intentos significa que el plan no inició análisis del proveedor. Una fuente inaccesible no demuestra que el contacto no exista. |
| Falta autorización o credencial | Solicita la revisión de TI. No pegues claves en comandos ni archivos. |
| Decisiones obsoletas | Revisa los cambios en entradas, catálogo y vigencia. Las decisiones anteriores no se aplican a otra identidad. |

Consulta [arquitectura](docs/ARQUITECTURA.md), [contratos JSON](docs/schemas/), [pruebas y límites de validación](docs/PRUEBAS.md) e [historial](CHANGELOG.md).
