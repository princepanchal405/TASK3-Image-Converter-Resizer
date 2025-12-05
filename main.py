# main.py
import os
import platform
import subprocess
import threading
from pathlib import Path
from tkinter import (
    Tk, Label, Button, Entry, StringVar, IntVar, BooleanVar,
    filedialog, ttk, Checkbutton, OptionMenu, Frame, LEFT, RIGHT, W, E, N, S, Text, END
)
from PIL import Image, ImageTk, ImageDraw, ImageFont, UnidentifiedImageError

SUPPORTED_EXT = ('.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tiff')


def ensure_output_dir(path):
    Path(path).mkdir(parents=True, exist_ok=True)


def open_folder(path):
    try:
        if platform.system() == "Windows":
            os.startfile(path)
        elif platform.system() == "Darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass


def human_readable_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024.0:
            return f"{n:3.1f}{unit}"
        n /= 1024.0
    return f"{n:.1f}TB"


def add_watermark(img: Image.Image, text: str):
    if not text:
        return img
    # Simple watermark at bottom-right with semi-transparent text
    drawable = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", max(14, int(min(img.size) / 20)))
    except Exception:
        font = ImageFont.load_default()
    text_w, text_h = drawable.textsize(text, font=font)
    padding = 8
    x = img.width - text_w - padding
    y = img.height - text_h - padding
    # draw shadow
    drawable.text((x+1, y+1), text, fill=(0,0,0,128), font=font)
    drawable.text((x, y), text, fill=(255,255,255,200), font=font)
    return img


def process_image(in_path, out_dir, target_format, width, height, keep_aspect, quality, watermark_text,
                  do_convert, do_resize, do_compress, auto_rename):
    """
    Processes a single image according to options.
    Returns (ok:bool, msg:str, out_path_or_error).
    """
    try:
        img = Image.open(in_path)
    except UnidentifiedImageError:
        return False, "Not an image", in_path

    ow, oh = img.size
    new_img = img

    # Resize if requested
    if do_resize and (width or height):
        if keep_aspect:
            if width and height:
                w_ratio = width / ow
                h_ratio = height / oh
                ratio = min(w_ratio, h_ratio)
                new_w = max(1, int(ow * ratio))
                new_h = max(1, int(oh * ratio))
            elif width:
                ratio = width / ow
                new_w = width
                new_h = max(1, int(oh * ratio))
            else:
                ratio = height / oh
                new_h = height
                new_w = max(1, int(ow * ratio))
        else:
            new_w = width if width else ow
            new_h = height if height else oh
        try:
            new_img = new_img.resize((new_w, new_h), Image.LANCZOS)
        except Exception as e:
            return False, f"Resize error: {e}", in_path

    # Watermark if requested
    if watermark_text:
        try:
            # Ensure image is editable (RGBA or RGB)
            if new_img.mode not in ("RGBA", "RGB"):
                new_img = new_img.convert("RGBA")
            # Add watermark on a copy to preserve original
            new_img = new_img.copy()
            new_img = add_watermark(new_img, watermark_text)
        except Exception as e:
            return False, f"Watermark error: {e}", in_path

    # Determine output filename & format
    in_path = Path(in_path)
    out_name = in_path.stem + f".{target_format.lower()}"
    out_path = Path(out_dir) / out_name

    # Handle overwrite / auto-rename
    if auto_rename:
        counter = 1
        base = out_path.stem
        suffix = out_path.suffix
        while out_path.exists():
            out_path = Path(out_dir) / f"{base}_{counter}{suffix}"
            counter += 1

    save_kwargs = {}
    fmt = target_format.lower()

    # If user disabled convert, keep original extension & format
    if not do_convert:
        fmt = in_path.suffix.lstrip(".").lower()
        # keep extension as original
        out_name = in_path.name
        out_path = Path(out_dir) / out_name
        if auto_rename:
            counter = 1
            base = out_path.stem
            suffix = out_path.suffix
            while out_path.exists():
                out_path = Path(out_dir) / f"{base}_{counter}{suffix}"
                counter += 1

    # Prepare for saving depending on format
    try:
        if fmt in ("jpg", "jpeg"):
            # JPEG doesn't support alpha; flatten on white
            if new_img.mode in ("RGBA", "LA") or (new_img.mode == "P" and "transparency" in new_img.info):
                bg = Image.new("RGB", new_img.size, (255, 255, 255))
                alpha = new_img.split()[-1] if new_img.mode == "RGBA" else None
                bg.paste(new_img, mask=alpha)
                new_img = bg
            else:
                new_img = new_img.convert("RGB")
            if do_compress:
                save_kwargs.update({"quality": int(quality), "optimize": True})
        elif fmt == "png":
            if do_compress:
                save_kwargs.update({"optimize": True, "compress_level": 6})
            # keep RGBA if present
        elif fmt == "webp":
            if do_compress:
                save_kwargs.update({"quality": int(quality), "method": 6})
        # For other formats, keep defaults

        new_img.save(out_path, format=fmt.upper(), **save_kwargs)
        size = out_path.stat().st_size
        return True, f"Saved ({human_readable_size(size)})", str(out_path)
    except Exception as e:
        return False, f"Save error: {e}", in_path


class App:
    def __init__(self, root):
        self.root = root
        root.title("Image Converter & Resizer - PRO")
        root.geometry("880x640")

        # State
        self.files = []
        self.output_dir = str(Path.cwd() / "output")
        ensure_output_dir(self.output_dir)

        # Top: selection & buttons
        top_frame = Frame(root)
        top_frame.grid(row=0, column=0, padx=10, pady=8, sticky=W+E)
        Label(top_frame, text="Selected:").grid(row=0, column=0, sticky=W)
        self.lbl_files = Label(top_frame, text="(none)", anchor=W, width=80)
        self.lbl_files.grid(row=0, column=1, columnspan=4, sticky=W, padx=6)

        Button(top_frame, text="Select Files", command=self.select_files).grid(row=1, column=0, padx=4, pady=4)
        Button(top_frame, text="Select Folder", command=self.select_folder).grid(row=1, column=1, padx=4)
        Button(top_frame, text="Select Output Folder", command=self.select_output).grid(row=1, column=2, padx=4)
        Button(top_frame, text="Open Output Folder", command=lambda: open_folder(self.output_dir)).grid(row=1, column=3, padx=4)

        # Left: preview + info
        preview_frame = Frame(root, relief="ridge", bd=1)
        preview_frame.grid(row=1, column=0, rowspan=2, padx=10, pady=6, sticky=N+S+W)
        Label(preview_frame, text="Preview").pack()
        self.preview_label = Label(preview_frame, width=360, height=260)
        self.preview_label.pack(padx=6, pady=6)
        self.info_label = Label(preview_frame, text="", fg="gray", wraplength=340, justify=LEFT)
        self.info_label.pack(padx=6, pady=(0,6))

        # Right: options
        opts_frame = Frame(root, relief="ridge", bd=1)
        opts_frame.grid(row=1, column=1, sticky=N+S+E+W, padx=10, pady=6)
        Label(opts_frame, text="Options", font=("Helvetica", 10, "bold")).grid(row=0, column=0, columnspan=4, sticky=W, pady=4)

        Label(opts_frame, text="Format:").grid(row=1, column=0, sticky=W, padx=6)
        self.format_var = StringVar(value="jpg")
        fmt_menu = OptionMenu(opts_frame, self.format_var, *["jpg", "png", "webp"])
        fmt_menu.grid(row=1, column=1, sticky=W)

        Label(opts_frame, text="Width:").grid(row=2, column=0, sticky=W, padx=6, pady=4)
        self.width_var = IntVar(value=0)
        Entry(opts_frame, textvariable=self.width_var, width=10).grid(row=2, column=1, sticky=W)

        Label(opts_frame, text="Height:").grid(row=2, column=2, sticky=W, padx=6)
        self.height_var = IntVar(value=0)
        Entry(opts_frame, textvariable=self.height_var, width=10).grid(row=2, column=3, sticky=W)

        self.keep_aspect_var = BooleanVar(value=True)
        Checkbutton(opts_frame, text="Keep aspect ratio", variable=self.keep_aspect_var).grid(row=3, column=0, columnspan=2, sticky=W, padx=6)

        # Convert/Resize/Compress toggles
        self.do_convert_var = BooleanVar(value=True)
        self.do_resize_var = BooleanVar(value=True)
        self.do_compress_var = BooleanVar(value=True)
        Checkbutton(opts_frame, text="Convert", variable=self.do_convert_var).grid(row=4, column=0, sticky=W, padx=6)
        Checkbutton(opts_frame, text="Resize", variable=self.do_resize_var).grid(row=4, column=1, sticky=W)
        Checkbutton(opts_frame, text="Compress", variable=self.do_compress_var).grid(row=4, column=2, sticky=W)

        Label(opts_frame, text="Quality (JPEG/WebP):").grid(row=5, column=0, sticky=W, padx=6, pady=6)
        self.quality_var = IntVar(value=85)
        self.quality_scale = ttk.Scale(opts_frame, from_=10, to=95, variable=self.quality_var, orient='horizontal', length=220)
        self.quality_scale.grid(row=5, column=1, columnspan=3, sticky=W)

        # Auto rename + recursive + watermark
        self.auto_rename_var = BooleanVar(value=True)
        self.recursive_var = BooleanVar(value=False)
        self.watermark_var = BooleanVar(value=False)
        Checkbutton(opts_frame, text="Auto-rename to avoid overwrite", variable=self.auto_rename_var).grid(row=6, column=0, columnspan=3, sticky=W, padx=6)
        Checkbutton(opts_frame, text="Recursive (include subfolders)", variable=self.recursive_var).grid(row=7, column=0, columnspan=2, sticky=W, padx=6)
        Checkbutton(opts_frame, text="Add watermark text", variable=self.watermark_var, command=self._toggle_watermark).grid(row=8, column=0, columnspan=2, sticky=W, padx=6)

        Label(opts_frame, text="Watermark:").grid(row=9, column=0, sticky=W, padx=6, pady=(4,0))
        self.watermark_text_var = StringVar(value="")
        self.watermark_entry = Entry(opts_frame, textvariable=self.watermark_text_var, width=30, state="disabled")
        self.watermark_entry.grid(row=9, column=1, columnspan=3, sticky=W)

        # Process / Progress
        Button(opts_frame, text="Process", command=self.start_processing, width=14).grid(row=10, column=0, pady=12)
        Button(opts_frame, text="Clear Log", command=self.clear_log).grid(row=10, column=1)
        # Progress bar
        self.progress = ttk.Progressbar(opts_frame, length=420, mode='determinate')
        self.progress.grid(row=11, column=0, columnspan=4, pady=(4,8))

        # Bottom: log area
        log_frame = Frame(root, relief="ridge", bd=1)
        log_frame.grid(row=2, column=0, columnspan=2, padx=10, pady=(0,10), sticky=W+E)
        Label(log_frame, text="Log").pack(anchor=W)
        self.log_box = Text(log_frame, height=10, wrap="word")
        self.log_box.pack(fill="both", expand=True, padx=6, pady=6)

        # Bind format change to disable quality for PNG
        self.format_var.trace_add("write", self._on_format_change)

    # ---------- UI helpers ----------
    def _on_format_change(self, *args):
        fmt = self.format_var.get().lower()
        if fmt == "png":
            # Disable quality scale (PNG compress level handled internally)
            self.quality_scale.state(["disabled"])
        else:
            try:
                self.quality_scale.state(["!disabled"])
            except Exception:
                pass

    def _toggle_watermark(self):
        if self.watermark_var.get():
            self.watermark_entry.configure(state="normal")
        else:
            self.watermark_entry.configure(state="disabled")

    def _log(self, *lines):
        for ln in lines:
            self.log_box.insert(END, str(ln) + "\n")
        self.log_box.see(END)

    def clear_log(self):
        self.log_box.delete("1.0", END)

    # ---------- File selection ----------
    def select_files(self):
        paths = filedialog.askopenfilenames(title="Select images",
                                            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp *.tiff"), ("All files", "*.*")])
        if paths:
            self.files = list(paths)
            self.lbl_files.configure(text=f"{len(self.files)} files selected")
            if len(self.files) == 1:
                self.show_preview(self.files[0])
            else:
                self.clear_preview()
            self._log(f"Selected {len(self.files)} files")
        else:
            self.files = []
            self.lbl_files.configure(text="(none)")
            self.clear_preview()

    def select_folder(self):
        folder = filedialog.askdirectory(title="Select folder with images")
        if folder:
            # collect files (non-recursive by default)
            files = []
            p = Path(folder)
            if self.recursive_var.get():
                for f in p.rglob("*"):
                    if f.suffix.lower() in SUPPORTED_EXT:
                        files.append(str(f))
            else:
                for f in p.iterdir():
                    if f.suffix.lower() in SUPPORTED_EXT:
                        files.append(str(f))
            self.files = files
            self.lbl_files.configure(text=f"{len(self.files)} files from folder")
            self.clear_preview()
            self._log(f"Selected folder '{folder}' -> {len(self.files)} files")

    def select_output(self):
        folder = filedialog.askdirectory(title="Select output folder")
        if folder:
            self.output_dir = folder
            ensure_output_dir(folder)
            self.status_update(f"Output: {folder}")

    # ---------- Preview ----------
    def show_preview(self, path):
        try:
            img = Image.open(path)
            # Resize preview nicely preserving aspect
            preview = img.copy()
            preview.thumbnail((360, 260))
            self.preview_img = ImageTk.PhotoImage(preview)
            self.preview_label.configure(image=self.preview_img)
            self.info_label.configure(text=f"File: {Path(path).name} | Format: {img.format} | Size: {img.size} | Mode: {img.mode}")
        except Exception as e:
            self.preview_label.configure(text="Preview not available")
            self.info_label.configure(text=f"Preview error: {e}")

    def clear_preview(self):
        self.preview_label.configure(image="")
        self.info_label.configure(text="")

    def status_update(self, text):
        self._log(text)

    # ---------- Processing ----------
    def start_processing(self):
        if not self.files:
            self._log("No files selected to process.")
            return
        # disable UI action button
        # run worker
        self.clear_log()
        t = threading.Thread(target=self._process_all_thread, daemon=True)
        t.start()

    def _collect_files_with_recursive_option(self):
        # If files list came from select_folder when recursive was off, it's already correct.
        # But if user selected a folder and toggles recursive after, allow processing accordingly.
        # We'll expand any directories in self.files and include files within.
        final_files = []
        for p in self.files:
            pth = Path(p)
            if pth.is_dir():
                if self.recursive_var.get():
                    for f in pth.rglob("*"):
                        if f.suffix.lower() in SUPPORTED_EXT:
                            final_files.append(str(f))
                else:
                    for f in pth.iterdir():
                        if f.suffix.lower() in SUPPORTED_EXT:
                            final_files.append(str(f))
            else:
                final_files.append(str(pth))
        return final_files

    def _process_all_thread(self):
        files = self._collect_files_with_recursive_option()
        if not files:
            self._log("No valid image files found.")
            return

        total = len(files)
        self.progress['value'] = 0
        self.progress['maximum'] = total

        success = 0
        errors = 0

        fmt = self.format_var.get()
        width = int(self.width_var.get() or 0)
        height = int(self.height_var.get() or 0)
        keep_aspect = bool(self.keep_aspect_var.get())
        quality = int(self.quality_var.get() or 85)
        watermark_text = self.watermark_text_var.get() if self.watermark_var.get() else ""
        auto_rename = bool(self.auto_rename_var.get())

        do_convert = bool(self.do_convert_var.get())
        do_resize = bool(self.do_resize_var.get())
        do_compress = bool(self.do_compress_var.get())

        self._log(f"Starting processing {total} files...")
        for i, f in enumerate(files, start=1):
            self._log(f"[{i}/{total}] -> {f}")
            ok, msg, out = process_image(
                f, self.output_dir,
                fmt, width, height, keep_aspect, quality,
                watermark_text, do_convert, do_resize, do_compress, auto_rename
            )
            if ok:
                success += 1
                self._log(f"    ✔ {msg}: {out}")
            else:
                errors += 1
                self._log(f"    ✖ {msg}: {out}")
            self.progress['value'] = i

        self._log(f"Done. Success: {success}, Errors: {errors}")
        # Auto-open output folder if there were saved files
        if success > 0:
            try:
                open_folder(self.output_dir)
            except Exception:
                pass


if __name__ == "__main__":
    root = Tk()
    app = App(root)
    root.mainloop()
