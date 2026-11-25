---
name: git-operations
description: Git 操作 skill
whenToUse: "用户要求：查看代码历史、提交代码、切换分支、查看改动、回滚、拉取推送时激活。"
---

# Git 操作 skill

## 什么时候用
用户要求：查看代码历史、提交代码、切换分支、查看改动、回滚、拉取推送时激活。

## 怎么用
1. 用 `run_command` 执行 git 命令（安全，只读操作直接执行）
2. 常用命令：
   - `git status` 查看改动
   - `git log --oneline -10` 最近提交历史
   - `git diff` 查看未提交改动
   - `git branch -a` 查看分支
3. **写操作（提交/推送/回滚/删除）必须先向用户确认**，不能直接执行
   - `git add` / `git commit` / `git push` / `git reset` / `git checkout` 都要确认
4. 提交信息要写清楚：`git commit -m "fix: 良率分析逻辑修正"`

## 注意
- 只读命令（status/log/diff/branch）直接跑
- 所有改变仓库状态的命令都先问用户
- 不确定分支时先 `git branch` 确认当前分支再操作