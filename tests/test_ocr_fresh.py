"""Verify OCR does not treat a previous page's raster as fresh output."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from pdfproof.ocr import inspect_ocr

SECRET = 'SYNTHETIC-OCR-PAGE-ID-6732'


class TestFreshOCRRaster(unittest.TestCase):
    def run_control(self, renderer_writes_second, renderer='renderer'):
        rendered = []
        recognized = []

        def run(command, **kwargs):
            if command[0] == 'renderer' or command[1:3] == ['-m', 'pdfproof.ocr_render']:
                if command[0] == 'renderer':
                    page = int(command[command.index('-f') + 1])
                    image = Path(command[-1] + '.pgm')
                else:
                    page = int(command[-2])
                    image = Path(command[-1])
                rendered.append(page)
                if page == 1 or renderer_writes_second:
                    pixel = b'\x00' if page == 1 else b'\xff'
                    image.write_bytes(b'P5\n1 1\n255\n' + pixel)
                return subprocess.CompletedProcess(command, 0)
            image = Path(command[1]).read_bytes()
            recognized.append(image[-1:])
            if image.endswith(b'\x00'):
                kwargs['stdout'].write(SECRET.encode())
            return subprocess.CompletedProcess(command, 0)

        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / 'synthetic.pdf'
            source.write_bytes(b'synthetic source; external renderer is mocked')
            original = source.read_bytes()
            with patch('pdfproof.ocr.subprocess.run', side_effect=run):
                stage, findings = inspect_ocr(source, 2, [SECRET], 'exact',
                                              'ocr', renderer=renderer)
            self.assertEqual(source.read_bytes(), original)
        self.assertEqual(rendered, [1, 2])
        self.assertNotIn(SECRET, json.dumps([stage, findings]))
        return stage, findings, recognized

    def test_success_without_new_output_fails_and_keeps_first_page_finding(self):
        stage, findings, recognized = self.run_control(False)
        self.assertEqual(stage, {'status': 'failed', 'reason': 'ocr_render_failed',
                                 'pages_inspected': 1})
        self.assertEqual(recognized, [b'\x00'])
        self.assertEqual([f['page'] for f in findings], [1])

    def test_builtin_renderer_success_without_output_also_fails(self):
        stage, findings, recognized = self.run_control(False, renderer=None)
        self.assertEqual(stage, {'status': 'failed', 'reason': 'ocr_render_failed',
                                 'pages_inspected': 1})
        self.assertEqual(recognized, [b'\x00'])
        self.assertEqual([f['page'] for f in findings], [1])

    def test_two_fresh_rasters_still_scan_distinct_pages(self):
        stage, findings, recognized = self.run_control(True)
        self.assertEqual(stage, {'status': 'partial', 'reason': 'rendered_pages_ocr_only',
                                 'pages_inspected': 2})
        self.assertEqual(recognized, [b'\x00', b'\xff'])
        self.assertEqual([f['page'] for f in findings], [1])


if __name__ == '__main__':
    unittest.main()
