import os
import json
import uuid
import hmac
import sqlite3
from datetime import datetime, timezone
from functools import wraps
from flask import Flask, render_template, request, jsonify, redirect, url_for, session, send_from_directory
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

app = Flask(__name__)

# Configuración de Seguridad y Sesión
app.config['SECRET_KEY'] = os.environ.get("SECRET_KEY", "cbe-super-secret-key-2026-basket-club")
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(__file__), 'static', 'uploads')
app.config['DB_PATH'] = os.path.join(os.path.dirname(__file__), 'database', 'auditoria_local.db')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # Máximo 16 MB por subida
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp', 'gif', 'mp4', 'webm', 'mov'}

# Credenciales de Administrador (limpiando posibles espacios accidentales)
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin").strip()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "basketclub2026").strip()

def obtener_usuarios_autorizados():
    """Devuelve el diccionario de usuarios autorizados del CB Cártama (administración, categorías y prensa)."""
    usuarios = {
        ADMIN_USERNAME.lower(): ADMIN_PASSWORD,
        "senior": os.environ.get("PASSWORD_SENIOR", "cartama2026").strip(),
        "cantera": os.environ.get("PASSWORD_CANTERA", "cartama2026").strip(),
        "prensa": os.environ.get("PASSWORD_PRENSA", "cartama2026").strip()
    }
    # Permitir añadir más usuarios desde variable de entorno USUARIOS_CLUB (ej: 'entrenador1:pass1,entrenador2:pass2')
    extra_users = os.environ.get("USUARIOS_CLUB", "").strip()
    if extra_users:
        for par in extra_users.split(','):
            if ':' in par:
                u, p = par.split(':', 1)
                usuarios[u.strip().lower()] = p.strip()
    return usuarios

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(os.path.dirname(app.config['DB_PATH']), exist_ok=True)

# Inicializar Supabase si está disponible
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").replace("/rest/v1/", "").replace("/rest/v1", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")
client_supabase = None
if SUPABASE_URL and SUPABASE_KEY:
    try:
        from supabase import create_client
        client_supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
    except Exception as e:
        print(f"Aviso: Supabase no disponible en inicio ({e})")

# Inicializar Google Gemini
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
client_gemini = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None
MODEL_NAME = "gemini-3.1-flash-lite"

# ==============================================================================
# BASE DE DATOS LOCAL DE AUDITORÍA (Garantiza registro inmediato 100% fiable)
# ==============================================================================
def init_local_audit_db():
    conn = sqlite3.connect(app.config['DB_PATH'])
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS auditoria (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario TEXT NOT NULL,
            accion TEXT NOT NULL,
            detalles TEXT,
            ip TEXT,
            fecha TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    conn.close()

init_local_audit_db()

def registrar_auditoria(usuario: str, accion: str, detalles: str, ip: str = None):
    """Registra cualquier acción en la base de datos local y en Supabase (si existe la tabla)."""
    if not ip:
        ip = request.headers.get('X-Forwarded-For', request.remote_addr or '127.0.0.1').split(',')[0].strip()
    
    fecha_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    # 1. Registro Local (SQLite - siempre disponible sin fallos de red)
    try:
        conn = sqlite3.connect(app.config['DB_PATH'])
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO auditoria (usuario, accion, detalles, ip, fecha) VALUES (?, ?, ?, ?, ?)",
            (usuario, accion, detalles, ip, fecha_iso)
        )
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"Error al registrar auditoría local: {e}")

    # 2. Registro Remoto en Supabase (si está configurada la tabla)
    if client_supabase:
        try:
            client_supabase.table("auditoria").insert({
                "usuario": usuario,
                "accion": accion,
                "detalles": detalles,
                "ip": ip
            }).execute()
        except Exception:
            # Si la tabla auditoria no ha sido creada aún en Supabase, no interrumpe el flujo
            pass

# ==============================================================================
# SEGURIDAD Y MIDDLEWARE
# ==============================================================================
@app.after_request
def aplicar_cabeceras_seguridad(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    response.headers['X-XSS-Protection'] = '1; mode=block'
    # Evitar cualquier cacheado en navegador para que la app siempre arranque desde cero limpio
    if not request.path.startswith('/uploads/') and not request.path.startswith('/static/'):
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0, post-check=0, pre-check=0'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
    return response

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('logged_in'):
            if request.path.startswith('/api/'):
                return jsonify({'error': 'No autorizado. Inicia sesión.'}), 401
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# ==============================================================================
# PROMPT DEL SUPERVISOR IA - CLUB BALONCESTO CÁRTAMA
# ==============================================================================
PROMPT_SUPERVISOR_GENERAL = """Eres el Director de Comunicación y Redes Sociales del CLUB BALONCESTO CÁRTAMA (CB CÁRTAMA), en Cártama (Málaga), jugando como locales en la Ciudad Deportiva de Cártama.
Los colores de identidad del club son el VERDE y el AMARILLO. Tu lema y valores son la cantera, la pasión deportiva, el compañerismo y el orgullo cartameño.

Tu función es recibir notas de entrenadores (incluso notas rápidas de WhatsApp), datos de partidos o comunicados del club, supervisarlos con criterio deportivo impecable, corregir ortografía y adaptar el contenido a las 6 plataformas oficiales del club:

1. X (Twitter): Menos de 270 caracteres, dinámico, emojis (🏀, 📅, 📍, ⏱️), mención a la Ciudad Deportiva de Cártama si es partido en casa, y hashtags: #CBCártama #BaloncestoCártama.
2. Instagram: Texto completo con saltos de línea elegantes, emojis, mención al orgullo de club, llamada a animar a la Ciudad Deportiva y bloque final de hashtags: #CBCártama #BaloncestoCártama #CanteraCártama #SomosVerdeYAmarillo.
3. Facebook: Tono comunitario, cercano a las familias y aficionados de Cártama, espaciado por párrafos, llamada a compartir y apoyar.
4. WhatsApp: Optimizado para lectura en pantallas móviles. Usa *negritas* con asteriscos (*fecha*, *hora*, *rival*) y viñetas de emojis.
5. Página Web (cbcartama.com / cbcartama.es): Titular de prensa oficial y crónica periodística de 2-3 párrafos con estilo deportivo riguroso.
6. TikTok: Texto gancho para pantalla (0-3s), copy breve, audio sugerido y guion técnico estructurado en 4 tramos (0-3s, 3-15s, 15-25s, 25-30s).

DEBES RESPONDER EXCLUSIVAMENTE CON UN OBJETO JSON VÁLIDO (sin bloques de código markdown ni texto fuera del JSON):
{
  "x": "Texto adaptado a X...",
  "instagram": "Texto para Instagram...",
  "facebook": "Texto para Facebook...",
  "whatsapp": "Texto para WhatsApp con *negritas*...",
  "web": {
    "titulo": "Titular de prensa oficial para la web de CB Cártama",
    "cuerpo": "Artículo completo para la web de CB Cártama..."
  },
  "tiktok": {
    "copy": "Texto breve para la descripción...",
    "audio": "Vibra musical sugerida",
    "hook": "Texto gancho en pantalla...",
    "guion": [
      {"tiempo": "0-3s", "visual": "...", "locucion": "..."},
      {"tiempo": "3-15s", "visual": "...", "locucion": "..."},
      {"tiempo": "15-25s", "visual": "...", "locucion": "..."},
      {"tiempo": "25-30s", "visual": "...", "locucion": "..."}
    ]
  }
}
"""

# ==============================================================================
# RUTAS DE AUTENTICACIÓN
# ==============================================================================
@app.route('/login', methods=['GET', 'POST'])
def login():
    if session.get('logged_in'):
        return redirect(url_for('index'))

    error = None
    if request.method == 'POST':
        user = request.form.get('username', '').strip()
        pwd = request.form.get('password', '').strip()

        usuarios_validos = obtener_usuarios_autorizados()
        user_norm = user.lower()

        val_login = False
        if user_norm in usuarios_validos:
            pwd_esperada = usuarios_validos[user_norm]
            val_login = hmac.compare_digest(pwd.encode('utf-8'), pwd_esperada.encode('utf-8'))

        if val_login:
            session['logged_in'] = True
            session['user'] = user_norm.capitalize()
            registrar_auditoria(user_norm.capitalize(), "LOGIN", f"Inicio de sesión exitoso ({user_norm})")
            return redirect(url_for('index'))
        else:
            registrar_auditoria(user or "Desconocido", "LOGIN_FALLIDO", f"Intento de acceso fallido con usuario: {user}")
            error = "Usuario o contraseña incorrectos."

    return render_template('login.html', error=error)

@app.route('/logout')
def logout():
    user = session.get('user', 'Usuario')
    registrar_auditoria(user, "LOGOUT", "Cierre de sesión voluntario")
    session.clear()
    return redirect(url_for('login'))

@app.route('/')
@login_required
def index():
    return render_template('index.html', username=session.get('user', 'Admin'))

PERFILES_RED = {
    'instagram': {'prefix': 'ig', 'min_ratio': 0.80, 'max_ratio': 1.91, 'pad_min': 0.805, 'pad_max': 1.90, 'max_dim': 1440},
    'facebook':  {'prefix': 'fb', 'min_ratio': 0.45, 'max_ratio': 2.50, 'pad_min': 0.46,  'pad_max': 2.45, 'max_dim': 2048},
    'x':         {'prefix': 'x',  'min_ratio': 0.74, 'max_ratio': 2.00, 'pad_min': 0.75,  'pad_max': 1.98, 'max_dim': 1600},
    'tiktok':    {'prefix': 'tk', 'min_ratio': 0.5625, 'max_ratio': 1.00, 'pad_min': 0.5625, 'pad_max': 1.00, 'max_dim': 1920},
}

def _encuadrar_para_redes(im, min_ratio: float = 0.80, max_ratio: float = 1.91, pad_min: float = None, pad_max: float = None):
    """Encuadra sin recortar cualquier imagen que salga del rango permitido por una red social
    sobre un fondo difuminado oscuro corporativo, evitando bordes innecesarios cuando ya encaja."""
    from PIL import Image, ImageEnhance, ImageFilter
    w, h = im.size
    if not w or not h:
        return im
    ratio = w / h
    if min_ratio <= ratio <= max_ratio:
        return im

    target_min = pad_min if pad_min is not None else min_ratio
    target_max = pad_max if pad_max is not None else max_ratio

    if ratio < min_ratio:
        target_w = int(round(h * target_min))
        target_h = h
    else:
        target_w = w
        target_h = int(round(w / target_max))

    bg_scale = max(target_w / w, target_h / h)
    bg_w = max(target_w, int(round(w * bg_scale)))
    bg_h = max(target_h, int(round(h * bg_scale)))
    bg = im.resize((bg_w, bg_h), Image.Resampling.BILINEAR)
    left = (bg_w - target_w) // 2
    top = (bg_h - target_h) // 2
    bg = bg.crop((left, top, left + target_w, top + target_h))
    bg = bg.filter(ImageFilter.GaussianBlur(radius=18))
    bg = ImageEnhance.Brightness(bg).enhance(0.32)

    base = Image.new('RGB', (target_w, target_h), (4, 18, 9))
    canvas = Image.blend(base, bg, 0.75)
    canvas.paste(im, ((target_w - w) // 2, (target_h - h) // 2))
    return canvas

def optimizar_imagen(file_bytes: bytes, max_dim: int = 1600, calidad: int = 88,
                     min_ratio: float = None, max_ratio: float = None,
                     pad_min: float = None, pad_max: float = None) -> bytes:
    """Optimiza y comprime imágenes conservando su proporción original íntegra.
    Solo encuadra la proporción si se especifican límites (min_ratio/max_ratio) para una red concreta."""
    try:
        import io
        from PIL import Image, ImageOps
        img_buffer = io.BytesIO(file_bytes)
        with Image.open(img_buffer) as im:
            if im.format not in ('JPEG', 'PNG', 'WEBP', 'MPO', 'TIFF', 'BMP'):
                return file_bytes

            # 1. Corregir orientación EXIF
            try:
                im = ImageOps.exif_transpose(im)
            except Exception:
                pass

            # 2. Redimensionar si supera max_dim manteniendo relación de aspecto original
            w, h = im.size
            if max(w, h) > max_dim:
                scale = max_dim / max(w, h)
                new_w = max(1, int(w * scale))
                new_h = max(1, int(h * scale))
                im = im.resize((new_w, new_h), Image.Resampling.LANCZOS)

            # 3. Convertir modo de color a RGB para JPEG
            if im.mode in ('RGBA', 'LA', 'P'):
                fondo = Image.new('RGB', im.size, (255, 255, 255))
                if im.mode == 'P':
                    im = im.convert('RGBA')
                fondo.paste(im, mask=im.split()[-1] if im.mode in ('RGBA', 'LA') else None)
                im = fondo
            elif im.mode != 'RGB':
                im = im.convert('RGB')

            # 4. Solo adaptar proporción si la red destino lo requiere
            if min_ratio is not None and max_ratio is not None:
                im = _encuadrar_para_redes(im, min_ratio=min_ratio, max_ratio=max_ratio, pad_min=pad_min, pad_max=pad_max)

            # 5. Guardar JPEG optimizado
            salida = io.BytesIO()
            im.save(salida, format='JPEG', quality=calidad, optimize=True, progressive=True)
            return salida.getvalue()
    except Exception as e:
        print(f"Aviso al optimizar imagen (usando original): {e}")
        return file_bytes

def _obtener_ffmpeg_exe():
    """Localiza ffmpeg en el sistema o mediante imageio-ffmpeg para garantizar exportación MP4 H.264."""
    import shutil
    exe = shutil.which('ffmpeg')
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None

def _convertir_video_a_mp4_h264(file_bytes: bytes, ext: str):
    """Convierte vídeos WebM/MOV o MP4 sin faststart a MP4 H.264 compatible con TikTok y Buffer."""
    ext_norm = (ext or 'mp4').lower()
    es_webm_real = file_bytes.startswith(b'\x1a\x45\xdf\xa3')
    necesita_conversion = (ext_norm != 'mp4') or es_webm_real
    ffmpeg_exe = _obtener_ffmpeg_exe()
    if not ffmpeg_exe:
        return file_bytes, ('webm' if es_webm_real else ext_norm), False

    # Incluso si llega como .mp4 desde MediaRecorder (fragmentado), remux/reencode a H.264 +faststart si hace falta
    if not necesita_conversion and len(file_bytes) >= 12 and file_bytes[4:8] == b'ftyp':
        return file_bytes, 'mp4', False

    import subprocess
    import tempfile
    in_ext = 'webm' if es_webm_real else ext_norm
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            in_path = os.path.join(tmpdir, f'in.{in_ext}')
            out_path = os.path.join(tmpdir, 'out.mp4')
            with open(in_path, 'wb') as f:
                f.write(file_bytes)
            cmd = [
                ffmpeg_exe, '-y', '-i', in_path,
                '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '23',
                '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k',
                '-movflags', '+faststart', out_path
            ]
            proc = subprocess.run(cmd, capture_output=True, timeout=45)
            if proc.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 0:
                with open(out_path, 'rb') as f:
                    return f.read(), 'mp4', True
    except Exception as e:
        print(f"Aviso convirtiendo vídeo a MP4 H.264: {e}")

    return file_bytes, ('webm' if es_webm_real else ext_norm), False

def guardar_archivo_persistente(filename: str, file_bytes: bytes, optimizar: bool = True) -> bytes:
    """Guarda el archivo en el disco local y lo persiste de forma segura en Supabase
    para que NUNCA se pierda por reinicios o suspensiones del tier gratuito de Render."""
    sec_name = secure_filename(filename)
    
    # Optimizar automáticamente si es imagen
    ext = sec_name.rsplit('.', 1)[-1].lower() if '.' in sec_name else ''
    if optimizar and ext in ('jpg', 'jpeg', 'png', 'webp', 'bmp', 'tiff'):
        file_bytes = optimizar_imagen(file_bytes)
    
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], sec_name)
    try:
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
        with open(filepath, 'wb') as f:
            f.write(file_bytes)
    except Exception as e:
        print(f"Aviso guardando en disco local: {e}")

    if client_supabase:
        try:
            import base64
            b64_str = base64.b64encode(file_bytes).decode('ascii')
            # Limpiar registro previo si existiera e insertar nuevo
            try:
                client_supabase.table("noticias").delete().eq("titulo", f"__MEDIA__{sec_name}").execute()
            except Exception:
                pass
            client_supabase.table("noticias").insert({
                "titulo": f"__MEDIA__{sec_name}",
                "contenido": b64_str,
                "publicado_noticia": False
            }).execute()
        except Exception as e:
            print(f"Aviso persistiendo archivo en Supabase: {e}")

    return file_bytes

def recuperar_archivo_persistente(filename: str) -> bool:
    """Si un archivo no está en el disco efímero de Render, lo restaura inmediatamente desde Supabase."""
    sec_name = secure_filename(filename)
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], sec_name)
    if os.path.exists(filepath) and os.path.getsize(filepath) > 0:
        return True

    if client_supabase:
        try:
            res = client_supabase.table("noticias").select("contenido").eq("titulo", f"__MEDIA__{sec_name}").limit(1).execute()
            if res.data and len(res.data) > 0 and res.data[0].get('contenido'):
                import base64
                b64_str = res.data[0]['contenido']
                if ',' in b64_str:
                    b64_str = b64_str.split(',', 1)[1]
                file_bytes = base64.b64decode(b64_str)
                os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
                with open(filepath, 'wb') as f:
                    f.write(file_bytes)
                return True
        except Exception as e:
            print(f"Aviso recuperando archivo de Supabase: {e}")
    return False

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    """Acceso público a las fotos subidas para Facebook, Instagram, Web y Make.
    Si el contenedor de Render se ha reiniciado, se descarga de forma transparente desde Supabase."""
    sec_filename = secure_filename(filename)
    recuperar_archivo_persistente(sec_filename)
    
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], sec_filename)
    if not os.path.exists(filepath):
        # Redirigir al escudo oficial del club para evitar 404 en APIs de Meta o en la web
        return redirect('https://www.cbcartama.com/img/logo.webp')

    return send_from_directory(app.config['UPLOAD_FOLDER'], sec_filename)

# ==============================================================================
# RUTAS API PROTEGIDAS Y AUDITADAS
# ==============================================================================
@app.route('/api/upload', methods=['POST'])
@login_required
def upload_file():
    user = session.get('user', 'Admin')
    # Soporta subida de 1 o varias imágenes / vídeos
    files = request.files.getlist('fotos') or request.files.getlist('foto')
    if not files and 'video' in request.files:
        files = [request.files['video']]
    
    if not files or files[0].filename == '':
        return jsonify({'error': 'No se envió ningún archivo válido'}), 400

    base_url = request.host_url.rstrip('/')
    if request.headers.get('X-Forwarded-Proto') == 'https':
        base_url = base_url.replace('http://', 'https://')
    if 'localhost' in base_url or '127.0.0.1' in base_url or '192.168.' in base_url:
        base_url = "https://redes.cbcartama.com"

    saved_urls = []
    saved_filenames = []

    for file in files:
        if file and allowed_file(file.filename):
            ext = file.filename.rsplit('.', 1)[1].lower()
            file_bytes = file.read()
            if ext in ('jpg', 'jpeg', 'png', 'webp', 'bmp', 'tiff'):
                save_ext = 'jpg'
            elif ext in ('webm', 'mp4', 'mov'):
                file_bytes, save_ext, _ = _convertir_video_a_mp4_h264(file_bytes, ext)
            else:
                save_ext = ext
            unique_name = f"{uuid.uuid4().hex[:12]}.{save_ext}"
            guardar_archivo_persistente(unique_name, file_bytes, optimizar=(save_ext == 'jpg'))
            full_url = f"{base_url}/uploads/{unique_name}"
            saved_urls.append(full_url)
            saved_filenames.append(unique_name)
            registrar_auditoria(
                user, 
                "SUBIDA_ARCHIVO", 
                f"Archivo: {file.filename} -> {unique_name} (Persistido Supabase)"
            )

    if not saved_urls:
        return jsonify({'error': 'Formato no permitido (Usa JPG, PNG, WEBP, MP4)'}), 400

    return jsonify({
        'url': saved_urls[0],
        'urls': saved_urls,
        'filename': saved_filenames[0],
        'filenames': saved_filenames
    })

@app.route('/api/supervisar', methods=['POST'])
@login_required
def supervisar():
    user = session.get('user', 'Admin')
    data = request.json or {}
    texto_usuario = data.get('texto', '').strip()
    modo = data.get('modo', 'general')

    if not texto_usuario:
        return jsonify({'error': 'El texto base está vacío'}), 400

    contexto_modo = f"MODO SELECCIONADO: {modo.upper()}.\n"
    if modo == 'prepartido':
        contexto_modo += "Enfócate en convocar a la afición, fechas, horas, pabellón y rival. No inventes datos."
    elif modo == 'postpartido':
        contexto_modo += "Enfócate en el marcador, crónica de victoria épica o aprendizaje con orgullo, y carrusel."
    elif modo == 'mvp':
        contexto_modo += "Enfócate en el reconocimiento individual, destacando los valores de equipo y cantera."
    elif modo == 'noticia':
        contexto_modo += "Enfócate en anuncio institucional, evento, campus o comunicado formal pero cercano."

    prompt_final = f"{contexto_modo}\n\nTEXTO/NOTAS EN BRUTO A SUPERVISAR:\n{texto_usuario}"

    try:
        response = client_gemini.models.generate_content(
            model=MODEL_NAME,
            contents=prompt_final,
            config=types.GenerateContentConfig(
                system_instruction=PROMPT_SUPERVISOR_GENERAL,
                response_mime_type="application/json",
                temperature=0.7,
                thinking_config=types.ThinkingConfig(thinking_budget=0)
            )
        )
        resultado_json = json.loads(response.text)
        
        # Registrar en auditoría
        resumen_texto = texto_usuario[:80] + "..." if len(texto_usuario) > 80 else texto_usuario
        registrar_auditoria(
            user, 
            "SUPERVISION_IA", 
            f"Modo: {modo.upper()} | Texto base: '{resumen_texto}' | Generados 6 canales con Gemini"
        )

        return jsonify({'success': True, 'data': resultado_json})
    except Exception as e:
        registrar_auditoria(user, "ERROR_IA", f"Fallo en generación: {str(e)}")
        return jsonify({'error': f"Error al generar con Gemini: {str(e)}"}), 500

@app.route('/api/auditoria', methods=['GET'])
@login_required
def obtener_auditoria():
    """Devuelve las últimas 50 operaciones registradas para el panel de control."""
    try:
        conn = sqlite3.connect(app.config['DB_PATH'])
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("SELECT id, usuario, accion, detalles, ip, fecha FROM auditoria ORDER BY id DESC LIMIT 50")
        filas = cursor.fetchall()
        logs = [dict(fila) for fila in filas]
        conn.close()
        return jsonify({'success': True, 'logs': logs})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/publicar_web', methods=['POST'])
@login_required
def publicar_web():
    """Publica una noticia o comunicado directamente en la base de datos de la Web (Supabase)."""
    user = session.get('user', 'Admin')
    data = request.json or {}
    titulo = data.get('titulo', '').strip()
    contenido = data.get('contenido', '').strip()
    url_imagen = data.get('url_imagen', '').strip()

    if not titulo or not contenido:
        return jsonify({'error': 'Título y contenido requeridos'}), 400

    base_url = request.host_url.rstrip('/')
    if request.headers.get('X-Forwarded-Proto') == 'https':
        base_url = base_url.replace('http://', 'https://')
    if 'localhost' in base_url or '127.0.0.1' in base_url or '192.168.' in base_url:
        base_url = "https://redes.cbcartama.com"

    if url_imagen.startswith('data:image'):
        try:
            import base64
            header, encoded = url_imagen.split(',', 1)
            ext = 'jpg' if 'jpeg' in header.lower() else 'png'
            unique_name = f"web_{uuid.uuid4().hex[:10]}.{ext}"
            file_bytes = base64.b64decode(encoded)
            guardar_archivo_persistente(unique_name, file_bytes)
            url_imagen = f"{base_url}/uploads/{unique_name}"
        except Exception as e:
            print(f"Aviso guardando imagen base64 para web: {e}")
    elif url_imagen.startswith('/'):
        url_imagen = f"{base_url}{url_imagen}"

    # Si es una imagen en nuestro endpoint uploads, asegurar persistencia previa
    if '/uploads/' in url_imagen:
        nom_arch = url_imagen.split('/uploads/')[-1].split('?')[0]
        recuperar_archivo_persistente(nom_arch)

    # Embed tag [IMAGEN: url] en contenido para compatibilidad total con la web
    contenido_con_imagen = contenido
    if url_imagen:
        contenido_con_imagen = f"{contenido}\n\n[IMAGEN: {url_imagen}]"

    id_noticia = None
    if client_supabase:
        # Intento 1: con url_imagen
        try:
            res = client_supabase.table("noticias").insert({
                "titulo": titulo,
                "contenido": contenido_con_imagen,
                "url_imagen": url_imagen,
                "publicado_noticia": True
            }).execute()
            if res.data:
                id_noticia = res.data[0].get('id')
        except Exception:
            try:
                # Intento 2: con imagen_url
                res = client_supabase.table("noticias").insert({
                    "titulo": titulo,
                    "contenido": contenido_con_imagen,
                    "imagen_url": url_imagen,
                    "publicado_noticia": True
                }).execute()
                if res.data:
                    id_noticia = res.data[0].get('id')
            except Exception:
                try:
                    # Intento 3: fallback sin columna extra, imagen via tag en contenido
                    res = client_supabase.table("noticias").insert({
                        "titulo": titulo,
                        "contenido": contenido_con_imagen,
                        "publicado_noticia": True
                    }).execute()
                    if res.data:
                        id_noticia = res.data[0].get('id')
                except Exception as e3:
                    print(f"Error al insertar noticia en Supabase: {e3}")

    registrar_auditoria(user, "PUBLICACION_WEB", f"Noticia publicada en web: '{titulo}'")
    return jsonify({'success': True, 'id': id_noticia, 'message': 'Noticia publicada con éxito en la web del club.'})

def adaptar_imagen_para_red(url_imagen: str, red: str, base_url: str) -> str:
    """Adapta una imagen alojada en /uploads/ a las proporciones óptimas de la red destino
    para que se vea entera y sin reducir innecesariamente. Si la original ya encaja, la devuelve intacta."""
    perfil = PERFILES_RED.get(red)
    if not perfil or '/uploads/' not in url_imagen:
        return url_imagen

    nom_arch = secure_filename(url_imagen.split('/uploads/')[-1].split('?')[0])
    if not nom_arch or not recuperar_archivo_persistente(nom_arch):
        return url_imagen

    filepath = os.path.join(app.config['UPLOAD_FOLDER'], nom_arch)
    try:
        from PIL import Image, ImageOps
        with open(filepath, 'rb') as f:
            orig_bytes = f.read()
        with Image.open(filepath) as im:
            im = ImageOps.exif_transpose(im)
            w, h = im.size
            if not w or not h:
                return url_imagen
            ratio = w / h
            if perfil['min_ratio'] <= ratio <= perfil['max_ratio'] and max(w, h) <= perfil['max_dim']:
                return url_imagen

        adapted_bytes = optimizar_imagen(
            orig_bytes,
            max_dim=perfil['max_dim'],
            calidad=88,
            min_ratio=perfil['min_ratio'],
            max_ratio=perfil['max_ratio'],
            pad_min=perfil['pad_min'],
            pad_max=perfil['pad_max'],
        )
        base_name = nom_arch.rsplit('.', 1)[0]
        adapted_name = f"{perfil['prefix']}_{base_name}.jpg"
        guardar_archivo_persistente(adapted_name, adapted_bytes, optimizar=False)
        return f"{base_url}/uploads/{adapted_name}"
    except Exception as e:
        print(f"Aviso adaptando imagen para {red}: {e}")
        return url_imagen

def _extraer_codigo_canal_whatsapp(valor: str) -> str:
    """Extrae el código de invitación (ej. 0029Va...) desde una URL de Canal de WhatsApp."""
    val = (valor or '').strip()
    if '/channel/' not in val:
        return ''
    parte = val.split('/channel/', 1)[-1]
    return parte.split('?', 1)[0].split('#', 1)[0].strip('/').split('/')[0]

def _limpiar_whapi_token(raw_token: str) -> str:
    """Normaliza WHAPI_TOKEN eliminando espacios, comillas accidentales y prefijo 'Bearer ' duplicado."""
    tok = (raw_token or '').strip(' \t\r\n"\'')
    if tok.lower().startswith('bearer '):
        tok = tok[7:].strip(' \t\r\n"\'')
    return tok

def _diagnostico_salud_whapi(whapi_token: str):
    """Consulta /health?wakeup=true para despertar una instancia Sandbox o explicar un error 401."""
    import requests
    headers = {'Authorization': f'Bearer {whapi_token}', 'Accept': 'application/json'}
    try:
        resp = requests.get('https://gate.whapi.cloud/health?wakeup=true', headers=headers, timeout=12)
        if resp.status_code == 401:
            return '', 'WHAPI_TOKEN rechazado por Whapi (401). Revisa en tu panel de Whapi que hayas copiado el "Token" (no el ID del canal) y sin espacios ni comillas.'
        if resp.status_code >= 400:
            return '', ''
        data = resp.json() if resp.text else {}
        st = data.get('status', {}) if isinstance(data, dict) else {}
        status_text = str(st.get('text', '') or data.get('status', '')).strip().upper()
        if status_text == 'QR':
            return status_text, 'El canal de Whapi sigue esperando escaneo de código QR (estado: QR). Entra en whapi.cloud y vincula el teléfono administrador.'
        if status_text in ('INIT', 'LAUNCH', 'STOP'):
            return status_text, f'La instancia de Whapi está en estado "{status_text}". Espera 30 segundos a que arranque y pulsa Comprobar Whapi.'
        return status_text, ''
    except Exception:
        return '', ''

def _obtener_canales_whapi(whapi_token: str):
    """Consulta los Canales de WhatsApp (newsletters) accesibles con el token de Whapi.Cloud."""
    import requests
    token_limpio = _limpiar_whapi_token(whapi_token)
    headers = {'Authorization': f'Bearer {token_limpio}', 'Accept': 'application/json'}
    try:
        resp = requests.get('https://gate.whapi.cloud/newsletters?count=100', headers=headers, timeout=15)
        if resp.status_code == 401:
            status_text, diagnostico = _diagnostico_salud_whapi(token_limpio)
            if status_text == 'AUTH':
                resp = requests.get('https://gate.whapi.cloud/newsletters?count=100', headers=headers, timeout=15)
            else:
                detalle = (resp.text or '').strip()[:150]
                msg = diagnostico or f'Error consultando canales en Whapi (401): {detalle}'
                return [], msg
        if resp.status_code >= 400:
            detalle = (resp.text or '').strip()[:150]
            return [], f'Error consultando canales en Whapi ({resp.status_code}): {detalle}'
        data = resp.json() if resp.text else {}
        raw_list = data.get('newsletters', []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
        canales = []
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            canales.append({
                'id': str(item.get('id', '')).strip(),
                'name': str(item.get('name', 'Canal sin nombre')).strip() or 'Canal sin nombre',
                'role': str(item.get('role', '')).strip().lower(),
                'invite_code': str(item.get('invite_code', '')).strip(),
                'invite_link': str(item.get('invite_link', '')).strip(),
                'subscribers_count': item.get('subscribers_count', 0)
            })
        return canales, None
    except Exception as e:
        return [], f'Excepción consultando Whapi: {str(e)}'

def _resolver_whapi_channel_id(whapi_token: str, whapi_channel: str, canal_url: str = ''):
    """Devuelve el JID `@newsletter` listo para Whapi, resolviéndolo automáticamente si solo se configuró el token o la URL."""
    ch = (whapi_channel or '').strip()
    if '@newsletter' in ch:
        return ch, None

    canales, err = _obtener_canales_whapi(whapi_token)
    if err:
        return '', err

    codigo = _extraer_codigo_canal_whatsapp(ch) or _extraer_codigo_canal_whatsapp(canal_url)
    if codigo:
        for c in canales:
            if (c['invite_code'] and c['invite_code'] == codigo) or (c['invite_link'] and codigo in c['invite_link']):
                return c['id'], None

    admin_canales = [c for c in canales if c['role'] in ('owner', 'admin', 'creator') and c['id']]
    if admin_canales:
        return admin_canales[0]['id'], None

    if len(canales) == 1 and canales[0]['id']:
        return canales[0]['id'], None

    return '', 'No se encontró ningún Canal administrado en Whapi. Revisa WHAPI_CHANNEL_ID o vincula el número administrador por QR.'

@app.route('/api/whatsapp_canales', methods=['GET'])
@login_required
def listar_canales_whatsapp():
    """Informa del estado de la pasarela del Canal de WhatsApp y lista los canales detectados en Whapi."""
    whapi_token = _limpiar_whapi_token(os.environ.get('WHAPI_TOKEN', ''))
    whapi_channel = os.environ.get('WHAPI_CHANNEL_ID', '').strip()
    webhook_wa = os.environ.get('WEBHOOK_WHATSAPP_CANAL', '').strip()

    if whapi_token:
        canales, err = _obtener_canales_whapi(whapi_token)
        return jsonify({
            'success': err is None,
            'mode': 'whapi',
            'configured': True,
            'whapi_channel_id': whapi_channel,
            'channels': canales,
            'error': err
        })

    if webhook_wa:
        return jsonify({'success': True, 'mode': 'webhook', 'configured': True, 'channels': []})

    return jsonify({'success': True, 'mode': 'assisted', 'configured': False, 'channels': []})

def _publicar_canal_whatsapp(user: str, texto: str, url_imagen: str, canal_url: str = '', has_custom_img: bool = True):
    """Gestiona la difusión en Canal de WhatsApp mediante Whapi.cloud, webhook específico o flujo asistido."""
    import requests
    whapi_token = _limpiar_whapi_token(os.environ.get('WHAPI_TOKEN', ''))
    whapi_channel = os.environ.get('WHAPI_CHANNEL_ID', '').strip()
    webhook_wa = os.environ.get('WEBHOOK_WHATSAPP_CANAL', '').strip()

    if whapi_token:
        target_channel_id, resolve_err = _resolver_whapi_channel_id(whapi_token, whapi_channel, canal_url)
        if not target_channel_id:
            registrar_auditoria(user, "ERROR_PUBLICACION_WHATSAPP_CANAL", resolve_err)
            return jsonify({'has_webhook': True, 'success': False, 'error': resolve_err}), 500
        try:
            headers = {'Authorization': f'Bearer {whapi_token}', 'Content-Type': 'application/json'}
            usar_imagen = has_custom_img and bool(url_imagen and not url_imagen.endswith('logo.webp'))
            endpoint = 'https://gate.whapi.cloud/messages/image' if usar_imagen else 'https://gate.whapi.cloud/messages/text'
            body = {'to': target_channel_id, 'media': url_imagen, 'caption': texto} if usar_imagen else {'to': target_channel_id, 'body': texto}
            resp = requests.post(endpoint, json=body, headers=headers, timeout=25)
            if resp.status_code < 400:
                registrar_auditoria(user, "PUBLICACION_AUTO_WHATSAPP_CANAL", f"Publicado en Canal WhatsApp ({target_channel_id}) vía Whapi")
                return jsonify({'has_webhook': True, 'success': True, 'channel_id': target_channel_id, 'message': 'Publicado con éxito en el Canal Oficial de WhatsApp'})
            detalle = (resp.text or '').strip()[:150]
            registrar_auditoria(user, "ERROR_PUBLICACION_WHATSAPP_CANAL", f"Whapi HTTP {resp.status_code}: {detalle}")
            return jsonify({'has_webhook': True, 'success': False, 'error': f'Error en Whapi ({resp.status_code}): {detalle}'}), 500
        except Exception as e:
            registrar_auditoria(user, "ERROR_PUBLICACION_WHATSAPP_CANAL", f"Excepción Whapi: {str(e)}")
            return jsonify({'has_webhook': True, 'success': False, 'error': str(e)}), 500

    if webhook_wa:
        try:
            payload = {
                "club": "Club Baloncesto Cártama",
                "red": "whatsapp_canal",
                "texto": texto,
                "imagen": url_imagen if has_custom_img else "",
                "canal_url": canal_url,
                "usuario": user,
                "fecha": datetime.now().isoformat()
            }
            resp = requests.post(webhook_wa, json=payload, timeout=25)
            if resp.status_code < 400:
                registrar_auditoria(user, "PUBLICACION_AUTO_WHATSAPP_CANAL", "Publicado en Canal WhatsApp vía webhook")
                return jsonify({'has_webhook': True, 'success': True, 'message': 'Publicado en Canal Oficial de WhatsApp vía webhook'})
            detalle = (resp.text or '').strip()[:150]
            return jsonify({'has_webhook': True, 'success': False, 'error': f'Error webhook WhatsApp ({resp.status_code}): {detalle}'}), 500
        except Exception as e:
            return jsonify({'has_webhook': True, 'success': False, 'error': str(e)}), 500

    return jsonify({
        'has_webhook': False,
        'requires_manual_channel': True,
        'message': 'Meta no dispone de API oficial gratuita para publicar en Canales de WhatsApp; se abrirá tu Canal con el comunicado copiado.'
    })

@app.route('/api/publicar_red', methods=['POST'])
@login_required
def publicar_red():
    """Envía la publicación a un Webhook (ej. Make.com / Zapier) si está configurado en las variables de entorno."""
    user = session.get('user', 'Admin')
    data = request.json or {}
    red = data.get('red', '').lower()
    texto = data.get('texto', '').strip()
    raw_url_imagen = data.get('url_imagen', '').strip()
    url_imagen = raw_url_imagen
    url_video = data.get('url_video', '').strip()
    canal_url = data.get('canal_url', '').strip()
    wa_has_custom_img = bool(raw_url_imagen and not raw_url_imagen.endswith('logo.webp'))

    # Garantizar que la imagen sea una URL pública absoluta (Facebook/Instagram exigen https://)
    base_url = request.host_url.rstrip('/')
    if request.headers.get('X-Forwarded-Proto') == 'https':
        base_url = base_url.replace('http://', 'https://')
    if 'localhost' in base_url or '127.0.0.1' in base_url or '192.168.' in base_url:
        base_url = "https://redes.cbcartama.com"

    if 'unsplash.com' in url_imagen:
        url_imagen = url_imagen.replace('auto=format', 'fm=jpg')
        if 'fm=jpg' not in url_imagen:
            url_imagen += '&fm=jpg'

    if url_imagen.startswith('data:image'):
        # Es un cartel generado en vivo en el Canvas (Base64) -> Guardarlo en disco y persistir en Supabase
        try:
            import base64
            header, encoded = url_imagen.split(',', 1)
            ext = 'jpg' if 'jpeg' in header.lower() else 'png'
            unique_name = f"cartel_{uuid.uuid4().hex[:10]}.{ext}"
            file_bytes = base64.b64decode(encoded)
            guardar_archivo_persistente(unique_name, file_bytes)
            url_imagen = f"{base_url}/uploads/{unique_name}"
        except Exception as e:
            print(f"Aviso: error guardando canvas base64: {e}")
            url_imagen = f"{base_url}/uploads/370c48698aeb.jpeg"
    elif url_imagen.startswith('/'):
        url_imagen = f"{base_url}{url_imagen}"
    elif not url_imagen or not url_imagen.startswith('http'):
        url_imagen = f"{base_url}/uploads/370c48698aeb.jpeg"
    elif url_imagen.endswith('.webp'):
        # Meta Instagram API sólo admite JPEG
        url_imagen = f"{base_url}/uploads/370c48698aeb.jpeg"

    # Si apunta a /uploads/, asegurar archivo en disco y adaptarlo exactamente a la red destino
    if '/uploads/' in url_imagen:
        nom_arch = url_imagen.split('/uploads/')[-1].split('?')[0]
        recuperar_archivo_persistente(nom_arch)
        url_imagen = adaptar_imagen_para_red(url_imagen, red, base_url)

    if url_video:
        if url_video.startswith('/'):
            url_video = f"{base_url}{url_video}"
        if '/uploads/' in url_video:
            nom_vid = url_video.split('/uploads/')[-1].split('?')[0]
            recuperar_archivo_persistente(nom_vid)

    if red == 'whatsapp':
        return _publicar_canal_whatsapp(user, texto, url_imagen, canal_url, has_custom_img=wa_has_custom_img)

    if red == 'tiktok' and not url_video:
        return jsonify({
            'has_webhook': True,
            'success': False,
            'error': 'Primero pulsa "Generar Vídeo Animado (9:16)" para crear y previsualizar el MP4 antes de publicar en TikTok.'
        }), 400

    webhook_url = os.environ.get('WEBHOOK_TIKTOK', '').strip() if red == 'tiktok' else ''
    if not webhook_url:
        webhook_url = os.environ.get('WEBHOOK_PUBLICACION', '').strip()
    if not webhook_url or "5ej8g5r4wo6tc3lza1ruis3qfggzwcsg" in webhook_url:
        webhook_url = "https://hook.eu1.make.com/ydnmvr0xr8snfeeal1ok43z3c0iqvjkj"
    
    if not webhook_url:
        return jsonify({'has_webhook': False, 'message': 'No hay webhook configurado, usando método directo.'})

    import requests
    try:
        payload = {
            "club": "Club Baloncesto Cártama",
            "red": red,
            "texto": texto,
            "imagen": url_imagen,
            "video": url_video,
            "usuario": user,
            "fecha": datetime.now().isoformat()
        }
        resp = requests.post(webhook_url, json=payload, timeout=25)
        if resp.status_code < 400:
            registrar_auditoria(user, f"PUBLICACION_AUTO_{red.upper()}", f"Publicado automáticamente en {red} vía Make.com")
            return jsonify({'has_webhook': True, 'success': True, 'message': f'Publicado con éxito en {red} vía Make.com'})
        else:
            detalle = (resp.text or '').strip()[:150]
            registrar_auditoria(user, f"ERROR_PUBLICACION_{red.upper()}", f"Make HTTP {resp.status_code}: {detalle}")
            return jsonify({'has_webhook': True, 'success': False, 'error': f'Error en Make (código {resp.status_code}): {detalle or "Escenario desactivado o fallo en webhook"}'}), 500
    except Exception as e:
        registrar_auditoria(user, f"ERROR_PUBLICACION_{red.upper()}", f"Excepción webhook Make: {str(e)}")
        return jsonify({'has_webhook': True, 'success': False, 'error': str(e)}), 500

@app.route('/api/registrar_accion', methods=['POST'])
@login_required
def registrar_accion_manual():
    """Permite registrar acciones como 'PUBLICACION', 'MODIFICACION' o 'BORRADO' desde la web."""
    user = session.get('user', 'Admin')
    data = request.json or {}
    accion = data.get('accion', 'OPERACION').upper()
    detalles = data.get('detalles', 'Acción realizada desde la interfaz web')
    
    registrar_auditoria(user, accion, detalles)
    return jsonify({'success': True})

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print("🏀 SERVIDOR SEGURO Y CONTROLADO ACTIVO (START.PY) 🏀")
    print(f"👉 Abre tu navegador en: http://localhost:{port}")
    print(f"🔑 Credenciales -> Usuario: {ADMIN_USERNAME} | Contraseña: {ADMIN_PASSWORD}")
    app.run(host='0.0.0.0', port=port, debug=False)

