"""Resume / portfolio upload formats: documents (PDF, Word, ODT, RTF, TXT) and slides (PPT, PPTX, ODP)."""
import io
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile

from .helpers import MINIMAL_PDF, BaseTestCase


def _zip(entries):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as zf:
        for name, data, comp in entries:
            zf.writestr(zipfile.ZipInfo(name), data, compress_type=comp)
    return b.getvalue()


def _odf(kind):
    return _zip([("mimetype", f"application/vnd.oasis.opendocument.{kind}", zipfile.ZIP_STORED),
                 ("content.xml", "<office:document-content/>", zipfile.ZIP_DEFLATED)])


def _ooxml(part, main):
    types = ('<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             f'<Override PartName="/{part}" ContentType="{main}"/></Types>')
    return _zip([("[Content_Types].xml", types, zipfile.ZIP_DEFLATED), (part, "<x/>", zipfile.ZIP_DEFLATED)])


OLE = bytes.fromhex("D0CF11E0A1B11AE1") + b"\x00" * 4088  # Office 97-2003 container (.doc / .ppt)
PPTX = _ooxml("ppt/presentation.xml", "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml")
DOCX = _ooxml("word/document.xml", "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml")

ACCEPTED = {
    "resume.pdf": (MINIMAL_PDF, "application/pdf"),
    "resume.doc": (OLE, "application/msword"),
    "resume.docx": (DOCX, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "resume.odt": (_odf("text"), "application/vnd.oasis.opendocument.text"),
    "resume.rtf": (b"{\\rtf1\\ansi Asha Kumar}", "text/rtf"),
    "resume.txt": (b"Asha Kumar\nPython, SQL, Django\n", "text/plain"),
    "portfolio.ppt": (OLE, "application/vnd.ms-powerpoint"),
    "portfolio.pptx": (PPTX, "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    "portfolio.odp": (_odf("presentation"), "application/vnd.oasis.opendocument.presentation"),
}


class ResumeFormatTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.student = self.make_student()
        self.login(self.student)

    def upload(self, name, data, browser_type="application/octet-stream"):
        f = SimpleUploadedFile(name, data, content_type=browser_type)
        return self.client.post(self.url("/student/resumes/"), {"title": name, "file": f}, format="multipart")

    def test_every_supported_format_is_accepted_and_typed_from_its_contents(self):
        from students.models import Resume
        for name, (data, expected) in ACCEPTED.items():
            with self.subTest(name=name):
                Resume.objects.all().delete()  # 5-resume limit
                r = self.upload(name, data, browser_type="application/pdf")  # browser's claim is ignored
                self.assertEqual(r.status_code, 201, (name, r.content))
                self.assertEqual(Resume.objects.get().content_type, expected)

    def test_disguised_and_unsupported_files_are_rejected(self):
        cases = {
            "page.txt": b"<html><body><script>alert(1)</script></body></html>",  # HTML posing as text
            "slides.pptx": MINIMAL_PDF,                     # extension doesn't match contents
            "deck.ppt": b"MZ\x90\x00" + b"\x00" * 200,      # Windows program renamed
            "resume.odt": _odf("presentation"),             # ODP renamed to ODT
            "archive.zip": _zip([("a.txt", "x", zipfile.ZIP_DEFLATED)]),
            "empty.txt": b"",
        }
        for name, data in cases.items():
            with self.subTest(name=name):
                r = self.upload(name, data)
                self.assertEqual(r.status_code, 400, (name, r.content))
                self.assertIn("file", r.json())

    def test_only_pdf_opens_inline(self):
        from students.models import Resume
        self.assertEqual(self.upload("portfolio.pptx", PPTX).status_code, 201)
        resume = Resume.objects.get()
        r = self.client.get(self.url(f"/resumes/{resume.pk}/download/?inline=1"))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r["Content-Disposition"].startswith("attachment"))
        self.assertEqual(r["Content-Type"], "application/vnd.openxmlformats-officedocument.presentationml.presentation")
