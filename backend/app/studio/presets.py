"""
ScholarPilot 万能动态学习画布 2.0：内置全真模拟考蓝图模板与预置题库/教材目录
"""

import json
import sqlite3
from typing import Any

from app.database import now_iso
from app.studio.atoms import compute_subtitle

# 内置全真模拟考蓝图模板库（供前端「新建 → 精选模板」一键克隆建卷）
STUDIO_BLUEPRINT_TEMPLATES: list[dict[str, Any]] = [
    {
        "key": "subject1_mock",
        "nav_label": "🚗 科目一模考",
        "title": "驾照科目一全真模拟考",
        "badge": "100题 · 45分钟 · 90分及格",
        "description": "严格还原 C1/C2 科目一考场规则：60 单选 + 40 判断，含交通标志图示，选完自动跳题。",
        "features": {
            "timerSeconds": 2700,
            "tts": False,
            "hint": True,
            "photoUpload": False,
            "sympyVerified": False,
            "examMode": "exam",
            "passScore": 90,
            "autoNext": True,
            "strictListening": False,
            "scoreScale": 0,
        },
        "sections": [
            {"id": "tpl_s1_1", "name": "一、交通法规与标志单选", "atomType": "choice", "count": 60, "pointsEach": 1},
            {"id": "tpl_s1_2", "name": "二、安全文明驾驶判断", "atomType": "judge", "count": 40, "pointsEach": 1},
        ],
    },
    {
        "key": "cet4_mock",
        "nav_label": "🎧 四级全真模考",
        "title": "英语四级（CET-4）全真模拟卷",
        "badge": "5大题型 · 125分钟 · 710分制",
        "description": "涵盖写作、双声道限播听力、选词填空、分屏仔细阅读与段落翻译，支持 AI 英文作文阅卷与 425 过线折算。",
        "features": {
            "timerSeconds": 7500,
            "tts": True,
            "hint": True,
            "photoUpload": False,
            "sympyVerified": False,
            "examMode": "exam",
            "passScore": 425,
            "autoNext": False,
            "strictListening": True,
            "scoreScale": 710,
        },
        "sections": [
            {"id": "tpl_cet_1", "name": "Part I Writing", "atomType": "essay", "count": 1, "pointsEach": 15},
            {"id": "tpl_cet_2", "name": "Part II Listening", "atomType": "listening", "count": 4, "pointsEach": 8},
            {"id": "tpl_cet_3", "name": "Part III Banked Cloze", "atomType": "cloze", "count": 1, "pointsEach": 13},
            {"id": "tpl_cet_4", "name": "Part IV Reading", "atomType": "reading", "count": 4, "pointsEach": 6},
            {"id": "tpl_cet_5", "name": "Part V Translation", "atomType": "essay", "count": 1, "pointsEach": 16},
        ],
    },
    {
        "key": "calculus_mock",
        "nav_label": "📐 高数期末模考",
        "title": "高等数学期末全真模拟",
        "badge": "12题 · 90分钟 · 60分及格",
        "description": "单选 + 填空 + 计算证明大题，支持草稿拍照批步骤分。",
        "features": {
            "timerSeconds": 5400,
            "tts": False,
            "hint": True,
            "photoUpload": True,
            "sympyVerified": True,
            "examMode": "exam",
            "passScore": 60,
            "autoNext": False,
            "strictListening": False,
            "scoreScale": 0,
        },
        "sections": [
            {"id": "tpl_calc_1", "name": "一、单选题", "atomType": "choice", "count": 5, "pointsEach": 4},
            {"id": "tpl_calc_2", "name": "二、填空题", "atomType": "blank", "count": 4, "pointsEach": 5},
            {"id": "tpl_calc_3", "name": "三、计算与证明", "atomType": "essay", "count": 3, "pointsEach": 20},
        ],
    },
    {
        "key": "law_mock",
        "nav_label": "⚖️ 法考全题型联练",
        "title": "法考客观（含多选）+ 主观联练",
        "badge": "13题 · 60分钟 · 60分及格",
        "description": "覆盖单选、多选、判断与三段论案例大题，训练完整法律分析闭环。",
        "features": {
            "timerSeconds": 3600,
            "tts": False,
            "hint": True,
            "photoUpload": False,
            "sympyVerified": False,
            "examMode": "exam",
            "passScore": 60,
            "autoNext": False,
            "strictListening": False,
            "scoreScale": 0,
        },
        "sections": [
            {"id": "tpl_law_1", "name": "一、单项选择题", "atomType": "choice", "count": 5, "pointsEach": 6},
            {"id": "tpl_law_2", "name": "二、多项选择题", "atomType": "multi_choice", "count": 3, "pointsEach": 10},
            {"id": "tpl_law_3", "name": "三、判断题", "atomType": "judge", "count": 4, "pointsEach": 5},
            {"id": "tpl_law_4", "name": "四、案例分析", "atomType": "essay", "count": 1, "pointsEach": 20},
        ],
    },
]


def _default_tongji_chapters() -> list[dict[str, Any]]:
    """完整的同济第七版《高等数学》上册第 1~7 章标准目录，方便用户自由圈定任意考试范围。"""
    return [
        {
            "name": "第 1 章 函数与极限",
            "sections": [
                {"title": "1.1 映射与函数", "status": "know", "chars": 80},
                {"title": "1.2 数列的极限", "status": "must", "chars": 95},
                {"title": "1.3 函数的极限", "status": "must", "chars": 95},
                {"title": "1.4 无穷小与无穷大", "status": "must", "chars": 90},
                {"title": "1.5 极限运算法则与等价无穷小替换", "status": "must", "chars": 110},
                {"title": "1.6 极限存在准则与两个重要极限", "status": "must", "chars": 115},
                {"title": "1.8 函数的连续性与间断点", "status": "must", "chars": 105},
                {"title": "1.10 闭区间上连续函数的性质", "status": "must", "chars": 100},
            ],
        },
        {
            "name": "第 2 章 导数与微分",
            "sections": [
                {"title": "2.1 导数概念", "status": "must", "chars": 95},
                {"title": "2.2 函数的求导法则", "status": "must", "chars": 100},
                {"title": "2.3 高阶导数", "status": "know", "chars": 85},
                {"title": "2.4 隐函数及由参数方程所确定的函数的导数", "status": "must", "chars": 110},
                {"title": "2.5 函数的微分", "status": "know", "chars": 85},
            ],
        },
        {
            "name": "第 3 章 微分中值定理与导数的应用",
            "sections": [
                {"title": "3.1 微分中值定理（罗尔/拉格朗日/柯西）", "status": "must", "chars": 125},
                {"title": "3.2 洛必达法则", "status": "must", "chars": 100},
                {"title": "3.3 泰勒公式", "status": "must", "chars": 120},
                {"title": "3.4 函数的单调性与曲线的凹凸性", "status": "must", "chars": 100},
                {"title": "3.5 函数的极值与最大值最小值", "status": "must", "chars": 110},
                {"title": "3.7 曲率（工程选学）", "status": "skip", "chars": 80},
            ],
        },
        {
            "name": "第 4 章 不定积分",
            "sections": [
                {"title": "4.1 不定积分的概念与性质", "status": "know", "chars": 90},
                {"title": "4.2 换元积分法", "status": "know", "chars": 110},
                {"title": "4.3 分部积分法", "status": "know", "chars": 110},
                {"title": "4.4 有理函数的积分", "status": "skip", "chars": 95},
            ],
        },
        {
            "name": "第 5 章 定积分",
            "sections": [
                {"title": "5.1 定积分的概念与性质", "status": "know", "chars": 95},
                {"title": "5.2 微积分基本公式", "status": "know", "chars": 105},
                {"title": "5.3 定积分的换元法和分部积分法", "status": "know", "chars": 115},
                {"title": "5.4 反常积分", "status": "skip", "chars": 95},
            ],
        },
        {
            "name": "第 6 章 定积分的应用",
            "sections": [
                {"title": "6.2 定积分在几何学上的应用（面积/体积/弧长）", "status": "skip", "chars": 110},
                {"title": "6.3 定积分在物理学上的应用", "status": "skip", "chars": 90},
            ],
        },
        {
            "name": "第 7 章 微分方程",
            "sections": [
                {"title": "7.1 微分方程的基本概念", "status": "skip", "chars": 85},
                {"title": "7.2 可分离变量的微分方程", "status": "skip", "chars": 95},
                {"title": "7.4 一阶线性微分方程", "status": "skip", "chars": 105},
                {"title": "7.7 常系数齐次线性微分方程", "status": "skip", "chars": 105},
                {"title": "7.8 常系数非齐次线性微分方程", "status": "skip", "chars": 115},
            ],
        },
    ]


def _get_default_presets() -> list[dict[str, Any]]:
    """返回全部内置高质量学习工具与全真模拟考预设清单。"""
    return [
        {
            "tool_key": "subject1_mock",
            "nav_label": "🚗 科目一模考",
            "title": "驾照科目一全真模拟考",
            "features": {
                "timerSeconds": 2700,
                "tts": False,
                "hint": True,
                "photoUpload": False,
                "sympyVerified": False,
                "examMode": "exam",
                "passScore": 90,
                "autoNext": True,
                "strictListening": False,
                "scoreScale": 0,
            },
            "sections": [
                {
                    "id": "sec_s1_choice",
                    "name": "一、交通法规与标志单选",
                    "atomType": "choice",
                    "count": 60,
                    "pointsEach": 1,
                    "sampleItems": [
                        {
                            "prompt": "驾驶机动车在道路上看到前方路口设置如图所示标志时，表示什么含义？",
                            "sign_code": "no_entry",
                            "visual_caption": "禁令标志：红底白横杠",
                            "options": ["A. 禁止驶入", "B. 禁止通行", "C. 减速让行", "D. 禁止停车"],
                            "correct_index": 0,
                            "hint": "红底白横杠 = 禁止驶入（通常设在单行道出口或禁入路段）。",
                            "answer": "选 A：红底中间一道白横杠为“禁止驶入”，白底红圈才是“禁止通行”。",
                        },
                        {
                            "prompt": "看到路口设置如图所示标志，驾驶人应当如何操作？",
                            "sign_code": "yield",
                            "visual_caption": "禁令标志：倒三角形",
                            "options": ["A. 必须停车观察后再起步", "B. 减速慢行，让干道车辆优先通行", "C. 加速通过路口", "D. 禁止左转弯"],
                            "correct_index": 1,
                            "hint": "倒三角形中间写“让”是减速让行；八角形写“停”才是停车让行。",
                            "answer": "选 B：倒三角“让”标志为减速让行，应减速确认主干道安全后让行。",
                        },
                        {
                            "prompt": "驾驶机动车在没有中心线的城市道路上行驶，最高车速不得超过多少？",
                            "options": ["A. 每小时 30 公里", "B. 每小时 40 公里", "C. 每小时 50 公里", "D. 每小时 70 公里"],
                            "correct_index": 0,
                            "hint": "口诀：无中心线城 3 公 4，有中心线城 5 公 7。",
                            "answer": "选 A：没有道路中心线的道路，城市道路最高 30 km/h，公路最高 40 km/h。",
                        },
                        {
                            "prompt": "前方路口设有如图所示标志时，该路段允许的最高时速为多少？",
                            "sign_code": "speed_limit_60",
                            "visual_caption": "限速标志",
                            "options": ["A. 最低时速 60 公里", "B. 建议时速 60 公里", "C. 最高时速不得超过 60 公里", "D. 前方 60 米限速"],
                            "correct_index": 2,
                            "hint": "红圈白底黑字代表最高限速；蓝底白字才是最低限速。",
                            "answer": "选 C：红圈限速标志表示该路段最高行驶速度不得超过 60 km/h。",
                        },
                        {
                            "prompt": "行车中遇到如图所示黄色警告标志时，驾驶人最应当注意什么？",
                            "sign_code": "school_zone",
                            "visual_caption": "警告标志",
                            "options": ["A. 注意行人横穿", "B. 前方可能有儿童穿行，应减速注意观察", "C. 禁止非机动车驶入", "D. 前方为步行街禁止鸣笛"],
                            "correct_index": 1,
                            "hint": "两人背书包奔跑造型 = 注意儿童（常见于学校、幼儿园附近）。",
                            "answer": "选 B：黄色三角形内两人牵手奔跑为“注意儿童”标志。",
                        },
                        {
                            "prompt": "驾驶机动车通过有如图所示标志的路口时，以下哪种行为是被禁止的？",
                            "sign_code": "no_left_turn",
                            "visual_caption": "禁令标志",
                            "options": ["A. 直行", "B. 右转弯", "C. 向左转弯或掉头", "D. 减速通过"],
                            "correct_index": 2,
                            "hint": "禁左同时隐含禁止掉头（除非另有掉头许可）。",
                            "answer": "选 C：禁止左转弯标志表示前方路口禁止一切车辆向左转弯（且通常同时禁止掉头）。",
                        },
                    ],
                },
                {
                    "id": "sec_s1_judge",
                    "name": "二、安全文明驾驶判断",
                    "atomType": "judge",
                    "count": 40,
                    "pointsEach": 1,
                    "sampleItems": [
                        {
                            "prompt": "驾驶机动车在高速公路上行驶时，如遇前方错过出口，可以就近在行车道停车后倒车返回。",
                            "correct_judge": False,
                            "hint": "高速公路倒车、逆行、穿越中央分隔带掉头一次记 12 分。",
                            "answer": "错误：严禁在高速公路上倒车、逆行，应继续行驶至下一出口再驶离。",
                        },
                        {
                            "prompt": "驾驶人因服兵役、出国（境）等原因无法在规定时间内办理驾驶证期满换证的，可以向核发地车辆管理所申请延期办理。",
                            "correct_judge": True,
                            "hint": "延期期限最长不超过三年，延期期间不得驾驶机动车。",
                            "answer": "正确：依法可申请延期换证，但延期期间禁止驾车。",
                        },
                        {
                            "prompt": "夜间驾驶机动车在窄路、窄桥与非机动车会车时，应当持续使用远光灯提醒对方靠边避让。",
                            "correct_judge": False,
                            "hint": "远光灯会导致对向人眼瞬间致盲，极其危险。",
                            "answer": "错误：夜间会车或遇非机动车应改用近光灯，并减速靠右通行。",
                        },
                        {
                            "prompt": "饮酒后或者醉酒驾驶机动车发生重大交通事故，构成犯罪的，依法追究刑事责任，并由公安机关交通管理部门吊销机动车驾驶证，终生不得重新取得。",
                            "correct_judge": True,
                            "hint": "“酒驾+重大事故+构成犯罪”直接终生禁驾。",
                            "answer": "正确：符合《道路交通安全法》第九十一条规定，终生不得重新取得驾驶证。",
                        },
                    ],
                },
            ],
        },
        {
            "tool_key": "cet4_mock",
            "nav_label": "🎧 四级全真模考",
            "title": "英语四级（CET-4）全真模拟卷",
            "features": {
                "timerSeconds": 7500,
                "tts": True,
                "hint": True,
                "photoUpload": False,
                "sympyVerified": False,
                "examMode": "exam",
                "passScore": 425,
                "autoNext": False,
                "strictListening": True,
                "scoreScale": 710,
            },
            "sections": [
                {
                    "id": "sec_cet4_writing",
                    "name": "Part I Writing",
                    "atomType": "essay",
                    "count": 1,
                    "pointsEach": 15,
                    "sampleItems": [
                        {
                            "prompt": "Directions: For this part, you are allowed 30 minutes to write a short essay on how college students should cultivate independent learning habits in the age of AI. You should write at least 120 words but no more than 180 words.",
                            "sections": ["Essay Writing (120–180 words)"],
                            "word_target": {"min": 120, "max": 180, "unit": "words"},
                            "hint": "建议三段式：1. AI 时代学习方式的变化；2. 独立思考与主动练习为何不可替代；3. 具体建议。",
                            "rubric": ["紧扣独立学习与 AI 平衡 (+5分)", "结构连贯、衔接词恰当 (+5分)", "语言准确、词汇句式多样 (+5分)"],
                            "answer": "Sample Outline: While AI tools streamline information retrieval, genuine competence relies on independent problem-solving. By setting clear study scopes and testing themselves regularly, students can turn technology into a reliable learning partner rather than a crutch.",
                        }
                    ],
                },
                {
                    "id": "sec_cet4_listening",
                    "name": "Part II Listening",
                    "atomType": "listening",
                    "count": 4,
                    "pointsEach": 8,
                    "sampleItems": [
                        {
                            "group_id": "cet4_l1",
                            "audio_title": "Conversation 1 · Campus Workshop",
                            "audio_script": "M: Hi Sarah, are you still going to the academic writing workshop this Thursday afternoon?\nW: I really wanted to, Mark, but our biology professor scheduled an extra lab session at 2 p.m. Are they recording the workshop?\nM: Yes, the writing center will upload the video slides on Friday morning, and they are holding a repeat session next Tuesday.\nW: Great! I'll attend the repeat session next Tuesday so I can ask questions in person.",
                            "max_plays": 1,
                            "prompt": "Why can't the woman attend the workshop this Thursday?",
                            "options": [
                                "A. She has an extra biology lab session.",
                                "B. She has to finish a biology term paper.",
                                "C. She prefers watching the video at home.",
                                "D. She signed up too late for a seat.",
                            ],
                            "correct_index": 0,
                            "hint": "留意转折词 but 后女生解释的时间冲突原因。",
                            "answer": "选 A：Sarah 说生物老师周四下午 2 点加了一节实验课。",
                        },
                        {
                            "group_id": "cet4_l1",
                            "audio_title": "Conversation 1 · Campus Workshop",
                            "audio_script": "M: Hi Sarah, are you still going to the academic writing workshop this Thursday afternoon?\nW: I really wanted to, Mark, but our biology professor scheduled an extra lab session at 2 p.m. Are they recording the workshop?\nM: Yes, the writing center will upload the video slides on Friday morning, and they are holding a repeat session next Tuesday.\nW: Great! I'll attend the repeat session next Tuesday so I can ask questions in person.",
                            "max_plays": 1,
                            "prompt": "What does the woman decide to do in the end?",
                            "options": [
                                "A. Borrow Mark's handwritten notes.",
                                "B. Attend the repeat session next Tuesday.",
                                "C. Watch only the Friday video slides.",
                                "D. Email the professor for exemption.",
                            ],
                            "correct_index": 1,
                            "hint": "听最后一句决定：attend the repeat session next Tuesday。",
                            "answer": "选 B：她决定下周二去线下重开场次以便当面提问。",
                        },
                        {
                            "group_id": "cet4_l2",
                            "audio_title": "News Report · Urban Micro-Forests",
                            "audio_script": "Narrator: Several European cities have started planting dense 'micro-forests' the size of a tennis court inside crowded neighborhoods. According to a new urban ecology survey, these native mini-woods grow up to ten times faster than conventional parks and cool surrounding streets by nearly two degrees Celsius during heatwaves.",
                            "max_plays": 1,
                            "prompt": "What is one notable feature of urban micro-forests mentioned in the report?",
                            "options": [
                                "A. They require imported tropical trees.",
                                "B. They grow much faster than conventional parks.",
                                "C. They are built only outside city borders.",
                                "D. They replace public sports stadiums.",
                            ],
                            "correct_index": 1,
                            "hint": "注意数字比较：grow up to ten times faster than conventional parks。",
                            "answer": "选 B：微型森林的生长速度是传统公园的十倍，且能有效降温。",
                        },
                        {
                            "group_id": "cet4_l2",
                            "audio_title": "News Report · Urban Micro-Forests",
                            "audio_script": "Narrator: Several European cities have started planting dense 'micro-forests' the size of a tennis court inside crowded neighborhoods. According to a new urban ecology survey, these native mini-woods grow up to ten times faster than conventional parks and cool surrounding streets by nearly two degrees Celsius during heatwaves.",
                            "max_plays": 1,
                            "prompt": "How large is a typical urban micro-forest described in the news?",
                            "options": [
                                "A. About the size of a football stadium.",
                                "B. About the size of a city block.",
                                "C. About the size of a tennis court.",
                                "D. Less than ten square meters.",
                            ],
                            "correct_index": 2,
                            "hint": "首句比喻：the size of a tennis court。",
                            "answer": "选 C：报道提到它大概只有网球场大小。",
                        },
                    ],
                },
                {
                    "id": "sec_cet4_cloze",
                    "name": "Part III Banked Cloze",
                    "atomType": "cloze",
                    "count": 1,
                    "pointsEach": 13,
                    "sampleItems": [
                        {
                            "passage_title": "Section A · Banked Cloze (选词填空)",
                            "passage": (
                                "In recent years, public libraries have quietly transformed from silent book warehouses into vibrant "
                                "community hubs. While printed volumes remain [1] to their mission, many libraries now offer "
                                "digital media labs, language corners, and career workshops. Visitors can [2] free online courses "
                                "or reserve quiet pods for remote interviews. Librarians report that such services particularly [3] "
                                "young job seekers and lifelong learners who lack steady office spaces. By adapting to changing "
                                "social needs without losing their core values, libraries continue to [4] equal access to knowledge "
                                "for every citizen, proving far more [5] than critics once predicted."
                            ),
                            "word_bank": [
                                "A. essential",
                                "B. access",
                                "C. benefit",
                                "D. promote",
                                "E. adaptable",
                                "F. obsolete",
                                "G. restrict",
                                "H. reluctant",
                            ],
                            "blanks": [
                                {"index": 1, "correct_key": "A", "explanation": "remain essential to... 对其使命仍然至关重要。"},
                                {"index": 2, "correct_key": "B", "explanation": "access free online courses 获取免费在线课程。"},
                                {"index": 3, "correct_key": "C", "explanation": "benefit young job seekers 使年轻求职者受益。"},
                                {"index": 4, "correct_key": "D", "explanation": "promote equal access 促进平等获取知识。"},
                                {"index": 5, "correct_key": "E", "explanation": "far more adaptable 比批评者预言的更具适应性。"},
                            ],
                            "hint": "第 1、5 空需要形容词，第 2、3、4 空需要动词原形，结合积极语境排除贬义词 obsolete/restrict/reluctant。",
                            "answer": "标准答案：1-A essential, 2-B access, 3-C benefit, 4-D promote, 5-E adaptable。",
                        }
                    ],
                },
                {
                    "id": "sec_cet4_reading",
                    "name": "Part IV Reading",
                    "atomType": "reading",
                    "count": 4,
                    "pointsEach": 6,
                    "sampleItems": [
                        {
                            "group_id": "cet4_r1",
                            "passage_title": "Passage One · The Myth of Multitasking",
                            "passage": (
                                "Many students pride themselves on juggling lecture notes, chat notifications, and background videos "
                                "all at once. Yet neuroscience experiments consistently show that the human brain does not truly "
                                "perform two demanding cognitive tasks simultaneously. Instead, it switches rapidly between them.\n\n"
                                "Each switch carries a hidden 'attention residue': part of your mental bandwidth remains stuck on "
                                "the previous message for up to twenty minutes after you return to your textbook. Over a two-hour "
                                "study block, frequent phone checks can cut effective comprehension by nearly a third.\n\n"
                                "Fortunately, simple environmental tweaks reverse most of the damage. Placing the phone in another "
                                "room, silencing non-urgent alerts, and studying in focused 40-minute sprints allow working memory "
                                "to consolidate complex concepts deeply."
                            ),
                            "prompt": "What happens in the brain when people think they are multitasking?",
                            "options": [
                                "A. It switches rapidly between tasks rather than running them truly in parallel.",
                                "B. It doubles its working memory capacity automatically.",
                                "C. It permanently erases the first task from short-term memory.",
                                "D. It processes background videos faster than text.",
                            ],
                            "correct_index": 0,
                            "hint": "定位第一段末句：Instead, it switches rapidly between them。",
                            "answer": "选 A：大脑并非真正并行处理两项高负荷认知任务，而是在任务间快速切换。",
                        },
                        {
                            "group_id": "cet4_r1",
                            "passage_title": "Passage One · The Myth of Multitasking",
                            "passage": (
                                "Many students pride themselves on juggling lecture notes, chat notifications, and background videos "
                                "all at once. Yet neuroscience experiments consistently show that the human brain does not truly "
                                "perform two demanding cognitive tasks simultaneously. Instead, it switches rapidly between them.\n\n"
                                "Each switch carries a hidden 'attention residue': part of your mental bandwidth remains stuck on "
                                "the previous message for up to twenty minutes after you return to your textbook. Over a two-hour "
                                "study block, frequent phone checks can cut effective comprehension by nearly a third.\n\n"
                                "Fortunately, simple environmental tweaks reverse most of the damage. Placing the phone in another "
                                "room, silencing non-urgent alerts, and studying in focused 40-minute sprints allow working memory "
                                "to consolidate complex concepts deeply."
                            ),
                            "prompt": "What does 'attention residue' in Paragraph 2 refer to?",
                            "options": [
                                "A. The total time spent turning off notifications.",
                                "B. Leftover focus still tied to an earlier interruption.",
                                "C. Extra energy gained after taking a short break.",
                                "D. Background noise inside a crowded library.",
                            ],
                            "correct_index": 1,
                            "hint": "定位冒号后的同位语解释：part of your mental bandwidth remains stuck on the previous message。",
                            "answer": "选 B：注意力残留指回到课本后仍被上一条消息占据的脑力带宽。",
                        },
                        {
                            "group_id": "cet4_r1",
                            "passage_title": "Passage One · The Myth of Multitasking",
                            "passage": (
                                "Many students pride themselves on juggling lecture notes, chat notifications, and background videos "
                                "all at once. Yet neuroscience experiments consistently show that the human brain does not truly "
                                "perform two demanding cognitive tasks simultaneously. Instead, it switches rapidly between them.\n\n"
                                "Each switch carries a hidden 'attention residue': part of your mental bandwidth remains stuck on "
                                "the previous message for up to twenty minutes after you return to your textbook. Over a two-hour "
                                "study block, frequent phone checks can cut effective comprehension by nearly a third.\n\n"
                                "Fortunately, simple environmental tweaks reverse most of the damage. Placing the phone in another "
                                "room, silencing non-urgent alerts, and studying in focused 40-minute sprints allow working memory "
                                "to consolidate complex concepts deeply."
                            ),
                            "prompt": "According to the passage, frequent phone checks during a two-hour study block may:",
                            "options": [
                                "A. improve reading speed by twenty percent.",
                                "B. reduce effective comprehension by almost one-third.",
                                "C. have no measurable effect on simple textbooks.",
                                "D. help students remember notifications longer.",
                            ],
                            "correct_index": 1,
                            "hint": "定位第二段末句：cut effective comprehension by nearly a third。",
                            "answer": "选 B：频繁看手机会使有效理解力下降近三分之一。",
                        },
                        {
                            "group_id": "cet4_r1",
                            "passage_title": "Passage One · The Myth of Multitasking",
                            "passage": (
                                "Many students pride themselves on juggling lecture notes, chat notifications, and background videos "
                                "all at once. Yet neuroscience experiments consistently show that the human brain does not truly "
                                "perform two demanding cognitive tasks simultaneously. Instead, it switches rapidly between them.\n\n"
                                "Each switch carries a hidden 'attention residue': part of your mental bandwidth remains stuck on "
                                "the previous message for up to twenty minutes after you return to your textbook. Over a two-hour "
                                "study block, frequent phone checks can cut effective comprehension by nearly a third.\n\n"
                                "Fortunately, simple environmental tweaks reverse most of the damage. Placing the phone in another "
                                "room, silencing non-urgent alerts, and studying in focused 40-minute sprints allow working memory "
                                "to consolidate complex concepts deeply."
                            ),
                            "prompt": "Which measure does the author recommend in the last paragraph?",
                            "options": [
                                "A. Listening to background lectures while texting.",
                                "B. Placing the phone in a separate room and studying in 40-minute sprints.",
                                "C. Checking messages every five minutes as a reward.",
                                "D. Avoiding all digital textbooks during exams.",
                            ],
                            "correct_index": 1,
                            "hint": "看末段列举的三项具体环境调整措施。",
                            "answer": "选 B：把手机放到另一间屋子、关闭非紧急通知、进行 40 分钟专注冲刺。",
                        },
                    ],
                },
                {
                    "id": "sec_cet4_trans",
                    "name": "Part V Translation",
                    "atomType": "essay",
                    "count": 1,
                    "pointsEach": 16,
                    "sampleItems": [
                        {
                            "prompt": "Directions: For this part, you are allowed 30 minutes to translate a passage from Chinese into English.\n\n近年来，越来越多中国高校图书馆推行“24 小时自习空间”与智慧借阅系统，不仅方便了学生随时检索学术文献，也营造了更加开放、包容的校园学习氛围。",
                            "sections": ["English Translation"],
                            "word_target": {"min": 45, "max": 110, "unit": "words"},
                            "hint": "核心词参考：智慧借阅系统 smart borrowing system；检索文献 retrieve academic literature；开放包容 open and inclusive。",
                            "rubric": ["“推行/智慧借阅/检索文献”核心语义完整 (+6分)", "现在完成时/非谓语衔接自然 (+5分)", "地道英文表达与拼写准确 (+5分)"],
                            "answer": "In recent years, an increasing number of Chinese university libraries have introduced 24-hour study spaces and smart borrowing systems. These initiatives not only make it convenient for students to retrieve academic literature at any time, but also foster a more open and inclusive learning atmosphere on campus.",
                        }
                    ],
                },
            ],
        },
        {
            "tool_key": "cet4",
            "nav_label": "📖 四级单词",
            "title": "四级高频词汇",
            "features": {"timerSeconds": 0, "tts": True, "hint": True, "photoUpload": False, "sympyVerified": False, "examMode": "practice", "passScore": 0, "autoNext": False, "strictListening": False, "scoreScale": 0},
            "sections": [
                {
                    "id": "sec_cet4_1",
                    "name": "核心高频词",
                    "atomType": "flashcard",
                    "count": 10,
                    "pointsEach": 10,
                    "sampleItems": [
                        {"prompt": "resilient  /rɪˈzɪliənt/", "tts_text": "resilient", "hint": "re(回)+sil(跳)→有韧性的", "answer": "adj. 有弹性的；能迅速恢复的\n例句：Learners are resilient after setbacks."},
                        {"prompt": "ambiguous  /æmˈbɪɡjuəs/", "tts_text": "ambiguous", "hint": "ambi(两边)+ag(走)→模棱两可", "answer": "adj. 模棱两可的；含糊不清的\n例句：The wording was ambiguous."},
                        {"prompt": "ubiquitous  /juːˈbɪkwɪtəs/", "tts_text": "ubiquitous", "hint": "ubi(到处)→无处不在的", "answer": "adj. 无所不在的\n例句：Smartphones are ubiquitous on campus."},
                        {"prompt": "pragmatic  /præɡˈmætɪk/", "tts_text": "pragmatic", "hint": "pragma(行动)→务实的", "answer": "adj. 务实的；讲究实际的\n例句：We took a pragmatic approach."},
                        {"prompt": "inevitable  /ɪnˈevɪtəbl/", "tts_text": "inevitable", "hint": "in(不)+evit(避开)→不可避免", "answer": "adj. 不可避免的\n例句：Change is inevitable in technology."},
                        {"prompt": "coherent  /kəʊˈhɪərənt/", "tts_text": "coherent", "hint": "co(共同)+her(粘)→条理清晰的", "answer": "adj. 连贯的；条理清晰的\n例句：Write a coherent essay."},
                        {"prompt": "allocate  /ˈæləkeɪt/", "tts_text": "allocate", "hint": "al+loc(地方)→分配到各处", "answer": "v. 分配；拨出\n例句：Allocate 30 minutes to reading."},
                        {"prompt": "plausible  /ˈplɔːzəbl/", "tts_text": "plausible", "hint": "plaus(鼓掌)→貌似有理的", "answer": "adj. 看似合理的；说得通的\n例句：That sounds like a plausible plan."},
                        {"prompt": "scrutinize  /ˈskruːtənaɪz/", "tts_text": "scrutinize", "hint": "细查每一个角落", "answer": "v. 仔细检查；审视\n例句：Scrutinize every assumption."},
                        {"prompt": "versatile  /ˈvɜːsətaɪl/", "tts_text": "versatile", "hint": "vers(转)→多才多艺的", "answer": "adj. 多才多艺的；通用的\n例句：A versatile learning canvas."},
                    ],
                }
            ],
        },
        {
            "tool_key": "calculus",
            "nav_label": "📐 高数模考",
            "title": "高数期末模拟卷",
            "features": {"timerSeconds": 5400, "tts": False, "hint": True, "photoUpload": True, "sympyVerified": True, "examMode": "exam", "passScore": 60, "autoNext": False, "strictListening": False, "scoreScale": 0},
            "sections": [
                {
                    "id": "sec_calc_1",
                    "name": "一、单选题",
                    "atomType": "choice",
                    "count": 5,
                    "pointsEach": 4,
                    "sampleItems": [
                        {"prompt": "求极限 lim(x→0) (sin x - x) / x³ 的值：", "math": "lim (x → 0) [ (sin x - x) / x³ ] = ?", "options": ["A. 0", "B. -1/6", "C. 1/6", "D. -1/2"], "correct_index": 1, "hint": "用 sin x = x - x³/6 + o(x³) 泰勒展开。", "answer": "分子剩 -x³/6，除以 x³ 得 -1/6。"},
                        {"prompt": "闭区间连续、开区间可导且 f(a)=f(b)，必有 f'(ξ)=0，这是：", "math": "f(a)=f(b) ⇒ ∃ξ∈(a,b), f'(ξ)=0", "options": ["A. 拉格朗日", "B. 柯西", "C. 罗尔定理", "D. 积分中值"], "correct_index": 2, "hint": "两端同高必有平坡。", "answer": "罗尔定理要求闭连续、开可导且端点相等。"},
                        {"prompt": "当 x→0 时，与 1 - cos x 等价的无穷小是：", "math": "1 - cos x ~ ?", "options": ["A. x", "B. x² / 2", "C. x²", "D. sin x"], "correct_index": 1, "hint": "半角公式 1 - cos x = 2sin²(x/2)。", "answer": "2(x/2)² = x²/2。"},
                        {"prompt": "函数 y = x·e⁻ˣ 的极大值点为：", "math": "y' = (1 - x)e⁻ˣ", "options": ["A. x = 0", "B. x = 1", "C. x = -1", "D. x = e"], "correct_index": 1, "hint": "令导数为 0 检查左右正负。", "answer": "x<1 时 y'>0，x>1 时 y'<0，故 x=1 为极大值点。"},
                        {"prompt": "定积分 ∫₋₁¹ (x³ + cos x) dx 中奇函数部分积分值为：", "math": "∫₋ₐᵃ odd(x) dx", "options": ["A. 0", "B. 1", "C. 2", "D. 2 sin 1"], "correct_index": 0, "hint": "对称区间上奇函数积分为零。", "answer": "x³ 为奇函数，在 [-1,1] 上积分为 0。"},
                    ],
                },
                {
                    "id": "sec_calc_2",
                    "name": "二、填空题",
                    "atomType": "blank",
                    "count": 4,
                    "pointsEach": 5,
                    "sampleItems": [
                        {"prompt": "重要极限：lim(x→∞) (1 + 1/x)ˣ = （ ____ ）。", "blank_answer": "e", "hint": "自然对数的底。", "answer": "重要极限直接等于 e。"},
                        {"prompt": "若 ∫ f(x)dx = sin 2x + C，则 f(x) = （ ____ ）。", "blank_answer": "2cos2x", "hint": "对右边求导即可。", "answer": "(sin 2x)' = 2cos2x。"},
                        {"prompt": "曲线 y = x² 在点 (1, 1) 处的切线斜率为（ ____ ）。", "blank_answer": "2", "hint": "求 y'=2x 代入 x=1。", "answer": "y'(1) = 2×1 = 2。"},
                        {"prompt": "幂级数展开中 ln(1 + x) 当 x=0 处的导数值为（ ____ ）。", "blank_answer": "1", "hint": "1/(1+x) 在 x=0 取值。", "answer": "1/(1+0) = 1。"},
                    ],
                },
                {
                    "id": "sec_calc_3",
                    "name": "三、计算证明",
                    "atomType": "essay",
                    "count": 3,
                    "pointsEach": 20,
                    "sampleItems": [
                        {"prompt": "求不定积分 ∫ x · eˣ dx，写出分部积分全过程。", "math": "∫ x · eˣ dx", "sections": ["分部设定 u 与 dv", "完整求解与结果"], "hint": "口诀：反对幂指三，把 eˣ 凑进微分。", "rubric": ["正确写出 uv - ∫vdu (+10分)", "得 (x-1)eˣ + C (+10分)"], "answer": "原式 = x·eˣ - ∫eˣ dx = (x - 1)eˣ + C。"},
                        {"prompt": "证明方程 x³ - 3x + 1 = 0 在区间 (0, 1) 内至少有一个实根。", "math": "f(0)·f(1) < 0", "sections": ["构造连续函数与端点值", "零点定理结论"], "hint": "分别计算 f(0) 与 f(1)。", "rubric": ["说明闭区间连续 (+8分)", "f(0)=1, f(1)=-1 异号 (+12分)"], "answer": "f(0)=1>0，f(1)=-1<0，由零点定理得证。"},
                        {"prompt": "求由抛物线 y = x² 与直线 y = x 所围成的平面图形面积。", "math": "S = ∫₀¹ (x - x²) dx", "sections": ["求交点确定积分限", "定积分计算面积"], "hint": "联立 x² = x 解出交点 0 与 1。", "rubric": ["交点 (0,0) 与 (1,1) (+8分)", "积分得 1/6 (+12分)"], "answer": "[x²/2 - x³/3]₀¹ = 1/2 - 1/3 = 1/6。"},
                    ],
                },
            ],
        },
        {
            "tool_key": "law",
            "nav_label": "⚖️ 法考案例",
            "title": "法考客观 + 主观联练",
            "features": {"timerSeconds": 1800, "tts": False, "hint": True, "photoUpload": False, "sympyVerified": False, "examMode": "practice", "passScore": 60, "autoNext": False, "strictListening": False, "scoreScale": 0},
            "sections": [
                {
                    "id": "sec_law_1",
                    "name": "一、判断题",
                    "atomType": "judge",
                    "count": 3,
                    "pointsEach": 10,
                    "sampleItems": [
                        {"prompt": "动产善意取得必须以受让人“善意且支付合理对价并完成交付”为前提。", "correct_judge": True, "hint": "回顾《民法典》第 311 条三要件。", "answer": "正确：缺一不可。"},
                        {"prompt": "普通个人在闲鱼偶尔转卖个人闲置物品，天然适用《消保法》退一赔三。", "correct_judge": False, "hint": "退一赔三针对的是“经营者”。", "answer": "错误：非持续营利经营者一般不适用惩罚性赔偿。"},
                        {"prompt": "限制民事行为能力人纯获利益的民事法律行为，无需法定代理人追认即有效。", "correct_judge": True, "hint": "纯获利益（如受赠无负担财产）直接有效。", "answer": "正确。"},
                    ],
                },
                {
                    "id": "sec_law_2",
                    "name": "二、三段论案例",
                    "atomType": "essay",
                    "count": 2,
                    "pointsEach": 35,
                    "sampleItems": [
                        {"prompt": "甲把电脑借给乙，乙市价卖给不知情的丙并交付。甲要求丙返还，是否支持？", "sections": ["1. 大前提（法律要件）", "2. 小前提（事实涵摄）", "3. 结论"], "hint": "无权处分 + 善意取得。", "rubric": ["点明无权处分 (+10分)", "善意取得三要件 (+15分)", "甲向乙追偿 (+10分)"], "answer": "不支持返还，丙善意取得所有权。"},
                        {"prompt": "张某网购标注“正品”的耳机收货后实为高仿，分析撤销权与赔偿边界。", "sections": ["1. 欺诈撤销分析", "2. 经营者身份界定", "3. 结论"], "hint": "先判断合同效力，再看赔偿主体的认定。", "rubric": ["欺诈可撤销 (+15分)", "区分普通个人与经营者 (+20分)"], "answer": "可因欺诈撤销退款，是否三倍赔偿取决于卖方是否属经营者。"},
                    ],
                },
            ],
        },
        {
            "tool_key": "tcm",
            "nav_label": "🌿 方剂填空",
            "title": "中医方剂歌诀填空",
            "features": {"timerSeconds": 0, "tts": False, "hint": True, "photoUpload": False, "sympyVerified": False, "examMode": "practice", "passScore": 0, "autoNext": False, "strictListening": False, "scoreScale": 0},
            "sections": [
                {
                    "id": "sec_tcm_1",
                    "name": "一、配伍填空",
                    "atomType": "blank",
                    "count": 5,
                    "pointsEach": 20,
                    "sampleItems": [
                        {"prompt": "【四君子汤】“四君子汤中和义，参苓（ ____ ）甘草比。”", "blank_answer": "白术", "hint": "益气健脾四味药。", "answer": "白术（健脾燥湿为臣）。"},
                        {"prompt": "【麻黄汤】“麻黄汤中用桂枝，杏仁（ ____ ）四般施。”", "blank_answer": "甘草", "hint": "调和诸药。", "answer": "甘草（炙甘草）。"},
                        {"prompt": "【四物汤】“四物地芍与（ ____ ），血家百病此方通。”", "blank_answer": "归芎", "hint": "当归、川芎两味合称。", "answer": "归芎（熟地、白芍、当归、川芎）。"},
                        {"prompt": "【六味地黄丸】“三补”为熟地、山茱萸与（ ____ ）。", "blank_answer": "山药", "hint": "补脾益肾常见药材。", "answer": "山药。"},
                        {"prompt": "【银翘散】辛凉平剂，君药为金银花与（ ____ ）。", "blank_answer": "连翘", "hint": "方名即含这两味君药。", "answer": "连翘。"},
                    ],
                }
            ],
        },
    ]


def seed_default_studio_data(conn: sqlite3.Connection) -> None:
    from app.studio.compiler import _insert_materialized_items
    """
    按 tool_key 幂等补齐默认预设工具与教材目录：
    即使用户数据库里已有旧数据，也能自动补齐「科目一模考」和「四级全真模考」，同时绝不覆盖已有数据。
    """
    ts = now_iso()
    for p in _get_default_presets():
        exists = conn.execute("SELECT 1 FROM studio_tools WHERE tool_key = ?", (p["tool_key"],)).fetchone()
        if exists:
            continue

        clean_secs = [
            {k: v for k, v in sec.items() if k != "sampleItems"}
            for sec in p["sections"]
        ]
        sub = compute_subtitle(clean_secs, p["features"])
        cur = conn.execute(
            """
            INSERT INTO studio_tools (
                tool_key, nav_label, title, subtitle, features_json,
                sections_json, syllabus_context, exam_state_json, is_preset, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, '', '{}', 1, ?, ?)
            """,
            (
                p["tool_key"],
                p["nav_label"],
                p["title"],
                sub,
                json.dumps(p["features"], ensure_ascii=False),
                json.dumps(clean_secs, ensure_ascii=False),
                ts,
                ts,
            ),
        )
        # 保证预置样题全部写入为 loaded=1，立即可考
        sample_total = sum(len(sec.get("sampleItems") or []) for sec in p["sections"])
        _insert_materialized_items(conn, int(cur.lastrowid), p["sections"], [], max(15, sample_total))

    syl_count = conn.execute("SELECT COUNT(*) FROM textbook_syllabi").fetchone()[0]
    if syl_count == 0:
        conn.execute(
            """
            INSERT INTO textbook_syllabi (book_title, chapters_json, style_notes, created_at, updated_at)
            VALUES (?, ?, '', ?, ?)
            """,
            ("同济第七版《高等数学》上册", json.dumps(_default_tongji_chapters(), ensure_ascii=False), ts, ts),
        )

