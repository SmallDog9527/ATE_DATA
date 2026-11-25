# -*- coding: utf-8 -*-
"""
MCP 工具目录（设置页"工具管理"的数据源）

与 mcp_server/server.py 里 @mcp.tool() 注册的真实工具一一对应。
维护规则：在 mcp_server 增删工具时，同步增删本表的条目，
否则设置页会出现"幽灵工具"（能拨开关但无效果）或"隐身工具"（无法控制）。

格式：name -> (中文名, 分类, 描述)
启用状态存 8080 config.json 的 tools_enabled，mcp_server 启动时读取并
remove_tool —— 修改后需重启 dsh（会重拉 mcp_server 子进程）才生效。
"""

TOOLS_CATALOG = {
    # ── 测试数据（直连 ATE PostgreSQL 数据库，仅只读） ──
    'query_database_sql':   ('数据库只读SQL查询', '测试数据', '执行只读 SELECT SQL 查询 ATE PostgreSQL 数据库（lots/test_items/bin_summary 等）'),
    'get_database_schema':  ('数据库表结构', '测试数据', '获取 ATE 数据库核心表字段说明与查询规范'),
    'query_lot_param_stats': ('晶圆参数统计查询', '测试数据', '按程序/ProbeCard/测试数/参数名/Site 查询 Wafer 与参数 Mean/Stdev/CPK'),
    'get_yield_stats':      ('良率统计', '测试数据', '从 ATE 数据库获取产品良率汇总（批次/晶圆级 pass/fail 统计）'),
    'get_batch_details':    ('批次详情', '测试数据', '从 ATE 数据库获取指定批次的详细晶圆测试数据'),
    'get_chip_info':        ('芯片信息', '测试数据', '从 ATE 数据库查询芯片程序、阶段与测试概要信息'),
    'query_ftp_files':      ('FTP 文件列表', '测试数据', '查询各产品测试数据文件列表（FTP 网盘元数据）'),
    # ── 知识库 ──
    'query_knowledge':   ('知识库检索', '知识库', '检索数据手册/测试方案/文档知识库（混合语义+关键词检索）'),
    'kb_reindex':        ('知识库重建', '知识库', '增量/全量重建知识库索引（后台执行，kb_status 查进度）'),
    'kb_status':         ('知识库状态', '知识库', '查看知识库文件数/块数/向量数与重建进度'),
    # ── 项目与程序 ──
    'search_program':    ('程序库搜索', '项目与程序', '搜索网盘 ATE 测试程序库（按芯片型号/名称）'),
    'list_project_files': ('项目文件列表', '项目与程序', '列出项目目录下的文件树'),
    'read_project_file': ('读取项目文件', '项目与程序', '读取项目内文件内容（限项目根内）'),
    'write_project_file': ('写入项目文件', '项目与程序', '写入/创建项目内文件（限项目根内）'),
    # ── 执行与辅助 ──
    'run_python':        ('Python 执行', '执行', '在沙盒中执行 Python 代码处理数据/生成文件'),
    'vision_read':       ('图片理解', '执行', '用视觉模型识别图片内容（电路图、波形、截图等）'),
    'load_skill_content': ('加载技能', '执行', '加载指定技能（SKILL.md）的完整操作指引内容'),
}
