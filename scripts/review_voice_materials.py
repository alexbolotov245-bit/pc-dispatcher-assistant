"""Extract relevant text from the supplied course materials."""
from pathlib import Path
from html.parser import HTMLParser
import re
from pypdf import PdfReader
from docx import Document

root = Path.home() / "Downloads"
pattern = re.compile(r"перебив|barge|interrupt|streaming|стриминг|realtime|real.time|vosk|whisper|piper|speechkit|tts|stt|webrtc|silero|модел", re.I)
pdf = PdfReader(root / "Занятие_8_Голосовые_AI_агенты_v5.pdf")
for i, page in enumerate(pdf.pages):
    text = page.extract_text() or ""
    if pattern.search(text):
        print(f"\nPDF {i+1}\n{text[:2400]}")

class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip -= 1
    def handle_data(self, data):
        if not self.skip and data.strip():
            self.parts.append(data.strip())

parser = Text()
parser.feed((root / "презентация семинар 8.html").read_text(encoding="utf-8"))
for line in parser.parts:
    if pattern.search(line):
        print("HTML", line[:1800])
doc = Document(root / "Список локальных моделей STT_TTS.docx")
for paragraph in doc.paragraphs:
    if pattern.search(paragraph.text):
        print("DOCX", paragraph.text[:1500])
for table in doc.tables:
    for row in table.rows:
        line = " | ".join(cell.text for cell in row.cells)
        if pattern.search(line):
            print("TABLE", line[:1500])
