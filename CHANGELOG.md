# Changelog

Todas las novedades y modificaciones de `RedesSociales` quedan registradas en este archivo.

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
