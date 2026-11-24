#!/usr/bin/env python3
"""herdr の全ペインについて「何をしていたか」と「作業の状態」を集める。

LLM を使わない決定的な層。出力は 2 つ:
  snapshot.json  機械用。apply.py が閉じる前の照合に使う
  digest.md      LLM が読む抜粋。1 ペイン 1 節

エージェントの種類ごとの差は Provider に閉じ込める (references/design.md)。
Python 3.9 で動くこと。
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CACHE_DIR = Path.home() / ".cache" / "session-triage" / "digest"
CACHE_VERSION = 2  # parse の出力を変えたら上げる


def run(cmd, cwd=None, timeout=20):
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip()
    except (subprocess.TimeoutExpired, OSError):
        return 1, ""


def herdr(*args):
    code, out = run(["herdr", *args])
    if code != 0 or not out:
        sys.exit("herdr %s に失敗しました。herdr のサーバが動いているか確認してください" % " ".join(args))
    return json.loads(out)["result"]


def clip(text, head, tail=0):
    text = re.sub(r"\n{3,}", "\n\n", text.strip())
    if len(text) <= head + tail:
        return text
    if tail:
        return text[:head] + "\n…(中略)…\n" + text[-tail:]
    return text[:head] + "…"


# ---------------------------------------------------------------- providers


class Provider:
    """エージェント 1 種類ぶんのログの読み方。

    locate: セッション ID からログファイルを探す
    parse:  ログを下の共通の形に直す
      title          エージェント自身が付けた題 (無ければ None)
      first_prompt   最初の依頼
      recent_prompts 直近のユーザ発言 (古い順)
      last_assistant 最後のエージェント発言
      last_speaker   "user" | "assistant"
      last_activity  ISO 8601
      turns          ユーザ発言の数
      cwd, branch    ログに残っていた最後の作業場所
      pr_urls        セッション中に作った・触った PR
    """

    name = ""

    def locate(self, session_id):
        raise NotImplementedError

    def parse(self, path):
        raise NotImplementedError


class ClaudeProvider(Provider):
    name = "claude"
    root = Path.home() / ".claude" / "projects"
    # ユーザの発言ではなくハーネスが差し込んだ文
    noise = re.compile(
        r"^\s*<(system-reminder|task-notification|local-command-|command-message|bash-|user-prompt-submit-hook)"
    )
    # 他セッションからの通知と中断の印。依頼の内容を表さない
    not_prompt = ("[Request interrupted", "Another Claude session sent a message")
    housekeeping = ("/clear", "/compact", "/model", "/fast", "/config", "/resume", "/exit")

    def locate(self, session_id):
        hits = list(self.root.glob("*/%s.jsonl" % session_id))
        return max(hits, key=lambda p: p.stat().st_mtime) if hits else None

    def _user_text(self, entry):
        content = entry.get("message", {}).get("content")
        if isinstance(content, list):
            if any(b.get("type") == "tool_result" for b in content if isinstance(b, dict)):
                return None
            content = "\n".join(
                b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"
            )
        if not isinstance(content, str) or not content.strip():
            return None
        m = re.search(r"<command-name>(.*?)</command-name>", content, re.S)
        if m:
            args = re.search(r"<command-args>(.*?)</command-args>", content, re.S)
            cmd = (m.group(1) + " " + (args.group(1) if args else "")).strip()
            return None if cmd.split()[0] in self.housekeeping else cmd
        if self.noise.match(content) or content.startswith(self.not_prompt):
            return None
        return content

    def parse(self, path):
        d = {
            "title": None, "first_prompt": None, "recent_prompts": [], "last_assistant": None,
            "last_speaker": None, "last_activity": None, "turns": 0, "cwd": None, "branch": None,
            "pr_urls": [],
        }
        prompts = []
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                t = e.get("type")
                if t == "ai-title":
                    d["title"] = e.get("aiTitle") or d["title"]
                elif t == "pr-link":
                    url = e.get("prUrl")
                    if url and url not in d["pr_urls"]:
                        d["pr_urls"].append(url)
                elif t in ("user", "assistant") and not e.get("isSidechain") and not e.get("isMeta"):
                    if t == "user":
                        text = self._user_text(e)
                        if text is None:
                            continue
                        prompts.append(text)
                    else:
                        blocks = e.get("message", {}).get("content") or []
                        text = "\n".join(
                            b.get("text", "") for b in blocks
                            if isinstance(b, dict) and b.get("type") == "text"
                        ).strip()
                        if not text:
                            continue
                        d["last_assistant"] = text
                    d["last_speaker"] = t
                    d["last_activity"] = e.get("timestamp") or d["last_activity"]
                    d["cwd"] = e.get("cwd") or d["cwd"]
                    d["branch"] = e.get("gitBranch") or d["branch"]
        d["turns"] = len(prompts)
        if prompts:
            d["first_prompt"] = clip(prompts[0], 300)
            d["recent_prompts"] = [clip(p, 200) for p in prompts[1:][-3:]]
        if d["last_assistant"]:
            d["last_assistant"] = clip(d["last_assistant"], 250, 450)
        return d


PROVIDERS = {p.name: p for p in (ClaudeProvider(),)}


def session_digest(agent, session_id):
    provider = PROVIDERS.get(agent)
    if not provider or not session_id:
        return None, "未対応のエージェント (%s)" % agent
    path = provider.locate(session_id)
    if not path:
        return None, "ログが見つからない"
    st = path.stat()
    key = hashlib.sha1(("%s:%s" % (agent, session_id)).encode()).hexdigest()[:16]
    cache = CACHE_DIR / (key + ".json")
    stamp = [CACHE_VERSION, st.st_mtime_ns, st.st_size]
    if cache.exists():
        try:
            c = json.loads(cache.read_text())
            if c.get("stamp") == stamp:
                return c["digest"], None
        except ValueError:
            pass
    digest = provider.parse(path)
    digest["log_path"] = str(path)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"stamp": stamp, "digest": digest}, ensure_ascii=False))
    return digest, None


# ---------------------------------------------------------------- git / PR


def git_state(cwd):
    if not cwd or not os.path.isdir(cwd):
        return {"exists": False}
    code, top = run(["git", "rev-parse", "--show-toplevel"], cwd)
    if code != 0:
        return {"exists": True, "repo": False}
    g = {"exists": True, "repo": True, "toplevel": top}
    g["branch"] = run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd)[1]
    head = run(["git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD"], cwd)[1]
    g["default_branch"] = head.split("/", 1)[1] if "/" in head else None
    status = run(["git", "status", "--porcelain"], cwd)[1].splitlines()
    g["untracked"] = sum(1 for s in status if s.startswith("??"))
    g["modified"] = len(status) - g["untracked"]
    # push されていないコミット。upstream が無いブランチはどの remote にも無いものを数える
    code, n = run(["git", "rev-list", "--count", "@{u}..HEAD"], cwd)
    if code != 0:
        code, n = run(["git", "rev-list", "--count", "HEAD", "--not", "--remotes"], cwd)
    g["unpushed"] = int(n) if code == 0 and n.isdigit() else None
    gd = run(["git", "rev-parse", "--path-format=absolute", "--git-dir"], cwd)[1]
    cd = run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd)[1]
    g["worktree"] = bool(gd and cd and gd != cd)
    g["last_commit"] = run(["git", "log", "-1", "--format=%cI %s"], cwd)[1]
    return g


PR_FIELDS = "number,state,url,title,isDraft,reviewDecision,headRefName"


def pr_lookup(target, cwd):
    """target は PR の URL、または None (cwd のブランチの PR)。"""
    cmd = ["gh", "pr", "view"] + ([target] if target else []) + ["--json", PR_FIELDS]
    code, out = run(cmd, cwd, timeout=25)
    if code != 0 or not out:
        return None
    try:
        return json.loads(out)
    except ValueError:
        return None


# ---------------------------------------------------------------- main


def age(iso):
    if not iso:
        return "不明"
    try:
        t = time.mktime(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
    except ValueError:
        return "不明"
    h = (time.time() - t) / 3600
    if h < 1:
        return "%d分前" % max(h * 60, 0)
    return "%d時間前" % h if h < 48 else "%d日前" % (h / 24)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="snapshot.json と digest.md を置くディレクトリ")
    ap.add_argument("--workspace", help="この workspace_id だけを対象にする")
    ap.add_argument("--no-gh", action="store_true", help="PR の状態を問い合わせない")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    ws = {w["workspace_id"]: w["label"] for w in herdr("workspace", "list")["workspaces"]}
    tabs = {t["tab_id"]: t["label"] for t in herdr("tab", "list")["tabs"]}
    panes = herdr("pane", "list")["panes"]
    if a.workspace:
        panes = [p for p in panes if p["workspace_id"] == a.workspace]
    self_pane = os.environ.get("HERDR_PANE_ID")
    skipped = [p["pane_id"] for p in panes if not p.get("agent")]
    panes = [p for p in panes if p.get("agent")]

    rows = []
    for p in panes:
        sid = (p.get("agent_session") or {}).get("value")
        digest, err = session_digest(p["agent"], sid)
        # ログに残る cwd は worktree に入った後の場所。herdr の cwd はペインを開いた場所
        work_dir = next(
            (c for c in ((digest or {}).get("cwd"), p.get("foreground_cwd"), p.get("cwd"))
             if c and os.path.isdir(c)), None)
        rows.append({
            "pane_id": p["pane_id"], "workspace": ws.get(p["workspace_id"], p["workspace_id"]),
            "tab": tabs.get(p["tab_id"], p["tab_id"]), "label": p.get("label"),
            "agent": p["agent"], "session_id": sid, "status": p.get("agent_status"),
            "is_self": p["pane_id"] == self_pane, "work_dir": work_dir,
            "digest": digest, "digest_error": err,
        })

    with ThreadPoolExecutor(8) as ex:
        dirs = sorted({r["work_dir"] for r in rows if r["work_dir"]})
        git = dict(zip(dirs, ex.map(git_state, dirs)))
        prs = {}
        if not a.no_gh:
            jobs = {}
            for r in rows:
                g = git.get(r["work_dir"]) or {}
                if g.get("repo") and g.get("branch") not in (None, "HEAD", g.get("default_branch")):
                    jobs[("branch", g["toplevel"], g["branch"])] = (None, r["work_dir"])
                for url in ((r["digest"] or {}).get("pr_urls") or [])[-3:]:
                    jobs[("url", url)] = (url, r["work_dir"])
            keys = list(jobs)
            prs = dict(zip(keys, ex.map(lambda k: pr_lookup(*jobs[k]), keys)))

    by_dir = {}
    for r in rows:
        by_dir.setdefault(r["work_dir"], []).append(r["pane_id"])

    for r in rows:
        g = git.get(r["work_dir"]) or {"exists": False}
        r["git"] = g
        found = {}
        if g.get("repo"):
            pr = prs.get(("branch", g["toplevel"], g.get("branch")))
            if pr:
                found[pr["url"]] = pr
        for url in ((r["digest"] or {}).get("pr_urls") or [])[-3:]:
            pr = prs.get(("url", url))
            if pr:
                found[pr["url"]] = pr
        r["prs"] = list(found.values())
        r["shares_dir_with"] = [x for x in by_dir.get(r["work_dir"], []) if x != r["pane_id"]]
        # 「閉じてよい」を禁じる機械的な理由。LLM はこれを覆せない
        b = []
        if r["is_self"]:
            b.append("このスキルを実行中のペイン")
        if r["status"] in ("working", "blocked"):
            b.append("エージェントが %s" % r["status"])
        if g.get("modified"):
            b.append("未コミットの変更 %d 件" % g["modified"])
        if g.get("unpushed"):
            b.append("未 push のコミット %d 件" % g["unpushed"])
        if r["digest"] is None:
            b.append(r["digest_error"])
        r["close_blockers"] = b

    (out / "snapshot.json").write_text(json.dumps(
        {"taken_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "panes": rows, "skipped": skipped},
        ensure_ascii=False, indent=1))

    md = ["# セッション抜粋 (%d ペイン)" % len(rows), ""]
    for r in sorted(rows, key=lambda r: (r["workspace"], r["tab"], r["pane_id"])):
        d, g = r["digest"] or {}, r["git"]
        md.append("## %s  [%s / %s]%s" % (
            r["pane_id"], r["workspace"], r["tab"], "  ※実行中の自ペイン" if r["is_self"] else ""))
        md.append("- 状態: %s / 最終発言: %s (%s) / 発言数: %d / 現在の名前: %s" % (
            r["status"], age(d.get("last_activity")),
            {"user": "ユーザで止まっている", "assistant": "エージェントで止まっている"}.get(
                d.get("last_speaker"), "不明"),
            d.get("turns", 0), r["label"] or "なし"))
        if g.get("repo"):
            line = "- git: %s @ %s%s / 変更 %s・未追跡 %s・未 push %s" % (
                os.path.basename(g["toplevel"]), g["branch"], " (worktree)" if g["worktree"] else "",
                g["modified"], g["untracked"], "不明" if g["unpushed"] is None else g["unpushed"])
            if r["shares_dir_with"]:
                line += " / 同じ場所を %s と共有 (変更がどのセッションのものかは git からは分からない)" % (
                    ", ".join(r["shares_dir_with"]))
            md.append(line)
        else:
            md.append("- git: %s" % ("リポジトリ外 " + str(r["work_dir"]) if g.get("exists") else "作業場所が消えている"))
        for pr in r["prs"]:
            md.append("- PR #%s %s%s %s: %s" % (
                pr["number"], pr["state"], " draft" if pr.get("isDraft") else "",
                pr.get("reviewDecision") or "", pr["title"]))
        if r["close_blockers"]:
            md.append("- 閉じられない理由: " + " / ".join(r["close_blockers"]))
        if d:
            if d.get("title"):
                md.append("- 題: " + d["title"])
            if d.get("first_prompt"):
                md.append("- 最初の依頼: " + d["first_prompt"].replace("\n", " "))
            for p in d.get("recent_prompts", []):
                md.append("- 直近の発言: " + p.replace("\n", " "))
            if d.get("last_assistant"):
                md.append("- 最後のエージェント発言:\n  > " + d["last_assistant"].replace("\n", "\n  > "))
        md.append("")
    (out / "digest.md").write_text("\n".join(md))

    print("ペイン %d 件を収集 (エージェントのいないペイン %d 件は対象外)" % (len(rows), len(skipped)))
    print("snapshot: %s" % (out / "snapshot.json"))
    print("digest:   %s (%d 文字)" % (out / "digest.md", len("\n".join(md))))


if __name__ == "__main__":
    main()
