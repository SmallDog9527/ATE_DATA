---
name: frontend-design-taste
description: 前端设计品味
---

---
name: 前端设计品味
trigger: 用户需要设计UI、前端页面、着陆页、作品集时，参考设计品味skill
description: 前端设计品味skill，包含极简/粗暴/柔软/重新设计/拼接等风格，反AI模板化设计。
keywords: 前端, 设计, UI, 极简, 粗暴, 风格, 品味, 页面, 着陆页, 作品集, taste
什么时候用: 用户要求设计前端页面、修改UI风格、生成着陆页、作品集时
---

# 前端设计品味

> 着陆页、作品集、重新设计。不是仪表盘、不是数据表、不是多步骤产品UI。
> 以下每条规则都是**上下文相关的**。不要自动触发所有规则，先阅读需求，只提取适合的部分。

## 三档核心配置

- **DESIGN_VARIANCE (设计差异度): 1-10** — 1=完美对称, 10=艺术混乱。默认8
- **MOTION_INTENSITY (动效强度): 1-10** — 1=静态, 10=电影级。默认6
- **VISUAL_DENSITY (视觉密度): 1-10** — 1=画廊/空旷, 10=驾驶舱/紧凑。默认4

## 设计系统选择

| 需求 | 推荐框架 |
|------|---------|
| 微软/企业SaaS | Fluent UI |
| Material风格 | Material Web |
| IBM风格B2B | Carbon |
| 现代SaaS | shadcn/ui |
| Tailwind现代 | Tailwind v4 |
| 公共部门 | GOV.UK Frontend / USWDS |

## 默认技术栈

- **框架**: React/Next.js（Server Components）
- **样式**: Tailwind v4
- **动画**: Motion (`motion/react`)
- **图标**: Phosphor / HugeIcons / Radix / Tabler（禁止手绘SVG）
- **字体**: next/font 自托管，禁止Google Fonts CDN链接

## 反AI模板化检查清单（关键）

1. 禁止默认使用Inter字体（优先Geist/Outfit/Satoshi）
2. 禁止AI紫色/蓝色渐变作为默认
3. 禁止三段等宽功能卡片布局
4. 禁止 Jane Doe / Acme 等假占位内容
5. 禁止 em-dash (`—`) 符号
6. 禁止滚动提示（"Scroll to explore"）
7. 禁止装饰性城市/时间/天气条
8. 禁止版本号脚注（v1.4.2）
9. 禁止装饰性圆点状态指示器
10. 禁止英雄区域底部装饰文字条

## 重新设计协议

1. 先审计现有品牌（颜色/字体/IA/内容）
2. 提取品牌token，不要改变信息架构
3. 按优先级现代化：排版 → 间距 → 颜色 → 动效 → 英雄区
4. 不修改URL结构、主导航标签、表单字段名

## 节流规则

- 每次项目只使用一个设计系统
- 每次项目只使用一种图标库
- 每次项目只使用一种圆角方案
- 每次项目只使用一种强调色（且全页面一致）
- 禁止 Mix 动效库（Motion 和 GSAP 不同时使用）