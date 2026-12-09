#!/usr/bin/env python3
"""Gira HomeServer Recovery. "Guided recovery" leads through the whole recovery in one workspace folder, one step at
a time, and remembers what is done (workspace.py). "Advanced tools" has a numbered tab per step of the toolkit, 1 to
6. Steps 02, 03, 04 and 06 run the same command lines as the READMEs describe; steps 01 and 05, which talk to a
HomeServer, are called in a thread so that the password goes from the masked field to the tool directly, and they
ask the same typed confirmations as on the console. The window has no recovery logic of its own (see gui_core.py).

  Double-click Gira-Recovery.bat, or: python3 recovery_gui.py      (--self-test runs the offline tests)
"""
import os
import pathlib
import json
import queue
import subprocess
import sys
import threading

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gui_core as core  # noqa: E402
import workspace as wsm  # noqa: E402

COLOURS = {'ok': '#1b7a1b', 'next': '#1f4e9c', 'warn': '#a05a00', 'error': '#b00020', 'busy': '#333333'}
# how each step state of the guided recovery is shown: (mark, colour level, words)
STATE = {'passed': ('✔', 'ok', 'done'), 'waiting': ('✔', 'ok', 'project written'), 'accepted': ('✔', 'warn',
         'experimental rebuild chosen'), 'not started': ('○', 'busy', 'to do'), 'locked': ('·', 'busy', 'later'),
         'outdated': ('↻', 'warn', 'input changed: run again'), 'needs_choice': ('!', 'warn', 'parts missing'),
         'cancelled': ('!', 'warn', 'stopped: part missing'), 'stopped': ('■', 'warn', 'stopped by you'),
         'failed': ('✖', 'error', 'failed'), 'needs_review': ('!', 'error', 'differences found'),
         'research': ('✖', 'error', 'not supported yet'), 'running': ('…', 'busy', 'running')}
LEVEL = {'passed': ('✔', 'ok'), 'failed': ('✖', 'error'), 'needs_review': ('!', 'error'), 'not yet': ('○', 'busy')}


def open_folder(path):
    p = pathlib.Path(path)
    p.mkdir(parents=True, exist_ok=True)
    if os.name == 'nt':
        os.startfile(str(p))                            # noqa: the user's own folder in Explorer
    else:
        opener = 'open' if sys.platform == 'darwin' else 'xdg-open'
        try:
            subprocess.Popen([opener, str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            from tkinter import messagebox
            messagebox.showinfo('Gira HomeServer Recovery', 'The folder is:\n%s' % p)


THEME_ERROR = None                                      # why the theme was not used (shown by the window tests)


def apply_theme(root):
    """The Sun Valley theme (the look of Windows 11; sv-ttk 2.6.1, MIT licence, shipped in gui/third_party). If it
    cannot be loaded, the standard look; everything works the same. Returns the theme's name or None."""
    bundled = str(pathlib.Path(__file__).resolve().parent / 'third_party')
    sys.path.insert(0, bundled)
    global THEME_ERROR
    try:
        import sv_ttk
    except Exception as exc:                            # missing, or a Python older than it supports (3.9)
        THEME_ERROR = 'import: %s: %s' % (type(exc).__name__, exc)
        return None
    finally:
        sys.path.remove(bundled)
    try:
        sv_ttk.set_theme('light', root)
    except Exception as exc:                            # an older Tk without the theme's features: standard look
        THEME_ERROR = 'set_theme: %s: %s' % (type(exc).__name__, exc)
        return None
    from tkinter import ttk
    bg = ttk.Style(root).lookup('TFrame', 'background') or '#fafafa'
    root.configure(background=bg)
    for widget in ('Label', 'Text', 'Toplevel', 'Frame'):   # the plain tk widgets take the theme's background
        root.option_add('*%s.background' % widget, bg if widget != 'Text' else '#ffffff')
    return 'sun valley'


class App:
    def __init__(self, root):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk = tk, ttk
        self.root = root
        self.theme = apply_theme(root)
        root.title('Gira HomeServer Recovery')
        root.minsize(980, 620)
        self.proc, self.lines, self.buttons, self.busy, self.output = None, queue.Queue(), [], False, []
        self.info_queue, self.info_for, self.info_gen, self.info_polling = queue.Queue(), None, 0, False
        self.ws, self.then, self.extract_for_ws = None, None, False
        self.modes = ttk.Notebook(root)
        self.modes.pack(fill='both', expand=True, padx=8, pady=(8, 4))
        guided = ttk.Frame(self.modes, padding=8)
        advanced = ttk.Frame(self.modes, padding=(0, 6, 0, 0))
        self.modes.add(guided, text='Guided recovery')
        self.modes.add(advanced, text='Advanced tools')
        top = ttk.Frame(advanced)
        top.pack(fill='both', expand=True)
        self.project_panel(top)                         # packed first, so the tabs never push it out of the window
        self.book = book = ttk.Notebook(top)
        book.pack(side='left', fill='both', expand=True)
        self.extract_tab(book)
        self.decode_tab(book)
        self.reconstruct_tab(book)
        self.compare_tab(book)
        self.upload_tab(book)
        self.convert_tab(book)
        self.guided_view(guided)

        bottom = ttk.Frame(root)
        bottom.pack(fill='x', padx=8, pady=(0, 8))
        bar = ttk.Frame(bottom)
        bar.pack(fill='x')
        self.progress = ttk.Progressbar(bar, mode='determinate')
        self.progress.pack(side='left', fill='x', expand=True)
        self.stop_button = ttk.Button(bar, text='Stop', command=self.stop, state='disabled')
        self.stop_button.pack(side='left', padx=(6, 0))
        self.status = tk.Label(bottom, text='Ready. Start with "Guided recovery". In the advanced tools, fields marked '
                               '(optional) may stay empty; all others are needed.', anchor='w', justify='left',
                               wraplength=1000)
        self.status.pack(fill='x', pady=(4, 0))
        self.explanation = tk.Label(bottom, text='', anchor='w', justify='left', wraplength=1000, fg='#333333')
        self.explanation.pack(fill='x')
        self.details_button = ttk.Button(bottom, text='Show details ▸', command=self.toggle_details)
        self.details_button.pack(anchor='w', pady=(2, 0))
        self.details = ttk.Frame(bottom)
        self.log = tk.Text(self.details, height=12, wrap='word', state='disabled')
        scroll = ttk.Scrollbar(self.details, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.log.pack(fill='both', expand=True)
        root.protocol('WM_DELETE_WINDOW', self.close)
        last = core.last_workspace()
        if last:
            self.open_workspace(last, quiet=True)
        self.refresh()
        if core.last_page() == 'advanced':           # the page you used last: guided recovery or the six tabs
            self.modes.select(1)
        self.modes.bind('<<NotebookTabChanged>>', lambda e: core.remember(
            page='advanced' if self.modes.index('current') == 1 else 'guided'))

    def toggle_details(self):
        """The tools' own output (technical) is behind this button; the status lines above say what it means."""
        if self.details.winfo_manager():
            self.details.pack_forget()
            self.details_button.configure(text='Show details ▸')
        else:
            self.details.pack(fill='both', expand=True, pady=(4, 0))
            self.details_button.configure(text='Hide details ▾')

    def close(self):
        from tkinter import messagebox
        if self.busy:
            question = ('A tool is still running. Stop it and close?' if self.proc else
                        'A transfer with the HomeServer is running. Closing may interrupt it. Close anyway?')
            if not messagebox.askyesno('Gira HomeServer Recovery', question):
                return
            if self.proc and self.proc.poll() is None:
                self.proc.terminate()
        self.root.destroy()


    # ---- guided recovery
    def guided_view(self, f):
        tk, ttk = self.tk, self.ttk
        head = ttk.Frame(f)
        head.pack(fill='x')
        ttk.Label(head, text='Recovery folder').pack(side='left')
        self.g_folder = tk.StringVar(value='No recovery folder open. Start a new recovery, or open one to continue.')
        ttk.Label(head, textvariable=self.g_folder, foreground='#1f4e9c').pack(side='left', padx=(8, 8))
        self.info_button(head, 'g_folder', 'Recovery folder')
        for text, cmd in (('Open folder', lambda: self.ws and open_folder(self.ws.folder)),
                          ('Continue a recovery…', self.choose_workspace), ('New recovery…', self.new_workspace)):
            b = ttk.Button(head, text=text, command=cmd)
            b.pack(side='right', padx=(6, 0))
            self.buttons.append(b)

        body = ttk.Frame(f)
        body.pack(fill='both', expand=True, pady=(8, 0))
        left = ttk.Frame(body)
        left.pack(side='left', fill='y')
        steps = ttk.LabelFrame(left, text='Steps', padding=8)
        steps.pack(fill='x')
        self.g_steps = {}
        for i, step in enumerate(wsm.STEPS, 1):
            lab = tk.Label(steps, text='', anchor='w', justify='left', width=42)
            lab.pack(fill='x', pady=1)
            self.g_steps[step] = (i, lab)
        levels = ttk.LabelFrame(left, text='What has been shown', padding=8)
        levels.pack(fill='x', pady=(8, 0))
        self.g_levels = {}
        for key, label, meaning in wsm.LEVELS:
            line = ttk.Frame(levels)
            line.pack(fill='x', pady=1)
            lab = tk.Label(line, text='', anchor='w', width=31)
            lab.pack(side='left')
            ttk.Button(line, text='ⓘ', width=3, command=lambda t=label, m=meaning: self.message(t, m)).pack(side='left')
            self.g_levels[key] = lab
        self.info_button(levels, 'g_levels', 'What has been shown')

        right = ttk.Frame(body)
        right.pack(side='left', fill='both', expand=True, padx=(10, 0))
        nxt = ttk.LabelFrame(right, text='Next step', padding=8)
        nxt.pack(fill='x')
        self.g_title = tk.Label(nxt, text='', anchor='w', font=('TkDefaultFont', 11, 'bold'))
        self.g_title.pack(fill='x')
        self.g_text = tk.Label(nxt, text='', anchor='w', justify='left', wraplength=600)
        self.g_text.pack(fill='x', pady=(2, 6))
        self.g_actions = ttk.Frame(nxt)
        self.g_actions.pack(fill='x')

        sets = ttk.LabelFrame(right, text='Settings', padding=8)
        sets.pack(fill='x', pady=(8, 0))
        sets.columnconfigure(1, weight=1)
        self.g_expert, self.g_out, self.g_name = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.g_expert_note = tk.StringVar()
        self.row(sets, 'Gira Expert folder', self.g_expert, 'folder', 0, info='r_expert',
                 extra=('From installer…', lambda: self.from_installer(self.g_expert)))
        ttk.Label(sets, textvariable=self.g_expert_note, foreground='#1f4e9c').grid(row=1, column=1, columnspan=4,
                                                                                  sticky='w')
        self.row(sets, 'Save project in', self.g_out, 'folder', 2, info='r_out')
        self.field(sets, 'Project name', self.g_name, 3, info='r_name')
        self.keep_valid_name(self.g_name)
        for var, key in ((self.g_expert, 'expert'), (self.g_out, 'out'), (self.g_name, 'name')):
            var.trace_add('write', lambda *_, v=var, k=key: self.setting_changed(k, v))

        deps = ttk.LabelFrame(right, text='What the project needs', padding=8)
        deps.pack(fill='both', expand=True, pady=(8, 0))
        cols = ('status', 'part', 'name', 'since')
        self.g_tree = ttk.Treeview(deps, columns=cols, show='headings', height=5)
        for c, w, title in zip(cols, (130, 220, 260, 100), ('Status', 'Part', 'Name', 'Since Expert')):
            self.g_tree.heading(c, text=title)
            self.g_tree.column(c, width=w, stretch=c == 'name')
        for group, level in (('missing', 'error'), ('incompatible', 'warn'), ('uncertain', 'busy'),
                             ('available', 'ok')):
            self.g_tree.tag_configure(group, foreground=COLOURS[level])
        self.g_tree.bind('<Double-1>', lambda e: self.dependency_details())
        sb = ttk.Scrollbar(deps, command=self.g_tree.yview)
        self.g_tree.configure(yscrollcommand=sb.set)
        bar = ttk.Frame(deps)
        bar.pack(side='bottom', fill='x', pady=(6, 0))
        sb.pack(side='right', fill='y')
        self.g_tree.pack(fill='both', expand=True)
        for text, cmd in (('Open folder', self.open_supplied), ('Add files…', self.add_files),
                          ('Check again', self.check_dependencies), ('Experimental rebuild…', self.experimental)):
            b = ttk.Button(bar, text=text, command=cmd)
            b.pack(side='left', padx=(0, 6))
            self.buttons.append(b)
        self.info_button(bar, 'g_checklist', 'What the project needs')
        self.g_summary = ttk.Label(bar, text='')
        self.g_summary.pack(side='left', padx=(10, 0))

    def message(self, title, text):
        from tkinter import messagebox
        messagebox.showinfo(title, text, parent=self.root)

    def new_workspace(self):
        from tkinter import filedialog
        suggestion = core.default_workspace()
        parent = filedialog.askdirectory(title='Where to keep the new recovery folder',
                                         initialdir=str(suggestion.parent if suggestion.parent.is_dir()
                                                        else pathlib.Path.home()))
        if not parent:
            return
        folder = core.new_path(pathlib.Path(parent) / suggestion.name)
        self.open_workspace(folder)

    def choose_workspace(self):
        from tkinter import filedialog
        start = core.last_workspace() or core.default_workspace().parent
        folder = filedialog.askdirectory(title='The recovery folder to continue (it holds workspace.json)',
                                         initialdir=str(start if pathlib.Path(start).is_dir() else pathlib.Path.home()))
        if not folder:
            return
        if not wsm.Workspace.is_workspace(folder):
            self.error('This folder is not a recovery folder (there is no workspace.json in it).\n\nChoose the '
                       'folder made with "New recovery…", for example Data\\Recoveries\\Recovery-<date> next to the tools.')
            return
        self.open_workspace(folder)

    def open_workspace(self, folder, quiet=False):
        try:
            self.ws = wsm.Workspace(folder)
        except (ValueError, OSError) as exc:
            if not quiet:
                self.error('This recovery folder cannot be opened.\n\n%s' % exc)
            return
        core.remember_workspace(self.ws.folder)
        s = self.ws.settings
        if not s['expert']:
            found = core.default_expert()
            if found:
                s['expert'] = str(found)
        if not s['out']:
            s['out'] = str(core.data('Projects'))
        self.ws.save()
        self.loading = True
        self.g_expert.set(s['expert'])
        self.g_out.set(s['out'])
        self.g_name.set(s['name'])
        self.loading = False
        self.g_folder.set(str(self.ws.folder))
        self.refresh()

    def setting_changed(self, key, var):
        if not self.ws or getattr(self, 'loading', False):
            return
        value = core.project_name(var.get()) if key == 'name' else var.get().strip()
        if self.ws.settings.get(key) != value:
            self.ws.set(**{key: value})
            if key == 'expert' and core.expert_version(value) and not self.g_out.get().strip():
                self.g_out.set(str(core.data('Projects')))
            self.refresh()

    def refresh(self):
        """Show the workspace's state: steps, levels, the next step with its buttons, the checklist."""
        if not hasattr(self, 'g_steps'):
            return
        for w in self.g_actions.winfo_children():
            w.destroy()
        ws = self.ws
        if ws is None:
            for step, (i, lab) in self.g_steps.items():
                lab.configure(text='○  %d  %s' % (i, wsm.TITLES[step]), fg=COLOURS['busy'])
            for key, lab in self.g_levels.items():
                lab.configure(text='○  ' + dict((k, l) for k, l, _ in wsm.LEVELS)[key], fg=COLOURS['busy'])
            self.g_title.configure(text='Start a recovery')
            self.g_text.configure(text='A recovery keeps everything in one folder and remembers each step, so you can '
                                       'close the window and continue later. Click "New recovery…" to start, or '
                                       '"Continue a recovery…" to open one you started before.')
            self.action('New recovery…', self.new_workspace)
            self.action('Continue a recovery…', self.choose_workspace)
            return
        states = ws.states()
        for step, (i, lab) in self.g_steps.items():
            mark, level, words = STATE.get(states[step], ('?', 'busy', states[step]))
            lab.configure(text='%s  %d  %s — %s' % (mark, i, wsm.TITLES[step], words), fg=COLOURS[level])
        for key, label, status, _ in ws.levels():
            mark, level = LEVEL.get(status, ('?', 'busy'))
            self.g_levels[key].configure(text='%s  %s' % (mark, label), fg=COLOURS[level])
        v = core.expert_version(self.g_expert.get().strip())
        project = ws.out('decode') if states['decode'] == 'passed' else {}
        needed = project.get('recommended') or project.get('expert')
        self.g_expert_note.set(
            'No Expert program in this folder (experte.exe is missing). Expert can be downloaded from the Gira website.'
            if self.g_expert.get().strip() and not v else core.expert_note(v, project) if v else
            'Choose the program folder of HS/FS Expert. Expert can be downloaded from the Gira website.')
        self.show_checklist()
        step, title, text = ws.next_step()
        self.g_title.configure(text=title)
        self.g_text.configure(text=text)
        msg = ws.data['steps'].get(step, {}).get('message') if step else ''
        if msg and states.get(step) not in ('passed', 'waiting'):
            self.g_text.configure(text=text + '\n\n' + msg)
        if step == 'download':
            self.action('Use a PRG.DAT I have…', self.choose_download)
            self.action('Read it from the HomeServer…', self.read_from_homeserver)
        elif step == 'decode':
            self.action('Decode', self.guided_decode)
        elif step == 'dependencies':
            if core.expert_version(self.g_expert.get().strip()):
                self.action('Check what the project needs' if states[step] != 'needs_choice' else 'Check again',
                            self.check_dependencies)
            else:
                self.action('Choose the Expert folder…', lambda: self.browse(self.g_expert, 'folder'))
                self.action('Use the Expert installer from Gira…', lambda: self.from_installer(self.g_expert))
                if needed:
                    self.action('Download Expert %s from the Gira website' % needed,
                                lambda: __import__('webbrowser').open(core.GIRA_DOWNLOADS))
        elif step == 'reconstruct':
            self.action('Rebuild the project', self.guided_reconstruct)
            if states[step] == 'cancelled':
                self.action('Check again', self.check_dependencies)
        elif step == 'audit':
            r = ws.out('reconstruct')
            self.action('Open the project folder', lambda: open_folder(r.get('out') or ws.folder))
            self.action('Audit saved HST…', self.guided_audit)
            if states[step] in ('needs_review', 'failed'):
                self.action('Open the reports', lambda: open_folder(ws.dir('reports')))
                self.action('Rebuild again', self.guided_reconstruct)
        elif step == 'physical':
            self.action('Record the test…', self.guided_physical)
            self.action('Open the exports folder', lambda: open_folder(ws.dir('exports')))
        else:
            self.action('Open the recovery folder', lambda: open_folder(ws.folder))

    def action(self, text, command):
        b = self.ttk.Button(self.g_actions, text=text, command=command)
        b.pack(side='left', padx=(0, 6))
        if self.busy:
            b.configure(state='disabled')
        return b

    def show_checklist(self):
        self.g_tree.delete(*self.g_tree.get_children())
        rows = self.ws.out('dependencies').get('items', []) if self.ws else []
        state = self.ws.state('dependencies') if self.ws else None
        order = {'missing': 0, 'incompatible': 1, 'uncertain': 2, 'available': 3}
        for n, r in sorted(enumerate(rows), key=lambda x: (order[x[1]['group']], x[0])):
            self.g_tree.insert('', 'end', iid=str(n), tags=(r['group'],),
                               values=(wsm.GROUP_TEXT[r['group']], '%s %s' % (r['kind'], r['id']),
                                       r['name'] + (' (version %s)' % r['version'] if r['version'] else ''),
                                       r.get('since', '') + (' (later)' if r.get('later') else '')))
        counts = {}
        for r in rows:
            counts[r['group']] = counts.get(r['group'], 0) + 1
        text = ', '.join('%d %s' % (counts[g], wsm.GROUP_TEXT[g].lower()) for g in order if counts.get(g))
        if state == 'outdated':
            text = 'Outdated: something changed. Click Check again.'
        elif not rows and state == 'passed':
            text = 'Nothing is needed from outside.'
        elif not rows:
            text = 'Not checked yet.'
        self.g_summary.configure(text=text)

    def selected_row(self):
        sel = self.g_tree.selection()
        rows = self.ws.out('dependencies').get('items', []) if self.ws else []
        return rows[int(sel[0])] if sel and int(sel[0]) < len(rows) else None

    def dependency_details(self):
        r = self.selected_row()
        if not r:
            return
        lines = ['%s %s%s' % (r['kind'], r['id'], ' "%s"' % r['name'] if r['name'] else ''),
                 'Status: %s' % wsm.GROUP_TEXT[r['group']]]
        if r['found_at']:
            lines.append('Found at: %s' % r['found_at'])
        if r['why']:
            lines.append('Why it is needed: %s' % r['why'])
        if r['group'] != 'available':
            if r['place_in']:
                lines.append('Put the file in: %s' % r['place_in'])
            lines.append('Without it: %s' % (r['without_it'] or 'not known'))
        if r.get('later'):
            made = self.ws.out('decode').get('expert') or ''
            lines += ['', 'This is the definition of Expert %s; Expert %s does not ship it. Recommended use: %s. Or keep '
                      'Expert %s and put %s_<name>.hsl from the logic folder of Expert %s (Documents\\Gira\\HS+FS '
                      'Experte %s\\logic) in the supplied files folder (hsl).' % (
                          r['since'], made, core.recommended_text(self.ws.out('decode')) or 'Expert ' + r['since'],
                          made, r['id'], r['since'], r['since'])]
        if r['detail']:
            lines += ['', r['detail']]
        self.text_window('What the project needs', '\n'.join(lines))

    def need_ws(self):
        if self.ws is None:
            self.error('Start a new recovery or continue one first (buttons at the top).')
            return False
        return True

    def open_supplied(self):
        if self.need_ws():
            r = self.selected_row()
            folder = pathlib.Path(r['place_in']) if r and r['place_in'] else self.ws.dir('dependencies')
            open_folder(folder)

    def add_files(self):
        """Copy files you supply into the supplied files folder: into the folder of the selected line, else by type
        (.hsl to hsl). Nothing is overwritten; then the check runs again."""
        from tkinter import filedialog
        import shutil
        if not self.need_ws():
            return
        r = self.selected_row()
        files = filedialog.askopenfilenames(title='Files to supply (logic modules .hsl, designs, QuadClient parts)')
        if not files:
            return
        root = self.ws.dir('dependencies')
        copied, unsure = [], []
        for f in files:
            f = pathlib.Path(f)
            if r and r['place_in']:
                target = pathlib.Path(r['place_in'])
            elif f.suffix.lower() == '.hsl':
                target = root / 'hsl'
            else:
                unsure.append(f.name)
                continue
            target.mkdir(parents=True, exist_ok=True)
            dest = core.new_path(target / f.name)
            shutil.copyfile(str(f), str(dest))
            copied.append(dest.name)
        if unsure:
            self.error('Not copied, because it is not clear where they belong:\n%s\n\nSelect the line of the missing '
                       'part in the list first, then click "Add files…" again; or put them in the right subfolder '
                       'yourself (button "Open folder").' % '\n'.join(unsure))
        if copied:
            self.check_dependencies()

    def choose_download(self):
        from tkinter import filedialog
        if not self.need_ws():
            return
        f = filedialog.askopenfilename(title='The PRG.DAT downloaded from your HomeServer',
                                       filetypes=[('PRG.DAT', '*.dat *.DAT'), ('HST saved by Expert', '*.hst'),
                                                  ('All', '*')])
        if f:
            try:
                self.ws.set_download(f)
            except (OSError, ValueError) as exc:
                self.error('The file could not be copied into the recovery folder.\n\n%s' % exc)
            self.refresh()

    def read_from_homeserver(self):
        """Step 01 has its own tab (address, user, password, typed confirmation); its download goes into this
        recovery and the guided recovery continues after it."""
        if not self.need_ws():
            return
        self.e_folder.set(str(self.ws.extract_folder()))
        self.extract_for_ws = True
        self.modes.select(1)
        self.book.select(0)
        self.set_status('next', 'Fill in the HomeServer\'s address, user and password, and click "Read PRG.DAT". '
                                'The download goes into the recovery folder; then go back to "Guided recovery".')

    def guided_decode(self):
        if not self.need_ws():
            return
        cmd = self.ws.plan_decode()
        if cmd is None:                                 # an HST: step 03 reads it directly
            self.ws.use_hst()
            self.refresh()
            return
        self.run('decode', cmd, then=lambda code: self.ws.finish_decode(code, self.output))

    def check_dependencies(self):
        """Read-only check, in the background (a large program takes a few seconds)."""
        if not self.need_ws():
            return
        if self.ws.state('decode') != 'passed':
            self.error('Decode the program first.')
            return
        box = {}
        ws = self.ws

        def work():
            try:
                ws.checklist()
            except Exception as exc:                    # shown in plain words below
                box['error'] = str(exc)
        t = threading.Thread(target=work, daemon=True)
        t.start()
        self.set_status('busy', 'Checking what the project needs…')

        def wait():
            if t.is_alive():
                self.root.after(150, wait)
                return
            if 'error' in box:
                self.set_status('error', 'The check could not run: %s' % box['error'])
            else:
                n = len(ws.open_items())
                self.set_status('warn' if n else 'ok', '%d part(s) missing or in another version.' % n if n else
                                'Everything the project needs was found.')
            self.refresh()
        wait()

    def experimental(self):
        from tkinter import messagebox
        if not self.need_ws():
            return
        if self.ws.state('dependencies') == 'outdated':
            self.error('Something changed since the last check. Click "Check again" first.')
            return
        if not self.ws.open_items():
            self.message('Experimental rebuild', 'Nothing is missing, so nothing needs to be rebuilt.')
            return
        if messagebox.askyesno('Experimental rebuild', self.ws.consent_text(), icon='warning', default='no',
                               parent=self.root):
            self.ws.give_consent()
            self.set_status('warn', 'Experimental rebuild chosen for the parts listed. The report will name each one.')
        self.refresh()

    def guided_reconstruct(self):
        if not self.need_ws():
            return
        self.offer_library(self.ws.settings.get('expert'))
        try:
            cmd, ctx = self.ws.plan_reconstruct()
        except (ValueError, OSError) as exc:
            self.error(str(exc))
            return
        self.run('reconstruct', cmd, then=lambda code: self.ws.finish_reconstruct(code, self.output, ctx))

    def guided_audit(self):
        from tkinter import filedialog, messagebox
        if not self.need_ws():
            return
        hst = filedialog.askopenfilename(title='The HST you saved in Expert (Transfer → Save in file)',
                                         initialdir=str(self.ws.dir('exports')), filetypes=[('HST', '*.hst')])
        if not hst:
            return
        checked = messagebox.askyesno('Expert check', 'Did Check (Prüfen) in Expert report "No errors found" (Keine '
                                      'Fehler gefunden) for this project?', parent=self.root)
        try:
            cmd = self.ws.plan_audit(hst, checked)
        except (ValueError, OSError) as exc:
            self.error(str(exc))
            return
        self.run('reconstruct', cmd, then=lambda code: self.ws.finish_audit(code, self.output))

    def guided_physical(self):
        from tkinter import simpledialog
        if not self.need_ws():
            return
        text = simpledialog.askstring('Test on the HomeServer', 'After transferring the project with Gira\'s software, '
                                      'what did you test, and did it work? For example: "lights, blinds and scenes '
                                      'of every room switched; visualisation and logic checked; all OK".',
                                      parent=self.root)
        if not text:
            return
        try:
            cmd = self.ws.plan_physical(text)
        except ValueError as exc:
            self.error(str(exc))
            return
        self.run('physical', cmd, then=lambda code: self.ws.finish_physical(code, self.output))

    def error(self, text):
        from tkinter import messagebox
        messagebox.showerror('Gira HomeServer Recovery', text, parent=self.root)

    # ---- form helpers
    def info_button(self, parent, key, title, **grid):
        """A small (i) button that explains a field in a pop-up."""
        from tkinter import messagebox
        b = self.ttk.Button(parent, text='ⓘ', width=3,
                            command=lambda: messagebox.showinfo(title, core.INFO[key], parent=self.root))
        if grid:
            b.grid(**grid)
        else:
            b.pack(side='left', padx=(6, 0))
        return b

    def row(self, frame, label, var, kind, r, hint=None, extra=None, info=None):
        ttk = self.ttk
        ttk.Label(frame, text=label).grid(row=r, column=0, sticky='w', pady=2, padx=(0, 8))
        ttk.Entry(frame, textvariable=var, width=40).grid(row=r, column=1, sticky='we', pady=2)
        ttk.Button(frame, text='Browse…', command=lambda: self.browse(var, kind)).grid(row=r, column=2, padx=(4, 0))
        if extra:
            ttk.Button(frame, text=extra[0], command=extra[1]).grid(row=r, column=3, padx=(4, 0))
        if info:
            self.info_button(frame, info, label.replace('\n', ' '), row=r, column=4, padx=(4, 0))
        if hint:
            ttk.Label(frame, text=hint, foreground='#666666').grid(row=r + 1, column=1, columnspan=3, sticky='w')

    def from_installer(self, var):
        """Unpack the Expert download from Gira (ZIP or setup .exe) with 7-Zip, without running it, and use the
        unpacked folder as the Expert folder."""
        from tkinter import filedialog
        path = filedialog.askopenfilename(title='Expert installer downloaded from Gira', filetypes=[
            ('Expert installer (ZIP or setup .exe)', '*.zip *.ZIP *.exe *.EXE'), ('All', '*')])
        if not path:
            return

        def then(code):
            folder = core.unpacked_folder(self.output)
            if code == 0 and folder:
                var.set(folder)
                self.offer_library(folder)
        self.run('unpack', core.unpack_command(os.path.normpath(path)), then=then)

    def offer_library(self, expert):
        """An Expert unpacked from Gira's installer lacks its library where Expert looks for it (logic modules,
        QuadClient templates and help in your own Documents, its settings in AppData): Gira's installer puts it there.
        Ask once per Expert folder to copy it there; only adds, never replaces a file."""
        from tkinter import messagebox
        asked = self.__dict__.setdefault('library_asked', set())
        if not expert or expert in asked:
            return
        missing = core.library_missing(expert)
        if not missing:
            return
        asked.add(expert)
        targets = '\n'.join(sorted({str(dst) for _, dst in core.expert_library(expert)}))
        if not messagebox.askyesno('Gira HomeServer Recovery', 'Expert looks for its logic modules, QuadClient '
                                   'templates and help outside its own folder, where Gira\'s installer puts them:\n\n'
                                   '%s\n\nThis Expert was unpacked, so %d of its files are not there yet. Without them '
                                   'Expert reports missing logic modules and QC Config cannot open the project.\n\n'
                                   'Copy them there now? Only adds files: nothing already there is replaced.'
                                   % (targets, len(missing)), parent=self.root):
            return
        try:
            n = core.install_library(expert)
        except OSError as exc:
            messagebox.showerror('Gira HomeServer Recovery', 'Could not copy Expert\'s library: %s' % exc,
                                 parent=self.root)
            return
        messagebox.showinfo('Gira HomeServer Recovery', '%d files of Expert\'s library copied to:\n\n%s' % (n, targets),
                            parent=self.root)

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

    def keep_valid_name(self, var):
        """A project name field only keeps what step 03 accepts: a space, a dot or another character becomes _ as
        it is typed (or pasted), accents are dropped, and it stops at 40 characters."""
        def clean(*_):
            value = var.get()
            if core.typed_project_name(value) != value:
                var.set(core.typed_project_name(value))
        var.trace_add('write', clean)
        clean()

    def field(self, frame, label, var, r, hint=None, show=None, width=30, info=None):
        ttk = self.ttk
        ttk.Label(frame, text=label).grid(row=r, column=0, sticky='w', pady=2, padx=(0, 8))
        line = ttk.Frame(frame)
        line.grid(row=r, column=1, columnspan=3, sticky='w', pady=2)
        ttk.Entry(line, textvariable=var, width=width, show=show or '').pack(side='left')
        if info:
            self.info_button(line, info, label)
        if hint:
            ttk.Label(line, text=hint, foreground='#666666').pack(side='left', padx=(8, 0))
        return line

    def connection_fields(self, f, prefix, r):
        """IP address, port, username and password of the HomeServer; returns the variables."""
        tk = self.tk
        v = {k: tk.StringVar(value='8000' if k == 'port' else '') for k in ('host', 'port', 'user', 'password')}
        line = self.field(f, 'HomeServer IP address', v['host'], r, 'a private address on your own LAN', width=20,
                          info='host')
        v['tunnel'] = tk.BooleanVar(value=False)      # opt-in, off at every start: also 127.x (local tunnel)
        self.ttk.Checkbutton(line, text='through a tunnel on this computer (127.0.0.1)',
                             variable=v['tunnel']).pack(side='left', padx=(12, 0))
        self.info_button(line, 'tunnel', 'Tunnel on this computer')
        self.field(f, 'Expert port', v['port'], r + 1, width=20, info='port')
        self.field(f, 'Username', v['user'], r + 2, width=20, info='user')
        self.field(f, 'Password', v['password'], r + 3, 'not stored; cleared after each run', show='•', width=20,
                   info='password')
        return v

    def accent(self):
        """The style of a tab's main button: blue in the Sun Valley theme, standard otherwise."""
        return {'style': 'Accent.TButton'} if self.theme else {}

    def button(self, frame, text, command, r, c=1):
        b = self.ttk.Button(frame, text=text, command=command, **self.accent())
        b.grid(row=r, column=c, sticky='w', pady=(10, 0))
        self.buttons.append(b)
        return b

    @staticmethod
    def text(path):
        return str(path) if path else ''

    # ---- tab 1: step 01
    def extract_tab(self, book):
        tk = self.tk
        f = self.frame(book, '1 · Extract')
        self.ttk.Label(f, text='Reads PRG.DAT from the HomeServer (read only; no project is sent). Use only on your own or '
                       'explicitly authorized HomeServer on a trusted LAN.', foreground='#1f4e9c',
                       wraplength=640).grid(row=0, column=0, columnspan=5, sticky='w', pady=(0, 6))
        self.e = self.connection_fields(f, 'e', 1)
        self.e_folder = tk.StringVar(value=str(core.data('Downloads')))
        self.row(f, 'Save in folder', self.e_folder, 'folder', 5, 'a new HS-Recovery-<time> folder is made here',
                 info='e_folder')
        self.button(f, 'Read PRG.DAT', self.extract, 7)

    def extract(self):
        v = self.e
        if not self.require({'HomeServer IP address': v['host'], 'Username': v['user'], 'Password': v['password'],
                             'Save in folder': self.e_folder}, files=('Save in folder',)):
            return
        password = self.take_password(v['password'])
        if password is None:
            return
        tool = core.load(core.EXTRACT)
        host, port, user, folder = v['host'].get(), v['port'].get(), v['user'].get(), self.e_folder.get()
        tunnel = v['tunnel'].get()
        self.run_inline('extract', lambda progress, ask: tool.extract(
            host, port, user, password,
            lambda: ask('Type PRG to confirm the read request and possible interruption:', 'PRG'), progress, folder,
            tunnel=tunnel))

    # ---- tab 2: step 02
    def decode_tab(self, book):
        tk = self.tk
        f = self.frame(book, '2 · Decode')
        self.d_prg, self.d_folder = tk.StringVar(), tk.StringVar()
        self.d_prg.trace_add('write', lambda *_: self.d_prg.get() and self.d_folder.set(
            str(core.decode_folder(self.d_prg.get()))))
        self.d_prg.trace_add('write', lambda *_: self.show_info(self.d_prg.get()))
        self.row(f, 'PRG.DAT', self.d_prg, [('PRG.DAT', '*.dat *.DAT'), ('All', '*')], 0,
                 'the program download of your HomeServer (tab 1)', info='d_prg')
        self.row(f, 'Save in folder', self.d_folder, 'folder', 2, 'a new PRG-Decode-<time> folder is made here',
                 info='d_folder')
        self.button(f, 'Decode', self.decode, 4)

    def decode(self):
        if not self.require({'PRG.DAT': self.d_prg, 'Save in folder': self.d_folder}, files=('PRG.DAT', 'Save in folder')):
            return
        self.run('decode', core.decode_command(self.d_prg.get(), self.d_folder.get()))

    # ---- tab 3: step 03
    def reconstruct_tab(self, book):
        tk = self.tk
        f = self.frame(book, '3 · Reconstruct')
        self.r_source, self.r_prg = tk.StringVar(), tk.StringVar()
        self.r_expert = tk.StringVar(value=self.text(core.default_expert()))
        self.auto = {'expert': self.r_expert.get()}       # values the window filled in; a choice of yours stays
        self.r_expert_note = tk.StringVar()
        self.r_supplied, self.r_name = tk.StringVar(), tk.StringVar(value='Recovered')
        self.r_out = tk.StringVar(value=str(core.data('Projects')))
        self.auto['out'] = self.r_out.get()
        self.r_rebuild = tk.BooleanVar(value=False)    # experimental: only after an informed choice
        self.r_source.trace_add('write', lambda *_: self.show_info(self.r_source.get()))
        self.r_source.trace_add('write', lambda *_: self.find_original())
        self.r_expert.trace_add('write', lambda *_: self.expert_changed())
        self.row(f, 'Decoded JSON', self.r_source, [('Decoded JSON (tab 2)', 'projection.json *.json'),
                                                     ('PRG.DAT or HST', '*.dat *.DAT *.hst'), ('All', '*')], 0,
                 'projection.json from tab 2 (a PRG.DAT or HST also works)', info='r_source')
        self.row(f, 'Original PRG.DAT', self.r_prg, [('PRG.DAT', '*.dat *.DAT'), ('All', '*')], 2,
                 'the PRG.DAT the JSON was decoded from; found by itself when it is next to the decoded folder',
                 info='r_prg')
        self.row(f, 'Expert folder', self.r_expert, 'folder', 4,
                 'program folder of HS+FS Experte, any version, or "From installer…" for the download from Gira',
                 extra=('From installer…', lambda: self.from_installer(self.r_expert)), info='r_expert')
        self.ttk.Label(f, textvariable=self.r_expert_note, foreground='#1f4e9c').grid(row=6, column=1, columnspan=4,
                                                                                    sticky='w')
        self.row(f, 'Supplied files\n(optional)', self.r_supplied, 'folder', 7,
                 'leave empty unless you supply files; empty: a folder next to the input is used',
                 extra=('Open', lambda: self.supplied_folder() and open_folder(self.supplied_folder())))
        self.ttk.Button(f, text='ⓘ', width=3, command=self.show_dependencies).grid(row=7, column=4, padx=(4, 0))
        self.row(f, 'Save project in', self.r_out, 'folder', 9, 'Data\\Projects next to the tools by default; open it in Expert with File -> Open',
                 info='r_out')
        self.field(f, 'Project name', self.r_name, 11, info='r_name')
        self.keep_valid_name(self.r_name)
        self.ttk.Label(f, text='If something is missing').grid(row=12, column=0, sticky='w', pady=(6, 0),
                                                              padx=(0, 8))
        opts = self.ttk.Frame(f)
        opts.grid(row=12, column=1, columnspan=3, sticky='w', pady=(6, 0))
        self.ttk.Radiobutton(opts, text='stop, I will supply it', variable=self.r_rebuild,
                             value=False).pack(side='left')
        self.ttk.Radiobutton(opts, text='experimental rebuild…', variable=self.r_rebuild, value=True,
                             command=self.confirm_rebuild).pack(side='left', padx=(12, 0))
        self.info_button(opts, 'r_rebuild', 'If something is missing')
        buttons = self.ttk.Frame(f)
        buttons.grid(row=13, column=1, columnspan=3, sticky='w')
        for text, cmd in (('1. Generate project', self.generate), ('2. Audit saved HST…', self.audit_saved)):
            b = self.ttk.Button(buttons, text=text, command=cmd, **(self.accent() if cmd == self.generate else {}))
            b.pack(side='left', padx=(0, 8), pady=(10, 0))
            self.buttons.append(b)
        self.expert_changed()

    def confirm_rebuild(self):
        """The experimental rebuild is never the default: it is used only after this explanation is accepted."""
        from tkinter import messagebox
        text = wsm.EXPERIMENTAL_REBUILD.format(n='one or more', items='  (the list: ⓘ on the "Supplied files" row)')
        if not messagebox.askyesno('Experimental rebuild', text, icon='warning', default='no', parent=self.root):
            self.r_rebuild.set(False)

    def find_original(self):
        """Fill in the original PRG.DAT when it is found next to the decoded folder (by its checksum), unless you
        chose one yourself."""
        if self.r_prg.get().strip() and self.r_prg.get() != self.auto.get('prg'):
            return
        found = core.original_download(self.r_source.get().strip()) if self.r_source.get().strip() else None
        self.r_prg.set(str(found) if found else '')
        self.auto['prg'] = self.r_prg.get()
        if found and hasattr(self, 'k_reference') and not self.k_reference.get().strip():
            self.k_reference.set(str(found))            # tab 4's reference: the same original PRG.DAT

    def supplied_folder(self):
        """The supplied files folder: the one you chose, else step 03's default in the work folder."""
        chosen, src = self.r_supplied.get().strip(), self.r_source.get().strip()
        return chosen or (str(core.work_folder(src) / 'dependencies') if src else '')

    def expert_changed(self):
        """Name the Expert version found in the folder, and warn when the project needs another one."""
        folder = self.r_expert.get().strip()
        version = core.expert_version(folder)
        if not folder:
            note = 'No Expert folder chosen. Expert can be downloaded from the Gira website.'
        elif version is None:
            note = 'No Expert program found in this folder (experte.exe is missing).'
        else:
            note = core.expert_note(version, getattr(self, 'project', None))
        self.r_expert_note.set(note)

    def show_dependencies(self):
        """Pop-up: what the program needs from outside (logic modules, designs, QuadClient parts) and what is missing."""
        from tkinter import messagebox
        if not self.require({'Decoded JSON': self.r_source}, files=('Decoded JSON',)):
            return
        source, expert, supplied = self.r_source.get(), self.r_expert.get().strip(), self.supplied_folder()
        self.set_status('busy', 'Checking what the project needs…')
        box = {}

        def work():
            try:
                box['result'] = core.dependency_report(source, expert or None, supplied or None)
            except Exception as exc:                     # unreadable input: shown, nothing written
                box['error'] = '%s: %s' % (type(exc).__name__, exc)

        t = threading.Thread(target=work, daemon=True)
        t.start()

        def wait():
            if t.is_alive():
                self.root.after(150, wait)
                return
            self.set_status('busy', 'Ready.')
            if 'error' in box:
                messagebox.showerror('Gira HomeServer Recovery', 'Could not read the input:\n%s' % box['error'])
                return
            self.text_window('What the project needs', core.INFO['r_supplied'] + '\n\n' + box['result'][1])
        wait()

    def text_window(self, title, text):
        tk, ttk = self.tk, self.ttk
        w = tk.Toplevel(self.root)
        w.title(title)
        w.geometry('760x520')
        t = tk.Text(w, wrap='word')
        sb = ttk.Scrollbar(w, command=t.yview)
        t.configure(yscrollcommand=sb.set)
        ttk.Button(w, text='Close', command=w.destroy).pack(side='bottom', pady=6)
        sb.pack(side='right', fill='y')
        t.pack(fill='both', expand=True)
        t.insert('1.0', text)
        t.configure(state='disabled')

    # ---- project panel (right)
    def project_panel(self, parent):
        tk, ttk = self.tk, self.ttk
        box = ttk.LabelFrame(parent, text='Project', padding=8)
        box.pack(side='right', fill='y', padx=(8, 0))
        self.panel = tk.Label(box, text='Choose a PRG.DAT (tab 2) or the decoded JSON (tab 3) to see what the project '
                                        'contains and which Expert version it needs.', justify='left', anchor='nw',
                              wraplength=220, width=30)
        self.panel.pack(fill='both', expand=True)
        self.panel_link = ttk.Label(box, text='', foreground='#1f4e9c', cursor='hand2', wraplength=220)
        self.panel_link.pack(fill='x', pady=(6, 0))
        self.panel_link.bind('<Button-1>', lambda e: self.panel_url and __import__('webbrowser').open(self.panel_url))
        self.panel_url = None

    def show_info(self, path):
        """Read the project summary in the background (a large PRG.DAT takes a few seconds). Each request gets a
        number; a result for an earlier request is dropped, so the panel always shows the file chosen last."""
        path = (path or '').strip()
        if not path or not pathlib.Path(path).is_file() or path == self.info_for:
            return
        self.info_for = path
        self.info_gen += 1
        gen = self.info_gen
        self.panel.configure(text='Reading %s…' % pathlib.Path(path).name, fg='#333333')

        def work():
            try:
                self.info_queue.put((gen, path, core.project_info(path), None))
            except Exception as exc:                     # not a program download: shown in the panel
                self.info_queue.put((gen, path, None, '%s: %s' % (type(exc).__name__, exc)))
        threading.Thread(target=work, daemon=True).start()
        if not self.info_polling:
            self.info_polling = True
            self.root.after(150, self.poll_info)

    def poll_info(self):
        """Keeps polling until the result of the latest request has arrived; earlier results are dropped."""
        latest = None
        while True:
            try:
                item = self.info_queue.get_nowait()
            except queue.Empty:
                break
            if item[0] == self.info_gen:
                latest = item
        if latest is None:
            self.root.after(150, self.poll_info)
            return
        self.info_polling = False
        _, path, info, error = latest
        if error:
            self.panel.configure(text='This file is not a program download the toolkit can read (a PRG.DAT, the '
                                      'projection.json of tab 2, or an HST saved by Expert).\n\nDetails: %s' % error,
                                 fg=COLOURS['error'])
            self.panel_link.configure(text='')
            self.panel_url = None
            return
        self.panel.configure(text='%s\n\n%s' % (pathlib.Path(path).name, '\n'.join(core.info_lines(info))),
                             fg='#000000')
        self.needed_expert, self.project = info['expert'], info
        self.panel_url = info['download_page'] or core.GIRA_DOWNLOADS
        want = info['recommended'] or info['expert']       # the recommended version first, when there is one
        self.panel_link.configure(text='Download Expert %s from the Gira website' % (want or ''))
        if info['recommended']:
            self.panel_url = core.GIRA_DOWNLOADS
        if want:
            installed = core.installed_experts().get(info['recommended']) or core.installed_experts().get(
                info['expert'])
            if installed and self.r_expert.get() in ('', self.auto['expert']):
                self.r_expert.set(str(installed))
                self.auto['expert'] = self.r_expert.get()
        self.expert_changed()

    def generate(self):
        from tkinter import messagebox
        need = {'Decoded JSON': self.r_source, 'Expert folder': self.r_expert, 'Save project in': self.r_out,
                'Project name': self.r_name}
        if not self.require(need, files=('Decoded JSON', 'Expert folder')):
            return
        if not core.project_name(self.r_name.get()):
            messagebox.showerror('Gira HomeServer Recovery', 'The project name needs at least one letter or digit '
                                 '(letters, digits, - and _ only).')
            return
        if core.expert_version(self.r_expert.get()) is None:
            messagebox.showerror('Gira HomeServer Recovery', 'No Expert program found in the Expert folder '
                                 '(experte.exe is missing). Expert can be downloaded from the Gira website.')
            return
        self.offer_library(self.r_expert.get().strip())
        src = self.r_source.get()
        reference = self.r_prg.get().strip() or core.original_download(src)
        if reference is None:
            messagebox.showerror('Gira HomeServer Recovery', 'Please fill in: Original PRG.DAT (the PRG.DAT this JSON '
                                 'was decoded from; the HST you save in Expert is compared with it later).',
                                 parent=self.root)
            return
        if not pathlib.Path(reference).is_file():
            messagebox.showerror('Gira HomeServer Recovery', 'Not found: %s' % reference, parent=self.root)
            return
        if src.lower().endswith('.json'):
            try:
                expected = json.loads(pathlib.Path(src).read_text('utf-8'))['source']['sha256']
            except (OSError, ValueError, KeyError):
                expected = None
            if expected and core.sha256(reference) != expected:
                messagebox.showerror('Gira HomeServer Recovery', 'This is not the PRG.DAT the JSON was decoded from '
                                     '(the contents differ). Choose the original one, or decode this PRG.DAT again '
                                     'in tab 2.', parent=self.root)
                return
        name = core.project_name(self.r_name.get())
        kind = core.project_kind(self.r_expert.get())
        folder = core.project_folder(self.r_out.get(), name, kind)     # '<name> HS3' in the chosen folder
        hs3 = folder / (name + '.' + kind.lower())

        work = core.work_folder(src)

        def then(code):
            if kind == 'HS3' and hs3.is_file() and hasattr(self, 'c_hs3'):  # handed on to tab 6, like tab 2 to tab 3
                self.c_hs3.set(str(hs3))
            if code == core.CANCELLED:                      # stopped at the dependency step: say what and why
                text = core.stop_report(work)
                if text:
                    self.text_window('Why step 03 stopped', text)
        self.run('reconstruct', core.reconstruct_command(
            src, str(folder), name, work,
            self.r_expert.get(), self.r_supplied.get() or None, rebuild=self.r_rebuild.get(), reference=reference),
            then=then)

    def audit_saved(self):
        from tkinter import filedialog, messagebox
        if not self.require({'Decoded JSON': self.r_source}, files=('Decoded JSON',)):
            return
        work = core.work_folder(self.r_source.get())
        if not (work / 'report.json').is_file():
            messagebox.showerror('Gira HomeServer Recovery', 'Generate the project first (button 1).')
            return
        hst = filedialog.askopenfilename(title='The HST you saved in Expert', filetypes=[('HST', '*.hst')])
        if not hst:
            return
        self.k_export.set(os.path.normpath(hst))       # tab 4 compares the same files
        reference = self.r_prg.get().strip() or core.original_download(self.r_source.get())
        if reference:
            self.k_reference.set(str(reference))
        checked = messagebox.askyesno('Expert check', 'Did Check (Prüfen) in Expert report "No errors found" '
                                                      '(Keine Fehler gefunden)?')
        self.run('reconstruct', core.resume_command(work, os.path.normpath(hst), checked))

    # ---- tab 6: step 06
    def convert_tab(self, book):
        tk = self.tk
        f = self.frame(book, '6 · Convert HS3 → HS4')
        self.c_hs3, self.c_blank = tk.StringVar(), tk.StringVar()
        self.c_out = tk.StringVar(value=str(core.data('Projects')))
        self.row(f, 'Expert 4.x project', self.c_hs3, [('Expert 4.x project', '*.hs3')], 0,
                 'the .hs3 file; its project folder must be next to it', info='c_hs3')
        self.row(f, 'Blank 4.13 project\n(optional)', self.c_blank, [('Expert 4.13 project', '*.hs4')], 2,
                 'leave empty: the built-in Expert 4.13 defaults are used', info='c_blank')
        self.row(f, 'Output folder', self.c_out, 'folder', 4, 'nothing is overwritten', info='c_out')
        installed = core.installed_experts().get('4.13')
        self.c_expert = tk.StringVar(value=str(installed) if installed else '')
        self.row(f, 'Expert 4.13 folder', self.c_expert, 'folder', 6,
                 'optional: program folder of Expert 4.13, or "From installer…" for the download from Gira',
                 extra=('From installer…', lambda: self.from_installer(self.c_expert)), info='c_expert')
        self.c_import = tk.BooleanVar(value=False)
        self.ttk.Checkbutton(f, variable=self.c_import, text='Optional: add the QuadClient templates the project uses '
                             'and Expert 4.13 lacks (only adds)').grid(row=8, column=1, columnspan=3, sticky='w')
        self.info_button(f, 'c_import', 'QuadClient templates and plug-ins', row=8, column=4, padx=(4, 0))
        self.button(f, 'Convert', self.convert, 9)

    def convert(self):
        if not self.require({'Expert 4.x project': self.c_hs3, 'Output folder': self.c_out},
                            files=('Expert 4.x project',)):
            return
        if self.c_blank.get().strip() and not os.path.isfile(self.c_blank.get().strip()):
            from tkinter import messagebox
            messagebox.showerror('Gira HomeServer Recovery', 'Not found: %s' % self.c_blank.get(), parent=self.root)
            return
        from tkinter import messagebox
        expert = self.c_expert.get().strip()               # its logic modules, compared with the project's
        if expert and os.path.isdir(expert):
            self.offer_library(os.path.normpath(expert))
        quad = core.documents_folder('4.13', 'quad')
        if self.c_import.get() and not quad.is_dir():
            messagebox.showerror('Gira HomeServer Recovery', 'Expert 4.13 QuadClient folder not found:\n%s' % quad)
            return
        if expert and not os.path.exists(expert):
            messagebox.showerror('Gira HomeServer Recovery', 'Expert 4.13 installer or folder not found:\n%s' % expert)
            return
        out = core.project_folder(self.c_out.get(), pathlib.Path(self.c_hs3.get()).stem, 'HS4')  # '<name> HS4'
        self.run('convert', core.convert_command(self.c_hs3.get(), self.c_blank.get().strip() or None, str(out),
                                                 quad if quad.is_dir() else None, self.c_import.get(),
                                                 os.path.normpath(expert) if expert else None))

    # ---- tab 4: step 04
    def compare_tab(self, book):
        tk = self.tk
        f = self.frame(book, '4 · Compare')
        self.k_export, self.k_reference = tk.StringVar(), tk.StringVar()
        self.k_mode = tk.StringVar(value='')
        for v in (self.k_export, self.k_reference):
            v.trace_add('write', lambda *_: self.compare_mode())
        hst = [('HST', '*.hst'), ('All', '*')]
        self.row(f, 'Export (HST)', self.k_export, hst, 0, 'the HST saved by Expert', info='k_export')
        self.row(f, 'Reference', self.k_reference, [('PRG.DAT or HST', '*.dat *.DAT *.hst'), ('All', '*')], 2,
                 'PRG.DAT of the HomeServer, or another HST', info='k_reference')
        self.ttk.Label(f, textvariable=self.k_mode, foreground='#1f4e9c').grid(row=4, column=1, columnspan=4,
                                                                             sticky='w', pady=4)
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

    # ---- tab 5: step 05
    def upload_tab(self, book):
        tk = self.tk
        f = self.frame(book, '5 · Upload')
        self.ttk.Label(f, text='Experimental. Replaces the project on the HomeServer and restarts it, after a backup. '
                       'For production transfers use Gira\'s own software.', foreground='#a05a00',
                       wraplength=640).grid(row=0, column=0, columnspan=5, sticky='w', pady=(0, 6))
        self.u_hst = tk.StringVar()
        self.u_expert = tk.StringVar()
        self.u_note = tk.StringVar()
        self.u_hst.trace_add('write', lambda *_: self.upload_note())
        self.row(f, 'HST file', self.u_hst, [('HST', '*.hst')], 1, 'saved by Expert (Transfer → Save in file)', info='u_hst')
        self.row(f, 'Expert folder\n(optional)', self.u_expert, 'folder', 3, 'may stay empty; with it the HST signature is '
                 'checked too', extra=('From installer…', lambda: self.from_installer(self.u_expert)), info='u_expert')
        self.u_note_label = tk.Label(f, textvariable=self.u_note, anchor='w', justify='left', wraplength=640)
        self.u_note_label.grid(row=12, column=0, columnspan=5, sticky='w', pady=(8, 0))
        self.u = self.connection_fields(f, 'u', 5)
        self.u_folder = tk.StringVar(value=str(core.data('Backups')))
        self.row(f, 'Backup folder', self.u_folder, 'folder', 9, 'a new HS-Upload-<time> folder is made here', info='u_folder')
        buttons = self.ttk.Frame(f)
        buttons.grid(row=11, column=1, columnspan=3, sticky='w')
        for text, cmd in (('Check HST (offline)', self.check_upload), ('Back up and upload…', self.upload)):
            b = self.ttk.Button(buttons, text=text, command=cmd)
            b.pack(side='left', padx=(0, 8), pady=(10, 0))
            self.buttons.append(b)

    def upload_note(self):
        """Never let an unchecked project look ready: say whether this HST passed the audit of the guided recovery."""
        hst = self.u_hst.get().strip()
        if not hst:
            self.u_note.set('')
        elif self.ws and self.ws.audited_hst(hst):
            self.u_note.set('This HST passed Expert\'s Check and the audit in the open recovery.')
            self.u_note_label.configure(fg=COLOURS['ok'])
        else:
            self.u_note.set('This HST has not passed the audit of the open recovery (or no recovery is open). Do not '
                            'transfer a project that was not checked by Expert and audited against the original.')
            self.u_note_label.configure(fg=COLOURS['error'])

    def check_upload(self):
        if self.require({'HST file': self.u_hst}, files=('HST file',)):
            self.run('check', core.check_upload_command(self.u_hst.get(), self.u_expert.get() or None))

    def upload(self):
        v = self.u
        if not self.require({'HST file': self.u_hst, 'HomeServer IP address': v['host'], 'Username': v['user'],
                             'Password': v['password'], 'Backup folder': self.u_folder},
                            files=('HST file', 'Backup folder')):
            return
        from tkinter import messagebox
        if not (self.ws and self.ws.audited_hst(self.u_hst.get())) and not messagebox.askyesno(
                'Not audited', 'This HST has not passed the audit of the open recovery. Uploading a project that was '
                'not checked by Expert and audited against the original can stop your installation from working.\n\n'
                'Continue anyway?', icon='warning', default='no', parent=self.root):
            return
        password = self.take_password(v['password'])
        if password is None:
            return
        tool = core.load(core.UPLOAD)
        hst, expert, folder = self.u_hst.get(), self.u_expert.get(), self.u_folder.get()
        host, port, user, tunnel = v['host'].get(), v['port'].get(), v['user'].get(), v['tunnel'].get()

        def work(progress, ask):
            salt = tool.find_salt(expert) if expert and pathlib.Path(expert).exists() else None
            return tool.upload_flow(hst, host, port, user, password,
                                    lambda: ask('Backup saved. Type UPLOAD to replace the project on %s and restart '
                                                'it:' % host.strip(), 'UPLOAD'), progress, salt, folder,
                                    tunnel=tunnel)
        self.run_inline('upload', work)

    def take_password(self, var):
        """The password as bytes, cleared from the field at once (the tools keep it only for the run)."""
        from tkinter import messagebox
        password = core.password_bytes(var.get())
        var.set('')
        if password is None:
            messagebox.showerror('Gira HomeServer Recovery', 'The password has characters the HomeServer does not '
                                                             'accept (ISO-8859-1 only).')
        return password

    # ---- running a tool
    def require(self, fields, files=()):
        from tkinter import messagebox
        missing = [k for k, v in fields.items() if not v.get().strip()]
        for k in files:                                 # the tool's own Data folders are made when first used
            value = fields[k].get().strip()
            if value and core.in_data(value) and not pathlib.Path(value).suffix:
                pathlib.Path(value).mkdir(parents=True, exist_ok=True)
        absent = [k for k in files if fields[k].get().strip() and not pathlib.Path(fields[k].get()).exists()]
        if missing or absent:
            messagebox.showerror('Gira HomeServer Recovery', '\n'.join(
                ['Please fill in: %s' % k for k in missing] + ['Not found: %s' % fields[k].get() for k in absent]))
            return False
        return True

    def start(self, tool, stoppable):
        self.tool, self.busy, self.output = tool, True, []
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')
        self.set_status('busy', 'Running… (the technical output is under "Show details")')
        self.explanation.configure(text='')
        for b in self.buttons + list(self.g_actions.winfo_children()):
            b.configure(state='disabled')
        self.stop_button.configure(state='normal' if stoppable else 'disabled')
        self.progress.configure(mode='indeterminate')
        self.progress.start(40)

    def run_inline(self, tool, work):
        """Steps 01 and 05: work(progress, ask) runs in a thread; ask() shows a typed confirmation in the window."""
        self.proc, self.then = None, None
        self.start(tool, stoppable=False)

        def target():
            try:
                code = work(self.lines.put, self.ask)
            except Exception as exc:                    # the tools stop with Blocked before anything is sent
                self.lines.put('Stopped: %s' % (exc if type(exc).__name__ == 'Blocked' else type(exc).__name__))
                code = 1
            self.lines.put(('done', code))
        threading.Thread(target=target, daemon=True).start()
        self.root.after(100, self.poll)

    def ask(self, prompt, expected):
        """Called from the worker thread: wait for the answer typed in the window."""
        done, box = threading.Event(), {}
        self.lines.put(('ask', prompt, expected, done, box))
        done.wait()
        return box.get('ok', False)

    def run(self, tool, cmd, then=None):
        """Run a tool's command line; then(exit code) is called when it ends (None: stopped by you)."""
        self.then = then
        self.start(tool, stoppable=True)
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
            if isinstance(line, tuple) and line[0] == 'done':
                self.finish(line[1])
                return
            if isinstance(line, tuple) and line[0] == 'ask':
                from tkinter import simpledialog
                _, prompt, expected, done, box = line
                answer = simpledialog.askstring('Confirm', prompt, parent=self.root)
                box['ok'] = answer == expected
                done.set()
                continue
            self.output.append(line)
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
        self.busy = False
        if error:
            self.log_line(error)
        level, text = core.outcome(self.tool, code)
        self.set_status(level, text)
        hints = core.explain(self.output + ([error] if error else [])) if level in ('warn', 'error') else []
        self.explanation.configure(text='\n'.join('What to do: ' + h for h in hints))
        then, self.then = self.then, None
        if then:
            try:
                then(code)
            except Exception as exc:                    # the workspace could not be updated: said, not hidden
                self.set_status('error', 'The recovery folder could not be updated: %s' % exc)
            self.refresh()
            return
        if self.tool == 'extract' and code == 0 and core.downloaded_prg(self.output):
            self.d_prg.set(core.downloaded_prg(self.output))
            if self.extract_for_ws and self.ws:
                self.extract_for_ws = False
                self.ws.set_download(core.downloaded_prg(self.output))
                self.modes.select(0)
                self.set_status('ok', 'PRG.DAT downloaded and verified, and added to the recovery. Next: Decode.')
                self.refresh()
        if self.tool == 'decode' and code == 0 and core.decoded_json(self.output):
            self.r_source.set(core.decoded_json(self.output))
            if os.path.isfile(self.d_prg.get().strip()):     # the PRG.DAT just decoded is the original of tab 3
                self.r_prg.set(os.path.normpath(self.d_prg.get().strip()))
                self.auto['prg'] = self.r_prg.get()
                self.k_reference.set(self.r_prg.get())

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
