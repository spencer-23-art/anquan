"""Conservative extraction for qualification photos; all results need review."""
import re
from datetime import datetime


def extract_certificate(lines):
    texts = [re.sub(r'\s+', '', str(line)) for line in lines]
    result = {'name': '', 'number': '', 'expires_on': '', 'text': '\n'.join(lines), 'needs_review': True}
    welding = any('焊接与热切割作业' in text for text in texts)
    if welding:
        result['name'] = '焊工证'
    for text in texts:
        if not result['name'] and re.search(r'(资格证|操作证|合格证|职业技能等级证|培训证|执业证|特种作业.*证)', text):
            result['name'] = text[:120]
    for i, text in enumerate(texts):
        match = re.search(r'(?:证书编号|证件编号|证书号码|证号|编号)[：:]?([A-Za-z0-9()（）\-]{5,100})', text)
        if match:
            result['number'] = match[1]
            break
        if re.fullmatch(r'(?:证书编号|证件编号|证书号码|证号|编号)[：:]?', text) and i + 1 < len(texts):
            if re.fullmatch(r'[A-Za-z0-9()（）\-]{5,100}', texts[i + 1]):
                result['number'] = texts[i + 1]
                break
    special = welding or any('特种作业' in text for text in texts)
    if special and not result['number']:
        from .domain import valid_id
        for text in texts:
            match = re.fullmatch(r'(?:证号[：:]?)?([A-Za-z0-9年])?(\d{17}[\dXx])', text)
            if not match:
                continue
            prefix, digits = match[1], match[2].upper()
            if (prefix in ('T', 't') and welding) or (valid_id(digits) and (prefix is None or prefix in 'Tt1I7l年')):
                result['number'] = 'T' + digits
                break
    if special and not result['name']:
        result['name'] = '特种作业操作证'
    pattern = r'(20\d{2})[年./\-](\d{1,2})[月./\-](\d{1,2})'

    def valid_date(parts):
        try:
            return datetime(*map(int, parts)).date().isoformat()
        except ValueError:
            return ''

    for i, text in enumerate(texts):
        if not re.search(r'有效期|有效至|到期|截止|失效', text):
            continue
        dates = re.findall(pattern, text)
        if not dates:
            single = []
            for following in texts[i + 1:i + 5]:
                if re.search(r'发证|签发|出生|初领|复审', following):
                    break
                candidate = re.findall(pattern, following)
                if len(candidate) >= 2:
                    dates = candidate
                    break
                if candidate and not single:
                    single = candidate
            dates = dates or single
        if dates:
            result['expires_on'] = valid_date(dates[-1])
            break
    if welding and not result['expires_on']:
        ranges = [re.findall(pattern, text) for text in texts if re.search(r'至|到|~|～', text)]
        ranges = [dates for dates in ranges if len(dates) == 2 and all(valid_date(date) for date in dates)]
        if len(ranges) == 1:
            result['expires_on'] = valid_date(ranges[0][-1])
    return result


def recognize_certificate(path):
    from .ocr_core import init_ppocrv6
    import cv2
    import numpy as np
    image = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError('无法读取证件图片')
    engine = init_ppocrv6()

    def run(view):
        try:
            rows, _ = engine(view, box_thresh=0.3)
        except TypeError:
            rows, _ = engine(view)
        rows = rows or []
        extracted = extract_certificate([str(row[1]) for row in rows])
        score = sum(len(str(row[1])) * float(row[2]) for row in rows)
        fields = sum(bool(extracted[k]) for k in ('name', 'number', 'expires_on'))
        return fields, score, extracted

    candidates = []
    views = []
    for angle in (None, cv2.ROTATE_180, cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE):
        view = image if angle is None else cv2.rotate(image, angle)
        candidates.append(run(view))
        views.append(view)
        if candidates[-1][0] == 3:
            break
    best = max(range(len(candidates)), key=lambda i: candidates[i][:2])
    view = views[best]
    if candidates[best][0] < 3 and max(view.shape[:2]) < 1200:
        scale = 1600 / max(view.shape[:2])
        candidates.append(run(cv2.resize(view, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)))
    return max(candidates, key=lambda c: c[:2])[2]
