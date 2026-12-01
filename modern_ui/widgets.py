"""Reusable standalone widgets: site selector bar and tooltip."""

import tkinter as tk

import customtkinter as ctk

from locales import ui_font
from ui_theme import (
    ACCENT, BG_CARD, BG_CARD_HOVER, BORDER, CONTROL_RADIUS, TEXT_SEC, WHITE,
)

class SiteSelectorBar(ctk.CTkFrame):
    _DROPDOWN_THRESHOLD = 3

    def __init__(self, master, sites, selected, command=None, **kwargs):
        super().__init__(
            master,
            fg_color=BG_CARD,
            border_color=BORDER,
            border_width=1,
            corner_radius=CONTROL_RADIUS,
            **kwargs)
        self.sites = sites
        self.command = command
        self.selected = selected
        self.buttons = {}
        self._dropdown = None

        if len(sites) > self._DROPDOWN_THRESHOLD:
            self._site_var = ctk.StringVar(value=selected)
            self._dropdown = ctk.CTkOptionMenu(
                self, variable=self._site_var, values=list(sites),
                command=self._on_dropdown_change, width=120, height=30,
                corner_radius=6, font=(ui_font(), 11, 'bold'),
                fg_color=BG_CARD, button_color=BG_CARD,
                button_hover_color=BG_CARD_HOVER,
                text_color=ACCENT,
                dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
                dropdown_text_color=WHITE,
                dynamic_resizing=False)
            self._dropdown.pack(padx=4, pady=3)
        else:
            for s in self.sites:
                btn = ctk.CTkButton(
                    self, text=s, width=64, height=30,
                    corner_radius=6,
                    font=(ui_font(), 11, 'bold'),
                    command=lambda site=s: self.set_selected(site, trigger_command=True))
                btn.pack(side='left', padx=2, pady=3)
                self.buttons[s] = btn
            self.set_selected(selected, trigger_command=False)

    def _on_dropdown_change(self, value):
        self.selected = value
        if self.command:
            self.command(value)

    def set_selected(self, site, trigger_command=False):
        self.selected = site
        if self._dropdown:
            self._dropdown.set(site)
        else:
            for s, btn in self.buttons.items():
                if s == site:
                    btn.configure(
                        fg_color=('#FDE8EC', '#2B161B'),
                        hover_color=('#FAD2DB', '#3F1F26'),
                        text_color=ACCENT)
                else:
                    btn.configure(
                        fg_color='transparent',
                        hover_color=BG_CARD_HOVER,
                        text_color=TEXT_SEC)
        if trigger_command and self.command:
            self.command(site)

    def get(self):
        return self.selected

    def set(self, site):
        self.set_selected(site, trigger_command=False)


# Backward compatibility alias
SourceSelectDropdown = SiteSelectorBar



class ToolTip:
    """Lightweight, themed floating tooltip that displays full text on hover."""
    def __init__(self, widget, text_func, delay_ms: int = 250, max_width: int = 400, only_if_truncated: bool = True):
        self.widget = widget
        self.text_func = text_func if callable(text_func) else (lambda: text_func)
        self.delay_ms = delay_ms
        self.max_width = max_width
        self.only_if_truncated = only_if_truncated
        self._tip_window = None
        self._after_id = None

        try:
            self.widget.bind('<Enter>', self._on_enter, add='+')
            self.widget.bind('<Leave>', self._on_leave, add='+')
            self.widget.bind('<ButtonPress>', self._on_leave, add='+')
            self.widget.bind('<Destroy>', self._on_destroy, add='+')
        except Exception:
            pass

    def _on_enter(self, event=None):
        self._cancel()
        try:
            self._after_id = self.widget.after(self.delay_ms, self._show)
        except Exception:
            pass

    def _on_leave(self, event=None):
        self._cancel()
        self._hide()

    def _on_destroy(self, event=None):
        self._cancel()
        self._hide()

    def _cancel(self):
        if self._after_id:
            try:
                self.widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def _show(self):
        self._after_id = None
        try:
            if not self.widget.winfo_exists():
                return
        except Exception:
            return

        text = self.text_func()
        if not text:
            return

        if self.only_if_truncated:
            try:
                widget_text = ''
                if hasattr(self.widget, 'cget'):
                    try:
                        widget_text = self.widget.cget('text')
                    except Exception:
                        pass
                if not widget_text and hasattr(self.widget, '_text'):
                    widget_text = getattr(self.widget, '_text', '')

                widget_text = str(widget_text or '').strip()
                full_text = str(text or '').strip()

                # If the widget already shows the entire text completely without truncation, skip tooltip
                if widget_text and widget_text == full_text and not widget_text.endswith('…') and not widget_text.endswith('...'):
                    return
            except Exception:
                pass

        self._hide()

        try:
            x = self.widget.winfo_pointerx() + 12
            y = self.widget.winfo_pointery() + 18
            screen_w = self.widget.winfo_screenwidth()
            screen_h = self.widget.winfo_screenheight()

            mode = 'dark'
            try:
                mode = ctk.get_appearance_mode().lower()
            except Exception:
                pass
            is_dark = (mode != 'light')

            bg_color = '#181820' if is_dark else '#FFFFFF'
            fg_color = '#F5F2EF' if is_dark else '#1B1817'
            border_color = '#363644' if is_dark else '#CEC8C0'

            tip = tk.Toplevel(self.widget)
            self._tip_window = tip
            tip.wm_overrideredirect(True)
            try:
                tip.wm_attributes('-topmost', True)
            except Exception:
                pass

            border_frame = tk.Frame(tip, bg=border_color, padx=1, pady=1)
            border_frame.pack(fill='both', expand=True)

            inner_frame = tk.Frame(border_frame, bg=bg_color, padx=9, pady=6)
            inner_frame.pack(fill='both', expand=True)

            lbl = tk.Label(
                inner_frame,
                text=text,
                justify='left',
                bg=bg_color,
                fg=fg_color,
                font=(ui_font(), 10),
                wraplength=self.max_width
            )
            lbl.pack()

            tip.update_idletasks()
            tip_w = tip.winfo_reqwidth()
            tip_h = tip.winfo_reqheight()

            if x + tip_w > screen_w - 12:
                x = screen_w - tip_w - 12
            if x < 12:
                x = 12
            if y + tip_h > screen_h - 12:
                y = max(12, self.widget.winfo_pointery() - tip_h - 10)
            if y < 12:
                y = 12

            tip.wm_geometry(f"+{x}+{y}")
        except Exception:
            self._hide()

    def _hide(self):
        tip = self._tip_window
        self._tip_window = None
        if tip:
            try:
                tip.destroy()
            except Exception:
                pass
