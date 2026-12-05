# Memoria Técnica - CB Cártama (RedesSociales) - v1.1.0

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

1. **Compatibilidad Estricta con Instagram Graph API (`v1.1.0`):**
   * Se detectó que fotos verticales `3:4` (`896x1200`, ratio `0.747`) o panorámicas (`1200x583`, ratio `2.058`) incumplían el rango `[0.80, 1.91]` exigido por Instagram, haciendo fallar el módulo de Instagram en Make y provocando el apagado automático del escenario.
   * `optimizar_imagen()` aplica `_encuadrar_para_redes()` manteniendo la imagen intacta sobre un lienzo difuminado corporativo dentro del rango `[0.81, 1.88]`.
2. **Normalización de extensión en `/api/upload`:**
   * Todas las imágenes optimizadas a JPEG se guardan con extensión `.jpg` para que nunca activen el fallback `.webp` en `/api/publicar_red`.

---

## Tareas Pendientes / Verificaciones Externas en Make.com

* Confirmar en el panel de **Make.com** que el escenario está activado (**ON**), revisar la pestaña **History** ante posibles errores pasados o cuota mensual, y retirar cualquier filtro residual en la conexión entre `HTTP 12 (Download a file)` y `Facebook Pages 20 (Upload a Photo)`.
