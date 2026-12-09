#!/usr/bin/env python3
"""Workflow tests of the recovery window itself: the guided recovery driven through its buttons, with the file
dialogs and questions answered by the test. Synthetic data only; no HomeServer, no Gira files. Needs a screen
(tkinter); without one the tests are skipped and say so.

Covered: a new recovery, choosing the PRG.DAT, decoding with the real step 02, a missing part in the checklist, the
experimental rebuild declined and then chosen, a rebuild that fails without Gira's sample project (with its
explanation in plain words), a run stopped with Stop, another PRG.DAT making the later steps outdated, closing and
reopening the window (the recovery continues), the project panel when two files are chosen quickly, and the upload
tab's warning for an HST that was not audited, and the tunnel option of tab 1.

  python3 gui_tests.py --self-test
"""
import json
import os
import pathlib
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def pump(root, until, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        root.update()
        if until():
            return True
        time.sleep(0.02)
    return False


def scenarios(tmp, tk):
    import gui_core as core
    import recovery_gui as gui
    import workspace_tests
    from tkinter import filedialog, messagebox, simpledialog
    checks = []
    expert, prg, other = workspace_tests.fixture(tmp)
    env_home = tmp / 'home'
    env_home.mkdir()
    os.environ['HOME'] = os.environ['USERPROFILE'] = os.environ['APPDATA'] = str(env_home)
    answers = {}
    shown = []
    filedialog.askdirectory = lambda **kw: answers.pop('dir', '')
    filedialog.askopenfilename = lambda **kw: answers.pop('file', '')
    filedialog.askopenfilenames = lambda **kw: answers.pop('files', ())
    messagebox.askyesno = lambda title, text, **kw: shown.append((title, text)) or answers.pop('yes', False)
    messagebox.showerror = lambda title, text, **kw: shown.append((title, text))
    messagebox.showinfo = lambda title, text, **kw: shown.append((title, text))
    simpledialog.askstring = lambda title, prompt, **kw: answers.pop('text', None)
    gui.open_folder = lambda path: shown.append(('open', str(path)))

    core.DATA = tmp / 'tool' / 'Data'                   # the tool's own Data folder, here in the test folder
    root = tk.Tk()
    app = gui.App(root)
    checks.append(('everything the window makes goes into the Data folder next to the tools by default',
                   all(pathlib.Path(v.get()).parent == core.DATA for v in (app.e_folder, app.r_out, app.c_out,
                                                                           app.u_folder))
                   and core.default_workspace().parent == core.DATA / 'Recoveries'))
    app.r_name.set('prg 4.dec')
    typed = app.r_name.get()
    app.r_name.set('Recovered')
    checks.append(('the Project name field turns a space or dot into _ as it is typed', typed == 'prg_4_dec'))
    checks.append(('the Sun Valley theme shipped in gui/third_party is used, with a blue main button%s'
                   % ('' if gui.THEME_ERROR is None else ' (%s)' % gui.THEME_ERROR),
                   app.theme == 'sun valley' and app.accent() == {'style': 'Accent.TButton'}))
    unpacked = tmp / 'tool' / 'Data' / 'Expert' / '4.13'
    (unpacked / '$DOCUMENTS' / 'Gira' / 'HS+FS Experte 4.13' / 'logic').mkdir(parents=True)
    (unpacked / '$DOCUMENTS' / 'Gira' / 'HS+FS Experte 4.13' / 'logic' / '1_a.hsl').write_bytes(b'x')
    real_known = core.known_folder
    core.known_folder = lambda name: tmp / 'me' / 'Documents' if name == 'Documents' else None
    answers['yes'] = True
    app.offer_library(str(unpacked))
    copied = (tmp / 'me' / 'Documents' / 'Gira' / 'HS+FS Experte 4.13' / 'logic' / '1_a.hsl').is_file()
    asked = len(shown)
    app.offer_library(str(unpacked))
    checks.append(('an unpacked Expert: the window offers to copy its library to your own Documents, where Expert '
                   'looks for it, once',
                   copied and len(shown) == asked and any('only adds' in t.lower() for _, t in shown)))
    core.known_folder = real_known
    shown.clear()
    dl = tmp / 'ux' / 'HS-Recovery-1'
    (dl / 'PRG-Decode-1').mkdir(parents=True)
    (dl / 'prg.dat').write_bytes(b'synthetic program')
    (dl / 'PRG-Decode-1' / 'projection.json').write_text(json.dumps({'source': {'sha256': core.sha256(dl / 'prg.dat')}}))
    app.r_source.set(str(dl / 'PRG-Decode-1' / 'projection.json'))
    found = app.r_prg.get()
    app.r_prg.set(str(tmp / 'mine.dat'))
    app.r_source.set(str(dl / 'PRG-Decode-1' / 'projection.json') + ' ')
    checks.append(('tab 3 shows the original PRG.DAT in its own field, found next to the decoded folder; one you '
                   'chose yourself stays',
                   found == str(dl / 'prg.dat') and app.r_prg.get() == str(tmp / 'mine.dat')))
    checks.append(('tab 4\'s reference is filled in with the same original PRG.DAT',
                   app.k_reference.get() == str(dl / 'prg.dat')))
    app.k_reference.set('')
    app.r_source.set('')
    app.r_prg.set('')
    elsewhere = tmp / 'ux' / 'Elsewhere' / 'prg.dat'               # a PRG.DAT outside Data, decoded to Data\Decoded
    elsewhere.parent.mkdir(parents=True)
    elsewhere.write_bytes(b'synthetic program 2')
    app.d_prg.set(str(elsewhere))
    app.tool, app.output = 'decode', ['Written to %s' % (tmp / 'ux' / 'PRG-Decode-2')]
    app.finish(0)
    checks.append(('after Decode, tab 3 gets the decoded JSON and the PRG.DAT chosen in tab 2, also when that PRG.DAT '
                   'is elsewhere; tab 4 the same PRG.DAT',
                   app.r_source.get() == str(tmp / 'ux' / 'PRG-Decode-2' / 'projection.json')
                   and app.r_prg.get() == os.path.normpath(str(elsewhere))
                   and app.k_reference.get() == app.r_prg.get()))
    for v in (app.k_reference, app.r_source, app.r_prg, app.d_prg):
        v.set('')
    app.output = []
    checks.append(('the window opens on the guided recovery, with nothing open and the technical output hidden',
                   app.modes.index('current') == 0 and app.ws is None and not app.details.winfo_manager()
                   and app.g_title.cget('text') == 'Start a recovery'))

    answers['dir'] = str(tmp)
    app.new_workspace()
    ws = app.ws
    checks.append(('"New recovery…" makes a recovery folder and asks for the PRG.DAT first',
                   ws is not None and ws.folder.parent == tmp.resolve() and app.g_title.cget('text').startswith('Get the program')))
    app.g_expert.set(str(expert))
    app.g_out.set(str(tmp / 'Projekte'))

    answers['file'] = str(prg)
    app.choose_download()
    app.guided_decode()
    done = pump(root, lambda: not app.busy)
    checks.append(('Decode runs step 02 and passes its output on; the next step asks to check what is needed',
                   done and ws.state('decode') == 'passed' and app.g_title.cget('text') == 'Check what the project needs'))

    app.check_dependencies()
    pump(root, lambda: ws.state('dependencies') != 'not started' and not app.status.cget('text').startswith('Checking'))
    pump(root, lambda: app.g_tree.get_children())
    first = app.g_tree.item(app.g_tree.get_children()[0], 'values')
    checks.append(('missing parts are listed first in the checklist, and the rebuild waits for a choice',
                   ws.state('dependencies') == 'needs_choice' and first[0] == 'Missing'
                   and 'missing' in app.g_title.cget('text') and ws.policy() == 'stop'))

    answers['yes'] = False
    app.experimental()
    declined = ws.policy() == 'stop' and shown[-1][0] == 'Experimental rebuild' and 'not the original' in shown[-1][1]
    answers['yes'] = True
    app.experimental()
    checks.append(('the experimental rebuild is explained and only used after "Yes"; "No" changes nothing',
                   declined and ws.policy() == 'rebuild' and ws.state('dependencies') == 'accepted'))

    app.guided_reconstruct()
    done = pump(root, lambda: not app.busy, 120)
    checks.append(('a rebuild without Gira\'s sample project fails, with what to do in plain words',
                   done and ws.state('reconstruct') == 'failed'
                   and 'sample project was not found' in app.explanation.cget('text')
                   and 'sample project was not found' in app.g_text.cget('text')))

    slow = core.python(HERE / 'gui_tests.py', '--sleep')
    app.run('reconstruct', slow, then=lambda code: ws.finish_reconstruct(code, app.output, {
        'work': str(ws.fresh('work')), 'name': 'x', 'out': str(tmp)}))
    started = pump(root, lambda: 'working' in app.output, 60)
    app.stop()
    done = pump(root, lambda: not app.busy, 60)
    stopped = (done and app.status.cget('text') == 'Stopped by you.' and ws.state('reconstruct') == 'stopped'
               and app.g_title.cget('text') == 'Rebuild the project')
    checks.append(('Stop ends a running step; it is shown as stopped, not as done%s' % ('' if stopped else
                   ' (started %s, done %s, status %r, state %r, title %r)' % (started, done, app.status.cget('text'),
                   ws.state('reconstruct'), app.g_title.cget('text'))), stopped))

    app.toggle_details()
    root.update()
    checks.append(('"Show details" shows the tools\' own output', app.details.winfo_manager() == 'pack'
                   and app.log.get('1.0', 'end').strip() != ''))

    answers['file'] = str(other)
    app.choose_download()
    texts = [app.g_steps[s][1].cget('text') for s in ('decode', 'dependencies')]
    checks.append(('another PRG.DAT: decoding is marked to run again and later steps wait',
                   'run again' in texts[0] and 'later' in texts[1] and app.g_title.cget('text') == 'Decode the program'))
    answers['file'] = str(prg)
    app.choose_download()

    hst = tmp / 'random.hst'
    hst.write_bytes(b'PK')
    app.u_hst.set(str(hst))
    checks.append(('the upload tab warns that an HST was not audited', 'has not passed the audit' in app.u_note.get()))
    answers['yes'] = False
    count = len(shown)
    app.u['host'].set('192.0.2.10')
    app.u['user'].set('u')
    app.u['password'].set('p')
    app.u_folder.set(str(tmp))
    app.upload()
    checks.append(('upload of an unaudited HST asks first; "No" stops before anything is sent',
                   len(shown) == count + 1 and shown[-1][0] == 'Not audited' and not app.busy
                   and app.u['password'].get() == 'p'))
    app.u['password'].set('')

    app.e['host'].set('127.0.0.1')
    app.e['port'].set('18000')
    app.e['user'].set('u')
    app.e['password'].set('p')
    app.e_folder.set(str(tmp))
    off = app.e['tunnel'].get() is False
    app.extract()
    pump(root, lambda: not app.busy, 30)
    refused = any('Only RFC 1918' in l for l in app.output) and 'tick "through a tunnel"' in app.explanation.cget('text')
    app.e['tunnel'].set(True)
    app.e['password'].set('p')
    answers['text'] = 'no'                              # not PRG: the read is not confirmed
    app.extract()
    pump(root, lambda: not app.busy, 30)
    checks.append(('tunnel option: off by default, 127.0.0.1 refused with an explanation; ticked, the address is '
                   'accepted and the read still waits for the typed PRG (nothing sent, no folder made)',
                   off and refused and any('nothing sent' in l for l in app.output)
                   and not any(p.name.startswith('HS-Recovery-') for p in tmp.iterdir())))

    a, b = tmp / 'a' / 'prg.dat', tmp / 'b' / 'prg.dat'
    a.parent.mkdir()
    b.parent.mkdir()
    a.write_bytes(prg.read_bytes())
    b.write_bytes(other.read_bytes())
    app.show_info(str(a))
    app.show_info(str(b))
    pump(root, lambda: not app.panel.cget('text').startswith('Reading'))
    pump(root, lambda: not app.info_polling, 10)
    checks.append(('two files chosen quickly: the panel shows the one chosen last',
                   app.panel.cget('text').startswith('prg.dat') and str(app.info_for) == str(b)
                   and 'Records: 2' in app.panel.cget('text')))

    sys.path.insert(0, str(HERE.parent / '03-reconstruction'))
    import expert_unpack
    seven = expert_unpack.sevenzip()
    if seven:
        (tmp / 'inst').mkdir()
        answers['file'] = str(expert_unpack.synthetic_installer(tmp / 'inst', seven))
        app.from_installer(app.r_expert)
        done = pump(root, lambda: not app.busy, 120)
        checks.append(('"From installer…": the Expert download is unpacked (not run) and its folder becomes the Expert '
                       'folder', done and app.r_expert.get() == str(core.DATA / 'Expert' / '9.9')
                       and 'unpacked' in app.status.cget('text') and '9.9' in app.r_expert_note.get()))

    states = ws.states()
    app.modes.select(1)
    root.update()
    root.destroy()
    root = tk.Tk()
    app2 = gui.App(root)
    checks.append(('closing and starting the window again continues the same recovery where it was, on the page '
                   'used last (here the six tabs)',
                   app2.ws is not None and app2.ws.folder == ws.folder and app2.ws.states() == states
                   and app2.g_expert.get() == str(expert) and app2.modes.index('current') == 1))
    app2.modes.select(0)
    root.update()
    root.destroy()
    root = tk.Tk()
    app3 = gui.App(root)
    checks.append(('back on the guided recovery: the next start opens there again', app3.modes.index('current') == 0))
    root.destroy()
    return checks


def main(argv):
    if '--sleep' in argv:                               # a slow stand-in tool for the Stop test
        print('working', flush=True)
        time.sleep(300)                                 # ended by the test's Stop long before
        return 0
    try:
        import tkinter as tk
        tk.Tk().destroy()
    except Exception as exc:                            # no tkinter or no screen: nothing to show a window on
        print('Ran 0 checks: skipped, no screen for a window (%s)' % type(exc).__name__)
        return 0
    with tempfile.TemporaryDirectory() as t:
        checks = scenarios(pathlib.Path(t), tk)
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', n))
    print('Ran %d checks, %d failed' % (len(checks), len(failed)))
    if not failed:
        print('OK')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
