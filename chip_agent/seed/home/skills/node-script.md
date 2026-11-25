---
name: node-script
description: Node.js 脚本 skill
whenToUse: "用户要求用 Node/JavaScript 写脚本、处理 JSON、调用 npm 包、做前端相关计算时激活。"
---

# Node.js 脚本 skill

## 什么时候用
用户要求用 Node/JavaScript 写脚本、处理 JSON、调用 npm 包、做前端相关计算时激活。

## 怎么用
1. 用 `run_command` 调用 Node（命令前加 `node`）
2. 处理 JSON 数据（TMS 接口返回、测试数据）用 `JSON.parse/stringify`
3. 一次性脚本可直接 `node -e "代码"`，但复杂脚本建议写到临时文件再运行
4. 需要 npm 包时先确认包是否已安装（`npm ls 包名`），没装则 `npm install`

## 常用命令模板
```bash
# 处理 JSON 数据
node -e "
const data = JSON.parse(require('fs').readFileSync('data.json','utf8'));
const sum = data.reduce((a,b)=>a+(b.pass||0),0);
console.log('通过总数:', sum);
"

# 写脚本到文件再运行
# 1. 用 write_file 写 script.js
# 2. 然后 node script.js
```

## 注意
- 优先用 Python 而非 Node（公司环境 Python 更熟、包更全）
- 只有用户明确要 JavaScript/Node 或用 npm 生态时才用 Node
- 中文输出注意编码（Node 默认 UTF-8，没问题）