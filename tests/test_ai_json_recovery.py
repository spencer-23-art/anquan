import unittest

from app.services.ai_json_recovery import (
    looks_like_raw_json,
    parse_ai_json_response,
    strip_ai_wrappers,
)


class AIJsonRecoveryTest(unittest.TestCase):
    def test_valid_think_fenced_and_trailing_commas(self):
        raw = """<think>思考过程</think>
```json
{
  "type": "checklist",
  "summary": "水沟质量控制任务",
  "permits": [],
  "items": [
    {
      "risk_description": "模板厚度不足",
      "inspection_points": "实测厚度 1.2cm",
      "photo_requirements": "拍摄尺量照片",
      "measure": "退场更换",
      "severity": "medium",
    },
  ],
}
```"""
        self.assertIn('"type": "checklist"', strip_ai_wrappers(raw))
        parsed = parse_ai_json_response(raw)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["type"], "checklist")
        self.assertEqual(parsed["summary"], "水沟质量控制任务")
        self.assertEqual(len(parsed["items"]), 1)

    def test_truncated_checklist_recovers_complete_items(self):
        truncated = """{
  "type": "checklist",
  "summary": "广西项目50米水沟支模、钢筋绑扎质量控制任务",
  "permits": [],
  "items": [
    {
      "risk_description": "水沟轴线偏位",
      "inspection_points": "复核控制轴线及标高",
      "photo_requirements": "拍摄全站仪复核照片",
      "measure": "调整模板定位",
      "severity": "high"
    },
    {
      "risk_description": "模板拼缝漏浆",
      "inspection_points": "检查接缝密封条",
      "photo_requirements": "拍摄拼缝细节",
      "measure": "贴海绵条封堵",
      "severity": "medium"
    },
    {
      "risk_description": "未完待续被截断"""
        parsed = parse_ai_json_response(truncated)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["type"], "checklist")
        self.assertEqual(parsed["summary"], "广西项目50米水沟支模、钢筋绑扎质量控制任务")
        self.assertEqual(len(parsed["items"]), 2)
        self.assertEqual(parsed["items"][0]["risk_description"], "水沟轴线偏位")
        self.assertEqual(parsed["items"][1]["risk_description"], "模板拼缝漏浆")

    def test_severely_truncated_checklist_never_becomes_question(self):
        severe = """{
"type": "checklist",
"summary": "广西项目50米水沟支模、钢筋绑扎及50×5镀锌角铁预埋质量控制任务",
"permits": [],
"items": ["""
        self.assertIsNone(parse_ai_json_response(severe))
        self.assertTrue(looks_like_raw_json(severe))

    def test_malformed_question_json_recovers_content(self):
        malformed_q = """{"type": "question", "content": "请一次性补充以下信息：\n1. 具体作业位置\n2. 施工人数"""
        parsed = parse_ai_json_response(malformed_q)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["type"], "question")
        self.assertIn("具体作业位置", parsed["content"])


if __name__ == "__main__":
    unittest.main()
