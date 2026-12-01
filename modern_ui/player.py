"""Preview video player: VLC embedding, controls, fullscreen and the CC/subtitle menu.

Mixed into gui_modern.ModernApp; methods rely on attributes ModernApp sets up.
"""

import os
import sys
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox

import customtkinter as ctk

from locales import T, ui_font
from subtitle import SubtitleManager
from translation_settings_ui import ModalOverlay
from ui_theme import (
    ACCENT, ACCENT_DIM, ACCENT_HOVER,
    BG_CARD, BG_CARD_HOVER, BG_DARK, BG_HEADER, BG_INPUT,
    BORDER, BORDER_CARD, BORDER_HOVER, CARD_RADIUS, CONTROL_RADIUS,
    ERROR_C, SUCCESS, TEXT_DIM, TEXT_PRI, TEXT_SEC, WARNING, WHITE,
)
from video_identity import video_code
from video_preview import PreviewProxyServer


def _setup_vlc_environment():
    """Ensure VLC DLL paths and environment variables are configured on Windows."""
    if sys.platform == 'win32':
        candidates = [
            os.environ.get('PYTHON_VLC_LIB_PATH', ''),
            os.environ.get('PYTHON_VLC_MODULE_PATH', ''),
            r'C:\Program Files\VideoLAN\VLC',
            r'C:\Program Files (x86)\VideoLAN\VLC',
            os.path.join(os.environ.get('ProgramFiles', 'C:\\Program Files'), 'VideoLAN', 'VLC'),
            os.path.join(os.environ.get('ProgramFiles(x86)', 'C:\\Program Files (x86)'), 'VideoLAN', 'VLC'),
            os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs', 'VideoLAN', 'VLC'),
        ]
        for p in candidates:
            if p and os.path.isdir(p) and os.path.isfile(os.path.join(p, 'libvlc.dll')):
                if hasattr(os, 'add_dll_directory'):
                    try:
                        os.add_dll_directory(p)
                    except Exception:
                        pass
                if not os.environ.get('PYTHON_VLC_LIB_PATH'):
                    os.environ['PYTHON_VLC_LIB_PATH'] = os.path.join(p, 'libvlc.dll')
                if p not in os.environ.get('PATH', ''):
                    os.environ['PATH'] = p + os.pathsep + os.environ.get('PATH', '')
                break


class PlayerMixin:
    def _stop_preview_player(self):
        fs_win = getattr(self, '_fs_win', None)
        if fs_win:
            try:
                fs_win.destroy()
            except Exception:
                pass
            self._fs_win = None
            self._fs_canvas = None
            self._fs_prev_controls = None

        timer = getattr(self, '_player_timer_id', None)
        if timer:
            try:
                self.after_cancel(timer)
            except Exception:
                pass
            self._player_timer_id = None

        player = getattr(self, '_preview_player', None)
        if player:
            try:
                player.stop()
                player.release()
            except Exception:
                pass
            self._preview_player = None

        vlc_inst = getattr(self, '_vlc_instance', None)
        if vlc_inst:
            try:
                vlc_inst.release()
            except Exception:
                pass
            self._vlc_instance = None

        proxy = getattr(self, '_preview_proxy', None)
        if proxy:
            try:
                proxy.stop()
            except Exception:
                pass
            self._preview_proxy = None

        sub_mgr = getattr(self, '_subtitle_mgr', None)
        if sub_mgr:
            try:
                sub_mgr.set_active_track(None, None)
            except Exception:
                pass
            self._subtitle_mgr = None

    @staticmethod
    def _format_duration_ms(ms: int) -> str:
        if not ms or ms < 0:
            return '00:00'
        total_sec = int(ms / 1000)
        h = total_sec // 3600
        m = (total_sec % 3600) // 60
        s = total_sec % 60
        if h > 0:
            return f'{h}:{m:02d}:{s:02d}'
        return f'{m:02d}:{s:02d}'

    def _create_vlc_player_on_canvas(self, canvas, proxied_url: str):
        """Create a fresh VLC player bound to `canvas`. Returns the player or None."""
        try:
            _setup_vlc_environment()
            import vlc
        except Exception:
            return None
        vlc_args = [
            '--quiet',
            '--no-xlib',
            '--avcodec-hw=any',
            '--network-caching=500',
            '--live-caching=500',
            '--file-caching=400',
            '--http-reconnect',
            '--clock-jitter=0',
            '--clock-synchro=0',
            '--avcodec-fast',
            '--avcodec-threads=4',
            '--avcodec-skiploopfilter=1',
            '--drop-late-frames',
            '--skip-frames',
            '--no-video-title-show',
        ]
        instance = vlc.Instance(*vlc_args)
        player = instance.media_player_new()
        media = instance.media_new(proxied_url)
        media.add_option(':http-reconnect=true')
        media.add_option(':network-caching=500')
        media.add_option(':live-caching=500')
        media.add_option(':file-caching=400')
        media.add_option(':clock-jitter=0')
        media.add_option(':clock-synchro=0')
        player.set_media(media)

        canvas.update()
        if sys.platform == 'win32':
            player.set_hwnd(canvas.winfo_id())
        elif sys.platform == 'darwin':
            player.set_nsobject(canvas.winfo_id())
        else:
            player.set_xwindow(canvas.winfo_id())

        self._vlc_instance = instance
        self._preview_player = player
        return player

    def _show_preview_player_fallback(self, canvas, player_container, source):
        """Render a clean fallback card when embedded VLC is unavailable on the system."""
        try:
            for child in canvas.winfo_children():
                child.destroy()
        except Exception:
            pass

        card = ctk.CTkFrame(
            canvas, fg_color=BG_CARD, corner_radius=12,
            border_width=1, border_color=BORDER_CARD, width=440, height=260)
        card.place(relx=0.5, rely=0.5, anchor='center')
        card.pack_propagate(False)

        icon_lbl = ctk.CTkLabel(
            card, text="🎬", font=(ui_font(), 30), text_color=ACCENT)
        icon_lbl.pack(pady=(16, 4))

        title_lbl = ctk.CTkLabel(
            card, text=T('preview_vlc_missing_title'),
            font=(ui_font(), 13, 'bold'), text_color=TEXT_PRI)
        title_lbl.pack(pady=(0, 4))

        desc_lbl = ctk.CTkLabel(
            card,
            text=T('preview_vlc_missing_desc'),
            font=(ui_font(), 10), text_color=TEXT_SEC, justify='center', wraplength=380)
        desc_lbl.pack(pady=(0, 14))

        btn_row = ctk.CTkFrame(card, fg_color='transparent')
        btn_row.pack()

        target_url = getattr(source, 'page_url', '') or getattr(self, '_preview_proxied_url', '') or getattr(source, 'media_url', '')
        if target_url:
            open_btn = ctk.CTkButton(
                btn_row, text=T('preview_open_in_browser'),
                font=(ui_font(), 11, 'bold'), fg_color=ACCENT, hover_color=ACCENT_HOVER,
                text_color=WHITE, corner_radius=6, height=32,
                command=lambda u=target_url: webbrowser.open(u))
            open_btn.pack(side='left', padx=6)

        dl_vlc_btn = ctk.CTkButton(
            btn_row, text=T('preview_download_vlc'),
            font=(ui_font(), 11, 'bold'), fg_color=BG_HEADER, hover_color=BG_CARD_HOVER,
            border_width=1, border_color=BORDER, text_color=TEXT_PRI, corner_radius=6, height=32,
            command=lambda: webbrowser.open('https://www.videolan.org/vlc/download-windows.html'))
        dl_vlc_btn.pack(side='left', padx=6)

    def _init_vlc_player(self, media_url: str, headers: dict, canvas: tk.Canvas):
        try:
            import vlc

            # Stop and release any existing preview player first
            old = getattr(self, '_preview_player', None)
            if old is not None:
                try:
                    old.stop()
                    old.release()
                except Exception:
                    pass
                self._preview_player = None

            if not hasattr(self, '_preview_proxy') or self._preview_proxy is None:
                self._preview_proxy = PreviewProxyServer()
            self._preview_proxy.start()
            token = self._preview_proxy.register(headers)
            proxied = self._preview_proxy.proxied_url(token, media_url)
            self._preview_proxied_url = proxied

            player = self._create_vlc_player_on_canvas(canvas, proxied)
            if player is None:
                return False

            player.play()
            self._start_player_update_loop()
            self._update_cc_button_state()

            # Initialize Subtitle Subsystem asynchronously so it never blocks or delays video startup
            def _init_subtitles_async():
                try:
                    sub_mgr = SubtitleManager()
                    preview_vid = getattr(self, '_preview_video', {}) or {}
                    sub_mgr.load_tracks_for_video(preview_vid, media_path=media_url)
                    self._subtitle_mgr = sub_mgr

                    def _apply_initial_sub():
                        if getattr(self, '_preview_player', None) == player and getattr(self, '_subtitle_mgr', None):
                            if sub_mgr.active_track_id:
                                sub_mgr.set_active_track(sub_mgr.active_track_id, player)
                            self._update_cc_button_state()

                    self.after(0, _apply_initial_sub)
                except Exception:
                    pass

            threading.Thread(target=_init_subtitles_async, daemon=True).start()
            return True
        except Exception as exc:
            return False

    def _rebuild_preview_player(self, canvas, position_ms=None, volume=None, active_track_id=None):
        """Stop the current VLC player and recreate it on `canvas`, restoring playback state."""
        old = getattr(self, '_preview_player', None)
        if old is not None:
            try:
                if position_ms is None:
                    pos = old.get_time()
                    position_ms = pos if pos >= 0 else None
                if volume is None:
                    vol = old.audio_get_volume()
                    volume = vol if vol >= 0 else None
                old.stop()
                old.release()
            except Exception:
                pass
            self._preview_player = None

        proxied = getattr(self, '_preview_proxied_url', None)
        if not proxied:
            return False
        try:
            player = self._create_vlc_player_on_canvas(canvas, proxied)
        except Exception:
            return False
        if player is None:
            return False

        if volume is not None and volume >= 0:
            try:
                player.audio_set_volume(volume)
            except Exception:
                pass

        player.play()
        self._start_player_update_loop()
        self._update_cc_button_state()

        def _after_load():
            if getattr(self, '_preview_player', None) != player:
                return
            try:
                if position_ms and position_ms > 0:
                    length = player.get_length()
                    if length > 0:
                        player.set_time(max(0, min(int(position_ms), length - 1000)))
                    else:
                        self.after(300, _after_load)
                        return
            except Exception:
                pass
            if active_track_id:
                sub_mgr = getattr(self, '_subtitle_mgr', None)
                if sub_mgr:
                    try:
                        sub_mgr.set_active_track(active_track_id, player)
                    except Exception:
                        pass
                self._update_cc_button_state()

        self.after(400, _after_load)
        return True

    def _start_player_update_loop(self):
        if getattr(self, '_player_timer_id', None):
            try:
                self.after_cancel(self._player_timer_id)
            except Exception:
                pass
        self._update_player_ui()

    def _update_player_ui(self):
        player = getattr(self, '_preview_player', None)
        if not player or getattr(self, '_is_closing', False) or getattr(self, '_browse_mode', '') != 'preview':
            return

        try:
            length_ms = player.get_length()
            time_ms = player.get_time()
            is_playing = player.is_playing()

            btn = getattr(self, '_player_play_btn', None)
            if btn:
                btn.configure(text='❚❚' if is_playing else '▶')

            time_lbl = getattr(self, '_player_time_lbl', None)
            if time_lbl:
                t_str = self._format_duration_ms(time_ms)
                d_str = self._format_duration_ms(length_ms) if length_ms > 0 else (self._preview_source.duration if getattr(self, '_preview_source', None) else '00:00')
                time_lbl.configure(text=f'{t_str} / {d_str}')

            slider = getattr(self, '_player_slider', None)
            if slider and length_ms > 0 and not getattr(self, '_is_seeking', False):
                pos = max(0.0, min(1.0, time_ms / length_ms))
                slider.set(pos)
        except Exception:
            pass

        if getattr(self, '_browse_mode', '') == 'preview':
            self._player_timer_id = self.after(500, self._update_player_ui)

    def _toggle_player_play(self):
        player = getattr(self, '_preview_player', None)
        if player:
            if player.is_playing():
                player.pause()
            else:
                player.play()

    def _on_player_slider_press(self, event=None):
        self._is_seeking = True

    def _on_player_slider_drag(self, value):
        self._is_seeking = True
        player = getattr(self, '_preview_player', None)
        if player:
            length_ms = player.get_length()
            if length_ms > 0:
                target_ms = int(float(value) * length_ms)
                time_lbl = getattr(self, '_player_time_lbl', None)
                if time_lbl:
                    t_str = self._format_duration_ms(target_ms)
                    d_str = self._format_duration_ms(length_ms)
                    time_lbl.configure(text=f'{t_str} / {d_str}')

    def _on_player_slider_release(self, event=None):
        slider = getattr(self, '_player_slider', None)
        if slider:
            try:
                self._on_player_seek(slider.get())
            except Exception:
                pass
        self.after(350, lambda: setattr(self, '_is_seeking', False))

    def _on_player_seek(self, value):
        player = getattr(self, '_preview_player', None)
        if player:
            length_ms = player.get_length()
            if length_ms > 0:
                target_ms = int(float(value) * length_ms)
                target_ms = max(0, min(target_ms, max(0, length_ms - 500)))
                player.set_time(target_ms)

    def _on_global_player_key(self, event):
        if getattr(self, '_browse_mode', '') != 'preview':
            return

        # Do not steal key events if focus is inside an entry field or text box
        try:
            focus_w = self.focus_get()
            if focus_w:
                w_type = str(type(focus_w)).lower()
                if 'entry' in w_type or 'text' in w_type or 'spinbox' in w_type:
                    return
        except Exception:
            pass

        keysym = str(getattr(event, 'keysym', '') or '').lower()
        if keysym in ('space', 'k'):
            self._on_player_space()
            return 'break'
        elif keysym in ('right', 'l'):
            self._on_player_right()
            return 'break'
        elif keysym in ('left', 'j'):
            self._on_player_left()
            return 'break'
        elif keysym in ('up', 'volumeup'):
            self._on_player_up()
            return 'break'
        elif keysym in ('down', 'volumedown'):
            self._on_player_down()
            return 'break'
        elif keysym in ('f', 'f11'):
            self._toggle_fullscreen_player()
            return 'break'
        elif keysym == 'escape':
            self._exit_fullscreen_player()
            return 'break'

    def _on_player_space(self, event=None):
        player = getattr(self, '_preview_player', None)
        if player:
            if player.is_playing():
                player.pause()
            else:
                player.play()
            return
        web_frame = getattr(getattr(self, '_player_container_ref', None), '_web_frame', None)
        if web_frame:
            try:
                web_frame.run_js("var v=document.getElementById('player');if(v){v.paused?v.play():v.pause();}")
            except Exception:
                pass

    def _on_player_right(self, event=None):
        player = getattr(self, '_preview_player', None)
        if player:
            length_ms = player.get_length()
            time_ms = player.get_time()
            if time_ms >= 0:
                target_ms = time_ms + 10000
                if length_ms > 0:
                    target_ms = min(target_ms, max(0, length_ms - 500))
                player.set_time(target_ms)
                slider = getattr(self, '_player_slider', None)
                if slider and length_ms > 0:
                    slider.set(max(0.0, min(1.0, target_ms / length_ms)))
            return
        web_frame = getattr(getattr(self, '_player_container_ref', None), '_web_frame', None)
        if web_frame:
            try:
                web_frame.run_js("var v=document.getElementById('player');if(v){v.currentTime+=10;}")
            except Exception:
                pass

    def _on_player_left(self, event=None):
        player = getattr(self, '_preview_player', None)
        if player:
            length_ms = player.get_length()
            time_ms = player.get_time()
            if time_ms >= 0:
                target_ms = max(0, time_ms - 10000)
                player.set_time(target_ms)
                slider = getattr(self, '_player_slider', None)
                if slider and length_ms > 0:
                    slider.set(max(0.0, min(1.0, target_ms / length_ms)))
            return
        web_frame = getattr(getattr(self, '_player_container_ref', None), '_web_frame', None)
        if web_frame:
            try:
                web_frame.run_js("var v=document.getElementById('player');if(v){v.currentTime=Math.max(0,v.currentTime-10);}")
            except Exception:
                pass

    def _on_player_up(self, event=None):
        player = getattr(self, '_preview_player', None)
        if player:
            vol = player.audio_get_volume()
            new_vol = min(100, (vol if vol >= 0 else 50) + 10)
            player.audio_set_volume(new_vol)
            slider = getattr(self, '_player_vol_slider', None)
            if slider:
                slider.set(new_vol / 100.0)
            return
        web_frame = getattr(getattr(self, '_player_container_ref', None), '_web_frame', None)
        if web_frame:
            try:
                web_frame.run_js("var v=document.getElementById('player');if(v){v.volume=Math.min(1.0,v.volume+0.1);}")
            except Exception:
                pass

    def _on_player_down(self, event=None):
        player = getattr(self, '_preview_player', None)
        if player:
            vol = player.audio_get_volume()
            new_vol = max(0, (vol if vol >= 0 else 50) - 10)
            player.audio_set_volume(new_vol)
            slider = getattr(self, '_player_vol_slider', None)
            if slider:
                slider.set(new_vol / 100.0)
            return
        web_frame = getattr(getattr(self, '_player_container_ref', None), '_web_frame', None)
        if web_frame:
            try:
                web_frame.run_js("var v=document.getElementById('player');if(v){v.volume=Math.max(0.0,v.volume-0.1);}")
            except Exception:
                pass

    def _bind_player_keyboard_controls(self, widget):
        def _on_enter(e):
            self._is_mouse_over_player = True

        def _on_leave(e):
            self._is_mouse_over_player = False

        def _on_click(e):
            try:
                widget.focus_set()
            except Exception:
                pass

        try:
            widget.bind('<Enter>', _on_enter, add='+')
            widget.bind('<Leave>', _on_leave, add='+')
            widget.bind('<Button-1>', _on_click, add='+')
            for child in widget.winfo_children():
                try:
                    child.bind('<Enter>', _on_enter, add='+')
                    child.bind('<Leave>', _on_leave, add='+')
                    child.bind('<Button-1>', _on_click, add='+')
                except Exception:
                    pass
        except Exception:
            pass

    def _on_player_volume(self, value):
        player = getattr(self, '_preview_player', None)
        if player:
            vol = int(float(value) * 100)
            player.audio_set_volume(vol)

    # ── FULLSCREEN VIDEO PLAYER ──────────────────────────────────────────────

    def _build_player_controls(self, parent, fullscreen=False):
        controls = ctk.CTkFrame(parent, fg_color='#111115', height=40, corner_radius=0)
        controls.pack(fill='x', side='bottom')

        self._player_play_btn = ctk.CTkButton(
            controls, text='▶', width=36, height=28,
            fg_color='transparent', hover_color=BG_CARD_HOVER,
            text_color=WHITE, font=(ui_font(), 12, 'bold'),
            command=self._toggle_player_play)
        self._player_play_btn.pack(side='left', padx=(6, 2), pady=4)

        self._player_time_lbl = ctk.CTkLabel(
            controls, text='00:00 / 00:00', text_color=TEXT_DIM,
            font=('Consolas', 11))
        self._player_time_lbl.pack(side='left', padx=6)

        self._player_slider = ctk.CTkSlider(
            controls, from_=0.0, to=1.0, height=14,
            button_color=ACCENT, button_hover_color=ACCENT_HOVER,
            progress_color=ACCENT, fg_color=BORDER,
            command=self._on_player_slider_drag)
        self._player_slider.pack(side='left', fill='x', expand=True, padx=8)
        self._player_slider.bind('<Button-1>', self._on_player_slider_press, add='+')
        self._player_slider.bind('<ButtonRelease-1>', self._on_player_slider_release, add='+')

        ctk.CTkLabel(controls, text='🔊', text_color=TEXT_DIM, font=(ui_font(), 11)).pack(side='left', padx=(4, 0))
        self._player_vol_slider = ctk.CTkSlider(
            controls, from_=0.0, to=1.0, width=70, height=12,
            button_color=TEXT_PRI, progress_color=ACCENT, fg_color=BORDER,
            command=self._on_player_volume)
        self._player_vol_slider.set(0.8)
        self._player_vol_slider.pack(side='left', padx=(4, 6))

        # CC / Subtitle button
        self._player_cc_btn = ctk.CTkButton(
            controls, text='CC', width=42, height=26,
            fg_color='transparent', hover_color=BG_CARD_HOVER,
            text_color=TEXT_DIM, border_width=1, border_color=BORDER,
            corner_radius=4, font=(ui_font(), 10, 'bold'),
            command=self._open_subtitle_menu_modal)
        self._player_cc_btn.pack(side='left', padx=(2, 8), pady=4)

        # Fullscreen toggle button
        self._player_fs_btn = ctk.CTkButton(
            controls, text='Exit' if fullscreen else 'Full', width=48, height=26,
            fg_color='transparent', hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI, border_width=1, border_color=BORDER,
            corner_radius=4, font=(ui_font(), 10, 'bold'),
            command=self._toggle_fullscreen_player)
        self._player_fs_btn.pack(side='left', padx=(2, 8), pady=4)

        self._sync_player_volume_slider()

    def _sync_player_volume_slider(self):
        player = getattr(self, '_preview_player', None)
        slider = getattr(self, '_player_vol_slider', None)
        if player and slider:
            try:
                vol = player.audio_get_volume()
                if vol >= 0:
                    slider.set(vol / 100.0)
            except Exception:
                pass

    def _toggle_fullscreen_player(self, event=None):
        win = getattr(self, '_fs_win', None)
        if win is not None:
            try:
                if win.winfo_exists():
                    self._exit_fullscreen_player()
                    return
            except tk.TclError:
                pass
            self._fs_win = None
        self._enter_fullscreen_player()

    def _enter_fullscreen_player(self):
        player = getattr(self, '_preview_player', None)
        orig_canvas = getattr(self, '_preview_canvas', None)
        if player is None or orig_canvas is None:
            return
        try:
            if not orig_canvas.winfo_exists():
                return
        except tk.TclError:
            return

        win = None
        try:
            win = ctk.CTkToplevel(self)
            win.title('')
            win.configure(fg_color='#000000')
            win.attributes('-fullscreen', True)
            if getattr(self, '_ico_path') and os.path.exists(self._ico_path):
                try:
                    win.iconbitmap(self._ico_path)
                except Exception:
                    pass
            win.bind('<Escape>', self._exit_fullscreen_player, add='+')
            win.bind('<Double-Button-1>', self._toggle_fullscreen_player, add='+')
            win.protocol('WM_DELETE_WINDOW', self._exit_fullscreen_player)

            canvas = tk.Canvas(win, bg='#000000', highlightthickness=0)
            canvas.pack(fill='both', expand=True)

            self._fs_win = win
            self._fs_canvas = canvas
            self._fs_prev_controls = {
                'play': getattr(self, '_player_play_btn', None),
                'time': getattr(self, '_player_time_lbl', None),
                'slider': getattr(self, '_player_slider', None),
                'vol': getattr(self, '_player_vol_slider', None),
                'cc': getattr(self, '_player_cc_btn', None),
                'fs': getattr(self, '_player_fs_btn', None),
            }
            self._build_player_controls(win, fullscreen=True)

            # Realize the fullscreen window so canvas.winfo_id() is a valid hwnd
            win.update_idletasks()

            sub_mgr = getattr(self, '_subtitle_mgr', None)
            active_track_id = sub_mgr.active_track_id if sub_mgr else None

            # Recreate the player on the fullscreen canvas. A fresh player bound
            # to the new hwnd reliably moves the video output, unlike set_hwnd
            # on an already-running player.
            ok = self._rebuild_preview_player(canvas, active_track_id=active_track_id)
            if not ok:
                try:
                    win.destroy()
                except Exception:
                    pass
                self._fs_win = None
                self._fs_canvas = None
                self._fs_prev_controls = None
                try:
                    orig_canvas.update()
                    self._rebuild_preview_player(orig_canvas, active_track_id=active_track_id)
                except Exception:
                    pass
                return

            self._bind_player_keyboard_controls(win)
            self._bind_player_keyboard_controls(canvas)
            self._update_cc_button_state()
            try:
                canvas.focus_set()
                win.focus_force()
            except Exception:
                pass
        except Exception:
            try:
                if win is not None:
                    win.destroy()
            except Exception:
                pass
            self._fs_win = None
            self._fs_canvas = None
            self._fs_prev_controls = None

    def _exit_fullscreen_player(self, event=None):
        win = getattr(self, '_fs_win', None)
        if win is None:
            return
        try:
            if win.winfo_exists():
                saved = getattr(self, '_fs_prev_controls', None) or {}
                if saved.get('play'):
                    self._player_play_btn = saved['play']
                if saved.get('time'):
                    self._player_time_lbl = saved['time']
                if saved.get('slider'):
                    self._player_slider = saved['slider']
                if saved.get('vol'):
                    self._player_vol_slider = saved['vol']
                if saved.get('cc'):
                    self._player_cc_btn = saved['cc']
                if saved.get('fs'):
                    self._player_fs_btn = saved['fs']
                win.destroy()
        except tk.TclError:
            pass
        except Exception:
            pass
        self._fs_win = None
        self._fs_canvas = None
        self._fs_prev_controls = None

        # Recreate the player on the original embedded canvas
        orig_canvas = getattr(self, '_preview_canvas', None)
        if orig_canvas is not None:
            try:
                if orig_canvas.winfo_exists():
                    orig_canvas.update()
                    sub_mgr = getattr(self, '_subtitle_mgr', None)
                    active_track_id = sub_mgr.active_track_id if sub_mgr else None
                    self._rebuild_preview_player(orig_canvas, active_track_id=active_track_id)
            except tk.TclError:
                pass
            except Exception:
                pass
        self._update_cc_button_state()
        try:
            self.lift()
            self.focus_force()
        except Exception:
            pass

    # ── SUBTITLE SYSTEM INTEGRATION ──────────────────────────────────────────

    def _update_cc_button_state(self):
        btn = getattr(self, '_player_cc_btn', None)
        if not btn:
            return
        sub_mgr = getattr(self, '_subtitle_mgr', None)
        active_track = sub_mgr.get_active_track() if sub_mgr else None
        if active_track:
            lang_tag = active_track.language_code.upper() if active_track.language_code != 'user' else 'FILE'
            btn.configure(
                text=f"CC ({lang_tag})",
                text_color=ACCENT,
                border_color=ACCENT,
                fg_color=BG_CARD_HOVER
            )
        else:
            btn.configure(
                text="CC",
                text_color=TEXT_DIM,
                border_color=BORDER,
                fg_color='transparent'
            )

    def _open_subtitle_menu_modal(self):
        sub_mgr = getattr(self, '_subtitle_mgr', None)
        if not sub_mgr:
            status_lbl = getattr(self, '_status_lbl', None)
            if status_lbl:
                status_lbl.configure(text=T('subtitle_error_unavailable'))
            return

        overlay = ModalOverlay(self, max_width=580, max_height=660)
        # Clicking the backdrop smoothly closes the modal
        if getattr(overlay, '_backdrop', None):
            overlay._backdrop.bind("<Button-1>", lambda e: overlay.close(), add="+")

        def _close_modal():
            try:
                overlay.close()
            except Exception:
                pass

        container = overlay.modal

        # ── In-Popup Header Bar with Title, CC Badge & Close Button ────────
        header_bar = ctk.CTkFrame(
            container, fg_color=BG_CARD, height=48, corner_radius=0
        )
        header_bar.pack(fill='x')
        header_bar.pack_propagate(False)

        # Close button packed on the right FIRST so it is NEVER pushed off by long titles
        close_btn = ctk.CTkButton(
            header_bar, text='✕', width=32, height=32,
            corner_radius=16, fg_color='transparent',
            hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
            font=(ui_font(), 13, 'bold'),
            command=_close_modal
        )
        close_btn.pack(side='right', padx=10, pady=8)

        header_left = ctk.CTkFrame(header_bar, fg_color='transparent')
        header_left.pack(side='left', fill='both', expand=True, padx=14, pady=8)

        cc_badge = ctk.CTkLabel(
            header_left, text='CC', text_color=WHITE, fg_color=ACCENT,
            corner_radius=4, height=22, width=28,
            font=(ui_font(), 10, 'bold')
        )
        cc_badge.pack(side='left', padx=(0, 8))

        title_lbl = ctk.CTkLabel(
            header_left, text=T('subtitle_title'),
            text_color=TEXT_PRI, font=(ui_font(), 13, 'bold'),
            anchor='w'
        )
        title_lbl.pack(side='left', fill='x', expand=True)

        main_body = ctk.CTkFrame(container, fg_color=BG_DARK, corner_radius=0)
        main_body.pack(fill='both', expand=True, padx=16, pady=(12, 16))

        # ── Inline Tab Bar: Available Subtitles | Search Online | Sync with Audio ──
        tab_bar = ctk.CTkFrame(main_body, fg_color='transparent')
        tab_bar.pack(fill='x', pady=(0, 10))

        tab_btn_row = ctk.CTkFrame(tab_bar, fg_color='transparent')
        tab_btn_row.pack(fill='x')

        active_pane = tk.StringVar(value='tracks')

        def _update_tab_states():
            current = active_pane.get()
            tracks_btn.configure(
                fg_color=BG_CARD_HOVER if current == 'tracks' else 'transparent',
                text_color=TEXT_PRI if current == 'tracks' else TEXT_SEC,
                font=(ui_font(), 11, 'bold' if current == 'tracks' else 'normal')
            )
            search_btn.configure(
                fg_color=BG_CARD_HOVER if current == 'search' else 'transparent',
                text_color=TEXT_PRI if current == 'search' else TEXT_SEC,
                font=(ui_font(), 11, 'bold' if current == 'search' else 'normal')
            )
            sync_btn.configure(
                fg_color=BG_CARD_HOVER if current == 'sync' else 'transparent',
                text_color=TEXT_PRI if current == 'sync' else TEXT_SEC,
                font=(ui_font(), 11, 'bold' if current == 'sync' else 'normal')
            )

        def _show_tracks():
            active_pane.set('tracks')
            _update_tab_states()
            tracks_content.pack(fill='both', expand=True)
            search_content.pack_forget()
            sync_content.pack_forget()

        def _show_search():
            active_pane.set('search')
            _update_tab_states()
            search_content.pack(fill='both', expand=True)
            tracks_content.pack_forget()
            sync_content.pack_forget()

        def _show_sync():
            active_pane.set('sync')
            _update_tab_states()
            try:
                cur_active = sub_mgr.get_active_track()
                if cur_active:
                    sync_track_val_lbl.configure(
                        text=f"✓  {cur_active.name}",
                        text_color=TEXT_PRI
                    )
                else:
                    sync_track_val_lbl.configure(
                        text="⚠  No active track (select one in Available Subtitles)",
                        text_color=WARNING
                    )
                cur_offset = sub_mgr.get_sync_offset_ms()
                offset_var.set(_offset_label_text(cur_offset))
            except Exception:
                pass
            sync_content.pack(fill='both', expand=True)
            tracks_content.pack_forget()
            search_content.pack_forget()

        tracks_btn = ctk.CTkButton(
            tab_btn_row, text='Available Subtitles', height=32,
            corner_radius=CONTROL_RADIUS,
            fg_color=BG_CARD_HOVER, hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI, font=(ui_font(), 11, 'bold'),
            command=_show_tracks)
        tracks_btn.pack(side='left', fill='x', expand=True, padx=(0, 2))

        search_btn = ctk.CTkButton(
            tab_btn_row, text='Search Online', height=32,
            corner_radius=CONTROL_RADIUS,
            fg_color='transparent', hover_color=BG_CARD_HOVER,
            text_color=TEXT_SEC, font=(ui_font(), 11),
            command=_show_search)
        search_btn.pack(side='left', fill='x', expand=True, padx=2)

        sync_btn = ctk.CTkButton(
            tab_btn_row, text='Sync with Audio', height=32,
            corner_radius=CONTROL_RADIUS,
            fg_color='transparent', hover_color=BG_CARD_HOVER,
            text_color=TEXT_SEC, font=(ui_font(), 11),
            command=_show_sync)
        sync_btn.pack(side='left', fill='x', expand=True, padx=(2, 0))

        ctk.CTkFrame(tab_bar, height=1, fg_color=BORDER).pack(fill='x', pady=(10, 0))

        # ── Content Panes ──
        tracks_content = ctk.CTkFrame(main_body, fg_color='transparent')
        search_content = ctk.CTkFrame(main_body, fg_color='transparent')
        sync_content = ctk.CTkFrame(main_body, fg_color='transparent')

        # ── 1. AVAILABLE SUBTITLES PANE ──
        tracks_col = ctk.CTkFrame(
            tracks_content, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
            border_width=1, border_color=BORDER_CARD
        )
        tracks_col.pack(fill='both', expand=True)

        tracks_scroll = ctk.CTkScrollableFrame(
            tracks_col, fg_color='transparent', corner_radius=CARD_RADIUS,
            scrollbar_button_color=BORDER, scrollbar_button_hover_color=BORDER_HOVER
        )
        tracks_scroll.pack(fill='both', expand=True, padx=8, pady=8)

        def _refresh_track_list():
            for child in tracks_scroll.winfo_children():
                child.destroy()

            current_tracks = sub_mgr.get_tracks()
            active_id = sub_mgr.active_track_id

            # Off option
            is_off = (active_id is None)
            off_frame = ctk.CTkFrame(
                tracks_scroll,
                fg_color=BG_CARD_HOVER if is_off else 'transparent',
                border_width=1.5 if is_off else 1,
                border_color=ACCENT if is_off else BORDER,
                corner_radius=6, height=42
            )
            off_frame.pack(fill='x', pady=3, padx=4)
            off_frame.pack_propagate(False)

            def _select_off():
                sub_mgr.set_active_track(None, getattr(self, '_preview_player', None))
                self._update_cc_button_state()
                _refresh_track_list()

            if is_off:
                active_badge = ctk.CTkLabel(
                    off_frame, text="✓ ACTIVE",
                    text_color=WHITE, fg_color=ACCENT,
                    corner_radius=4, height=20, padx=8,
                    font=(ui_font(), 9, 'bold')
                )
                active_badge.pack(side='right', padx=(4, 10), pady=8)

            off_btn = ctk.CTkRadioButton(
                off_frame, text=T('subtitle_off'),
                text_color=WHITE if is_off else TEXT_SEC,
                fg_color=ACCENT, hover_color=ACCENT_HOVER,
                font=(ui_font(), 11, 'bold' if is_off else 'normal'),
                command=_select_off
            )
            if is_off:
                off_btn.select()
            else:
                off_btn.deselect()
            off_btn.pack(side='left', fill='both', expand=True, padx=10, pady=8)
            off_frame.bind('<Button-1>', lambda e: _select_off())

            for track in current_tracks:
                is_active = (track.id == active_id)
                t_frame = ctk.CTkFrame(
                    tracks_scroll,
                    fg_color=BG_CARD_HOVER if is_active else 'transparent',
                    border_width=1.5 if is_active else 1,
                    border_color=ACCENT if is_active else BORDER,
                    corner_radius=6, height=44
                )
                t_frame.pack(fill='x', pady=3, padx=4)
                t_frame.pack_propagate(False)

                def _make_select_cmd(tid=track.id):
                    def _cmd():
                        sub_mgr.set_active_track(tid, getattr(self, '_preview_player', None))
                        self._update_cc_button_state()
                        _refresh_track_list()
                    return _cmd

                sel_cmd = _make_select_cmd()

                # Right badges (packed FIRST so right-side info is always aligned)
                right_badge_box = ctk.CTkFrame(t_frame, fg_color='transparent')
                right_badge_box.pack(side='right', padx=(4, 10), pady=8)

                if is_active:
                    ctk.CTkLabel(
                        right_badge_box, text="✓ ACTIVE",
                        text_color=WHITE, fg_color=ACCENT,
                        corner_radius=4, height=20, padx=8,
                        font=(ui_font(), 9, 'bold')
                    ).pack(side='right', padx=(6, 0))

                badge_text = track.source.value.upper() if hasattr(track.source, 'value') else str(track.source).upper()
                ctk.CTkLabel(
                    right_badge_box, text=badge_text,
                    text_color=ACCENT if is_active else TEXT_DIM,
                    fg_color=BG_DARK, corner_radius=3, height=20, padx=6,
                    font=(ui_font(), 9, 'bold')
                ).pack(side='right')

                # Left side: Radio Button + Track Name with flexible expansion
                r_btn = ctk.CTkRadioButton(
                    t_frame, text=track.name,
                    text_color=WHITE if is_active else TEXT_PRI,
                    fg_color=ACCENT, hover_color=ACCENT_HOVER,
                    font=(ui_font(), 11, 'bold' if is_active else 'normal'),
                    command=sel_cmd
                )
                if is_active:
                    r_btn.select()
                else:
                    r_btn.deselect()
                r_btn.pack(side='left', fill='both', expand=True, padx=(10, 4), pady=8)

                t_frame.bind('<Button-1>', lambda e, c=sel_cmd: c())

        _refresh_track_list()

        def _on_load_local_file():
            file_path = filedialog.askopenfilename(
                parent=self,
                title=T('subtitle_load_file'),
                filetypes=[
                    ("Subtitle Files", "*.srt *.vtt *.ass *.ssa"),
                    ("SubRip (*.srt)", "*.srt"),
                    ("WebVTT (*.vtt)", "*.vtt"),
                    ("Advanced SubStation Alpha (*.ass *.ssa)", "*.ass *.ssa"),
                    ("All Files", "*.*")
                ]
            )
            if file_path:
                try:
                    track = sub_mgr.add_local_track(file_path)
                    sub_mgr.set_active_track(track.id, getattr(self, '_preview_player', None))
                    self._update_cc_button_state()
                    _refresh_track_list()
                    _show_tracks()
                except Exception as exc:
                    messagebox.showerror("Subtitle Error", f"{T('subtitle_error_load')}\n{exc}", parent=self)

        local_icon = getattr(self, '_sub_local_icon', None)
        load_bar = ctk.CTkFrame(tracks_content, fg_color='transparent')
        load_bar.pack(fill='x', pady=(10, 0))
        ctk.CTkButton(
            load_bar, text="  " + T('subtitle_load_file'), height=36,
            image=local_icon, compound='left',
            fg_color='transparent', hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI, border_width=1, border_color=BORDER_HOVER,
            corner_radius=CONTROL_RADIUS, font=(ui_font(), 11, 'bold'),
            command=_on_load_local_file
        ).pack(fill='x')

        # ── 2. SYNC CONTENT (shown when the Sync tab is active) ──
        sync_scroll = ctk.CTkScrollableFrame(
            sync_content, fg_color='transparent', corner_radius=CARD_RADIUS,
            scrollbar_button_color=BORDER, scrollbar_button_hover_color=BORDER_HOVER
        )
        sync_scroll.pack(fill='both', expand=True)

        # ── Target Track Info Card ──
        sync_track_card = ctk.CTkFrame(
            sync_scroll, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
            border_width=1, border_color=BORDER_CARD
        )
        sync_track_card.pack(fill='x', pady=(0, 10))

        sync_track_inner = ctk.CTkFrame(sync_track_card, fg_color='transparent')
        sync_track_inner.pack(fill='x', padx=14, pady=10)

        ctk.CTkLabel(
            sync_track_inner, text='TARGET SUBTITLE TRACK',
            text_color=TEXT_DIM, font=(ui_font(), 9, 'bold'), anchor='w'
        ).pack(fill='x')

        sync_track_val_lbl = ctk.CTkLabel(
            sync_track_inner, text='',
            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'), anchor='w', justify='left'
        )
        sync_track_val_lbl.pack(fill='x', pady=(2, 0))

        # ── Manual Timing Offset Card ──
        manual_card = ctk.CTkFrame(
            sync_scroll, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
            border_width=1, border_color=BORDER_CARD
        )
        manual_card.pack(fill='x', pady=(0, 10))

        manual_inner = ctk.CTkFrame(manual_card, fg_color='transparent')
        manual_inner.pack(fill='both', expand=True, padx=14, pady=12)

        ctk.CTkLabel(
            manual_inner, text='Manual Timing Adjustment',
            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'), anchor='w'
        ).pack(fill='x')

        ctk.CTkLabel(
            manual_inner,
            text='Nudge subtitles earlier or later to match speech timing exactly.',
            text_color=TEXT_SEC, font=(ui_font(), 10), anchor='w'
        ).pack(fill='x', pady=(2, 8))

        def _offset_label_text(ms):
            if ms == 0:
                return '0.0s (In Sync)'
            sign = '+' if ms > 0 else '-'
            return f"{sign}{abs(ms)/1000.0:.2f}s"

        offset_var = tk.StringVar(value=_offset_label_text(sub_mgr.get_sync_offset_ms()))
        offset_display = ctk.CTkLabel(
            manual_inner, textvariable=offset_var,
            font=('Consolas', 18, 'bold'), text_color=ACCENT
        )
        offset_display.pack(pady=(4, 10))

        def _apply_sync(delta_ms):
            active = sub_mgr.get_active_track()
            if not active:
                return
            applied = sub_mgr.adjust_sync_offset_ms(
                delta_ms, getattr(self, '_preview_player', None))
            offset_var.set(_offset_label_text(applied))

        def _apply_reset():
            applied = sub_mgr.set_sync_offset_ms(
                0, getattr(self, '_preview_player', None))
            offset_var.set(_offset_label_text(applied))

        # Quick step buttons in a responsive grid
        step_btn_row = ctk.CTkFrame(manual_inner, fg_color='transparent')
        step_btn_row.pack(fill='x', pady=(0, 8))
        for col_idx in range(4):
            step_btn_row.grid_columnconfigure(col_idx, weight=1)

        def _make_regular_step_btn(parent, text, step_ms, col):
            btn = ctk.CTkButton(
                parent, text=text, height=34,
                fg_color='transparent', hover_color=BG_CARD_HOVER,
                text_color=TEXT_PRI, border_width=1, border_color=BORDER_HOVER,
                corner_radius=CONTROL_RADIUS, font=(ui_font(), 11, 'bold'),
                command=lambda s=step_ms: _apply_sync(s)
            )
            btn.grid(row=0, column=col, sticky='ew', padx=2)
            return btn

        for idx, (text, step) in enumerate((('-1s', -1000), ('-0.5s', -500), ('+0.5s', 500), ('+1s', 1000))):
            _make_regular_step_btn(step_btn_row, text, step, idx)

        # Reset button (Regular outline)
        reset_btn = ctk.CTkButton(
            manual_inner, text='Reset Offset (0.0s)', height=32,
            fg_color='transparent', hover_color=BG_CARD_HOVER,
            text_color=TEXT_SEC, border_width=1, border_color=BORDER_HOVER,
            corner_radius=CONTROL_RADIUS, font=(ui_font(), 10, 'bold'),
            command=_apply_reset
        )
        reset_btn.pack(fill='x', pady=(2, 0))

        # ── AI Speech Alignment Card ──
        auto_card = ctk.CTkFrame(
            sync_scroll, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
            border_width=1, border_color=BORDER_CARD
        )
        auto_card.pack(fill='x', pady=(0, 10))

        auto_inner = ctk.CTkFrame(auto_card, fg_color='transparent')
        auto_inner.pack(fill='both', expand=True, padx=14, pady=12)

        ctk.CTkLabel(
            auto_inner, text='AI Speech Alignment',
            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'), anchor='w'
        ).pack(fill='x')

        ctk.CTkLabel(
            auto_inner,
            text='Detects voice patterns in audio stream and automatically aligns subtitle timestamps.',
            text_color=TEXT_SEC, font=(ui_font(), 10), wraplength=440, justify='left', anchor='w'
        ).pack(fill='x', pady=(2, 10))

        auto_btn = ctk.CTkButton(
            auto_inner, text='⚡ Auto Sync with Audio', height=38,
            fg_color='transparent', hover_color=ACCENT_DIM,
            text_color=ACCENT, border_width=1, border_color=ACCENT,
            corner_radius=CONTROL_RADIUS, font=(ui_font(), 12, 'bold'),
            command=lambda: _do_auto_sync()
        )
        auto_btn.pack(fill='x', pady=(0, 6))

        sync_status_lbl = ctk.CTkLabel(
            auto_inner, text="", text_color=TEXT_DIM,
            font=(ui_font(), 10), wraplength=440, justify='center'
        )
        sync_status_lbl.pack(fill='x', pady=(2, 0))

        def _do_auto_sync():
            active = sub_mgr.get_active_track()
            if active is None:
                sync_status_lbl.configure(
                    text='Please select a subtitle track in Available Subtitles first',
                    text_color=ERROR_C)
                return
            source = getattr(self, '_preview_source', None)
            media_url = getattr(source, 'media_url', '') or ''
            headers = dict(getattr(source, 'headers', {}) or {})
            auto_btn.configure(
                state='disabled', text='Analyzing audio…',
                border_color=BORDER_HOVER, text_color=TEXT_DIM)
            sync_status_lbl.configure(text='Detecting speech timestamps…', text_color=ACCENT)

            def _on_auto_done(offset_ms, err):
                def _ui():
                    try:
                        auto_btn.configure(
                            state='normal', text='⚡ Auto Sync with Audio',
                            border_color=ACCENT, text_color=ACCENT)
                        if err:
                            sync_status_lbl.configure(
                                text=f'Auto sync failed: {err}', text_color=ERROR_C)
                            return
                        applied = sub_mgr.set_sync_offset_ms(
                            offset_ms, getattr(self, '_preview_player', None))
                        offset_var.set(_offset_label_text(applied))
                        if applied:
                            sync_status_lbl.configure(
                                text=f'Auto sync applied: {_offset_label_text(applied)}',
                                text_color=SUCCESS)
                        else:
                            sync_status_lbl.configure(
                                text='Subtitles are already in sync', text_color=SUCCESS)
                    except Exception:
                        pass
                try:
                    self.after(0, _ui)
                except Exception:
                    pass

            sub_mgr.auto_sync_track(active, media_url, headers, on_done=_on_auto_done)

        # ── 3. SEARCH CONTENT (shown when the Search tab is active) ──
        search_col = ctk.CTkFrame(
            search_content, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
            border_width=1, border_color=BORDER_CARD
        )
        search_col.pack(fill='both', expand=True)

        search_inner = ctk.CTkFrame(search_col, fg_color='transparent')
        search_inner.pack(fill='both', expand=True, padx=12, pady=12)

        default_query = video_code(self._preview_video) if getattr(self, '_preview_video', None) else ""
        if not default_query and getattr(self, '_preview_video', None):
            default_query = str(self._preview_video.get('title') or '')[:30]

        query_entry = ctk.CTkEntry(
            search_inner, placeholder_text=T('subtitle_search_placeholder'),
            placeholder_text_color=('#B0AAA5', '#585350'),
            fg_color=BG_INPUT, text_color=TEXT_PRI, border_color=BORDER,
            border_width=1, corner_radius=CONTROL_RADIUS, height=34,
            font=(ui_font(), 11)
        )
        query_entry.pack(fill='x', pady=(0, 8))
        if default_query:
            query_entry.insert(0, default_query)

        filter_row = ctk.CTkFrame(search_inner, fg_color='transparent')
        filter_row.pack(fill='x', pady=(0, 8))
        filter_row.grid_columnconfigure(0, weight=4)
        filter_row.grid_columnconfigure(1, weight=4)
        filter_row.grid_columnconfigure(2, weight=3)

        lang_options = [
            T('subtitle_all_langs'), 'English', 'Japanese', 'Traditional Chinese', 'Simplified Chinese',
            'Korean', 'Spanish', 'French', 'German', 'Vietnamese', 'Thai', 'Indonesian'
        ]
        lang_var = ctk.StringVar(value=T('subtitle_all_langs'))

        lang_menu = ctk.CTkOptionMenu(
            filter_row, variable=lang_var, values=lang_options,
            height=34,
            fg_color=BG_CARD, button_color=BG_CARD,
            button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
            dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
            dropdown_text_color=WHITE, dynamic_resizing=False,
            corner_radius=CONTROL_RADIUS,
            font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11)
        )
        lang_menu.grid(row=0, column=0, sticky='ew', padx=(0, 4))

        prov_options = [T('subtitle_all_providers'), 'SubtitleCat', 'YTS Subtitles', 'OpenSubtitles', 'SubDL', 'Podnapisi']
        prov_var = ctk.StringVar(value=T('subtitle_all_providers'))

        prov_menu = ctk.CTkOptionMenu(
            filter_row, variable=prov_var, values=prov_options,
            height=34,
            fg_color=BG_CARD, button_color=BG_CARD,
            button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
            dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
            dropdown_text_color=WHITE, dynamic_resizing=False,
            corner_radius=CONTROL_RADIUS,
            font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11)
        )
        prov_menu.grid(row=0, column=1, sticky='ew', padx=(0, 4))

        search_icon = getattr(self, '_sub_search_icon', None)
        search_btn = ctk.CTkButton(
            filter_row, text="  " + T('subtitle_search_btn'), height=34,
            image=search_icon, compound='left',
            fg_color='transparent', hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI, border_width=1, border_color=BORDER_HOVER,
            corner_radius=CONTROL_RADIUS, font=(ui_font(), 11, 'bold'),
            command=lambda: _do_search()
        )
        search_btn.grid(row=0, column=2, sticky='ew')

        status_lbl = ctk.CTkLabel(
            search_inner, text="", text_color=TEXT_DIM,
            font=(ui_font(), 10)
        )
        status_lbl.pack(anchor='w', pady=(0, 6))

        results_scroll = ctk.CTkScrollableFrame(
            search_inner, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
            border_width=1, border_color=BORDER_CARD,
            scrollbar_button_color=BORDER, scrollbar_button_hover_color=BORDER_HOVER
        )
        results_scroll.pack(fill='both', expand=True)

        _result_seen: set = set()

        def _append_result_card(res):
            card = ctk.CTkFrame(
                results_scroll, fg_color=BG_DARK,
                corner_radius=6, border_width=1, border_color=BORDER
            )
            card.pack(fill='x', pady=4, padx=4)

            # Pack button on the right FIRST so it is NEVER pushed off or hidden by long titles
            dl_btn = ctk.CTkButton(
                card, text='Download & Use', width=120, height=32,
                fg_color='transparent', hover_color=BG_CARD_HOVER,
                text_color=TEXT_PRI, border_width=1, border_color=BORDER_HOVER,
                corner_radius=CONTROL_RADIUS,
                font=(ui_font(), 10, 'bold'),
                command=lambda: _dl_action(res, dl_btn)
            )
            dl_btn.pack(side='right', padx=(6, 10), pady=8)

            # Then pack info box on the left with wrapping support
            info_box = ctk.CTkFrame(card, fg_color='transparent')
            info_box.pack(side='left', fill='both', expand=True, padx=(10, 6), pady=8)

            ctk.CTkLabel(
                info_box, text=res.title, text_color=TEXT_PRI,
                font=(ui_font(), 11, 'bold'), anchor='w', justify='left',
                wraplength=340
            ).pack(fill='x', anchor='w')

            meta_sub = ctk.CTkLabel(
                info_box, text=f"Language: {res.language} • Provider: {res.provider}",
                text_color=TEXT_DIM, font=(ui_font(), 9), anchor='w'
            )
            meta_sub.pack(fill='x', anchor='w', pady=(2, 0))

        def _dl_action(res, btn_widget):
            status_lbl.configure(text=T('subtitle_downloading'), text_color=ACCENT)
            try:
                btn_widget.configure(state='disabled', text='Downloading…')
            except Exception:
                pass

            def _on_dl_done(track, dl_err):
                def _dl_ui():
                    try:
                        btn_widget.configure(state='normal', text='Download & Use')
                    except Exception:
                        pass
                    if dl_err or not track:
                        status_lbl.configure(
                            text=str(dl_err or T('subtitle_error_load')), text_color=ERROR_C)
                    else:
                        status_lbl.configure(
                            text=f"✓ Downloaded & Activated: {track.name}", text_color=SUCCESS)
                        self._update_cc_button_state()
                        _refresh_track_list()
                        _show_tracks()
                try:
                    self.after(0, _dl_ui)
                except Exception:
                    pass

            sub_mgr.download_online_track_async(res, on_complete=_on_dl_done)

        def _do_search():
            q = query_entry.get().strip()
            if not q:
                return

            status_lbl.configure(text=T('subtitle_searching'), text_color=ACCENT)
            for child in results_scroll.winfo_children():
                child.destroy()
            _result_seen.clear()

            selected_lang = lang_var.get()
            lang_filter = None if selected_lang == T('subtitle_all_langs') else selected_lang

            selected_prov = prov_var.get()
            prov_filter = None if selected_prov in (T('subtitle_all_providers'), 'All Providers') else selected_prov

            def _on_search_progress(partial):
                def _ui():
                    if getattr(self, '_is_closing', False):
                        return
                    added = 0
                    for res in partial:
                        key = (res.provider, res.download_url, res.title)
                        if key in _result_seen:
                            continue
                        _result_seen.add(key)
                        _append_result_card(res)
                        added += 1
                    if added:
                        status_lbl.configure(
                            text=f"Found {len(_result_seen)} subtitle(s)...",
                            text_color=TEXT_DIM)
                try:
                    self.after(0, _ui)
                except Exception:
                    pass

            def _on_search_done(results, error_msg):
                def _ui_update():
                    if getattr(self, '_is_closing', False):
                        return
                    if error_msg:
                        status_lbl.configure(text=error_msg, text_color=ERROR_C)
                        return
                    for res in results:
                        key = (res.provider, res.download_url, res.title)
                        if key in _result_seen:
                            continue
                        _result_seen.add(key)
                        _append_result_card(res)

                    if not _result_seen:
                        for child in results_scroll.winfo_children():
                            child.destroy()

                        empty_box = ctk.CTkFrame(
                            results_scroll, fg_color=BG_DARK, corner_radius=CARD_RADIUS,
                            border_width=1, border_color=BORDER_CARD
                        )
                        empty_box.pack(fill='both', expand=True, padx=8, pady=24)

                        ctk.CTkLabel(
                            empty_box, text="🔍", font=(ui_font(), 32), text_color=TEXT_DIM
                        ).pack(pady=(20, 6))

                        ctk.CTkLabel(
                            empty_box, text=T('subtitle_no_results'),
                            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold')
                        ).pack(pady=(0, 6))

                        ctk.CTkLabel(
                            empty_box,
                            text=T('subtitle_no_results_desc', query=q),
                            text_color=TEXT_SEC, font=(ui_font(), 10),
                            wraplength=380, justify='center'
                        ).pack(padx=20, pady=(0, 16))

                        # Quick action buttons inside empty state
                        empty_btns = ctk.CTkFrame(empty_box, fg_color='transparent')
                        empty_btns.pack(pady=(0, 20))

                        ctk.CTkButton(
                            empty_btns, text="📁 " + T('subtitle_load_file'), height=32,
                            fg_color=BG_CARD_HOVER, hover_color=BG_CARD,
                            text_color=TEXT_PRI, border_width=1, border_color=BORDER_HOVER,
                            corner_radius=CONTROL_RADIUS, font=(ui_font(), 10, 'bold'),
                            command=_on_load_local_file
                        ).pack(side='left', padx=6)

                        v_code = video_code(self._preview_video) if getattr(self, '_preview_video', None) else ""
                        if v_code and v_code.lower() != q.lower():
                            def _search_code_only():
                                query_entry.delete(0, 'end')
                                query_entry.insert(0, v_code)
                                _do_search()

                            ctk.CTkButton(
                                empty_btns, text=f"🔍 Search '{v_code}'", height=32,
                                fg_color=ACCENT, hover_color=ACCENT_HOVER,
                                text_color=WHITE, corner_radius=CONTROL_RADIUS,
                                font=(ui_font(), 10, 'bold'),
                                command=_search_code_only
                            ).pack(side='left', padx=6)

                        status_lbl.configure(
                            text=f"No subtitles found for '{q}'",
                            text_color=TEXT_DIM)
                    else:
                        status_lbl.configure(
                            text=f"Found {len(_result_seen)} subtitle(s)",
                            text_color=TEXT_DIM)
                try:
                    self.after(0, _ui_update)
                except Exception:
                    pass

            sub_mgr.search_online_async(
                q, language=lang_filter, provider_name=prov_filter,
                on_progress=_on_search_progress, on_complete=_on_search_done)

        query_entry.bind('<Return>', lambda e: _do_search())

        # Show the Available Subtitles tab by default
        _show_tracks()
