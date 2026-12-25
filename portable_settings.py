"""Settings for the Tk panel. All changes go through the shared integration manager."""
from tkinter import messagebox, ttk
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
    body = ttk.Frame(top, padding=20)
    body.pack(fill="both", expand=True)

    def apply(action="status", key=None):
        if action == "uninstall" and not messagebox.askokcancel(
                "卸载全部接入", "移除 Agent Dock 的 Hook 和插件，保留应用、状态和聊天记录？", parent=top):
            return
        data = manager.manage([action] + ([key] if key else []))
        for child in body.winfo_children():
            child.destroy()
        ttk.Label(body, text="接入管理    " + data["version"], font=("Segoe UI", 14, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))
        ttk.Button(body, text="重新检测", command=apply).grid(row=0, column=2, sticky="e")
        for i, item in enumerate(data["items"], 1):
            row = i*2
            key = item["key"]
            state = item["state"]
            desc = {"blocked":"需检查", "repair":"待修复", "off":"未启用", "on":"已配置"}[state]
            ttk.Separator(body).grid(row=row-1, column=0, columnspan=3, sticky="ew")
            ttk.Label(body, text=item["label"] + "  ·  " + desc + "\n" + item["detail"], width=38,
                      wraplength=300).grid(row=row, column=0, sticky="w", pady=10)
            if state in ("off", "repair"):
                ttk.Button(body, text="启用" if state=="off" else "修复",
                           command=lambda k=key: apply("enable", k)).grid(row=row, column=1)
            if item["active"]:
                ttk.Button(body, text="停用", command=lambda k=key: apply("disable", k)).grid(row=row, column=2)
        ttk.Label(body, text=data["error"] or data["navigation"], wraplength=450).grid(
            row=10, column=0, columnspan=3, sticky="w", pady=10)
        ttk.Button(body, text="卸载全部接入", command=lambda: apply("uninstall", "all")).grid(
            row=11, column=0, sticky="w")
        ttk.Button(body, text="修复已启用项", command=lambda: apply("repair", "all")).grid(
            row=11, column=1, columnspan=2, sticky="e")

    apply()
