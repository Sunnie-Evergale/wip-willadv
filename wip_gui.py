#!/usr/bin/env python3
"""
WIP Format Tool - GUI Version

A graphical interface for decoding/encoding WIP files.
"""

import tkinter as tk
from tkinter import ttk, filedialog, scrolledtext, messagebox
import threading
import os
import sys
from pathlib import Path

# Import the core functions from wip_tool
from wip_tool import (
    decode_wip, encode_wip, split_wip, merge_wip,
    show_info, read_wip
)


class WIPGui:
    def __init__(self, root):
        self.root = root
        self.root.title("WIP Tool")
        self.root.geometry("700x500")
        self.root.minsize(600, 400)

        # Variables
        self.input_path = tk.StringVar()
        self.output_path = tk.StringVar()
        self.lazy_var = tk.BooleanVar(value=False)
        self.incremental_var = tk.BooleanVar(value=True)
        self.operation = tk.StringVar(value="auto")

        self.create_widgets()

    def create_widgets(self):
        # Main frame with padding
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.pack(fill=tk.BOTH, expand=True)

        # Input section
        input_frame = ttk.LabelFrame(main_frame, text="Input", padding="5")
        input_frame.pack(fill=tk.X, pady=(0, 5))

        ttk.Label(input_frame, text="WIP file (for decode/split) or folder (for encode/merge):").pack(anchor=tk.W)
        input_row = ttk.Frame(input_frame)
        input_row.pack(fill=tk.X, pady=2)

        ttk.Entry(input_row, textvariable=self.input_path).pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(input_row, text="File...", command=self.browse_file).pack(side=tk.LEFT, padx=(5, 0))
        ttk.Button(input_row, text="Folder...", command=self.browse_folder).pack(side=tk.LEFT, padx=(2, 0))

        # Output section
        output_frame = ttk.LabelFrame(main_frame, text="Output (optional)", padding="5")
        output_frame.pack(fill=tk.X, pady=5)

        ttk.Label(output_frame, text="Output folder or WIP file:").pack(anchor=tk.W)
        output_row = ttk.Frame(output_frame)
        output_row.pack(fill=tk.X, pady=2)

        ttk.Entry(output_row, textvariable=self.output_path).pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(output_row, text="Browse...", command=self.browse_output).pack(side=tk.LEFT, padx=(5, 0))

        # Operation selection
        op_frame = ttk.LabelFrame(main_frame, text="Operation", padding="5")
        op_frame.pack(fill=tk.X, pady=5)

        ttk.Radiobutton(op_frame, text="Auto-detect", variable=self.operation, value="auto").pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(op_frame, text="Decode", variable=self.operation, value="decode").pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(op_frame, text="Encode", variable=self.operation, value="encode").pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(op_frame, text="Split", variable=self.operation, value="split").pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(op_frame, text="Merge", variable=self.operation, value="merge").pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(op_frame, text="Info", variable=self.operation, value="info").pack(side=tk.LEFT, padx=5)

        # Options
        options_frame = ttk.LabelFrame(main_frame, text="Options (for encoding)", padding="5")
        options_frame.pack(fill=tk.X, pady=5)

        ttk.Checkbutton(options_frame, text="Lazy matching (better compression, slower)",
                       variable=self.lazy_var).pack(side=tk.LEFT, padx=5)
        ttk.Checkbutton(options_frame, text="Incremental (needs original WIP in folder)",
                       variable=self.incremental_var).pack(side=tk.LEFT, padx=5)

        # Buttons
        button_frame = ttk.Frame(main_frame)
        button_frame.pack(fill=tk.X, pady=10)

        ttk.Button(button_frame, text="Run", command=self.run_operation).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="Clear Log", command=self.clear_log).pack(side=tk.LEFT, padx=5)

        # Progress bar
        self.progress = ttk.Progressbar(main_frame, mode='indeterminate')
        self.progress.pack(fill=tk.X, pady=5)

        # Log output
        log_frame = ttk.LabelFrame(main_frame, text="Log", padding="5")
        log_frame.pack(fill=tk.BOTH, expand=True, pady=5)

        self.log_text = scrolledtext.ScrolledText(log_frame, height=10, state='disabled')
        self.log_text.pack(fill=tk.BOTH, expand=True)

        # Status bar
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(main_frame, textvariable=self.status_var, relief=tk.SUNKEN).pack(fill=tk.X, pady=(5, 0))

    def browse_file(self):
        """Browse for WIP file."""
        path = filedialog.askopenfilename(
            title="Select WIP file",
            filetypes=[("WIP files", "*.wip"), ("All files", "*.*")]
        )
        if path:
            self.input_path.set(path)
            # Auto-suggest output folder
            output = os.path.splitext(path)[0]
            self.output_path.set(output)

    def browse_folder(self):
        """Browse for folder (for encoding)."""
        path = filedialog.askdirectory(title="Select folder with TGA and INI files")
        if path:
            self.input_path.set(path)
            # Auto-suggest output WIP file
            ini_files = list(Path(path).glob('*.ini'))
            if ini_files:
                base = ini_files[0].stem
                self.output_path.set(os.path.join(path, f'{base}.wip'))

    def browse_output(self):
        """Browse for output path."""
        op = self.operation.get()
        if op in ("encode", "merge"):
            path = filedialog.asksaveasfilename(
                title="Select output WIP file",
                defaultextension=".wip",
                filetypes=[("WIP files", "*.wip"), ("All files", "*.*")]
            )
        else:
            path = filedialog.askdirectory(title="Select output folder")
        if path:
            self.output_path.set(path)

    def log(self, message):
        """Append message to log."""
        self.log_text.config(state='normal')
        self.log_text.insert(tk.END, message + '\n')
        self.log_text.see(tk.END)
        self.log_text.config(state='disabled')

    def clear_log(self):
        """Clear the log."""
        self.log_text.config(state='normal')
        self.log_text.delete(1.0, tk.END)
        self.log_text.config(state='disabled')

    def run_operation(self):
        """Run the selected operation in a background thread."""
        input_path = self.input_path.get().strip()
        output_path = self.output_path.get().strip()
        op = self.operation.get()

        if not input_path:
            messagebox.showerror("Error", "Please select an input file or folder")
            return

        if not os.path.exists(input_path):
            messagebox.showerror("Error", f"Input path does not exist: {input_path}")
            return

        # Start progress bar and disable run button
        self.progress.start()
        self.status_var.set("Running...")

        # Run in background thread
        thread = threading.Thread(target=self._run_operation_thread, args=(input_path, output_path, op))
        thread.daemon = True
        thread.start()

    def _run_operation_thread(self, input_path, output_path, op):
        """Run operation in background thread."""
        try:
            input_is_wip = input_path.endswith('.wip') and os.path.isfile(input_path)
            input_is_folder = os.path.isdir(input_path)

            # Determine operation
            if op == "auto":
                if input_is_wip:
                    if output_path:
                        op = "decode"
                    else:
                        op = "auto_decode"
                elif input_is_folder:
                    op = "encode"
                else:
                    self.root.after(0, lambda: self.log("Cannot determine operation"))
                    return

            # Capture print output by redirecting to a StringIO
            import io
            old_stdout = sys.stdout
            buffer = io.StringIO()

            try:
                sys.stdout = buffer

                # Execute operation
                if op == "auto_decode":
                    output = os.path.splitext(input_path)[0]
                    print(f"Auto-decode: {input_path} -> {output}/")
                    decode_wip(input_path, output)

                elif op == "decode":
                    if not output_path:
                        output_path = os.path.splitext(input_path)[0]
                    decode_wip(input_path, output_path)

                elif op == "encode":
                    if not output_path:
                        ini_files = list(Path(input_path).glob('*.ini'))
                        if ini_files:
                            base = ini_files[0].stem
                            output_path = f'{base}.wip'
                        else:
                            print("Error: No INI file found in folder")
                            return
                    if os.path.isdir(output_path) or not output_path.endswith('.wip'):
                        output_path = output_path.rstrip('/\\') + '.wip'
                    encode_wip(input_path, output_path,
                              lazy=self.lazy_var.get(),
                              incremental=self.incremental_var.get())

                elif op == "split":
                    if not output_path:
                        output_path = os.path.splitext(input_path)[0] + '_split'
                    split_wip(input_path, output_path)

                elif op == "merge":
                    if not output_path:
                        output_path = 'merged.wip'
                    if os.path.isdir(output_path) or not output_path.endswith('.wip'):
                        output_path = output_path.rstrip('/\\') + '.wip'
                    merge_wip(input_path, output_path)

                elif op == "info":
                    show_info(input_path)

            finally:
                sys.stdout = old_stdout
                output = buffer.getvalue()

            # Update log in main thread
            self.root.after(0, lambda: self._operation_complete(output, None))

        except Exception as e:
            error_msg = str(e)
            self.root.after(0, lambda: self._operation_complete("", error_msg))

    def _operation_complete(self, output, error):
        """Called when operation completes."""
        self.progress.stop()

        if error:
            self.status_var.set("Error")
            self.log(f"Error: {error}")
            messagebox.showerror("Error", error)
        else:
            self.status_var.set("Done")
            self.log(output)
            messagebox.showinfo("Done", "Operation completed successfully")


def main():
    root = tk.Tk()
    app = WIPGui(root)
    root.mainloop()


if __name__ == '__main__':
    main()
