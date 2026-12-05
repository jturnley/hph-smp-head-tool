"""Window front end for hph_smp_tool.py (and the entry point of the packaged exe)."""
import json
import multiprocessing
import os
import queue
import re
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hph_smp_tool as tool
from i18n import tr

APP = "HPH SMP Head Tool"
SETTINGS = Path(os.environ.get("APPDATA", Path.home())) / "hph_smp_tool.json"
MODES = [("smp", "SMP physics only", "Add [Predator] HP_Head SMP (lips, cheeks, nose, throat) to HPH heads."),
         ("hphp", "High Poly Head+ only", "Convert HPH heads to HPH+ (sculpt carried over), no physics."),
         ("both", "HPH+ with SMP physics", "Convert to HPH+ and add SMP physics.")]
REQUIREMENTS = [
    (tool.PREDATOR[0], tool.PREDATOR[1], "required: LoversLab only (NSFW site)"),
    (tool.HPHP[0], tool.HPHP[1], "required"),
    ("High Poly Head SE 1.4", "https://drive.google.com/drive/folders/1V_jcYzwTiKnSv8Dbv-7Z0hh9SWbkn6Bi", "required"),
    ("Faster HDT-SMP", "https://www.nexusmods.com/skyrimspecialedition/mods/57339", "required for physics"),
    ("SMP Fixes", "https://www.loverslab.com/files/file/47329-smp-fixes/", "required by the SMP head (LoversLab, NSFW site)"),
    ("GT Softbody", "https://www.nexusmods.com/skyrimspecialedition/mods/152103", "alternative to SMP Fixes (includes it)"),
    ("RaceMenu", "https://www.nexusmods.com/skyrimspecialedition/mods/19080", "required"),
    (tool.EFM[0], tool.EFM[1], "for HPH+ expressions"),
    ("Expressive Facial Animation - Female", "https://www.nexusmods.com/skyrimspecialedition/mods/19181",
     "for HPH+ expressions"),
    (tool.PYNIFLY[0], tool.PYNIFLY[1], "required: Blender add-on, or its extracted release zip"),
]


class QueueWriter:
    def __init__(self, q):
        self.q = q

    def write(self, s):
        if s:
            self.q.put(("log", s))

    def flush(self):
        pass


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP)
        self.minsize(760, 640)
        self.q = queue.Queue()
        self.running = False
        s = self.load_settings()

        self.mode = tk.StringVar(value=s.get("mode", "both"))
        self.source = tk.StringVar(value=s.get("source", "mo2"))
        self.folder = tk.StringVar(value=s.get("folder", ""))
        self.profile = tk.StringVar(value=s.get("profile", ""))
        self.out = tk.StringVar(value=s.get("out", ""))
        self.exclude = tk.StringVar(value=s.get("exclude", ""))
        self.pynifly = tk.StringVar(value=s.get("pynifly", ""))
        self.bsarch = tk.StringVar(value=s.get("bsarch", ""))
        self.lip_tune = tk.BooleanVar(value=s.get("lip_tune", False))
        self.deepfit = tk.StringVar(value=s.get("deepfit", "auto"))
        self.vanilla = tk.BooleanVar(value=s.get("vanilla", False))
        self.dry_run = tk.BooleanVar(value=s.get("dry_run", False))
        self.report = None

        pad = {"padx": 8, "pady": 4}
        root = ttk.Frame(self, padding=10)
        root.pack(fill="both", expand=True)
        root.columnconfigure(0, weight=1)

        # ---- requirements
        req = ttk.LabelFrame(root, text="Requirements: install these first (their files are read from your "
                                        "install, never included with this tool)")
        req.grid(row=0, column=0, sticky="ew", **pad)
        for i, (name, url, note) in enumerate(REQUIREMENTS):
            link = tk.Label(req, text=name, fg="#2a6fdb", cursor="hand2", font=("Segoe UI", 9, "underline"))
            link.grid(row=i // 2, column=(i % 2) * 2, sticky="w", padx=(8, 4))
            link.bind("<Button-1>", lambda e, u=url: webbrowser.open(u))
            ttk.Label(req, text=note, foreground="#666").grid(row=i // 2, column=(i % 2) * 2 + 1, sticky="w",
                                                              padx=(0, 16))

        # ---- mode
        mf = ttk.LabelFrame(root, text="What to do")
        mf.grid(row=1, column=0, sticky="ew", **pad)
        for i, (val, label, desc) in enumerate(MODES):
            ttk.Radiobutton(mf, text=label, value=val, variable=self.mode).grid(row=i, column=0, sticky="w", padx=8)
            ttk.Label(mf, text=desc, foreground="#666").grid(row=i, column=1, sticky="w")

        # ---- paths
        pf = ttk.LabelFrame(root, text="Game setup")
        pf.grid(row=2, column=0, sticky="ew", **pad)
        pf.columnconfigure(1, weight=1)
        srow = ttk.Frame(pf)
        srow.grid(row=0, column=0, columnspan=3, sticky="w", padx=8)
        ttk.Radiobutton(srow, text="Mod Organizer 2", value="mo2", variable=self.source,
                        command=self.source_changed).pack(side="left")
        ttk.Radiobutton(srow, text="Skyrim Data folder (Vortex / manual)", value="data", variable=self.source,
                        command=self.source_changed).pack(side="left", padx=12)
        self.folder_label = ttk.Label(pf)
        self.path_row(pf, 1, None, self.folder, self.pick_folder, label=self.folder_label)
        ttk.Label(pf, text="MO2 profile").grid(row=2, column=0, sticky="w", padx=8)
        self.profile_box = ttk.Combobox(pf, textvariable=self.profile)
        self.profile_box.grid(row=2, column=1, sticky="ew", pady=2)
        self.path_row(pf, 3, "Output folder", self.out, lambda: self.pick_dir(self.out))
        ttk.Label(pf, text="Ignore mods starting with").grid(row=4, column=0, sticky="w", padx=8)
        ttk.Entry(pf, textvariable=self.exclude).grid(row=4, column=1, sticky="ew", pady=2)
        ttk.Label(pf, text="separate with ;", foreground="#666").grid(row=4, column=2, sticky="w", padx=4)

        af = ttk.LabelFrame(root, text="Options")
        af.grid(row=3, column=0, sticky="ew", **pad)
        af.columnconfigure(1, weight=1)
        self.path_row(af, 0, "PyNifly folder (optional)", self.pynifly, lambda: self.pick_dir(self.pynifly))
        self.path_row(af, 1, "BSArch.exe (optional)", self.bsarch,
                      lambda: self.pick_file(self.bsarch, [("BSArch", "*.exe")]))
        ttk.Checkbutton(af, text="Contact lip physics (experimental; off keeps Predator's lips)", variable=self.lip_tune).grid(
            row=2, column=0, columnspan=2, sticky="w", padx=8)
        ttk.Checkbutton(af, text="Also convert vanilla female heads (HPH+ modes; writes NPC override plugins)",
                        variable=self.vanilla).grid(row=3, column=0, columnspan=2, sticky="w", padx=8)
        ttk.Checkbutton(af, text="Dry run: only report what would change", variable=self.dry_run).grid(
            row=4, column=0, columnspan=2, sticky="w", padx=8)
        deepfit = ttk.Frame(af)
        deepfit.grid(row=5, column=0, columnspan=2, sticky="w", padx=8)
        ttk.Label(deepfit, text=tr("DeepFit moves the SMP mouth:")).pack(side="left")
        for value, label in (("auto", tr("When it fits women's mouths")), ("on", tr("Always")), ("off", tr("Never"))):
            ttk.Radiobutton(deepfit, text=label, value=value, variable=self.deepfit).pack(side="left", padx=(6, 0))

        # ---- run + log
        bf = ttk.Frame(root)
        bf.grid(row=4, column=0, sticky="ew", **pad)
        self.run_btn = ttk.Button(bf, text="Run", command=self.start)
        self.run_btn.pack(side="left")
        self.report_btn = ttk.Button(bf, text="Open report", command=self.open_report, state="disabled")
        self.report_btn.pack(side="left", padx=6)
        self.out_btn = ttk.Button(bf, text="Open output folder", command=self.open_out)
        self.out_btn.pack(side="left")
        self.bar = ttk.Progressbar(bf, mode="indeterminate", length=180)
        self.bar.pack(side="right")

        lf = ttk.Frame(root)
        lf.grid(row=5, column=0, sticky="nsew", **pad)
        root.rowconfigure(5, weight=1)
        self.log = tk.Text(lf, height=12, wrap="word", font=("Consolas", 9), state="disabled")
        sb = ttk.Scrollbar(lf, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        self.log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        if not self.folder.get():
            self.detect_setup()
        self.source_changed()
        self.folder.trace_add("write", lambda *_: self.refresh_profiles())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(100, self.poll)
        self.after(200, self.startup_check)

    def startup_check(self):
        """Like PGPatcher at launch: refuse to continue while PGPatcher's output or this tool's own output
        mod is enabled."""
        if not self.folder.get():
            return
        try:
            src = {"mo2": self.folder.get(), "profile": self.profile.get() or None} if self.source.get() == "mo2" \
                else {"data": self.folder.get()}
            out = self.out.get().strip()
            tool.check_clean(tool.gamefiles.GameFiles(**src), [Path(out).name] if out else [])
        except tool.GeneratedOutputEnabled as e:
            self.write(f"STOPPED: {e}\n")
            self.close_only(str(e))
        except Exception:
            pass        # an unreadable setup is reported properly when Run is clicked

    # ---------------------------------------------------------------- widgets
    def path_row(self, parent, row, text, var, cmd, label=None):
        lab = label or ttk.Label(parent, text=text)
        lab.grid(row=row, column=0, sticky="w", padx=8)
        ttk.Entry(parent, textvariable=var).grid(row=row, column=1, sticky="ew", pady=2)
        ttk.Button(parent, text="Browse…", command=cmd).grid(row=row, column=2, padx=4)

    def source_changed(self):
        mo2 = self.source.get() == "mo2"
        self.folder_label.configure(text="MO2 folder (has ModOrganizer.ini)" if mo2 else "Skyrim Data folder")
        self.profile_box.configure(state="normal" if mo2 else "disabled")
        self.refresh_profiles()

    def refresh_profiles(self):
        names = []
        p = Path(self.folder.get()) / "profiles"
        if self.source.get() == "mo2" and p.is_dir():
            names = sorted(d.name for d in p.iterdir() if (d / "modlist.txt").exists())
        self.profile_box.configure(values=names)
        if self.source.get() == "mo2" and not self.out.get() and (Path(self.folder.get()) / "mods").is_dir():
            self.out.set(str(Path(self.folder.get()) / "mods" / tool.OUTPUT_MOD))

    def detect_setup(self):
        """Installed as a mod, the exe sits in <MO2>\\mods\\<mod>\\... (portable MO2) or in
        Skyrim's Data folder (Vortex): walk up from it to find which."""
        here = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
        for p in [here, *here.parents]:
            if (p / "ModOrganizer.ini").exists():
                self.source.set("mo2")
                self.folder.set(str(p))
                return
            if p.name.lower() == "data" and (p / "Skyrim.esm").exists():
                self.source.set("data")
                self.folder.set(str(p))
                return

    def pick_folder(self):
        self.pick_dir(self.folder)

    def pick_dir(self, var):
        d = filedialog.askdirectory(initialdir=var.get() or None)
        if d:
            var.set(os.path.normpath(d))

    def pick_file(self, var, types):
        f = filedialog.askopenfilename(initialdir=os.path.dirname(var.get()) or None, filetypes=types)
        if f:
            var.set(os.path.normpath(f))

    def write(self, s):
        self.log.configure(state="normal")
        self.log.insert("end", s)
        self.log.see("end")
        self.log.configure(state="disabled")

    # ---------------------------------------------------------------- run
    def argv(self):
        if not self.folder.get():
            raise tool.ToolError("Choose your MO2 folder or Skyrim Data folder.")
        if not self.out.get():
            raise tool.ToolError("Choose an output folder.")
        a = [self.mode.get(), "--out", self.out.get()]
        if self.source.get() == "mo2":
            a += ["--mo2", self.folder.get()]
            if self.profile.get():
                a += ["--profile", self.profile.get()]
        else:
            a += ["--data", self.folder.get()]
        for e in filter(None, (x.strip() for x in self.exclude.get().split(";"))):
            a += ["--exclude", e]
        if self.pynifly.get():
            a += ["--pynifly", self.pynifly.get()]
        if self.bsarch.get():
            a += ["--bsarch", self.bsarch.get()]
        if self.lip_tune.get():
            a.append("--lip-tune")
        a += ["--deepfit", self.deepfit.get()]
        if self.vanilla.get() and self.mode.get() != "smp":
            a.append("--vanilla")
        if self.dry_run.get():
            a.append("--dry-run")
        return a

    def start(self):
        try:
            argv = self.argv()
        except tool.ToolError as e:
            messagebox.showwarning(APP, str(e))
            return
        self.save_settings()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.running = True
        self.report = None
        self.run_btn.configure(state="disabled")
        self.report_btn.configure(state="disabled")
        self.bar.start(12)
        threading.Thread(target=self.worker, args=(argv,), daemon=True).start()

    def worker(self, argv):
        old = sys.stdout, sys.stderr
        sys.stdout = sys.stderr = QueueWriter(self.q)
        try:
            tool.main(argv)
            self.q.put(("done", None))
        except tool.MissingRequirement as e:
            self.q.put(("missing", str(e)))
        except tool.GeneratedOutputEnabled as e:
            self.q.put(("blocked", str(e)))
        except (tool.ToolError, SystemExit) as e:
            self.q.put(("error", str(e)))
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.q.put(("error", f"{type(e).__name__}: {e}"))
        finally:
            sys.stdout, sys.stderr = old

    def poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self.write(val)
                    m = re.search(r"report: (.+\.csv)", val)
                    if m:
                        self.report = m.group(1).strip()
                else:
                    self.finished(kind, val)
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def finished(self, kind, msg):
        self.running = False
        self.bar.stop()
        self.run_btn.configure(state="normal")
        if self.report:
            self.report_btn.configure(state="normal")
        if kind == "done":
            self.write("\nFinished.\n")
        elif kind == "blocked":
            self.write(f"\nSTOPPED: {msg}\n")
            self.close_only(msg)
        elif kind == "missing":
            self.write(f"\nERROR: {msg}\n")
            url = re.search(r"https?://\S+", msg)
            if url and messagebox.askyesno(APP, msg + "\n\nOpen the download page now?", icon="warning"):
                webbrowser.open(url.group(0))
        else:
            self.write(f"\nERROR: {msg}\n")
            messagebox.showerror(APP, msg)

    def close_only(self, msg):
        """Modal notice whose only way out is closing the app."""
        d = tk.Toplevel(self)
        d.title(APP)
        d.resizable(False, False)
        d.transient(self)
        f = ttk.Frame(d, padding=16)
        f.pack(fill="both", expand=True)
        ttk.Label(f, image="::tk::icons::warning").grid(row=0, column=0, sticky="n", padx=(0, 12))
        ttk.Label(f, text=msg, wraplength=420, justify="left").grid(row=0, column=1, sticky="w")
        ttk.Button(f, text="Close", command=self.quit_now).grid(row=1, column=0, columnspan=2, pady=(16, 0))
        d.protocol("WM_DELETE_WINDOW", self.quit_now)
        d.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - d.winfo_reqwidth()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - d.winfo_reqheight()) // 3
        d.geometry(f"+{x}+{y}")
        d.grab_set()
        d.focus_set()

    def quit_now(self):
        self.save_settings()
        self.destroy()
        os._exit(0)

    def open_report(self):
        if self.report and os.path.exists(self.report):
            os.startfile(self.report)

    def open_out(self):
        if os.path.isdir(self.out.get()):
            os.startfile(self.out.get())

    # ---------------------------------------------------------------- settings
    def load_settings(self):
        try:
            return json.loads(SETTINGS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save_settings(self):
        s = {k: getattr(self, k).get() for k in
             ("mode", "source", "folder", "profile", "out", "exclude", "pynifly", "bsarch", "lip_tune", "deepfit", "vanilla",
              "dry_run")}
        try:
            SETTINGS.write_text(json.dumps(s, indent=1), encoding="utf-8")
        except OSError:
            pass

    def close(self):
        if self.running and not messagebox.askyesno(APP, "A run is in progress. Quit anyway?"):
            return
        self.save_settings()
        self.destroy()
        os._exit(0)


def cli(argv):
    """`HPH SMP Head Tool.exe both --mo2 ... --out ...` runs without the window; the exe has
    no console, so output goes to hph_smp_tool.log in %TEMP%."""
    log = None
    if sys.stdout is None:
        log = open(Path(os.environ.get("TEMP", ".")) / "hph_smp_tool.log", "w", encoding="utf-8")
        sys.stdout = sys.stderr = log
    try:
        tool.main(argv)
        return 0
    except tool.ToolError as e:
        print(f"ERROR: {e}")
        return 1
    finally:
        if log:
            log.close()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if len(sys.argv) > 1:
        sys.exit(cli(sys.argv[1:]))
    App().mainloop()
