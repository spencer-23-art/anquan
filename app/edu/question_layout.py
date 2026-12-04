"""Arrange existing correct content into the requested answer positions."""
import hashlib
import json


def align_answer_layout(question):
    result = dict(question)
    options = list(question['options'])
    kind, answer = question['kind'], question['answer'].strip().upper()
    if kind == 'single':
        if len(answer) != 1 or answer not in 'ABCDEFGH' or ord(answer) - 65 >= len(options):
            raise ValueError('单选题答案与选项不匹配')
        index = ord(answer) - 65
        result['options'] = [options[index]] + [v for i, v in enumerate(options) if i != index]
        result['answer'] = 'A'
    elif kind == 'multiple':
        keys = sorted(set(answer))
        if len(keys) != 3 or any(k not in 'ABCDEFGH' or ord(k) - 65 >= len(options) for k in keys):
            raise ValueError('多选题需要恰好三个正确选项，才能在不改变知识内容的情况下排列为 ABC')
        correct = {ord(k) - 65 for k in keys}
        result['options'] = [v for i, v in enumerate(options) if i in correct] + [v for i, v in enumerate(options) if i not in correct]
        result['answer'] = 'ABC'
    elif kind == 'judge':
        if answer == '错':
            result['prompt'] = '“' + question['prompt'].rstrip('。') + '”这一说法是错误的。'
            result['answer'] = '对'
        elif answer != '对':
            raise ValueError('判断题原答案无效')
    else:
        raise ValueError('发现不支持统一布局的题型：' + kind)
    result['fingerprint'] = hashlib.sha256(
        json.dumps([result['level'], kind, result['prompt'].strip(), result['options']], ensure_ascii=False).encode()
    ).hexdigest()
    return result


def remap_answer(question, saved_answer):
    """Keep a worker's selected meaning when an unsubmitted paper is rearranged."""
    if not saved_answer:
        return saved_answer
    kind, expected = question['kind'], question['answer'].strip().upper()
    if kind == 'judge':
        return {'对': '错', '错': '对'}.get(saved_answer, saved_answer) if expected == '错' else saved_answer
    size = len(question['options'])
    correct = {ord(k) - 65 for k in expected}
    order = [i for i in range(size) if i in correct] + [i for i in range(size) if i not in correct]
    mapping = {chr(65 + old): chr(65 + new) for new, old in enumerate(order)}
    return ''.join(sorted(mapping.get(k, k) for k in saved_answer))
