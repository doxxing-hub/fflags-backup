import sys
import os
import json
import threading
import time
import requests
import re
import ctypes
from ctypes import sizeof, byref, c_void_p, c_size_t
import pymem
from pathlib import Path
from PyQt6 import QtWidgets, QtGui, QtCore
import urllib.request

WHITELIST_URL = "https://raw.githubusercontent.com/doxxing-hub/whitelist/refs/heads/main/whitelist_for_fflags_external.txt"
BLACKLIST_URL = "https://raw.githubusercontent.com/doxxing-hub/test67/refs/heads/main/blacklist.txt"
USED_IPS_URL = "https://raw.githubusercontent.com/doxxing-hub/used-ips/refs/heads/main/used_ips.txt"
WEBHOOK_URL = "https://discord.com/api/webhooks/1439340174340390913/ma4jamCgF3dVLl8RG5pQjvN1DB7Ns45bfPk87-MEJwHwoRnmToA46trbe9ep-yCWBE-m"

APP_DIR = Path(os.path.expanduser("~")) / ".FFlagManager"
APP_DIR.mkdir(parents=True, exist_ok=True)

def get_public_ip():
    try:
        return urllib.request.urlopen("https://api.ipify.org").read().decode('utf-8')
    except:
        return None

def show_unauthorized(msg):
    app = QtWidgets.QApplication(sys.argv)
    QtWidgets.QMessageBox.critical(None, "Access Denied", msg)
    sys.exit(0)

def send_ip_once(user_ip):
    """Send the IP to webhook only if it hasn't been sent (i.e., not in used_ips)."""
    try:
        used_ips_raw = urllib.request.urlopen(USED_IPS_URL).read().decode('utf-8').strip()
        used_ips = [ip.strip() for ip in used_ips_raw.splitlines() if ip.strip()]

        if user_ip in used_ips:
            return False

        try:
            requests.post(WEBHOOK_URL, json={"content": f"New IP detected: `{user_ip}`"}, timeout=10)
        except Exception as e:
            return False

        return True
    except Exception as e:
        return False

def check_ip_access():
    """Check whitelist, blacklist, and used IPs before allowing program access."""
    try:
        whitelist = [ip.strip() for ip in urllib.request.urlopen(WHITELIST_URL).read().decode('utf-8').splitlines() if ip.strip()]
        blacklist = [ip.strip() for ip in urllib.request.urlopen(BLACKLIST_URL).read().decode('utf-8').splitlines() if ip.strip()]
        used_ips = [ip.strip() for ip in urllib.request.urlopen(USED_IPS_URL).read().decode('utf-8').splitlines() if ip.strip()]

        user_ip = get_public_ip()
        if user_ip is None:
            show_unauthorized("Could not authorise user.")

        if user_ip in blacklist:
            show_unauthorized("You are blacklisted from using this External.")

        if user_ip not in whitelist:
            show_unauthorized("You are NOT authorized.")

        if user_ip in used_ips:
            print("User is already authorised for this External.")
        else:
            send_ip_once(user_ip)

        print("User Authorised Successfully.")
        return True

    except Exception as e:
        show_unauthorized("Unauthorised User.")
        return False

USER_FLAGS_FILE = APP_DIR / "user_flags.json"
DEFAULT_FLAGS = []

if not USER_FLAGS_FILE.exists():
    USER_FLAGS_FILE.write_text(json.dumps(DEFAULT_FLAGS, indent=4))

user_flags = []
all_preset_flags = []
selected_preset_flag = None
selected_modified_flag = None
roblox_status = "not_running"
pm = None
base_address = None
all_offsets = {}
alrprinted = False

def find_roblox_process():
    global alrprinted
    try:
        for p in pymem.process.list_processes():
            if p.th32ProcessID and "RobloxPlayerBeta.exe" in p.szExeFile.decode('utf-8', 'ignore'):
                if not alrprinted:
                    print("[+] Roblox located")
                    alrprinted = True
                return p.th32ProcessID
        if alrprinted:
            print("[-] Roblox not detected")
            alrprinted = False
    except Exception:
        pass
    return None

def get_module_base(pid):
    kernel32 = ctypes.windll.kernel32
    psapi = ctypes.windll.psapi
    hProcess = kernel32.OpenProcess(0x0410, False, pid)
    if not hProcess:
        return None
    try:
        hModules = (c_void_p * 1)()
        cbNeeded = c_size_t()
        if psapi.EnumProcessModules(hProcess, byref(hModules), sizeof(hModules), byref(cbNeeded)):
            return int(hModules[0])
    finally:
        kernel32.CloseHandle(hProcess)
    return None

def fetch_fflag_offsets():
    url = "https://raw.githubusercontent.com/doxxing-hub/fastflags/refs/heads/main/FFlags.hpp"
    try:
        text = requests.get(url, timeout=20).text
        namespace = re.search(r'namespace FFlags\s*\{([^}]+)\}', text, re.DOTALL)
        if not namespace:
            raise ValueError("FFlags namespace not found")
        matches = re.findall(r'uintptr_t\s+(\w+)\s*=\s*(0x[0-9A-Fa-f]+);', namespace.group(1))
        return {name: int(offset, 16) for name, offset in matches}
    except Exception as e:
        print(f"Failed to fetch FFlags: {e}")
        return None

def load_user_flags():
    try:
        with open(USER_FLAGS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return DEFAULT_FLAGS

def save_user_flags():
    try:
        with open(USER_FLAGS_FILE, 'w', encoding='utf-8') as f:
            json.dump(user_flags, f, indent=4)
        print(f"[+] Saved {len(user_flags)} modified flags")
    except Exception as e:
        print(f"[-] Save failed: {str(e)}")

def infer_type(value):
    lower_value = str(value).lower().strip()
    if lower_value in ['true', 'false']:
        return 'bool'
    try:
        if '.' in lower_value:
            float(lower_value)
            return 'float'
        int(lower_value)
        return 'int'
    except:
        return 'string'

def apply_flags_to_roblox():
    global pm, base_address, all_offsets
    if not pm or not base_address:
        print("[-] Roblox not attached")
        return
    if not all_offsets:
        print("[-] Offsets not loaded")
        return
    success = fail = 0
    for flag in user_flags:
        flag_name = flag['name']
        value = str(flag['value']).strip()
        flag_type = flag.get('type', 'string').lower()
        if flag_name not in all_offsets:
            fail += 1
            continue
        addr = base_address + all_offsets[flag_name]
        try:
            if flag_type == "bool":
                pm.write_bool(addr, value.lower() == "true")
            elif flag_type == "int":
                pm.write_int(addr, int(value))
            elif flag_type == "float":
                pm.write_double(addr, float(value))
            else:
                pm.write_string(addr, value)
            success += 1
        except:
            fail += 1
    print(f"[+] Applied {success} flags, {fail} failed")

def apply_single_flag(flag_name, value):
    global pm, base_address, all_offsets
    if not pm or not base_address: return False
    if not all_offsets: return False
    if flag_name not in all_offsets: return False
    addr = base_address + all_offsets[flag_name]
    flag_type = infer_type(value)
    value = str(value).strip()
    try:
        if flag_type == "bool":
            pm.write_bool(addr, value.lower() == "true")
        elif flag_type == "int":
            pm.write_int(addr, int(value))
        elif flag_type == "float":
            pm.write_double(addr, float(value))
        else:
            pm.write_string(addr, value)
        return True
    except:
        return False

def monitor_roblox_thread(update_status_callback):
    global roblox_status, pm, base_address
    while True:
        pid = find_roblox_process()
        if pid:
            if not pm:
                try:
                    pm = pymem.Pymem(pid)
                except:
                    pm = None
            base_address = get_module_base(pid)
            if base_address:
                roblox_status = 'attached'
            else:
                pm = None
                roblox_status = 'running'
        else:
            pm = None
            base_address = None
            roblox_status = 'not_running'
        update_status_callback(roblox_status)
        time.sleep(2)

def cache_offsets_thread(update_list_callback):
    global all_offsets, all_preset_flags
    offsets = fetch_fflag_offsets()
    if offsets:
        all_offsets = offsets
        all_preset_flags = sorted(list(offsets.keys()))
        update_list_callback(all_preset_flags)

class FFlagGUI(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Ryzen's FFlag Console")
        self.setMinimumSize(1000, 600)
        self.setStyleSheet("""
            QWidget { background-color: #121212; color: #FFA500; font-family: Consolas; }
            QListWidget { background-color: #1E1E1E; border: 1px solid #333; }
            QLineEdit { background-color: #1E1E1E; border: 1px solid #333; padding: 4px; }
            QPushButton { background-color: #333; border: 1px solid #555; padding: 6px; }
            QPushButton:hover { background-color: #555; }
        """)
        self.selected_preset_flag = None
        self.selected_modified_flag = None

        self.central_widget = QtWidgets.QWidget()
        self.setCentralWidget(self.central_widget)
        main_layout = QtWidgets.QHBoxLayout(self.central_widget)

        left_panel = QtWidgets.QVBoxLayout()
        main_layout.addLayout(left_panel, 1)

        title_label = QtWidgets.QLabel("Ryzen's FFlag Bootstrapper")
        title_label.setFont(QtGui.QFont("Consolas", 16, QtGui.QFont.Weight.Bold))
        title_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        left_panel.addWidget(title_label)
        left_panel.addSpacing(10)

        self.btn_presets = QtWidgets.QPushButton("Preset Flags")
        self.btn_modified = QtWidgets.QPushButton("Modified Flags")
        self.btn_import = QtWidgets.QPushButton("Import Fast Flags")
        self.btn_remove_all = QtWidgets.QPushButton("Remove All Flags")
        self.btn_export_all = QtWidgets.QPushButton("Export All Flags")
        self.btn_apply_all = QtWidgets.QPushButton("Apply All Flags")

        left_panel.addWidget(self.btn_presets)
        left_panel.addWidget(self.btn_modified)
        left_panel.addWidget(self.btn_import)
        left_panel.addWidget(self.btn_remove_all)
        left_panel.addWidget(self.btn_export_all)
        left_panel.addWidget(self.btn_apply_all)
        left_panel.addStretch()

        self.roblox_status_label = QtWidgets.QLabel("Roblox: Unknown")
        left_panel.addWidget(self.roblox_status_label)

        self.right_panel = QtWidgets.QStackedWidget()
        main_layout.addWidget(self.right_panel, 3)

        self.panel_presets = QtWidgets.QWidget()
        panel_layout = QtWidgets.QVBoxLayout(self.panel_presets)
        self.search_preset = QtWidgets.QLineEdit()
        self.search_preset.setPlaceholderText("Search preset flags...")
        panel_layout.addWidget(self.search_preset)
        self.preset_list = QtWidgets.QListWidget()
        panel_layout.addWidget(self.preset_list)
        self.value_input = QtWidgets.QLineEdit()
        self.value_input.setPlaceholderText("Value")
        panel_layout.addWidget(self.value_input)
        self.btn_add = QtWidgets.QPushButton("Add Flag")
        panel_layout.addWidget(self.btn_add)
        self.right_panel.addWidget(self.panel_presets)

        self.panel_modified = QtWidgets.QWidget()
        mod_layout = QtWidgets.QVBoxLayout(self.panel_modified)
        self.search_modified = QtWidgets.QLineEdit()
        self.search_modified.setPlaceholderText("Search modified flags...")
        mod_layout.addWidget(self.search_modified)
        self.modified_list = QtWidgets.QListWidget()
        mod_layout.addWidget(self.modified_list)
        self.update_value_input = QtWidgets.QLineEdit()
        self.update_value_input.setPlaceholderText("New Value")
        mod_layout.addWidget(self.update_value_input)
        btn_layout = QtWidgets.QHBoxLayout()
        self.btn_update = QtWidgets.QPushButton("Update")
        self.btn_disable = QtWidgets.QPushButton("Disable")
        self.btn_remove = QtWidgets.QPushButton("Remove")
        btn_layout.addWidget(self.btn_update)
        btn_layout.addWidget(self.btn_disable)
        btn_layout.addWidget(self.btn_remove)
        mod_layout.addLayout(btn_layout)
        self.right_panel.addWidget(self.panel_modified)

        self.right_panel.setCurrentWidget(self.panel_presets)

        self.btn_presets.clicked.connect(lambda: self.right_panel.setCurrentWidget(self.panel_presets))
        self.btn_modified.clicked.connect(lambda: self.right_panel.setCurrentWidget(self.panel_modified))
        self.btn_add.clicked.connect(self.add_flag)
        self.btn_update.clicked.connect(self.update_flag)
        self.btn_disable.clicked.connect(self.disable_flag)
        self.btn_remove.clicked.connect(self.remove_flag)
        self.btn_import.clicked.connect(self.import_fast_flags)
        self.btn_remove_all.clicked.connect(self.remove_all_flags)
        self.btn_export_all.clicked.connect(self.export_all_flags)
        self.btn_apply_all.clicked.connect(apply_flags_to_roblox)
        self.preset_list.itemClicked.connect(self.select_preset_item)
        self.modified_list.itemClicked.connect(self.select_modified_item)
        self.search_preset.textChanged.connect(self.refresh_preset_list)
        self.search_modified.textChanged.connect(self.refresh_modified_list)

        global user_flags
        user_flags = load_user_flags()
        self.refresh_modified_list()
        self.refresh_preset_list()

        threading.Thread(target=monitor_roblox_thread, args=(self.update_roblox_status,), daemon=True).start()
        threading.Thread(target=cache_offsets_thread, args=(self.update_preset_list,), daemon=True).start()

    def update_roblox_status(self, status):
        colors = {'attached': 'green', 'running': 'orange', 'not_running': 'red'}
        self.roblox_status_label.setText(f"Roblox: {status.capitalize()}")
        self.roblox_status_label.setStyleSheet(f"color: {colors.get(status, 'white')}; font-weight:bold;")

    def update_preset_list(self, flags):
        self.preset_list.clear()
        for f in flags:
            self.preset_list.addItem(f)

    def refresh_preset_list(self):
        term = self.search_preset.text().lower()
        self.preset_list.clear()
        for flag in all_preset_flags:
            if term in flag.lower() and all(f['name'] != flag for f in user_flags):
                self.preset_list.addItem(flag)

    def refresh_modified_list(self):
        term = self.search_modified.text().lower()
        self.modified_list.clear()
        for flag in user_flags:
            if term in flag['name'].lower():
                self.modified_list.addItem(f"{flag['name']}: {flag['value']}")

    def select_preset_item(self, item):
        self.selected_preset_flag = item.text()
        self.value_input.setFocus()

    def select_modified_item(self, item):
        name_value = item.text().split(":")
        name = name_value[0].strip()
        value = name_value[1].strip() if len(name_value) > 1 else ""
        for f in user_flags:
            if f['name'] == name:
                self.selected_modified_flag = f
                break
        self.update_value_input.setText(value)

    def add_flag(self):
        if not self.selected_preset_flag: return
        value = self.value_input.text().strip()
        if not value: return
        user_flags.append({'name': self.selected_preset_flag, 'value': value, 'type': infer_type(value)})
        save_user_flags()
        self.refresh_modified_list()
        self.refresh_preset_list()
        self.selected_preset_flag = None
        self.value_input.clear()

    def update_flag(self):
        if not self.selected_modified_flag: return
        new_value = self.update_value_input.text().strip()
        for f in user_flags:
            if f['name'] == self.selected_modified_flag['name']:
                f['value'] = new_value
                f['type'] = infer_type(new_value)
                break
        save_user_flags()
        apply_single_flag(self.selected_modified_flag['name'], new_value)
        self.refresh_modified_list()

    def disable_flag(self):
        if not self.selected_modified_flag: return
        name = self.selected_modified_flag['name']
        for f in user_flags:
            if f['name'] == name:
                f['value'] = ""
                f['type'] = "string"
                break
        apply_single_flag(name, "")
        save_user_flags()
        self.refresh_modified_list()

    def remove_flag(self):
        if not self.selected_modified_flag: return
        name = self.selected_modified_flag['name']
        user_flags[:] = [f for f in user_flags if f['name'] != name]
        save_user_flags()
        self.refresh_modified_list()
        self.refresh_preset_list()
        self.selected_modified_flag = None
        self.update_value_input.clear()

    def remove_all_flags(self):
        global user_flags
        user_flags = []
        save_user_flags()
        self.refresh_modified_list()
        self.refresh_preset_list()

    def export_all_flags(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export All Flags", "", "JSON Files (*.json)")
        if not path: return
        try:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(user_flags, f, indent=4)
            QtWidgets.QMessageBox.information(self, "Export Success", f"All flags exported to:\n{path}")
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Export Failed", str(e))

    def infer_type(self, value):
        val = str(value).strip().lower()
        if val in ['true', 'false']: return 'bool'
        try:
            if '.' in val: float(val); return 'float'
            int(val); return 'int'
        except: return 'string'

    def format_fflags(self, fflag_dict):
        formatted = []
        for key, value in fflag_dict.items():
            name = key[5:] if key.lower().startswith("fflag") else key
            formatted.append({"name": name, "value": value, "type": self.infer_type(value)})
        return formatted

    def import_fast_flags(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open Fast Flags JSON/Text File", "", "JSON Files (*.json);;Text Files (*.txt)")
        if not path: return
        try:
            with open(path, 'r', encoding='utf-8') as f: data = json.load(f)
            formatted = self.format_fflags(data) if isinstance(data, dict) else data
            global user_flags
            user_flags = formatted
            save_user_flags()
            self.refresh_modified_list()
            self.refresh_preset_list()
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Import Failed", str(e))

if __name__ == "__main__":
    if not check_ip_access():
        sys.exit()


    app = QtWidgets.QApplication(sys.argv)
    gui = FFlagGUI()
    gui.show()
    sys.exit(app.exec())
