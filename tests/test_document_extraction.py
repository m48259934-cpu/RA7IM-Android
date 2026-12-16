import io
import unittest
import zipfile

from assistant.server import extract_document_text


class DocumentExtractionTests(unittest.TestCase):
    def _archive(self, files):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name, value in files.items():
                archive.writestr(name, value)
        return stream.getvalue()

    def test_docx_paragraph_text_is_extracted(self):
        xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
               '<w:body><w:p><w:r><w:t>RA7IM document</w:t></w:r></w:p>'
               '<w:p><w:r><w:t>second paragraph</w:t></w:r></w:p></w:body></w:document>')
        data = self._archive({'word/document.xml': xml})
        self.assertEqual(extract_document_text(data, '.docx'), 'RA7IM document\nsecond paragraph')

    def test_xlsx_shared_and_inline_strings_are_extracted(self):
        shared = ('<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                  '<si><t>Project</t></si><si><t>Status</t></si></sst>')
        sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                 '<row><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
                 '<row><c r="A2" t="inlineStr"><is><t>RA7IM</t></is></c><c r="B2"><v>1</v></c></row>'
                 '</sheetData></worksheet>')
        data = self._archive({'xl/sharedStrings.xml': shared, 'xl/worksheets/sheet1.xml': sheet})
        text = extract_document_text(data, '.xlsx')
        self.assertIn('Project\tStatus', text)
        self.assertIn('RA7IM\t1', text)

    def test_plain_utf8_text_remains_supported(self):
        self.assertEqual(extract_document_text('مرحبا RA7IM'.encode('utf-8'), '.txt'), 'مرحبا RA7IM')

    def test_invalid_office_archive_is_rejected(self):
        with self.assertRaises(ValueError):
            extract_document_text(b'not a zip file', '.docx')


if __name__ == '__main__':
    unittest.main()
