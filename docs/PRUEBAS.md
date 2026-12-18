# Validación de Prospect Cleaner 2.0

## Línea base

El 18 de diciembre de 2026 (reloj UTC del entorno), antes de modificar el código de
`208a67c`, Python 3.12.14 en Linux con las versiones de requirements.txt ejecutó
`python -m pytest tests -q -p no:cacheprovider`. Pasaron 257 pruebas en 2,76 s.

La referencia es la CLI con --campaign, su política independiente de oportunidades,
las cuatro fuentes canónicas, la resolución exacta de identidad, la deduplicación,
los estados de selección y generación, las 19 columnas de ambas hojas principales,
las auditorías, el JSON y la sustitución atómica por archivo. El README anterior
mostraba una interfaz anterior a la implementación de campañas.

## Resultados finales

Se usaron dos entornos virtuales de Python 3.12.14 en Linux. La suite ejecutada desde la raíz con `python -B -m pytest tests -q -p no:cacheprovider` produjo los siguientes resultados.

| Entorno | Aprobadas | Fallidas | Omitidas |
|---|---:|---:|---:|
| V1 antes de cambios | 257 | 0 | 0 |
| V2 solo con requirements.txt | 259 | 0 | 5 módulos opcionales |
| V2 con requirements.txt y requirements-enrichment.txt | 354 | 0 | 0 |

La última ejecución completa duró 18,81 s. Se invocó pytest desde Python con una función de auditoría que bloqueaba y contaba los eventos `socket.connect`, `socket.getaddrinfo` y `socket.sendto`. Se registraron **cero eventos de red**. No hubo llamadas reales a Gemini. Las 257 pruebas originales se conservaron y se agregaron 97 casos. La ejecución base incluye dos casos nuevos independientes de las dependencias opcionales.

### Qué se validó

- Se ejecutó el pipeline de `208a67c` sobre el mismo fixture sintético para generar la huella de referencia de `test_offline_v2.py`. La huella incluye los valores de todas las hojas y el informe, normalizando rutas temporales y omitiendo la fecha de ejecución. Coincidió tanto sin sección opcional como con la opción offline explícita. Las pruebas de Excel verifican además tipos, formatos y colores.
- Se probaron preferencias, política ausente, credencial incorrecta, revocación durante la confirmación, directorio inseguro, negativa, entrada vacía, cancelación y terminal no interactiva. Una negativa produjo cero llamadas al cliente.
- Se comprobaron clasificación de fuentes, antigüedad, inyección de instrucciones, rechazo de destinos internos, referencias inventadas, contradicciones, homónimos, restricciones de correo y teléfonos profesionales internacionales.
- El SDK real 3.11.1 construyó peticiones con transporte HTTP simulado. Se inspeccionaron destino, tiempos, esquema, separación de instrucciones y campos transmitidos. Se simularon errores HTTP, timeout, respuestas inválidas y cuota limitada, con pruebas de reintentos, presupuestos e interrupción de fallos reiterados.
- Se ejecutó una campaña desde la CLI pasando por el SDK con transporte simulado. Se comprobó la propuesta pendiente y su posterior aprobación sin una nueva llamada. Se verificaron además rechazo, obsolescencia, cambios de cargos y oportunidades abiertas, duplicados, coincidencias en una hoja adicional de Active Leads, límite de tres y conservación de filas READY.
- Se probaron la escritura de Excel con cadenas que parecen fórmulas, la conservación del libro anterior ante un bloqueo simulado y la recuperación del resultado local ante fallo del proveedor.
- `pip check` no detectó dependencias rotas. Se verificaron los enlaces locales, la lectura de JSON, la sincronización de esquemas y las rutas y terminadores CRLF del BAT.

### Pendientes e incidencias

- La consulta directa a ai.google.dev fue bloqueada por el proxy con HTTP 403. Queda pendiente verificar las ocho referencias y las condiciones del servicio detalladas en [arquitectura](ARQUITECTURA.md).
- No se usaron datos de clientes, credenciales reales ni servicios comerciales. No se ha certificado la disponibilidad real del modelo, consumo facturado, cuotas, retención del proveedor ni la exactitud comercial. El descubrimiento web permanece deshabilitado.
- La aprobación empresarial, la configuración efectiva de la política, el directorio de fichas y la provisión de la clave corresponden a TI. Las pruebas de flujos autorizados inyectaron una política sintética. No se instaló una política de máquina.
- No se ejecutó el BAT por doble clic en Windows ni se ensayaron las ACL del registro, el bloqueo real de Excel de escritorio o macOS nativo. Antes del despliegue, repetir en los equipos objetivo el modo de instalación, una campaña sintética offline, la negativa y la revisión local. Una prueba real contra Gemini requiere una autorización separada.
