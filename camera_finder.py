import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import socket, threading, time, re, ipaddress, urllib.parse
import xml.etree.ElementTree as ET

try:
    import cv2
    from PIL import Image, ImageTk
except ImportError:
    cv2 = None

APP_TITLE = "HostingBudget Camera Finder"
DISCOVERY_MSG = """<?xml version="1.0" encoding="UTF-8"?>
<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope"
 xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing"
 xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery"
 xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
 <e:Header><w:MessageID>urn:uuid:camera-finder</w:MessageID>
 <w:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>
 <w:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>
 <e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body>
</e:Envelope>"""

class CameraFinder:
    def __init__(self, root):
        self.root = root
        root.title(APP_TITLE)
        root.geometry("1120x760")
        root.minsize(850, 600)
        root.configure(bg="#101722")
        self.cameras = {}
        self.streams = {}
        self.running = False
        self.frames = {}
        self._build()
        self.root.after(500, self.refresh_frames)

    def _build(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TButton", font=("Segoe UI", 10), padding=8)
        style.configure("TLabel", background="#101722", foreground="#e8f0fa", font=("Segoe UI", 10))
        style.configure("Treeview", rowheight=27, font=("Segoe UI", 10))
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))
        header = tk.Frame(self.root, bg="#101722")
        header.pack(fill="x", padx=20, pady=(16,8))
        tk.Label(header, text="HOSTINGBUDGET", bg="#101722", fg="#39d5b0",
                 font=("Segoe UI", 11, "bold")).pack(anchor="w")
        tk.Label(header, text="Camera Finder", bg="#101722", fg="white",
                 font=("Segoe UI", 25, "bold")).pack(anchor="w")
        tk.Label(header, text="Zoek camera's op je eigen thuisnetwerk en bekijk ondersteunde camera's live.",
                 bg="#101722", fg="#aab8ca", font=("Segoe UI", 10)).pack(anchor="w", pady=(2,10))

        bar = tk.Frame(self.root, bg="#182435", padx=12, pady=10)
        bar.pack(fill="x", padx=20, pady=5)
        ttk.Button(bar, text="ZOEK CAMERA'S", command=self.start_scan).pack(side="left", padx=4)
        ttk.Button(bar, text="Camera handmatig toevoegen", command=self.add_manual).pack(side="left", padx=4)
        ttk.Button(bar, text="Livebeelden starten", command=self.start_selected).pack(side="left", padx=4)
        ttk.Button(bar, text="Stop livebeelden", command=self.stop_streams).pack(side="left", padx=4)
        self.status = tk.StringVar(value="Klaar om te zoeken.")
        tk.Label(bar, textvariable=self.status, bg="#182435", fg="#39d5b0",
                 font=("Segoe UI", 10)).pack(side="right", padx=8)

        body = tk.PanedWindow(self.root, orient="vertical", bg="#101722", sashwidth=7, bd=0)
        body.pack(fill="both", expand=True, padx=20, pady=10)
        upper = tk.Frame(body, bg="#101722")
        lower = tk.Frame(body, bg="#101722")
        body.add(upper, minsize=160)
        body.add(lower, minsize=250)
        tk.Label(upper, text="GEVONDEN CAMERA'S", bg="#101722", fg="#dce8f5",
                 font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(0,6))
        cols = ("name","ip","source","state")
        self.tree = ttk.Treeview(upper, columns=cols, show="headings", selectmode="extended")
        for c, title, width in [("name","Camera / apparaat",300),("ip","IP-adres",150),
                                ("source","Detectie",200),("state","Status",130)]:
            self.tree.heading(c, text=title); self.tree.column(c, width=width, anchor="w")
        self.tree.pack(fill="both", expand=True)
        tk.Label(lower, text="LIVEBEELDEN  •  Selecteer camera's en klik op Livebeelden starten",
                 bg="#101722", fg="#dce8f5", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(5,7))
        self.video_area = tk.Frame(lower, bg="#080d14")
        self.video_area.pack(fill="both", expand=True)
        self.video_labels = []
        for i in range(5):
            frame = tk.Frame(self.video_area, bg="#182435", highlightbackground="#30445d", highlightthickness=1)
            frame.grid(row=i//3, column=i%3, sticky="nsew", padx=4, pady=4)
            self.video_area.grid_columnconfigure(i%3, weight=1)
            self.video_area.grid_rowconfigure(i//3, weight=1)
            title = tk.Label(frame, text=f"Camera {i+1}", bg="#182435", fg="#39d5b0",
                             font=("Segoe UI", 9, "bold"))
            title.pack(anchor="w", padx=6, pady=3)
            view = tk.Label(frame, text="Geen livebeeld", bg="#080d14", fg="#8092a8")
            view.pack(fill="both", expand=True, padx=4, pady=4)
            self.video_labels.append((title, view))

        foot = tk.Label(self.root, text="Alleen je lokale netwerk • Camera's moeten RTSP/ONVIF ondersteunen • Beelden blijven lokaal op deze pc",
                        bg="#101722", fg="#7f91a7", font=("Segoe UI", 8))
        foot.pack(anchor="w", padx=22, pady=(0,10))

    def local_prefix(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("192.0.2.1", 80))
            ip = s.getsockname()[0]
        finally:
            s.close()
        return ".".join(ip.split(".")[:3]) + "."

    def start_scan(self):
        if self.running: return
        self.running = True
        self.status.set("Netwerk wordt gescand...")
        threading.Thread(target=self.scan_worker, daemon=True).start()

    def scan_worker(self):
        found = {}
        # ONVIF WS-Discovery multicast
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.settimeout(0.35)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            sock.sendto(DISCOVERY_MSG.encode(), ("239.255.255.250", 3702))
            end = time.time() + 3.5
            while time.time() < end:
                try:
                    data, addr = sock.recvfrom(65535)
                    ip = addr[0]
                    text = data.decode("utf-8", "ignore")
                    xaddrs = re.findall(r"https?://[^<\s]+", text)
                    found[ip] = ("ONVIF-camera", "ONVIF")
                except socket.timeout:
                    pass
            sock.close()
        except Exception:
            pass
        # Probe common local camera ports on this PC's /24 subnet
        try:
            prefix = self.local_prefix()
            for n in range(1,255):
                ip = prefix + str(n)
                if ip in found: continue
                for port in (554, 2020, 80, 443, 8080):
                    try:
                        s = socket.socket(); s.settimeout(0.12)
                        result = s.connect_ex((ip, port)); s.close()
                        if result == 0:
                            found[ip] = ("Netwerkapparaat (controleren)", f"Poort {port}")
                            break
                    except Exception: pass
        except Exception:
            pass
        self.root.after(0, lambda: self.show_found(found))

    def show_found(self, found):
        self.running = False
        for item in self.tree.get_children(): self.tree.delete(item)
        self.cameras.clear()
        for ip, (name, source) in sorted(found.items()):
            key = ip
            self.cameras[key] = {"name": name, "ip": ip, "source": source}
            self.tree.insert("", "end", iid=key, values=(name, ip, source, "Gevonden"))
        self.status.set(f"{len(found)} netwerkapparaat/apparaten gevonden. Controleer welke jouw camera's zijn.")
        if not found:
            self.status.set("Geen camera gevonden. Controleer of pc en camera's op hetzelfde wifi-netwerk zitten.")

    def add_manual(self):
        ip = simpledialog.askstring("Camera toevoegen", "IP-adres van je Tapo-camera:")
        if not ip: return
        try: ipaddress.ip_address(ip.strip())
        except ValueError:
            messagebox.showerror("Ongeldig adres", "Vul een geldig IP-adres in."); return
        ip = ip.strip()
        self.cameras[ip] = {"name":"Tapo-camera", "ip":ip, "source":"Handmatig"}
        if self.tree.exists(ip): self.tree.delete(ip)
        self.tree.insert("", "end", iid=ip, values=("Tapo-camera", ip, "Handmatig", "Toegevoegd"))
        self.status.set("Camera toegevoegd. Selecteer hem om livebeelden te starten.")

    def start_selected(self):
        if cv2 is None:
            messagebox.showerror("Ontbrekende onderdelen", "Start eerst INSTALLEREN.bat en open het programma opnieuw.")
            return
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Selecteer camera", "Selecteer eerst één of meer camera's in de lijst.")
            return
        for ip in selected[:5]:
            if ip in self.streams: continue
            user = simpledialog.askstring("Tapo camera-account", f"Camera-account gebruikersnaam voor {ip}:")
            if user is None: return
            pwd = simpledialog.askstring("Tapo camera-account", f"Camera-account wachtwoord voor {ip}:", show="*")
            if pwd is None: return
            # Standard Tapo RTSP stream path. Credentials URL-escaped.
            u = urllib.parse.quote(user, safe="")
            p = urllib.parse.quote(pwd, safe="")
            url = f"rtsp://{u}:{p}@{ip}:554/stream1"
            self.status.set(f"Verbinden met {ip}...")
            threading.Thread(target=self.open_stream, args=(ip,url), daemon=True).start()

    def open_stream(self, ip, url):
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        if cap.isOpened():
            self.streams[ip] = cap
            self.root.after(0, lambda: self.status.set(f"Liveverbinding actief: {ip}"))
        else:
            cap.release()
            self.root.after(0, lambda: messagebox.showerror("Geen verbinding",
                f"Geen RTSP-beeld van {ip}.\nControleer Camera-account, RTSP/ONVIF-ondersteuning en of RTSP is ingeschakeld."))

    def refresh_frames(self):
        if cv2 is not None:
            for index, (ip, cap) in enumerate(list(self.streams.items())[:5]):
                try:
                    ok, frame = cap.read()
                    if not ok: continue
                    frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    h, w = frame.shape[:2]
                    maxw, maxh = 330, 190
                    scale = min(maxw/w, maxh/h)
                    frame = cv2.resize(frame, (int(w*scale), int(h*scale)))
                    image = ImageTk.PhotoImage(Image.fromarray(frame))
                    title, label = self.video_labels[index]
                    title.config(text=f"Tapo / {ip}  •  LIVE")
                    label.config(image=image, text="")
                    label.image = image
                except Exception: pass
        self.root.after(120, self.refresh_frames)

    def stop_streams(self):
        for cap in self.streams.values():
            try: cap.release()
            except Exception: pass
        self.streams.clear()
        for i, (title, label) in enumerate(self.video_labels):
            title.config(text=f"Camera {i+1}")
            label.config(image="", text="Geen livebeeld")
            label.image = None
        self.status.set("Livebeelden gestopt.")

    def close(self):
        self.stop_streams()
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = CameraFinder(root)
    root.protocol("WM_DELETE_WINDOW", app.close)
    root.mainloop()
