"""
ScholarPilot 轻量防遗忘复习调度引擎（FSRS 简化版）
根据用户每次抽背的 4 档反馈（1=没记住, 2=有点卡壳, 3=记牢了, 4=很熟练），
动态调整记忆稳定性与下次复习间隔天数，做到“快忘的时候才提醒重背”。
"""

from datetime import date, timedelta
from typing import Any


def schedule_next_review(
    rating: int,
    stability: float = 1.0,
    difficulty: float = 5.0,
    reps: int = 0,
    lapses: int = 0,
) -> dict[str, Any]:
    """
    计算一张记忆闪卡在本次复习后的新状态与下次复习日期。
    rating 说明（对应 ELI12 四个按钮）：
    - 1：没记住（稍后再考，当天重排）
    - 2：有点卡壳（明天再复习）
    - 3：记牢了（首次 4 天，后续按约 2.1 倍拉长间隔）
    - 4：很熟练（首次 9 天，后续按约 2.8 倍拉长间隔）
    """
    cur_stability = max(0.4, float(stability or 1.0))
    cur_diff = min(10.0, max(1.0, float(difficulty or 5.0)))
    cur_reps = int(reps or 0)
    cur_lapses = int(lapses or 0)

    if rating == 1:
        # 没记住：记录一次遗忘，稳定性减半，今天留在队列里稍后重抽
        new_lapses = cur_lapses + 1
        new_reps = cur_reps
        new_stability = max(0.4, round(cur_stability * 0.5, 2))
        new_diff = min(10.0, round(cur_diff + 0.8, 2))
        interval_days = 0
    elif rating == 2:
        # 有点卡壳：小幅拉长，保底明天复习
        new_lapses = cur_lapses
        new_reps = cur_reps + 1
        interval_days = max(1, min(6, round(cur_stability * 0.8)))
        new_stability = max(1.0, round(cur_stability * 1.25, 2))
        new_diff = min(10.0, round(cur_diff + 0.2, 2))
    elif rating == 3:
        # 记牢了：首次 4 天，之后稳步翻倍拉长
        new_lapses = cur_lapses
        new_reps = cur_reps + 1
        if cur_reps == 0:
            interval_days = 4
            new_stability = 4.0
        else:
            interval_days = max(4, min(180, round(cur_stability * 2.1)))
            new_stability = round(float(interval_days), 2)
        new_diff = max(1.0, round(cur_diff - 0.15, 2))
    else:
        # rating == 4 很熟练：首次 9 天，之后大幅拉长
        new_lapses = cur_lapses
        new_reps = cur_reps + 1
        if cur_reps == 0:
            interval_days = 9
            new_stability = 9.0
        else:
            interval_days = max(9, min(365, round(cur_stability * 2.8)))
            new_stability = round(float(interval_days), 2)
        new_diff = max(1.0, round(cur_diff - 0.4, 2))

    due_date = (date.today() + timedelta(days=interval_days)).isoformat()
    return {
        "stability": new_stability,
        "difficulty": new_diff,
        "reps": new_reps,
        "lapses": new_lapses,
        "interval_days": interval_days,
        "due_date": due_date,
    }
