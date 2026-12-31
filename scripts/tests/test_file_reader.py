"""Synthetic in-memory attachments only. No network or source files."""
from email.message import EmailMessage
import io
import json
import unittest
from unittest.mock import patch
import zipfile

from file_reader import MAX_BYTES, pack, read_file


def office(parts):
    output = io.BytesIO()
    with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for key, data in parts.items():
            z.writestr(key,data)
    return output.getvalue()


def mail():
    msg = EmailMessage()
    msg['From']='Header Identity <alice@example.invalid>'
    msg['To']='Internal List <list@example.invalid>'
    msg['Subject']='Private headline'
    return msg


def text(result):
    return '\n'.join(e['text'] for e in result['excerpts'])


class Files(unittest.TestCase):
    def test_plain_body_no_headers_quotes_signature_or_related_downloads(self):
        msg = mail()
        msg.set_content('Dear Reviewer,\nRoot cause: stale quote.\nContact b@example.invalid.\n'
                        '修复：刷新报价。\nRegards,\nSender Name\n> Earlier detail.')
        msg.add_alternative('<p>Unneeded alternate</p>',subtype='html')
        msg.add_attachment('Nested content',filename='nested.txt')
        with patch('builtins.open',side_effect=AssertionError('file operation')), \
                patch('socket.socket',side_effect=AssertionError('network operation')):
            result = read_file('ticket.EML',msg.as_bytes())
        self.assertEqual(result['status'],'partial')
        self.assertEqual(text(result),'Root cause: stale quote.\n修复：刷新报价。')
        self.assertEqual([e['location'] for e in result['excerpts']],['Body line 2','Body line 4'])
        self.assertNotIn('example.invalid',str(result))

    def test_html_only_email_keeps_visible_message_not_assets_or_history(self):
        msg=mail()
        msg.set_content('<html><head><title>Header</title><style>body{}</style></head><body>'
                        '<p>Totals &amp; currencies match.</p><script>active()</script>'
                        '<img src="https://example.invalid/pixel" alt="tracking">'
                        '<p hidden>internal</p><div style="display: none">hidden</div>'
                        '<p><a href="https://example.invalid">External asset</a></p>'
                        '<div>验证：已核对</div><div class="gmail_signature">Signature</div>'
                        '<blockquote>Original</blockquote></body></html>',subtype='html')
        with patch('socket.socket',side_effect=AssertionError):
            out=read_file('email',msg.as_bytes(),'message/rfc822')
        self.assertEqual(text(out),'Totals & currencies match.\n验证：已核对')
        self.assertTrue(all(e['location'].startswith('HTML body line ') for e in out['excerpts']))

    def test_forwarded_and_nested_message_excluded(self):
        for marker in ['> reply','On Monday, a support agent wrote:', '发件人：示例',
                       '-----Original Message-----','-- ', 'Sent from my phone']:
            msg = mail()
            msg.set_content('New observation.\n'+marker+'\nEarlier response.')
            sub = mail()
            sub.set_content('Attached answer')
            msg.add_attachment(sub)
            self.assertEqual(text(read_file('ticket.eml',msg.as_bytes())),'New observation.')

    def test_nested_only_no_quoted_history_fallback(self):
        msg = mail()
        sub=mail()
        sub.set_content('Nested text')
        msg.add_attachment(sub)
        self.assertEqual(read_file('ticket.eml',msg.as_bytes())['status'],'empty')
        self.assertEqual(read_file('bad.eml',b'text without email headers')['status'],'unavailable')

    def test_text_line_locators_and_bom(self):
        for name in ['report.txt','report.log','note.md']:
            data = '\ufeffFirst\r\n\r\n中文  数据'.encode()
            out=read_file(name,data)
            self.assertEqual(out['status'],'read')
            self.assertEqual(out['excerpts'],[dict(location='Line 1',text='First'),
                                               dict(location='Line 3',text='中文 数据')])
        self.assertEqual(text(read_file('note.txt','检查成本'.encode('utf-16'))),'检查成本')

    def test_privacy_gate_applies_to_locations_and_content_before_truncation(self):
        bad = ['User <test@example.invalid>','token: demo','apiKey=demo','https://example.invalid',
               'jdbc:demo','passcode: demo','电话: +111 234 567 890','[external](local/path)',
               'SELECT amount FROM price_history;', '=2+2','<script>demo</script>',
               'a'*450+' user@example.invalid', '密码：示例','https：／／example.invalid']
        out = pack('pdf', [('Page 1',v) for v in bad] +
                    [('a@example.invalid','private locator'), ('Page 2','  Original    wording ')])
        self.assertEqual(out['status'],'partial')
        self.assertEqual(out['excerpts'],[dict(location='Page 2',text='Original wording')])
        denied=pack('image',[('Image OCR · L1','credential: mock')])
        self.assertEqual(denied['status'],'restricted')
        self.assertNotIn('mock',str(denied))

    def test_multiline_secrets_and_sql(self):
        sample=b'Password:\nexample-value\nSELECT\nname, amount\nFROM reports;\n-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----\nClean evidence'
        self.assertEqual(text(read_file('report.log',sample)),'Clean evidence')

    def test_limited_and_lazy_excerpts(self):
        out=pack('image',(('Image OCR · L'+str(i),f'Component {i}') for i in range(1000)))
        self.assertEqual(len(out['excerpts']),40)
        self.assertEqual(out['status'],'partial')
        long=read_file('test.txt',('long message '*100+'\n').encode()*100)
        self.assertLessEqual(sum(len(x['text']) for x in long['excerpts']),4000)
        self.assertTrue(all(len(x['text'])<=420 for x in long['excerpts']))
        self.assertTrue(all(set(x)=={'text','location'} for x in long['excerpts']))

    def test_csv_tsv_row_numbers_and_filtered_columns(self):
        for ext, separator in [('csv',','),('tsv','\t')]:
            rows=[['SKU','Price','Password'],['C-018','21.30','short value'],['C-024','=2+2','another value']]
            out=read_file('cost.'+ext,'\n'.join(separator.join(r) for r in rows).encode())
            self.assertEqual(out['status'],'partial')
            self.assertEqual(out['excerpts'][0],dict(location='Row 2',text='C1: C-018 | C2: 21.30'))
            self.assertEqual(out['excerpts'][1],dict(location='Row 3',text='C1: C-024'))
            self.assertNotIn('value',text(out))

    def test_json_paths_and_sensitive_subtrees(self):
        raw=json.dumps(dict(items=[dict(label='Compare parent',amount=35)],headers={'From':'Omitted'},
                            client_secret={'value':'Omitted'},contact='alice@example.invalid')).encode()
        result=read_file('data.json',raw)
        self.assertEqual(result['status'],'partial')
        self.assertEqual(result['excerpts'],[dict(location='JSON $.items[0].label',text='Compare parent'),
                                              dict(location='JSON $.items[0].amount',text='35')])
        self.assertNotIn('Omitted',str(result))

    def test_docx_page_markers_hidden_fields_headers_and_external_references(self):
        xml = '''<w:document xmlns:w="urn:word"><w:body>
            <w:p><w:r><w:t>Check the </w:t></w:r><w:r><w:t>release.</w:t>
                <w:br w:type="page"/><w:t>Verify.</w:t></w:r></w:p>
            <w:p><w:r><w:rPr><w:vanish/></w:rPr><w:t>Hidden</w:t></w:r>
                <w:hyperlink><w:r><w:t>Link</w:t></w:r></w:hyperlink></w:p>
            <w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>Formula</w:instrText></w:r>
                <w:r><w:t>Cached</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>
            </w:body></w:document>'''
        data=office({'word/document.xml':xml,'word/header1.xml':'<header>Author</header>',
                     'word/_rels/document.xml.rels':'<Link Target="https://example.invalid"/>'})
        out=read_file('incident.docx',data)
        self.assertEqual(text(out),'Check the release.\nVerify.')
        self.assertEqual(out['excerpts'][1]['location'],'Page 2 · paragraph 1')

    def test_xlsx_shared_inline_and_numbers_ignore_hidden_sheets_formulas_and_caches(self):
        data=office({
            'xl/workbook.xml': '<workbook xmlns:r="urn:r"><sheets><sheet name="Ignored" r:id="a" state="hidden"/>'
                               '<sheet name="Report" r:id="b"/><sheet r:id="c"/></sheets></workbook>',
            'xl/_rels/workbook.xml.rels':'<Relationships><Relationship Id="a" Target="worksheets/sheet1.xml"/>'
                              '<Relationship Id="b" Target="/xl/worksheets/sheet4.xml"/>'
                              '<Relationship Id="c" TargetMode="External" Target="https://example.invalid"/></Relationships>',
            'xl/sharedStrings.xml':'<sst><si><t>Component</t></si></sst>',
            'xl/worksheets/sheet1.xml':'<worksheet><row><c r="A1"><v>Hidden sheet</v></c></row></worksheet>',
            'xl/worksheets/sheet4.xml':'''<worksheet><cols><col min="5" max="5" hidden="1"/></cols><sheetData>
               <row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="inlineStr"><is><t>Parent cost</t></is></c></row>
               <row r="2"><c r="B2"><v>17.50</v></c><c r="C2"><f>SUM(A1)</f><v>998</v></c>
                  <c r="D2"><f t="shared"/><v>999</v></c><c r="E2"><v>Hidden</v></c></row>
               <row hidden="1"><c r="A3"><v>Hidden row</v></c></row></sheetData></worksheet>'''})
        result=read_file('book.xlsx',data)
        self.assertEqual(result['status'],'partial')
        self.assertEqual(text(result),'Component\nParent cost\n17.50')
        self.assertEqual(result['excerpts'][-1]['location'],'Sheet 2 · B2')

    def test_pptx_respects_slide_order_and_omits_notes_and_hidden_slides(self):
        slide = '<sld><sp><p><r><t>{}</t></r></p></sp></sld>'
        data=office({'ppt/presentation.xml':'<presentation xmlns:r="urn:r"><sldId r:id="x"/><sldId r:id="y"/></presentation>',
                     'ppt/_rels/presentation.xml.rels':'<Relationships><Relationship Id="x" Target="slides/slide2.xml"/>'
                                '<Relationship Id="y" Target="slides/slide1.xml"/></Relationships>',
                     'ppt/slides/slide2.xml':slide.format('Outcome'),
                     'ppt/slides/slide1.xml':slide.format('Hidden').replace('<sld>','<sld show="0">'),
                     'ppt/notesSlides/notesSlide2.xml':slide.format('Speaker notes')})
        out=read_file('data.pptx',data)
        self.assertEqual(out['excerpts'],[dict(location='Slide 1 · paragraph 1',text='Outcome')])

    def test_bounds_corruption_and_unsupported_types(self):
        for name,content,status in [
            ('test.exe',b'MZ','unsupported'),('test.eml',b'', 'empty'),('a.md',b'a'*(MAX_BYTES+1),'skipped'),
            ('test.csv',b'bad\x00input','unavailable'),('report.json',b'{bad', 'unavailable'),
            ('test.docx',b'not an archive','unavailable'),('unknown.xlsm',b'macro','unsupported'),
            ('large.eml',b'Subject: hello\n\n'+b'--mime\n'*257,'skipped'),
            ('large.json',b'['*16000+b']'*16000,'skipped')]:
            with self.subTest(name=name):
                result=read_file(name,content)
                self.assertEqual(set(result),{'kind','status','reason','excerpts'})
                self.assertEqual(result['status'],status)
                self.assertFalse(result['excerpts'])

    def test_oo_xml_rejects_active_or_excessive_content(self):
        for entry,payload,status in [
            ('word/vbaProject.bin',b'asset','restricted'),
            ('[Content_Types].xml',b'<Types>macroEnabled</Types>','restricted'),
            ('word/document.xml',b'<!DOCTYPE doc><doc/>','restricted'),
            ('word/document.xml',b'<r>'*67+b'</r>'*67,'skipped'),
            ('word/document.xml',b'x'*(3*1024*1024+1),'skipped'),
            ('word/document.xml',b'<broken>','unavailable')]:
            with self.subTest(entry=entry,status=status):
                result=read_file('file.docx',office({entry:payload}))
                self.assertEqual(result['status'],status)
                self.assertFalse(result['excerpts'])
