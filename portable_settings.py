"""Settings for the Tk panel. All changes go through the shared integration manager."""
from tkinter import messagebox
from palette import BG, CARD, MUTED, TEAL, GOLD, INK, LINE, RED
import tkinter as tk
import manager


def show(panel):
    old = getattr(panel, "settings", None)
    if old and old.winfo_exists():
        old.lift()
        return
    top = panel.settings = tk.Toplevel(panel.root)
    top.title("Agent Dock · 接入管理")
    top.attributes("-topmost", True)
    top.resizable(False, False)
    body = tk.Frame(top, bg=BG, padx=20, pady=20)
    body.pack(fill="both", expand=True)

    def button(text, command, color=TEAL):
        return tk.Button(body, text=text, command=command, bg=CARD, fg=color, relief="flat",
                         activebackground=LINE, activeforeground=color, padx=10, pady=5, bd=0)

    def apply(action="status", key=None):
        if action == "uninstall" and not messagebox.askokcancel(
                "卸载全部接入", "移除 Agent Dock 的 Hook 和插件，保留应用、状态和聊天记录？", parent=top):
            return
        data = manager.manage([action] + ([key] if key else []))
        for child in body.winfo_children():
            child.destroy()
        tk.Label(body, bg=BG, fg=INK, text="接入管理    " + data["version"], font=("Segoe UI", 14, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))
        button(text="重新检测", command=apply).grid(row=0, column=2, sticky="e")
        for i, item in enumerate(data["items"], 1):
            row = i*2
            key = item["key"]
            state = item["state"]
            desc = {"blocked":"需检查", "repair":"待修复", "off":"未启用", "on":"已配置"}[state]
            tk.Frame(body, height=1, bg=LINE).grid(row=row-1, column=0, columnspan=3, sticky="ew")
            slot = tk.Frame(body, bg=BG)
            slot.grid(row=row, column=0, sticky="w", pady=10, padx=(0, 12))
            tone = TEAL if state == "on" else MUTED if state == "off" else GOLD
            tk.Label(slot, text=item["label"], bg=BG, fg=INK, font=("Segoe UI", 11, "bold")).grid(
                row=0, column=0, sticky="w")
            tk.Label(slot, text=desc, bg=CARD, fg=tone, padx=6).grid(row=0, column=1, sticky="w", padx=6)
            tk.Label(slot, text=item["detail"], bg=BG, fg=MUTED, justify="left", wraplength=320).grid(
                row=1, column=0, columnspan=2, sticky="w", pady=(3, 0))
            if state in ("off", "repair"):
                button(text="启用" if state=="off" else "修复",
                           command=lambda k=key: apply("enable", k)).grid(row=row, column=1)
            if item["active"]:
                button(text="停用", command=lambda k=key: apply("disable", k)).grid(row=row, column=2)
        tk.Label(body, bg=BG, fg=RED if data["error"] else MUTED, text=data["error"] or data["navigation"], wraplength=450).grid(
            row=2*len(data["items"])+1, column=0, columnspan=3, sticky="w", pady=10)
        button(text="卸载全部接入", color=RED, command=lambda: apply("uninstall", "all")).grid(
            row=2*len(data["items"])+2, column=0, sticky="w")
        button(text="修复已启用项", command=lambda: apply("repair", "all")).grid(
            row=2*len(data["items"])+2, column=1, columnspan=2, sticky="e")

    apply()
