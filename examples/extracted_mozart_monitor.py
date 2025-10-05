# server/mozart_monitor.py
# -*- coding: utf-8 -*-
"""
Mozart Reviewer GUI
- FAST  = Reviewer A + Reviewer B  → compute winner by totals → Judge writes Solution text
- FULL  = Reviewer A + Reviewer B  → Judge returns merged JSON  → Judge writes Solution text

Configure reviewers/judge in server/.env.mozart, e.g.
  REVIEWER_A_PROVIDER=openai
  REVIEWER_A_MODEL=gpt-4o
  REVIEWER_A_NAME=OpenAI (Left)

  REVIEWER_B_PROVIDER=deepseek
  REVIEWER_B_MODEL=deepseek-coder
  REVIEWER_B_NAME=DeepSeek (Right)

  JUDGE_PROVIDER=openai
  JUDGE_MODEL=gpt-4o
"""

from __future__ import annotations

import json
import os
import queue
import threading
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from dotenv import load_dotenv


# ────────────────────────────────────────────────────────────────────────
# Env load

HERE = Path(__file__).parent
for cand in (HERE / ".env.mozart", HERE / "env.mozart"):
    if cand.exists():
        load_dotenv(dotenv_path=cand)
        break
else:
    load_dotenv()

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
TIMEOUT = int(os.getenv("TIMEOUT_SECONDS", "60"))
AGENT_NAME = os.getenv("AGENT_NAME", "Mozart")

# Providers + bases
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE = os.getenv("OPENAI_BASE_URL", "https://api.openai.com").rstrip("/")

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")

OPENAI_MODEL_DEFAULT = os.getenv("OPENAI_MODEL", "gpt-4o")
DEEPSEEK_MODEL_DEFAULT = os.getenv("DEEPSEEK_MODEL", "deepseek-coder")

# Reviewers + judge
REVIEWER_A_NAME = os.getenv("REVIEWER_A_NAME", "Reviewer A")
REVIEWER_A_PROVIDER = os.getenv("REVIEWER_A_PROVIDER", "deepseek").lower()
REVIEWER_A_MODEL = os.getenv("REVIEWER_A_MODEL", DEEPSEEK_MODEL_DEFAULT)

REVIEWER_B_NAME = os.getenv("REVIEWER_B_NAME", "Reviewer B")
REVIEWER_B_PROVIDER = os.getenv("REVIEWER_B_PROVIDER", "deepseek").lower()
REVIEWER_B_MODEL = os.getenv("REVIEWER_B_MODEL", DEEPSEEK_MODEL_DEFAULT)

JUDGE_PROVIDER = os.getenv("JUDGE_PROVIDER", "deepseek").lower()
JUDGE_MODEL = os.getenv("JUDGE_MODEL", DEEPSEEK_MODEL_DEFAULT)

if ("deepseek" in (REVIEWER_A_PROVIDER, REVIEWER_B_PROVIDER, JUDGE_PROVIDER)) and not DEEPSEEK_API_KEY:
    raise SystemExit("Missing DEEPSEEK_API_KEY in server/.env.mozart")
if ("openai" in (REVIEWER_A_PROVIDER, REVIEWER_B_PROVIDER, JUDGE_PROVIDER)) and not OPENAI_API_KEY:
    raise SystemExit("Missing OPENAI_API_KEY in server/.env.mozart")


# ────────────────────────────────────────────────────────────────────────
# System prompts

CRITIC_SYSTEM = (
    "You are a principal engineer reviewing another AI assistant's reply.\n"
    "Return STRICT JSON ONLY with this schema:\n"
    "{"
    "\"summary\":\"\","
    "\"grade\":\"approve|revise\","
    "\"scores\":{\"correctness\":0-10,\"security\":0-10,\"performance\":0-10,\"clarity\":0-10,\"maintainability\":0-10},"
    "\"issues\":[{\"type\":\"bug|security|style|perf|design\",\"severity\":\"low|medium|high\",\"msg\":\"\",\"snippet\":\"\"}],"
    "\"improvements\":[],"
    "\"tests_suggested\":[]"
    "}"
)

JUDGE_SYSTEM = (
    "You are a staff engineer who merges two code reviews into one final, neutral report.\n"
    "Return STRICT JSON ONLY with this schema:\n"
    "{"
    "\"summary\":\"\","
    "\"grade\":\"approve|revise\","
    "\"winner\":\"A|B|tie\","
    "\"reason\":\"\","
    "\"scores\":{\"correctness\":0-10,\"security\":0-10,\"performance\":0-10,\"clarity\":0-10,\"maintainability\":0-10},"
    "\"top_issues\":[{\"type\":\"bug|security|style|perf|design\",\"severity\":\"low|medium|high\",\"msg\":\"\",\"snippet\":\"\"}],"
    "\"recommended_changes\":[],"
    "\"tests_suggested\":[],"
    "\"notes\":[]"
    "}"
)

SOLUTION_SYSTEM = (
    "You are a senior engineer. Given the user's goal, context, and two JSON reviews (A & B), "
    "produce ONE improved final answer or patch that is concise, self-contained, and ready to paste. "
    "If code is relevant, include a single correct version. Return plain text (no JSON)."
)


# ────────────────────────────────────────────────────────────────────────
# HTTP helpers

def _chat_http(base_url: str, api_key: str, model: str, messages: List[Dict[str, str]], force_json: bool) -> str:
    url = f"{base_url}/v1/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload: Dict[str, Any] = {"model": model, "messages": messages}
    if force_json:
        payload["response_format"] = {"type": "json_object"}
    r = requests.post(url, headers=headers, data=json.dumps(payload), timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]

def chat_openai(messages: List[Dict[str, str]], force_json: bool = True, model: Optional[str] = None) -> str:
    return _chat_http(OPENAI_BASE, OPENAI_API_KEY, model or OPENAI_MODEL_DEFAULT, messages, force_json)

def chat_deepseek(messages: List[Dict[str, str]], force_json: bool = True, model: Optional[str] = None) -> str:
    try:
        return _chat_http(DEEPSEEK_BASE, DEEPSEEK_API_KEY, model or DEEPSEEK_MODEL_DEFAULT, messages, force_json)
    except Exception:
        # Retry without forced JSON if the model balks
        return _chat_http(DEEPSEEK_BASE, DEEPSEEK_API_KEY, model or DEEPSEEK_MODEL_DEFAULT, messages, False)

def chat_provider(provider: str, messages: List[Dict[str, str]], force_json: bool, model: Optional[str]) -> str:
    provider = (provider or "deepseek").lower()
    if provider == "openai":
        return chat_openai(messages, force_json, model)
    return chat_deepseek(messages, force_json, model)


# ────────────────────────────────────────────────────────────────────────
# Utils

def safe_json(s: str) -> Dict[str, Any]:
    try:
        return json.loads(s)
    except Exception:
        return {"raw": s}

def make_user_prompt(claude_reply: str, goal: str, context: str, checks: List[str]) -> str:
    checks_line = ", ".join(checks) if checks else "correctness, security, performance, clarity, maintainability"
    return (
        "Review the following AI assistant reply from IDE chat.\n\n"
        f"GOAL:\n{goal or '(not provided)'}\n\n"
        f"CONTEXT/CONSTRAINTS:\n{context or '(none)'}\n\n"
        f"REVIEW CRITERIA: {checks_line}\n\n"
        "ASSISTANT REPLY TO REVIEW (verbatim):\n"
        "----- BEGIN -----\n"
        f"{claude_reply}\n"
        "----- END -----\n"
        "Follow the JSON schema exactly; no prose outside JSON."
    )

def score_total(scores: Dict[str, Any]) -> float:
    if not isinstance(scores, dict):
        return 0.0
    keys = ["correctness", "security", "performance", "clarity", "maintainability"]
    return float(sum(float(scores.get(k, 0) or 0) for k in keys))


# ────────────────────────────────────────────────────────────────────────
# Orchestration

def evaluate_fast(claude_reply: str, goal: str, context: str, checks: List[str]) -> Dict[str, Any]:
    """FAST: A + B + (local winner by totals) + Judge writes Solution text (no merged JSON)."""
    prompt = make_user_prompt(claude_reply, goal, context, checks)

    a = chat_provider(
        REVIEWER_A_PROVIDER,
        [{"role": "system", "content": CRITIC_SYSTEM},
         {"role": "user", "content": prompt}],
        True,
        REVIEWER_A_MODEL,
    )
    b = chat_provider(
        REVIEWER_B_PROVIDER,
        [{"role": "system", "content": CRITIC_SYSTEM},
         {"role": "user", "content": prompt}],
        True,
        REVIEWER_B_MODEL,
    )

    a_json = safe_json(a)
    b_json = safe_json(b)
    a_total = score_total(a_json.get("scores", {}))
    b_total = score_total(b_json.get("scores", {}))

    if a_total > b_total:
        winner = "A"
        reason = f"{REVIEWER_A_NAME} (Left) has higher total score ({a_total:.1f} > {b_total:.1f})."
    elif b_total > a_total:
        winner = "B"
        reason = f"{REVIEWER_B_NAME} (Right) has higher total score ({b_total:.1f} > {a_total:.1f})."
    else:
        winner = "tie"
        reason = f"Totals are equal ({a_total:.1f} = {b_total:.1f})."

    # Minimal summary JSON for the "Merged result (JSON)" box
    summary = {
        "summary": "FAST comparison by totals",
        "grade": "approve" if max(a_total, b_total) >= 35 else "revise",
        "winner": winner,
        "reason": reason,
        "a_scores": a_json.get("scores", {}),
        "b_scores": b_json.get("scores", {}),
    }

    # Ask judge to produce a plain-text solution from A+B + goal/context
    solution = chat_provider(
        JUDGE_PROVIDER,
        [
            {"role": "system", "content": SOLUTION_SYSTEM},
            {
                "role": "user",
                "content": (
                    f"GOAL:\n{goal}\n\nCONTEXT:\n{context}\n\n"
                    f"REVIEW A (JSON):\n{json.dumps(a_json)}\n\n"
                    f"REVIEW B (JSON):\n{json.dumps(b_json)}\n\n"
                    "Produce ONE improved final answer/patch. Return plain text."
                ),
            },
        ],
        False,  # plain text
        JUDGE_MODEL,
    )

    return {
        "mode": "FAST",
        "final": summary,
        "a_review": a_json,
        "b_review": b_json,
        "a_name": REVIEWER_A_NAME,
        "b_name": REVIEWER_B_NAME,
        "solution": solution,
    }


def evaluate_full(claude_reply: str, goal: str, context: str, checks: List[str]) -> Dict[str, Any]:
    """FULL: A + B + Judge merged JSON + Judge writes Solution text."""
    prompt = make_user_prompt(claude_reply, goal, context, checks)

    a = chat_provider(
        REVIEWER_A_PROVIDER,
        [{"role": "system", "content": CRITIC_SYSTEM},
         {"role": "user", "content": prompt}],
        True,
        REVIEWER_A_MODEL,
    )
    b = chat_provider(
        REVIEWER_B_PROVIDER,
        [{"role": "system", "content": CRITIC_SYSTEM},
         {"role": "user", "content": prompt}],
        True,
        REVIEWER_B_MODEL,
    )

    merged = chat_provider(
        JUDGE_PROVIDER,
        [{"role": "system", "content": JUDGE_SYSTEM},
         {"role": "user", "content": f"Review A:\n{a}\n\nReview B:\n{b}\n\nMerge into final JSON."}],
        True,
        JUDGE_MODEL,
    )

    solution = chat_provider(
        JUDGE_PROVIDER,
        [
            {"role": "system", "content": SOLUTION_SYSTEM},
            {
                "role": "user",
                "content": (
                    f"GOAL:\n{goal}\n\nCONTEXT:\n{context}\n\n"
                    f"MERGED REVIEW JSON:\n{merged}\n\n"
                    "Produce ONE improved final answer/patch. Return plain text."
                ),
            },
        ],
        False,
        JUDGE_MODEL,
    )

    return {
        "mode": "FULL",
        "final": safe_json(merged),
        "a_review": safe_json(a),
        "b_review": safe_json(b),
        "a_name": REVIEWER_A_NAME,
        "b_name": REVIEWER_B_NAME,
        "solution": solution,
    }


# ────────────────────────────────────────────────────────────────────────
# GUI (dark theme + scrollable window)

DARK_BG = "#1e1e1e"
DARK_PANEL = "#252526"
FG = "#f0f0f0"          # light gray text
ACCENT = "#22c55e"      # green progress
ACCENT_2 = "#f4b400"    # warm accent for headers


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{AGENT_NAME} Reviewer")
        self.geometry("1100x780")
        self.configure(bg=DARK_BG)

        self._q: "queue.Queue[Tuple[str, Any]]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self.result_json: Dict[str, Any] = {}

        # Styles
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background=DARK_BG)
        style.configure("Card.TFrame", background=DARK_PANEL, relief="flat")
        style.configure("TLabel", background=DARK_BG, foreground=FG)
        style.configure("H.TLabel", background=DARK_BG, foreground=ACCENT_2, font=("Segoe UI", 12, "bold"))
        style.configure("Card.TLabel", background=DARK_PANEL, foreground=FG)
        style.configure("TButton", background=DARK_PANEL, foreground=FG)
        style.map("TButton", background=[("active", "#333333")])
        style.configure("Green.Horizontal.TProgressbar", troughcolor="#111", background=ACCENT)

        # Scrollable root
        self.canvas = tk.Canvas(self, bg=DARK_BG, highlightthickness=0)
        vs = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.content = ttk.Frame(self.canvas)
        self.canvas_window = self.canvas.create_window((0, 0), window=self.content, anchor="nw")

        def _on_frame_config(_event=None):
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self.content.bind("<Configure>", _on_frame_config)

        def _on_mousewheel(event):
            # Windows delta is negative for scroll down
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        self.canvas.bind_all("<MouseWheel>", _on_mousewheel)

        # === Top inputs ===
        wrap = ttk.Frame(self.content, padding=10)
        wrap.pack(fill="both", expand=True)

        row1 = ttk.Frame(wrap)
        row1.pack(fill="x", pady=(0, 8))
        ttk.Label(row1, text="Goal / What Claude was asked to do:", style="H.TLabel").pack(anchor="w")
        self.goal_var = tk.StringVar()
        ttk.Entry(row1, textvariable=self.goal_var).pack(fill="x")

        row2 = ttk.Frame(wrap)
        row2.pack(fill="x", pady=(0, 8))
        ttk.Label(row2, text="Optional context / constraints:", style="H.TLabel").pack(anchor="w")
        self.ctx = tk.Text(row2, height=4, bg="#1b1b1b", fg=FG, insertbackground=FG, wrap="word")
        self.ctx.pack(fill="x")
        self._attach_scrollbar(self.ctx, row2)

        row3 = ttk.Frame(wrap)
        row3.pack(fill="both", expand=False, pady=(0, 8))

        left = ttk.Frame(row3)
        left.pack(side="left", fill="both", expand=True, padx=(0, 8))
        ttk.Label(left, text="Claude reply to evaluate:", style="H.TLabel").pack(anchor="w")
        self.reply = tk.Text(left, height=12, bg="#141414", fg=FG, insertbackground=FG, wrap="word")
        self.reply.pack(fill="both", expand=True)
        self._attach_scrollbar(self.reply, left)

        btns = ttk.Frame(left); btns.pack(fill="x", pady=(6, 0))
        ttk.Button(btns, text="Paste", command=self._paste).pack(side="left")
        ttk.Button(btns, text="Clear", command=lambda: self.reply.delete("1.0", "end")).pack(side="left", padx=8)

        right = ttk.Frame(row3); right.pack(side="left", fill="y")
        ttk.Label(right, text="Checks:", style="H.TLabel").pack(anchor="w")
        self.chk_vars = {
            k: tk.BooleanVar(value=True)
            for k in ["correctness", "security", "performance", "clarity", "maintainability"]
        }
        for k, var in self.chk_vars.items():
            ttk.Checkbutton(right, text=k.capitalize(), variable=var).pack(anchor="w")
        ttk.Separator(right, orient="horizontal").pack(fill="x", pady=6)
        self.fast_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(right, text="FAST mode (1 pass)", variable=self.fast_var).pack(anchor="w")
        ttk.Label(right, text="FAST = two reviewers by score.  FULL = A+B+Judge+Solution.", wraplength=280).pack(anchor="w")

        # Controls
        row4 = ttk.Frame(wrap); row4.pack(fill="x", pady=(6, 8))
        ttk.Button(row4, text="Evaluate", command=self.on_evaluate).pack(side="left")
        ttk.Button(row4, text="Save JSON", command=self.save_json).pack(side="left", padx=8)
        self.status = ttk.Label(row4, text="Idle"); self.status.pack(side="left", padx=16)
        self.pb = ttk.Progressbar(row4, mode="determinate", style="Green.Horizontal.TProgressbar",
                                  maximum=100, value=0)
        self.pb.pack(fill="x", padx=(16, 0), expand=True)
        self.mode_label = ttk.Label(row4, text="Mode: FAST"); self.mode_label.pack(side="right")

        # Score cards
        row_scores = ttk.Frame(wrap); row_scores.pack(fill="x", pady=(6, 8))

        self.card_a = ttk.LabelFrame(row_scores, text=f"Reviewer A: {REVIEWER_A_NAME}", padding=8, style="Card.TFrame")
        self.card_a.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self._scores_a = self._make_score_block(self.card_a)

        self.card_b = ttk.LabelFrame(row_scores, text=f"Reviewer B: {REVIEWER_B_NAME}", padding=8, style="Card.TFrame")
        self.card_b.pack(side="left", fill="x", expand=True, padx=(6, 6))
        self._scores_b = self._make_score_block(self.card_b)

        self.card_w = ttk.LabelFrame(row_scores, text="Judge’s Results Winner", padding=8, style="Card.TFrame")
        self.card_w.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.winner_label = ttk.Label(self.card_w, text="—", style="H.TLabel")
        self.winner_label.pack(anchor="w")
        self.winner_reason = ttk.Label(self.card_w, text="", style="Card.TLabel", wraplength=320, justify="left")
        self.winner_reason.pack(anchor="w")

        # Merged/summary JSON
        row5 = ttk.Frame(wrap); row5.pack(fill="both", expand=True)
        ttk.Label(row5, text="Merged result (JSON):", style="H.TLabel").pack(anchor="w")
        self.out = tk.Text(row5, height=12, bg="#0f0f0f", fg=FG, insertbackground=FG, wrap="word")
        self.out.pack(fill="both", expand=True)
        self._attach_scrollbar(self.out, row5)

        # Solution area
        row6 = ttk.Frame(wrap); row6.pack(fill="both", expand=True, pady=(6, 0))
        top6 = ttk.Frame(row6); top6.pack(fill="x")
        ttk.Label(top6, text="Solution (ready to paste back to Claude):", style="H.TLabel").pack(side="left")
        ttk.Button(top6, text="Submit to Claude", command=self.submit_to_claude).pack(side="right")
        ttk.Button(top6, text="Copy Solution", command=self.copy_solution).pack(side="right", padx=(8, 8))
        self.solution = tk.Text(row6, height=10, bg="#101417", fg=FG, insertbackground=FG, wrap="word")
        self.solution.pack(fill="both", expand=True)
        self._attach_scrollbar(self.solution, row6)

        self.after(100, self._pump)

    # UI helpers
    def _attach_scrollbar(self, text_widget: tk.Text, parent: ttk.Frame):
        sb = ttk.Scrollbar(parent, orient="vertical", command=text_widget.yview)
        text_widget.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")

    def _make_score_block(self, parent: ttk.LabelFrame) -> Dict[str, ttk.Label]:
        grid = ttk.Frame(parent, style="Card.TFrame"); grid.pack(fill="x")
        fields = ["grade", "correctness", "security", "performance", "clarity", "maintainability", "total"]
        labels: Dict[str, ttk.Label] = {}
        r = 0
        for f in fields:
            ttk.Label(grid, text=f"{f.capitalize()}:", style="Card.TLabel").grid(row=r, column=0, sticky="w", padx=(0,8), pady=2)
            lbl = ttk.Label(grid, text="—", style="Card.TLabel")
            lbl.grid(row=r, column=1, sticky="w", pady=2)
            labels[f] = lbl
            r += 1
        return labels

    def _paste(self):
        try:
            txt = self.clipboard_get()
            self.reply.delete("1.0", "end")
            self.reply.insert("1.0", txt)
        except Exception:
            pass

    # Actions
    def on_evaluate(self):
        if self._thread and self._thread.is_alive():
            messagebox.showinfo("Busy", "Already evaluating")
            return
        claude = self.reply.get("1.0", "end").strip()
        if not claude:
            messagebox.showerror("Missing", "Paste Claude's reply to evaluate.")
            return
        goal = self.goal_var.get().strip()
        ctx = self.ctx.get("1.0", "end").strip()
        checks = [k for k, v in self.chk_vars.items() if v.get()]

        # reset UI
        self.status.config(text="Starting")
        self.pb["value"] = 0
        self.out.delete("1.0", "end")
        self.solution.delete("1.0", "end")
        for card in (self._scores_a, self._scores_b):
            for lbl in card.values():
                lbl.config(text="—")
        self.winner_label.config(text="—")
        self.winner_reason.config(text="")

        fast = self.fast_var.get()
        self.mode_label.config(text=f"Mode: {'FAST' if fast else 'FULL'}")

        self._thread = threading.Thread(
            target=self._worker, args=(claude, goal, ctx, checks, fast), daemon=True
        )
        self._thread.start()

    def _worker(self, claude: str, goal: str, ctx: str, checks: List[str], fast: bool):
        try:
            self._q.put(("progress", 10, "Reviewer A"))
            # A
            a = chat_provider(
                REVIEWER_A_PROVIDER,
                [{"role": "system", "content": CRITIC_SYSTEM},
                 {"role": "user", "content": make_user_prompt(claude, goal, ctx, checks)}],
                True,
                REVIEWER_A_MODEL,
            )
            a_json = safe_json(a)

            self._q.put(("progress", 40, "Reviewer B"))
            # B
            b = chat_provider(
                REVIEWER_B_PROVIDER,
                [{"role": "system", "content": CRITIC_SYSTEM},
                 {"role": "user", "content": make_user_prompt(claude, goal, ctx, checks)}],
                True,
                REVIEWER_B_MODEL,
            )
            b_json = safe_json(b)

            if fast:
                # FAST summary + judge creates Solution text
                a_total = score_total(a_json.get("scores", {}))
                b_total = score_total(b_json.get("scores", {}))
                if a_total > b_total:
                    winner = "A"; reason = f"{REVIEWER_A_NAME} (Left) has higher total score ({a_total:.1f} > {b_total:.1f})."
                elif b_total > a_total:
                    winner = "B"; reason = f"{REVIEWER_B_NAME} (Right) has higher total score ({b_total:.1f} > {a_total:.1f})."
                else:
                    winner = "tie"; reason = f"Totals are equal ({a_total:.1f} = {b_total:.1f})."

                summary = {
                    "summary": "FAST comparison by totals",
                    "grade": "approve" if max(a_total, b_total) >= 35 else "revise",
                    "winner": winner,
                    "reason": reason,
                    "a_scores": a_json.get("scores", {}),
                    "b_scores": b_json.get("scores", {}),
                }

                self._q.put(("progress", 70, "Synthesizing solution"))
                solution = chat_provider(
                    JUDGE_PROVIDER,
                    [
                        {"role": "system", "content": SOLUTION_SYSTEM},
                        {
                            "role": "user",
                            "content": (
                                f"GOAL:\n{goal}\n\nCONTEXT:\n{ctx}\n\n"
                                f"REVIEW A (JSON):\n{json.dumps(a_json)}\n\n"
                                f"REVIEW B (JSON):\n{json.dumps(b_json)}\n\n"
                                "Produce ONE improved final answer/patch. Return plain text."
                            ),
                        },
                    ],
                    False,
                    JUDGE_MODEL,
                )

                res = {
                    "mode": "FAST",
                    "final": summary,
                    "a_review": a_json,
                    "b_review": b_json,
                    "a_name": REVIEWER_A_NAME,
                    "b_name": REVIEWER_B_NAME,
                    "solution": solution,
                }
                self._q.put(("progress", 100, "Done (FAST)"))

            else:
                # FULL: judge merges JSON + also writes solution
                self._q.put(("progress", 70, "Judge (merge)"))
                merged = chat_provider(
                    JUDGE_PROVIDER,
                    [{"role": "system", "content": JUDGE_SYSTEM},
                     {"role": "user", "content": f"Review A:\n{json.dumps(a_json)}\n\nReview B:\n{json.dumps(b_json)}\n\nMerge into final JSON."}],
                    True,
                    JUDGE_MODEL,
                )

                self._q.put(("progress", 85, "Synthesizing solution"))
                solution = chat_provider(
                    JUDGE_PROVIDER,
                    [
                        {"role": "system", "content": SOLUTION_SYSTEM},
                        {
                            "role": "user",
                            "content": (
                                f"GOAL:\n{goal}\n\nCONTEXT:\n{ctx}\n\n"
                                f"MERGED REVIEW JSON:\n{merged}\n\n"
                                "Produce ONE improved final answer/patch. Return plain text."
                            ),
                        },
                    ],
                    False,
                    JUDGE_MODEL,
                )

                res = {
                    "mode": "FULL",
                    "final": safe_json(merged),
                    "a_review": a_json,
                    "b_review": b_json,
                    "a_name": REVIEWER_A_NAME,
                    "b_name": REVIEWER_B_NAME,
                    "solution": solution,
                }
                self._q.put(("progress", 100, "Done (FULL)"))

            self._q.put(("result", res))

        except Exception as e:
            self._q.put(("error", str(e)))

    def _pump(self):
        try:
            while True:
                msg = self._q.get_nowait()
                kind = msg[0]
                if kind == "progress":
                    _, val, text = msg
                    self.pb["value"] = val
                    self.status.config(text=text)
                elif kind == "result":
                    res = msg[1]
                    self.result_json = res
                    self._render_results(res)
                    self.status.config(text=f"Mode: {res.get('mode')}")
                elif kind == "error":
                    self.status.config(text="Error")
                    messagebox.showerror("Error", msg[1])
        except queue.Empty:
            pass
        self.after(100, self._pump)

    def _render_results(self, res: Dict[str, Any]):
        # Pretty JSON (merged or fast-summary)
        pretty = json.dumps(res.get("final", {}), indent=2, ensure_ascii=False)
        self.out.delete("1.0", "end")
        self.out.insert("1.0", pretty)

        # Solution text
        self.solution.delete("1.0", "end")
        if res.get("solution"):
            self.solution.insert("1.0", res["solution"])

        # Score cards
        a = res.get("a_review", {})
        b = res.get("b_review", {})
        a_scores = a.get("scores", {})
        b_scores = b.get("scores", {})

        def fill(card: Dict[str, ttk.Label], review: Dict[str, Any]):
            card["grade"].config(text=str(review.get("grade", "—")))
            sc = review.get("scores", {})
            card["correctness"].config(text=str(sc.get("correctness", "—")))
            card["security"].config(text=str(sc.get("security", "—")))
            card["performance"].config(text=str(sc.get("performance", "—")))
            card["clarity"].config(text=str(sc.get("clarity", "—")))
            card["maintainability"].config(text=str(sc.get("maintainability", "—")))
            card["total"].config(text=str(round(score_total(sc), 1)))

        fill(self._scores_a, a)
        fill(self._scores_b, b)

        # Winner display
        merged = res.get("final", {})
        winner_key = merged.get("winner")  # "A" | "B" | "tie" (present in FAST summary and can be in FULL merged JSON)
        if winner_key == "A":
            name = res.get("a_name", "Reviewer A")
        elif winner_key == "B":
            name = res.get("b_name", "Reviewer B")
        elif winner_key == "tie":
            name = "Tie"
        else:
            # fallback by totals
            a_total = score_total(a_scores); b_total = score_total(b_scores)
            name = res.get("a_name", "Reviewer A") if a_total >= b_total else res.get("b_name", "Reviewer B")
        self.winner_label.config(text=name)
        self.winner_reason.config(text=str(merged.get("reason", "")))

    # Utilities
    def copy_solution(self):
        txt = self.solution.get("1.0", "end").strip()
        if not txt:
            messagebox.showinfo("Nothing to copy", "No solution generated yet.")
            return
        self.clipboard_clear()
        self.clipboard_append(txt)
        messagebox.showinfo("Copied", "Solution copied to clipboard.")

    def submit_to_claude(self):
        self.copy_solution()
        try:
            webbrowser.open("https://claude.ai/new")
        except Exception:
            pass

    def save_json(self):
        """Save the entire result object (what the GUI is showing) to a JSON file."""
        if not self.result_json:
            messagebox.showinfo("Nothing to save", "Run an evaluation first.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile="mozart_review.json",
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.result_json, f, indent=2, ensure_ascii=False)
            messagebox.showinfo("Saved", f"Saved to {path}")
        except Exception as e:
            messagebox.showerror("Error", str(e))


if __name__ == "__main__":
    App().mainloop()
