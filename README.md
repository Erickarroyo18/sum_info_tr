# Prospect Cleaner

## Descripción de este proyecto:
Backend Python para limpiar listas de cuentas y excluir cuentas que tengan oportunidades abiertas. Se busca normalizar el conjunto de datos para un eficiente procesamiento de los mismos.

## Arquitectura

```text
prospect_cleaner/
│
│
├── inputs/
│   ├── LeadsWLClassicToWLEdge?CORP.xlsx
│   └── WLClassicToWLEdgeCorp?Antes.xlsx
├── output/
│   └── resultado.xlsx
│
├── prospect_cleaner/
│   ├── config.py       # Reglas y configuración
│   ├── io_utils.py     # Lectura de Excel/CSV y exportación
│   ├── detection.py    # Detección de columnas por encabezados y contenido
│   ├── normalize.py    # Nombre visible y clave de comparación
│   ├── cleaning.py    # Validación, deduplicación y estados
│   ├── matching.py    # Cruce con oportunidades abiertas
│   ├── pipeline.py    # Orquesta el proceso
│   └── cli.py          # Ejecución por línea de comandos
├── tests/
│    ├── test_normalize.py
│    └── test_matching.py
│
├── README.md
│
└── requirements.txt

```

```mermaid
flowchart TD
 A[Archivo de cuentas] --> D[Lectura]
 B[Archivo de oportunidades] --> D
 C[Contactos opcionales] --> D
 D --> E[Detección de columnas]
 E --> F[Limpieza y validación]
 F --> G[Nombre limpio y clave]
 D --> H[Identificar oportunidades abiertas]
 H --> I[Claves de comparación]
 G --> J[Comparación por ID y clave exacta]
 I --> J
 J --> K[Finales / excluidas / revisión]
 K --> L[Auditoría y validación]
 L --> M[Excel de salida]
```

## Requisitos e instalación

Es necesaio tener instalada una version de Python 3.10 o superior. Para poder saber la versión de ýthon instalada, abrir una terminal en Windows en el buscador escriba lo siguiente:
```
cmd
```
Después copiar y pegar el siguente comando para dar enter:
```bash
python --version
```
ó
```bash
py --version
```
En caso de que sea ncesario instalar una versión de python distinta, utilizar el siguiente comando:

```bash
pip install Python 3.12
```

```bash
python -m venv .venv
```

Activación:
- Windows PowerShell: `.venv\\Scripts\\Activate.ps1`
- macOS/Linux: `source .venv/bin/activate`

```bash
pip install -r requirements.txt
```


## Ejecución

Para ejecutar esta proyecto, neceistamos indicar la ruta sobre la que se encuentra el trabajo. Para esto utilizaremos los siguientes comandos:

```bash
python -m prospect_cleaner.cli --accounts "data/<nombre_del_archivo>.xlsx" --opportunities "data/<nombre_del_archivo>.xlsx" --output "output/resultado.xlsx"
```
En este caso para este proyecto se utilizó el siguiente comando con la siguiente ruta:

```bash
python -m prospect_cleaner.cli --accounts "data/WLClassicToWLEdgeCorp_Antes.xlsx" --opportunities "data/LeadsWLClassicToWLEdge.xlsx" --output "output/resultado.xlsx"
```

Para indicar encabezados exactos si la detección es ambigua:

```bash
python -m prospect_cleaner.cli --accounts "data/WLClassicToWLEdgeCorp_Antes.xlsx" --opportunities "data/LeadsWLClassicToWLEdge.xlsx" --account-name-column "Company Name" --account-id-column "Account ID" --opportunity-account-name-column "Account Name" --opportunity-account-id-column "Account ID" --output "output/resultado.xlsx"
```

También se puede indicar `--opportunity-status-column "Stage"` para que el programa filtre estados abiertos reconocidos. Los nombres de estado deben configurarse en `CleaningConfig` dentro de `config.py`.

Con el siguente comando podemos abrir el archivo que nos de como resultado desde la terminal:
```bash
Invoke-Item ".\output\resultado.xlsx"                                                                  
```

## Hojas de salida

- `Cuentas_Finales`: cuentas no excluidas por coincidencia exacta.
- `Excluidas`: cuentas coincidentes por ID o clave normalizada.
- `Revision_Manual`: posibles coincidencias aproximadas; nunca se excluyen automáticamente.
- `Coincidencias_Exactas`: motivo del cruce.
- `Auditoria_Limpieza`: filas conservadas/eliminadas y motivo.
- `Estados_Desconocidos`: estados no reconocidos.
- `Resumen`: conteos.
- `Columnas_Detectadas`: esquema elegido.
- `Contactos_Referencia`: contactos originales, si se proporcionaron; no se filtran todavía.

## Reglas y advertencias

1. El ID de Salesforce es preferible al nombre.
2. El nombre original se conserva; la clave normalizada se usa solo para comparar.
3. Los sufijos legales de `CleaningConfig.legal_suffixes` se quitan solo de la clave. Revisa esta lista con el equipo comercial: entidades distintas pueden compartir una clave.
4. La coma no se usa para cortar nombres automáticamente.
5. Las coincidencias aproximadas se envían a revisión, no se eliminan.
6. Si el archivo de oportunidades contiene una columna de estado, solo valores incluidos en `open_status_values` se consideran abiertos. Los desconocidos se reportan por separado. Sin columna de estado, el programa asume que el archivo ya contiene solo oportunidades abiertas.
7. La detección de columnas por contenido es heurística. Si hay ambigüedad, indica el encabezado manualmente.
8. Los contactos se incluyen como referencia hasta que se defina una regla de negocio para ellos.
9. Ejecuta pruebas con archivos representativos y revisa el resultado antes de cargarlo a Salesforce.

## Pruebas

Se agregaron test para poder segurarnos de que cualquier otra cosa no vaya a fallar:

```bash
pip install pytest
python -m pytest
```

## Ejecutar todos los test
Ejecutamos todos los test desde la raíz del proyecto con el siguiente comando:
```bash
.venv\Scripts\python.exe -m pytest tests -v
```
en la siguiente ruta:
```
C:\Users\<usuairo>\Downloads\prospect_cleaner_backendFinalVersion\prospect_cleaner_backend\prospect_cleaner> 
```