# Memoria Técnica - CB Cártama (RedesSociales) - v1.5.0

## Propósito del Proyecto

Plataforma interna de gestión de comunicación y publicación multicanal del **Club Baloncesto Cártama** alojada en `https://redes.cbcartama.com` (Render Free Tier) y conectada al repositorio `https://github.com/IsDaMa/RedesSociales.git`.

---

## Arquitectura y Flujo de Publicación

* **Backend (`start.py`):** Flask + Gunicorn con autenticación de sesión (`ADMIN_USERNAME` / `ADMIN_PASSWORD`), supervisión de contenidos con Google Gemini (`gemini-3.1-flash-lite`), persistencia binaria de imágenes en Supabase (`noticias` con prefijo `__MEDIA__`) y registro de auditoría en SQLite local (`database/auditoria_local.db`).
* **Frontend (`templates/index.html`):** Panel responsive con previsualizaciones para X, Instagram, Facebook, WhatsApp, TikTok y Web Oficial, estudio de carteles Canvas 2D y mosaico inteligente multi-foto.
* **Automatización Externa (Make.com):**
  * Endpoint webhook: `https://hook.eu1.make.com/ydnmvr0xr8snfeeal1ok43z3c0iqvjkj`.
  * Router con ramas: Instagram (`Instagram for Business > Create a photo post`), X/Twitter (`Buffer > Create a status update`) y Facebook (`HTTP > Download a file` -> `Facebook Pages > Upload a Photo`).

---

## Decisiones Técnicas Recientes

1. **Adaptación Inteligente por Red Social (`v1.2.0`):**
   * En lugar de forzar el encuadre de Instagram en la subida maestra (lo que reducía visualmente la foto en Facebook, X y Web), `optimizar_imagen()` guarda el máster en HD (`1600px`) manteniendo el ratio nativo.
   * `/api/publicar_red` llama a `adaptar_imagen_para_red()` consultando `PERFILES_RED` (`instagram`: `0.80..1.91`, `facebook`: `0.45..2.50`, `x`: `0.74..2.00`, `tiktok`: `0.5625..1.00`) para entregar a cada red la foto entera, sin recortes ni reducciones innecesarias.
   * Las maquetas de `templates/index.html` adaptan ahora la altura de forma natural al ancho completo del contenedor y ofrecen controles de alineación (`Izquierda` / `Centrar`) tanto en el borrador como de forma independiente en cada red (`v1.2.1`).
2. **Compatibilidad Estricta con Instagram Graph API (`v1.1.0`):**
   * Se detectó que fotos verticales `3:4` (`896x1200`, ratio `0.747`) o panorámicas (`1200x583`, ratio `2.058`) incumplían el rango `[0.80, 1.91]` exigido por Instagram, haciendo fallar el módulo de Instagram en Make y provocando el apagado automático del escenario.
   * `optimizar_imagen()` aplica `_encuadrar_para_redes()` manteniendo la imagen intacta sobre un lienzo difuminado corporativo dentro del rango `[0.81, 1.88]`.
3. **Canales de WhatsApp vía Whapi.Cloud Free Sandbox en Render (`v1.3.0` → `v1.4.0`):**
   * Meta Cloud API no ofrece publicación gratuita en Canales de WhatsApp y `api.whatsapp.com/send` solo muestra chats/grupos.
   * Whapi.Cloud Free Sandbox ($0/mes, 5 conversaciones/mes, 150 msg/día, 1.000 req/mes) permite publicar en 1 Canal (`@newsletter`, que consume solo 1 conversación mensual) vinculando el número administrador por QR.
   * `_publicar_canal_whatsapp()` en `start.py` sanea `WHAPI_TOKEN` (`_limpiar_whapi_token()`), consulta `/health?wakeup=true` (`_diagnostico_salud_whapi()`) ante errores `401` para despertar Sandbox o distinguir `QR`/`INIT`/token inválido, resuelve automáticamente `WHAPI_CHANNEL_ID` mediante `GET https://gate.whapi.cloud/newsletters`, distingue publicaciones con foto personalizada frente a solo texto y expone `GET /api/whatsapp_canales` para el botón **Comprobar Whapi** en `templates/index.html`. Si no hay token, mantiene el flujo asistido en 1 clic.
4. **Normalización de extensión en `/api/upload` y Vídeos TikTok MP4 H.264 (`v1.5.0`):**
   * Todas las imágenes optimizadas a JPEG se guardan con extensión `.jpg` para que nunca activen el fallback `.webp` en `/api/publicar_red`.
   * Para TikTok (`templates/index.html` + `start.py`), `generarVideoTikTokAutomatico()` monta un vídeo `720x1280` (`9:16`) con animación Ken Burns (manteniendo entera la foto sobre fondo difuminado si es horizontal/cuadrada) y texto paginado automáticamente (`dividirTextoEnBloquesVideo`: entero si es corto, o por bloques con fundido si supera 4 líneas), mostrándolo en `#preview-tiktok-video` con controles antes de confirmar.
   * `/api/upload` usa `_convertir_video_a_mp4_h264()` (`ffmpeg` / `imageio-ffmpeg`) para garantizar salida `.mp4` H.264 (`+faststart`) aunque el navegador grabe `.webm`, y `/api/publicar_red` exige `url_video` antes de enviar `red: "tiktok"` al webhook de Make.com.

---

## Tareas Pendientes / Verificaciones Externas

* **TikTok en Buffer + Make.com:** Conectar el canal de TikTok del club en la cuenta gratuita de **Buffer** (admite hasta 3 canales gratis) y añadir una 4.ª rama en `Router 8` de Make (`red == tiktok` → `Buffer > Create a status update` usando `1. texto` y `1. video`).
* **Whapi.Cloud (Opción 1 activa):** Mantener sesión abierta en el teléfono vinculado cada <14 días y pasar a Sandbox gratuito al terminar los 5 días de Trial (`13.12.2026`).
* **Make.com:** Confirmar que el escenario está **ON** y retirar cualquier filtro residual entre `HTTP 12` y `Facebook Pages 20`.
