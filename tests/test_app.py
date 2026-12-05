import io
import os
import sys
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
    def test_vertical_3_4_se_encuadra_a_ratio_instagram_sin_recortar(self):
        raw = _make_image_bytes(896, 1200, 'JPEG')
        out = start.optimizar_imagen(raw)
        with Image.open(io.BytesIO(out)) as im:
            self.assertEqual(im.format, 'JPEG')
            ratio = im.width / im.height
            self.assertGreaterEqual(ratio, 0.80)
            self.assertLessEqual(ratio, 1.91)
            self.assertEqual(im.height, 1200)

    def test_panoramica_ancha_se_encuadra_a_ratio_instagram(self):
        raw = _make_image_bytes(1600, 600, 'PNG')
        out = start.optimizar_imagen(raw)
        with Image.open(io.BytesIO(out)) as im:
            self.assertEqual(im.format, 'JPEG')
            ratio = im.width / im.height
            self.assertGreaterEqual(ratio, 0.80)
            self.assertLessEqual(ratio, 1.91)

    def test_cuadrada_mantiene_dimensiones(self):
        raw = _make_image_bytes(1080, 1080, 'JPEG')
        out = start.optimizar_imagen(raw)
        with Image.open(io.BytesIO(out)) as im:
            self.assertEqual(im.size, (1080, 1080))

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


if __name__ == '__main__':
    unittest.main()
