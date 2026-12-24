"""
ScholarPilot 万能动态学习画布 2.0 模块化引擎包
按职责拆分为：
- atoms：10 种交互原子定义、自然语言拆解、兜底出题器
- presets：全真模拟考蓝图模板库与默认教材/示例初始化
- compiler：按批懒加载、AI 建卷、真题导入、蓝图规划、题库包导入导出
- grader：0 Token 客观秒判与 AI 主观阅卷/拍照批改
- syllabus：无电子版教材目录树（报书名 / 上传考纲 / 拍照识图）
"""

from app.studio.atoms import (
    ATOM_TYPES,
    BATCH_SIZE,
    SIGN_CODES,
    _normalize_blank,
    build_fallback_item_content,
    compute_subtitle,
    infer_atom_type,
    parse_sections_from_text,
)
from app.studio.compiler import (
    _build_batch_specs,
    _insert_materialized_items,
    _parse_raw_import_fallback,
    _sanitize_blueprint,
    analyze_sample_paper_to_blueprint,
    compile_new_studio_tool,
    compile_studio_tool_from_import,
    compile_studio_tool_from_template,
    create_tool_from_blueprint,
    export_tool_exam_pack,
    generate_batch_items_with_llm,
    import_tool_exam_pack,
    load_studio_batch,
    plan_exam_blueprint,
    rebuild_tool_items_from_sections,
    serialize_tool_detail,
    serialize_tool_summary,
)
from app.studio.grader import (
    _grade_objective_item,
    evaluate_and_submit_exam,
    grade_handwritten_photo,
    grade_subjective_text_item,
)
from app.studio.presets import (
    STUDIO_BLUEPRINT_TEMPLATES,
    _default_tongji_chapters,
    _get_default_presets,
    seed_default_studio_data,
)
from app.studio.syllabus import (
    generate_syllabus_from_book,
    generate_syllabus_from_text,
    scan_syllabus_photo,
    serialize_syllabus,
)

__all__ = [
    "ATOM_TYPES",
    "BATCH_SIZE",
    "SIGN_CODES",
    "STUDIO_BLUEPRINT_TEMPLATES",
    "_build_batch_specs",
    "_default_tongji_chapters",
    "_get_default_presets",
    "_grade_objective_item",
    "_insert_materialized_items",
    "_normalize_blank",
    "_parse_raw_import_fallback",
    "_sanitize_blueprint",
    "analyze_sample_paper_to_blueprint",
    "build_fallback_item_content",
    "compile_new_studio_tool",
    "compile_studio_tool_from_import",
    "compile_studio_tool_from_template",
    "compute_subtitle",
    "create_tool_from_blueprint",
    "evaluate_and_submit_exam",
    "export_tool_exam_pack",
    "generate_batch_items_with_llm",
    "generate_syllabus_from_book",
    "generate_syllabus_from_text",
    "grade_handwritten_photo",
    "grade_subjective_text_item",
    "import_tool_exam_pack",
    "infer_atom_type",
    "load_studio_batch",
    "parse_sections_from_text",
    "plan_exam_blueprint",
    "rebuild_tool_items_from_sections",
    "scan_syllabus_photo",
    "seed_default_studio_data",
    "serialize_syllabus",
    "serialize_tool_detail",
    "serialize_tool_summary",
]
