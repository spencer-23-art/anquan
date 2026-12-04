import io
import json
import zipfile
from datetime import timedelta, datetime, timezone
from pathlib import Path
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from docx import Document
from docx.shared import Inches, Pt
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether, Flowable, Image as PDFImage
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib import colors
from xml.sax.saxutils import escape
from sqlalchemy import select
from .db import now
from .config import FILES
from .models import Person, Enrollment, Education, Attempt, Signature, Asset, Certificate, LegacyExam, Project, Account, TrainingEvent, Attendance
from .domain import person_dict, current_enrollment, LEVELS, iso, normalize_answer
from .security import decrypt

def china_time(value=None):
    value = value or now()
    return (value + timedelta(hours=8)).strftime('%Y-%m-%d %H:%M')

def excel_value(value):
    text = str(value or '')
    return "'" + text if text.startswith(('=', '+', '-', '@', '\t', '\r')) else text

def _excel_display_width(value):
    return sum(2 if ord(ch) > 127 else 1 for ch in str(value or ''))

def roster_xlsx(rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = '员工花名册'
    columns = [('档案编号', 'code'), ('姓名', 'name'), ('性别', 'gender'), ('年龄', 'age'), ('民族', 'nation'), ('身份证号', 'id_card'), ('联系电话', 'phone'), ('常住地址', 'address'), ('文化程度', 'education'), ('所属区域', 'area_name'), ('所属单位', 'company'), ('班组', 'team'), ('工种', 'job'), ('进场时间', 'entered_at'), ('在退场', 'status'), ('档案审核', 'review_status'), ('已合格级别数', 'passed_levels'), ('资料齐全', 'complete'), ('备注', 'remark')]
    ws.append([c[0] for c in columns])
    states = {'active': '在场', 'exited': '已退场', 'transferred': '已调动', 'approved': '已审核', 'pending': '待审核', 'rejected': '已退回', True: '是', False: '否'}
    for row in rows:
        values = []
        for _, key in columns:
            value = row.get(key, '')
            if key == 'entered_at' and value:
                try:
                    value = datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(timezone(timedelta(hours=8))).strftime('%Y-%m-%d %H:%M')
                except ValueError:
                    pass
            if key in ('status', 'review_status', 'complete'):
                value = states.get(value, value)
            values.append(excel_value(value))
        ws.append(values)
    ws.row_dimensions[1].height = 28
    for cell in ws[1]:
        cell.fill = PatternFill('solid', fgColor='153C47')
        cell.font = Font(name='微软雅黑', bold=True, color='FFFFFF')
        cell.alignment = Alignment(vertical='center')
    for row in ws.iter_rows(min_row=2):
        ws.row_dimensions[row[0].row].height = 24
        for cell in row:
            cell.font = Font(name='微软雅黑', size=10)
            cell.alignment = Alignment(vertical='center', wrap_text=(cell.column != 8))
            if cell.row % 2 == 0:
                cell.fill = PatternFill('solid', fgColor='F0F5F4')
    address_width = max(68, min(110, max((_excel_display_width(r.get('address', '')) for r in rows), default=0) + 6))
    widths = [16, 12, 8, 8, 10, 24, 18, address_width, 12, 24, 28, 20, 15, 26, 12, 12, 16, 12, 32]
    for i, width in enumerate(widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = width
    ws.freeze_panes = 'C2'
    ws.auto_filter.ref = ws.dimensions
    ws.print_title_rows = '1:1'
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.paperSize = ws.PAPERSIZE_A3
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.oddFooter.center.text = '第 &P 页 / 共 &N 页'
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()

def person_snapshot(db, person_id):
    person = db.get(Person, person_id)
    entry = current_enrollment(db, person_id)
    data = person_dict(db, person, entry, True)
    if entry:
        data['entered_at'] = china_time(entry.entered_at)
    data['project'] = db.get(Project, 1).name
    data['generated_at'] = china_time()
    cert_rows = db.scalars(select(Certificate).where(Certificate.person_id == person.id).order_by(Certificate.id)).all()
    cert_asset_ids = [c.asset_id for c in cert_rows if c.asset_id]
    cert_assets = {a.id: a for a in db.scalars(select(Asset).where(Asset.id.in_(cert_asset_ids)))} if cert_asset_ids else {}
    data['certificates'] = [{'id': c.id, 'name': c.name, 'number': c.number, 'expires_on': c.expires_on, 'asset_id': c.asset_id, 'asset_mime': cert_assets[c.asset_id].mime if c.asset_id in cert_assets else ''} for c in cert_rows]
    data['education_records'] = [{'level': e.level, 'title': e.title, 'method': e.method, 'minutes': e.minutes, 'source_type': e.source_type, 'completed_at': china_time(e.completed_at), 'snapshot': e.snapshot} for e in db.scalars(select(Education).where(Education.enrollment_id == entry.id))] if entry else []
    data['exam_attempts'] = [{'level': a.level, 'started_at': china_time(a.started_at), 'submitted_at': china_time(a.submitted_at) if a.submitted_at else '', 'score': a.score, 'passing_score': a.passing_score, 'passed': a.passed, 'questions': a.questions, 'answers': a.answers} for a in db.scalars(select(Attempt).where(Attempt.enrollment_id == entry.id, Attempt.status == 'submitted').order_by(Attempt.started_at, Attempt.id))] if entry else []
    data['signatures'] = [{'level': s.level, 'asset_id': s.asset_id, 'signed_at': china_time(s.signed_at), 'confirmed_at': china_time(s.confirmed_at) if s.confirmed_at else '', 'reviewer': db.get(Account, s.confirmed_by).name if s.confirmed_by else ''} for s in db.scalars(select(Signature).where(Signature.enrollment_id == entry.id))] if entry else []
    return data

def training_docx(db, snapshot):
    doc = Document()
    normal = doc.styles['Normal']
    normal.font.name, normal.font.size = '宋体', Pt(10.5)
    normal.element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')
    normal.paragraph_format.space_after = Pt(6)
    section = doc.sections[0]
    section.top_margin, section.bottom_margin = Inches(.65), Inches(.65)
    doc.add_heading('施工人员三级安全教育登记卡', 0)
    doc.add_paragraph(snapshot['project'] + '  ·  ' + snapshot['code'])
    table = doc.add_table(rows=0, cols=4)
    table.style = 'Table Grid'
    fields = [('姓名', snapshot['name'], '性别 / 年龄', f"{snapshot['gender']} / {snapshot.get('age') or '待核对'}"), ('身份证号', snapshot['id_card'], '联系电话', snapshot['phone']), ('所属单位', snapshot['company'], '班组 / 工种', snapshot['team'] + ' / ' + snapshot['job']), ('文化程度', snapshot['education'], '民族', snapshot['nation']), ('常住地址', snapshot['address'], '进场时间', snapshot.get('entered_at') or '')]
    for values in fields:
        cells = table.add_row().cells
        for cell, value in zip(cells, values):
            cell.text = str(value or '—')
    if snapshot.get('id_asset_id'):
        id_asset = db.get(Asset, snapshot['id_asset_id'])
        if id_asset and id_asset.mime.startswith('image/') and (FILES / id_asset.path).is_file():
            doc.add_paragraph('身份证影像（档案核对资料）')
            doc.add_picture(str(FILES / id_asset.path), width=Inches(3.2))
    for level, label in LEVELS.items():
        doc.add_heading(label, 1)
        records = [r for r in snapshot['education_records'] if r['level'] == level]
        if not records:
            doc.add_paragraph('未记录本次进场的培训过程，待实际开展并补充。')
        for record in records:
            doc.add_paragraph(f"{record['title']}\n方式：{record['method']}　记录时长：{record['minutes']} 分钟\n完成时间：{record['completed_at']}")
            detail = record['snapshot']
            if detail.get('trainer'):
                doc.add_paragraph('授课人：' + detail['trainer'] + '　地点：' + detail.get('location', ''))
            if detail.get('content'):
                doc.add_paragraph(detail['content'])
        progress = next(p for p in snapshot['progress'] if p['level'] == level)
        doc.add_paragraph('本次考核：' + (str(progress['score']) + ' 分' if progress['score'] is not None else '待考核'))
        signature = next((s for s in snapshot['signatures'] if s['level'] == level), None)
        if signature:
            doc.add_paragraph('本人签字：')
            asset = db.get(Asset, signature['asset_id'])
            if asset and (FILES / asset.path).exists():
                doc.add_picture(str(FILES / asset.path), width=Inches(1.6))
            doc.add_paragraph(f"签字时间：{signature['signed_at']}")
        else:
            doc.add_paragraph('本人签字：待签字')
    doc.add_paragraph('生成时间：' + snapshot['generated_at'] + '　记录范围：本次进场。历史迁移成绩单独保留。')
    footer = section.footer.paragraphs[0]
    footer.text = '筑安 · 工地教育与人员档案　|　'
    field = OxmlElement('w:fldSimple')
    field.set(qn('w:instr'), 'PAGE')
    footer._p.append(field)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()

pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
def report_pdf(title, sections):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=(595.28, 841.89), rightMargin=42, leftMargin=42, topMargin=42, bottomMargin=42)
    styles = getSampleStyleSheet()
    body = ParagraphStyle('CN', fontName='STSong-Light', fontSize=10, leading=17, spaceAfter=7, wordWrap='CJK')
    heading = ParagraphStyle('CNTitle', parent=body, fontSize=20, leading=28, textColor=colors.HexColor('#153c47'), spaceAfter=18)
    sub = ParagraphStyle('CNSub', parent=body, fontSize=13, leading=20, spaceBefore=12, textColor=colors.HexColor('#153c47'))
    story = [Paragraph(escape(title), heading)]
    for label, text in sections:
        if label:
            story.append(Paragraph(escape(label), sub))
        story.append(Paragraph(escape(str(text)).replace('\n', '<br/>'), body))
    def footer(canvas, document):
        canvas.setFont('STSong-Light', 8)
        canvas.setFillColor(colors.HexColor('#64746e'))
        canvas.drawString(42, 24, '筑安 · 工地安全教育与人员档案')
        canvas.drawRightString(553, 24, f'第 {document.page} 页')
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()

class _ArchivePageMarker(Flowable):
    def __init__(self, code):
        super().__init__()
        self.code = code
        self.width = 0
        self.height = 0

    def wrap(self, availWidth, availHeight):
        return (0, 0)

    def draw(self):
        if hasattr(self.canv, 'record_person_start'):
            self.canv.record_person_start(self.code)


class _ArchiveCanvas(pdf_canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []
        self._person_starts = {}

    def record_person_start(self, code):
        self._person_starts[len(self._saved_page_states) + 1] = code

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_pages = len(self._saved_page_states)
        groups = []
        current_code = ''
        current_pages = []
        for page_no in range(1, total_pages + 1):
            if page_no in self._person_starts:
                if current_pages:
                    groups.append((current_code, current_pages))
                current_code = self._person_starts[page_no]
                current_pages = [page_no]
            else:
                current_pages.append(page_no)
        if current_pages:
            groups.append((current_code, current_pages))
        page_meta = {}
        for code, pages in groups:
            count = len(pages)
            for idx, page_no in enumerate(pages, 1):
                page_meta[page_no] = (code, idx, count)
        for page_no, state in enumerate(self._saved_page_states, 1):
            self.__dict__.update(state)
            code, idx, count = page_meta.get(page_no, ('', page_no, total_pages))
            self._draw_chrome(code, idx, count)
            super().showPage()
        super().save()

    def _draw_chrome(self, code, idx, count):
        self.saveState()
        self.setFont('STSong-Light', 8.5)
        self.setFillColor(colors.HexColor('#64746e'))
        if idx > 1:
            self.drawString(40, 812, '施工人员三级安全教育档案')
            if code:
                self.drawRightString(555, 812, f'档案编号  {code}')
            self.setStrokeColor(colors.HexColor('#d5dfdc'))
            self.setLineWidth(0.5)
            self.line(40, 805, 555, 805)
        self.drawString(40, 24, '筑安 · 三级安全教育档案')
        self.drawRightString(555, 24, f'第 {idx} 页 / 共 {count} 页')
        self.restoreState()


def person_pdf(snapshot, db):
    snapshots = snapshot if isinstance(snapshot, list) else [snapshot]
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=(595.28, 841.89), rightMargin=40, leftMargin=40, topMargin=44, bottomMargin=42, title='施工人员三级安全教育档案')
    teal = colors.HexColor('#153c47')
    muted = colors.HexColor('#5e6e6a')
    ink = colors.HexColor('#1a2422')
    border_color = colors.HexColor('#cfd9d6')
    label_bg = colors.HexColor('#f3f7f5')
    head_bg = colors.HexColor('#edf3f1')
    title_style = ParagraphStyle('ArchTitle', fontName='STSong-Light', fontSize=18, leading=24, textColor=teal, alignment=TA_CENTER, spaceAfter=4, wordWrap='CJK')
    meta_style = ParagraphStyle('ArchMeta', fontName='STSong-Light', fontSize=9, leading=13, textColor=ink, alignment=TA_CENTER, spaceAfter=10, wordWrap='CJK')
    section_style = ParagraphStyle('ArchSection', fontName='STSong-Light', fontSize=11.5, leading=16, textColor=teal, spaceBefore=10, spaceAfter=5, keepWithNext=True, wordWrap='CJK')
    label_style = ParagraphStyle('ArchLabel', fontName='STSong-Light', fontSize=8.8, leading=12, textColor=muted, wordWrap='CJK')
    value_style = ParagraphStyle('ArchValue', fontName='STSong-Light', fontSize=9, leading=12.5, textColor=ink, wordWrap='CJK')
    caption_style = ParagraphStyle('ArchCap', fontName='STSong-Light', fontSize=8.5, leading=12, textColor=muted, spaceAfter=3, wordWrap='CJK')
    th_style = ParagraphStyle('ArchTh', fontName='STSong-Light', fontSize=8.8, leading=12, textColor=teal, alignment=TA_CENTER, wordWrap='CJK')
    td_center = ParagraphStyle('ArchTdC', fontName='STSong-Light', fontSize=8.5, leading=12, textColor=ink, alignment=TA_CENTER, wordWrap='CJK')
    td_muted = ParagraphStyle('ArchTdM', fontName='STSong-Light', fontSize=8.3, leading=11.5, textColor=muted, alignment=TA_CENTER, wordWrap='CJK')
    q_cell_style = ParagraphStyle('ArchQ', fontName='STSong-Light', fontSize=8.5, leading=12, textColor=ink, alignment=TA_LEFT, wordWrap='CJK')
    subhead_style = ParagraphStyle('ArchSub', fontName='STSong-Light', fontSize=8.8, leading=12.5, textColor=teal, alignment=TA_LEFT, wordWrap='CJK')
    banner_style = ParagraphStyle('ArchBanner', fontName='STSong-Light', fontSize=8.8, leading=13, textColor=teal, wordWrap='CJK')
    sig_title_style = ParagraphStyle('ArchSigT', fontName='STSong-Light', fontSize=8.5, leading=12, textColor=muted, alignment=TA_CENTER, wordWrap='CJK')
    sig_time_style = ParagraphStyle('ArchSigD', fontName='STSong-Light', fontSize=8, leading=11, textColor=colors.HexColor('#6a7874'), alignment=TA_CENTER, wordWrap='CJK')
    note_style = ParagraphStyle('ArchNote', fontName='STSong-Light', fontSize=8, leading=12, textColor=colors.HexColor('#64746e'), wordWrap='CJK')

    def p(value, style=value_style, empty='—'):
        raw = empty if (value is None or str(value).strip() == '') else str(value)
        return Paragraph(escape(raw).replace('\n', '<br/>'), style)

    def image(identifier, width, height, align='LEFT'):
        asset = db.get(Asset, identifier) if identifier else None
        if not asset or not asset.mime.startswith('image/'):
            return None
        path = (FILES / asset.path).resolve()
        if not path.is_relative_to(FILES) or not path.is_file():
            return None
        item = PDFImage(str(path))
        item._restrictSize(width, height)
        item.hAlign = align
        return item

    story = []
    for position, data in enumerate(snapshots):
        if position:
            story.append(PageBreak())
        story.append(_ArchivePageMarker(data['code']))
        story.append(Paragraph('施工人员三级安全教育档案', title_style))
        meta_html = f'<font color="#64746e">项　目　</font>{escape(str(data.get("project") or "—"))}<font color="#64746e">　　　　档案编号　</font>{escape(str(data.get("code") or "—"))}'
        story.append(Paragraph(meta_html, meta_style))

        story.append(Paragraph('一、基本信息', section_style))
        certs = data.get('certificates') or []
        if certs:
            cert_texts = []
            for c in certs:
                part = str(c.get('name') or '特种作业证')
                if c.get('number'):
                    part += f"（证号：{c['number']}）"
                if c.get('expires_on'):
                    part += f" 有效期至：{c['expires_on']}"
                cert_texts.append(part)
            special_summary = '；'.join(cert_texts)
        else:
            special_summary = '无'

        info_rows = [
            [p('姓名', label_style), p(data.get('name')), p('性别', label_style), p(data.get('gender'))],
            [p('年龄', label_style), p(data.get('age')), p('民族', label_style), p(data.get('nation'))],
            [p('身份证号', label_style), p(data.get('id_card')), '', ''],
            [p('所属单位', label_style), p(data.get('company')), p('文化程度', label_style), p(data.get('education'))],
            [p('所属班组', label_style), p(data.get('team')), p('工种', label_style), p(data.get('job'))],
            [p('联系电话', label_style), p(data.get('phone')), p('进场时间', label_style), p(data.get('entered_at'))],
            [p('常住地址', label_style), p(data.get('address')), '', ''],
            [p('紧急联系人', label_style), p(data.get('emergency_contact')), p('紧急联系电话', label_style), p(data.get('emergency_phone'))],
            [p('特殊工种', label_style), p(special_summary), '', ''],
            [p('备注', label_style), p(data.get('remark')), '', ''],
        ]
        info_table = Table(info_rows, colWidths=[76, 181.5, 76, 181.5])
        info_table.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.5, border_color),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BACKGROUND', (0, 0), (0, -1), label_bg),
            ('BACKGROUND', (2, 0), (2, 1), label_bg),
            ('BACKGROUND', (2, 3), (2, 5), label_bg),
            ('BACKGROUND', (2, 7), (2, 7), label_bg),
            ('SPAN', (1, 2), (3, 2)),
            ('SPAN', (1, 6), (3, 6)),
            ('SPAN', (1, 8), (3, 8)),
            ('SPAN', (1, 9), (3, 9)),
            ('LEFTPADDING', (0, 0), (-1, -1), 7),
            ('RIGHTPADDING', (0, 0), (-1, -1), 7),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]))
        story.append(info_table)

        cert_images = []
        for cert in certs:
            pic = image(cert.get('asset_id'), 182 if len(certs) == 1 else 90, 108 if len(certs) == 1 else 84)
            if pic:
                cert_images.append((cert, pic))

        has_cert_images = bool(cert_images)
        visual_cells = []
        visual_widths = []
        photo_pic = image(data.get('photo_id'), 88, 108)
        id_pic = image(data.get('id_asset_id'), 185 if has_cert_images else 225, 108)
        if photo_pic:
            visual_cells.append([Paragraph('人员照片', caption_style), photo_pic])
            visual_widths.append(102)
        if id_pic:
            visual_cells.append([Paragraph('身份证影像', caption_style), id_pic])
            visual_widths.append(202 if has_cert_images else (515 - sum(visual_widths)))
        if cert_images:
            if len(cert_images) == 1:
                cert_title = f"特种证件（{cert_images[0][0].get('name') or '证件照片'}）"
                visual_cells.append([Paragraph(escape(cert_title), caption_style), cert_images[0][1]])
            else:
                inner_cols = [[Paragraph(escape(f"特种证件（{c.get('name') or '证件'}）"), caption_style), pic] for c, pic in cert_images[:2]]
                inner_table = Table([inner_cols], colWidths=[98] * len(inner_cols))
                inner_table.setStyle(TableStyle([
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('LEFTPADDING', (0, 0), (-1, -1), 0),
                    ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                    ('TOPPADDING', (0, 0), (-1, -1), 0),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
                ]))
                visual_cells.append(inner_table)
            visual_widths.append(max(185, 515 - sum(visual_widths)))
        if visual_cells:
            story.append(Spacer(1, 7))
            visual_table = Table([visual_cells], colWidths=visual_widths)
            visual_table.setStyle(TableStyle([
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LEFTPADDING', (0, 0), (-1, -1), 0),
                ('RIGHTPADDING', (0, 0), (-1, -1), 10),
                ('TOPPADDING', (0, 0), (-1, -1), 0),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
            ]))
            story.append(visual_table)

        story.append(Paragraph('二、三级安全教育完成情况', section_style))
        summary_rows = [[p(h, th_style) for h in ('教育级别', '教育完成时间', '考试成绩', '考核状态', '本人签字', '签字时间', '本级状态')]]
        sig_by_level = {item['level']: item for item in data.get('signatures', [])}
        for progress in data['progress']:
            level = progress['level']
            records = [entry for entry in data.get('education_records', []) if entry['level'] == level]
            edu_time = records[-1]['completed_at'] if records else '—'
            score_text = f"{progress['score']} 分" if progress['score'] is not None else '—'
            exam_state = '合格' if progress['passed'] else ('未合格' if progress['score'] is not None else '待考核')
            signature = sig_by_level.get(level)
            sign_state = '已签字' if signature else '待签字'
            sign_time = signature['signed_at'] if signature else '—'
            level_state = '已完成' if progress['completed'] else '待完成'
            summary_rows.append([
                p(progress['label'], td_center),
                p(edu_time, td_center),
                p(score_text, td_center),
                p(exam_state, td_center),
                p(sign_state, td_center),
                p(sign_time, td_center),
                p(level_state, td_center),
            ])
        summary_table = Table(summary_rows, colWidths=[72, 92, 56, 56, 56, 92, 91])
        summary_table.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.5, border_color),
            ('BACKGROUND', (0, 0), (-1, 0), head_bg),
            ('LINEBELOW', (0, 0), (-1, 0), 0.8, colors.HexColor('#9db0ac')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]))
        story.append(summary_table)
        story.append(Spacer(1, 7))
        conclusion = '结论：本次进场教育三级均已合格并本人签字，已完成。' if data['complete'] else '结论：尚未全部完成，请继续完成培训、考试和本人签字。'
        banner = Table([[Paragraph(escape(conclusion), banner_style)]], colWidths=[515])
        banner.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#eef5f2')),
            ('LINEBEFORE', (0, 0), (0, -1), 2.5, colors.HexColor('#1b7a5f')),
            ('LEFTPADDING', (0, 0), (-1, -1), 10),
            ('RIGHTPADDING', (0, 0), (-1, -1), 10),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(banner)

        story.append(Paragraph('三、本人签字确认', section_style))
        sig_img_cells = []
        sig_meta_cells = []
        for level, label in LEVELS.items():
            signature = sig_by_level.get(level)
            pic = image(signature['asset_id'], 118, 46, align='CENTER') if signature else None
            sig_img_cells.append(pic if pic else Paragraph('待签字', sig_time_style))
            time_line = f"签字时间 {signature['signed_at']}" if signature else '待签字'
            sig_meta_cells.append([Paragraph(escape(label), sig_title_style), Paragraph(escape(time_line), sig_time_style)])
        sig_table = Table([sig_img_cells, sig_meta_cells], colWidths=[171.6, 171.6, 171.8])
        sig_table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, 0), 'BOTTOM'),
            ('VALIGN', (0, 1), (-1, 1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ]))
        story.append(sig_table)

        story.append(PageBreak())
        non_video_records = [entry for entry in data.get('education_records', []) if entry.get('method') != '视频播放结束']
        if non_video_records:
            story.append(Paragraph('现场教育培训记录', section_style))
            edu_rows = [[p(h, th_style) for h in ('教育级别', '培训标题 / 内容', '方式与讲师', '完成时间')]]
            for record in non_video_records:
                detail = record.get('snapshot') or {}
                title_html = escape(str(record.get('title') or ''))
                if detail.get('content'):
                    title_html += f'<br/><font color="#5e6e6a" size="7.8">{escape(str(detail["content"]))}</font>'
                trainer_bits = [f"{record.get('method') or '现场'}（{record.get('minutes', 0)} 分钟）"]
                if detail.get('trainer'):
                    trainer_bits.append(f"授课：{detail['trainer']}")
                if detail.get('location'):
                    trainer_bits.append(f"地点：{detail['location']}")
                edu_rows.append([
                    p(LEVELS.get(record['level'], f"第{record['level']}级"), td_center),
                    Paragraph(title_html, q_cell_style),
                    p('\n'.join(trainer_bits), td_muted),
                    p(record.get('completed_at'), td_center),
                ])
            edu_table = Table(edu_rows, colWidths=[68, 245, 114, 88], repeatRows=1)
            edu_table.setStyle(TableStyle([
                ('GRID', (0, 0), (-1, -1), 0.5, border_color),
                ('BACKGROUND', (0, 0), (-1, 0), head_bg),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('LEFTPADDING', (0, 0), (-1, -1), 5),
                ('RIGHTPADDING', (0, 0), (-1, -1), 5),
                ('TOPPADDING', (0, 0), (-1, -1), 4),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ]))
            story.append(edu_table)

        story.append(Paragraph('四、三级教育答题记录', section_style))
        exam_rows = [[p(h, th_style) for h in ('序号', '题型', '题目及选项', '作答', '正确答案', '结果')]]
        span_commands = []
        result_color_commands = []
        attempts_by_level = {level: [item for item in data.get('exam_attempts', []) if item['level'] == level] for level in LEVELS}
        q_seq = 0
        has_attempts = any(attempts_by_level.values())
        if not has_attempts:
            exam_rows.append([p('本次进场暂无已交卷的答题记录。', q_cell_style), '', '', '', '', ''])
            span_commands.append(('SPAN', (0, 1), (5, 1)))
        else:
            for level, label in LEVELS.items():
                level_attempts = attempts_by_level.get(level, [])
                for number, attempt in enumerate(level_attempts, 1):
                    row_idx = len(exam_rows)
                    result_label = '合格' if attempt['passed'] else '未合格'
                    attempt_score = f"{attempt['score']} 分" if attempt['score'] is not None else '成绩未记录'
                    start_hm = attempt['started_at'][11:16] if len(attempt.get('started_at', '')) >= 16 else (attempt.get('started_at') or '')
                    end_hm = attempt['submitted_at'][11:16] if len(attempt.get('submitted_at', '')) >= 16 else (attempt.get('submitted_at') or '未记录')
                    prefix = f"{label} · 第 {number} 次考试答题记录" if len(level_attempts) > 1 else label
                    banner_text = f"{prefix}　{len(attempt['questions'])} 题　｜　考试成绩 {attempt_score}（{result_label}）　｜　考核时间 {start_hm} — {end_hm}"
                    exam_rows.append([Paragraph(escape(banner_text), subhead_style), '', '', '', '', ''])
                    span_commands.extend([
                        ('SPAN', (0, row_idx), (5, row_idx)),
                        ('BACKGROUND', (0, row_idx), (5, row_idx), label_bg),
                        ('TOPPADDING', (0, row_idx), (5, row_idx), 5),
                        ('BOTTOMPADDING', (0, row_idx), (5, row_idx), 5),
                    ])
                    for question in attempt['questions']:
                        q_seq += 1
                        q_row_idx = len(exam_rows)
                        kind = question.get('kind', '')
                        kind_label = {'judge': '判断', 'single': '单选', 'multiple': '多选', 'blank': '填空'}.get(kind, '题目')
                        options = question.get('options') or []
                        if kind == 'judge' and not options:
                            options = ['对', '错']
                        opts_text = '  '.join(f"{chr(65 + oi)}. {opt}" for oi, opt in enumerate(options))
                        q_html = escape(str(question.get('prompt', '')))
                        if opts_text:
                            q_html += f'<br/><font color="#5e6e6a" size="7.6">{escape(opts_text)}</font>'
                        if question.get('explanation'):
                            q_html += f'<br/><font color="#64746e" size="7.4">解析：{escape(str(question["explanation"]))}</font>'
                        answer = str(attempt['answers'].get(str(question.get('id')), '') or '')
                        correct_answer = str(question.get('answer') or '')
                        verdict = '未作答' if not answer else ('正确' if normalize_answer(answer, kind) == normalize_answer(correct_answer, kind) else '错误')
                        verdict_color = '#245949' if verdict == '正确' else '#b42318' if verdict == '错误' else '#64746e'
                        exam_rows.append([
                            p(q_seq, td_muted),
                            p(kind_label, td_muted),
                            Paragraph(q_html, q_cell_style),
                            p(answer or '未作答', td_center),
                            p(correct_answer or '—', td_center),
                            Paragraph(f'<font color="{verdict_color}">{escape(verdict)}</font>', td_center),
                        ])
        exam_table = Table(exam_rows, colWidths=[32, 36, 305, 46, 52, 44], repeatRows=1)
        exam_style = [
            ('GRID', (0, 0), (-1, -1), 0.5, border_color),
            ('BACKGROUND', (0, 0), (-1, 0), head_bg),
            ('LINEBELOW', (0, 0), (-1, 0), 0.8, colors.HexColor('#9db0ac')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ] + span_commands + result_color_commands
        exam_table.setStyle(TableStyle(exam_style))
        story.append(exam_table)
        story.append(Spacer(1, 8))
        story.append(Paragraph(f"生成时间：{escape(str(data.get('generated_at') or ''))}。历史迁移成绩单独保留，不抵扣本次进场教育。", note_style))

    doc.build(story, canvasmaker=_ArchiveCanvas)
    return buffer.getvalue()

def attempt_pdf(attempt):
    snapshot = attempt.person_snapshot
    sections = [('', f"姓名：{snapshot.get('name', '')}　单位：{snapshot.get('company', '')}\n级别：{LEVELS[attempt.level]}　成绩：{attempt.score if attempt.score is not None else '未交卷'}\n考试编号：{attempt.id}\n开始：{china_time(attempt.started_at)}　交卷：{china_time(attempt.submitted_at) if attempt.submitted_at else '未交卷'}")]
    for i, q in enumerate(attempt.questions, 1):
        text = q['prompt']
        if q['options']:
            text += '\n' + '\n'.join(chr(65+j) + '. ' + option for j, option in enumerate(q['options']))
        text += '\n作答：' + attempt.answers.get(str(q['id']), '未作答') + '　标准答案：' + q['answer']
        if q['explanation']:
            text += '\n解析：' + q['explanation']
        sections.append((f'第 {i} 题', text))
    return report_pdf('安全教育考核试卷与成绩单', sections)

def event_docx(db, event):
    doc = Document()
    doc.styles['Normal'].font.name = '宋体'
    doc.styles['Normal'].element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')
    doc.add_heading('安全教育培训与签到记录', 0)
    doc.add_paragraph(f'{event.title}\n级别：{LEVELS[event.level]}\n讲师：{event.trainer}　地点：{event.location}\n开始：{china_time(event.starts_at)}　时长：{event.minutes} 分钟\n状态：{event.status}')
    doc.add_heading('培训内容', 1)
    doc.add_paragraph(event.content)
    table = doc.add_table(rows=1, cols=4)
    table.style = 'Table Grid'
    for cell, text in zip(table.rows[0].cells, ['序号', '姓名', '签到时间', '培训完成']):
        cell.text = text
    for i, row in enumerate(db.scalars(select(Attendance).where(Attendance.event_id == event.id)), 1):
        entry = db.get(Enrollment, row.enrollment_id)
        p = db.get(Person, entry.person_id)
        for cell, value in zip(table.add_row().cells, [str(i), p.name, china_time(row.checked_in_at) if row.checked_in_at else '未签到', china_time(row.completed_at) if row.completed_at else '待确认']):
            cell.text = value
    for identifier in event.proof_ids:
        asset = db.get(Asset, identifier)
        if asset and (FILES / asset.path).exists():
            doc.add_picture(str(FILES / asset.path), width=Inches(5.5))
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
