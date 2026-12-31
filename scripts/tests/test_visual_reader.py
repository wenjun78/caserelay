"""Offline reader tests. Fixtures and simulated OCR outputs contain no real data."""
import time
import unittest
from unittest.mock import patch

import visual_reader as vr

PDF = b'%PDF-1.4\n'
RASTER = b'P5\n2 2\n255\n' + b'\xff' * 4
LANGS = b'Available languages:\nchi_sim\neng\nchi_tra\nosd\n'


def metadata(n=1):
    return f'Pages: {n}\nEncrypted: no\n'.encode()


class VisualReaderTests(unittest.TestCase):
    @patch.object(vr, '_run')
    def test_unsupported_empty_and_input_caps(self, run):
        self.assertEqual(vr.read_file('note.svg', b'<svg/>')['status'], 'unsupported')
        self.assertEqual(vr.read_file('page.png', b'')['status'], 'empty')
        self.assertEqual(vr.read_file('page.pdf', b'not a PDF')['status'], 'skipped')
        self.assertEqual(vr.read_file('page.png', b'x'*(vr.MAX_BYTES+1))['status'], 'skipped')
        run.assert_not_called()

    @patch.object(vr, '_run')
    def test_image_locator_language_choice_and_privacy(self, run):
        run.side_effect = [b'0'+RASTER, LANGS, '组件缺失\nsomeone@example.invalid\nCompare totals'.encode()]
        result = vr.read_file('internal-name', b'bytes', 'image/png')
        self.assertEqual((result['kind'], result['status']), ('image', 'partial'))
        self.assertEqual([r['text'] for r in result['excerpts']], ['组件缺失', 'Compare totals'])
        self.assertNotIn('example.invalid', str(result))
        self.assertIn('eng+chi_sim+chi_tra', run.call_args.args[1])
        self.assertIn('L3', result['excerpts'][-1]['location'])
        for call in run.call_args_list:
            self.assertNotIn('internal-name', str(call.args[1]))

    @patch.object(vr, '_run')
    def test_only_first_frame_is_read(self, run):
        run.side_effect = [b'1'+RASTER, b'eng\n', b'First frame']
        result = vr.read_file('scan.TIFF', b'bytes')
        self.assertEqual(result['status'], 'partial')
        self.assertIn('first', result['reason'])

    @patch.object(vr, '_run')
    def test_no_usable_language_or_oversized_raster(self, run):
        run.side_effect = [b'0'+RASTER, b'osd\n']
        self.assertEqual(vr.read_file('img.webp', b'bytes')['status'], 'needs_ocr')
        run.side_effect = [b'0P5\n16000 12000\n255\n', LANGS]
        self.assertEqual(vr.read_file('img.bmp', b'bytes')['status'], 'skipped')

    @patch.object(vr.shutil, 'which', return_value=None)
    def test_missing_local_poppler(self, which):
        self.assertEqual(vr.read_file('a.pdf', PDF)['status'], 'needs_pdf')
        which.assert_called_once_with('pdfinfo')

    @patch.object(vr, '_run')
    def test_pdf_metadata_checked_before_text_extraction(self, run):
        run.return_value = b'Pages: 2\nEncrypted: yes (print:no)\n'
        self.assertEqual(vr.read_file('report.pdf', PDF)['status'], 'restricted')
        self.assertEqual(run.call_count, 1)

    @patch.object(vr, '_run')
    def test_page_labels_and_ocr_fallback(self, run):
        run.side_effect = [metadata(3), b'Quote history\f\fCost overview\f', LANGS, RASTER, b'Scanned total']
        output = vr.read_file('history', PDF, 'application/pdf; version=1.4')
        self.assertEqual(output['status'], 'read')
        self.assertEqual([x['text'] for x in output['excerpts']], ['Quote history','Scanned total','Cost overview'])
        self.assertIn('Page 2 OCR', output['excerpts'][1]['location'])
        self.assertIn('Page 3', output['excerpts'][2]['location'])
        render = run.call_args_list[3].args
        self.assertEqual(render[0], 'pdftoppm')
        self.assertEqual(render[1][:4], ['-f', '2', '-l', '2'])
        self.assertEqual(render[2], PDF)

    @patch.object(vr, '_run')
    def test_scan_unavailable_preserves_other_pages(self, run):
        missing = vr._Stop('needs_ocr', 'Tesseract is unavailable.')
        run.side_effect = [metadata(2), b'\fCost history\f', missing]
        result = vr.read_file('file.pdf', PDF)
        self.assertEqual(result['status'], 'partial')
        self.assertIn('Tesseract', result['reason'])
        self.assertEqual(result['excerpts'][0]['text'], 'Cost history')
        run.side_effect = [metadata(), b'\f', missing]
        self.assertEqual(vr.read_file('file.pdf', PDF)['status'], 'needs_ocr')

    @patch.object(vr, '_run')
    def test_caps_pdf_pages_and_number_of_renders(self, run):
        run.side_effect = [metadata(100), b'\f' * vr.MAX_PAGES, LANGS] + [RASTER,b'Scanned'] * vr.MAX_SCANS
        output = vr.read_file('many.pdf', PDF)
        self.assertEqual(output['status'], 'partial')
        self.assertEqual(len(output['excerpts']), vr.MAX_SCANS)
        self.assertEqual(run.call_args_list[1].args[1][3], str(vr.MAX_PAGES))

    @patch.object(vr, '_run', side_effect=OSError('local path hidden'))
    def test_local_failure_does_not_expose_details(self, run):
        output = vr.read_file('file.jpg', b'bytes')
        self.assertEqual(output['status'], 'unavailable')
        self.assertNotIn('local path', str(output))

    def test_converter_time_and_output_budgets(self):
        with self.assertRaises(vr._Stop) as expired:
            vr._run('python', [], b'', 10, time.monotonic()-1)
        self.assertIn('time limit', expired.exception.reason)
        with self.assertRaises(vr._Stop) as limited:
            vr._run('python', ['-I', '-c', 'print("A"*100)'], b'', 16, time.monotonic()+5)
        self.assertIn('output limit', limited.exception.reason)
