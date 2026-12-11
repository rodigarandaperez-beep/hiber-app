import os
import json
import shutil
import struct
import threading
import zstandard as zstd
from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.uix.scrollview import ScrollView
from kivy.uix.gridlayout import GridLayout
from kivy.uix.popup import Popup
from kivy.uix.filechooser import FileChooserIconView
from kivy.uix.progressbar import ProgressBar
from kivy.clock import Clock
from kivy.utils import platform

CONFIG_FILE = "hiber_config.json"

class HiberApp(App):
    def build(self):
        self.title = "HIBER"
        self.folders = self.load_config()
        self.filter_mode = "ALL"
        self.search_query = ""
        self.wake_lock = None
        self.root_layout = BoxLayout(orientation='vertical', padding=12, spacing=10)
        self.check_environment()
        return self.root_layout

    def load_config(self):
        path = os.path.join(self.user_data_dir, CONFIG_FILE)
        if os.path.exists(path):
            with open(path, "r") as f:
                return json.load(f)
        return {}

    def save_config(self):
        path = os.path.join(self.user_data_dir, CONFIG_FILE)
        with open(path, "w") as f:
            json.dump(self.folders, f)

    def has_storage_permission(self):
        if platform == 'android':
            from jnius import autoclass
            Environment = autoclass('android.os.Environment')
            Build = autoclass('android.os.Build')
            if Build.VERSION.SDK_INT >= 30:
                return Environment.isExternalStorageManager()
            from android.permissions import check_permission, Permission
            return check_permission(Permission.WRITE_EXTERNAL_STORAGE)
        return True

    def request_storage_permission(self, instance):
        if platform == 'android':
            from jnius import autoclass
            Build = autoclass('android.os.Build')
            if Build.VERSION.SDK_INT >= 30:
                Intent = autoclass('android.content.Intent')
                Settings = autoclass('android.provider.Settings')
                Uri = autoclass('android.net.Uri')
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                intent = Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION)
                uri = Uri.fromParts("package", PythonActivity.mActivity.getPackageName(), None)
                intent.setData(uri)
                PythonActivity.mActivity.startActivity(intent)
            else:
                from android.permissions import request_permissions, Permission
                request_permissions([Permission.READ_EXTERNAL_STORAGE, Permission.WRITE_EXTERNAL_STORAGE])
        Clock.schedule_once(lambda dt: self.check_environment(), 3)

    def check_environment(self):
        self.root_layout.clear_widgets()

        if not self.has_storage_permission():
            top_bar = Label(text="[b]HIBER[/b]", markup=True, size_hint_y=0.15, font_size='24sp')
            msg = Label(text="Concede acceso a todos los archivos para detectar\ntus carpetas de PS1, PS2 y PSP.", halign="center")
            btn_perm = Button(text="CONCEDER ACCESO A ARCHIVOS", size_hint_y=0.15, background_color=(0.1, 0.55, 0.95, 1))
            btn_perm.bind(on_press=self.request_storage_permission)
            btn_retry = Button(text="Ya di el permiso (Actualizar)", size_hint_y=0.12, background_color=(0.2, 0.6, 0.3, 1))
            btn_retry.bind(on_press=lambda x: self.check_environment())
            self.root_layout.add_widget(top_bar)
            self.root_layout.add_widget(msg)
            self.root_layout.add_widget(btn_perm)
            self.root_layout.add_widget(btn_retry)
            return

        top_bar = BoxLayout(orientation='horizontal', size_hint_y=0.1, spacing=8)
        btn_search = Button(text="Buscar", size_hint_x=0.28, background_color=(0.22, 0.22, 0.28, 1))
        btn_search.bind(on_press=self.open_search_popup)

        lbl_title = Label(text="[b]HIBER[/b]", markup=True, size_hint_x=0.44, font_size='20sp')

        vault_text = "Boveda [✓]" if self.filter_mode == "ALL" else "Ver Todos"
        btn_vault = Button(text=vault_text, size_hint_x=0.28, background_color=(0.1, 0.45, 0.78, 1))
        btn_vault.bind(on_press=self.toggle_hiber_vault)

        top_bar.add_widget(btn_search)
        top_bar.add_widget(lbl_title)
        top_bar.add_widget(btn_vault)
        self.root_layout.add_widget(top_bar)

        btn_add = Button(text="+ AGREGAR CARPETA (PS1 / PS2 / PSP)", size_hint_y=0.09, background_color=(0.15, 0.65, 0.3, 1))
        btn_add.bind(on_press=self.open_folder_selector)
        self.root_layout.add_widget(btn_add)

        scroll = ScrollView()
        self.games_list = GridLayout(cols=1, spacing=8, size_hint_y=None)
        self.games_list.bind(minimum_height=self.games_list.setter('height'))
        scroll.add_widget(self.games_list)
        self.root_layout.add_widget(scroll)

        self.refresh_games()

    def toggle_hiber_vault(self, instance):
        self.filter_mode = "HIBER_ONLY" if self.filter_mode == "ALL" else "ALL"
        self.search_query = ""
        self.check_environment()

    def open_search_popup(self, instance):
        content = BoxLayout(orientation='vertical', padding=10, spacing=10)
        txt_input = TextInput(hint_text="Escribe el nombre del juego...", multiline=False, size_hint_y=0.35)
        btn_go = Button(text="Buscar", size_hint_y=0.35, background_color=(0.1, 0.6, 0.9, 1))
        btn_clear = Button(text="Mostrar todos", size_hint_y=0.3)

        popup = Popup(title="Buscar en tus carpetas", content=content, size_hint=(0.85, 0.42))

        def do_search(inst):
            self.search_query = txt_input.text.strip().lower()
            self.filter_mode = "ALL"
            popup.dismiss()
            self.refresh_games()

        def clear_search(inst):
            self.search_query = ""
            popup.dismiss()
            self.refresh_games()

        btn_go.bind(on_press=do_search)
        btn_clear.bind(on_press=clear_search)
        content.add_widget(txt_input)
        content.add_widget(btn_go)
        content.add_widget(btn_clear)
        popup.open()

    def open_folder_selector(self, instance):
        content = BoxLayout(orientation='vertical', spacing=10)
        filechooser = FileChooserIconView(path="/storage/emulated/0", dirselect=True)

        btn_box = BoxLayout(size_hint_y=0.15, spacing=8)
        btn_ps1 = Button(text="PS1")
        btn_ps2 = Button(text="PS2")
        btn_psp = Button(text="PSP")

        popup = Popup(title="Selecciona la carpeta de juegos", content=content, size_hint=(0.95, 0.9))

        def save_dir(console):
            target = filechooser.selection[0] if filechooser.selection else filechooser.path
            self.folders[console] = target
            self.save_config()
            popup.dismiss()
            self.refresh_games()

        btn_ps1.bind(on_press=lambda x: save_dir("PS1"))
        btn_ps2.bind(on_press=lambda x: save_dir("PS2"))
        btn_psp.bind(on_press=lambda x: save_dir("PSP"))

        btn_box.add_widget(btn_ps1)
        btn_box.add_widget(btn_ps2)
        btn_box.add_widget(btn_psp)
        content.add_widget(filechooser)
        content.add_widget(btn_box)
        popup.open()

    def get_size_gb(self, bytes_val):
        return round(bytes_val / (1024 ** 3), 2)

    def refresh_games(self):
        self.games_list.clear_widgets()
        if not self.folders:
            self.games_list.add_widget(Label(text="Toca '+ AGREGAR CARPETA' para elegir\ndonde guardas tus juegos.", size_hint_y=None, height=100))
            return

        found_any = False
        for console in ["PS1", "PS2", "PSP"]:
            folder_path = self.folders.get(console)
            if not folder_path or not os.path.exists(folder_path):
                continue

            console_games = []
            for fname in sorted(os.listdir(folder_path)):
                ext = os.path.splitext(fname)[1].lower()
                if ext not in ['.iso', '.chd', '.hiber']:
                    continue
                if self.filter_mode == "HIBER_ONLY" and ext != '.hiber':
                    continue
                if self.search_query and self.search_query not in fname.lower():
                    continue
                console_games.append((fname, ext, os.path.join(folder_path, fname)))

            if console_games:
                found_any = True
                header_txt = f"=== {console} ({len(console_games)}) ==="
                self.games_list.add_widget(Label(text=header_txt, bold=True, size_hint_y=None, height=38))

                for fname, ext, full_path in console_games:
                    size_gb = self.get_size_gb(os.path.getsize(full_path))
                    is_hiber = (ext == '.hiber')
                    label_txt = f"[✓] {fname} ({size_gb} GB)" if is_hiber else f"{fname} ({size_gb} GB)"
                    bg_color = (0.12, 0.48, 0.78, 1) if is_hiber else (0.22, 0.22, 0.24, 1)

                    btn = Button(text=label_txt, size_hint_y=None, height=68, background_color=bg_color)
                    btn.bind(on_press=lambda inst, p=full_path: self.show_game_details(p))
                    self.games_list.add_widget(btn)

        if not found_any:
            self.games_list.add_widget(Label(text="No se encontraron juegos en esta vista.", size_hint_y=None, height=80))

    def show_game_details(self, file_path):
        fname = os.path.basename(file_path)
        ext = os.path.splitext(fname)[1].lower()
        is_hiber = (ext == '.hiber')

        file_size = os.path.getsize(file_path)
        free_space = shutil.disk_usage(os.path.dirname(file_path)).free
        needed_space = int(file_size * 0.85) if not is_hiber else int(file_size * 1.75)
        can_proceed = free_space > needed_space

        info_text = (
