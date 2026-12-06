#!/usr/bin/env python3
"""Gira HomeServer Recovery: one window with four tabs for steps 02 (decode), 03 (reconstruct), 06 (convert 4.4 to
4.13) and 04 (compare). It runs the same command lines as the README describes and shows their output; it has no logic of
its own (see gui_core.py). Nothing is sent to a HomeServer.

  Double-click Gira-Recovery.bat, or: python3 recovery_gui.py      (--self-test runs the offline tests)
"""
import os
import pathlib
import queue
import subprocess
import sys
import threading

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gui_core as core  # noqa: E402

COLOURS = {'ok': '#1b7a1b', 'next': '#1f4e9c', 'warn': '#a05a00', 'error': '#b00020', 'busy': '#333333'}


def open_folder(path):
    p = pathlib.Path(path)
    p.mkdir(parents=True, exist_ok=True)
    if os.name == 'nt':
        os.startfile(str(p))                            # noqa: the user's own folder in Explorer
    else:
        subprocess.Popen(['xdg-open', str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class App:
    def __init__(self, root):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk = tk, ttk
        self.root = root
        root.title('Gira HomeServer Recovery')
        root.minsize(760, 600)
        self.proc, self.lines, self.buttons = None, queue.Queue(), []
        book = ttk.Notebook(root)
        book.pack(fill='x', padx=8, pady=(8, 4))
        self.decode_tab(book)
        self.reconstruct_tab(book)
        self.convert_tab(book)
        self.compare_tab(book)

        bottom = ttk.Frame(root)
        bottom.pack(fill='both', expand=True, padx=8, pady=(0, 8))
        bar = ttk.Frame(bottom)
        bar.pack(fill='x')
        self.progress = ttk.Progressbar(bar, mode='determinate')
        self.progress.pack(side='left', fill='x', expand=True)
        self.stop_button = ttk.Button(bar, text='Stop', command=self.stop, state='disabled')
        self.stop_button.pack(side='left', padx=(6, 0))
        self.status = tk.Label(bottom, text='Ready.', anchor='w', justify='left', wraplength=720)
        self.status.pack(fill='x', pady=4)
        self.log = tk.Text(bottom, height=14, wrap='word', state='disabled')
        scroll = ttk.Scrollbar(bottom, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.log.pack(fill='both', expand=True)
        root.protocol('WM_DELETE_WINDOW', self.close)

    def close(self):
        from tkinter import messagebox
        if self.proc and self.proc.poll() is None:
            if not messagebox.askyesno('Gira HomeServer Recovery', 'A tool is still running. Stop it and close?'):
                return
            self.proc.terminate()
        self.root.destroy()

    # ---- form helpers
    def row(self, frame, label, var, kind, r, hint=None, extra=None):
        ttk = self.ttk
        ttk.Label(frame, text=label).grid(row=r, column=0, sticky='w', pady=2)
        ttk.Entry(frame, textvariable=var, width=62).grid(row=r, column=1, sticky='we', pady=2)
        ttk.Button(frame, text='Browse…', command=lambda: self.browse(var, kind)).grid(row=r, column=2, padx=(4, 0))
        if extra:
            ttk.Button(frame, text=extra[0], command=extra[1]).grid(row=r, column=3, padx=(4, 0))
        if hint:
            ttk.Label(frame, text=hint, foreground='#666666').grid(row=r + 1, column=1, columnspan=3, sticky='w')

    def browse(self, var, kind):
        from tkinter import filedialog
        start = var.get() and pathlib.Path(var.get())
        folder = str(start if start and start.is_dir() else start.parent if start else pathlib.Path.home())
        if kind == 'folder':
            path = filedialog.askdirectory(initialdir=folder)
        elif kind == 'save':
            path = filedialog.asksaveasfilename(initialdir=folder, initialfile=start.name if start else '',
                                                defaultextension='.json', filetypes=[('JSON', '*.json')])
        else:
            path = filedialog.askopenfilename(initialdir=folder, filetypes=kind)
        if path:
            var.set(os.path.normpath(path))

    def frame(self, book, title):
        f = self.ttk.Frame(book, padding=10)
        f.columnconfigure(1, weight=1)
        book.add(f, text=title)
        return f

    def button(self, frame, text, command, r, c=1):
        b = self.ttk.Button(frame, text=text, command=command)
        b.grid(row=r, column=c, sticky='w', pady=(10, 0))
        self.buttons.append(b)
        return b

    @staticmethod
    def text(path):
        return str(path) if path else ''

    # ---- tab 0: step 02
    def decode_tab(self, book):
        tk = self.tk
        f = self.frame(book, 'Decode')
        self.d_prg, self.d_json = tk.StringVar(), tk.StringVar()
        self.d_prg.trace_add('write', lambda *_: self.d_prg.get() and self.d_json.set(
            str(core.decode_json(self.d_prg.get()))))
        self.row(f, 'PRG.DAT', self.d_prg, [('PRG.DAT', '*.dat *.DAT'), ('All', '*')], 0,
                 'the program download of your HomeServer (step 01)')
        self.row(f, 'Save JSON as', self.d_json, 'save', 2, 'a new file; nothing is overwritten')
        self.button(f, 'Convert', self.decode, 4)

    def decode(self):
        from tkinter import messagebox
        if not self.require({'PRG.DAT': self.d_prg, 'Save JSON as': self.d_json}, files=('PRG.DAT',)):
            return
        if pathlib.Path(self.d_json.get()).exists():
            messagebox.showerror('Gira HomeServer Recovery', 'This file already exists; choose a new name:\n%s'
                                 % self.d_json.get())
            return
        self.run('decode', core.decode_command(self.d_prg.get(), self.d_json.get()))

    # ---- tab 1: step 03
    def reconstruct_tab(self, book):
        tk = self.tk
        f = self.frame(book, 'Reconstruct')
        self.r_source, self.r_template = tk.StringVar(), tk.StringVar()
        self.r_expert = tk.StringVar(value=self.text(core.expert_folder('4.4')))
        self.r_supplied, self.r_name = tk.StringVar(), tk.StringVar(value='Recovered')
        self.r_out = tk.StringVar(value=self.text(core.documents_folder('4.4', 'Projekte')))
        self.r_rebuild = tk.BooleanVar(value=True)
        self.r_source.trace_add('write', lambda *_: self.r_source.get() and self.r_supplied.set(
            str(core.work_folder(self.r_source.get()) / 'dependencies')))
        self.row(f, 'Program download', self.r_source, [('PRG.DAT or HST', '*.dat *.DAT *.hst'), ('All', '*')], 0,
                 'PRG.DAT of the HomeServer, or an HST')
        self.row(f, 'Template project', self.r_template, [('Expert project', '*.hs3')], 2,
                 'a project you made in Expert from its vendor sample (Mustervorlage)')
        self.row(f, 'Expert folder', self.r_expert, 'folder', 4, 'program folder of HS+FS Experte 4.4')
        self.row(f, 'Supplied files', self.r_supplied, 'folder', 6,
                 'one folder for everything you supply: hsl\\, designs\\, quadclient\\ (made on the first run)',
                 extra=('Open', lambda: self.r_supplied.get() and open_folder(self.r_supplied.get())))
        self.row(f, 'Project folder', self.r_out, 'folder', 8, 'where Expert keeps its projects')
        self.ttk.Label(f, text='Project name').grid(row=10, column=0, sticky='w', pady=2)
        self.ttk.Entry(f, textvariable=self.r_name, width=30).grid(row=10, column=1, sticky='w', pady=2)
        self.ttk.Label(f, text='If something is missing').grid(row=11, column=0, sticky='w', pady=(6, 0))
        opts = self.ttk.Frame(f)
        opts.grid(row=11, column=1, columnspan=3, sticky='w', pady=(6, 0))
        self.ttk.Radiobutton(opts, text='rebuild it from the input', variable=self.r_rebuild, value=True).pack(side='left')
        self.ttk.Radiobutton(opts, text='stop, I will supply it', variable=self.r_rebuild,
                             value=False).pack(side='left', padx=(12, 0))
        buttons = self.ttk.Frame(f)
        buttons.grid(row=12, column=1, columnspan=3, sticky='w')
        for text, cmd in (('1. Generate project', self.generate), ('2. Audit saved HST…', self.audit_saved)):
            b = self.ttk.Button(buttons, text=text, command=cmd)
            b.pack(side='left', padx=(0, 8), pady=(10, 0))
            self.buttons.append(b)

    def generate(self):
        need = {'Program download': self.r_source, 'Template project': self.r_template, 'Project folder': self.r_out,
                'Project name': self.r_name}
        if not self.require(need, files=('Program download', 'Template project')):
            return
        src = self.r_source.get()
        self.run('reconstruct', core.reconstruct_command(
            src, self.r_template.get(), self.r_out.get(), self.r_name.get().strip(), core.work_folder(src),
            self.r_expert.get() or None, self.r_supplied.get() or None, rebuild=self.r_rebuild.get()))

    def audit_saved(self):
        from tkinter import filedialog, messagebox
        if not self.require({'Program download': self.r_source}, files=('Program download',)):
            return
        work = core.work_folder(self.r_source.get())
        if not (work / 'report.json').is_file():
            messagebox.showerror('Gira HomeServer Recovery', 'Generate the project first (button 1).')
            return
        hst = filedialog.askopenfilename(title='The HST you saved in Expert', filetypes=[('HST', '*.hst')])
        if not hst:
            return
        checked = messagebox.askyesno('Expert check', 'Did Check (Prüfen) in Expert report "No errors found" '
                                                      '(Keine Fehler gefunden)?')
        self.run('reconstruct', core.resume_command(work, os.path.normpath(hst), checked))

    # ---- tab 2: step 06
    def convert_tab(self, book):
        tk = self.tk
        f = self.frame(book, 'Convert 4.4 → 4.13')
        self.c_hs3, self.c_blank = tk.StringVar(), tk.StringVar()
        self.c_out = tk.StringVar(value=self.text(core.documents_folder('4.13', 'Projekte')))
        self.row(f, 'Expert 4.4 project', self.c_hs3, [('Expert 4.4 project', '*.hs3')], 0,
                 'the .hs3 file; its project folder must be next to it')
        self.row(f, 'Blank 4.13 project', self.c_blank, [('Expert 4.13 project', '*.hs4')], 2,
                 'a new, empty project saved by Expert 4.13')
        self.row(f, 'Output folder', self.c_out, 'folder', 4, 'nothing is overwritten')
        self.c_import = tk.BooleanVar(value=False)
        self.ttk.Checkbutton(f, variable=self.c_import, text='Add the QuadClient templates and plug-ins that Expert '
                             '4.13 lacks (only adds, never replaces)').grid(row=6, column=1, columnspan=3, sticky='w')
        self.button(f, 'Convert', self.convert, 7)

    def convert(self):
        if not self.require({'Expert 4.4 project': self.c_hs3, 'Blank 4.13 project': self.c_blank,
                             'Output folder': self.c_out}, files=('Expert 4.4 project', 'Blank 4.13 project')):
            return
        from tkinter import messagebox
        quad = core.documents_folder('4.13', 'quad')
        if self.c_import.get() and not quad.is_dir():
            messagebox.showerror('Gira HomeServer Recovery', 'Expert 4.13 QuadClient folder not found:\n%s' % quad)
            return
        self.run('convert', core.convert_command(self.c_hs3.get(), self.c_blank.get(), self.c_out.get(),
                                                 quad if quad.is_dir() else None, self.c_import.get()))

    # ---- tab 3: step 04
    def compare_tab(self, book):
        tk = self.tk
        f = self.frame(book, 'Compare')
        self.k_export, self.k_reference = tk.StringVar(), tk.StringVar()
        self.k_mode = tk.StringVar(value='')
        for v in (self.k_export, self.k_reference):
            v.trace_add('write', lambda *_: self.compare_mode())
        hst = [('HST', '*.hst'), ('All', '*')]
        self.row(f, 'Export (HST)', self.k_export, hst, 0, 'the HST saved by Expert')
        self.row(f, 'Reference', self.k_reference, [('PRG.DAT or HST', '*.dat *.DAT *.hst'), ('All', '*')], 2,
                 'PRG.DAT of the HomeServer, or another HST')
        self.ttk.Label(f, textvariable=self.k_mode, foreground='#1f4e9c').grid(row=4, column=1, sticky='w', pady=4)
        self.button(f, 'Compare', self.compare, 5)

    def compare_mode(self):
        e, r = self.k_export.get(), self.k_reference.get()
        if e and r:
            fe, fr = core.firmware(e), core.firmware(r)
            self.k_mode.set('Two Expert versions (firmware %s and %s): compared by source object ID' % (fe, fr)
                            if core.across_versions(e, r) else 'Compared object by object')

    def compare(self):
        if not self.require({'Export (HST)': self.k_export, 'Reference': self.k_reference},
                            files=('Export (HST)', 'Reference')):
            return
        e = pathlib.Path(self.k_export.get())
        report = core.new_path(e.with_name(e.stem + '-audit.json'))
        self.log_line('Report: %s' % report)
        self.run('compare', core.compare_command(str(e), self.k_reference.get(), str(report),
                                                 core.across_versions(str(e), self.k_reference.get())))

    # ---- running a tool
    def require(self, fields, files=()):
        from tkinter import messagebox
        missing = [k for k, v in fields.items() if not v.get().strip()]
        absent = [k for k in files if fields[k].get().strip() and not pathlib.Path(fields[k].get()).exists()]
        if missing or absent:
            messagebox.showerror('Gira HomeServer Recovery', '\n'.join(
                ['Please fill in: %s' % k for k in missing] + ['Not found: %s' % fields[k].get() for k in absent]))
            return False
        return True

    def run(self, tool, cmd):
        self.tool = tool
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')
        self.set_status('busy', 'Running…')
        for b in self.buttons:
            b.configure(state='disabled')
        self.stop_button.configure(state='normal')
        self.progress.configure(mode='indeterminate')
        self.progress.start(12)
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        try:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, creationflags=flags)
        except OSError as exc:
            self.finish(1, str(exc))
            return
        self.stopped = False
        threading.Thread(target=self.read, args=(self.proc,), daemon=True).start()
        self.root.after(100, self.poll)

    def read(self, proc):
        for raw in proc.stdout:
            self.lines.put(raw.decode('utf-8', 'replace').rstrip())
        self.lines.put(None)

    def poll(self):
        while True:
            try:
                line = self.lines.get_nowait()
            except queue.Empty:
                self.root.after(100, self.poll)
                return
            if line is None:
                code = self.proc.wait()
                self.finish(None if self.stopped else code)
                return
            self.log_line(line)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.stopped = True
            self.proc.terminate()

    def finish(self, code, error=None):
        self.progress.stop()
        self.progress.configure(mode='determinate', value=0)
        self.stop_button.configure(state='disabled')
        for b in self.buttons:
            b.configure(state='normal')
        if error:
            self.log_line(error)
        level, text = core.outcome(self.tool, code)
        self.set_status(level, text)

    def set_status(self, level, text):
        self.status.configure(text=text, fg=COLOURS[level])

    def log_line(self, line):
        self.log.configure(state='normal')
        self.log.insert('end', line + '\n')
        self.log.see('end')
        self.log.configure(state='disabled')


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if '--self-test' in argv:
        return core.run_self_test()
    try:
        import tkinter as tk
    except ImportError:
        print('This window needs tkinter (on Linux: install python3-tk). The tools also run from the command line; '
              'see README.md.')
        return 1
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == '__main__':
    sys.exit(main())
