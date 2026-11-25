# -*- coding: utf-8 -*-
"""驱动 dsh jsonrpc-agent 做一次完整对话，验证协议链路。"""
import subprocess, sys, json, threading, time, os

def main():
    proc = subprocess.Popen(
        ['node', '--import', 'tsx/esm',
         'packages/examples/jsonrpc-demo/src/bin.ts',
         'D:/dsh-chipagent/xiaoxin.cordis.yml'],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        cwd=r'D:/deepseek-harness',
        env={**os.environ,
             'HALO_API_KEY': open(r'D:/dsh-chipagent/home/halo_key.tmp').read().strip(),
             'DSH_SESSION_ROOT': 'D:/dsh-chipagent/sessions'})

    def feed():
        init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"cwd": "D:/dsh-chipagent/workspace",
                           "provider": "halo", "model": "glm-5.2"}}
        prompt = {"jsonrpc": "2.0", "id": 2, "method": "session/prompt",
                  "params": {"sessionId": "test-002",
                             "contentBlocks": [{"type": "text",
                                                "text": "查询IP601的良率统计并简短汇报"}]}}
        time.sleep(1)
        proc.stdin.write((json.dumps(init) + "\n").encode("utf-8"))
        time.sleep(2)
        proc.stdin.write((json.dumps(prompt) + "\n").encode("utf-8"))
        proc.stdin.flush()

    threading.Thread(target=feed, daemon=True).start()

    deadline = time.time() + 120
    events = []
    final_text = []
    while time.time() < deadline:
        line = proc.stdout.readline()
        if not line:
            break
        try:
            d = json.loads(line)
        except Exception:
            continue
        if d.get("method") == "session.event":
            e = d["params"]["event"]
            t = e["type"]
            events.append(t)
            if t == "assistant/message":
                for blk in e["data"].get("message", {}).get("content", []):
                    if blk.get("type") == "text":
                        final_text.append(blk["text"])
            elif t == "tool/call":
                print("[tool/call]", e["data"]["name"], flush=True)
        if d.get("method") == "session.status" and d["params"].get("status") == "idle":
            break
    proc.kill()
    print("EVENTS:", events)
    print("FINAL:", "".join(final_text)[:500])

if __name__ == "__main__":
    main()
