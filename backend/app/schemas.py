"""
ScholarPilot 请求与响应数据校验模型（Pydantic v2）
统一约束前后端交互的数据格式，防止非法时间、非法周次或缺失字段进入数据库。
"""

from typing import Literal
from pydantic import BaseModel, Field


# ========================
# 一、系统设置与大模型配置
# ========================


class AppSettingsUpdate(BaseModel):
    """更新应用基础设置（开学日期、课前提醒分钟数、应用标题）。"""

    semester_start_date: str | None = Field(default=None, description="开学第一周周一日期，格式 YYYY-MM-DD")
    reminder_minutes_before: int | None = Field(default=None, ge=0, le=120, description="上课前多少分钟提醒")
    app_title: str | None = Field(default=None, min_length=1, max_length=60, description="应用显示名称")


class LLMProfileCreate(BaseModel):
    """新增大模型 API 配置。"""

    name: str = Field(..., min_length=1, max_length=80, description="配置名称，例如 DeepSeek 日常整理")
    provider: Literal["deepseek", "gemini", "openai_compatible"] = Field(..., description="厂商类型")
    base_url: str = Field(..., min_length=1, description="API 基础地址")
    api_key: str = Field(..., min_length=1, description="API Key")
    model_name: str = Field(..., min_length=1, description="具体模型名称")
    role: Literal["fast", "strong", "both"] = Field(default="both", description="模型分工角色")
    supports_vision: bool = Field(default=False, description="是否支持识图（多模态）")
    is_active: bool = Field(default=True, description="是否启用")


class LLMProfileUpdate(BaseModel):
    """更新大模型 API 配置（若 api_key 留空则保持数据库中原 Key 不变）。"""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    provider: Literal["deepseek", "gemini", "openai_compatible"] | None = None
    base_url: str | None = None
    api_key: str | None = None
    model_name: str | None = None
    role: Literal["fast", "strong", "both"] | None = None
    supports_vision: bool | None = None
    is_active: bool | None = None


class LLMTestRequest(BaseModel):
    """测试模型连通性可选参数（目前主要使用已保存配置）。"""

    prompt: str = Field(default="请只回复 OK 两个字母。", max_length=200)


# ========================
# 二、课表管理
# ========================


class CourseCreate(BaseModel):
    """新增单门课程。"""

    name: str = Field(..., min_length=1, max_length=100, description="课程名称")
    teacher: str = Field(default="", max_length=60, description="任课教师")
    location: str = Field(default="", max_length=80, description="上课教室")
    day_of_week: int = Field(..., ge=1, le=7, description="星期几：1=周一 ... 7=周日")
    start_time: str = Field(..., pattern=r"^\d{2}:\d{2}$", description="开始时间 HH:MM")
    end_time: str = Field(..., pattern=r"^\d{2}:\d{2}$", description="结束时间 HH:MM")
    period_label: str = Field(default="", max_length=30, description="节次说明，例如 1-2节")
    start_week: int = Field(default=1, ge=1, le=30, description="起始周")
    end_week: int = Field(default=16, ge=1, le=30, description="结束周")
    week_type: Literal["all", "odd", "even"] = Field(default="all", description="全周/单周/双周")
    color: str = Field(default="#4F46E5", max_length=20, description="卡片颜色")
    note: str = Field(default="", max_length=300, description="备注")


class CourseUpdate(BaseModel):
    """更新课程信息（所有字段均可选）。"""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    teacher: str | None = Field(default=None, max_length=60)
    location: str | None = Field(default=None, max_length=80)
    day_of_week: int | None = Field(default=None, ge=1, le=7)
    start_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    end_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    period_label: str | None = Field(default=None, max_length=30)
    start_week: int | None = Field(default=None, ge=1, le=30)
    end_week: int | None = Field(default=None, ge=1, le=30)
    week_type: Literal["all", "odd", "even"] | None = None
    color: str | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=300)


class CourseBatchCreate(BaseModel):
    """批量导入课程列表（AI 识课表核对后一键提交）。"""

    courses: list[CourseCreate] = Field(..., min_length=1)


class CourseImportTextRequest(BaseModel):
    """AI 文本识课表请求体。"""

    text: str = Field(..., min_length=5, description="从教务系统复制的课表文字")


class CourseImportImageRequest(BaseModel):
    """AI 截图识课表请求体（Base64 编码）。"""

    image_base64: str = Field(..., min_length=20, description="纯 Base64 字符串或 Data URL")
    image_mime: str = Field(default="image/png", description="图片 MIME 类型")


# ========================
# 三、日程与重大事件
# ========================


class EventCreate(BaseModel):
    """新增日程或重大事件 DDL。"""

    title: str = Field(..., min_length=1, max_length=150, description="事件标题")
    category: Literal["competition", "exam", "policy", "homework", "personal"] = Field(
        default="personal", description="分类"
    )
    event_date: str = Field(..., min_length=8, max_length=20, description="事件日期 YYYY-MM-DD 或 YYYY-MM-DD HH:MM")
    priority: Literal["high", "medium", "low"] = Field(default="medium", description="优先级")
    description: str = Field(default="", max_length=1000, description="补充说明")
    source_inbox_id: int | None = Field(default=None, description="来源收集箱条目 ID")


class EventUpdate(BaseModel):
    """更新日程或重大事件。"""

    title: str | None = Field(default=None, min_length=1, max_length=150)
    category: Literal["competition", "exam", "policy", "homework", "personal"] | None = None
    event_date: str | None = Field(default=None, min_length=8, max_length=20)
    priority: Literal["high", "medium", "low"] | None = None
    description: str | None = Field(default=None, max_length=1000)
    status: Literal["todo", "done"] | None = None


# ========================
# 四、日常信息收集箱
# ========================


class InboxCreate(BaseModel):
    """新增收集箱信息条目。"""

    title: str = Field(default="", max_length=150, description="标题（可留空，由 AI 自动总结生成）")
    raw_content: str = Field(..., min_length=1, description="粘贴的原始信息文本")
    source_type: Literal["manual", "competition", "policy", "wechat", "dingtalk", "study", "radar", "bot", "url"] = Field(
        default="manual", description="信息来源类型"
    )
    auto_analyze: bool = Field(default=True, description="保存后是否立即调用 AI 提炼整理")


class InboxUpdate(BaseModel):
    """更新收集箱信息条目或归档状态。"""

    title: str | None = Field(default=None, min_length=1, max_length=150)
    raw_content: str | None = Field(default=None, min_length=1)
    source_type: Literal["manual", "competition", "policy", "wechat", "dingtalk", "study", "radar", "bot", "url"] | None = None
    is_archived: bool | None = None


class InboxClipUrlRequest(BaseModel):
    """阶段 3：收集箱网址一键吞咽请求体。"""

    url: str = Field(..., min_length=8, max_length=1000, description="需要抓取正文的网页链接")
    fetch_engine: Literal["auto", "fast", "browser"] = Field(default="auto", description="抓取引擎模式")
    auto_analyze: bool = Field(default=True, description="抓取后是否立即 AI 提炼")
    source_type: Literal["manual", "competition", "policy", "wechat", "dingtalk", "study", "radar", "bot", "url"] = Field(
        default="url", description="归类来源标签"
    )


class PromoteEventRequest(BaseModel):
    """从收集箱提炼出的时间节点一键转入日程表。"""

    title: str = Field(..., min_length=1, max_length=150)
    event_date: str = Field(..., min_length=8, max_length=20)
    category: Literal["competition", "exam", "policy", "homework", "personal"] = "competition"
    priority: Literal["high", "medium", "low"] = "high"
    description: str = ""


class PromoteNoteRequest(BaseModel):
    """将收集箱条目一键沉淀为本地 Markdown 知识笔记。"""

    domain_mode: Literal["general", "exam", "competition", "coding"] = Field(
        default="general", description="所属学习领域模式（为阶段 2 辅助学习做关联）"
    )
