import io
import unittest
import zipfile

from assistant.server import DOCUMENT_EXTENSIONS, DOCUMENT_EXTRACTION_EXTENSIONS, extract_document_text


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

    def test_pptx_slide_text_is_extracted_and_supported_for_chat(self):
        slide = ('<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                 '<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>RA7IM slide</a:t></a:r></a:p>'
                 '<a:p><a:r><a:t>second line</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>')
        data = self._archive({'ppt/slides/slide1.xml': slide})
        self.assertEqual(
            extract_document_text(data, '.pptx'),
            '[الشريحة 1]\nRA7IM slide\nsecond line'
        )
        self.assertIn('.pptx', DOCUMENT_EXTENSIONS)

    def test_opendocument_text_spreadsheet_and_presentation_are_extracted(self):
        text_xml = ('<office:document-content xmlns:office="urn:office" xmlns:text="urn:text">'
                    '<office:body><office:text><text:h>عنوان</text:h><text:p>محتوى المستند</text:p>'
                    '</office:text></office:body></office:document-content>')
        sheet_xml = ('<office:document-content xmlns:office="urn:office" xmlns:table="urn:table" '
                     'xmlns:text="urn:text"><office:body><office:spreadsheet><table:table>'
                     '<table:table-row><table:table-cell><text:p>اسم</text:p></table:table-cell>'
                     '<table:table-cell><text:p>قيمة</text:p></table:table-cell></table:table-row>'
                     '</table:table></office:spreadsheet></office:body></office:document-content>')
        presentation_xml = ('<office:document-content xmlns:office="urn:office" xmlns:draw="urn:draw" '
                            'xmlns:text="urn:text"><office:body><office:presentation>'
                            '<draw:page><text:p>شريحة أولى</text:p></draw:page>'
                            '</office:presentation></office:body></office:document-content>')
        self.assertIn('محتوى المستند', extract_document_text(self._archive({'content.xml': text_xml}), '.odt'))
        self.assertIn('اسم\tقيمة', extract_document_text(self._archive({'content.xml': sheet_xml}), '.ods'))
        self.assertIn('شريحة أولى', extract_document_text(self._archive({'content.xml': presentation_xml}), '.odp'))
        for extension in ('.odt', '.ods', '.odp'):
            self.assertIn(extension, DOCUMENT_EXTENSIONS)
            self.assertIn(extension, DOCUMENT_EXTRACTION_EXTENSIONS)

    def test_plain_utf8_text_remains_supported(self):
        self.assertEqual(extract_document_text('مرحبا RA7IM'.encode('utf-8'), '.txt'), 'مرحبا RA7IM')

    def test_invalid_office_archive_is_rejected(self):
        with self.assertRaises(ValueError):
            extract_document_text(b'not a zip file', '.docx')


if __name__ == '__main__':
    unittest.main()
