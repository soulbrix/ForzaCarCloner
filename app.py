# app.py
from __future__ import annotations

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from pathlib import Path
from datetime import datetime
import shutil
import re
import sys
import random

from cloner_engine import (
    ENGINE_VERSION,
    list_cars,
    suggest_next_car_id,
    clone_car_between,
    delete_car,
    get_car_ids_by_year,
    get_cloned_car_ids,
    get_quick_tweaks,
    apply_quick_tweaks,
    integrity_check,
    # Engines
    list_engines_across_sources,
    list_engine_medianames_across_sources,
    set_stock_engine,
    suggest_next_engine_id,
    clone_engine_to_main,
    get_engine_editor_options,
    get_engine_fields,
    update_engine_fields,
    # Car lookup dropdowns
    get_car_editor_options,
)

from constructor_engine import (
    CONSTRUCTOR_VERSION,
    list_supported_subsystems,
    apply_subsystem_from_donor,
    apply_spicy_camber,
)

APP_VERSION = "v0.13.0"

BACKUP_PATTERN = re.compile(r"gamedb_backup_\d{8}_\d{6}\.slt$", re.IGNORECASE)

PALETTE = [
    "#E6F7FF", "#E8F5E9", "#FFF3E0", "#F3E5F5", "#FCE4EC",
    "#E3F2FD", "#E0F2F1", "#FFFDE7", "#FBE9E7", "#F1F8E9",
    "#E8EAF6", "#F9FBE7",
]


def get_app_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "executable"):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def ensure_changelog(app_dir: Path) -> Path:
    changelog_path = app_dir / "CHANGELOG.txt"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    header = (
        "Forza Car Cloner — CHANGELOG\n"
        "=============================\n\n"
        "Format: YYYY-MM-DD HH:MM:SS — vX.Y.Z\n\n"
    )

    entry = (
        f"{now} — {APP_VERSION}\n"
        f"- Added Constructor tab (separate from cloning workflow).\n"
        f"- Donor-based subsystem apply (Level 0–3) for supported upgrade tables.\n"
        f"- Spicy camber button (stock spring/damper row) for stance builds.\n"
        f"- Engine: {ENGINE_VERSION} | Constructor: {CONSTRUCTOR_VERSION}\n\n"
    )

    if not changelog_path.exists():
        changelog_path.write_text(header + entry, encoding="utf-8")
        return changelog_path

    existing = changelog_path.read_text(encoding="utf-8", errors="ignore")
    if f"— {APP_VERSION}\n" in existing:
        return changelog_path

    if "Forza Car Cloner — CHANGELOG" not in existing:
        existing = header + "\n" + existing

    changelog_path.write_text(existing + "\n" + entry, encoding="utf-8")
    return changelog_path


def preset_changes(name: str, current: dict[str, float | int]) -> dict[str, float | int]:
    ch: dict[str, float | int] = {}
    f_rh = float(current.get("Data_CarBody.ModelFrontStockRideHeight", 0) or 0)
    b_rh = float(current.get("Data_CarBody.ModelBackStockRideHeight", 0) or 0)
    f_to = float(current.get("Data_CarBody.ModelFrontTrackOuter", 0) or 0)
    b_to = float(current.get("Data_CarBody.ModelBackTrackOuter", 0) or 0)

    if name == "Stock+":
        return {}
    if name == "Track (Lower + Wider)":
        if f_rh: ch["Data_CarBody.ModelFrontStockRideHeight"] = f_rh - 0.03
        if b_rh: ch["Data_CarBody.ModelBackStockRideHeight"] = b_rh - 0.03
        if f_to: ch["Data_CarBody.ModelFrontTrackOuter"] = f_to + 0.02
        if b_to: ch["Data_CarBody.ModelBackTrackOuter"] = b_to + 0.02
        return ch
    if name == "Drift (Wider rear)":
        if f_to: ch["Data_CarBody.ModelFrontTrackOuter"] = f_to + 0.01
        if b_to: ch["Data_CarBody.ModelBackTrackOuter"] = b_to + 0.03
        if f_rh: ch["Data_CarBody.ModelFrontStockRideHeight"] = f_rh - 0.01
        if b_rh: ch["Data_CarBody.ModelBackStockRideHeight"] = b_rh - 0.01
        return ch
    if name == "Stance (Lower)":
        if f_rh: ch["Data_CarBody.ModelFrontStockRideHeight"] = f_rh - 0.05
        if b_rh: ch["Data_CarBody.ModelBackStockRideHeight"] = b_rh - 0.05
        return ch
    return {}


class App(tk.Tk):
    def __init__(self):
        super().__init__()

        self.app_dir = get_app_dir()
        self.changelog_path = ensure_changelog(self.app_dir)

        self.title(f"Forza Car Cloner (FM4) {APP_VERSION} — engine {ENGINE_VERSION} — ctor {CONSTRUCTOR_VERSION}")
        self.geometry("1260x940")

        self.main_db: Path | None = None
        self.dlc_folder: Path | None = None

        self.sources: list[Path] = []
        self.rows: list[tuple[str, Path, int, int, str]] = []
        self.filtered: list[tuple[str, Path, int, int, str]] = []

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True)

        self.tab_cloner = ttk.Frame(self.nb)
        self.tab_tweaks = ttk.Frame(self.nb)
        self.tab_constructor = ttk.Frame(self.nb)
        self.tab_tools = ttk.Frame(self.nb)
        self.tab_engines = ttk.Frame(self.nb)

        self.nb.add(self.tab_cloner, text="Cloner")
        self.nb.add(self.tab_tweaks, text="Quick Tweaks")
        self.nb.add(self.tab_constructor, text="Constructor")
        self.nb.add(self.tab_tools, text="Tools")
        self.nb.add(self.tab_engines, text="Engine Lab")

        self._build_cloner_tab()
        self._build_tweaks_tab()
        self._build_constructor_tab()
        self._build_tools_tab()
        self._build_engine_tab()

        self.write_log(
            f"Forza Car Cloner {APP_VERSION} (engine {ENGINE_VERSION}, ctor {CONSTRUCTOR_VERSION})\n"
            f"Changelog: {self.changelog_path}\n\n"
            f"- Pick MAIN gamedb.slt.\n"
            f"- Optional: pick DLC folder to list DLC SLTs.\n"
            f"- Cloner tab = core workflow.\n"
            f"- Constructor tab = donor-based subsystem swaps (separate).\n"
        )

    # ------------------ shared log + backups ------------------

    def write_log(self, text: str):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.insert("end", text)
        self.log.configure(state="disabled")

    def make_backup(self) -> Path:
        assert self.main_db is not None
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = self.main_db.with_name(f"gamedb_backup_{timestamp}.slt")
        shutil.copy2(self.main_db, backup_path)
        return backup_path

    def find_latest_backup(self) -> Path | None:
        if not self.main_db:
            return None
        folder = self.main_db.parent
        candidates = [f for f in folder.iterdir() if f.is_file() and BACKUP_PATTERN.search(f.name)]
        if not candidates:
            return None
        candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return candidates[0]

    def tag_for_source(self, src_path: Path) -> str:
        return "src_" + re.sub(r"[^a-zA-Z0-9_]+", "_", src_path.name)

    def selected_row(self):
        sel = self.tree.selection()
        if not sel:
            return None
        item = self.tree.item(sel[0])
        values = item.get("values") or []
        if len(values) < 4:
            return None
        src_label = str(values[0])
        car_id = int(values[1])
        for row in self.filtered:
            if row[0] == src_label and row[2] == car_id:
                return row
        for row in self.rows:
            if row[0] == src_label and row[2] == car_id:
                return row
        return None

    # ------------------ UI: Cloner tab ------------------

    def _build_cloner_tab(self):
        top = ttk.Frame(self.tab_cloner, padding=10)
        top.pack(fill="x")

        self.main_label = ttk.Label(top, text="Main SLT: (not selected)")
        self.main_label.grid(row=0, column=0, sticky="w")

        ttk.Button(top, text="Select MAIN gamedb.slt…", command=self.pick_main).grid(row=0, column=1, padx=8)

        self.dlc_label = ttk.Label(top, text="DLC folder: (optional)")
        self.dlc_label.grid(row=1, column=0, sticky="w", pady=(6, 0))

        ttk.Button(top, text="Select DLC folder…", command=self.pick_dlc_folder).grid(row=1, column=1, padx=8, pady=(6, 0))
        top.columnconfigure(0, weight=1)

        ctrl = ttk.Frame(self.tab_cloner, padding=10)
        ctrl.pack(fill="x")

        ttk.Label(ctrl, text="Search").grid(row=0, column=0, sticky="w")
        self.search_var = tk.StringVar()
        search_entry = ttk.Entry(ctrl, textvariable=self.search_var, width=45)
        search_entry.grid(row=0, column=1, sticky="w", padx=6)
        search_entry.bind("<KeyRelease>", lambda e: self.apply_filter())

        ttk.Label(ctrl, text="New CarID").grid(row=0, column=2, sticky="w", padx=(20, 6))
        self.newid_var = tk.StringVar(value="2000")
        ttk.Entry(ctrl, textvariable=self.newid_var, width=10).grid(row=0, column=3, sticky="w")
        ttk.Button(ctrl, text="Auto (>=2000)", command=self.auto_id).grid(row=0, column=4, sticky="w", padx=6)

        ttk.Label(ctrl, text="Year marker").grid(row=1, column=2, sticky="w", padx=(20, 6))
        self.year_var = tk.StringVar(value="6969")
        ttk.Entry(ctrl, textvariable=self.year_var, width=10).grid(row=1, column=3, sticky="w")

        ttk.Label(ctrl, text="Preset").grid(row=1, column=0, sticky="w")
        self.preset_var = tk.StringVar(value="Stock+")
        self.preset_combo = ttk.Combobox(
            ctrl,
            textvariable=self.preset_var,
            values=["Stock+", "Track (Lower + Wider)", "Drift (Wider rear)", "Stance (Lower)"],
            state="readonly",
            width=42
        )
        self.preset_combo.grid(row=1, column=1, sticky="w", padx=6)

        btns = ttk.Frame(self.tab_cloner, padding=(10, 0, 10, 10))
        btns.pack(fill="x")

        ttk.Button(btns, text="Clone selected car → MAIN SLT", command=self.do_clone).pack(side="left")
        ttk.Button(btns, text="Delete selected cloned car (ID ≥ 2000)", command=self.do_delete_selected).pack(side="left", padx=6)
        ttk.Button(btns, text="Undo last change", command=self.do_undo).pack(side="right")

        list_frame = ttk.Frame(self.tab_cloner, padding=(10, 0, 10, 10))
        list_frame.pack(fill="both", expand=False)

        ttk.Label(list_frame, text="Cars (from MAIN + DLC SLTs)").pack(anchor="w")

        tree_container = ttk.Frame(list_frame)
        tree_container.pack(fill="both", expand=True)

        self.tree = ttk.Treeview(tree_container, columns=("src", "id", "year", "media"), show="headings", height=14)
        self.tree.heading("src", text="Source SLT")
        self.tree.heading("id", text="CarID")
        self.tree.heading("year", text="Year")
        self.tree.heading("media", text="MediaName")
        self.tree.column("src", width=240, anchor="w")
        self.tree.column("id", width=90, anchor="w")
        self.tree.column("year", width=90, anchor="w")
        self.tree.column("media", width=740, anchor="w")

        vsb = ttk.Scrollbar(tree_container, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(tree_container, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tree_container.rowconfigure(0, weight=1)
        tree_container.columnconfigure(0, weight=1)

        self._tag_configured: set[str] = set()

        # Shared log across tabs
        log_container = ttk.Frame(self)
        log_container.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.log = tk.Text(log_container, height=14, wrap="none")
        log_v = ttk.Scrollbar(log_container, orient="vertical", command=self.log.yview)
        log_h = ttk.Scrollbar(log_container, orient="horizontal", command=self.log.xview)
        self.log.configure(yscrollcommand=log_v.set, xscrollcommand=log_h.set)
        self.log.grid(row=0, column=0, sticky="nsew")
        log_v.grid(row=0, column=1, sticky="ns")
        log_h.grid(row=1, column=0, sticky="ew")
        log_container.rowconfigure(0, weight=1)
        log_container.columnconfigure(0, weight=1)

    # ------------------ UI: Quick Tweaks tab ------------------

    def _build_tweaks_tab(self):
        wrap = ttk.Frame(self.tab_tweaks, padding=10)
        wrap.pack(fill="both", expand=True)
        ttk.Label(wrap, text="Quick Tweaks (MAIN SLT only)").grid(row=0, column=0, sticky="w")

        hint = "Pick a car in the Cloner tab first. Backups are created before applying."
        ttk.Label(wrap, text=hint).grid(row=1, column=0, sticky="w", pady=(4, 10))

        form = ttk.Frame(wrap)
        form.grid(row=2, column=0, sticky="nsew")

        self.tweak_fields: dict[str, tk.StringVar] = {}

        self.car_opts = {"EnginePlacementID": [], "MaterialTypeID": [], "EngineConfigID": [], "DriveTypeID": []}
        self.car_combo_vars: dict[str, tk.StringVar] = {
            "EnginePlacementID": tk.StringVar(),
            "MaterialTypeID": tk.StringVar(),
            "EngineConfigID": tk.StringVar(),
            "DriveTypeID": tk.StringVar(),
        }
        self.tweak_combos: dict[str, ttk.Combobox] = {}

        self._add_tweak_field(form, "Data_Car.CarTypeID", 0)
        self._add_tweak_field(form, "Data_Car.ClassID", 1)

        self._add_tweak_combo(form, "Data_Car.EnginePlacementID", 2, self.car_combo_vars["EnginePlacementID"])
        self._add_tweak_combo(form, "Data_Car.MaterialTypeID", 3, self.car_combo_vars["MaterialTypeID"])
        self._add_tweak_combo(form, "Data_Car.EngineConfigID", 4, self.car_combo_vars["EngineConfigID"])
        self._add_tweak_combo(form, "Data_Car.DriveTypeID", 5, self.car_combo_vars["DriveTypeID"])

        self._add_tweak_field(form, "Data_Car.CurbWeight", 6)
        self._add_tweak_field(form, "Data_Car.WeightDistribution", 7)
        self._add_tweak_field(form, "Data_Car.Year", 8)

        self._add_tweak_field(form, "Data_CarBody.ModelFrontStockRideHeight", 9)
        self._add_tweak_field(form, "Data_CarBody.ModelBackStockRideHeight", 10)
        self._add_tweak_field(form, "Data_CarBody.ModelFrontTrackOuter", 11)
        self._add_tweak_field(form, "Data_CarBody.ModelBackTrackOuter", 12)

        btns = ttk.Frame(wrap)
        btns.grid(row=3, column=0, sticky="w", pady=(12, 0))
        ttk.Button(btns, text="Refresh dropdowns", command=self.refresh_car_options).pack(side="left")
        ttk.Button(btns, text="Load from selected car", command=self.load_tweaks_from_selected).pack(side="left", padx=8)
        ttk.Button(btns, text="Apply tweaks to selected car", command=self.apply_tweaks_to_selected).pack(side="left", padx=8)

        wrap.rowconfigure(2, weight=1)
        wrap.columnconfigure(0, weight=1)

    def _add_tweak_field(self, parent: ttk.Frame, key: str, row: int):
        ttk.Label(parent, text=key).grid(row=row, column=0, sticky="w", pady=2)
        var = tk.StringVar()
        self.tweak_fields[key] = var
        ttk.Entry(parent, textvariable=var, width=42).grid(row=row, column=1, sticky="w", padx=8, pady=2)

    def _add_tweak_combo(self, parent: ttk.Frame, key: str, row: int, var: tk.StringVar):
        ttk.Label(parent, text=key).grid(row=row, column=0, sticky="w", pady=2)
        combo = ttk.Combobox(parent, textvariable=var, state="readonly", width=58)
        combo.grid(row=row, column=1, sticky="w", padx=8, pady=2)
        self.tweak_combos[key] = combo

    def refresh_car_options(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN gamedb.slt first.")
            return

        self.car_opts = get_car_editor_options(self.main_db)

        def fill(full_key: str, opts: list[tuple[int, str]], var: tk.StringVar):
            if full_key not in self.tweak_combos:
                return
            values = [f"{i} — {lbl}" for i, lbl in opts]
            self.tweak_combos[full_key].configure(values=values)
            if values and not var.get().strip():
                var.set(values[0])

        fill("Data_Car.EnginePlacementID", self.car_opts.get("EnginePlacementID", []), self.car_combo_vars["EnginePlacementID"])
        fill("Data_Car.MaterialTypeID", self.car_opts.get("MaterialTypeID", []), self.car_combo_vars["MaterialTypeID"])
        fill("Data_Car.EngineConfigID", self.car_opts.get("EngineConfigID", []), self.car_combo_vars["EngineConfigID"])
        fill("Data_Car.DriveTypeID", self.car_opts.get("DriveTypeID", []), self.car_combo_vars["DriveTypeID"])

        self.write_log(f"Forza Car Cloner {APP_VERSION}\n\nQuick Tweaks dropdowns refreshed from MAIN.\n")

    # ------------------ UI: Constructor tab (separate) ------------------

    def _build_constructor_tab(self):
        wrap = ttk.Frame(self.tab_constructor, padding=10)
        wrap.pack(fill="both", expand=True)

        ttk.Label(
            wrap,
            text="Constructor (separate from cloning). Works on an existing MAIN car (usually a clone).",
        ).grid(row=0, column=0, sticky="w")

        # Target selection
        target_box = ttk.LabelFrame(wrap, text="Target (MAIN car to modify)", padding=10)
        target_box.grid(row=1, column=0, sticky="ew", pady=(10, 0))

        self.ctor_target_var = tk.StringVar(value="")
        ttk.Label(target_box, text="Target CarID (from selection):").grid(row=0, column=0, sticky="w")
        ttk.Entry(target_box, textvariable=self.ctor_target_var, width=12).grid(row=0, column=1, sticky="w", padx=8)
        ttk.Button(target_box, text="Use selected car (must be MAIN)", command=self.ctor_use_selected).grid(row=0, column=2, sticky="w")

        # Subsystems
        sub_box = ttk.LabelFrame(wrap, text="Donor Subsystems", padding=10)
        sub_box.grid(row=2, column=0, sticky="nsew", pady=(10, 0))

        ttk.Label(sub_box, text="Subsystem").grid(row=0, column=0, sticky="w")
        ttk.Label(sub_box, text="Donor car").grid(row=0, column=1, sticky="w")
        ttk.Label(sub_box, text="Level").grid(row=0, column=2, sticky="w")
        ttk.Label(sub_box, text="Action").grid(row=0, column=3, sticky="w")

        self.ctor_supported: list[str] = []
        self.ctor_sub_vars: dict[str, tk.StringVar] = {}
        self.ctor_donor_vars: dict[str, tk.StringVar] = {}
        self.ctor_level_vars: dict[str, tk.StringVar] = {}
        self.ctor_rows: list[tuple[str, ttk.Combobox, ttk.Combobox]] = []

        # camber
        cam_box = ttk.LabelFrame(wrap, text="Stance extras", padding=10)
        cam_box.grid(row=3, column=0, sticky="ew", pady=(10, 0))

        ttk.Label(cam_box, text="Spicy camber (stock suspension, edits StaticCamber):").grid(row=0, column=0, sticky="w")
        self.ctor_front_camber = tk.StringVar(value="-2.5")
        self.ctor_rear_camber = tk.StringVar(value="-4.0")
        ttk.Label(cam_box, text="Front").grid(row=0, column=1, sticky="w", padx=(12, 4))
        ttk.Entry(cam_box, textvariable=self.ctor_front_camber, width=7).grid(row=0, column=2, sticky="w")
        ttk.Label(cam_box, text="Rear").grid(row=0, column=3, sticky="w", padx=(12, 4))
        ttk.Entry(cam_box, textvariable=self.ctor_rear_camber, width=7).grid(row=0, column=4, sticky="w")
        ttk.Button(cam_box, text="Apply spicy camber to target", command=self.ctor_apply_camber).grid(row=0, column=5, sticky="w", padx=12)

        # refresh
        btns = ttk.Frame(wrap)
        btns.grid(row=4, column=0, sticky="w", pady=(12, 0))
        ttk.Button(btns, text="Refresh supported subsystems", command=self.ctor_refresh).pack(side="left")
        ttk.Button(btns, text="Help: how this works", command=self.ctor_help).pack(side="left", padx=8)

        wrap.columnconfigure(0, weight=1)
        wrap.rowconfigure(2, weight=1)

        self.ctor_refresh()

    def ctor_help(self):
        msg = (
            "Constructor tab is intentionally separate from cloning.\n\n"
            "Workflow:\n"
            "1) Clone a car (Cloner tab) to create a safe target (CarID >= 2000).\n"
            "2) Select that clone in the list.\n"
            "3) Go to Constructor tab and click 'Use selected car (must be MAIN)'.\n"
            "4) For each subsystem, pick a donor car and Level (0=stock ... 3=race-ish).\n"
            "5) Click Apply for that subsystem.\n\n"
            "Notes:\n"
            "- This rewrites MAIN only and creates a backup before each apply.\n"
            "- It overwrites the target's row for that subsystem+level.\n"
            "- If the donor uses per-car PhysicsIDs in its base block, those physics rows are cloned into the target's base block.\n"
        )
        messagebox.showinfo("Constructor help", msg)

    def ctor_use_selected(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN first.")
            return
        row = self.selected_row()
        if not row:
            messagebox.showwarning("Missing selection", "Select a car in the list first.")
            return
        src_label, src_path, car_id, _, _ = row
        if src_label != "MAIN":
            messagebox.showerror("Target must be MAIN", "Constructor only edits the MAIN output SLT.\nSelect a MAIN car (ideally a clone).")
            return
        self.ctor_target_var.set(str(car_id))
        self.write_log(f"Constructor target set to MAIN CarID {car_id}.\n")

    def ctor_refresh(self):
        # rebuild subsystem rows based on what MAIN supports
        if not self.main_db:
            # still create empty UI
            return

        self.ctor_supported = list_supported_subsystems(self.main_db)

        # Clear existing subsystem rows (if any)
        # Rebuild them in the same order
        # We placed them into row indices starting at 1 within sub_box; easiest: recreate entire tab section is heavy,
        # so we keep a simple approach: just ignore old widgets by creating new in-place each refresh.
        # (This is OK for a desktop tool.)
        sub_box = None
        for w in self.tab_constructor.winfo_children():
            if isinstance(w, ttk.LabelFrame) and w.cget("text") == "Donor Subsystems":
                sub_box = w
                break
        if sub_box is None:
            return

        # Remove old row widgets (rows > 0)
        for child in list(sub_box.winfo_children()):
            info = child.grid_info()
            if info and int(info.get("row", 0)) >= 1:
                child.destroy()

        # Build donor list from loaded rows
        donor_choices = []
        for label, path, cid, year, media in self.rows:
            donor_choices.append(f"{label} | {cid} | {media} [{path.name}]")

        def apply_for(subsystem_name: str):
            self.ctor_apply_subsystem(subsystem_name)

        for i, subsystem_name in enumerate(self.ctor_supported, start=1):
            ttk.Label(sub_box, text=subsystem_name).grid(row=i, column=0, sticky="w", pady=3)

            donor_var = tk.StringVar(value=donor_choices[0] if donor_choices else "")
            donor_combo = ttk.Combobox(sub_box, textvariable=donor_var, state="readonly", width=86, values=donor_choices)
            donor_combo.grid(row=i, column=1, sticky="w", padx=6, pady=3)

            lvl_var = tk.StringVar(value="0")
            lvl_combo = ttk.Combobox(sub_box, textvariable=lvl_var, state="readonly", width=5, values=["0", "1", "2", "3"])
            lvl_combo.grid(row=i, column=2, sticky="w", padx=6, pady=3)

            ttk.Button(sub_box, text=f"Apply", command=lambda s=subsystem_name: apply_for(s)).grid(row=i, column=3, sticky="w", padx=6, pady=3)

            self.ctor_donor_vars[subsystem_name] = donor_var
            self.ctor_level_vars[subsystem_name] = lvl_var

        self.write_log(f"Constructor refreshed. Supported subsystems: {', '.join(self.ctor_supported) if self.ctor_supported else '(none)'}\n")

    def _parse_ctor_donor(self, donor_str: str) -> Optional[tuple[Path, int, str]]:
        """
        donor_str: "LABEL | 247 | MediaName [file.slt]"
        Return (path, car_id, label)
        """
        if not donor_str:
            return None
        parts = donor_str.split("|")
        if len(parts) < 3:
            return None
        label = parts[0].strip()
        try:
            car_id = int(parts[1].strip())
        except Exception:
            return None

        # Find matching in our rows to get real path
        for lab, path, cid, year, media in self.rows:
            if lab == label and cid == car_id:
                return (path, cid, label)
        return None

    def ctor_apply_subsystem(self, subsystem_name: str):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN first.")
            return
        target_str = self.ctor_target_var.get().strip()
        if not target_str:
            messagebox.showwarning("Missing target", "Set a target car first (Use selected car).")
            return
        try:
            target_id = int(target_str)
        except Exception:
            messagebox.showerror("Invalid target", "Target CarID must be a number.")
            return

        donor_str = self.ctor_donor_vars.get(subsystem_name, tk.StringVar(value="")).get()
        donor = self._parse_ctor_donor(donor_str)
        if not donor:
            messagebox.showerror("Invalid donor", "Could not parse donor selection.")
            return
        donor_path, donor_car_id, donor_label = donor

        try:
            level = int(self.ctor_level_vars[subsystem_name].get())
        except Exception:
            messagebox.showerror("Invalid level", "Level must be 0–3.")
            return

        backup_path = self.make_backup()
        try:
            report = apply_subsystem_from_donor(
                main_db=self.main_db,
                donor_source_db=donor_path,
                target_car_id=target_id,
                donor_car_id=donor_car_id,
                subsystem=subsystem_name,
                level=level,
            )
        except Exception as e:
            messagebox.showerror("Constructor apply failed", str(e))
            return

        self.reload_all_sources()

        lines = [
            f"Constructor apply ✅",
            f"Target (MAIN): {target_id}",
            f"Subsystem: {subsystem_name} (Level {level})",
            f"Donor: {donor_car_id} from {donor_label} [{donor_path.name}]",
            f"Backup: {backup_path}",
            "",
            "Rows written:",
        ]
        lines += [f"- {t}: {n}" for t, n in report.rows_written.items()]
        if report.notes:
            lines += ["", "Notes:"] + [f"- {n}" for n in report.notes]

        self.write_log("\n".join(lines))
        messagebox.showinfo("Applied", f"Applied {subsystem_name} (Level {level}) to CarID {target_id}.")

    def ctor_apply_camber(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN first.")
            return
        target_str = self.ctor_target_var.get().strip()
        if not target_str:
            messagebox.showwarning("Missing target", "Set a target car first (Use selected car).")
            return
        try:
            target_id = int(target_str)
        except Exception:
            messagebox.showerror("Invalid target", "Target CarID must be a number.")
            return
        try:
            fc = float(self.ctor_front_camber.get().strip())
            rc = float(self.ctor_rear_camber.get().strip())
        except Exception:
            messagebox.showerror("Invalid camber", "Front/Rear camber must be numeric (e.g. -2.5).")
            return

        backup_path = self.make_backup()
        try:
            out = apply_spicy_camber(self.main_db, target_id, front_camber=fc, rear_camber=rc)
        except Exception as e:
            messagebox.showerror("Camber apply failed", str(e))
            return

        self.write_log(
            f"Spicy camber applied ✅\n\n"
            f"Target (MAIN): {target_id}\n"
            f"Front camber: {fc}\n"
            f"Rear camber: {rc}\n"
            f"Rows updated: {out}\n"
            f"Backup: {backup_path}\n"
        )
        messagebox.showinfo("Camber applied", "Spicy camber applied to stock suspension (Level 0).")

    # ------------------ UI: Tools tab ------------------

    def _build_tools_tab(self):
        wrap = ttk.Frame(self.tab_tools, padding=10)
        wrap.pack(fill="both", expand=True)

        cleanup = ttk.LabelFrame(wrap, text="One-click Cleanup", padding=10)
        cleanup.pack(fill="x")

        ttk.Button(cleanup, text="Delete ALL clones (ID ≥ 2000)", command=self.do_delete_all_cloned).pack(side="left")
        ttk.Button(cleanup, text="Delete by Year marker…", command=self.do_delete_by_year).pack(side="left", padx=8)

        integ = ttk.LabelFrame(wrap, text="Integrity Checker (MAIN)", padding=10)
        integ.pack(fill="x", pady=(10, 0))

        ttk.Button(integ, text="Scan MAIN for issues (Year marker only)", command=self.do_integrity_marker).pack(side="left")
        ttk.Button(integ, text="Scan MAIN for issues (all ID ≥ 2000)", command=self.do_integrity_all).pack(side="left", padx=8)

        rnd = ttk.LabelFrame(wrap, text="Randomizer", padding=10)
        rnd.pack(fill="x", pady=(10, 0))

        self.rand_preset_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(rnd, text="Use random preset", variable=self.rand_preset_var).pack(side="left")
        ttk.Button(rnd, text="Random clone into MAIN", command=self.do_random_clone).pack(side="left", padx=12)

    # ------------------ UI: Engine Lab tab ------------------

    def _build_engine_tab(self):
        wrap = ttk.Frame(self.tab_engines, padding=10)
        wrap.pack(fill="both", expand=True)

        ttk.Label(wrap, text="Engine Lab (MAIN output + DLC discovery)").grid(row=0, column=0, sticky="w")

        row0 = ttk.Frame(wrap)
        row0.grid(row=1, column=0, sticky="ew", pady=(8, 8))

        ttk.Button(row0, text="Refresh engine list (MAIN + DLC)", command=self.refresh_engine_list).pack(side="left")
        ttk.Button(row0, text="Assign selected engine to selected car (stock)", command=self.apply_engine_to_selected_car).pack(side="left", padx=8)

        self.engine_list: list[tuple[int, str, Path]] = []
        self.engine_combo_var = tk.StringVar(value="")
        self.engine_combo = ttk.Combobox(wrap, textvariable=self.engine_combo_var, state="readonly", width=90)
        self.engine_combo.grid(row=2, column=0, sticky="w")

        creator = ttk.LabelFrame(wrap, text="Engine Creator", padding=10)
        creator.grid(row=3, column=0, sticky="ew", pady=(12, 0))

        ttk.Label(creator, text="New EngineID (auto):").grid(row=0, column=0, sticky="w")
        self.new_engine_id_var = tk.StringVar(value="")
        ttk.Entry(creator, textvariable=self.new_engine_id_var, width=12).grid(row=0, column=1, sticky="w", padx=6)
        ttk.Button(creator, text="Auto", command=self.auto_engine_id).grid(row=0, column=2, sticky="w", padx=6)

        ttk.Button(creator, text="Clone selected engine into MAIN", command=self.clone_selected_engine).grid(row=0, column=3, sticky="w", padx=10)

        editor = ttk.LabelFrame(wrap, text="Engine Editor (edits MAIN Data_Engine)", padding=10)
        editor.grid(row=4, column=0, sticky="ew", pady=(12, 0))

        self.engine_opts = {"aspiration": [], "cylinder": [], "config": [], "vtiming": []}
        self.engine_field_vars: dict[str, tk.StringVar] = {
            "AspirationID_Stock": tk.StringVar(),
            "CylinderID": tk.StringVar(),
            "ConfigID": tk.StringVar(),
            "VariableTimingID": tk.StringVar(),
            "MediaName": tk.StringVar(),
            "EngineName": tk.StringVar(),
        }
        self.engine_bool_vars: dict[str, tk.StringVar] = {
            "Carbureted": tk.StringVar(value="No"),
            "Diesel": tk.StringVar(value="No"),
            "Rotary": tk.StringVar(value="No"),
        }

        self.engine_medianames: list[tuple[str, Path]] = []

        ttk.Button(editor, text="Refresh dropdown options", command=self.refresh_engine_options).grid(row=0, column=0, sticky="w")
        ttk.Button(editor, text="Load fields from selected engine (MAIN)", command=self.load_engine_fields).grid(row=0, column=1, sticky="w", padx=8)
        ttk.Button(editor, text="Apply edits to selected engine (MAIN)", command=self.apply_engine_edits).grid(row=0, column=2, sticky="w", padx=8)

        ttk.Label(editor, text="AspirationID_Stock").grid(row=1, column=0, sticky="w", pady=(10, 2))
        self.asp_combo = ttk.Combobox(editor, textvariable=self.engine_field_vars["AspirationID_Stock"], state="readonly", width=60)
        self.asp_combo.grid(row=1, column=1, sticky="w", pady=(10, 2), padx=8)

        ttk.Label(editor, text="CylinderID").grid(row=2, column=0, sticky="w", pady=2)
        self.cyl_combo = ttk.Combobox(editor, textvariable=self.engine_field_vars["CylinderID"], state="readonly", width=60)
        self.cyl_combo.grid(row=2, column=1, sticky="w", pady=2, padx=8)

        ttk.Label(editor, text="ConfigID").grid(row=3, column=0, sticky="w", pady=2)
        self.cfg_combo = ttk.Combobox(editor, textvariable=self.engine_field_vars["ConfigID"], state="readonly", width=60)
        self.cfg_combo.grid(row=3, column=1, sticky="w", pady=2, padx=8)

        ttk.Label(editor, text="VariableTimingID").grid(row=4, column=0, sticky="w", pady=2)
        self.vt_combo = ttk.Combobox(editor, textvariable=self.engine_field_vars["VariableTimingID"], state="readonly", width=60)
        self.vt_combo.grid(row=4, column=1, sticky="w", pady=2, padx=8)

        ttk.Label(editor, text="MediaName (sound)").grid(row=5, column=0, sticky="w", pady=(10, 2))
        self.medianame_combo = ttk.Combobox(editor, textvariable=self.engine_field_vars["MediaName"], state="readonly", width=60)
        self.medianame_combo.grid(row=5, column=1, sticky="w", pady=(10, 2), padx=8)

        ttk.Label(editor, text="EngineName (text)").grid(row=6, column=0, sticky="w", pady=2)
        ttk.Entry(editor, textvariable=self.engine_field_vars["EngineName"], width=62).grid(row=6, column=1, sticky="w", pady=2, padx=8)

        bool_row = ttk.Frame(editor)
        bool_row.grid(row=7, column=0, columnspan=3, sticky="w", pady=(10, 0))

        for i, key in enumerate(["Carbureted", "Diesel", "Rotary"]):
            ttk.Label(bool_row, text=key).grid(row=0, column=i*2, sticky="w", padx=(0, 6))
            cb = ttk.Combobox(bool_row, textvariable=self.engine_bool_vars[key], state="readonly", values=["No", "Yes"], width=6)
            cb.grid(row=0, column=i*2 + 1, sticky="w", padx=(0, 16))

        wrap.columnconfigure(0, weight=1)

    # ------------------ load / scan sources ------------------

    def pick_main(self):
        p = filedialog.askopenfilename(
            title="Select MAIN gamedb.slt (working output file)",
            filetypes=[("SLT / SQLite", "*.slt *.db *.sqlite"), ("All files", "*.*")]
        )
        if not p:
            return
        self.main_db = Path(p)
        self.main_label.configure(text=f"Main SLT: {self.main_db}")
        self.reload_all_sources()
        self.auto_id()

        try:
            self.refresh_car_options()
        except Exception:
            pass

        try:
            self.refresh_engine_list()
            self.refresh_engine_options()
            self.auto_engine_id()
        except Exception:
            pass

        try:
            self.ctor_refresh()
        except Exception:
            pass

        self.write_log(f"Forza Car Cloner {APP_VERSION}\n\nMain loaded:\n{self.main_db}\n")

    def pick_dlc_folder(self):
        p = filedialog.askdirectory(title="Select DLC folder (scanned recursively for *.slt)")
        if not p:
            return
        self.dlc_folder = Path(p)
        self.dlc_label.configure(text=f"DLC folder: {self.dlc_folder}")
        self.reload_all_sources()
        try:
            self.refresh_engine_list()
            self.refresh_engine_options()
        except Exception:
            pass
        try:
            self.ctor_refresh()
        except Exception:
            pass

    def scan_dlc_slts(self, folder: Path) -> list[Path]:
        slts = sorted(folder.rglob("*.slt"))
        if self.main_db:
            slts = [s for s in slts if s.resolve() != self.main_db.resolve()]
        return slts

    def reload_all_sources(self):
        if not self.main_db:
            return
        self.sources = [self.main_db]
        dlc_slts: list[Path] = []
        if self.dlc_folder and self.dlc_folder.exists():
            dlc_slts = self.scan_dlc_slts(self.dlc_folder)
            self.sources.extend(dlc_slts)

        for idx, p in enumerate(dlc_slts):
            tag = self.tag_for_source(p)
            if tag not in self._tag_configured:
                self.tree.tag_configure(tag, background=PALETTE[idx % len(PALETTE)])
                self._tag_configured.add(tag)

        loaded_rows: list[tuple[str, Path, int, int, str]] = []
        for src in self.sources:
            try:
                cars = list_cars(src)
            except Exception:
                continue
            label = "MAIN" if self.main_db and src.resolve() == self.main_db.resolve() else src.name
            for cid, year, media in cars:
                loaded_rows.append((label, src, cid, year, media))

        loaded_rows.sort(key=lambda r: (r[0] != "MAIN", r[0].lower(), r[2]))
        self.rows = loaded_rows
        self.apply_filter()

    def apply_filter(self):
        q = (self.search_var.get() or "").lower().strip()
        if not q:
            self.filtered = self.rows[:]
        else:
            def match(row):
                label, path, cid, year, media = row
                hay = f"{label} {cid} {year} {media}".lower()
                return q in hay
            self.filtered = [r for r in self.rows if match(r)]

        for i in self.tree.get_children():
            self.tree.delete(i)

        try:
            marker = int(self.year_var.get())
        except Exception:
            marker = 6969

        for label, path, cid, year, media in self.filtered:
            display_media = f"★ {media}" if year == marker else media
            tags = ()
            if self.main_db and path.resolve() != self.main_db.resolve():
                tags = (self.tag_for_source(path),)
            self.tree.insert("", "end", values=(label, cid, year, display_media), tags=tags)

    def auto_id(self):
        if not self.main_db:
            return
        try:
            self.newid_var.set(str(suggest_next_car_id(self.main_db, min_id=2000)))
        except Exception:
            pass

    # ------------------ cloning ------------------

    def do_clone(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Please select MAIN gamedb.slt first.")
            return
        row = self.selected_row()
        if not row:
            messagebox.showwarning("Missing selection", "Please select a car row to clone.")
            return

        src_label, src_path, source_car_id, _, _ = row

        try:
            new_car_id = int(self.newid_var.get().strip())
            year_marker = int(self.year_var.get().strip())
        except Exception:
            messagebox.showerror("Invalid input", "New CarID and Year marker must be numbers.")
            return

        preset = self.preset_var.get().strip()
        backup_path = self.make_backup()

        try:
            report = clone_car_between(
                source_db=src_path,
                target_db=self.main_db,
                source_car_id=source_car_id,
                new_car_id=new_car_id,
                year_marker=year_marker,
                extra_source_db=self.main_db,
            )
            if preset and preset != "Stock+":
                current = get_quick_tweaks(self.main_db, new_car_id)
                preset_applied = preset_changes(preset, current)
                if preset_applied:
                    apply_quick_tweaks(self.main_db, new_car_id, preset_applied)
        except Exception as e:
            messagebox.showerror("Clone failed", str(e))
            return

        self.reload_all_sources()
        self.auto_id()

        self.write_log(
            f"Forza Car Cloner {APP_VERSION}\n\n"
            f"Cloned {source_car_id} → {new_car_id}\n"
            f"From: {src_label} ({src_path.name})\n"
            f"Backup: {backup_path}\n"
            f"Body: {report.source_body_id} → {report.new_body_id}\n\n"
            + "\n".join([f"- {t}: {n}" for t, n in report.tables_touched.items()])
        )
        messagebox.showinfo("Clone complete", "Car cloned into MAIN SLT successfully.")

    # ------------------ quick tweaks ------------------

    def load_tweaks_from_selected(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN gamedb.slt first.")
            return
        row = self.selected_row()
        if not row:
            messagebox.showwarning("Missing selection", "Select a car in the Cloner tab first.")
            return
        car_id = int(row[2])

        try:
            self.refresh_car_options()
        except Exception:
            pass

        data = get_quick_tweaks(self.main_db, car_id)

        for k, var in self.tweak_fields.items():
            var.set("" if k not in data else str(data[k]))

        def set_combo(var: tk.StringVar, opts: list[tuple[int, str]], raw):
            try:
                rid = int(raw)
            except Exception:
                return
            for i, lbl in opts:
                if i == rid:
                    var.set(f"{i} — {lbl}")
                    return
            var.set(str(rid))

        set_combo(self.car_combo_vars["EnginePlacementID"], self.car_opts.get("EnginePlacementID", []), data.get("Data_Car.EnginePlacementID"))
        set_combo(self.car_combo_vars["MaterialTypeID"], self.car_opts.get("MaterialTypeID", []), data.get("Data_Car.MaterialTypeID"))
        set_combo(self.car_combo_vars["EngineConfigID"], self.car_opts.get("EngineConfigID", []), data.get("Data_Car.EngineConfigID"))
        set_combo(self.car_combo_vars["DriveTypeID"], self.car_opts.get("DriveTypeID", []), data.get("Data_Car.DriveTypeID"))

        self.write_log(f"Forza Car Cloner {APP_VERSION}\n\nLoaded tweak fields for CarID {car_id}.\n")

    def apply_tweaks_to_selected(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN gamedb.slt first.")
            return
        row = self.selected_row()
        if not row:
            messagebox.showwarning("Missing selection", "Select a car in the Cloner tab first.")
            return
        car_id = int(row[2])

        def parse_id(s: str):
            s = (s or "").strip()
            if not s:
                return None
            try:
                return int(s.split("—", 1)[0].strip())
            except Exception:
                try:
                    return int(s)
                except Exception:
                    return None

        changes: dict[str, object] = {}

        combo_map = {
            "Data_Car.EnginePlacementID": self.car_combo_vars["EnginePlacementID"].get(),
            "Data_Car.MaterialTypeID": self.car_combo_vars["MaterialTypeID"].get(),
            "Data_Car.EngineConfigID": self.car_combo_vars["EngineConfigID"].get(),
            "Data_Car.DriveTypeID": self.car_combo_vars["DriveTypeID"].get(),
        }
        for k, v in combo_map.items():
            pid = parse_id(v)
            if pid is not None:
                changes[k] = pid

        for k, var in self.tweak_fields.items():
            s = var.get().strip()
            if s == "":
                continue
            try:
                changes[k] = int(s)
            except Exception:
                try:
                    changes[k] = float(s)
                except Exception:
                    changes[k] = s

        if not changes:
            messagebox.showinfo("Nothing to do", "No tweak values entered.")
            return

        backup_path = self.make_backup()
        try:
            updated = apply_quick_tweaks(self.main_db, car_id, changes)
        except Exception as e:
            messagebox.showerror("Apply failed", str(e))
            return

        self.reload_all_sources()
        self.write_log(
            f"Forza Car Cloner {APP_VERSION}\n\n"
            f"Applied tweaks to CarID {car_id}\n"
            f"Backup: {backup_path}\n"
            f"Updated: {updated}\n"
        )
        messagebox.showinfo("Tweaks applied", "Tweaks applied to MAIN successfully.")

    # ------------------ tools: delete/undo/integrity/random ------------------

    def do_delete_selected(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN gamedb.slt first.")
            return
        row = self.selected_row()
        if not row:
            messagebox.showwarning("Missing selection", "Select a car row to delete.")
            return
        car_id = int(row[2])
        if car_id < 2000:
            messagebox.showerror("Blocked", "Refusing to delete base-game cars. Only CarID >= 2000.")
            return
        if not messagebox.askyesno("Confirm deletion", f"Delete CarID {car_id} from MAIN? Backup will be created."):
            return
        backup_path = self.make_backup()
        deleted = delete_car(self.main_db, car_id)
        self.reload_all_sources()
        self.auto_id()
        self.write_log(f"Deleted CarID {car_id}\nBackup: {backup_path}\n\n" + "\n".join([f"- {t}: {n}" for t, n in deleted.items()]))
        messagebox.showinfo("Deleted", f"Car {car_id} deleted.")

    def do_delete_all_cloned(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN gamedb.slt first.")
            return
        ids = get_cloned_car_ids(self.main_db, min_id=2000)
        if not ids:
            messagebox.showinfo("Nothing to do", "No cloned cars (ID ≥ 2000) found in MAIN.")
            return
        if not messagebox.askyesno("Confirm", f"Delete ALL cloned cars (ID ≥ 2000)? Count={len(ids)} Backup will be created."):
            return
        backup_path = self.make_backup()
        for cid in ids:
            delete_car(self.main_db, cid)
        self.reload_all_sources()
        self.auto_id()
        self.write_log(f"Bulk deleted {len(ids)} cars\nBackup: {backup_path}\n")
        messagebox.showinfo("Deleted", f"Deleted {len(ids)} cars.")

    def do_delete_by_year(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN gamedb.slt first.")
            return
        try:
            default_year = int(self.year_var.get())
        except Exception:
            default_year = 6969
        year = simpledialog.askinteger("Delete by Year", "Delete all cars from MAIN with Year =", initialvalue=default_year)
        if year is None:
            return
        ids = get_car_ids_by_year(self.main_db, year)
        if not ids:
            messagebox.showinfo("Nothing to do", f"No cars found in MAIN with Year={year}.")
            return
        if not messagebox.askyesno("Confirm", f"Delete {len(ids)} cars with Year={year}? Backup will be created."):
            return
        backup_path = self.make_backup()
        for cid in ids:
            delete_car(self.main_db, cid)
        self.reload_all_sources()
        self.auto_id()
        self.write_log(f"Deleted {len(ids)} cars with Year={year}\nBackup: {backup_path}\n")
        messagebox.showinfo("Deleted", f"Deleted {len(ids)} cars.")

    def do_integrity_marker(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN gamedb.slt first.")
            return
        try:
            marker = int(self.year_var.get())
        except Exception:
            marker = 6969
        issues = integrity_check(self.main_db, year_marker=marker, min_id=2000)
        if not issues:
            self.write_log(f"Integrity OK ✅ (Year={marker})\n")
            messagebox.showinfo("Integrity OK", "No issues found.")
            return
        self.write_log("Integrity issues:\n\n" + "\n".join([f"- {x}" for x in issues]))
        messagebox.showwarning("Issues found", f"Found {len(issues)} issues. See log.")

    def do_integrity_all(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN gamedb.slt first.")
            return
        issues = integrity_check(self.main_db, year_marker=None, min_id=2000)
        if not issues:
            self.write_log("Integrity OK ✅ (ID≥2000)\n")
            messagebox.showinfo("Integrity OK", "No issues found.")
            return
        self.write_log("Integrity issues:\n\n" + "\n".join([f"- {x}" for x in issues]))
        messagebox.showwarning("Issues found", f"Found {len(issues)} issues. See log.")

    def do_random_clone(self):
        if not self.main_db or not self.rows:
            messagebox.showwarning("Not ready", "Load MAIN (and optionally DLC) first.")
            return
        src = random.choice(self.rows)
        self.auto_id()
        try:
            new_car_id = int(self.newid_var.get())
            year_marker = int(self.year_var.get())
        except Exception:
            messagebox.showerror("Invalid input", "CarID/Year marker invalid.")
            return
        if self.rand_preset_var.get():
            self.preset_var.set(random.choice(["Stock+", "Track (Lower + Wider)", "Drift (Wider rear)", "Stance (Lower)"]))

        src_label, src_path, source_car_id, _, _ = src
        backup_path = self.make_backup()
        try:
            clone_car_between(src_path, self.main_db, source_car_id, new_car_id, year_marker, extra_source_db=self.main_db)
        except Exception as e:
            messagebox.showerror("Random clone failed", str(e))
            return
        self.reload_all_sources()
        self.auto_id()
        self.write_log(f"Random clone 🎲 {source_car_id} → {new_car_id}\nBackup: {backup_path}\n")
        messagebox.showinfo("Random clone", f"Cloned {source_car_id} → {new_car_id}")

    def do_undo(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN first.")
            return
        latest = self.find_latest_backup()
        if not latest:
            messagebox.showinfo("Undo", "No backups found.")
            return
        if not messagebox.askyesno("Undo", f"Restore backup?\n{latest}\n\nThis overwrites:\n{self.main_db}"):
            return
        shutil.copy2(latest, self.main_db)
        self.reload_all_sources()
        self.auto_id()
        self.write_log(f"UNDO ✅ Restored:\n{latest}\n")
        messagebox.showinfo("Undo", "Backup restored.")

    # ------------------ engines: discovery / assign / creator / editor ------------------

    def refresh_engine_list(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN first.")
            return
        if not self.sources:
            self.reload_all_sources()

        self.engine_list = list_engines_across_sources(self.sources)
        display = [f"{eid} — {label} [{src.name}]" for (eid, label, src) in self.engine_list]
        self.engine_combo.configure(values=display)
        if display:
            self.engine_combo_var.set(display[0])
        self.write_log(f"Loaded {len(display)} engines across MAIN + DLC sources.\n")

    def _selected_engine_triplet(self) -> Optional[tuple[int, str, Path]]:
        sel = self.engine_combo_var.get().strip()
        if not sel:
            return None
        try:
            eid = int(sel.split("—", 1)[0].strip())
        except Exception:
            return None
        for t in self.engine_list:
            if t[0] == eid:
                return t
        return None

    def auto_engine_id(self):
        if not self.main_db:
            return
        try:
            self.new_engine_id_var.set(str(suggest_next_engine_id(self.main_db)))
        except Exception:
            self.new_engine_id_var.set("")

    def apply_engine_to_selected_car(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN first.")
            return
        car_row = self.selected_row()
        if not car_row:
            messagebox.showwarning("Missing selection", "Select a car in the Cloner tab first.")
            return
        car_id = int(car_row[2])

        eng = self._selected_engine_triplet()
        if not eng:
            messagebox.showwarning("Missing engine", "Pick an engine in Engine Lab first.")
            return
        engine_id = eng[0]

        backup_path = self.make_backup()
        try:
            updated = set_stock_engine(self.main_db, car_id, engine_id)
        except Exception as e:
            messagebox.showerror("Engine assign failed", str(e))
            return

        self.write_log(
            f"Assigned stock engine ✅\n\n"
            f"CarID: {car_id}\n"
            f"EngineID: {engine_id}\n"
            f"Rows updated: {updated}\n"
            f"Backup: {backup_path}\n"
        )
        messagebox.showinfo("Assigned", f"Assigned EngineID {engine_id} to CarID {car_id}.")

    def clone_selected_engine(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN first.")
            return
        eng = self._selected_engine_triplet()
        if not eng:
            messagebox.showwarning("Missing engine", "Pick an engine first.")
            return
        source_engine_id, _, source_path = eng

        try:
            new_engine_id = int(self.new_engine_id_var.get().strip())
        except Exception:
            messagebox.showerror("Invalid EngineID", "New EngineID must be a number.")
            return

        backup_path = self.make_backup()
        try:
            clone_engine_to_main(source_path, self.main_db, source_engine_id, new_engine_id)
        except Exception as e:
            messagebox.showerror("Clone engine failed", str(e))
            return

        self.refresh_engine_list()
        self.auto_engine_id()

        self.write_log(
            f"Engine cloned ✅\n\n"
            f"Source: {source_path.name} — EngineID {source_engine_id}\n"
            f"New in MAIN: EngineID {new_engine_id}\n"
            f"Backup: {backup_path}\n"
        )
        messagebox.showinfo("Engine cloned", f"Cloned Engine {source_engine_id} → {new_engine_id} into MAIN.")

    def refresh_engine_options(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN first.")
            return

        self.engine_opts = get_engine_editor_options(self.main_db)

        def fill(combo: ttk.Combobox, opts: list[tuple[int, str]], var: tk.StringVar):
            values = [f"{i} — {lbl}" for i, lbl in opts]
            combo.configure(values=values)
            if values and (var.get().strip() == ""):
                var.set(values[0])

        fill(self.asp_combo, self.engine_opts["aspiration"], self.engine_field_vars["AspirationID_Stock"])
        fill(self.cyl_combo, self.engine_opts["cylinder"], self.engine_field_vars["CylinderID"])
        fill(self.cfg_combo, self.engine_opts["config"], self.engine_field_vars["ConfigID"])
        fill(self.vt_combo, self.engine_opts["vtiming"], self.engine_field_vars["VariableTimingID"])

        if not self.sources:
            self.reload_all_sources()
        self.engine_medianames = list_engine_medianames_across_sources(self.sources)
        mn_values = [f"{mn} [{src.name}]" for (mn, src) in self.engine_medianames]
        self.medianame_combo.configure(values=mn_values)
        if mn_values and self.engine_field_vars["MediaName"].get().strip() == "":
            self.engine_field_vars["MediaName"].set(mn_values[0])

        self.write_log("Engine dropdown options refreshed.\n")

    def load_engine_fields(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN first.")
            return
        eng = self._selected_engine_triplet()
        if not eng:
            messagebox.showwarning("Missing engine", "Pick an engine first.")
            return
        engine_id = eng[0]

        try:
            fields = get_engine_fields(self.main_db, engine_id)
        except Exception as e:
            messagebox.showerror("Load failed", str(e))
            return

        def set_by_id(var: tk.StringVar, opts: list[tuple[int, str]], raw_val):
            try:
                vid = int(raw_val)
            except Exception:
                return
            for i, lbl in opts:
                if i == vid:
                    var.set(f"{i} — {lbl}")
                    return
            var.set(str(vid))

        def yn(v) -> str:
            try:
                return "Yes" if int(v) == 1 else "No"
            except Exception:
                return "No"

        set_by_id(self.engine_field_vars["AspirationID_Stock"], self.engine_opts["aspiration"], fields.get("AspirationID_Stock"))
        set_by_id(self.engine_field_vars["CylinderID"], self.engine_opts["cylinder"], fields.get("CylinderID"))
        set_by_id(self.engine_field_vars["ConfigID"], self.engine_opts["config"], fields.get("ConfigID"))
        set_by_id(self.engine_field_vars["VariableTimingID"], self.engine_opts["vtiming"], fields.get("VariableTimingID"))

        self.engine_bool_vars["Carbureted"].set(yn(fields.get("Carbureted", 0)))
        self.engine_bool_vars["Diesel"].set(yn(fields.get("Diesel", 0)))
        self.engine_bool_vars["Rotary"].set(yn(fields.get("Rotary", 0)))

        mn = fields.get("MediaName", "")
        if mn not in (None, ""):
            mn_str = str(mn).strip()
            match = None
            for (m, src) in getattr(self, "engine_medianames", []):
                if m == mn_str:
                    match = f"{m} [{src.name}]"
                    break
            self.engine_field_vars["MediaName"].set(match or mn_str)

        en = fields.get("EngineName", "")
        self.engine_field_vars["EngineName"].set("" if en is None else str(en))

        self.write_log(f"Loaded engine fields from MAIN for EngineID {engine_id}.\n")

    def apply_engine_edits(self):
        if not self.main_db:
            messagebox.showwarning("Missing main SLT", "Select MAIN first.")
            return
        eng = self._selected_engine_triplet()
        if not eng:
            messagebox.showwarning("Missing engine", "Pick an engine first.")
            return
        engine_id = eng[0]

        def parse_id(s: str) -> int | None:
            s = (s or "").strip()
            if not s:
                return None
            try:
                return int(s.split("—", 1)[0].strip())
            except Exception:
                try:
                    return int(s)
                except Exception:
                    return None

        changes = {}
        a = parse_id(self.engine_field_vars["AspirationID_Stock"].get())
        c = parse_id(self.engine_field_vars["CylinderID"].get())
        cfg = parse_id(self.engine_field_vars["ConfigID"].get())
        vt = parse_id(self.engine_field_vars["VariableTimingID"].get())

        if a is not None: changes["AspirationID_Stock"] = a
        if c is not None: changes["CylinderID"] = c
        if cfg is not None: changes["ConfigID"] = cfg
        if vt is not None: changes["VariableTimingID"] = vt

        for k in ["Carbureted", "Diesel", "Rotary"]:
            changes[k] = 1 if self.engine_bool_vars[k].get() == "Yes" else 0

        mn_sel = self.engine_field_vars["MediaName"].get().strip()
        if mn_sel:
            mn_val = mn_sel.split("[", 1)[0].strip()
            if mn_val:
                changes["MediaName"] = mn_val

        en_txt = self.engine_field_vars["EngineName"].get()
        if en_txt is not None:
            changes["EngineName"] = str(en_txt)

        backup_path = self.make_backup()
        try:
            n = update_engine_fields(self.main_db, engine_id, changes)
        except Exception as e:
            messagebox.showerror("Apply failed", str(e))
            return

        self.write_log(
            f"Engine updated ✅\n\n"
            f"EngineID: {engine_id}\n"
            f"Rows updated: {n}\n"
            f"Backup: {backup_path}\n\n"
            + "\n".join([f"- {k} = {v}" for k, v in changes.items()])
        )
        messagebox.showinfo("Engine updated", f"Updated EngineID {engine_id} in MAIN.")


if __name__ == "__main__":
    App().mainloop()
