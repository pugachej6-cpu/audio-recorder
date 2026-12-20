"""Яркий, легко читаемый стиль интерфейса: крупные цветные глянцевые кнопки, жёлтые закладки, красный баннер."""
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

BG = "#E4F2FB"        # светло-голубой фон
FONT = "Segoe UI"
GOLD = "#FFC800"
LINE = "#F5A800"      # оранжевая линия под закладками

# имя: (верх глянца, основной цвет, рамка, цвет текста)
PALETTE = {
    "red":    ("#FF5252", "#D40019", "#8A0010", "#FFFFFF"),
    "green":  ("#62E656", "#13A013", "#0B6B0B", "#FFFFFF"),
    "purple": ("#C28FFF", "#7A2FE0", "#4B1A94", "#FFFFFF"),
    "navy":   ("#4169DA", "#10307F", "#0A1E52", "#FFFFFF"),
    "orange": ("#FFB266", "#F07000", "#A04800", "#FFFFFF"),
    "blue":   ("#5CB4FF", "#1769D6", "#0B3F8C", "#FFFFFF"),
    "yellow": ("#FFF07A", "#FFD000", "#C99A00", "#1A1A1A"),
    "white":  ("#FFFFFF", "#E6F1FA", "#B3CFE6", "#1A1A1A"),
    "grey":   ("#E6F0F8", "#BDD0E0", "#9DB5C8", "#1A1A1A"),
    "off":    ("#F4F4F4", "#DCDCDC", "#BBBBBB", "#8A8A8A"),
}


def _rgb(c):
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def blend(c1, c2, t):
    a, b = _rgb(c1), _rgb(c2)
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def round_rect(cv, x1, y1, x2, y2, r, **kw):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


def gloss(cv, x1, y1, x2, y2, r, **kw):
    """Верхняя половина кнопки со скруглёнными верхними углами и ровным низом."""
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1)))
    pts = [x1, y2, x1, y2, x1, y1 + r, x1, y1, x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2, x2, y2]
    return cv.create_polygon(pts, smooth=True, **kw)


class RoundButton(tk.Canvas):
    """Кнопка со скруглёнными углами и глянцем. Умеет: text, state, color, selected, command."""

    def __init__(self, parent, text="", command=None, color="white", width=None, height=38,
                 state="normal", selected=False, check=False, font_size=11, radius=14):
        super().__init__(parent, height=height, highlightthickness=0, bd=0, bg=BG, cursor="hand2")
        self._text, self._cmd, self._color = text, command, color
        self._state, self._selected, self._check = state, selected, check
        self._h, self._radius = height, radius
        self._font = tkfont.Font(family=FONT, size=font_size, weight="bold")
        self._hover = self._pressed = False
        self._fixed_w = width
        self._update_req()
        for ev, fn in (("<Enter>", self._enter), ("<Leave>", self._leave), ("<ButtonPress-1>", self._press),
                       ("<ButtonRelease-1>", self._release), ("<Configure>", lambda e: self._draw())):
            self.bind(ev, fn)

    def _label(self):
        return ("✔ " if (self._check and self._selected) else "") + self._text

    def _update_req(self):
        extra = "✔ " if self._check else ""
        w = self._fixed_w or (self._font.measure(extra + self._text) + 40)
        tk.Canvas.configure(self, width=w)
        self._wreq = w

    # --- совместимость с ttk.Button: config(text=..., state=..., command=...)
    def config(self, cnf=None, **kw):
        own = {k: kw.pop(k) for k in ("text", "state", "color", "command", "selected") if k in kw}
        if cnf or kw:
            tk.Canvas.configure(self, cnf, **kw)
        if "text" in own:
            self._text = own["text"]; self._update_req()
        if "state" in own:
            self._state = own["state"]
            tk.Canvas.configure(self, cursor="hand2" if self._state != "disabled" else "arrow")
        if "color" in own:
            self._color = own["color"]
        if "command" in own:
            self._cmd = own["command"]
        if "selected" in own:
            self._selected = bool(own["selected"])
        self._draw()

    configure = config

    def _enter(self, _e):
        self._hover = True; self._draw()

    def _leave(self, _e):
        self._hover = self._pressed = False; self._draw()

    def _press(self, _e):
        if self._state != "disabled":
            self._pressed = True; self._draw()

    def _release(self, e):
        was = self._pressed
        self._pressed = False
        self._draw()
        if was and self._state != "disabled" and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            if self._cmd:
                self._cmd()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        w = self._wreq if w <= 1 else w
        h = self._h if self.winfo_height() <= 1 else self.winfo_height()
        top, base, border, fg = PALETTE["off" if self._state == "disabled" else self._color]
        if self._hover and self._state != "disabled":
            top, base = blend(top, "#FFFFFF", 0.22), blend(base, "#FFFFFF", 0.14)
        r, bw = self._radius, (3 if self._selected else 2)
        ring = GOLD if self._selected else border
        by = h - 4                                                   # нижняя граница кнопки (под ней тень)
        round_rect(self, 2, 3, w - 2, h - 1, r, fill="#B7C9D8", outline="")             # тень
        round_rect(self, 1, 1, w - 3, by, r, fill=ring, outline="")                     # рамка
        round_rect(self, 1 + bw, 1 + bw, w - 3 - bw, by - bw, max(2, r - bw), fill=base, outline="")   # тело
        gloss(self, 2 + bw, 2 + bw, w - 4 - bw, by / 2 + 3, max(2, r - bw), fill=top, outline="")     # глянец
        cx, cy = w / 2, by / 2 + 1 + (1 if self._pressed else 0)
        label = self._label()
        if fg == "#FFFFFF":
            self.create_text(cx + 1, cy + 1, text=label, font=self._font, fill=border)
        self.create_text(cx, cy, text=label, font=self._font, fill=fg)


def auto_color(text):
    t = text.lower()
    for key, col in (("остановить", "red"), ("обновить", "green"), ("ярлык", "orange"), ("пауза", "orange"), ("продолжить", "green"), ("журнал", "blue"), ("начать запись", "green"), ("сохранить результат", "green"),
                     ("конвертировать", "green"), ("добавить фрагмент", "green"), ("добавить файлы", "purple"),
                     ("открыть файл", "purple"), ("открыть последнюю", "orange"), ("выделить мышью", "orange"),
                     ("обрезать", "orange"), ("вырезать", "red"), ("удалить", "red"), ("просмотр", "blue"),
                     ("здесь", "blue"), ("применить время", "navy"), ("проект", "navy")):
        if key in t:
            return col
    return "white"


class Btn(RoundButton):
    """Замена ttk.Button: тот же вызов Btn(parent, text=..., command=..., width=..., state=...), цвет по смыслу."""

    def __init__(self, parent, text="", command=None, width=None, state="normal", color=None, height=None, **_):
        small = bool(width) and width <= 8
        super().__init__(parent, text=text, command=command, color=color or auto_color(text),
                         width=(width * 9 + 8) if width else None, height=height or (32 if small else 38), state=state)


class ToggleBar(ttk.Frame):
    """Группа цветных переключателей вместо радиокнопок: выбранная получает золотую рамку и галочку."""

    def __init__(self, parent, var, options, per_row=None):
        super().__init__(parent)
        self.var, self.btns = var, {}
        per = per_row or len(options)
        for i, (value, label, color) in enumerate(options):
            b = RoundButton(self, text=label, color=color, command=lambda v=value: var.set(v), height=44, check=True)
            b.grid(row=i // per, column=i % per, padx=3, pady=3, sticky="ew")
            self.btns[value] = b
        for c in range(per):
            self.columnconfigure(c, weight=1)
        var.trace_add("write", lambda *_: self.refresh())
        self.refresh()

    def refresh(self):
        cur = self.var.get()
        for v, b in self.btns.items():
            b.config(selected=(v == cur))


class TabBar(ttk.Frame):
    """Большие закладки: активная жёлтая, остальные серо-голубые (как в Súper Calendario)."""

    def __init__(self, parent, nb, items):
        super().__init__(parent)
        self.nb, self.btns = nb, []
        for i, (widget, title) in enumerate(items):
            b = RoundButton(self, text=title, color="grey", height=48, font_size=12, radius=16,
                            command=lambda w=widget: nb.select(w))
            b.grid(row=0, column=i, padx=2, sticky="ew")
            self.columnconfigure(i, weight=1)
            self.btns.append(b)
        nb.bind("<<NotebookTabChanged>>", lambda e: self.refresh(), add="+")
        self.refresh()

    def refresh(self):
        try:
            cur = self.nb.index("current")
        except Exception:
            cur = 0
        for i, b in enumerate(self.btns):
            b.config(color="yellow" if i == cur else "grey")


class Banner(tk.Canvas):
    """Красный баннер с золотым заголовком; логотип Panacea Universal слева."""

    def __init__(self, parent, title, subtitle="", logo=None, height=92):
        super().__init__(parent, height=height, highlightthickness=0, bd=0, bg="#D40019")
        self.title_text, self.subtitle, self.logo, self.h = title, subtitle, logo, height
        self.bind("<Configure>", lambda e: self.draw())

    def draw(self):
        self.delete("all")
        w, h = max(self.winfo_width(), 400), self.h
        n = 24
        for i in range(n):
            y0 = i * (h - 4) / n
            self.create_rectangle(0, y0, w, y0 + (h - 4) / n + 1, fill=blend("#F5202F", "#B00014", i / (n - 1)), outline="")
        self.create_rectangle(0, h - 4, w, h, fill="#FFFFFF", outline="")
        if self.logo:
            self.create_image(10, h - 8, image=self.logo, anchor="sw")
        font, cx, cy = (FONT, 28, "bold"), w / 2, h * 0.40
        for dx, dy in ((-2, -2), (2, -2), (-2, 2), (2, 2), (0, 3), (3, 0), (-3, 0), (0, -3)):
            self.create_text(cx + dx, cy + dy, text=self.title_text, font=font, fill="#6B3A00")
        self.create_text(cx, cy, text=self.title_text, font=font, fill="#FFD43B")
        self.create_text(cx, cy - 2, text=self.title_text, font=font, fill="#FFE98A")
        self.create_text(cx, h - 16, text=self.subtitle, font=(FONT, 11, "bold"), fill="#FFFFFF")


class Header(tk.Canvas):
    """Шапка программы: слева торговая марка Panacea Universal, рядом неоновый баннер «Audio Video Recorder»."""

    def __init__(self, parent, banner, logo, bg="#07040B", height=140):
        super().__init__(parent, height=height, highlightthickness=0, bd=0, bg=bg)
        self.banner, self.logo, self.h = banner, logo, height
        self.bind("<Configure>", lambda e: self.draw())

    def draw(self):
        self.delete("all")
        w = max(self.winfo_width(), 400)
        if self.banner:
            bw = self.banner.width()
            self.create_image(max(w / 2, 186 + bw / 2), self.h / 2, image=self.banner)   # по центру, но не наезжая на логотип
        if self.logo:
            self.create_image(16, self.h / 2, image=self.logo, anchor="w")
        self.create_rectangle(0, self.h - 3, w, self.h, fill="#D40019", outline="")


class ScrollFrame(ttk.Frame):
    """Прокручиваемая страница: на маленьком экране всё доступно колесом мыши."""

    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, bg=BG)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.vsb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = ttk.Frame(self.canvas)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self._on_canvas)
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

    def _on_canvas(self, e):
        self.canvas.itemconfigure(self._win, width=max(e.width, self.inner.winfo_reqwidth()))

    def _wheel(self, e):
        if self.inner.winfo_reqheight() > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(-e.delta / 120), "units")


def apply_style(root):
    """Общий стиль всех обычных элементов: крупные шрифты, светлый фон, жёлтые заголовки таблиц."""
    root.configure(bg=BG)
    root.option_add("*TCombobox*Listbox.font", (FONT, 11))
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except Exception:
        pass
    st.configure(".", background=BG, foreground="#1A1A1A", font=(FONT, 11))
    st.configure("TFrame", background=BG)
    st.configure("TLabel", background=BG, font=(FONT, 11))
    st.configure("TLabelframe", background=BG, bordercolor="#8FB8D8", relief="solid", borderwidth=2)
    st.configure("TLabelframe.Label", background=BG, foreground="#0B3F8C", font=(FONT, 11, "bold"))
    st.configure("TCheckbutton", background=BG, font=(FONT, 11, "bold"))
    st.configure("TRadiobutton", background=BG, font=(FONT, 11, "bold"))
    st.configure("TEntry", padding=5, fieldbackground="#FFFFFF", bordercolor="#8FB8D8")
    st.configure("TCombobox", padding=5, arrowsize=18, fieldbackground="#FFFFFF", bordercolor="#8FB8D8")
    st.map("TCombobox", fieldbackground=[("readonly", "#FFFFFF")], bordercolor=[("focus", "#1769D6")])
    st.configure("Treeview", font=(FONT, 11), rowheight=28, background="#FFFFFF", fieldbackground="#FFFFFF",
                 bordercolor="#8FB8D8")
    st.configure("Treeview.Heading", font=(FONT, 11, "bold"), background="#FFD000", foreground="#1A1A1A",
                 bordercolor="#C99A00", padding=5)
    st.map("Treeview", background=[("selected", "#FFE45C")], foreground=[("selected", "#000000")])
    st.configure("Horizontal.TProgressbar", troughcolor="#CFE3F1", background="#13A013", thickness=14)
    st.configure("Horizontal.TScale", background=BG, troughcolor="#9DC5E4")
    st.configure("TNotebook", background=BG, borderwidth=0, tabmargins=0)
    st.layout("TNotebook.Tab", [])        # настоящие закладки скрыты: вместо них большие цветные (TabBar)
