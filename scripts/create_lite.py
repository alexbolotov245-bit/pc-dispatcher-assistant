from docx import Document
from docx.shared import Pt, Inches, RGBColor
from pathlib import Path
d=Document()
sec=d.sections[0]
sec.top_margin=sec.bottom_margin=Inches(.75)
sec.left_margin=sec.right_margin=Inches(.85)
normal=d.styles["Normal"]
normal.font.name="Calibri"
normal.font.size=Pt(11)
d.add_heading("ДЗ Lite · Голосовые AI-агенты",0)
d.add_paragraph("Проверка времени учебной консультации")
d.add_heading("1. Путь реплики",1)
d.add_paragraph("Микрофон → STT → AI-агент → проверка расписания → TTS → воспроизведение",style="Intense Quote")
t=d.add_table(rows=0,cols=2)
t.style="Light Shading Accent 1"
for a,b in [
("Микрофон","Голос человека → цифровой звук «Можно завтра после шести?»"),
("STT","Звук → текст запроса."),
("AI-агент","Текст → запрос проверки даты и времени."),
("Расписание","Дата и интервал → завтра 18:30 свободно, 19:00 занято. На послезавтра данных нет."),
("TTS","Текст ответа → звуковой поток."),
("Воспроизведение","Звуковой поток → голос в динамике.")]:
 cells=t.add_row().cells;cells[0].text=a;cells[1].text=b
d.add_heading("2. Реплики помощника",1)
d.add_paragraph("До проверки «Сейчас проверю свободное время на завтра после шести».")
d.add_paragraph("После проверки «Завтра в 18:30 свободно. В 19:00 уже занято. Могу предложить 18:30». Запись не оформляется.")
d.add_page_break()
d.add_heading("3. Три понятия",1)
d.add_paragraph("STT (Speech-to-Text) превращает произнесённые слова в текст. Например, фразу «Можно завтра?» можно передать агенту как строку.")
d.add_paragraph("TTS (Text-to-Speech) озвучивает текст. Например, превращает ответ о свободном времени в речь.")
d.add_paragraph("Streaming — передача данных частями по мере появления. STT может выдавать промежуточный текст во время речи, а TTS — первые фрагменты звука до завершения всего ответа.")
d.add_heading("4. Перебивание",1)
d.add_paragraph("Человек говорит «Нет, лучше послезавтра» во время ответа. Помощник останавливает текущее воспроизведение и прекращает отправлять старые фрагменты звука.")
d.add_paragraph("Новый запрос относится к послезавтра. Агент проверяет расписание на новую дату.")
d.add_paragraph("Ответ «На послезавтра у меня нет данных о расписании, поэтому я не могу подтвердить свободное время».")
d.add_heading("Граница задачи",1)
d.add_paragraph("Помощник только проверяет доступность. Запись на консультацию не создаётся.")
Path("docs").mkdir(exist_ok=True)
d.save("docs/ДЗ_Lite_голосовые_AI.docx")

