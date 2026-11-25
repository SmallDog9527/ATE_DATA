# -*- coding: utf-8 -*-
"""Temp 目录自动清理守护（7 天保留）
每小时扫描一次 Temp 目录，删除修改时间超过 7 天的文件。
只清理 TEMP_DIR 内的普通文件，绝不触碰其他目录。
日志与 pid 为隐藏文件，不会被清理。
"""
import os
import time
import glob

TEMP_DIR = "/app/data/Temp"
MAX_AGE_SEC = 7 * 24 * 3600    # 文件保留 7 天
SCAN_INTERVAL = 3600           # 每小时扫描一次
LOG = "/app/data/Temp/.cleaner.log"

def log(msg):
    with open(LOG, "a") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")

def cleanup():
    now = time.time()
    removed = 0
    for p in glob.glob(os.path.join(TEMP_DIR, "*")):
        if os.path.basename(p).startswith("."):
            continue  # 跳过 .cleaner.log/.cleaner.pid 等隐藏文件
        if os.path.isfile(p):
            try:
                if now - os.path.getmtime(p) > MAX_AGE_SEC:
                    os.remove(p)
                    removed += 1
                    log(f"removed {os.path.basename(p)}")
            except OSError as e:
                log(f"skip {p}: {e}")
    if removed:
        log(f"cleanup done, removed {removed} file(s)")
    return removed

if __name__ == "__main__":
    os.makedirs(TEMP_DIR, exist_ok=True)
    log("cleaner started (interval=1h, max_age=7d)")
    while True:
        try:
            cleanup()
        except Exception as e:
            log(f"error: {e}")
        time.sleep(SCAN_INTERVAL)
