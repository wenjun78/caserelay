"""Offline, best-effort reading of already authorized attachment bytes.

Optional tools on the approved computer:
* Images: Pillow installed for this Python, Tesseract on PATH, one or more
  of eng, chi_sim, chi_tra. Only the first frame is read.
* PDF: Poppler pdfinfo + pdftotext. Image-only pages additionally use
  pdftoppm and Tesseract. Encrypted files are not processed.

No filename is passed to a tool. Inputs, rasterized pages and tool responses
travel through pipes. Do not use OCR as approval evidence without checking
the original. Limits bound input, raster dimensions, time and returned bytes,
not all native parser memory. Keep local document tools patched and isolated.
"""
import io
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 16_000_000
MAX_EDGE = 8192
MAX_PAGES = 8
MAX_SCANS = 3
RENDER_EDGE = 2000
MAX_SECONDS = 35
CALL_SECONDS = 12
EXTENSIONS = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tif', '.tiff', '.gif'}
MIMES = {'image/' + x for x in ('png', 'jpeg', 'jpg', 'webp', 'bmp', 'tiff', 'gif')}


class _Stop(Exception):
    def __init__(self, status, reason):
        self.status, self.reason = status, reason


def _decode():
    """Isolated Pillow worker. Never let an image select a non-raster plugin."""
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return 20
    try:
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            return 21
        formats = ['PNG', 'JPEG', 'WEBP', 'BMP', 'TIFF', 'GIF']
        with Image.open(io.BytesIO(raw), formats=formats) as source:
            w, h = source.size
            if w*h > MAX_PIXELS or max(w, h) > MAX_EDGE or min(w, h) < 1:
                return 21
            multi = bool(getattr(source, 'is_animated', False))
            frame = ImageOps.exif_transpose(source)
            if 'A' in frame.getbands() or 'transparency' in frame.info:
                rgba = frame.convert('RGBA')
                frame = Image.new('L', rgba.size, 255)
                frame.paste(rgba.convert('L'), mask=rgba.getchannel('A'))
            w, h = frame.size
            sys.stdout.buffer.write(b'1' if multi else b'0')
            sys.stdout.buffer.write(f'P5\n{w} {h}\n255\n'.encode() + frame.convert('L').tobytes())
        return 0
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        return 22


def _run(tool, args, data, limit, deadline):
    """Drain stdout concurrently with stdin, stopping at a fixed output budget."""
    executable = sys.executable if tool == 'python' else shutil.which(tool)
    if not executable:
        if tool in ('tesseract', 'pdftoppm'):
            raise _Stop('needs_ocr', 'Local OCR needs Tesseract and, for scans, pdftoppm.')
        raise _Stop('needs_pdf', 'Install local Poppler pdfinfo and pdftotext to read PDFs.')
    remaining = min(CALL_SECONDS, deadline - time.monotonic())
    if remaining <= 0:
        raise _Stop('skipped', 'Local reading reached its time limit.')
    env = dict(os.environ, LC_ALL='C', OMP_THREAD_LIMIT='1')
    result = []
    with subprocess.Popen([executable, *args], shell=False, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env) as proc:
        def feed():
            try:
                with proc.stdin:
                    proc.stdin.write(data)
            except OSError:
                pass

        def collect():
            output = proc.stdout.read(limit + 1)
            result.append(output)
            if len(output) > limit:
                proc.kill()

        workers = [threading.Thread(target=fn, daemon=True) for fn in (feed, collect)]
        for worker in workers:
            worker.start()
        try:
            proc.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            proc.kill()
            raise _Stop('skipped', 'Local reading reached its time limit.')
        finally:
            for worker in workers:
                worker.join()
        if not result or len(result[0]) > limit:
            raise _Stop('skipped', 'Local conversion exceeded the output limit.')
        if proc.returncode:
            if tool == 'python' and proc.returncode == 20:
                raise _Stop('needs_ocr', 'Install local Pillow for image OCR.')
            if tool == 'python' and proc.returncode == 21:
                raise _Stop('skipped', 'Image exceeds the pixel or edge limit.')
            if tool == 'pdfinfo':
                raise _Stop('restricted', 'PDF cannot be opened locally. It may be protected or damaged.')
            raise _Stop('skipped', 'The local reader could not process this content.')
    return result[0]


def _languages(deadline):
    text = _run('tesseract', ['--list-langs'], b'', 16_384, deadline).decode('utf-8', 'replace')
    available = set(text.splitlines())
    langs = '+'.join(l for l in ('eng', 'chi_sim', 'chi_tra') if l in available)
    if not langs:
        raise _Stop('needs_ocr', 'Install a Tesseract language pack: eng, chi_sim or chi_tra.')
    return langs


def _ocr(pgm, langs, deadline):
    header = re.match(rb'P5\s+(\d{1,5})\s+(\d{1,5})\s+255\s', pgm)
    if not header:
        raise _Stop('skipped', 'Invalid raster returned by the local reader.')
    w, h = map(int, header.groups())
    if min(w, h) < 1 or w*h > MAX_PIXELS or max(w, h) > MAX_EDGE or len(pgm) != header.end() + w*h:
        raise _Stop('skipped', 'Raster size is outside the local limits.')
    args = ['stdin', 'stdout', '-l', langs, '--psm', '6']
    return _run('tesseract', args, pgm, 256*1024, deadline).decode('utf-8', 'replace')


def _lines(text, location):
    for n, line in enumerate(io.StringIO(text, newline=None), 1):
        line = line.rstrip('\n')
        if line.strip() and len(line) <= 4096:
            yield f'{location} · L{n}', line


def _image(data, deadline):
    from file_reader import pack
    frame = _run('python', ['-I', '-B', str(Path(__file__).resolve()), '--decode'],
                 data, MAX_PIXELS + 64, deadline)
    languages = _languages(deadline)
    text = _ocr(frame[1:], languages, deadline)
    partial = frame[:1] == b'1' or any(len(line) > 4096 for line in text.splitlines())
    output = pack('image', _lines(text, f'Image OCR ({languages})'), partial=partial)
    if frame[:1] == b'1' and output['status'] == 'partial':
        output['reason'] = 'Only the first image frame was read.'
    return output


def _pdf(data, deadline):
    from file_reader import pack
    meta = _run('pdfinfo', ['-'], data, 64*1024, deadline)
    pages = re.findall(rb'(?m)^Pages:\s*(\d{1,9})\s*$', meta)
    encrypted = re.findall(rb'(?m)^Encrypted:\s*(\w+)', meta)
    if encrypted != [b'no']:
        raise _Stop('restricted', 'PDF encryption or access restrictions prevent reading.')
    if len(pages) != 1 or int(pages[0]) < 1:
        raise _Stop('skipped', 'Could not establish the PDF page count.')
    count = int(pages[0])
    limit = min(MAX_PAGES, count)
    args = ['-f', '1', '-l', str(limit), '-enc', 'UTF-8', '-layout', '-', '-']
    raw = _run('pdftotext', args, data, 1024*1024, deadline)
    blocks = raw.decode('utf-8', 'replace').split('\f')
    if blocks and not blocks[-1].strip():
        blocks.pop()
    partial = count > limit or len(blocks) != limit
    pairs, langs, failure, scans = [], None, None, 0
    for n in range(1, limit + 1):
        text = blocks[n-1] if n <= len(blocks) else ''
        label = f'Page {n}'
        if not text.strip():
            if scans >= MAX_SCANS or failure:
                partial = True
                continue
            scans += 1
            try:
                langs = langs or _languages(deadline)
                args = ['-f', str(n), '-l', str(n), '-singlefile', '-gray', '-scale-to', str(RENDER_EDGE), '-']
                pgm = _run('pdftoppm', args, data, (RENDER_EDGE+1)**2 + 64, deadline)
                text = _ocr(pgm, langs, deadline)
                label += f' OCR ({langs})'
            except _Stop as exc:
                failure, partial = exc, True
                continue
        if not text.strip() or any(len(line) > 4096 for line in text.splitlines()):
            partial = True
        for pair in _lines(text, label):
            if len(pairs) >= 4000:
                partial = True
                break
            pairs.append(pair)
        if len(pairs) >= 4000:
            break
    if failure and not pairs:
        raise failure
    output = pack('pdf', pairs, partial=partial)
    if failure and output['status'] == 'partial':
        output['reason'] = 'Some pages were omitted. ' + failure.reason
    return output


def read_file(name: str, data: bytes, mime: str = ''):
    """Return only screened, source-located excerpts. No network or saved originals."""
    ext = Path(name).suffix.lower()
    mime = (mime or '').partition(';')[0].strip().lower()
    kind = 'pdf' if ext == '.pdf' or mime == 'application/pdf' else 'image'
    try:
        if kind == 'image' and ext not in EXTENSIONS and mime not in MIMES:
            raise _Stop('unsupported', 'Choose a PDF or supported raster image.')
        if not isinstance(data, bytes) or len(data) > MAX_BYTES:
            raise _Stop('skipped', 'Reading is limited to 8 MiB per attachment.')
        if not data:
            raise _Stop('empty', 'The attachment is empty.')
        deadline = time.monotonic() + MAX_SECONDS
        if kind == 'pdf':
            if b'%PDF-' not in data[:1024]:
                raise _Stop('skipped', 'No PDF header found.')
            return _pdf(data, deadline)
        return _image(data, deadline)
    except _Stop as exc:
        return dict(kind=kind, status=exc.status, reason=exc.reason, excerpts=[])
    except OSError:
        return dict(kind=kind, status='unavailable', reason='The local reader could not start.', excerpts=[])


if __name__ == '__main__' and sys.argv[1:] == ['--decode']:
    sys.exit(_decode())
