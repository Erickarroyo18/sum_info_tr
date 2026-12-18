# Habilitación por TI y protección de datos

**Estado de entrega**. El módulo está apagado. No se entregan claves, permisos empresariales, un contrato de descubrimiento ni una política operativa. La instalación base y el procesamiento de archivos no requieren privilegios administrativos. No hay elevación automática para el enriquecimiento.

## Antes de autorizar

1. Verificar con privacidad, legal y seguridad la finalidad, base jurídica, aviso a los interesados cuando proceda, región, transferencias, responsables y subencargados, tratamiento de entradas y salidas, acceso humano, uso para entrenamiento, plazos de retención, supresión y gestión de incidentes. Registrar las condiciones y fechas del contrato que realmente se usará. Esta instalación no tiene un contrato verificado.
2. Confirmar por fuente la licencia de consulta, tratamiento por terceros, almacenamiento, revisión y exportación comercial. Mantener un registro protegido de procedencia con un identificador opaco por ficha individual y evidencia por canal. Una página pública por sí sola no acredita permiso. No reutilizar resultados o enlaces de Grounding para recopilar Leads.
3. Aprobar modelo, proyecto empresarial, cuotas, costes y límites de salida. No usar el nivel gratuito con datos comerciales o personales sin autorización específica. Un contrato de pago y la opción `store=false` no garantizan retención cero. Deben revisarse también registros de seguridad, abuso, cachés y copias.
4. Validar la versión del SDK y el modelo en una prueba controlada con datos ficticios y autorización expresa para realizar llamadas y asumir costes. La prueba automatizada usa un transporte simulado. Ver las [verificaciones pendientes](ARQUITECTURA.md).

## Implantación

La política se valida contra [Policy 1.0](schemas/Policy-1.0.schema.json) y comprobaciones adicionales. El [ejemplo inerte](policy.disabled.example.json) falla deliberadamente la validación de autorización, vigencia y credencial. No desplegarlo tal cual.

- **Windows**. TI administra el valor de texto `Policy` de tipo REG_SZ en `HKLM\SOFTWARE\Policies\ProspectCleaner`, vista de 64 bits. Usar una ACL de máquina que solo permita escritura a TI/SYSTEM y lectura al grupo autorizado. Verificar con un operador estándar que no pueda sustituir el valor o la clave. El programa consulta el registro del equipo y confía en sus ACL, sin leer HKCU. La comprobación efectiva de las ACL de Windows y la carpeta de resultados corresponde al despliegue de TI.
- **macOS/Linux**. Usar `/etc/prospect-cleaner/policy.json`, propiedad de root, grupo de operadores, modo 0640 y directorio 0750. La aplicación comprueba los propietarios y modos de la cadena de directorios, abre el archivo sin seguir enlaces y exige un archivo regular. TI debe excluir ACL adicionales que permitan edición a terceros.
- Proteger también el código y el entorno Python frente a cambios no autorizados. Una aplicación Python instalada en un directorio editable por el operador no puede imponer restricciones al resto del equipo. Aplicar los controles de red, cuenta y proyecto en la infraestructura administrada.
- Limitar las salidas de la aplicación a HTTPS con certificados válidos hacia `generativelanguage.googleapis.com` para el proyecto autorizado. El código restringe el envío a POST de Interactions v1 sin redirecciones. No habilita navegadores, buscadores, recuperación de URLs ni telemetría propia. No activar trazas de transporte que capturen cuerpos o cabeceras.
- Inyectar `GEMINI_API_KEY` desde el gestor corporativo en el proceso aprobado. No incluir la clave en BAT, argumentos, Git, campañas, reportes o tickets. Restringirla al proyecto y servicio necesarios. TI calcula en su gestor la huella SHA-256 del texto UTF-8 de la clave sin espacios externos y registra sus 64 caracteres hexadecimales en minúscula en `credential_sha256`. Rotar ambas de forma coordinada. Una variable que solo contenga un marcador de proxy no pasa esta comparación.

## Contenido administrado

La política actual admite una campaña por instalación, hasta 5.000 fichas y un máximo de 2 MB en UTF-8. Aplican también los límites del registro del equipo. Usar un catálogo acotado al operador y la campaña, con una sola persona por ficha.

| Parámetro | Responsabilidad de TI |
|---|---|
| `authorized`, `commercial_processing_approved`, `export_approved` | Solo se admite el booleano verdadero tras documentar los permisos respectivos. |
| `campaign_id`, `model`, `valid_through`, `limits` | Deben coincidir campaña y modelo. La fecha se evalúa en UTC. El mínimo entre límites administrativos y de campaña tiene prioridad. |
| `corporate_domains` | Asociar el nombre exacto de empresa a dominios corporativos verificados, sin protocolos ni comodines. No registrar proveedores de correo personal. |
| `institutional_domains`, `directory_domains` | Identificar fuentes institucionales y directorios licenciados. Una procedencia desconocida solo puede aparecer dentro de una ficha autorizada y siempre exige revisión. |
| `records` | Declarar identificador opaco, dominio, empresa, nombre, país ISO de dos letras, cargo o null, breve contexto funcional y fecha de comprobación ISO. El contexto debe ser texto profesional mínimo sin URLs, identificadores, ventas, instrucciones ni datos de contacto. |
| `access`, `work_email`, `phone`, `phone_kind` | Solo usar AUTHORIZED para evidencia permitida, atribuida, publicada y vigente. Omitir datos privados. Usar null para canales no acreditados. Solo DIRECT_WORK se admite como teléfono individual. Para registros inaccesibles o excluidos no introducir datos privados. |
| `output_directory`, `retention_days`, `max_age_days` | Precrear la carpeta absoluta aprobada, definir el plazo de los resultados y la antigüedad máxima de la evidencia. |

**Resultados y retención**. En POSIX la carpeta debe pertenecer al usuario ejecutor sin permisos para grupo u otros, por ejemplo 0700. En Windows aplicar permisos NTFS mínimos, sin escritura compartida. Proteger el volumen y las copias de seguridad. Las decisiones vencen al cumplirse el plazo desde su generación y una nueva revisión no reinicia el plazo. El informe incluye `delete_by`. Configurar la eliminación en el sistema de gestión de archivos de TI para Excel, informes, decisiones, copias y exportaciones. La aplicación no borra archivos del operador. No registrar estos artefactos en Git ni publicar el entorno con datos reales o credenciales.

Retirar la política o deshabilitar la preferencia interrumpe nuevas búsquedas. Para revocación inmediata durante una consulta, revocar la credencial en el proveedor y detener el proceso. Las cuotas se cuentan por ejecución. Aplicar cuotas globales y alertas presupuestarias en el proyecto empresarial.
