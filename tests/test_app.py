import io
import os
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from PIL import Image

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import start


def _make_image_bytes(width: int, height: int, fmt: str = 'PNG') -> bytes:
    im = Image.new('RGB', (width, height), (20, 120, 60))
    buf = io.BytesIO()
    im.save(buf, format=fmt)
    return buf.getvalue()


class TestOptimizacionImagenYPublicacion(unittest.TestCase):
    def test_optimizacion_maestra_conserva_proporcion_original_sin_recortes(self):
        raw = _make_image_bytes(896, 1200, 'JPEG')
        out = start.optimizar_imagen(raw)
        with Image.open(io.BytesIO(out)) as im:
            self.assertEqual(im.format, 'JPEG')
            self.assertEqual(im.size, (896, 1200))

    def test_adaptacion_por_red_vertical_3_4_sin_reducir_en_facebook_y_x(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            orig_folder = start.app.config['UPLOAD_FOLDER']
            start.app.config['UPLOAD_FOLDER'] = tmpdir
            try:
                raw = _make_image_bytes(896, 1200, 'JPEG')
                with open(os.path.join(tmpdir, 'test34.jpg'), 'wb') as f:
                    f.write(raw)

                base_url = 'https://redes.cbcartama.com'
                orig_url = f'{base_url}/uploads/test34.jpg'

                with patch.object(start, 'client_supabase', None):
                    # Facebook y X mantienen la foto íntegra sin bordes ni reducciones
                    self.assertEqual(start.adaptar_imagen_para_red(orig_url, 'facebook', base_url), orig_url)
                    self.assertEqual(start.adaptar_imagen_para_red(orig_url, 'x', base_url), orig_url)

                    # Instagram adapta al mínimo permitido (4:5) sin recortar
                    ig_url = start.adaptar_imagen_para_red(orig_url, 'instagram', base_url)
                    self.assertEqual(ig_url, f'{base_url}/uploads/ig_test34.jpg')
                    with Image.open(os.path.join(tmpdir, 'ig_test34.jpg')) as im_ig:
                        ratio_ig = im_ig.width / im_ig.height
                        self.assertGreaterEqual(ratio_ig, 0.80)
                        self.assertLessEqual(ratio_ig, 1.91)
                        self.assertEqual(im_ig.height, 1200)
            finally:
                start.app.config['UPLOAD_FOLDER'] = orig_folder

    def test_adaptacion_por_red_historia_9_16_para_cada_plataforma(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            orig_folder = start.app.config['UPLOAD_FOLDER']
            start.app.config['UPLOAD_FOLDER'] = tmpdir
            try:
                raw = _make_image_bytes(1080, 1920, 'JPEG')
                with open(os.path.join(tmpdir, 'story916.jpg'), 'wb') as f:
                    f.write(raw)

                base_url = 'https://redes.cbcartama.com'
                orig_url = f'{base_url}/uploads/story916.jpg'

                with patch.object(start, 'client_supabase', None):
                    # Facebook y TikTok mantienen 9:16 íntegro
                    self.assertEqual(start.adaptar_imagen_para_red(orig_url, 'facebook', base_url), orig_url)
                    self.assertEqual(start.adaptar_imagen_para_red(orig_url, 'tiktok', base_url), orig_url)

                    # Instagram adapta a 4:5 y X adapta a 3:4
                    ig_url = start.adaptar_imagen_para_red(orig_url, 'instagram', base_url)
                    x_url = start.adaptar_imagen_para_red(orig_url, 'x', base_url)
                    self.assertTrue(ig_url.endswith('/ig_story916.jpg'))
                    self.assertTrue(x_url.endswith('/x_story916.jpg'))
                    with Image.open(os.path.join(tmpdir, 'x_story916.jpg')) as im_x:
                        ratio_x = im_x.width / im_x.height
                        self.assertGreaterEqual(ratio_x, 0.74)
                        self.assertLessEqual(ratio_x, 2.00)
            finally:
                start.app.config['UPLOAD_FOLDER'] = orig_folder

    def test_cuadrada_sirve_directa_en_todas_las_redes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            orig_folder = start.app.config['UPLOAD_FOLDER']
            start.app.config['UPLOAD_FOLDER'] = tmpdir
            try:
                raw = _make_image_bytes(1080, 1080, 'JPEG')
                with open(os.path.join(tmpdir, 'sq.jpg'), 'wb') as f:
                    f.write(raw)

                base_url = 'https://redes.cbcartama.com'
                orig_url = f'{base_url}/uploads/sq.jpg'

                with patch.object(start, 'client_supabase', None):
                    for red in ('instagram', 'facebook', 'x', 'tiktok'):
                        self.assertEqual(start.adaptar_imagen_para_red(orig_url, red, base_url), orig_url)
            finally:
                start.app.config['UPLOAD_FOLDER'] = orig_folder

    def test_upload_png_o_webp_guarda_extension_jpg(self):
        start.app.config['TESTING'] = True
        client = start.app.test_client()
        with client.session_transaction() as sess:
            sess['logged_in'] = True
            sess['user'] = 'Admin'

        raw_webp = _make_image_bytes(900, 900, 'WEBP')
        with patch.object(start, 'guardar_archivo_persistente', return_value=raw_webp) as mock_save:
            resp = client.post(
                '/api/upload',
                data={'fotos': (io.BytesIO(raw_webp), 'foto_prueba.webp')},
                content_type='multipart/form-data'
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertTrue(data['filename'].endswith('.jpg'))
            self.assertTrue(mock_save.called)

    def test_publicar_red_devuelve_detalle_error_make(self):
        start.app.config['TESTING'] = True
        client = start.app.test_client()
        with client.session_transaction() as sess:
            sess['logged_in'] = True
            sess['user'] = 'Admin'

        mock_resp = MagicMock()
        mock_resp.status_code = 410
        mock_resp.text = 'There is no scenario listening for this webhook.'

        with patch('requests.post', return_value=mock_resp):
            resp = client.post('/api/publicar_red', json={
                'red': 'instagram',
                'texto': 'Prueba partido',
                'url_imagen': 'https://www.cbcartama.com/img/logo.webp'
            })
            self.assertEqual(resp.status_code, 500)
            data = resp.get_json()
            self.assertFalse(data['success'])
            self.assertIn('410', data['error'])
            self.assertIn('no scenario listening', data['error'])

    def test_maquetas_preview_no_reducen_imagenes(self):
        html_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'templates', 'index.html'))
        with open(html_path, 'r', encoding='utf-8') as f:
            html = f.read()
        self.assertNotIn('aspect-square bg-[#030d07]', html)
        self.assertNotIn('object-contain p-8 opacity-60', html)
        self.assertIn('id="preview-facebook-img"', html)

    def test_opcion_centrar_texto_en_editor_y_publicacion(self):
        html_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'templates', 'index.html'))
        with open(html_path, 'r', encoding='utf-8') as f:
            html = f.read()
        self.assertIn('id="btnCentrarBorrador"', html)
        self.assertIn('id="btnAlinearCentro"', html)
        self.assertIn('id="btnAlinearIzq"', html)
        self.assertIn('function setAlineacionTexto', html)
        self.assertIn('function toggleCentrarTextoBorrador', html)

    def test_canal_whatsapp_sin_api_devuelve_modo_asistido_y_no_usa_send_de_grupos(self):
        start.app.config['TESTING'] = True
        client = start.app.test_client()
        with client.session_transaction() as sess:
            sess['logged_in'] = True
            sess['user'] = 'Admin'

        with patch.dict(os.environ, {'WHAPI_TOKEN': '', 'WHAPI_CHANNEL_ID': '', 'WEBHOOK_WHATSAPP_CANAL': ''}, clear=False):
            resp = client.post('/api/publicar_red', json={
                'red': 'whatsapp',
                'texto': 'Comunicado Canal',
                'url_imagen': 'https://www.cbcartama.com/img/logo.webp',
                'canal_url': 'https://whatsapp.com/channel/0029VaTest'
            })
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertFalse(data['has_webhook'])
            self.assertTrue(data['requires_manual_channel'])

        html_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'templates', 'index.html'))
        with open(html_path, 'r', encoding='utf-8') as f:
            html = f.read()
        self.assertNotIn('https://api.whatsapp.com/send?text=', html)
        self.assertIn('id="whatsappChannelUrl"', html)
        self.assertIn('function publicarEnCanalWhatsApp', html)
        self.assertIn('id="btnComprobarWhapi"', html)
        self.assertIn('function consultarCanalesWhapi', html)

    def test_canal_whatsapp_con_whapi_envia_automaticamente(self):
        start.app.config['TESTING'] = True
        client = start.app.test_client()
        with client.session_transaction() as sess:
            sess['logged_in'] = True
            sess['user'] = 'Admin'

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = '{"sent": true}'

        with patch.dict(os.environ, {'WHAPI_TOKEN': 'tok_test', 'WHAPI_CHANNEL_ID': '120363000@newsletter'}, clear=False):
            with patch('requests.post', return_value=mock_resp) as mock_post:
                resp = client.post('/api/publicar_red', json={
                    'red': 'whatsapp',
                    'texto': 'Partido este sábado',
                    'url_imagen': 'https://redes.cbcartama.com/uploads/test.jpg'
                })
                self.assertEqual(resp.status_code, 200)
                data = resp.get_json()
                self.assertTrue(data['has_webhook'])
                self.assertTrue(data['success'])
                self.assertIn('gate.whapi.cloud/messages/image', mock_post.call_args[0][0])

    def test_canal_whatsapp_con_whapi_solo_token_resuelve_canal_y_envia_solo_texto(self):
        start.app.config['TESTING'] = True
        client = start.app.test_client()
        with client.session_transaction() as sess:
            sess['logged_in'] = True
            sess['user'] = 'Admin'

        mock_get = MagicMock()
        mock_get.status_code = 200
        mock_get.text = '{"newsletters":[{"id":"120363999@newsletter","name":"CB Cártama Oficial","role":"owner","invite_code":"0029VaTest"}]}'
        mock_get.json.return_value = {
            'newsletters': [{
                'id': '120363999@newsletter',
                'name': 'CB Cártama Oficial',
                'role': 'owner',
                'invite_code': '0029VaTest'
            }]
        }

        mock_post = MagicMock()
        mock_post.status_code = 200
        mock_post.text = '{"sent": true}'

        with patch.dict(os.environ, {'WHAPI_TOKEN': 'tok_test', 'WHAPI_CHANNEL_ID': ''}, clear=False):
            with patch('requests.get', return_value=mock_get) as patched_get, \
                 patch('requests.post', return_value=mock_post) as patched_post:
                resp = client.post('/api/publicar_red', json={
                    'red': 'whatsapp',
                    'texto': 'Comunicado solo texto',
                    'url_imagen': 'https://www.cbcartama.com/img/logo.webp'
                })
                self.assertEqual(resp.status_code, 200)
                data = resp.get_json()
                self.assertTrue(data['success'])
                self.assertEqual(data['channel_id'], '120363999@newsletter')
                self.assertIn('gate.whapi.cloud/newsletters', patched_get.call_args[0][0])
                self.assertIn('gate.whapi.cloud/messages/text', patched_post.call_args[0][0])
                self.assertEqual(patched_post.call_args[1]['json']['to'], '120363999@newsletter')

    def test_api_whatsapp_canales_lista_canales_whapi(self):
        start.app.config['TESTING'] = True
        client = start.app.test_client()
        with client.session_transaction() as sess:
            sess['logged_in'] = True
            sess['user'] = 'Admin'

        mock_get = MagicMock()
        mock_get.status_code = 200
        mock_get.text = '{"newsletters":[]}'
        mock_get.json.return_value = {
            'newsletters': [{
                'id': '120363999@newsletter',
                'name': 'CB Cártama Oficial',
                'role': 'admin',
                'invite_code': '0029VaTest',
                'subscribers_count': 42
            }]
        }

        with patch.dict(os.environ, {'WHAPI_TOKEN': 'tok_test', 'WHAPI_CHANNEL_ID': ''}, clear=False):
            with patch('requests.get', return_value=mock_get):
                resp = client.get('/api/whatsapp_canales')
                self.assertEqual(resp.status_code, 200)
                data = resp.get_json()
                self.assertTrue(data['success'])
                self.assertEqual(data['mode'], 'whapi')
                self.assertEqual(len(data['channels']), 1)
                self.assertEqual(data['channels'][0]['id'], '120363999@newsletter')

    def test_whapi_limpia_prefijo_bearer_y_diagnostica_estado_qr_en_401(self):
        self.assertEqual(start._limpiar_whapi_token('  "Bearer tok_abc_123" '), 'tok_abc_123')

        resp_401 = MagicMock()
        resp_401.status_code = 401
        resp_401.text = '{"error":{"code":401,"message":"Internal Error"}}'

        resp_health_qr = MagicMock()
        resp_health_qr.status_code = 200
        resp_health_qr.text = '{"status":{"text":"QR"}}'
        resp_health_qr.json.return_value = {'status': {'text': 'QR'}}

        with patch('requests.get', side_effect=[resp_401, resp_health_qr]) as patched_get:
            canales, err = start._obtener_canales_whapi('Bearer "tok_test"')
            self.assertEqual(canales, [])
            self.assertIn('estado: QR', err)
            self.assertEqual(patched_get.call_args_list[0][1]['headers']['Authorization'], 'Bearer tok_test')
            self.assertIn('/health?wakeup=true', patched_get.call_args_list[1][0][0])

    def test_whapi_reintenta_newsletters_si_health_wakeup_despierta_a_auth(self):
        resp_401 = MagicMock()
        resp_401.status_code = 401
        resp_401.text = '{"error":{"code":401,"message":"Internal Error"}}'

        resp_health_auth = MagicMock()
        resp_health_auth.status_code = 200
        resp_health_auth.text = '{"status":{"text":"AUTH"}}'
        resp_health_auth.json.return_value = {'status': {'text': 'AUTH'}}

        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.text = '{"newsletters":[{"id":"120363888@newsletter","name":"CB Cártama","role":"owner"}]}'
        resp_ok.json.return_value = {'newsletters': [{'id': '120363888@newsletter', 'name': 'CB Cártama', 'role': 'owner'}]}

        with patch('requests.get', side_effect=[resp_401, resp_health_auth, resp_ok]):
            canales, err = start._obtener_canales_whapi('tok_test')
            self.assertIsNone(err)
            self.assertEqual(len(canales), 1)
            self.assertEqual(canales[0]['id'], '120363888@newsletter')

    def test_publicar_tiktok_exige_video_generado_previamente(self):
        start.app.config['TESTING'] = True
        client = start.app.test_client()
        with client.session_transaction() as sess:
            sess['logged_in'] = True
            sess['user'] = 'Admin'

        resp = client.post('/api/publicar_red', json={
            'red': 'tiktok',
            'texto': 'Resumen del partido',
            'url_imagen': 'https://redes.cbcartama.com/uploads/test.jpg',
            'url_video': ''
        })
        self.assertEqual(resp.status_code, 400)
        data = resp.get_json()
        self.assertFalse(data['success'])
        self.assertIn('Generar Vídeo', data['error'])

    def test_publicar_tiktok_con_video_envia_payload_a_make(self):
        start.app.config['TESTING'] = True
        client = start.app.test_client()
        with client.session_transaction() as sess:
            sess['logged_in'] = True
            sess['user'] = 'Admin'

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = 'Accepted'

        with patch.object(start, 'recuperar_archivo_persistente', return_value=True), \
             patch('requests.post', return_value=mock_resp) as patched_post:
            resp = client.post('/api/publicar_red', json={
                'red': 'tiktok',
                'texto': 'Gran victoria en Cártama',
                'url_imagen': 'https://redes.cbcartama.com/uploads/test.jpg',
                'url_video': 'https://redes.cbcartama.com/uploads/vid123.mp4'
            })
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertTrue(data['success'])
            payload = patched_post.call_args[1]['json']
            self.assertEqual(payload['red'], 'tiktok')
            self.assertEqual(payload['video'], 'https://redes.cbcartama.com/uploads/vid123.mp4')

    def test_upload_video_webm_se_convierte_a_mp4_h264(self):
        start.app.config['TESTING'] = True
        client = start.app.test_client()
        with client.session_transaction() as sess:
            sess['logged_in'] = True
            sess['user'] = 'Admin'

        fake_mp4 = b'\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom'
        with patch.object(start, '_convertir_video_a_mp4_h264', return_value=(fake_mp4, 'mp4', True)) as patched_conv, \
             patch.object(start, 'guardar_archivo_persistente', return_value=fake_mp4):
            resp = client.post(
                '/api/upload',
                data={'video': (io.BytesIO(b'\x1a\x45\xdf\xa3webmdata'), 'clip_tiktok.webm')},
                content_type='multipart/form-data'
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertTrue(patched_conv.called)
            self.assertTrue(data['filename'].endswith('.mp4'))

    def test_generador_video_tiktok_soporta_texto_entero_o_por_partes_y_vista_previa(self):
        html_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'templates', 'index.html'))
        with open(html_path, 'r', encoding='utf-8') as f:
            html = f.read()
        self.assertIn('id="tiktokModoTexto"', html)
        self.assertIn('id="tiktokVideoStatusBadge"', html)
        self.assertIn('id="tiktokOverlayMockup"', html)
        self.assertIn('function dividirTextoEnBloquesVideo', html)
        self.assertIn('function dibujarFotoAnimadaVertical', html)


if __name__ == '__main__':
    unittest.main()
