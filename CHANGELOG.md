# Changelog

Todas las novedades y modificaciones de `RedesSociales` quedan registradas en este archivo.

## [1.5.0] - 2026-12-08

### Añadido y Mejorado
- **Estudio de Vídeo Animado TikTok (`templates/index.html`):**
  - Añadido selector **Texto en el vídeo** (`#tiktokModoTexto`): modo `auto` (muestra el texto entero en pantalla si cabe en <=4 líneas o lo divide en partes animadas `PARTE 1/N` con fundido suave si es largo), `entero` o `partes`.
  - Mejorada la animación `dibujarFotoAnimadaVertical()` en `720x1280` (`9:16`): si la foto es horizontal o cuadrada, muestra fondo ambiental difuminado + fotografía **entera** sin recortar con efecto Ken Burns; si hay varias fotos, realiza transiciones encadenadas.
  - Corregido el ritmo de grabación usando tiempo real (`performance.now()`) independiente de los Hz del monitor y asegurada la carga previa sin bloqueos CORS (`_cargarImagenesSegurasParaVideo()`).
  - La vista previa real del vídeo generado (`#preview-tiktok-video` con controles `play/pause/seek`) reemplaza la superposición del mockup al generarse, mostrando estado en vivo (`#tiktokVideoStatusBadge`) antes de confirmar la publicación.
- **Conversión Garantizada a MP4 H.264 y Validación TikTok (`start.py`, `requirements.txt`):**
  - Añadido `_convertir_video_a_mp4_h264()` con `imageio-ffmpeg` / `ffmpeg` para convertir grabaciones `.webm` del navegador a `.mp4` real (`libx264` + `faststart`) compatible con TikTok y Buffer.
  - `/api/publicar_red` exige vídeo generado para `red == 'tiktok'`, restaura el `.mp4` desde Supabase si hace falta y soporta opcionalmente `WEBHOOK_TIKTOK` o el webhook general de Make.
  - Añadidas pruebas unitarias para TikTok y conversión MP4 en `tests/test_app.py`.

## [1.4.1] - 2026-12-08

### Corregido
- **Saneado de Token y Diagnóstico Whapi 401 (`start.py`):**
  - Añadido `_limpiar_whapi_token()` para evitar errores `401` si `WHAPI_TOKEN` se guarda en Render con espacios, comillas o el prefijo `Bearer ` repetido.
  - Añadido `_diagnostico_salud_whapi()` sobre `GET https://gate.whapi.cloud/health?wakeup=true`: ante un `401` en `/newsletters`, despierta automáticamente instancias Sandbox dormidas (reintentando si pasa a `AUTH`) o indica con precisión si el canal está en estado `QR`, `INIT` o con token inválido.
  - Añadidas 2 pruebas unitarias en `tests/test_app.py` para saneado de token, diagnóstico `QR` y reactivación por `/health?wakeup=true`.

## [1.4.0] - 2026-12-07

### Añadido y Mejorado
- **Integración Directa en Render con Whapi.Cloud (Opción 1 - Gratuita para 1 Canal):**
  - Añadida autodetección de Canal administrado (`_obtener_canales_whapi`, `_resolver_whapi_channel_id` y endpoint `/api/whatsapp_canales` en `start.py`) para que baste configurar `WHAPI_TOKEN` en Render (sin necesidad de buscar manualmente el ID `120363...@newsletter`).
  - Corregido el envío de solo texto en `_publicar_canal_whatsapp()`: cuando no se sube foto personalizada (`logo.webp` por defecto), publica mediante `https://gate.whapi.cloud/messages/text` sin enviar la imagen genérica de respaldo.
  - Añadido indicador de estado en vivo y botón **Comprobar Whapi** (`consultarCanalesWhapi()`) en la pestaña WhatsApp de `templates/index.html`, autorrellenando el enlace de invitación del canal detectado si estaba vacío.
  - Añadidas pruebas unitarias para autodetección de canal solo con `WHAPI_TOKEN`, envío solo texto y `/api/whatsapp_canales` en `tests/test_app.py`.

## [1.3.0] - 2026-12-07

### Corregido y Añadido
- **Soporte Real para Canal de WhatsApp (`start.py` y `templates/index.html`):**
  - Reemplazado el antiguo enlace `api.whatsapp.com/send?text=` (que WhatsApp restringe exclusivamente a chats individuales y grupos, ocultando los Canales).
  - Añadido campo configurable en la pestaña WhatsApp (`#whatsappChannelUrl`, persistente en `localStorage`) para guardar el enlace directo de tu Canal (`https://whatsapp.com/channel/...`).
  - Al difundir en el Canal: si existe pasarela externa configurada (`WHAPI_TOKEN` + `WHAPI_CHANNEL_ID` o `WEBHOOK_WHATSAPP_CANAL`), publica automáticamente vía `_publicar_canal_whatsapp()`; si no, copia el texto al portapapeles, descarga la foto y abre directamente tu Canal para pegar y enviar en 1 toque.
  - Integrado también en `publicarEnTodasALaVez()` mostrando enlace directo al Canal tras copiar el comunicado.
  - Añadidas 2 pruebas unitarias en `tests/test_app.py` para modo asistido de Canal y envío automático vía Whapi.

## [1.2.1] - 2026-12-07

### Añadido
- **Opción de Centrar Texto en Borrador y Publicaciones (`templates/index.html`):**
  - Añadido botón `Centrar` en la barra de redacción (`#textoBase`) que centra tanto el borrador como las 6 vistas previas simultáneamente.
  - Añadidos botones de alineación (`Izquierda` / `Centrar`) en la barra de Acciones Rápidas de las publicaciones para controlar la alineación independiente por canal (`X`, `Instagram`, `Facebook`, `WhatsApp`, `TikTok` y `Web Club`).
  - Añadida prueba unitaria en `tests/test_app.py` verificando la presencia de los controles y funciones de alineación.

## [1.2.0] - 2026-12-07

### Mejorado
- **Adaptación Específica de Imágenes por Red Social (`start.py`):**
  - La imagen original subida o generada conserva íntegra su relación de aspecto y alta resolución (`max_dim=1600`) sin márgenes forzados.
  - Al publicar en `/api/publicar_red`, `adaptar_imagen_para_red()` utiliza `PERFILES_RED` para adaptar la imagen únicamente cuando la red de destino lo exige (ej. Instagram `[0.80..1.91]`, X `[0.74..2.00]`, TikTok `[0.5625..1.00]`), enviando la imagen original completa y sin bordes ni reducciones a Facebook, Web y al resto de redes compatibles.
- **Previsualizaciones a Tamaño Completo (`templates/index.html`):**
  - Eliminados los contenedores restrictivos (`aspect-square` fijo en Instagram, `max-h-80` en X/Facebook, `max-h-64` en WhatsApp y `p-8 opacity-60` en TikTok) para mostrar las fotografías enteras a ancho completo y sin encoger.
- **Pruebas Unitarias (`tests/test_app.py`):**
  - Ampliada la suite a 7 pruebas cubriendo perfiles independientes para Facebook, Instagram, X, TikTok y maquetas HTML.

## [1.1.0] - 2026-12-04

### Corregido y Mejorado
- **Normalización de Proporción de Imágenes para Instagram / Make (`start.py`):**
  - Añadida función `_encuadrar_para_redes()` dentro de `optimizar_imagen()` para encuadrar automáticamente (sin recortar) cualquier imagen cuya relación de aspecto salga del rango permitido por la API de Instagram (`4:5` a `1.91:1`, ej. retratos `3:4` de `896x1200` o panorámicas `1200x583`) sobre un fondo difuminado verde oscuro corporativo.
  - Evita rechazos de publicación en Instagram que provocaban que Make.com desactivara el escenario tras errores consecutivos.
- **Extensión JPEG Unificada en `/api/upload` (`start.py`):**
  - Las subidas en `.png` o `.webp` convertidas a JPEG por Pillow ahora se guardan con extensión `.jpg`, evitando el reemplazo accidental por la imagen de respaldo en `publicar_red()`.
- **Mejor Diagnóstico de Errores de Webhook Make (`start.py` y `templates/index.html`):**
  - Incrementado el timeout de envío al webhook de Make de 12s a 25s y propagado el mensaje real de Make en caso de error HTTP, registrándolo en auditoría y mostrándolo en un toast al usuario antes del fallback manual.
- **Suite de Pruebas (`tests/test_app.py`):**
  - Añadidas pruebas unitarias para normalización de aspect ratio, conversión de extensiones en subida y propagación de errores de webhook.
