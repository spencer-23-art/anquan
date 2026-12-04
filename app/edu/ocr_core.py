"""Fast single-pass ID card OCR using pre-framed viewfinder image (no legacy OpenCV cropping)."""

import os
import re
import uuid

import cv2
import numpy as np
from modelscope import snapshot_download
from PIL import Image, ImageOps
from rapidocr_onnxruntime import RapidOCR

from .config import DATA, TEMP
from .idcard_fields import extract_id_address
from .ocr_support import NATIONS

UPLOAD_DIR = str(DATA)
TEMP_IDS_DIR = str(TEMP)
OCR_ENGINE = None


def _debug(*args, **kwargs):
    pass


def _cached_model_path(model_id: str) -> str | None:
    home = os.path.expanduser('~')
    candidates = [
        os.path.join(home, '.cache', 'modelscope', 'hub', 'models', *model_id.split('/')),
        os.path.join(home, '.cache', 'modelscope', 'hub', *model_id.split('/')),
    ]
    for cand in candidates:
        if os.path.exists(os.path.join(cand, 'inference.onnx')):
            return cand
    return None


def init_ppocrv6(*, cached_only=False):
    global OCR_ENGINE
    if OCR_ENGINE is not None:
        return OCR_ENGINE
    det_id = 'PaddlePaddle/PP-OCRv6_tiny_det_onnx'
    rec_id = 'PaddlePaddle/PP-OCRv6_tiny_rec_onnx'
    det_dir = _cached_model_path(det_id)
    rec_dir = _cached_model_path(rec_id)
    if cached_only and not (det_dir and rec_dir):
        return None
    try:
        det_dir = det_dir or snapshot_download(det_id)
        rec_dir = rec_dir or snapshot_download(rec_id)
        det_path = os.path.join(det_dir, 'inference.onnx')
        rec_path = os.path.join(rec_dir, 'inference.onnx')
        import yaml

        yml_path = os.path.join(rec_dir, 'inference.yml')
        with open(yml_path, 'r', encoding='utf-8') as f:
            yml_content = yaml.safe_load(f)
        char_list = yml_content['PostProcess']['character_dict']
        dict_txt_path = os.path.join(UPLOAD_DIR, 'dict_ppocrv6.txt').replace('\\', '/')
        with open(dict_txt_path, 'w', encoding='utf-8') as df:
            for char in char_list:
                df.write(char + '\n')
        import rapidocr_onnxruntime.utils

        if hasattr(rapidocr_onnxruntime.utils.UpdateParameters, 'update_rec_params'):
            orig_update_rec_params = rapidocr_onnxruntime.utils.UpdateParameters.update_rec_params

            def patched_update_rec_params(self, config, rec_dict):
                res_config = orig_update_rec_params(self, config, rec_dict)
                if 'rec_keys_path' in rec_dict:
                    res_config['keys_path'] = rec_dict['rec_keys_path']
                return res_config

            rapidocr_onnxruntime.utils.UpdateParameters.update_rec_params = patched_update_rec_params
        OCR_ENGINE = RapidOCR(det_model_path=det_path, rec_model_path=rec_path, rec_keys_path=dict_txt_path, use_angle_cls=False)
        _debug()
        return OCR_ENGINE
    except Exception:
        _debug()
        OCR_ENGINE = RapidOCR(use_angle_cls=False)
        return OCR_ENGINE


def clean_name_string(name_str):
    name_str = str(name_str).replace(' ', '').replace('\u3000', '')
    if '葡' in name_str and '葡萄' not in name_str:
        name_str = name_str.replace('葡', '蔺')
    return name_str


def extract_nation(full_text):
    for n in NATIONS:
        if n in full_text:
            return n + '族'
    return '汉族'


def smart_extract_info(ocr_results):
    if not ocr_results:
        return ('', '', '')
    lines_clean = [line[1].replace(' ', '') for line in ocr_results]
    full_text_clean = ''.join(lines_clean).upper()
    id_number = ''
    id_match = re.search('([1-9]\\d{5}[12]\\d{3}[01]\\d[0123]\\d{4}[\\dXx])', full_text_clean)
    if not id_match:
        corrected = full_text_clean.replace('O', '0').replace('Z', '2').replace('I', '1').replace('S', '5')
        id_match = re.search('([1-9]\\d{5}[12]\\d{3}[01]\\d[0123]\\d{4}[\\dXx])', corrected)
    if id_match:
        id_number = id_match.group(1).upper()
    name = ''
    for i, line in enumerate(ocr_results):
        text = str(line[1]).replace(' ', '').replace(':', '').replace('：', '')
        if '姓名' in text:
            if len(text) > 2:
                candidate = text.replace('姓名', '')
                candidate = re.sub('[^\\u4e00-\\u9fa5]', '', candidate)
                if 2 <= len(candidate) <= 4 and (not any((k in candidate for k in ['性别', '民族', '出生', '住址', '号码']))):
                    name = candidate
                    break
            else:
                box_name = np.array(line[0])
                name_y = np.mean(box_name[:, 1])
                name_x_max = np.max(box_name[:, 0])
                best_right_cand = ''
                best_right_dist = 9999
                for r_line in ocr_results:
                    r_text = str(r_line[1]).replace(' ', '')
                    if r_text == text:
                        continue
                    r_box = np.array(r_line[0])
                    r_y = np.mean(r_box[:, 1])
                    r_x_min = np.min(r_box[:, 0])
                    if abs(r_y - name_y) < 15 and r_x_min > name_x_max - 5:
                        dist = r_x_min - name_x_max
                        if dist < best_right_dist:
                            best_right_dist = dist
                            best_right_cand = re.sub('[^\\u4e00-\\u9fa5]', '', r_text)
                if best_right_cand and 2 <= len(best_right_cand) <= 4 and (not any((k in best_right_cand for k in ['性别', '民族', '出生', '住址']))):
                    name = best_right_cand
                    break
                if i + 1 < len(ocr_results):
                    next_text = str(ocr_results[i + 1][1]).replace(' ', '')
                    cleaned = re.sub('[^\\u4e00-\\u9fa5]', '', next_text)
                    if 2 <= len(cleaned) <= 4 and (not any((k in cleaned for k in ['性别', '民族', '出生', '住址']))):
                        name = cleaned
                        break
    if not name or len(name) < 2:
        gender_box_y = -1
        for line in ocr_results:
            text = str(line[1]).replace(' ', '')
            if '性别' in text or '民族' in text:
                box = np.array(line[0])
                gender_box_y = np.mean(box[:, 1])
                break
        if gender_box_y != -1:
            best_name_candidate = ''
            best_name_y_diff = 9999
            for line in ocr_results:
                text = str(line[1]).replace(' ', '')
                box = np.array(line[0])
                cy = np.mean(box[:, 1])
                if 15 < gender_box_y - cy < 200:
                    clean_text = text.replace('姓名', '').replace('名', '')
                    clean_text = re.sub('[^\\u4e00-\\u9fa5]', '', clean_text)
                    if 2 <= len(clean_text) <= 4 and (not any((k in clean_text for k in ['性别', '民族', '出生', '住址']))):
                        if gender_box_y - cy < best_name_y_diff:
                            best_name_y_diff = gender_box_y - cy
                            best_name_candidate = clean_text
            if best_name_candidate:
                name = best_name_candidate
    if not name or len(name) < 2:
        for line_text in lines_clean[:3]:
            cleaned = re.sub('[^\\u4e00-\\u9fa5]', '', line_text).replace('姓名', '', 1)
            if 2 <= len(cleaned) <= 4 and (not any((k in cleaned for k in ['性别', '民族', '出生', '住址', '号码', '身份']))):
                name = cleaned
                break
    name = clean_name_string(name)
    invalid_keywords = ['性别', '民族', '出生', '住址', '号码', '公民', '身份', '汉族', '别男', '别女']
    if any((k in name for k in invalid_keywords)):
        name = ''
    if name in ['汉', '男', '女', '汉族', '族', '男新', '女新', '姓名', '姓名名', '名']:
        name = ''
    nation = extract_nation(full_text_clean)
    return (name[:5] if len(name) >= 2 else '', id_number, nation)


def _read_and_auto_orient(image_path):
    """用 PIL 读取图片并自动应用 EXIF 方向信息，返回 OpenCV BGR 图像。"""
    try:
        pil_img = Image.open(image_path)
        pil_img = ImageOps.exif_transpose(pil_img)
        if pil_img.mode != 'RGB':
            pil_img = pil_img.convert('RGB')
        return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    except Exception:
        return cv2.imdecode(np.fromfile(image_path, dtype=np.uint8), cv2.IMREAD_COLOR)


def _ocr_quality(ocr_results):
    """按身份证字段完整度和文字方向评分。"""
    if not ocr_results:
        return (0.0, '', '', '')
    name, id_card, nation = smart_extract_info(ocr_results)
    valid_id = bool(re.fullmatch('[1-9]\\d{16}[\\dX]', id_card or ''))
    score = 180.0 if valid_id else 0.0
    if name:
        score += 55.0
    keywords = ('姓名', '性别', '民族', '出生', '住址', '公民身份号码')
    texts = [str(line[1]).replace(' ', '') for line in ocr_results if len(line) >= 2]
    score += min(6, sum((1 for key in keywords if any((key in text for text in texts))))) * 8.0
    confidences = []
    horizontal_lines = 0
    measured_lines = 0
    for line in ocr_results:
        if len(line) >= 3:
            try:
                confidences.append(float(line[2]))
            except (TypeError, ValueError):
                pass
        if len(line) < 2:
            continue
        box = np.asarray(line[0], dtype='float32')
        if box.shape != (4, 2):
            continue
        box_w = float(np.max(box[:, 0]) - np.min(box[:, 0]))
        box_h = float(np.max(box[:, 1]) - np.min(box[:, 1]))
        if len(str(line[1]).strip()) >= 2 and box_w > 0 and (box_h > 0):
            measured_lines += 1
            if box_w >= box_h * 1.35:
                horizontal_lines += 1
        cleaned = str(line[1]).upper().replace(' ', '').replace('O', '0').replace('Z', '2').replace('I', '1').replace('S', '5')
        if re.search('[1-9]\\d{5}[12]\\d{3}[01]\\d[0123]\\d{4}[\\dX]', cleaned):
            if box_w >= box_h * 2.0:
                score += 70.0
            elif box_h >= box_w * 2.0:
                score -= 90.0
    if measured_lines:
        score += horizontal_lines / measured_lines * 25.0
    if confidences:
        score += max(0.0, min(1.0, float(np.mean(confidences)))) * 20.0
    return (score, name, id_card, nation)


def _run_ocr(engine, image):
    if image is None or image.size == 0:
        return (None, (0.0, '', '', ''))
    try:
        results, _ = engine(image)
        return (results, _ocr_quality(results))
    except Exception:
        _debug()
        return (None, (0.0, '', '', ''))


def _reduce_screen_pattern(image):
    """轻度抑制拍摄屏幕产生的横纹/摩尔纹，仅用于 OCR fallback，不改动原图。"""
    if image is None or image.size == 0:
        return image
    softened = cv2.GaussianBlur(image, (3, 3), 0.75)
    lab = cv2.cvtColor(softened, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    l_chan = cv2.createCLAHE(clipLimit=1.6, tileGridSize=(8, 8)).apply(l_chan)
    return cv2.cvtColor(cv2.merge((l_chan, a_chan, b_chan)), cv2.COLOR_LAB2BGR)


def _is_valid_id_card_number(id_card):
    value = str(id_card or '').strip().upper()
    if not re.fullmatch('[1-9]\\d{16}[\\dX]', value):
        return False
    weights = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
    check_codes = '10X98765432'
    checksum = sum((int(value[index]) * weights[index] for index in range(17))) % 11
    return value[-1] == check_codes[checksum]


def _has_complete_identity(metrics):
    _, name, id_card, _ = metrics
    clean_name = re.sub('[\\s·・]', '', str(name or ''))
    return len(clean_name) >= 2 and _is_valid_id_card_number(id_card)


def _select_framed_orientation(engine, image):
    """取景框模式下输入已是 85.6:54 横图，单次直接识别；仅未完整识别时尝试倒置与摩尔纹滤波。"""
    results, metrics = _run_ocr(engine, image)
    best = (metrics[0], 'original', image, results, metrics)
    if _has_complete_identity(metrics) or metrics[0] >= 220:
        return (best[2], best[3], best[4], best[1])
    rot180 = cv2.rotate(image, cv2.ROTATE_180)
    r180_res, r180_metrics = _run_ocr(engine, rot180)
    if r180_metrics[0] > best[0]:
        best = (r180_metrics[0], 'rotate_180', rot180, r180_res, r180_metrics)
    if _has_complete_identity(best[4]):
        return (best[2], best[3], best[4], best[1])
    filtered = _reduce_screen_pattern(best[2])
    f_res, f_metrics = _run_ocr(engine, filtered)
    if f_metrics[0] > best[0]:
        best = (f_metrics[0], best[1] + '_screen_filter', best[2], f_res, f_metrics)
    return (best[2], best[3], best[4], best[1])


def _select_input_orientation(engine, image):
    """相册上传模式仅做方向选择与识别，不做 OpenCV 轮廓裁切或透视变换。"""
    methods = ('original', 'rotate_cw', 'rotate_ccw', 'rotate_180')
    best = None
    for index, method in enumerate(methods):
        if method == 'original':
            candidate = image
        elif method == 'rotate_cw':
            candidate = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
        elif method == 'rotate_ccw':
            candidate = cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE)
        else:
            candidate = cv2.rotate(image, cv2.ROTATE_180)
        results, metrics = _run_ocr(engine, candidate)
        item = (metrics[0], method, candidate, results, metrics)
        if best is None or item[0] > best[0]:
            best = item
        if index == 0 and _has_complete_identity(metrics):
            break
    if best is None:
        return (image, None, (0.0, '', '', ''), 'original')
    if not _has_complete_identity(best[4]):
        filtered = _reduce_screen_pattern(best[2])
        filtered_results, filtered_metrics = _run_ocr(engine, filtered)
        if filtered_metrics[0] > best[0]:
            best = (filtered_metrics[0], best[1] + '_screen_filter', best[2], filtered_results, filtered_metrics)
    return (best[2], best[3], best[4], best[1])


def ocr_idcard_process(image_path, is_framed=None):
    """直接对取景框内图像（或上传原图）做单次快速识别，不再执行二次裁切。"""
    engine = init_ppocrv6()
    source = _read_and_auto_orient(image_path)
    if source is None:
        raise ValueError('无法解析身份证图片。')
    framed_mode = is_framed if is_framed is not None else 'framed' in os.path.basename(str(image_path)).lower()
    if framed_mode:
        oriented, ocr_lines, metrics, _ = _select_framed_orientation(engine, source)
    else:
        oriented, ocr_lines, metrics, _ = _select_input_orientation(engine, source)
    _, name, id_card, nation = metrics
    address = extract_id_address(ocr_lines)
    if oriented is source:
        out_path = str(image_path)
    else:
        out_filename = f'oriented_{uuid.uuid4().hex}.jpg'
        out_path = os.path.join(TEMP_IDS_DIR, out_filename).replace('\\', '/')
        cv2.imencode('.jpg', oriented, [int(cv2.IMWRITE_JPEG_QUALITY), 92])[1].tofile(out_path)
    return {
        'name': name,
        'id_card': id_card,
        'nation': nation,
        'address': address,
        'temp_id_card_img': out_path,
    }
