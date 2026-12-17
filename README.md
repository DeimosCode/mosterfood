# Monsterfood Chile · Pedidos en línea

Aplicación web en Django para Monsterfood Chile: los clientes arman su pedido desde el celular, eligen delivery o retiro, pagan con Mercado Pago o al recibir, y el repartidor recibe una alerta en su celular con el número de orden, la ubicación y los ingredientes que debe llevar.

## Funcionalidades

- **Menú público** con la carta oficial de Monsterfood: Hamburguesas, Churrascos, Completos & Ass y Papas Fritas, con los precios en pesos chilenos.
- **Carrito de compras** guardado en la sesión (7 días): cantidades, notas por producto, subtotal y total.
- **Delivery con costo adicional de $2.000** (configurable con `DELIVERY_FEE`). El retiro en local no tiene costo.
- **Checkout** con nombre, teléfono, entrega/retiro, dirección, **ubicación en Google Maps** (pegar enlace o usar la ubicación actual del celular), método de pago (`Mercado Pago` o `Pago al recibir / en el local`), comentarios generales del pedido y notas por producto.
- **Pago con Mercado Pago Checkout Pro**:
  - Si no hay credenciales configuradas, se activa un **simulador local** para probar el flujo completo sin cobrar.
  - Con un Access Token, crea una order con la **Orders API** de Mercado Pago, redirige al Checkout Pro y confirma el pago al volver y por webhook del evento **Order**.
  - Los pedidos con pago al recibir se cobran al entregar (`amount_to_collect_clp`).
- **Confirmación y seguimiento** del pedido en tiempo real (`Pendiente → En preparación → Listo/En camino → Entregado`) y resumen para compartir por WhatsApp.
- **Panel de cocina** (`/cocina/`, solo staff): pedidos activos e historial, avance de estados, cancelación, totales del día y enlace para compartir el menú.
- **Panel de reparto en vivo** (`/cocina/reparto/`, solo staff): pensado para el celular del repartidor. Muestra dirección con enlace a Maps (o el pin fijado por el cliente), teléfono y WhatsApp del cliente, monto a cobrar, ingredientes de cada producto y comentarios. Las alertas usan notificaciones del navegador, vibración y sonido; los pedidos "Listos" se destacan y se actualizan automáticamente.
- **Aviso automático por WhatsApp** a un número fijo (opcional): al crearse un pedido se envía el resumen a `ORDER_ALERT_WHATSAPP` usando WhatsApp Cloud API si están configuradas las credenciales.
- **Ver mi pedido y comprobante**: el sitio recuerda el último pedido del cliente y muestra un acceso directo en la cabecera; desde el seguimiento se puede descargar el comprobante en PDF. El pie de página incluye un enlace discreto **Acceso interno** para el personal.
- **Admin de Django** para administrar categorías, productos, pedidos y estados.

## Requisitos

- Python 3.11 o superior
- Django 5.2

## Puesta en marcha

```powershell
# 1. Crear y activar un entorno virtual (si no existe)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Instalar dependencias
pip install -r requirements.txt

# 3. Aplicar migraciones
python manage.py migrate

# 4. Sincronizar la carta de Monsterfood
python manage.py seed_menu

# 5. Crear un usuario para cocina/reparto (si aún no existe)
python manage.py createsuperuser

# 6. Iniciar el servidor
python manage.py runserver
```

- Menú público: <http://127.0.0.1:8000/>
- Panel de cocina: <http://127.0.0.1:8000/cocina/>
- Panel de reparto: <http://127.0.0.1:8000/cocina/reparto/>
- Admin: <http://127.0.0.1:8000/admin/>

> La base de datos SQLite incluida ya tiene un usuario de prueba: **usuario `chef`, contraseña `CocinaChef2026`**. Cámbiala antes de publicar el sitio.

## Configuración

Los datos se pueden cambiar con variables de entorno o en `config/settings.py`. Además, el proyecto carga automáticamente el archivo `.env` de esta carpeta si existe (copia `.env.example` y completa los valores; el `.env` está en `.gitignore`). Las variables definidas en el sistema tienen prioridad sobre el `.env`:

| Variable | Descripción | Valor por defecto |
| --- | --- | --- |
| `BUSINESS_NAME` | Nombre del local | `Monsterfood` |
| `BUSINESS_TAGLINE` | Frase bajo el logo | `Comida real, sabor de verdad` |
| `BUSINESS_WHATSAPP` | WhatsApp del negocio, solo dígitos con código de país (Chile: `569...`) | `56912345678` |
| `ORDER_ALERT_WHATSAPP` | Número fijo que recibe el aviso automático de cada pedido nuevo por WhatsApp (solo dígitos) | `BUSINESS_WHATSAPP` |
| `WHATSAPP_CLOUD_TOKEN` | Token de acceso de WhatsApp Cloud API (Meta) para envíos automáticos | vacío (no envía automáticamente) |
| `WHATSAPP_PHONE_NUMBER_ID` | ID del número de emisor en WhatsApp Cloud API | vacío |
| `WHATSAPP_API_VERSION` | Versión de Graph API usada por WhatsApp Cloud API | `v21.0` |
| `BUSINESS_HOURS` | Horario que se muestra en el sitio | `Lunes a domingo · 12:00 a 23:30` |
| `DELIVERY_FEE` | Costo del delivery en pesos | `2000` |
| `PUBLIC_BASE_URL` | Dirección pública del sitio para armar los enlaces que se comparten (ej. `https://monsterfood.cl`) | vacío (usa el host actual) |
| `MERCADO_PAGO_ACCESS_TOKEN` | Access Token de tu aplicación de Mercado Pago (Checkout Pro) | vacío (modo demo) |
| `MERCADO_PAGO_PUBLIC_KEY` | Public Key de Mercado Pago (opcional, informativa) | vacío |
| `MERCADO_PAGO_ENV` | Referencial: `sandbox` o `production`. La Orders API decide el modo según el Access Token configurado | `sandbox` |
| `MERCADO_PAGO_WEBHOOK_SECRET` | Clave secreta del webhook de Mercado Pago (recomendada en producción) | vacío (no valida firma) |
| `DJANGO_SECRET_KEY` | Clave secreta de Django | clave de desarrollo |
| `DJANGO_DEBUG` | Modo depuración (`True`/`False`) | `True` |
| `DJANGO_ALLOWED_HOSTS` | Hosts permitidos, separados por coma | `*` en desarrollo |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Orígenes confiables para CSRF | túneles de desarrollo |

> **Importante:** reemplaza `BUSINESS_WHATSAPP` por el número real. Si se deja vacío, el botón de WhatsApp se oculta.

### Mercado Pago: cómo obtener las credenciales (Checkout Pro · Orders API)

1. Inicia sesión en [Mercado Pago Developers](https://www.mercadopago.cl/developers/) y entra a **Tus aplicaciones**.
2. Crea una aplicación (o abre una existente) y activa **Checkout Pro**. En las etapas de integración elige la opción de **Orders API**.
3. En **Credenciales** copia el **Access Token** (y la Public Key). Para probar sin cobrar usa las credenciales de **prueba**; para cobrar de verdad activa las credenciales de **producción**.
4. Copia `.env.example` como `.env` y configura:

   ```dotenv
   MERCADO_PAGO_ACCESS_TOKEN=APP_USR-...
   MERCADO_PAGO_PUBLIC_KEY=APP_USR-...
   MERCADO_PAGO_ENV=production
   MERCADO_PAGO_WEBHOOK_SECRET=tu_clave_secreta_de_webhook
   PUBLIC_BASE_URL=https://monsterfood.cl
   ```

5. En Mercado Pago > **Webhooks** (Notificaciones) agrega la URL pública `https://monsterfood.cl/pago/mercadopago/webhook/` y selecciona el evento **Order (Mercado Pago)** (topic `order`). Copia la **firma secreta** a `MERCADO_PAGO_WEBHOOK_SECRET`.
6. El sitio debe ser accesible públicamente por **HTTPS** para que Mercado Pago pueda volver al pedido y enviar el webhook. Con `PUBLIC_BASE_URL` configurado, las URLs de retorno y webhook usan ese dominio.
7. Sin `MERCADO_PAGO_ACCESS_TOKEN`, el sitio usa un simulador local (modo demo) que no realiza cargos reales.

#### Probar una compra de verdad en Chile (credenciales de prueba)

Para que Mercado Pago acepte el pago de prueba, **todo debe ser de prueba**: la order, la cuenta compradora (si usas una) y la tarjeta.

1. Usa el **Access Token de prueba** de tu aplicación (`APP_USR-...` que aparece en *Credenciales de prueba*).
2. **No es obligatorio** crear una cuenta de prueba de comprador: la Orders API permite pagar como invitado sin iniciar sesión. Si prefieres usar una, créala en Mercado Pago Developers → *Cuentas de prueba* (no uses la cuenta vendedora de prueba ni tu cuenta real).
3. Abre una ventana de **incógnito** nueva y **no inicies sesión con tu cuenta real** de Mercado Pago. Lo más simple es ir directo a la tienda, y en el checkout elegir **“Sin cuenta de Mercado Pago” → “Tarjeta”** y pagar con la tarjeta de prueba. Si decides usar la cuenta de comprador de prueba, inicia sesión con ella (si pide código, usa el de 6 dígitos de *Cuentas de prueba*).
4. En el checkout usa una **tarjeta de prueba de Chile**:

   | Tarjeta | Número | CVV | Vencimiento |
   | --- | --- | --- | --- |
   | Mastercard crédito | `5416 7526 0258 2580` | `123` | `11/30` |
   | Visa crédito | `4998 4704 7065 8262` | `123` | `11/30` |
   | American Express | `3757 781744 61804` | `1234` | `11/30` |
   | Mastercard débito | `5597 7917 5464 0466` | `123` | `11/30` |

5. Para un pago **aprobado**, el titular debe ser `APRO` y el documento `123456789` (sin puntos ni RUT). Para un pago **rechazado**, usa titular `OTHE` y documento `123456789`; para uno **pendiente**, usa `CONT`.

Si mezclas una order de prueba con una cuenta real (o tarjeta real), Mercado Pago muestra el error *“Una de las partes con la que intentas hacer el pago es de prueba”*. Ese error no es de la aplicación: revisa que los tres elementos sean de prueba.

Si al llegar desde la tienda aparece directo la página **fatal** de Mercado Pago, lo más probable es que esa ventana tenga una sesión abierta de una cuenta real (o de la cuenta vendedora). Cierra todas las pestañas de Mercado Pago, abre un incógnito nuevo, entra directo a la tienda sin iniciar sesión y paga como invitado con la tarjeta de prueba.

Cuando el pago de prueba quede **aprobado**, el panel de cocina (`/cocina/`) muestra el estado del pago y el ID de pago de la transacción (`payment_reference`). El **Order ID** que pide **Probar la integración** en Mercado Pago Developers es el ID de la order, con formato `ORDTST...`: queda guardado en el pedido como `payment_order_id` y se ve en el admin de Django (campo “ID de order de Mercado Pago”). No uses el `payment_reference` ni un ID de preferencia para ese campo.

Para cobrar de verdad, cambia a las credenciales de **producción** (`APP_USR-...`), configura `MERCADO_PAGO_ENV=production` y `MERCADO_PAGO_WEBHOOK_SECRET`, y no uses tarjetas de prueba.

### Alertas en el celular del repartidor

El repartidor debe abrir `/cocina/reparto/` en su celular, iniciar sesión con su usuario staff y pulsar **Activar alertas**. El navegador pedirá permiso para notificaciones; además del aviso en pantalla, el panel vibra y suena cuando entra un pedido nuevo o cuando un pedido pasa a **Listo**. Para que suene en segundo plano, deja la pestaña abierta o agrega el sitio a la pantalla de inicio.

### Probar las alertas automáticas de WhatsApp

1. Copia `.env.example` como `.env` y completa `ORDER_ALERT_WHATSAPP`, `WHATSAPP_CLOUD_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID` y `WHATSAPP_API_VERSION`.
2. Si usas el número de prueba de Meta, agrega y verifica el número destinatario en **Para / Administrar números de teléfono**.
3. Desde el celular destinatario envía un “hola” al número emisor para abrir la conversación.
4. Reinicia el servidor, crea un pedido de prueba con delivery y confirma que llegue el resumen.

El token temporal de Meta vence en 24 horas. Para producción se recomienda un token permanente de usuario del sistema.

### Aviso automático por WhatsApp a un número fijo

Además de la alerta del panel de reparto, se puede enviar automáticamente el resumen del pedido por WhatsApp a un número fijo:

1. Crea una app en Meta for Developers y habilita **WhatsApp Cloud API**.
2. Obtén un token de acceso y el **Phone Number ID** del número emisor.
3. Define `WHATSAPP_CLOUD_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID` y `ORDER_ALERT_WHATSAPP` (solo dígitos, con código de país; por ejemplo `56987654321`). Si no defines `ORDER_ALERT_WHATSAPP`, se usa `BUSINESS_WHATSAPP`.
4. Reinicia el servidor. Cada pedido nuevo intentará enviar el mensaje automáticamente; si la API falla, el pedido igual queda registrado y no se muestra error al cliente.

Sin credenciales de WhatsApp Cloud API configuradas, la aplicación no envía mensajes automáticos, pero mantiene los botones y enlaces `wa.me` para enviar manualmente.

Para uso compartido fuera de tu red, publica la aplicación con HTTPS (Railway, Render, Fly.io, PythonAnywhere, VPS) o expón temporalmente tu equipo con un túnel (ngrok, Cloudflare Tunnel). En producción ejecuta `python manage.py collectstatic`.

### Probar en Render

El proyecto incluye `render.yaml` y `build.sh` listos para Render:

1. Sube **el contenido de la carpeta `whatsapp_orders/`** a un repositorio de GitHub (no subas `.env`, `.venv`, `db.sqlite3`, `staticfiles/` ni carpetas temporales; están en `.gitignore`).
2. En Render entra a **New → Blueprint**, conecta el repositorio y aplica el `render.yaml`. Render creará el servicio `monsterfood`, instalará dependencias, recolectará estáticos, aplicará migraciones, sincronizará la carta y creará el usuario staff si definiste `STAFF_USERNAME` y `STAFF_PASSWORD`.
3. En **Environment** completa las variables que quedaron vacías: `MERCADO_PAGO_ACCESS_TOKEN`, `MERCADO_PAGO_PUBLIC_KEY`, `MERCADO_PAGO_WEBHOOK_SECRET`, `WHATSAPP_CLOUD_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `ORDER_ALERT_WHATSAPP`, `BUSINESS_WHATSAPP` y las credenciales `STAFF_*`. `DJANGO_SECRET_KEY` se genera solo.
4. Cuando el servicio esté disponible, copia su URL (`https://…onrender.com`). En Mercado Pago → **Webhooks** agrega `https://TU-URL.onrender.com/pago/mercadopago/webhook/` para el evento **Order (Mercado Pago)** (topic `order`) y copia la firma secreta a `MERCADO_PAGO_WEBHOOK_SECRET`.
5. Para pruebas usa las credenciales de prueba de Mercado Pago; para cobrar de verdad cambia a las credenciales de producción de tu cuenta. La aplicación usa la **Orders API** y redirige con el `checkout_url` que entrega Mercado Pago (ya no se usa `sandbox_init_point`).

> **Nota sobre Render gratis:** el servicio duerme por inactividad (la primera carga puede tardar unos segundos) y el disco de SQLite es efímero: los pedidos creados se pierden al reiniciar o redesplegar. Para producción real usa una base de datos persistente o un disco de Render.

### Enlace para compartir por WhatsApp

En el panel de cocina abre **Compartir menú** (`/cocina/enlace/`) para copiar el enlace público o el mensaje listo para pegar en un chat.

> **Importante:** `http://127.0.0.1:8000/` solo funciona en el computador donde corre el servidor y no se abre como enlace en el celular de tus clientes. Para compartirlo por WhatsApp usa una dirección pública con HTTPS (tu dominio publicado o un túnel como Cloudflare Tunnel/ngrok) y define `PUBLIC_BASE_URL` con esa dirección. WhatsApp no permite cambiar el texto de un enlace por HTML: para que se vea clicable debe ser una URL pública `http://` o `https://` en el mensaje.

## Carta y administración

La carta inicial está en `pedidos/menu_data.py` y se sincroniza con:

```powershell
python manage.py seed_menu
```

El comando crea o actualiza las categorías y productos sin borrar pedidos, y desactiva los productos que ya no están en la carta. Para agregar, editar precios, ocultar productos o marcar destacados usa el admin de Django en `/admin/`.

## Estructura

```
whatsapp_orders/
├── config/              # settings, urls, wsgi
├── pedidos/
│   ├── models.py        # Category, Product, Order, OrderItem
│   ├── cart.py          # lógica del carrito en sesión
│   ├── forms.py         # validación del checkout
│   ├── views.py         # menú, carrito, pedidos, Mercado Pago, cocina y reparto
│   ├── payments.py      # integración Mercado Pago Checkout Pro / simulador demo
│   ├── receipts.py      # comprobante PDF del pedido
│   ├── utils.py         # mensajes y enlaces de WhatsApp
│   ├── urls.py
│   ├── menu_data.py     # carta de Monsterfood
│   ├── tests.py         # pruebas
│   └── management/commands/seed_menu.py
├── templates/pedidos/   # plantillas
├── static/pedidos/      # CSS, JS e imágenes
├── db.sqlite3
├── requirements.txt
└── manage.py
```

## Pruebas

```powershell
python manage.py test
```

Las pruebas cubren el menú, el carrito, el costo de delivery, el checkout, Mercado Pago (simulado, retorno y webhook con pago mockeado), el seguimiento, el comprobante PDF, los paneles de cocina y reparto, y los permisos de acceso.

## Flujo de estados

1. **Pendiente**: el cliente envió el pedido.
2. **En preparación**: cocina acepta el pedido.
3. **Listo**: para retiro en local o en camino.
4. **Entregado**: pedido finalizado.
5. **Cancelado**: disponible mientras el pedido no esté listo ni entregado.

Las transiciones se hacen con los botones del panel de cocina o desde el admin.
