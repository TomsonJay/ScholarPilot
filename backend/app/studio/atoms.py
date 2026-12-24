"""
ScholarPilot 万能动态学习画布 2.0：通用交互原子定义、自然语言拆解器与本地兜底出题器
"""

import re
import secrets
from typing import Any

# 10 种通用交互原子定义
ATOM_TYPES: dict[str, dict[str, str]] = {
    "choice": {"label": "单选"},
    "multi_choice": {"label": "多选"},
    "judge": {"label": "判断"},
    "blank": {"label": "填空"},
    "listening": {"label": "听力"},
    "reading": {"label": "阅读"},
    "cloze": {"label": "选词填空"},
    "code": {"label": "代码"},
    "essay": {"label": "写作/大题"},
    "flashcard": {"label": "翻卡"},
}

# 超长试卷每批按需加载的题量上限（防止 100 题试卷一口气浪费 Token）
BATCH_SIZE = 10

# 允许的内置交通标志代码白名单，供驾照科目一图文题使用
SIGN_CODES = [
    "no_entry",        # 禁止驶入
    "no_left_turn",    # 禁止左转弯
    "speed_limit_60",  # 限速 60 km/h
    "yield",           # 减速让行
    "stop",            # 停车让行
    "school_zone",     # 注意儿童
    "sharp_turn",      # 急转弯/连续弯路
    "no_overtaking",   # 禁止超车
    "roundabout",      # 环岛行驶
    "crosswalk",       # 人行横道
]


def _normalize_blank(s: str) -> str:
    """标准化填空答案：去掉首尾与多余空白、统一小写。"""
    return re.sub(r"\s+", "", (s or "").strip()).lower()


def infer_atom_type(phrase: str) -> str:
    """根据大题名称或关键词推断最匹配的 10 种通用交互原子之一。"""
    p = (phrase or "").strip()
    # 优先匹配多选、听力、选词填空等细分题型，防止被“单选/填空”提前截获
    if re.search(r"多选|不定项", p):
        return "multi_choice"
    if re.search(r"听力|对话|新闻播报|短文听写|listening", p, re.IGNORECASE):
        return "listening"
    if re.search(r"选词|完形|匹配|cloze", p, re.IGNORECASE):
        return "cloze"
    if re.search(r"判断|对错|是非", p):
        return "judge"
    if re.search(r"选择|单选|选择填空", p):
        return "choice"
    if re.search(r"填空|默写|配平|补全", p):
        return "blank"
    if re.search(r"代码|编程|算法|sql|函数|写程序", p, re.IGNORECASE):
        return "code"
    if re.search(r"阅读|长文|reading", p, re.IGNORECASE):
        return "reading"
    if re.search(r"单词|词汇|闪卡|背诵|抽背|假名", p):
        return "flashcard"
    if re.search(r"作文|写作|翻译|计算|证明|简答|论述|案例|大题|分析|主观", p):
        return "essay"
    return "flashcard"


def parse_sections_from_text(raw_text: str) -> dict[str, Any]:
    """
    通用自然语言拆解器（不写死任何具体考试名字）：
    支持任意「N道XX题，M道YY题，K分钟，90分及格，710分制，模拟考」组合，
    拆出 sections[] 与考场规则字段（timerSeconds / passScore / scoreScale / examMode）。
    """
    cleaned = (raw_text or "").strip()
    colon_match = re.search(r"[:：]", cleaned)
    body_str = cleaned[colon_match.end() :] if colon_match else cleaned
    segments = [s.strip() for s in re.split(r"[,，、+＋和与;；\n]+", body_str) if s.strip()]

    sections: list[dict[str, Any]] = []
    timer_seconds = 0
    pass_score = 0
    score_scale = 0
    exam_mode = "exam" if re.search(r"模拟考|模考|真题卷|全真|交卷", cleaned) else "practice"

    # 解析全局及格线与 710 标准分制指令
    pm = re.search(r"(\d+)\s*分\s*(?:及格|过线|合格)", cleaned)
    if pm:
        pass_score = max(1, min(1000, int(pm.group(1))))
    if re.search(r"710\s*分制?", cleaned):
        score_scale = 710
        if pass_score == 0:
            pass_score = 425

    for idx, seg in enumerate(segments):
        # 跳过纯规则描述片段（如 "90分及格"、"710分制"、"模拟考"），避免误当成大题
        if re.search(r"(?:及格|过线|合格|分制|模拟考|模考|自动跳题)$", seg):
            continue

        # 先单独识别时长指令（例如 "45分钟"），避免把分钟数当成大题题量
        tm = re.search(r"(\d+)\s*分钟", seg)
        if tm:
            mins = max(1, min(300, int(tm.group(1))))
            timer_seconds = mins * 60
            if not re.search(r"[道个篇题张]", seg):
                continue

        # 匹配「数字 + 可选量词 + 题型名」
        qm = re.search(r"(\d+)\s*[道个篇题张]?\s*([^\d,，、+＋]+)", seg)
        if qm:
            raw_count = int(qm.group(1))
            sec_name = re.sub(r"分钟|小时", "", qm.group(2)).strip()
            if not sec_name:
                sec_name = f"第 {len(sections) + 1} 部分"
            atom_type = infer_atom_type(sec_name)
            count = max(1, min(100, raw_count))
            if atom_type in ("essay", "code"):
                default_pts = 15
            elif atom_type in ("reading", "cloze"):
                default_pts = 10
            elif atom_type == "listening":
                default_pts = 5
            else:
                default_pts = 2
            sections.append(
                {
                    "id": f"sec_{secrets.token_hex(3)}_{idx}",
                    "name": sec_name[:40],
                    "atomType": atom_type,
                    "count": count,
                    "pointsEach": default_pts,
                }
            )

    return {
        "sections": sections,
        "timerSeconds": timer_seconds,
        "passScore": pass_score,
        "scoreScale": score_scale,
        "examMode": exam_mode,
    }


def compute_subtitle(sections: list[dict[str, Any]], features: dict[str, Any]) -> str:
    """根据大题配方、满分制与计时器生成一行极简副标题（如：共 100 题 · 满分 100 分 · 45 分钟 · 90分及格）。"""
    total_q = sum(int(s.get("count") or 0) for s in sections)
    total_pts = sum(int(s.get("count") or 0) * int(s.get("pointsEach") or 0) for s in sections)
    timer_sec = int(features.get("timerSeconds") or 0)
    score_scale = int(features.get("scoreScale") or 0)
    pass_score = int(features.get("passScore") or 0)

    pts_label = f"折合 {score_scale} 分" if score_scale > 0 else f"满分 {total_pts} 分"
    mins_part = f" · {round(timer_sec / 60)} 分钟" if timer_sec > 0 else ""
    pass_part = f" · {pass_score} 分及格" if pass_score > 0 else ""
    return f"共 {total_q} 题 · {pts_label}{mins_part}{pass_part}"


def build_fallback_item_content(
    section_name: str,
    atom_type: str,
    index_in_section: int,
    title_ctx: str = "",
) -> dict[str, Any]:
    """当未配置大模型 API Key 或仅占位演示时，生成结构完整的 10 种原子本地兜底题目内容。"""
    n = index_in_section + 1
    topic = title_ctx or section_name
    is_driver_exam = bool(re.search(r"科目一|驾照|交规|驾驶|交通", f"{topic} {section_name}"))
    is_english_exam = bool(re.search(r"四级|六级|CET|英语|雅思|托福", f"{topic} {section_name}", re.IGNORECASE))

    if atom_type == "choice":
        if is_driver_exam:
            code = SIGN_CODES[index_in_section % len(SIGN_CODES)]
            return {
                "prompt": f"【{section_name} · 第 {n} 题】驾驶机动车看到前方路口设置如图所示标志时，应当如何规范通行？",
                "sign_code": code,
                "visual_caption": "道路交通标志示意图",
                "options": [
                    "A. 严格按照标志指示减速观察并依法让行或禁止通行",
                    "B. 确认无交警即可加速快速通过",
                    "C. 开启远光灯并连续鸣笛强行超越",
                    "D. 可在标志下方临时停车等候",
                ],
                "correct_index": 0,
                "hint": "红色禁令标志代表禁止或限制，黄色警告标志提示提前减速观察。",
                "answer": "选 A：遵守标志规定、礼让与减速观察是科目一最高频原则。",
            }
        return {
            "prompt": f"【{section_name} · 第 {n} 题】围绕「{topic}」核心考点，下列哪项判定最准确？",
            "options": [
                "A. 优先核对前置条件与边界约束",
                "B. 忽略前提直接套用常规结论",
                "C. 对特殊反例不做区分处理",
                "D. 以上说法均不正确",
            ],
            "correct_index": 0,
            "hint": "先审清前提条件，排除过于绝对的说法。",
            "answer": "选 A：任何题目先锁定前提条件与适用范围最稳妥。",
        }

    if atom_type == "multi_choice":
        return {
            "prompt": f"【{section_name} · 第 {n} 题】（多选）在「{topic}」中，下列哪些做法符合核心规范？",
            "options": [
                "A. 严格校验前置适用条件是否齐全",
                "B. 保留关键依据与可追溯记录",
                "C. 为图省事跳过必要的核对流程",
                "D. 遇边界冲突时采用更稳妥的保守方案",
            ],
            "correct_indices": [0, 1, 3],
            "hint": "本题有 3 个正确选项，注意排除“图省事跳过核对”的干扰项。",
            "answer": "选 A、B、D：严谨规范要求条件核验、过程留痕与边界保守处理。",
        }

    if atom_type == "judge":
        expected_true = (n % 2) == 1
        if is_driver_exam:
            return {
                "prompt": f"【{section_name} · 第 {n} 题】判断对错："
                + (
                    "夜间驾驶机动车在没有照明的路段会车时，应当在距对向来车 150 米以外改用近光灯。"
                    if expected_true
                    else "驾驶机动车在高速公路上错过出口时，可以在应急车道内倒车返回出口匝道。"
                ),
                "correct_judge": expected_true,
                "hint": "高速倒车/逆行直接记 12 分，安全文明驾驶严禁侥幸。",
                "answer": "正确：会车 150 米外改近光灯符合《道交法实施条例》。" if expected_true else "错误：高速严禁倒车、逆行或掉头，应驶至下一出口再驶离。",
            }
        return {
            "prompt": f"【{section_name} · 第 {n} 题】判断正误：在「{topic}」中，"
            + ("临界或高风险情形应优先遵守规范底线。" if expected_true else "只要时间紧张即可跳过基础核验步骤。"),
            "correct_judge": expected_true,
            "hint": "回归该规则设置的安全性与严谨性原则。",
            "answer": "正确：必须守住规范底线。" if expected_true else "错误：跳过核验最容易失分或出错。",
        }

    if atom_type == "blank":
        return {
            "prompt": f"【{section_name} · 第 {n} 题】请补全关键概念：在「{topic}」推导中，必须先检查（ ____ ）条件是否满足。",
            "blank_answer": "边界",
            "hint": "两个字：常见如“边界”或“守恒”。",
            "answer": "参考答案：边界（配置 API Key 后会按你的考纲生成专业原题）。",
        }

    if atom_type == "listening":
        grp = f"listen_grp_{index_in_section // 2}"
        return {
            "group_id": grp,
            "audio_title": f"{section_name} · Audio Track {index_in_section // 2 + 1}",
            "audio_script": (
                "M: Excuse me, could you tell me if the campus library stays open until midnight during finals week?\n"
                "W: Actually, the main reading room closes at 11 p.m., but the 24-hour study hall on the second floor remains open all night.\n"
                "M: That helps a lot! Do I need to reserve a seat online in advance?\n"
                "W: Yes, after 8 p.m. you have to scan the QR code on the library portal to book a desk."
            ),
            "max_plays": 1,
            "prompt": (
                "What does the woman say about the 24-hour study hall?"
                if n % 2 == 1
                else "What must the man do to use a desk after 8 p.m.?"
            ),
            "options": (
                [
                    "A. It stays open all night on the second floor",
                    "B. It closes promptly at 11 p.m.",
                    "C. It is under renovation during finals week",
                    "D. It only admits graduate students",
                ]
                if n % 2 == 1
                else [
                    "A. Reserve a seat online via QR code",
                    "B. Apply for a paper pass at the front desk",
                    "C. Arrive before 7 a.m. in the morning",
                    "D. Pay an overtime electricity fee",
                ]
            ),
            "correct_index": 0,
            "hint": "留意转折词 but 后的关键信息，以及 after 8 p.m. 的动作要求。",
            "answer": "选 A：二楼 24 小时自习室通宵开放，晚上 8 点后需扫码线上预约座位。",
        }

    if atom_type == "cloze":
        return {
            "passage_title": f"{section_name} · 选词填空 #{n}",
            "passage": (
                "University students often face tight deadlines before final exams. To stay [1] under pressure, "
                "researchers suggest breaking large chapters into [2] daily goals rather than cramming all night. "
                "When learners actively [3] their mistakes and test themselves regularly, memory traces become "
                "significantly more [4]. In contrast, passive re-reading can create an illusion of competence that "
                "fails to [5] long-term mastery."
            ),
            "word_bank": [
                "A. resilient",
                "B. manageable",
                "C. review",
                "D. durable",
                "E. guarantee",
                "F. fragile",
                "G. ignore",
                "H. chaotic",
            ],
            "blanks": [
                {"index": 1, "correct_key": "A", "explanation": "stay resilient 保持韧性，符合语境。"},
                {"index": 2, "correct_key": "B", "explanation": "manageable daily goals 可控的每日目标。"},
                {"index": 3, "correct_key": "C", "explanation": "actively review mistakes 主动复盘错题。"},
                {"index": 4, "correct_key": "D", "explanation": "more durable 记忆痕迹更持久。"},
                {"index": 5, "correct_key": "E", "explanation": "guarantee mastery 保证长期掌握。"},
            ],
            "hint": "先判定每个空所需的词性（形容词/动词原形），再结合前后搭配排除反义词。",
            "answer": "标准答案：1-A resilient, 2-B manageable, 3-C review, 4-D durable, 5-E guarantee。",
        }

    if atom_type == "reading":
        grp = f"read_grp_{index_in_section // 3}"
        return {
            "group_id": grp,
            "passage_title": f"{section_name} · Passage {index_in_section // 3 + 1}",
            "prompt": f"According to the passage, which statement best answers question #{n}?",
            "passage": (
                f"【{section_name} 阅读材料 {index_in_section // 3 + 1}】\n"
                "Active recall and spaced repetition consistently outperform passive re-reading in long-term retention. "
                "Testing yourself before checking notes strengthens memory traces even when recall feels effortful.\n\n"
                "Cognitive scientists call this 'desirable difficulty': when the brain works harder to retrieve an idea, "
                "subsequent recall becomes faster and more accurate across unfamiliar exam questions."
            ),
            "options": [
                "A. 主动提取与间隔复习比被动反复看书更有效",
                "B. 反复抄写笔记是最快掌握概念的方法",
                "C. 考前临时突击可以替代平时复盘",
                "D. 回忆费力说明学习方法完全错误",
            ],
            "correct_index": 0,
            "hint": "注意首句关键词 outperform（优于）与 desirable difficulty（必要难度）。",
            "answer": "选 A：主动回忆虽然费力，但对长期记忆最有效。",
        }

    if atom_type == "code":
        return {
            "prompt": f"【{section_name} · 第 {n} 题】编写函数 solve(nums)，返回数组中所有大于 0 的元素之和。",
            "starter_code": "function solve(nums) {\n  // 在此补全代码\n  return nums.filter(x => x > 0).reduce((a, b) => a + b, 0);\n}",
            "hint": "可用 filter 筛选正数再使用 reduce 累加。",
            "rubric": ["正确过滤非正数 (+50%)", "空数组返回 0 (+50%)"],
            "answer": "filter(x => x > 0) 后累加即可，时间复杂度 O(n)。",
        }

    if atom_type == "flashcard":
        return {
            "prompt": f"{topic} · 核心词条 #{n}",
            "tts_text": f"item {n}",
            "hint": "先试着用大白话口述一遍核心含义。",
            "answer": f"这是「{section_name}」的第 {n} 张记忆卡，支持本地防遗忘排期。",
        }

    if is_english_exam:
        is_trans = bool(re.search(r"翻译|translation", section_name, re.IGNORECASE))
        if is_trans:
            return {
                "prompt": "【段落翻译】请将下面这段中文翻译成英文：\n中国传统节日不仅是家庭团聚的重要时刻，也承载着丰富的历史记忆与文化认同。如今，越来越多年轻人通过线上分享与文创产品，让古老习俗焕发新的活力。",
                "sections": ["完整英文译文"],
                "word_target": {"min": 50, "max": 120, "unit": "words"},
                "hint": "注意“历史记忆与文化认同”可译为 historical memory and cultural identity；“焕发新的活力”可用 breathe new life into。",
                "rubric": ["核心词组与句意完整 (+6分)", "时态语态与主谓一致 (+5分)", "行文自然地道 (+4分)"],
                "answer": "Traditional Chinese festivals are not only vital occasions for family reunions, but also carry rich historical memory and cultural identity. Nowadays, an increasing number of young people are breathing new life into age-old customs through online sharing and cultural creative products.",
            }
        return {
            "prompt": "【英语短文写作】Directions: Write an essay on the importance of balancing digital learning tools with deep independent thinking. You should write at least 120 words.",
            "sections": ["正文写作（建议三段式：引出话题 → 论证分析 → 总结建议）"],
            "word_target": {"min": 120, "max": 180, "unit": "words"},
            "hint": "首段点题，中间段用具体校园学习场景论证（切勿过度依赖 AI），尾段给出平衡建议。",
            "rubric": ["切题与观点明确 (+5分)", "逻辑衔接与分段清晰 (+5分)", "词汇句式多样性与语法准确 (+5分)"],
            "answer": "范文要点：Digital tools boost efficiency, yet independent reflection builds genuine mastery. Combining smart quizzes with deliberate self-testing ensures lasting academic growth.",
        }

    return {
        "prompt": f"【{section_name} · 第 {n} 题】结合「{topic}」要点，写出完整分析与关键推导步骤。",
        "sections": ["核心依据 / 公式", "完整推导与结论"],
        "word_target": {"min": 60, "max": 300, "unit": "chars"},
        "hint": "先写判定条件或公式，再分步给出结论。",
        "rubric": ["结构清晰、分步作答 (+50%)", "核心依据准确无遗漏 (+50%)"],
        "answer": "按采分点分步书写，避免跳过关键前提。",
    }
