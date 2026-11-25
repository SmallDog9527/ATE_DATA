# -*- coding: utf-8 -*-
"""
api_select —— API 选择辅助。

从 core.py 迁出。原 `select_api` 定义在 core.py（已废弃的旧 Agent 主循环里），
但 `services/config_service._sandbox_status_api()` 仍需用它计算沙盒状态——
core.py 删除时把这个纯函数搬到这里，避免活代码依赖死模块。
"""
__all__ = ["select_api"]


def select_api(config, api_target=None):
    """按 api_target 选择要使用的 API 配置。返回 (api_url, api_key, model, is_external)。

    api_target:
      - None / 'main' / '' → 主 API（config 顶层 api_url/api_key/model）
      - 数字字符串（如 '0'）→ external_apis[i]
      - 名称（如 'langcat'）→ external_apis 中 name 匹配的项

    外部 API 的 key 为空时用主 api_key 兜底（如 langcat 共用主 key）。
    """
    cfg = config or {}
    api_url = cfg.get('api_url', '')
    api_key = cfg.get('api_key', '')
    model = cfg.get('model', 'glm-4')
    is_external = False

    if api_target and str(api_target) not in ('', 'main'):
        externals = cfg.get('external_apis', []) or []
        target = str(api_target)
        sel = None
        # 数字索引
        if target.isdigit():
            try:
                sel = externals[int(target)]
            except (IndexError, ValueError):
                sel = None
        else:
            # 名称匹配
            for a in externals:
                if a.get('name', '') == target:
                    sel = a
                    break
        if sel:
            api_url = sel.get('url') or api_url
            # 外部 API key 为空 → 用主 key 兜底
            api_key = sel.get('key') or api_key
            model = sel.get('model') or model
            is_external = True

    return api_url, api_key, model, is_external
