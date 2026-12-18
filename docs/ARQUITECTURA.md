# Arquitectura y decisiones técnicas de 2.0

## Una ruta de ejecución

El BAT y la terminal usan `prospect_cleaner.cli`. El manifiesto aporta las cuatro fuentes, sus columnas y la salida. Los ajustes comerciales se leen en el archivo contiguo `.settings.json`. No se ha cambiado la política de oportunidades externas. La campaña original mantiene sus ajustes.

```mermaid
flowchart TD
    A[Leer y normalizar] --> B[Limpiar cuentas y resolver oportunidades]
    B --> C[Evaluar contactos y generar resultado local]
    C --> D{Modo de ejecución}
    D -->|Offline o sin módulo| E[Exportar Excel e informe]
    D -->|Preferencia habilitada| F[Comprobar TI y preparar plan]
    F --> G{Confirmación en terminal}
    G -->|No| E
    G -->|Sí| H[Filtrar fichas autorizadas]
    H --> I[Extraer con Gemini y validar referencias locales]
    I --> J[Evaluar propuestas sobre copias]
    J --> K[Exportar base, propuestas y decisiones pendientes]
    D -->|Decisiones locales| L[Revalidar política, ficha, identidad y huella]
    L --> M[Repetir evaluación determinista]
    M --> N[Incorporar solo aprobaciones válidas]
    N --> E
    I -->|Fallo| E
```

En `pipeline._evaluate` se concentran las etapas existentes de resolución, procesamiento, calificación, validación contra **todas** las hojas de Active Leads, selección, geografía, generación y protección de comparaciones incompletas. El resultado inicial es la referencia inalterada. Cada propuesta se prueba sobre una copia de los contactos con la misma función. Se conservan las reglas de país y provincia de V1, incluido el tratamiento de teléfonos internacionales no estándar. La única capa que manipula DataFrames dentro de la extensión es `integration.py`.

La confirmación cubre un único plan de campaña, incluidos los reintentos acotados que se muestran al operador. El modo no interactivo no da consentimiento. La política se comprueba antes y después de la confirmación. No se instancia el cliente durante importación, rechazo o revisión local. Sin dependencias opcionales, permiso, comparación segura o credencial, la extensión se omite y se exporta el resultado base.

## Componentes y límites

| Componente en `prospect_cleaner/enrichment` | Función |
|---|---|
| `runner`, `config` | Aislar fallos, comprobar preferencias, autorización de TI, límites, vigencia y carpeta privada. |
| `query_builder` | Planificar por prioridad y deduplicar objetivos. El número SAP y la posición de la fila se guardan localmente. |
| `source_provider` | Separar la obtención de fichas individuales de su análisis. Clasificar por dominio verificado. Rechazar datos personales, caducados o sin respaldo profesional. |
| `provider`, `gemini_client` | Definir el puerto de análisis, el prompt versionado y la única comunicación HTTPS externa. |
| `contracts`, `schemas`, `response_validator` | Validar solicitudes, resultados, referencias por campo, decisiones y el subconjunto JSON para el modelo. |
| `service` | Aplicar presupuestos, secuencia, cancelación, límites temporales y clasificación de errores. |
| `review`, `integration` | Revisar por candidato, contrastar con las fichas vigentes y volver a evaluar con las reglas de campaña. |

### Minimización y evidencia

Se priorizan personas sin canales, cuentas sin selección, personas seleccionadas con un canal y, si la campaña lo permite, alternativas a Active Leads. Se excluyen cuentas no elegibles, ambiguas por nombre o con identidad en conflicto. La comparación de oportunidades mantiene su propia opción de CLI. La sección de campaña permite indicar cargos objetivo para orientar el análisis. El catálogo Job Title de V1 resuelve la elegibilidad final.

El proveedor inicial usa exclusivamente un directorio local gestionado por TI. Admite hasta 20 referencias por objetivo, prioriza dominios corporativos, institucionales y directorios autorizados, y marca los restantes como desconocidos. La autorización es por ficha explícita. No se descarga contenido de red ni se resuelven nombres de dominio. `SourceProvider` permite una futura integración licenciada. Antes de añadir recuperación web se requerirá una revisión de licencias y controles de destinos, DNS, redirecciones, tamaño y contenido. No hay autorización de rastreo en esta versión.

Cada ficha corresponde a una persona y contiene una descripción profesional breve. Gemini analiza el contexto del cargo y su pertinencia, identifica posibles contradicciones y devuelve campos literales y referencias efímeras. El análisis no transmite cuentas SAP, identificadores Salesforce, segmento, importes, listas de Active Leads, hojas de cálculo, correos ni teléfonos como campos. TI debe revisar el texto libre antes de distribuirlo. Los filtros locales para datos incrustados son una defensa adicional y no sustituyen esa revisión.

No se permite que el modelo aporte direcciones, números o URLs. Solo puede indicar tipos de canales existentes. El código resuelve cada canal mediante la ficha exacta, con normalización de V1, bloqueo del dominio interno, dominios corporativos verificados y validación del número por país con phonenumberslite. Solo se aceptan teléfonos directos de trabajo publicados y autorizados. La existencia y relación laboral dependen de la calidad de la evidencia que administra TI. No se prueban direcciones o teléfonos mediante mensajes ni llamadas.

La respuesta se rechaza si contiene propiedades inesperadas, tipos incorrectos, claves repetidas, referencias inexistentes, personas no respaldadas o un número excesivo de candidatos. Los homónimos y cargos incompatibles quedan en revisión. Las fuentes no oficiales y desconocidas se distinguen por propuesta y campo. El formato, el dominio y una coincidencia de texto por sí solos no autorizan exportación.

### API y verificaciones

El **18 de diciembre de 2026 UTC**, según el reloj de la máquina, se consultaron el README distribuido como METADATA y las definiciones del SDK oficial [google-genai 3.11.1](https://pypi.org/project/google-genai/3.11.1/). Su guía de inicio recomienda **Interactions** para código nuevo y ejemplifica salida JSON estructurada con `gemini-4-hydrogen`. Es el modelo predeterminado provisional, centralizado en `config.DEFAULT_MODEL`, reemplazable por configuración autorizada. Confirmar disponibilidad en el proyecto, región, precio y compatibilidad antes de producción.

La petición usa `client.aio.interactions.create` sobre v1 con instrucciones separadas, entrada JSON, `response_format` de texto JSON, sin herramientas, con `store=False`, hasta 2.048 tokens de salida, sin continuación automática y con un solo intento interno. Se verifica `status`, `output_text` y, cuando está disponible, `usage.total_tokens`. No se mezclan estructuras de Generate Content. La interfaz estructurada completa usa Pydantic estricto y JSON Schema 2020-12. El adaptador proyecta un subconjunto de propiedades, objetos, listas, enumeraciones y nulabilidad. Los límites y coherencia se exigen de nuevo localmente. Para regenerar los seis [esquemas 1.0](schemas/) ejecuta `python -m prospect_cleaner.enrichment.schemas` en la raíz con las dependencias opcionales.

**Pendiente de verificación web**. El proxy devolvió 403 al acceder a ai.google.dev. La documentación incluida con el SDK permitió probar la serialización y el tratamiento de respuestas simuladas. Las siguientes referencias requieren consulta directa antes de habilitar producción. No se verificaron sus términos ni la disponibilidad real del servicio.

- [Guía general](https://ai.google.dev/gemini-api/docs) y [salida estructurada](https://ai.google.dev/gemini-api/docs/structured-output)
- [Google Search](https://ai.google.dev/gemini-api/docs/google-search) y [contexto de URL](https://ai.google.dev/gemini-api/docs/url-context)
- [Claves](https://ai.google.dev/gemini-api/docs/api-key), [límites](https://ai.google.dev/gemini-api/docs/rate-limits) y [gestión de errores](https://ai.google.dev/gemini-api/docs/troubleshooting)
- [Términos de Gemini API](https://ai.google.dev/gemini-api/terms)

### Fallos, tiempos y costes

Por defecto se procesan secuencialmente hasta 50 intentos por campaña, tres por cuenta y dos por persona conocida. Se admiten hasta tres candidatos por cuenta y se respeta el límite comercial de uno a tres. Los tiempos iniciales son 5 s de conexión, 10 s de fuente, 45 s por petición, 90 s por objetivo y 600 s de actividad de enriquecimiento por campaña. Los límites se pueden reducir. El proceso comercial, el diálogo y la escritura de Excel no consumen el plazo de búsqueda.

Cada intento consume cuota antes de invocar al proveedor. Sin herramientas o continuaciones no hay búsquedas facturables anidadas. El total de tokens comunicado por el SDK puede ser parcial si falla el transporte. El informe diferencia objetivos, intentos, estados y consumo. Una fila por fuente en Auditoria_Enriquecimiento puede repetir los metadatos de la misma solicitud. Para totales usa el resumen, sin sumar esas filas.

Se reintentan de forma limitada timeouts, 408, 429 y 500/502/503/504 con espera exponencial, variación aleatoria y Retry-After cuando procede. Un bloqueo, un 400 o un JSON incorrecto no provocan una reparación automática. Credenciales denegadas, cuota agotada, cancelación y tres fallos técnicos consecutivos interrumpen las llamadas posteriores. Los éxitos anteriores se mantienen. Un error técnico nunca equivale a ausencia de la persona.

### Revisión y persistencia

El Excel utiliza el escritor de V1, que fuerza texto en cadenas y sustituye el destino después de guardar el temporal. El informe y las decisiones usan asimismo reemplazo atómico individual. Los tres archivos no forman una transacción conjunta. Un error al escribir la plantilla de revisión queda en el reporte. Si Excel está bloqueado, el libro anterior se conserva.

La plantilla de decisiones contiene referencias, canales, acciones, campaña y fecha. El identificador SHA-256 vincula la propuesta a la solicitud, fila, canales previos, evidencia, valores, campaña y fecha. Sirve para detectar cambios y desajustes, no como firma de autoría. Proteger los archivos con los permisos de TI. La relectura comprueba la vigencia y vuelve a construir los valores desde el directorio local autorizado. No toma valores del Excel editado, ni del modelo, ni del operador.

Una aprobación se aplica en memoria, nunca al archivo de entrada. Se bloquean conflictos, duplicados, cuentas no resueltas, Active Leads y propuestas que desplacen un contacto READY o no obtengan READY ellas mismas. Cada aprobación se contrasta con las anteriores. Esta estrategia conservadora repite el procesamiento local por propuesta y puede aumentar el tiempo en campañas grandes. No existe caché persistente de contenido externo ni escritura en Salesforce.
