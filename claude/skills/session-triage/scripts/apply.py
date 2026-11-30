#!/usr/bin/env python3
"""判定結果を herdr に反映する。ペイン名の書き戻しと、承認済みペインのクローズ。

plan.json の形:
  [{"pane_id": "w1:p8", "verdict": "close|check|keep", "label": "CI高速化",
    "summary": "…", "close": false}]

--close を付けない限り何も閉じない。閉じる直前に snapshot と突き合わせ、
収集後に状況が変わったペインは閉じずに報告する。
Python 3.9 で動くこと。
"""
import argparse
import json
import os
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

MARKS = {"close": "-", "check": "?", "keep": ">"}
CLOSED_LOG = Path.home() / ".local" / "state" / "session-triage" / "closed.jsonl"


def width(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WFA" else 1 for c in s)


def fit(s, cols, tail="…"):
    """表示幅 cols に収める。herdr の表示は桁で切れるので文字数ではなく桁で数える。"""
    s = " ".join(s.split())
    if width(s) <= cols:
        return s
    out = ""
    for c in s:
        if width(out + c) > cols - 1:
            break
        out += c
    return out + tail


def ascii_only(s):
    """herdr 0.7.1 のサイドバーは、名前に全角文字があると最初の全角 1 文字で表示を
    打ち切った。0.9.5 では直っている (どちらも 2026-11 に実機で確認)。
    古い herdr で使うときのために、半角以外を落とす経路を残している。"""
    return "".join(c for c in s if 32 <= ord(c) < 127)


def herdr(*args):
    r = subprocess.run(["herdr", *args], capture_output=True, text=True, timeout=20)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)["result"]
    except (ValueError, KeyError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--width", type=int, default=24, help="ペイン名の表示幅 (全角は 2 桁)")
    ap.add_argument("--ascii-only", action="store_true",
                    help="全角文字を落とす (全角を正しく表示できない herdr 0.7 系で使う)")
    ap.add_argument("--no-rename", action="store_true")
    ap.add_argument("--close", action="store_true", help="plan で close: true のペインを閉じる")
    a = ap.parse_args()

    snap = {p["pane_id"]: p for p in json.loads(Path(a.snapshot).read_text())["panes"]}
    plan = json.loads(Path(a.plan).read_text())
    self_pane = os.environ.get("HERDR_PANE_ID")
    failed = False

    if not a.no_rename:
        for item in plan:
            if item.get("close") and a.close:
                continue
            mark = MARKS.get(item.get("verdict"), "?")
            raw = item.get("label") or ""
            text = ascii_only(raw) if a.ascii_only else raw
            if text != raw:
                print("注意     %-8s 全角文字を落とした: %s" % (item["pane_id"], raw))
            label = mark + fit(text, a.width - 1, "~" if a.ascii_only else "…")
            ok = herdr("pane", "rename", item["pane_id"], label) is not None
            print("%s %-8s %s" % ("改名" if ok else "改名失敗", item["pane_id"], label))
            failed |= not ok

    if a.close:
        for item in plan:
            if not item.get("close"):
                continue
            pid = item["pane_id"]
            s = snap.get(pid)
            now = (herdr("pane", "get", pid) or {}).get("pane")
            why = None
            if s is None:
                why = "snapshot に無い"
            elif now is None:
                why = "ペインが既に無い"
            elif pid == self_pane or s.get("is_self"):
                why = "実行中の自ペイン"
            elif (now.get("agent_session") or {}).get("value") != s.get("session_id"):
                why = "収集後に別のセッションに変わった"
            elif now.get("agent_status") in ("working", "blocked"):
                why = "エージェントが %s" % now.get("agent_status")
            elif s.get("close_blockers"):
                why = " / ".join(s["close_blockers"])
            if why:
                print("閉じない %-8s %s" % (pid, why))
                failed = True
                continue
            if herdr("pane", "close", pid) is None:
                print("クローズ失敗 %s" % pid)
                failed = True
                continue
            CLOSED_LOG.parent.mkdir(parents=True, exist_ok=True)
            with CLOSED_LOG.open("a") as f:
                f.write(json.dumps({
                    "closed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "pane_id": pid,
                    "agent": s["agent"], "session_id": s["session_id"], "work_dir": s["work_dir"],
                    "workspace": s["workspace"], "summary": item.get("summary"),
                }, ensure_ascii=False) + "\n")
            print("閉じた   %-8s 再開: cd %s && claude --resume %s" % (pid, s["work_dir"], s["session_id"]))

    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
