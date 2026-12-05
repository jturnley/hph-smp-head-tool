"""The main window: Setup, Women, Men and Run pages behind a sidebar."""
import json
import os
import sys
import webbrowser
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSpinBox, QStackedWidget,
                               QVBoxLayout, QWidget)

import detect
import hph_smp_tool as tool
from i18n import tr

from . import theme
from .widgets import Banner, Card, OptionRow, PathField, StatusRow, field_row, label
from .worker import BLOCKED, DONE, MISSING, Worker

APP = "HPH SMP Head Tool"
SETTINGS = Path(os.environ.get("APPDATA", Path.home())) / "hph_smp_tool.json"
README = "https://github.com/jturnley/hph-smp-head-tool#readme"


class DetectThread(QThread):
    done = Signal(object, int)

    def __init__(self, src, serial):
        super().__init__()
        self.src, self.serial = src, serial

    def run(self):
        self.done.emit(detect.detect(**self.src), self.serial)


class Page(QScrollArea):
    """A scrolling page with a title, a subtitle and a column of cards."""

    def __init__(self, title, subtitle):
        super().__init__()
        self.setWidgetResizable(True)
        inner = QWidget()
        inner.setObjectName("content")
        self.setWidget(inner)
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(36, 28, 36, 28)
        self.lay.setSpacing(16)
        self.lay.addWidget(label(title, name="pageTitle"))
        self.lay.addWidget(label(subtitle, name="pageSubtitle"))
        self.lay.addSpacing(4)

    def add(self, w):
        self.lay.addWidget(w)
        return w

    def finish(self):
        self.lay.addStretch(1)


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP)
        self.resize(1060, 760)
        self.setMinimumSize(880, 600)
        self.s = self.load_settings()
        self.found = None
        self.detect_serial = 0
        self.detectors = set()      # running checks; a QThread must outlive its run, so each is kept until it ends
        self.worker = None
        self.reports = []
        self.ran_jobs = []
        self.failed = False

        root = QWidget()
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self.build_sidebar())
        self.stack = QStackedWidget()
        h.addWidget(self.stack, 1)
        for page in (self.build_setup(), self.build_women(), self.build_men(), self.build_run()):
            self.stack.addWidget(page)
        self.go(0)
        self.restore()
        self.wire()
        QTimer.singleShot(50, self.redetect)

    # ================================================================ layout
    def build_sidebar(self):
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(230)
        v = QVBoxLayout(side)
        v.setContentsMargins(16, 22, 16, 18)
        v.setSpacing(4)
        v.addWidget(label(APP, name="appName"))
        v.addWidget(label(tr("Version {version}").format(version=tool.__version__), name="appVersion"))
        v.addSpacing(22)
        self.nav = QButtonGroup(self)
        names = [tr("Setup"), tr("Women's heads"), tr("Men's heads"), tr("Run")]
        for i, n in enumerate(names):
            b = QPushButton(n)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.nav.addButton(b, i)
            v.addWidget(b)
        self.nav.idClicked.connect(self.go)
        v.addStretch(1)
        help_btn = QPushButton(tr("Read the guide"))
        help_btn.setObjectName("link")
        help_btn.setCursor(Qt.PointingHandCursor)
        help_btn.clicked.connect(lambda: webbrowser.open(README))
        v.addWidget(help_btn, 0, Qt.AlignLeft)
        v.addWidget(label(tr("Free software under the GNU GPL, version 3."), muted=True))
        return side

    def go(self, i):
        self.stack.setCurrentIndex(i)
        self.nav.button(i).setChecked(True)
        if i == 3:
            self.update_summary()

    def build_setup(self):
        p = Page(tr("Setup"), tr("Point the tool at your game. It reads your load order and never changes an "
                                 "existing file; everything it makes goes into new output mods."))
        self.block = Banner("bad")
        self.block.title.setText(tr("Generated output is enabled"))
        self.block.add_button(tr("Check again"), self.redetect)
        self.block.add_button(tr("Close the tool"), self.close)
        self.block.hide()
        p.add(self.block)

        game = p.add(Card(tr("Your game")))
        seg = QWidget()
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        self.src_mo2 = QPushButton(tr("Mod Organizer 2"))
        self.src_mo2.setObjectName("segmentLeft")
        self.src_data = QPushButton(tr("Vortex or a Data folder"))
        self.src_data.setObjectName("segmentRight")
        self.src_group = QButtonGroup(self)
        for b in (self.src_mo2, self.src_data):
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.src_group.addButton(b)
            sl.addWidget(b)
        sl.addStretch(1)
        game.add(seg)
        self.folder = PathField()
        self.folder_row = game.add(field_row(tr("MO2 folder"), self.folder,
                                             tr("The folder that holds ModOrganizer.ini.")))
        self.profile = QComboBox()
        self.profile.setEditable(False)
        self.profile_row = game.add(field_row(tr("Profile"), self.profile))

        req = p.add(Card(tr("What's installed"), tr("Found in your load order. Physics and DeepFit options turn on "
                                                     "by themselves when their mods are installed.")))
        self.status = {}
        for key, (name, url) in detect.MODS.items():
            self.status[key] = req.add(StatusRow(name, url))
        self.detect_note = req.add(label("", muted=True))
        recheck = QPushButton(tr("Check again"))
        recheck.clicked.connect(self.redetect)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(recheck)
        req.lay.addLayout(row)

        out = p.add(Card(tr("Output mods"), tr("Each run replaces these folders. Install or enable them in your mod "
                                               "manager afterwards.")))
        self.women_out = PathField()
        out.add(field_row(tr("Women's heads"), self.women_out))
        self.men_out = PathField()
        out.add(field_row(tr("Men's heads"), self.men_out))

        adv = p.add(Card(tr("Advanced")))
        self.exclude = PathField()
        self.exclude.layout().itemAt(1).widget().hide()          # a text box, no Browse button
        adv.add(field_row(tr("Ignore mods whose names start with"), self.exclude,
                          tr("Separate several with ;")))
        self.pynifly = PathField(tr("The copy that comes with this tool"))
        adv.add(field_row(tr("PyNifly folder"), self.pynifly,
                          tr("Only to use another PyNifly: its io_scene_nifly folder.")))
        self.bsarch = PathField(tr("Not needed"), file_filter="BSArch (*.exe)")
        adv.add(field_row(tr("BSArch.exe"), self.bsarch,
                          tr("Reads compressed archives if the built-in reader can't.")))
        self.workers = QSpinBox()
        self.workers.setRange(1, max(1, os.cpu_count() or 4))
        self.workers.setFixedWidth(110)
        adv.add(field_row(tr("Worker processes"), self.workers))
        p.finish()
        return p

    def build_women(self):
        p = Page(tr("Women's heads"), tr("NPCs whose FaceGen heads are built on High Poly Head's female head."))
        self.w_on = OptionRow(tr("Process women's heads"), tr("Turn off to leave women's heads as they are."))
        top = p.add(Card())
        top.add(self.w_on)
        c = p.add(Card(tr("What to do")))
        self.w_convert = c.add(OptionRow(
            tr("Convert to High Poly Head+"),
            tr("Rebuilds each head on HPH+, carrying the NPC's sculpt over, and switches their head parts.")))
        self.w_vanilla = c.add(OptionRow(
            tr("Include NPCs on the game's own female head"),
            tr("Converts vanilla-head NPCs too (human, elf and orc races) through small override plugins.")))
        self.w_smp = c.add(OptionRow(
            tr("Add SMP physics"),
            tr("[Predator]'s HP_Head physics for lips, cheeks, nose and throat.")))
        self.w_cotr = c.add(OptionRow(
            tr("Physics for heads on other layouts"),
            tr("Female heads on COtR and similar layouts get physics on their own mesh.")))
        self.w_lip = c.add(OptionRow(
            tr("Contact lip physics (experimental)"),
            tr("Retunes the lips to follow contact. Off keeps [Predator]'s own lip physics.")))
        df = c.add(QWidget())
        dl = QHBoxLayout(df)
        dl.setContentsMargins(56, 4, 0, 4)
        dl.setSpacing(10)
        self.df_label = label(tr("DeepFit moves the mouth bones"), name="rowTitle", wrap=False)
        dl.addWidget(self.df_label)
        self.deepfit = QComboBox()
        for code, text in (("auto", tr("When it fits women's mouths")), ("on", tr("Always")), ("off", tr("Never"))):
            self.deepfit.addItem(text, code)
        dl.addWidget(self.deepfit)
        dl.addStretch(1)
        self.df_note = c.add(label("", muted=True))
        self.df_note.setContentsMargins(56, 0, 0, 0)

        more = p.add(Card(tr("After installing a mouth morph mod"),
                          tr("DeepFit's or PPA's mouth morphs installed after the last run can be added to the HPH+ "
                             "heads already made, without rebuilding them.")))
        self.morphs_btn = QPushButton(tr("Update morph extensions only"))
        self.morphs_btn.clicked.connect(self.run_morphs)
        r = QHBoxLayout()
        r.addWidget(self.morphs_btn)
        r.addStretch(1)
        more.lay.addLayout(r)
        p.finish()
        return p

    def build_men(self):
        p = Page(tr("Men's heads"), tr("A male High Poly Head+ is built on your PC from your High Poly Head and "
                                       "High Poly Head+ installs, then offered for male characters in RaceMenu."))
        self.m_on = OptionRow(tr("Process men's heads"),
                              tr("Builds the male HPH+ head, its expressions and its RaceMenu entry."))
        top = p.add(Card())
        top.add(self.m_on)
        c = p.add(Card(tr("NPCs")))
        self.m_npcs = c.add(OptionRow(
            tr("Convert male NPC heads"),
            tr("NPCs on High Poly Head's male head get the male HPH+ head, sculpt carried over.")))
        self.m_vanilla = c.add(OptionRow(
            tr("Include NPCs on the game's own male head"),
            tr("Converts vanilla-head NPCs too, through small override plugins.")))
        self.m_smp = c.add(OptionRow(
            tr("Add SMP physics"),
            tr("[Predator]'s lip, cheek, nose and throat bones, placed on the male face, with their own config.")))
        self.m_df_note = c.add(label("", muted=True))
        p.finish()
        return p

    def build_run(self):
        p = Page(tr("Run"), tr("Check what will happen, then start. A full run takes a few minutes."))
        self.summary_card = p.add(Card(tr("This run")))
        self.summary = self.summary_card.add(label(""))
        self.dry = self.summary_card.add(OptionRow(tr("Dry run"), tr("Only report what would change; write nothing.")))
        bar = QHBoxLayout()
        self.run_btn = QPushButton(tr("Start"))
        self.run_btn.setObjectName("primary")
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.clicked.connect(self.start)
        bar.addWidget(self.run_btn)
        self.why_not = label("", muted=True)
        bar.addWidget(self.why_not, 1)
        self.summary_card.lay.addLayout(bar)

        prog = p.add(Card(tr("Progress")))
        self.stage = prog.add(label(tr("Not started."), muted=True))
        self.bar = prog.add(QProgressBar())
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        self.log = QPlainTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(220)
        self.log.setMaximumBlockCount(20000)
        prog.add(self.log)

        self.result = p.add(Banner("info"))
        self.result.hide()
        self.open_w = self.result.add_button(tr("Open women's output"), lambda: self.open_folder(self.women_out.text()))
        self.open_m = self.result.add_button(tr("Open men's output"), lambda: self.open_folder(self.men_out.text()))
        self.open_r = self.result.add_button(tr("Open report"), self.open_report)
        p.finish()
        return p

    # ================================================================ state
    def wire(self):
        self.src_group.buttonClicked.connect(lambda _: self.source_changed())
        self.folder.changed.connect(lambda _: self.source_changed())
        self.profile.currentIndexChanged.connect(lambda _: self.redetect())
        for row in (self.w_on, self.w_convert, self.w_smp, self.m_on, self.m_npcs):
            row.toggled.connect(lambda _: self.refresh_options())
        for w in (self.women_out, self.men_out):
            w.changed.connect(lambda _: self.update_summary())

    def is_mo2(self):
        return self.src_mo2.isChecked()

    def source(self):
        f = self.folder.text()
        return {"mo2": f, "profile": self.profile.currentText() or None} if self.is_mo2() else {"data": f}

    def source_changed(self):
        mo2 = self.is_mo2()
        self.folder_row.layout().itemAt(0).widget().setText(tr("MO2 folder") if mo2 else tr("Skyrim Data folder"))
        self.folder_row.layout().itemAt(2).widget().setText(
            tr("The folder that holds ModOrganizer.ini.") if mo2 else tr("The game's Data folder, which holds "
                                                                          "Skyrim.esm."))
        self.profile_row.setVisible(mo2)
        self.fill_profiles()
        self.redetect()

    def fill_profiles(self, keep=None):
        keep = keep or self.profile.currentText()
        self.profile.blockSignals(True)
        self.profile.clear()
        p = Path(self.folder.text()) / "profiles"
        if self.is_mo2() and p.is_dir():
            names = sorted(d.name for d in p.iterdir() if (d / "modlist.txt").exists())
            self.profile.addItems(names)
            if keep in names:
                self.profile.setCurrentText(keep)
            else:
                sel = self.selected_profile()
                if sel in names:
                    self.profile.setCurrentText(sel)
        self.profile.blockSignals(False)

    def selected_profile(self):
        ini = Path(self.folder.text()) / "ModOrganizer.ini"
        try:
            for line in ini.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("selected_profile="):
                    v = line.split("=", 1)[1].strip()
                    return v[len("@ByteArray("):-1] if v.startswith("@ByteArray(") else v
        except OSError:
            pass
        return None

    def redetect(self):
        self.found = None
        self.detect_serial += 1
        for row in self.status.values():
            row.set("optional", tr("Checking…"))
        if not self.folder.text():
            self.detect_note.setText(tr("Choose your MO2 folder or Data folder first."))
            self.refresh_options()
            return
        self.detect_note.setText("")
        t = DetectThread(self.source(), self.detect_serial)
        t.done.connect(self.detected)
        self.detectors.add(t)
        t.finished.connect(lambda t=t: self.detectors.discard(t))
        t.start()

    def detected(self, f, serial):
        if serial != self.detect_serial:
            return                              # an older check finished after a newer one started
        self.found = f
        if f.error:
            for row in self.status.values():
                row.set("optional", "")
            self.detect_note.setText(tr("This setup couldn't be read: {error}").format(error=f.error))
            self.refresh_options()
            return
        x = f.found
        need = lambda k: ("ok", tr("Installed.")) if x[k] else ("missing", tr("Required, and not found."))
        self.status["hph"].set(*need("hph"))
        self.status["hphp"].set(*need("hphp"))
        self.status["racemenu"].set(*(("ok", tr("Installed.")) if x["racemenu"] else
                                      ("warn", tr("Not found. RaceMenu is needed to choose the male head."))))
        self.status["efm"].set(*(("ok", tr("Installed.")) if x["efm"] else
                                 ("warn", tr("Not active. HPH+'s expressions are made for it."))))
        self.status["predator"].set(*(("ok", tr("Installed: physics can be added.")) if x["predator"] else
                                      ("optional", tr("Not installed, so the physics options are off. "
                                                      "LoversLab, an adult site."))))
        if x["smp"]:
            self.status["smp"].set("ok", tr("Installed."))
        elif x["predator"]:
            self.status["smp"].set("warn", tr("Not found. SMP physics needs it in the game."))
        else:
            self.status["smp"].set("optional", tr("Not installed. Only needed for physics."))
        if f.deepfit == "all":
            self.status["deepfit"].set("ok", tr("Installed. It moves women's and men's mouths."))
        elif f.deepfit == "men":
            self.status["deepfit"].set("ok", tr("Installed. It moves men's mouths only (MalesOnly = 1)."))
        else:
            self.status["deepfit"].set("optional", tr("Not installed."))
        if f.mods_dir:
            if not self.women_out.text():
                self.women_out.setText(str(Path(f.mods_dir) / tool.OUTPUT_MOD))
            if not self.men_out.text():
                self.men_out.setText(str(Path(f.mods_dir) / tool.MALE_OUTPUT_MOD))
        if f.blocked:
            self.block.text.setText(f.blocked)
            self.block.show()
        else:
            self.block.hide()
        self.refresh_options()

    def refresh_options(self):
        f = self.found
        x = f.found if f and not f.error else {}
        physics = bool(x.get("predator"))
        no_phys = tr("Needs [Predator] High Poly Head SMP - Lips and Throat, which isn't installed.")
        w = self.w_on.isChecked()
        for row in (self.w_convert, self.w_smp):
            row.setEnabled(w)
        if x:                     # until the check finishes, leave the switches as they were saved
            self.w_smp.set_available(physics, "" if physics else no_phys)
        conv = w and self.w_convert.isChecked()
        smp = w and self.w_smp.isChecked()
        self.w_vanilla.setEnabled(conv)
        self.w_cotr.setEnabled(smp)
        self.w_lip.setEnabled(smp)
        self.df_label.setEnabled(smp)
        self.deepfit.setEnabled(smp)
        if f and f.deepfit == "all":
            self.df_note.setText(tr("DeepFit is installed and fits women's mouths too, so by default it moves their "
                                    "lips, throat and cheeks instead of physics."))
        elif f and f.deepfit == "men":
            self.df_note.setText(tr("DeepFit is installed but fits men's mouths only, so women's heads keep their "
                                    "lip physics."))
        else:
            self.df_note.setText(tr("DeepFit isn't installed."))
        m = self.m_on.isChecked()
        self.m_npcs.setEnabled(m)
        npcs = m and self.m_npcs.isChecked()
        self.m_vanilla.setEnabled(npcs)
        self.m_smp.setEnabled(npcs)
        if x:
            self.m_smp.set_available(physics, "" if physics else no_phys)
        self.m_df_note.setText(tr("DeepFit is installed, so it moves the 13 mouth bones on men's heads instead of "
                                  "physics.") if f and f.deepfit else "")
        self.m_df_note.setVisible(bool(f and f.deepfit))
        self.update_summary()

    # ================================================================ run
    def jobs(self, dry):
        """[(kind, argv)] for the chosen options, or raises ValueError with a sentence for the user."""
        folder = self.folder.text()
        if not folder:
            raise ValueError(tr("Choose your MO2 folder or Data folder on the Setup page."))
        src = (["--mo2", folder] + (["--profile", self.profile.currentText()] if self.profile.currentText() else [])
               if self.is_mo2() else ["--data", folder])
        common = []
        for e in filter(None, (x.strip() for x in self.exclude.text().split(";"))):
            common += ["--exclude", e]
        if self.pynifly.text():
            common += ["--pynifly", self.pynifly.text()]
        common += ["--workers", str(self.workers.value())]
        jobs = []
        women = self.w_on.isChecked() and (self.w_convert.isChecked() or self.w_smp.isChecked())
        men = self.m_on.isChecked()
        if not women and not men:
            raise ValueError(tr("Nothing is selected: turn on women's or men's heads."))
        f = self.found
        if f is None:
            raise ValueError(tr("Still checking your setup."))
        if f.error:
            raise ValueError(tr("This setup couldn't be read. Check the folder on the Setup page."))
        if f.blocked:
            raise ValueError(tr("Disable the generated output listed on the Setup page first."))
        if not (f.found["hph"] and f.found["hphp"]):
            raise ValueError(tr("High Poly Head and High Poly Head+ are both required. See the Setup page."))
        if women:
            if not self.women_out.text():
                raise ValueError(tr("Choose a folder for the women's output mod on the Setup page."))
            mode = ("both" if self.w_smp.isChecked() else "hphp") if self.w_convert.isChecked() else "smp"
            a = [mode, *src, "--out", self.women_out.text(), *common]
            if self.bsarch.text():
                a += ["--bsarch", self.bsarch.text()]
            if self.w_smp.isChecked():
                if self.w_lip.isChecked():
                    a.append("--lip-tune")
                if not self.w_cotr.isChecked():
                    a.append("--no-cotr")
                a += ["--deepfit", self.deepfit.currentData()]
            if self.w_convert.isChecked() and self.w_vanilla.isChecked():
                a.append("--vanilla")
            if dry:
                a.append("--dry-run")
            jobs.append(("women", a))
        if men:
            if not self.men_out.text():
                raise ValueError(tr("Choose a folder for the men's output mod on the Setup page."))
            a = [*src, "--out", self.men_out.text(), *common]
            if self.m_npcs.isChecked():
                a.append("--facegen")
                if self.m_vanilla.isChecked():
                    a.append("--vanilla")
                if self.m_smp.isChecked():
                    a.append("--smp")
            if dry:
                a.append("--dry-run")
            jobs.append(("men", a))
        if women and men and Path(self.women_out.text()).resolve() == Path(self.men_out.text()).resolve():
            raise ValueError(tr("The women's and men's output mods need different folders."))
        return jobs

    def update_summary(self):
        if not hasattr(self, "summary"):
            return
        lines = []
        if self.w_on.isChecked() and (self.w_convert.isChecked() or self.w_smp.isChecked()):
            if self.w_convert.isChecked() and self.w_smp.isChecked():
                lines.append(tr("Women's heads: convert to High Poly Head+ and add SMP physics."))
            elif self.w_convert.isChecked():
                lines.append(tr("Women's heads: convert to High Poly Head+, without physics."))
            else:
                lines.append(tr("Women's heads: add SMP physics, keeping High Poly Head."))
            if self.w_convert.isChecked() and self.w_vanilla.isChecked():
                lines.append(tr("Women on the game's own head are included."))
        if self.m_on.isChecked():
            lines.append(tr("Men: build the male High Poly Head+ for RaceMenu."))
            if self.m_npcs.isChecked():
                lines.append(tr("Men's NPC heads: convert to the male head, with SMP physics.") if self.m_smp.isChecked()
                             else tr("Men's NPC heads: convert to the male head, without physics."))
                if self.m_vanilla.isChecked():
                    lines.append(tr("Men on the game's own head are included."))
        self.summary.setText("\n".join("•  " + l for l in lines) if lines else tr("Nothing is selected."))
        try:
            self.jobs(False)
            why = ""
        except ValueError as e:
            why = str(e)
        busy = bool(self.worker and self.worker.isRunning())
        self.run_btn.setEnabled(not why and not busy)
        self.why_not.setText(why)
        self.morphs_btn.setEnabled(not busy and bool(self.found and not self.found.error and self.women_out.text()))

    def start(self, jobs=None):
        try:
            jobs = jobs or self.jobs(self.dry.isChecked())
        except ValueError as e:
            QMessageBox.warning(self, APP, str(e))
            return
        self.save_settings()
        self.go(3)
        self.log.clear()
        self.result.hide()
        self.reports = []
        self.ran_jobs = [k for k, _ in jobs]
        self.bar.setRange(0, 0)
        self.worker = Worker(jobs)
        self.worker.log.connect(self.append_log)
        self.worker.job.connect(self.job_started)
        self.worker.ended.connect(self.job_ended)
        self.worker.report.connect(self.reports.append)
        self.worker.finished.connect(self.all_done)
        self.worker.start()
        self.update_summary()

    def run_morphs(self):
        """--morphs-only on the women's output; PGPatcher's output may stay enabled for this."""
        folder = self.folder.text()
        src = (["--mo2", folder] + (["--profile", self.profile.currentText()] if self.profile.currentText() else [])
               if self.is_mo2() else ["--data", folder])
        a = ["both", *src, "--out", self.women_out.text(), "--morphs-only"]
        if self.pynifly.text():
            a += ["--pynifly", self.pynifly.text()]
        self.start([("morphs", a)])

    def job_text(self, kind):
        return {"women": tr("Working on women's heads…"), "men": tr("Building the male head and converting men's "
                                                                     "heads…"),
                "morphs": tr("Updating morph extensions…")}[kind]

    def job_started(self, i, kind):
        n = len(self.ran_jobs)
        self.stage.setText(tr("Step {step} of {count}: {what}").format(step=i + 1, count=n, what=self.job_text(kind))
                           if n > 1 else self.job_text(kind))

    def append_log(self, text, _err):
        self.log.moveCursor(QTextCursor.End)
        self.log.insertPlainText(text)
        self.log.moveCursor(QTextCursor.End)

    def job_ended(self, i, kind, code, msg):
        if code == DONE:
            return
        self.append_log("\n" + msg + "\n", True)
        if code == MISSING:
            import re
            url = re.search(r"https?://\S+", msg)
            if url and QMessageBox.warning(self, APP, msg + "\n\n" + tr("Open the download page now?"),
                                           QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
                webbrowser.open(url.group(0))
        elif code == BLOCKED:
            self.block.text.setText(msg)
            self.block.show()
            QMessageBox.warning(self, APP, msg)
        else:
            QMessageBox.critical(self, APP, msg or tr("The run stopped with an error; the log has the details."))
        self.failed = True

    def all_done(self):
        self.bar.setRange(0, 1)
        failed = getattr(self, "failed", False)
        self.failed = False
        self.bar.setValue(0 if failed else 1)
        dry = self.dry.isChecked()
        if failed:
            self.stage.setText(tr("Stopped with an error."))
            self.update_summary()
            return
        self.stage.setText(tr("Finished."))
        notes = []
        if dry:
            notes.append(tr("This was a dry run, so nothing was written."))
        elif "morphs" in self.ran_jobs:
            notes.append(tr("The morph extensions of the women's HPH+ heads were updated."))
        else:
            notes.append(tr("Install or enable the output mods in your mod manager, below High Poly Head and your NPC "
                            "mods, so their heads win."))
            if "men" in self.ran_jobs:
                notes.append(tr("Enable HPHP Male.esp, and every 'HPHP Male Heads' plugin if there are any, after "
                                "every other plugin."))
            notes.append(tr("Then run PGPatcher again, so it patches the new heads."))
        self.result.title.setText(tr("Done"))
        self.result.text.setText("\n".join(notes))
        self.open_w.setVisible("women" in self.ran_jobs or "morphs" in self.ran_jobs)
        self.open_m.setVisible("men" in self.ran_jobs)
        self.open_r.setVisible(bool(self.reports))
        self.result.show()
        self.update_summary()

    def open_folder(self, path):
        if path and os.path.isdir(path):
            os.startfile(path)

    def open_report(self):
        for r in reversed(self.reports):
            if os.path.exists(r):
                os.startfile(r)
                return

    # ================================================================ settings
    def restore(self):
        s = self.s
        (self.src_mo2 if s.get("source", "mo2") == "mo2" else self.src_data).setChecked(True)
        folder = s.get("folder") or self.guess_folder()
        if folder:
            if self.guessed_source:
                (self.src_mo2 if self.guessed_source == "mo2" else self.src_data).setChecked(True)
            self.folder.setText(folder)
        self.source_changed_quiet()
        self.fill_profiles(s.get("profile"))
        self.women_out.setText(s.get("women_out", s.get("out", "")))
        self.men_out.setText(s.get("men_out", ""))
        self.exclude.setText(s.get("exclude", ""))
        self.pynifly.setText(s.get("pynifly", ""))
        self.bsarch.setText(s.get("bsarch", ""))
        self.workers.setValue(int(s.get("workers", max(1, min(16, (os.cpu_count() or 4) - 2)))))
        old_mode = s.get("mode", "both")
        self.w_on.setChecked(s.get("women_on", True))
        self.w_convert.setChecked(s.get("w_convert", old_mode in ("hphp", "both")))
        self.w_smp.setChecked(s.get("w_smp", old_mode in ("smp", "both")))
        self.w_vanilla.setChecked(s.get("w_vanilla", s.get("vanilla", False)))
        self.w_cotr.setChecked(s.get("w_cotr", True))
        self.w_lip.setChecked(s.get("w_lip", s.get("lip_tune", False)))
        i = self.deepfit.findData(s.get("deepfit", "auto"))
        self.deepfit.setCurrentIndex(max(0, i))
        self.m_on.setChecked(s.get("men_on", True))
        self.m_npcs.setChecked(s.get("m_npcs", True))
        self.m_vanilla.setChecked(s.get("m_vanilla", False))
        self.m_smp.setChecked(s.get("m_smp", True))
        self.dry.setChecked(s.get("dry_run", False))
        self.refresh_options()

    guessed_source = None

    def guess_folder(self):
        """Installed as a mod, the exe sits in <MO2>\\mods\\<mod>\\... (portable MO2) or in Skyrim's Data folder
        (Vortex): walk up from it to find which."""
        here = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
        for p in [here, *here.parents]:
            if (p / "ModOrganizer.ini").exists():
                self.guessed_source = "mo2"
                return str(p)
            if p.name.lower() == "data" and (p / "Skyrim.esm").exists():
                self.guessed_source = "data"
                return str(p)
        return None

    def source_changed_quiet(self):
        mo2 = self.is_mo2()
        self.folder_row.layout().itemAt(0).widget().setText(tr("MO2 folder") if mo2 else tr("Skyrim Data folder"))
        self.profile_row.setVisible(mo2)

    def load_settings(self):
        try:
            return json.loads(SETTINGS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save_settings(self):
        s = {"source": "mo2" if self.is_mo2() else "data", "folder": self.folder.text(),
             "profile": self.profile.currentText(), "women_out": self.women_out.text(),
             "men_out": self.men_out.text(), "exclude": self.exclude.text(), "pynifly": self.pynifly.text(),
             "bsarch": self.bsarch.text(), "workers": self.workers.value(), "women_on": self.w_on.isChecked(),
             "w_convert": self.w_convert.isChecked(), "w_smp": self.w_smp.isChecked(),
             "w_vanilla": self.w_vanilla.isChecked(), "w_cotr": self.w_cotr.isChecked(),
             "w_lip": self.w_lip.isChecked(), "deepfit": self.deepfit.currentData(),
             "men_on": self.m_on.isChecked(), "m_npcs": self.m_npcs.isChecked(),
             "m_vanilla": self.m_vanilla.isChecked(), "m_smp": self.m_smp.isChecked(),
             "dry_run": self.dry.isChecked()}
        try:
            SETTINGS.write_text(json.dumps(s, indent=1), encoding="utf-8")
        except OSError:
            pass

    def closeEvent(self, e):
        if self.worker and self.worker.isRunning():
            if QMessageBox.question(self, APP, tr("A run is in progress. Quit anyway?")) != QMessageBox.Yes:
                e.ignore()
                return
        self.save_settings()
        e.accept()
        os._exit(0)         # also ends the worker processes of a run in progress
