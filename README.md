# Comparsa Los Pomelos

## Rifa Verano 2027

La página de compra está en `/rifa.html` y el acceso privado de administración y vendedores
en `/admin.html`. La contraseña de administración se configura en Render. El botón de acceso
no se publica en la página principal.

La app usa Python estándar, sin base de datos ni paquetes externos. Los 500 números (como
texto de tres dígitos), sus estados y los rangos asignados se guardan en `rifa.json` dentro de `RIFA_DATA_DIR`. En Render, el Blueprint
`render.yaml` monta un disco persistente de 1 GB en `/var/data`; el disco conserva reservas
y ventas aunque el servicio se reinicie. El servicio se debe mantener con una sola instancia
para que las escrituras al archivo JSON estén coordinadas.

## Publicar en Render

1. Subí esta carpeta a un repositorio propio de GitHub.
2. En Render, elegí **New → Blueprint** y conectá ese repositorio.
3. Revisá el Blueprint y creá el servicio `los-pomelos`. El plan Starter incluye el
   disco persistente declarado; revisá el precio vigente de Render antes de confirmar.
4. En **Environment**, encontrá `RIFA_ADMIN_PASSWORD`, generada por el Blueprint. Guardala
   en un administrador de contraseñas; también podés reemplazarla por una contraseña larga
   y única. No la pongas en archivos del repositorio ni la compartas por el chat.
5. Esperá a que `/healthz` responda correctamente y abrí la URL del servicio. La administración
   se encuentra en `/admin.html`.

Para cambiar el subdominio de Render, renombrá el servicio existente desde su configuración
en el Dashboard y mantené el mismo nombre en `render.yaml`. No crees un segundo servicio:
el disco persistente de la rifa debe seguir vinculado al servicio original.

Si necesitás conservar un respaldo, hacelo desde el disco persistente de Render y protegé el
archivo: incluye nombres y teléfonos de compradores. La descarga CSV del panel también contiene
datos personales y debe guardarse con cuidado.

## Cuentas y vendedores

1. Iniciá sesión como administración y usá la sección **Vendedores** para cargar nombre,
   WhatsApp internacional y contraseña inicial. La aplicación almacena solo la contraseña
   cifrada; compartí la clave inicial directamente con esa persona.
2. Desde el selector de vendedor/a de la página pública, el comprador elige a quién contactar.
   El servidor asigna la reserva a esa cuenta y crea un enlace de WhatsApp a su número.
   Los números y teléfonos de vendedores no se incluyen en la lista pública.
3. En `/admin.html`, cada vendedor elige su cuenta e inicia sesión para ver y actualizar
   únicamente los números asignados a su cuenta, incluidos los rangos de venta presencial.
   Puede marcar efectivo como **Vendido** o una transferencia como **Reservado**; solo la
   administración puede confirmar una transferencia como **Pagado**.
4. Administración ve todas las ventas, pagos, conflictos y vendedores. Puede editar los
   teléfonos y nombres, restablecer contraseñas y desactivar cuentas; desactivar no borra el
   historial ni reasigna ventas.
5. Para asignar un rango presencial, administración elige vendedor y límites, revisa qué
   números siguen disponibles y confirma. La asignación se valida de nuevo al guardar y
   bloquea esos números para la compra online. Desde el historial se puede reimprimir la
   planilla del rango o devolver a disponibilidad los números todavía sin vender.
6. Para imprimir el paquete completo, administración elige un vendedor y confirma que los
   500 números estén disponibles. Se mezclan al azar y se asignan juntos a esa cuenta:
   25 planillas de 20 números, cada uno una sola vez. La asignación bloquea las reservas
   online; si hay números ocupados, no se asigna parcialmente el paquete.

## Flujo de venta

1. El comprador selecciona vendedor/a y números disponibles, y envía nombre, apellido y teléfono.
2. El servidor procesa los pedidos en orden de llegada, registra la primera reserva y ofrece
   continuar por WhatsApp. Si otro pedido intenta reservar un número ya tomado, mantiene la
   reserva más antigua, rechaza el segundo
   pedido y deja un aviso visible en administración.
3. En `/admin.html`, **Reservado** significa que el pago se debe verificar, **Pagado** es una
   transferencia confirmada y **Vendido** corresponde a un pago en efectivo. La opción
   **Disponible** libera el número y limpia los datos asociados.
4. Se pueden anotar vendedor, fecha, referencia de comprobante y observaciones, revisar
   conflictos, y exportar el registro a CSV.

## Exportaciones imprimibles

En `/rifa.html`, **Exportar disponibles · Guardar como PDF** genera una tabla informativa
actualizada solo con número y estado, sin datos de compradores. En administración, el historial
de rangos permite imprimir una planilla individual y el paquete completo permite generar 25
planillas A4 con 20 números aleatorios por hoja y columnas para nombre y apellido, DNI, teléfono
y domicilio. Los 500 números aparecen una vez en el paquete. Elegí **Guardar como PDF** en el
diálogo de impresión. Las copias son estáticas; verificá los estados en la web antes de vender.
Protegé las planillas presenciales porque pueden contener datos personales escritos a mano.

El sitio no procesa cobros ni recibe comprobantes; el pago se coordina manualmente por
WhatsApp. El navegador abre el chat del vendedor con el mensaje preparado, y el comprador
confirma el envío desde WhatsApp. Antes de vender, confirmá las autorizaciones y condiciones
aplicables para el sorteo.
