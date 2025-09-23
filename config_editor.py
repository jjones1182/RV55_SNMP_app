import matplotlib
matplotlib.use('TkAgg')
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import matplotlib.pyplot as plt
import tkinter as tk
from tkinter import messagebox, simpledialog, filedialog
import os
import mysql.connector
from tkinter import ttk
from tkintermapview import TkinterMapView

CONFIG_FILE = 'db_config.txt'
DEVICES_FILE = 'devices.txt'

def parse_device_line(line):
    # Returns (ip, name) tuple
    parts = line.split(',', 1)
    ip = parts[0].strip()
    name = parts[1].strip() if len(parts) > 1 else ''
    return ip, name

def format_device_line(ip, name):
    return f"{ip},{name}" if name else ip

class RV55DataApp(tk.Tk):
    def cleanup_old_data(self):
        # Delete rows older than days_to_keep from snmp_data
        try:
            days = int(getattr(self, 'days_to_keep', 30))
            db_config = self.get_db_config_dict()
            conn = mysql.connector.connect(**db_config)
            cursor = conn.cursor()
            cursor.execute(
                "DELETE FROM snmp_data WHERE timestamp < NOW() - INTERVAL %s DAY",
                (days,)
            )
            conn.commit()
            cursor.close()
            conn.close()
        except Exception as e:
            print(f"Error cleaning up old data: {e}")
    def _should_update_map(self, mode, device_ip=None):
        # mode: 'all' or 'device', device_ip required for 'device'
        if not hasattr(self, '_last_map_mode'):
            self._last_map_mode = None
            self._last_map_device = None
        if mode == 'all':
            if self._last_map_mode == 'all':
                return False
            self._last_map_mode = 'all'
            self._last_map_device = None
            return True
        elif mode == 'device':
            if self._last_map_mode == 'device' and self._last_map_device == device_ip:
                return False
            self._last_map_mode = 'device'
            self._last_map_device = device_ip
            return True
        return True
    def show_all_locations(self):
        # Only update map if not already showing all
        if not self._should_update_map('all'):
            return
        db_config = self.get_db_config_dict()
        try:
            conn = mysql.connector.connect(**db_config)
            cursor = conn.cursor(dictionary=True)
            # Get the latest row for each device_ip
            cursor.execute('''
                SELECT t1.* FROM snmp_data t1
                INNER JOIN (
                    SELECT device_ip, MAX(timestamp) AS max_time
                    FROM snmp_data GROUP BY device_ip
                ) t2 ON t1.device_ip = t2.device_ip AND t1.timestamp = t2.max_time
            ''')
            rows = cursor.fetchall()
            cursor.close()
            conn.close()
        except Exception as e:
            if self.map_widget:
                self.map_widget.set_position(0, 0)
                self.map_widget.set_zoom(1)
                self.map_widget.delete_all_marker()
            messagebox.showerror('Error', f'Could not load device locations: {e}')
            return
        if self.map_widget:
            self.map_widget.delete_all_marker()
            if rows:
                # Limit the number of markers for performance (adjust as needed)
                max_markers = 20
                shown = 0
                for row in rows:
                    if shown >= max_markers:
                        break
                    lat = row.get('gps_latitude')
                    lon = row.get('gps_longitude')
                    name = row.get('device_common_name') or row.get('device_ip')
                    try:
                        lat_f = float(lat) if lat else None
                        lon_f = float(lon) if lon else None
                    except Exception:
                        lat_f = lon_f = None
                    if lat_f is not None and lon_f is not None:
                        self.map_widget.set_marker(lat_f, lon_f, text=f"{name}")
                        shown += 1
                # Center map on first valid marker
                for row in rows[:max_markers]:
                    lat = row.get('gps_latitude')
                    lon = row.get('gps_longitude')
                    try:
                        lat_f = float(lat) if lat else None
                        lon_f = float(lon) if lon else None
                    except Exception:
                        lat_f = lon_f = None
                    if lat_f is not None and lon_f is not None:
                        self.map_widget.set_position(lat_f, lon_f)
                        self.map_widget.set_zoom(4)
                        break
            else:
                self.map_widget.set_position(0, 0)
                self.map_widget.set_zoom(1)
    def run_snmp_script(self):
        import subprocess, sys
        try:
            # Use sys.executable to ensure the same Python environment
            script_path = os.path.join(os.path.dirname(__file__), 'RV55_Read_snmp.py')
            result = subprocess.run([sys.executable, script_path], capture_output=True, text=True)
            if result.returncode == 0:
                messagebox.showinfo('SNMP Poll', 'SNMP polling completed successfully.')
            else:
                messagebox.showerror('SNMP Poll Error', f'Error running SNMP poll:\n{result.stderr}')
        except Exception as e:
            messagebox.showerror('SNMP Poll Error', f'Failed to run SNMP poll: {e}')
    def __init__(self):
        super().__init__()
        self.title('SNMP DB & Device Config Editor')
        # Set window to half the screen size and center it
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        win_width = screen_width // 2
        win_height = screen_height // 2
        x = (screen_width - win_width) // 2
        y = (screen_height - win_height) // 2
        self.geometry(f'{win_width}x{win_height}+{x}+{y}')
        self.db_config = {}
        self.device_ips = []
        self.map_widget = None
        self.create_menu()
        self.create_widgets()
        self.load_db_config()
        self.load_devices()

    def create_menu(self):
        menubar = tk.Menu(self)
        config_menu = tk.Menu(menubar, tearoff=0)
        config_menu.add_command(label='Database Config', command=self.open_db_config_popup)
        menubar.add_cascade(label='Config', menu=config_menu)
        self.config(menu=menubar)

    def open_db_config_popup(self):
        popup = tk.Toplevel(self)
        popup.title('Database Config')
        popup.grab_set()
        entries = {}
        fields = ['user', 'password', 'host', 'database']
        for i, field in enumerate(fields):
            tk.Label(popup, text=field.capitalize()+':').grid(row=i, column=0, sticky='e', padx=5, pady=5)
            entry = tk.Entry(popup, width=30, show='*' if field=='password' else '')
            entry.grid(row=i, column=1, padx=5, pady=5)
            entry.insert(0, self.db_entries[field].get() if field in self.db_entries else '')
            entries[field] = entry
        # Add number of days to keep data
        tk.Label(popup, text='Days to keep data:').grid(row=len(fields), column=0, sticky='e', padx=5, pady=5)
        days_var = tk.StringVar()
        days_val = getattr(self, 'days_to_keep', '30')
        days_var.set(str(days_val))
        days_entry = tk.Entry(popup, width=10, textvariable=days_var)
        days_entry.grid(row=len(fields), column=1, padx=5, pady=5)

        def save_and_close():
            for k, entry in entries.items():
                self.db_entries[k].delete(0, tk.END)
                self.db_entries[k].insert(0, entry.get())
            # Save days to keep data
            days_val = days_var.get().strip()
            if days_val.isdigit():
                self.days_to_keep = int(days_val)
            else:
                self.days_to_keep = 30 # default to 30 days
            self.save_db_config()
            popup.destroy()

        tk.Button(popup, text='Save', command=save_and_close).grid(row=len(fields)+1, column=0, columnspan=2, pady=10)

    def create_widgets(self):
        # Load and display logo above all content, 50% size
        import os
        from tkinter import PhotoImage, Label
        logo_path = os.path.join(os.path.dirname(__file__), 'Indausol Logo 25 rgb.png')
        try:
            from PIL import Image, ImageTk
            pil_img = Image.open(logo_path).convert('RGBA')
            pil_img.thumbnail((240, 48), Image.LANCZOS)
            # Create a transparent 60x60 image and paste the logo centered
            final_img = Image.new('RGBA', (240, 48), (255, 255, 255, 0))
            x = (240 - pil_img.width) // 2
            y = (48 - pil_img.height) // 2
            final_img.paste(pil_img, (x, y), pil_img)
            self.logo_img = ImageTk.PhotoImage(final_img)
        except Exception:
            try:
                self.logo_img = PhotoImage(file=logo_path)
            except Exception:
                self.logo_img = None
        # Place logo at the top of the window, centered
        if self.logo_img:
            logo_label = Label(self, image=self.logo_img)
            logo_label.pack(side='top', anchor='n', pady=(5, 10))
        # DB Config entries (hidden, used by popup)
        self.db_entries = {}
        for field in ['user', 'password', 'host', 'database']:
            self.db_entries[field] = tk.Entry(self)

        # Devices Frame
        dev_frame = tk.LabelFrame(self, text='Device IPs', padx=10, pady=10)
        dev_frame.pack(fill='both', expand=True, padx=10, pady=5)
        left_frame = tk.Frame(dev_frame)
        left_frame.pack(side='left', fill='y')
        self.device_listbox = tk.Listbox(left_frame, height=8)
        self.device_listbox.pack(fill='y', expand=False)
        self.device_listbox.bind('<Double-1>', self.edit_device)
        # Add filter entry for common name
        tk.Label(left_frame, text='Filter by name:').pack(fill='x', pady=(10,0))
        self.filter_var = tk.StringVar()
        self.filter_var.trace_add('write', self.filter_devices)
        self.filter_entry = tk.Entry(left_frame, textvariable=self.filter_var)
        self.filter_entry.pack(fill='x', pady=(0,5))
        btn_frame = tk.Frame(left_frame)
        btn_frame.pack(fill='x')
        tk.Button(btn_frame, text='Add', command=self.add_device).pack(fill='x', pady=2)
        tk.Button(btn_frame, text='Remove', command=self.remove_device).pack(fill='x', pady=2)
        tk.Button(btn_frame, text='Save Devices', command=self.save_devices).pack(fill='x', pady=10)
        tk.Button(btn_frame, text='Show Data', command=self.show_device_data).pack(fill='x', pady=2)
        tk.Button(btn_frame, text='Run SNMP Poll', command=self.run_snmp_script).pack(fill='x', pady=10)

        # Data Display Frame (tabbed view for data and location)
        from tkinter import ttk
        import matplotlib
        matplotlib.use('TkAgg')
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        import matplotlib.pyplot as plt
        # Tabbed view for data and location
        self.notebook = ttk.Notebook(dev_frame)
        self.notebook.pack(side='left', fill='both', expand=True, padx=10)

        # --- Data Tab ---
        self.data_tab = tk.Frame(self.notebook)
        self.notebook.add(self.data_tab, text='Data')
        # Table
        self.data_table = ttk.Treeview(self.data_tab, show='headings')
        self.data_table.pack(fill='both', expand=True)
        self.data_table_scroll = tk.Scrollbar(self.data_tab, orient='vertical', command=self.data_table.yview)
        self.data_table.configure(yscrollcommand=self.data_table_scroll.set)
        self.data_table_scroll.pack(side='right', fill='y')
        # RSSI Trend Graph
        self.fig, self.ax = plt.subplots(figsize=(4,2))
        self.ax.set_title('RSSI Trend')
        self.ax.set_xlabel('Time')
        self.ax.set_ylabel('RSSI')
        self.canvas = FigureCanvasTkAgg(self.fig, master=self.data_tab)
        self.canvas.get_tk_widget().pack(fill='x', expand=False, pady=5)

        # --- Location Tab ---
        self.location_tab = tk.Frame(self.notebook)
        self.notebook.add(self.location_tab, text='Location')
        self.map_frame = tk.Frame(self.location_tab)
        self.map_frame.pack(fill='both', expand=True, padx=5, pady=5)
        self.map_widget = TkinterMapView(self.map_frame, width=400, height=200, corner_radius=0)
        self.map_widget.pack(fill='both', expand=True)

        # Show All Locations button
        self.show_all_btn = tk.Button(self.location_tab, text='Show All Locations', command=self.show_all_locations)
        self.show_all_btn.pack(pady=5)
    def get_db_config_dict(self):
        return {k: v.get().strip() for k, v in self.db_entries.items()}

    def show_device_data(self):
        sel = self.device_listbox.curselection()
        if not sel:
            # No device selected: show all locations on map
            self.show_all_locations()
            return
        display = self.device_listbox.get(sel[0])
        if '(' in display and display.endswith(')'):
            device_ip = display.split('(')[0].strip()
        else:
            device_ip = display.strip()
        # Only update map if device selection changed
        if not self._should_update_map('device', device_ip):
            return
        db_config = self.get_db_config_dict()
        try:
            conn = mysql.connector.connect(**db_config)
            cursor = conn.cursor(dictionary=True)
            cursor.execute('SELECT * FROM snmp_data WHERE device_ip = %s ORDER BY timestamp DESC LIMIT 20', (device_ip,))
            rows = cursor.fetchall()
            cursor.close()
            conn.close()
        except Exception as e:
            self.data_table.delete(*self.data_table.get_children())
            self.data_table['columns'] = ['error']
            self.data_table.heading('error', text='Error')
            self.data_table.insert('', 'end', values=(f'Error: {e}',))
            self.ax.clear()
            self.ax.set_title('RSSI Trend')
            self.ax.set_xlabel('Time')
            self.ax.set_ylabel('RSSI')
            self.canvas.draw()
            if self.map_widget:
                self.map_widget.set_position(0, 0)
                self.map_widget.set_zoom(1)
                self.map_widget.delete_all_marker()
            return
        # Clear previous table
        self.data_table.delete(*self.data_table.get_children())
        if not rows:
            self.data_table['columns'] = ['info']
            self.data_table.heading('info', text='Info')
            self.data_table.insert('', 'end', values=('No data found for this device.',))
            self.ax.clear()
            self.ax.set_title('RSSI Trend')
            self.ax.set_xlabel('Time')
            self.ax.set_ylabel('RSSI')
            self.canvas.draw()
            if self.map_widget:
                self.map_widget.set_position(0, 0)
                self.map_widget.set_zoom(1)
                self.map_widget.delete_all_marker()
            return
        # Show last known location on map
        last_row = rows[0]
        lat = last_row.get('gps_latitude')
        lon = last_row.get('gps_longitude')
        common_name = last_row.get('device_common_name') or device_ip
        try:
            lat_f = float(lat) if lat else None
            lon_f = float(lon) if lon else None
        except Exception:
            lat_f = lon_f = None
        if self.map_widget:
            self.map_widget.delete_all_marker()
            if lat_f is not None and lon_f is not None:
                self.map_widget.set_position(lat_f, lon_f)
                self.map_widget.set_zoom(12)
                self.map_widget.set_marker(lat_f, lon_f, text=f"{common_name}")
            else:
                self.map_widget.set_position(0, 0)
                self.map_widget.set_zoom(1)
        # Set columns
        columns = list(rows[0].keys())
        self.data_table['columns'] = columns
        for col in columns:
            self.data_table.heading(col, text=col)
            self.data_table.column(col, width=100, anchor='center')
        # Insert rows
        for row in rows:
            self.data_table.insert('', 'end', values=[row[c] for c in columns])
        # Plot RSSI trend
        rssi_vals = []
        time_vals = []
        for row in reversed(rows):
            try:
                rssi = float(row.get('rssi', 'nan'))
            except Exception:
                rssi = float('nan')
            rssi_vals.append(rssi)
            time_vals.append(str(row.get('timestamp', '')))
        self.ax.clear()
        self.ax.plot(time_vals, rssi_vals, marker='o', linestyle='-')
        self.ax.set_title('RSSI Trend')
        self.ax.set_xlabel('Time')
        self.ax.set_ylabel('RSSI')
        self.ax.tick_params(axis='x', rotation=45)
        self.fig.tight_layout()
        self.canvas.draw()

    def load_db_config(self):
        if not os.path.exists(CONFIG_FILE):
            return
        with open(CONFIG_FILE, 'r') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                k, v = line.split('=', 1)
                if k.strip() == 'days_to_keep':
                    self.days_to_keep = v.strip()
                elif k.strip() in self.db_entries:
                    self.db_entries[k.strip()].delete(0, tk.END)
                    self.db_entries[k.strip()].insert(0, v.strip())
        # After loading config, clean up old data
        self.cleanup_old_data()

    def save_db_config(self):
        with open(CONFIG_FILE, 'w') as f:
            for k, entry in self.db_entries.items():
                f.write(f'{k}={entry.get().strip()}\n')
            if hasattr(self, 'days_to_keep'):
                f.write(f'days_to_keep={self.days_to_keep}\n')
        messagebox.showinfo('Saved', 'Database config saved!')

    def load_devices(self):
        self.all_devices = []
        self.device_listbox.delete(0, tk.END)
        if not os.path.exists(DEVICES_FILE):
            return
        with open(DEVICES_FILE, 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    ip, name = parse_device_line(line)
                    display = f"{ip} ({name})" if name else ip
                    self.all_devices.append((ip, name, display))
        self.filter_devices()

    def filter_devices(self, *args):
        filter_text = self.filter_var.get().lower() if hasattr(self, 'filter_var') else ''
        self.device_listbox.delete(0, tk.END)
        for ip, name, display in getattr(self, 'all_devices', []):
            if filter_text in name.lower() or filter_text in ip:
                self.device_listbox.insert(tk.END, display)
                    
        def save_devices(self):
            with open(DEVICES_FILE, 'w') as f:
                for i in range(self.device_listbox.size()):
                    display = self.device_listbox.get(i)
                    if '(' in display and display.endswith(')'):
                        ip = display.split('(')[0].strip()
                        name = display.split('(')[1][:-1].strip()
                    else:
                        ip = display.strip()
                        name = ''
                    f.write(format_device_line(ip, name) + '\n')
            messagebox.showinfo('Saved', 'Device list saved!')

    def save_devices(self):
        with open(DEVICES_FILE, 'w') as f:
            for i in range(self.device_listbox.size()):
                display = self.device_listbox.get(i)
                if '(' in display and display.endswith(')'):
                    ip = display.split('(')[0].strip()
                    name = display.split('(')[1][:-1].strip()
                else:
                    ip = display.strip()
                    name = ''
                f.write(format_device_line(ip, name) + '\n')
        messagebox.showinfo('Saved', 'Device list saved!')


    def add_device(self):
        dialog = tk.Toplevel(self)
        dialog.title('Add Device')
        dialog.grab_set()
        tk.Label(dialog, text='Device IP:').grid(row=0, column=0, padx=10, pady=5, sticky='e')
        ip_entry = tk.Entry(dialog)
        ip_entry.grid(row=0, column=1, padx=10, pady=5)
        tk.Label(dialog, text='Common Name:').grid(row=1, column=0, padx=10, pady=5, sticky='e')
        name_entry = tk.Entry(dialog)
        name_entry.grid(row=1, column=1, padx=10, pady=5)
        def on_ok():
            ip = ip_entry.get().strip()
            name = name_entry.get().strip()
            if not ip:
                messagebox.showwarning('Input Error', 'Device IP is required.')
                return
            display = f"{ip} ({name})" if name else ip
            self.device_listbox.insert(tk.END, display)
            dialog.destroy()
        tk.Button(dialog, text='OK', command=on_ok).grid(row=2, column=0, columnspan=2, pady=10)
        dialog.bind('<Return>', lambda e: on_ok())
        ip_entry.focus_set()

    def edit_device(self, event):
        sel = self.device_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        display = self.device_listbox.get(idx)
        if '(' in display and display.endswith(')'):
            ip = display.split('(')[0].strip()
            name = display.split('(')[1][:-1].strip()
        else:
            ip = display.strip()
            name = ''
        dialog = tk.Toplevel(self)
        dialog.title('Edit Device')
        dialog.grab_set()
        tk.Label(dialog, text='Device IP:').grid(row=0, column=0, padx=10, pady=5, sticky='e')
        ip_entry = tk.Entry(dialog)
        ip_entry.insert(0, ip)
        ip_entry.grid(row=0, column=1, padx=10, pady=5)
        tk.Label(dialog, text='Common Name:').grid(row=1, column=0, padx=10, pady=5, sticky='e')
        name_entry = tk.Entry(dialog)
        name_entry.insert(0, name)
        name_entry.grid(row=1, column=1, padx=10, pady=5)
        def on_ok():
            new_ip = ip_entry.get().strip()
            new_name = name_entry.get().strip()
            if not new_ip:
                messagebox.showwarning('Input Error', 'Device IP is required.')
                return
            display = f"{new_ip} ({new_name})" if new_name else new_ip
            self.device_listbox.delete(idx)
            self.device_listbox.insert(idx, display)
            dialog.destroy()
        tk.Button(dialog, text='OK', command=on_ok).grid(row=2, column=0, columnspan=2, pady=10)
        dialog.bind('<Return>', lambda e: on_ok())
        ip_entry.focus_set()
        def show_device_data(self):
            sel = self.device_listbox.curselection()
            if not sel:
                messagebox.showwarning('No device selected', 'Please select a device IP.')
                return
            display = self.device_listbox.get(sel[0])
            if '(' in display and display.endswith(')'):
                device_ip = display.split('(')[0].strip()
                device_common_name = display.split('(')[1][:-1].strip()
            else:
                device_ip = display.strip()
                device_common_name = ''
            db_config = self.get_db_config_dict()
            try:
                conn = mysql.connector.connect(**db_config)
                cursor = conn.cursor(dictionary=True)
                cursor.execute('SELECT * FROM snmp_data WHERE device_ip = %s ORDER BY timestamp DESC LIMIT 20', (device_ip,))
                rows = cursor.fetchall()
                cursor.close()
                conn.close()
            except Exception as e:
                self.data_table.delete(*self.data_table.get_children())
                self.data_table['columns'] = ['error']
                self.data_table.heading('error', text='Error')
                self.data_table.insert('', 'end', values=(f'Error: {e}',))
                self.ax.clear()
                self.ax.set_title('RSSI Trend')
                self.ax.set_xlabel('Time')
                self.ax.set_ylabel('RSSI')
                self.canvas.draw()
                return
            # Clear previous table
            self.data_table.delete(*self.data_table.get_children())
            if not rows:
                self.data_table['columns'] = ['info']
                self.data_table.heading('info', text='Info')
                self.data_table.insert('', 'end', values=('No data found for this device.',))
                self.ax.clear()
                self.ax.set_title('RSSI Trend')
                self.ax.set_xlabel('Time')
                self.ax.set_ylabel('RSSI')
                self.canvas.draw()
                return
            # Set columns
            columns = list(rows[0].keys())
            self.data_table['columns'] = columns
            for col in columns:
                self.data_table.heading(col, text=col)
                self.data_table.column(col, width=100, anchor='center')
            # Insert rows
            for row in rows:
                self.data_table.insert('', 'end', values=[row[c] for c in columns])
            # Plot RSSI trend
            rssi_vals = []
            time_vals = []
            for row in reversed(rows):
                try:
                    rssi = float(row.get('rssi', 'nan'))
                except Exception:
                    rssi = float('nan')
                rssi_vals.append(rssi)
                time_vals.append(str(row.get('timestamp', '')))
            self.ax.clear()
            self.ax.plot(time_vals, rssi_vals, marker='o', linestyle='-')
            self.ax.set_title(f'RSSI Trend ({device_common_name})' if device_common_name else 'RSSI Trend')
            self.ax.set_xlabel('Time')
            self.ax.set_ylabel('RSSI')
            self.ax.tick_params(axis='x', rotation=45)
            self.fig.tight_layout()
            self.canvas.draw()

    def remove_device(self):
        sel = self.device_listbox.curselection()
        for i in reversed(sel):
            self.device_listbox.delete(i)

if __name__ == '__main__':
    app = RV55DataApp()
    app.mainloop()
