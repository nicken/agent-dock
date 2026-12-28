"""Windows and Linux panel. The display and collection live on separate threads."""
import json
import time
from concurrent.futures import ThreadPoolExecutor

from providers import collect, STORE, ENDED, WAIT, NAMES
from palette import BG, CARD, MUTED, TEAL, GOLD, INK, LINE, BLUE, RED
from palette import MARK_WAIT, MARK_RUN, MARK_DONE, MARK_IDLE

PHASE = {"running": "执行中", "approval": "待审批", "input": "待回复", "failed": "失败",
         "completed": "已完成", "interrupted": "已中断", "uncertain": "待确认"}


class Alerts:
    def __init__(self):
        self.last = None
        self.waiting = set()
        self.seen = {}
        self.running = set()

    def update(self, rows, now):
        waiting = {(r["turn"], r["notice"]) for r in rows if r["phase"] in WAIT}
        fresh = bool(waiting - self.waiting)
        self.seen = {k:v for k,v in self.seen.items() if now-v < 1800}
        for r in rows:
            if r["phase"] != "completed":
                continue
            k = r["turn"]
            if self.last is not None and k not in self.seen and (k in self.running or r["stamp"] >= self.last-2):
                fresh = True
            self.seen[k] = now
        self.running = {r["turn"] for r in rows if r["phase"] not in ENDED}
        self.waiting, self.last = waiting, now
        return fresh


def tab_summary(rows):
    phases = [r["phase"] for r in rows]
    waiting = sum(p in WAIT for p in phases)
    running = phases.count("running")
    completed = phases.count("completed")
    color = MARK_WAIT if waiting else MARK_RUN if running else MARK_DONE if completed else MARK_IDLE
    counts = [(waiting, "待处理"), (phases.count("uncertain"), "待确认"),
              (completed, "已完成"), (sum(p in ENDED for p in phases), "已结束")]
    detail = next((f"{n} {label}" for n, label in counts if n), "")
    return color, f"{running} 进行中", detail


class TabHover:
    # Position files store the original 38 x 78 tab. Keep its centre and side.
    @staticmethod
    def tab_frame(x, y, width):
        w, h = 132, 56
        left = x if x < width / 2 else x + 38 - w
        return max(0, min(width-w, left)), y + (78-h)//2, w, h

    @staticmethod
    def marker_frame(x, y, width):
        # Keep the target centred on the tab's height, even after dragging it inland.
        return (0 if x < width / 2 else width - 3, y + (78 - 48) // 2, 3, 48)

    def __init__(self):
        self.visible = False
        self.since = None

    def update(self, now, point, x, y, width):
        px, py = point
        edge = 0 if x < width / 2 else width - 12
        near = y-12 <= py < y+90
        inside = (x <= px < x+38 and y <= py < y+78) or (edge <= px < edge+12 and near)
        if self.visible:
            left, _, w, _ = self.tab_frame(x, y, width)
            inside = near and min(left, edge)-4 <= px < max(left+w, edge+12)+4
        if inside == self.visible:
            self.since = None
        elif self.since is None:
            self.since = now
        elif now - self.since >= (0.35 if self.visible else 0.04):
            self.visible = inside
            self.since = None
        return self.visible


class Panel:
    def __init__(self, tk, root):
        self.root = root
        self.hover = TabHover()
        root.title("Agent Dock")
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        self.canvas = tk.Canvas(root, bg=BG, highlightthickness=0, cursor="hand2")
        self.canvas.pack(fill="both", expand=True)
        self.sw, self.sh = root.winfo_screenwidth(), root.winfo_screenheight()
        self.x, self.y = self.sw - 38, 128
        try:
            x, y = json.loads((STORE / "position.json").read_text())
            self.x, self.y = int(x), int(y)
        except (ValueError, TypeError, OSError, OverflowError):
            pass
        self.alerts = Alerts()
        self.start = None
        self.expanded = False
        self.rows, self.warnings = [], []
        self.page = 0
        self.per = min(6, max(1, (self.sh-130)//60))
        self.status = ""
        self.deadline = 0
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.move)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<Button-3>", self.copy_id)
        self.draw()
        self.root.after(50, self.track_mouse)

    def track_mouse(self):
        if not self.expanded and not self.start:
            was_visible = self.hover.visible
            if self.hover.update(time.monotonic(), self.root.winfo_pointerxy(), self.x, self.y, self.sw) != was_visible:
                self.draw()
        self.root.after(50, self.track_mouse)

    def draw(self):
        c = self.canvas
        c.delete("all")
        color, title, detail = tab_summary(self.rows)
        self.x, self.y = max(0, min(self.sw-38, self.x)), max(0, min(self.sh-78, self.y))
        if self.expanded:
            self.hover = TabHover()
        elif not self.hover.visible:
            # Resize the same window so the rest of the desktop stays clickable.
            self.left, self.top, w, h = self.hover.marker_frame(self.x, self.y, self.sw)
            self.root.geometry(f"{w}x{h}+{self.left}+{self.top}")
            c.create_line(1, 1, 1, h-2, width=w, fill=color, capstyle="round")
            return
        waiting = len(self.alerts.waiting)
        self.page = min(self.page, max(0, (len(self.rows)-1)//self.per))
        items = self.rows[self.page*self.per:(self.page+1)*self.per]
        if self.expanded:
            w, h = 352, 88 + 60 * max(1, len(items))
            x = self.x if self.x < self.sw/2 else self.x + 38-w
            self.left, self.top = max(0, min(self.sw-w, x)), max(0, min(self.sh-h, self.y))
        else:
            self.left, self.top, w, h = self.hover.tab_frame(self.x, self.y, self.sw)
        self.root.geometry(f"{w}x{h}+{self.left}+{self.top}")
        c.create_rectangle(0,0,w-1,h-1,outline=LINE)
        def label(x,y,text,color=INK,size=10,anchor="w",bold=False,limit=None):
            item = c.create_text(x,y,text=text,fill=color,anchor=anchor,
                                 font=("Segoe UI",size,"bold" if bold else "normal"))
            if limit and c.bbox(item)[2] > limit:
                lo, hi = 0, len(text)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    c.itemconfigure(item, text=text[:mid] + "…")
                    if c.bbox(item)[2] > limit:
                        hi = mid - 1
                    else:
                        lo = mid
                c.itemconfigure(item, text=text[:lo] + "…")
        if not self.expanded:
            c.create_oval(10,24,18,32,fill=color,outline="")
            label(26,18 if detail else 28,title,INK,10,bold=True,limit=112)
            if detail:
                label(26,38,detail,GOLD if waiting else MUTED,9,limit=112)
            label(119,28,"‹" if self.x>self.sw/2 else "›",MUTED,13,"center")
            return
        label(15,23,"Agent Dock",TEAL,12,bold=True)
        label(116,23,f"{title}   {waiting} 待处理",GOLD if waiting else MUTED,9,limit=224)
        label(246,23,"设置",TEAL,9,"center")
        label(288,23,"收起",MUTED,9,"center")
        label(330,23,"×",MUTED,15,"center")
        if not items:
            label(16,68,"正在等待新任务",INK,11)
            label(16,91,"点设置，按需启用助手。",MUTED,9)
        for i, r in enumerate(items):
            y = 46 + 60*i
            phase = r["phase"]
            fill = "#fff6e9" if phase in WAIT else "#edf8f5" if phase == "completed" else CARD
            c.create_rectangle(7,y,345,y+55,fill=fill,outline="")
            color = GOLD if phase in WAIT else {"completed": TEAL, "running": BLUE,
                                                "failed": RED, "interrupted": RED}.get(phase, MUTED)
            if r["app"] == "dsh":
                label(16,y+16,r["title"],INK,10,bold=True,limit=252)
                label(16,y+38,r["project"]+"  ·  "+NAMES["dsh"],MUTED,8,limit=334)
            else:
                label(16,y+16,NAMES[r["app"]],INK,10,bold=True)
                label(16,y+38,r["project"][:14]+"  ·  "+r["id"][-8:],MUTED,8)
            label(333,y+18,PHASE[phase],color,10,"e")
        label(14,h-20,self.status or " ".join(self.warnings) or "单击定位窗口 · 右键复制 ID",MUTED,9)
        if len(self.rows)>self.per:
            label(265,h-21,"‹",TEAL,15,"center")
            label(296,h-20,str(self.page+1),INK,10,"center")
            label(329,h-21,"›",TEAL,15,"center")

    def press(self,e):
        if not self.expanded and not self.hover.visible:
            self.hover.visible = True
            self.hover.since = None
            self.draw()
        self.start = e.x_root, e.y_root, self.left, self.top
        self.moved = False

    def move(self,e):
        if not self.start:
            return
        x,y,left,top = self.start
        dx,dy = e.x_root-x,e.y_root-y
        self.moved |= dx*dx + dy*dy >= 16
        if self.moved:
            w = self.root.winfo_width()
            self.left = max(0,min(self.sw-w,left+dx))
            self.top = max(0,min(self.sh-self.root.winfo_height(),top+dy))
            self.root.geometry(f"+{self.left}+{self.top}")

    def release(self,e):
        if not self.start:
            return
        self.move(e)
        self.start = None
        self.deadline = time.time()+8
        self.status = ""
        if self.moved:
            w = self.root.winfo_width()
            self.x = self.left + (w-38 if self.left+w/2 > self.sw/2 else 0)
            self.y = self.top if self.expanded else self.top - (78-self.root.winfo_height())//2
            if self.x <= 12:
                self.x = 0
            if self.x >= self.sw-50:
                self.x = self.sw-38
            try:
                STORE.mkdir(mode=0o700, exist_ok=True)
                (STORE / "position.json").write_text(json.dumps([self.x,self.y]))
            except OSError:
                self.status = "位置无法保存"
        elif not self.expanded:
            self.expanded = True
        elif e.y < 46:
            if e.x >= 311:
                self.root.destroy()
                return
            if 224 <= e.x < 268:
                from portable_settings import show
                show(self)
                return
            self.expanded = False
        elif e.y >= self.root.winfo_height()-42:
            if e.x >= 247:
                self.page = max(0,self.page+(1 if e.x>296 else -1))
        else:
            n = self.page*self.per + (e.y-46)//60
            if n < len(self.rows):
                self.navigate(self.rows[n])
        self.draw()

    def copy_id(self, e):
        if not self.expanded or not 46 <= e.y < self.root.winfo_height()-42:
            return
        n = self.page*self.per + (e.y-46)//60
        if n < len(self.rows):
            self.root.clipboard_clear()
            self.root.clipboard_append(self.rows[n]["id"].split(":",1)[-1])
            self.status = "已复制会话 ID"
            self.draw()

    def navigate(self, row):
        from native_windows import focus
        def jump():
            current = collect()[0]
            if not any(all(r[k] == row[k] for k in ("id","turn","target")) for r in current):
                return "会话已变化，请重试"
            if row["app"] == "dsh":
                import harness
                outcome = harness.focus(STORE / "harness", row["id"], row["turn"], row["target"])
                return {"focused": "", "stale": "会话已变化", "timeout": "未确认 Harness 会话"}.get(
                    outcome, "无法唤起 Harness")
            return focus(row["target"])
        self.status = "正在确认窗口…"
        job = self.pool.submit(jump)
        def finish():
            if not job.done():
                self.root.after(60, finish)
                return
            self.status = "窗口定位失败" if job.exception() else job.result()
            self.deadline = time.time()+8
            if not self.status:
                self.expanded = False
            self.draw()
        finish()

    def poll(self, pool):
        self.pool = pool
        future = pool.submit(collect)
        def check():
            if not future.done() or self.start:
                self.root.after(80, check)
                return
            now = time.time()
            if future.exception():
                self.warnings = ["读取失败，正在重试"]
            else:
                rows,self.warnings = future.result()
                self.rows = sorted(rows, key=lambda r: (r["phase"] not in WAIT, r["phase"]!="completed", -r["stamp"]))
                if self.alerts.update(rows, int(now)):
                    self.page, self.expanded, self.status = 0, True, ""
                    self.deadline = now+8
                    self.root.lift()
                elif self.root.winfo_containing(*self.root.winfo_pointerxy()) or self.alerts.waiting:
                    self.deadline = now+8
                elif now >= self.deadline:
                    self.expanded = False
            self.draw()
            self.root.after(1800,self.poll,pool)
        check()


def run(test=False):
    import tkinter as tk
    root = tk.Tk()
    panel = Panel(tk, root)
    with ThreadPoolExecutor(max_workers=1) as pool:
        if test:
            root.update_idletasks()
            assert (root.winfo_width(), root.winfo_height()) == (3, 48)
            panel.hover.visible = True
            panel.draw()
            root.update()
            assert (root.winfo_width(), root.winfo_height()) == (132, 56)
            assert any(panel.canvas.itemcget(k, "text") == "0 进行中"
                       for k in panel.canvas.find_all() if panel.canvas.type(k) == "text")
            panel.expanded = True
            panel.rows = [dict(app="dsh", title="长标题" * 40, project="sample", phase="input")]
            panel.draw()
            root.update_idletasks()
            assert root.winfo_width() == 352
            labels = [panel.canvas.itemcget(k, "text") for k in panel.canvas.find_all()
                      if panel.canvas.type(k) == "text"]
            assert "sample  ·  DeepSeek Harness" in labels and any(x.endswith("…") for x in labels)
            from portable_settings import show
            show(panel)
            root.update()
            assert panel.settings.winfo_exists()
            root.destroy()
            print("UI OK")
        else:
            panel.poll(pool)
            root.mainloop()
