# -*- coding: utf-8 -*-
"""
多模态支持（image_tools）

识别图片内容。主模型 glm-5.2 不支持看图，所以用**独立的识图模型**（config 的 vision_api）
来识别，支持中文、更准确。没配置识图模型时，降级用本地 OCR（pymupdf 提取文字层）。

识别流程：
1. 有 vision_api 配置 → 把图片 base64 发给视觉模型，返回文字描述/识别结果
2. 无配置 → 本地 OCR 提取（适合截图里的英文/数字，中文可能失真）
"""
import os
import base64
import json
import logging
import threading
import httpx

_logger = logging.getLogger(__name__)
_rapidocr_lock = threading.Lock()
_rapidocr_engine = None
_rapidocr_init_failed = False


def _resolve_config_path():
    """Resolve config.json path honoring CHIP_DATA_DIR when set."""
    env_data = (os.environ.get('CHIP_DATA_DIR') or '').strip()
    if env_data:
        return os.path.join(env_data, 'config.json')
    _agent_dir = os.path.dirname(os.path.abspath(__file__))
    _project_root = os.path.dirname(os.path.dirname(os.path.dirname(_agent_dir)))
    return os.path.join(_project_root, 'data', 'config.json')


def _load_vision_config():
    """读取识图模型配置。返回 dict 或 None
    局域网 OCR 服务（如 192.168 开头的地址）key 可为空。
    config.json 在 data/ 目录（项目根下的 data/）。"""
    try:
        cfg_path = _resolve_config_path()
        with open(cfg_path, 'r', encoding='utf-8') as f:
            cfg = json.load(f)
        vision = cfg.get('vision_api', {})
        # 局域网服务 key 可为空；公网服务必须有 key
        if vision.get('enabled') and vision.get('url'):
            url = vision.get('url', '')
            is_lan = url.startswith('http://192.168') or url.startswith('http://10.') \
                or url.startswith('http://127.') or url.startswith('http://localhost')
            if not is_lan and not vision.get('key'):
                return None
            return vision
    except Exception:
        pass
    return None


# 允许识别的图片扩展名。**必须白名单**：否则 recognize_image 会变成
# "任意文件读取 + 外发"通道——把 home/.credentials.yaml 当图片传给外部视觉模型即可外泄。
_ALLOWED_IMAGE_EXTS = ('.png', '.jpg', '.jpeg', '.bmp', '.gif', '.webp', '.tif', '.tiff')


def _assert_image_path(image_path):
    """校验扩展名是否属于图片白名单，不是则抛 ValueError。"""
    ext = os.path.splitext(str(image_path))[1].lower()
    if ext not in _ALLOWED_IMAGE_EXTS:
        raise ValueError(
            f"只支持图片文件（{', '.join(_ALLOWED_IMAGE_EXTS)}）；"
            f"当前扩展名: {ext or '无'}。为避免误传非图片文件，此处已拒绝。"
        )


def image_to_base64(image_path):
    """图片转 base64（仅接受图片扩展名）"""
    try:
        _assert_image_path(image_path)
        with open(image_path, 'rb') as f:
            return base64.b64encode(f.read()).decode()
    except Exception:
        return ""


def _mime_type(path):
    ext = os.path.splitext(path)[1].lower()
    return {
        '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
        '.bmp': 'image/bmp', '.gif': 'image/gif', '.webp': 'image/webp',
    }.get(ext, 'image/png')


def image_to_text_vision(image_path):
    """用视觉模型识别图片，返回 (文字, True) 或 ("", False)"""
    vision = _load_vision_config()
    if not vision:
        return "", False
    return _vision_call(image_path, vision, "")


def _vision_call(image_path, vision, question):
    """统一视觉模型调用：把图片 base64 发给 vision_api，返回 (文字, True) 或 ("", False)。

    2026-11-02 提速+兜底（用户要求：图片进来必须全部走识图模型，且要快）：
    - 压测结论：耗时≈输出字数（1733x974 截图全量转写 1133 字≈14s；cap300→7s；
      摘要式→5.4s；降分辨率/JPEG 无效——模型内部会重采样）。Qwen36-35B-A3B 是
      网关里最快的视觉模型（短问题 1-2.4s，比 Qwen38-Flash-Next 快约 4s 基线）。
    - 因此：保留全量转写（识别完整性优先），提示词加「紧凑输出」压掉装饰性复读，
      max_tokens=1500 封顶防失控（正常截图转写 <1500 字不受影响）。
    - 失败重试 1 次：瞬时 5xx/超时不该让图片静默漏识别（否则主模型 glm-5.2 看不见图，
      这张图就等于没识别）。重试仍失败才放弃走本地 OCR 降级。"""
    b64 = image_to_base64(image_path)
    if not b64:
        return "", False
    mime = _mime_type(image_path)
    url = vision['url'].rstrip('/') + '/chat/completions'
    prompt = question if question else \
        "请识别这张图片里的所有文字和关键信息，紧凑输出（跳过装饰性文字，不重复标题），表格/数据按原格式整理。只输出识别到的内容，不要解释。"
    payload = {
        'model': vision.get('model', 'gpt-4o'),
        'messages': [{
            'role': 'user',
            'content': [
                {'type': 'text', 'text': prompt},
                {'type': 'image_url', 'image_url': {'url': f'data:{mime};base64,{b64}'}}
            ]
        }],
        'stream': False,
        'max_tokens': 1500,   # 压测：无封顶时失控输出会拖到分钟级
    }
    headers = {}
    # 局域网服务常无 key：空值不发 Authorization（httpx 拒绝空 Bearer）
    if vision.get('key'):
        headers['Authorization'] = f"Bearer {vision['key']}"
    last_err = None
    req_timeout = httpx.Timeout(45.0, connect=5.0)
    for attempt in (1, 2):   # 重试 1 次：保证「全部图片都过识图模型」不被瞬时故障打破
        try:
            r = httpx.post(url, headers=headers, json=payload, timeout=req_timeout)
            if r.status_code == 200:
                data = r.json()
                text = (data['choices'][0]['message'].get('content') or '').strip()
                if text:
                    return text, True
                last_err = 'empty content'
            else:
                last_err = f'HTTP {r.status_code}'
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            # Fail fast to local OCR when the configured vision endpoint is unreachable.
            last_err = str(e)
            break
        except Exception as e:
            last_err = str(e)
    _logger.warning('Vision OCR failed (attempt=%s): %s', attempt, last_err)
    return "", False


def recognize_image(image_path, question="", vision_config=None):
    """供 Agent 工具调用的图片识别：支持自定义提问。
    vision_config 为 None 时从 config.json 读取；可由 Agent 直接传入 self.config['vision_api']。
    返回 (文字, True) 或 (错误信息, False)。"""
    if not image_path or not os.path.exists(image_path):
        return f"图片不存在: {image_path}", False
    try:
        _assert_image_path(image_path)
    except ValueError as e:
        return str(e), False
    vision = vision_config or _load_vision_config()
    if not vision or not vision.get('url'):
        return "未配置识图模型（设置 → API 配置 → 识图模型）", False
    return _vision_call(image_path, vision, question)


def _get_rapidocr_engine():
    """Lazily initialize and cache the singleton RapidOCR engine."""
    global _rapidocr_engine, _rapidocr_init_failed
    if _rapidocr_engine is not None:
        return _rapidocr_engine
    if _rapidocr_init_failed:
        return None
    with _rapidocr_lock:
        if _rapidocr_engine is not None:
            return _rapidocr_engine
        if _rapidocr_init_failed:
            return None
        try:
            from rapidocr_onnxruntime import RapidOCR
            _rapidocr_engine = RapidOCR()
            return _rapidocr_engine
        except Exception as exc:
            _rapidocr_init_failed = True
            _logger.warning("RapidOCR initialization failed: %s", exc)
            return None


def image_to_text_rapidocr(image_path):
    """Run offline OCR on a raster image using rapidocr-onnxruntime."""
    engine = _get_rapidocr_engine()
    if engine is None:
        return "", False
    try:
        result, _ = engine(image_path)
        if not result:
            return "", False
        lines = []
        for item in result:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                txt = str(item[1] or "").strip()
                if txt:
                    lines.append(txt)
        joined = "\n".join(lines).strip()
        if joined:
            return joined, True
        return "", False
    except Exception as exc:
        _logger.warning("RapidOCR inference failed for %s: %s", image_path, exc)
        return "", False


def image_to_text_local(image_path):
    """本地 OCR（优先 rapidocr-onnxruntime 离线识图，回退 pymupdf 提取文字层）"""
    if not os.path.exists(image_path):
        return "", False
    try:
        _assert_image_path(image_path)
    except ValueError:
        return "", False

    text, ok = image_to_text_rapidocr(image_path)
    if ok and text:
        return text, True

    try:
        import fitz
        doc = fitz.open(image_path)
        txt = ""
        for page in doc:
            txt += page.get_text() or ""
        doc.close()
        txt = txt.strip()
        if txt:
            return txt, True
        return "", False
    except Exception:
        return "", False


def image_to_text(image_path):
    """识别图片：优先视觉模型，失败降级本地 OCR。返回 (文字, 是否成功)"""
    # 1. 视觉模型（准确，支持中文）
    text, ok = image_to_text_vision(image_path)
    if ok and text:
        return text, True
    # 2. 本地 OCR 兜底
    return image_to_text_local(image_path)


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1:
        text, ok = image_to_text(sys.argv[1])
        print(f"识别成功: {ok}")
        print(text[:500])
