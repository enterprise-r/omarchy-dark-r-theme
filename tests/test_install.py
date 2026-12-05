import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('manage', ROOT/'scripts/manage.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
sys.path.insert(0, str(ROOT/'scripts'))
import dark_r_common as common  # noqa: E402

BASE = {'version': 1, 'idle': {'lock': 420}, 'plugins': [{'id': 'personal.lock'}],
        'bar': {'position': 'top', 'centerAnchor': 'omarchy.clock', 'layout': {
            'left': [{'id': 'omarchy.menu'}, {'id': 'omarchy.workspaces'}, {'id': 'personal.chat'}],
            'center': [{'id': 'omarchy.clock', 'format': 'HH:mm', 'timezone': 'Europe/Zurich'}],
            'right': [{'id': 'omarchy.audio'}, {'id': 'personal.agent', 'color': 'green'}]}}}


class Installation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)/'user'
        self.config = self.home/'.config/omarchy'
        self.shell = self.config/'shell.json'
        m.write_json(self.shell, BASE)
        self.platform = Path(self.tmp.name)/'platform'
        marker = self.platform/'shell/Ui/PluginBarApi.qml'
        marker.parent.mkdir(parents=True)
        marker.write_text('supported')
        self.checkout = self.checkout_copy()
        self.hook = self.config/'hooks/theme-set.d/dark-r.sh'
        self.record = self.home/'.local/state/omarchy-dark-r/install.json'
    def checkout_copy(self):
        # The installer only runs from the theme checkout Omarchy cloned.
        theme = self.config/'themes/dark-r'
        (theme/'scripts').mkdir(parents=True)
        shutil.copytree(ROOT/'plugins', theme/'plugins')
        for script in ('dark_r_common.py', 'gtk3.py', 'gtk4-libadwaita.py', 'firefox-chrome.py', 'wallpapers.py'):
            shutil.copy2(ROOT/'scripts'/script, theme/'scripts'/script)
        (theme/'.git').mkdir()
        return theme
    def install(self, **kwargs):
        kwargs.setdefault('source', self.checkout)
        return m.install(self.home, apply=False, omarchy_path=self.platform, **kwargs)
    def uninstall(self, **kwargs):
        kwargs.setdefault('source', self.checkout)
        return m.uninstall(self.home, apply=False, **kwargs)
    def layout(self):
        return json.loads(self.shell.read_text())['bar']['layout']
    def ids(self):
        return [x['id'] for entries in self.layout().values() for x in entries]
    def test_round_trip_preserves_unrelated_changes(self):
        self.install()
        d = json.loads(self.shell.read_text())
        clock = next(x for x in d['bar']['layout']['left'] if x['id'] == 'dark-r.clock')
        self.assertEqual((clock['format'], clock['timezone']), ('HH:mm', 'Europe/Zurich'))
        self.assertIn('dark-r.plate', [x['id'] for x in d['bar']['layout']['right']])
        self.assertIn({'id': 'dark-r.stars', 'shown': False}, d['bar']['layout']['left'])
        self.assertEqual(d['bar']['layout']['center'][0]['id'], 'dark-r.workspaces')
        self.assertNotIn('centerAnchor', d['bar'])
        self.assertEqual((d['idle'], d['plugins']), (BASE['idle'], BASE['plugins']))
        d['idle']['lock'] = 900
        d['bar']['layout']['right'].append({'id': 'new.widget'})
        clock['timezone'] = 'UTC'
        m.write_json(self.shell, d)
        self.uninstall()
        d = json.loads(self.shell.read_text())
        self.assertEqual(d['idle']['lock'], 900)
        self.assertEqual(d['bar']['layout']['right'][-1]['id'], 'new.widget')
        self.assertEqual(d['bar']['layout']['center'][0], {'id': 'omarchy.clock', 'format': 'HH:mm', 'timezone': 'UTC'})
        self.assertEqual(d['bar']['centerAnchor'], 'omarchy.clock')
        self.assertFalse(any(i.startswith('dark-r.') for i in self.ids()))
        self.assertFalse(self.hook.exists())
        self.assertEqual(list((self.config/'plugins').iterdir()), [])
        self.assertFalse(self.record.parent.exists())
        self.assertTrue((self.checkout/'plugins/dark-r.clock/BarWidget.qml').is_file())
    def test_plugins_are_links_into_the_checkout(self):
        self.install()
        for plugin in (self.checkout/'plugins').iterdir():
            link = self.config/'plugins'/plugin.name
            self.assertTrue(link.is_symlink(), plugin.name)
            self.assertEqual(link.resolve(), plugin.resolve())
        # A plugin the checkout drops loses its link on the next run.
        shutil.rmtree(self.checkout/'plugins/dark-r.band')
        self.install()
        self.assertFalse((self.config/'plugins/dark-r.band').is_symlink())
    def test_one_hook_runs_the_checkout_scripts(self):
        self.install()
        text = self.hook.read_text()
        self.assertTrue(os.access(self.hook, os.X_OK))
        self.assertIn(f'scripts="{self.checkout}/scripts"', text)
        for name in m.HOOK_SCRIPTS:
            self.assertTrue((self.checkout/'scripts'/f'{name}.py').is_file(), name)
            self.assertIn(name, text)
        self.assertEqual(sorted(p.name for p in (self.config/'hooks').rglob('*') if p.is_file()), ['dark-r.sh'])
        result = subprocess.run(['bash', '-n', str(self.hook)], capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
    def test_hook_does_nothing_without_the_checkout(self):
        self.install()
        shutil.rmtree(self.checkout)
        result = subprocess.run(['bash', str(self.hook)], capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stderr), (0, ''))
    def test_running_again_keeps_the_bar_as_arranged(self):
        self.install()
        d = json.loads(self.shell.read_text())
        d['bar']['layout']['right'].insert(0, d['bar']['layout']['left'].pop(0))
        m.write_json(self.shell, d)
        self.install()
        self.assertEqual(json.loads(self.shell.read_text()), d)
        # The first run's record still undoes the swap.
        self.uninstall()
        self.assertEqual(self.layout()['center'][0]['id'], 'omarchy.clock')
    def test_running_again_after_a_bar_reset_puts_the_widgets_back(self):
        self.install()
        m.write_json(self.shell, BASE)
        self.install()
        self.assertIn('dark-r.workspaces', self.ids())
        self.assertEqual(self.ids().count('dark-r.plate'), 1)
    def test_running_again_replaces_what_an_older_installer_copied(self):
        old_plugin = self.config/'plugins/dark-r.clock'
        old_plugin.mkdir(parents=True)
        (old_plugin/'Model.js').write_text('// copied\n')
        hooks = self.config/'hooks'
        (hooks/'theme-set.d').mkdir(parents=True)
        for name in ('dark-r-gtk3.py', 'dark_r_common.py', 'theme-set.d/dark-r-gtk3.sh', 'theme-set.d/other.sh'):
            (hooks/name).write_text('# old\n')
        self.install()
        self.assertTrue(old_plugin.is_symlink())
        self.assertEqual(sorted(str(p.relative_to(hooks)) for p in hooks.rglob('*') if p.is_file()),
                         ['theme-set.d/dark-r.sh', 'theme-set.d/other.sh'])
    def test_other_plugins_are_left_alone(self):
        mine = self.config/'plugins/personal.lock'
        mine.mkdir(parents=True)
        elsewhere = self.config/'plugins/dark-r.lock'
        elsewhere.mkdir()
        self.install()
        self.uninstall()
        self.assertTrue(mine.is_dir())
        self.assertTrue(elsewhere.is_dir())
    def test_center_group_stays_beside_the_workspaces(self):
        d = copy.deepcopy(BASE)
        d['bar']['layout']['centerBegin'] = [{'id': 'personal.before'}]
        d['bar']['layout']['center'] = [
            {'id': 'omarchy.indicators'},
            {'id': 'omarchy.clock', 'format': 'HH:mm', 'timezone': 'Europe/Zurich'},
            {'id': 'omarchy.elsewhen'},
        ]
        d['bar']['layout']['centerEnd'] = [{'id': 'personal.after'}]
        m.write_json(self.shell, d)
        self.install()
        laid = self.layout()
        self.assertEqual([x['id'] for x in laid['centerBegin']], ['personal.before', 'omarchy.indicators'])
        self.assertEqual([x['id'] for x in laid['center']], ['dark-r.workspaces'])
        self.assertEqual([x['id'] for x in laid['centerEnd']], ['omarchy.elsewhen', 'personal.after'])
        self.assertEqual(laid['left'][1]['id'], 'dark-r.clock')
        current = json.loads(self.shell.read_text())
        current['bar']['layout']['centerEnd'].append({'id': 'new.widget'})
        m.write_json(self.shell, current)
        self.uninstall()
        layout = self.layout()
        self.assertEqual([x['id'] for x in layout['center']], ['omarchy.indicators', 'omarchy.clock', 'omarchy.elsewhen'])
        self.assertEqual([x['id'] for x in layout['left']], ['omarchy.menu', 'omarchy.workspaces', 'personal.chat'])
        self.assertEqual(layout['centerEnd'][-1]['id'], 'new.widget')
        self.assertEqual([x['id'] for x in layout['centerBegin']], ['personal.before'])
    def test_dropped_indicators_skin_gives_omarchy_its_widget_back(self):
        self.install()
        d = json.loads(self.shell.read_text())
        d['bar']['layout']['right'].insert(0, {'id': 'dark-r.indicators', 'items': ['NightLight']})
        m.write_json(self.shell, d)
        (self.config/'plugins/dark-r.indicators').symlink_to(self.checkout/'plugins/dark-r.indicators')
        self.install()
        self.assertEqual(self.layout()['right'][0], {'id': 'omarchy.indicators', 'items': ['NightLight']})
        self.assertFalse((self.config/'plugins/dark-r.indicators').is_symlink())
        d['bar']['layout']['right'][0]['id'] = 'dark-r.indicators'
        m.write_json(self.shell, d)
        self.uninstall()
        self.assertEqual(self.layout()['right'][0], {'id': 'omarchy.indicators', 'items': ['NightLight']})
    def test_uninstall_without_a_record_still_restores_the_widgets(self):
        d = copy.deepcopy(BASE)
        d['bar']['layout']['center'].insert(0, {'id': 'omarchy.menu', 'size': 2})
        m.write_json(self.shell, d)
        self.install()
        self.record.unlink()
        self.uninstall()
        # Without the record the widgets come back where they stand.
        self.assertIn({'id': 'omarchy.menu', 'size': 2}, [x for entries in self.layout().values() for x in entries])
        self.assertFalse(any(i.startswith('dark-r.') for i in self.ids()))
        self.assertEqual(self.ids().count('omarchy.clock'), 1)
    def test_uninstall_twice_changes_nothing_more(self):
        self.install()
        self.uninstall()
        once = self.shell.read_text()
        self.uninstall()
        self.assertEqual(self.shell.read_text(), once)
    def test_old_geometry_blocks_are_taken_out(self):
        # Window borders come from the theme; nothing else sets them.
        look = self.home/'.config/hypr/looknfeel.lua'
        look.parent.mkdir(parents=True)
        mine = 'hl.config({ general = { gaps_in = 2 } })\n'
        old = ('\n-- BEGIN Dark-R geometry\nhl.config({ general = { border_size = 1 } })\n-- END Dark-R geometry\n'
               '\n-- BEGIN Dark-R corners\nhl.config({ decoration = { rounding = 10 } })\n-- END Dark-R corners\n')
        look.write_text(mine + old)
        self.install()
        self.assertEqual(look.read_text(), mine)
        look.write_text(mine + old)
        self.uninstall()
        self.assertEqual(look.read_text(), mine)
    def test_install_leaves_window_geometry_alone(self):
        look = self.home/'.config/hypr/looknfeel.lua'
        self.install()
        self.assertFalse(look.exists())
    def test_symlinked_shell_json_is_written_through(self):
        real = self.home/'.dotfiles/shell.json'
        real.parent.mkdir(parents=True)
        shutil.move(self.shell, real)
        self.shell.symlink_to(real)
        self.install()
        self.assertTrue(self.shell.is_symlink())
        self.assertIn('dark-r.workspaces', real.read_text())
    def test_vertical_bar_is_refused_before_any_change(self):
        d = copy.deepcopy(BASE)
        d['bar']['position'] = 'left'
        m.write_json(self.shell, d)
        with self.assertRaisesRegex(RuntimeError, 'omarchy bar position top'):
            self.install()
        self.assertEqual(json.loads(self.shell.read_text()), d)
        self.assertFalse((self.config/'plugins').exists())
        self.assertFalse(self.hook.exists())
    def test_only_runs_from_the_checkout(self):
        elsewhere = Path(self.tmp.name)/'clone'
        shutil.copytree(self.checkout, elsewhere)
        with self.assertRaisesRegex(RuntimeError, 'from the theme checkout'):
            self.install(source=elsewhere)
        shutil.rmtree(self.checkout/'.git')
        with self.assertRaisesRegex(RuntimeError, 'omarchy theme install'):
            self.install()
        self.assertFalse(self.hook.exists())
    def test_gitdir_file_counts_as_a_checkout(self):
        shutil.rmtree(self.checkout/'.git')
        (self.checkout/'.git').write_text('gitdir: /elsewhere\n')
        self.install()
        self.assertTrue(self.hook.exists())
    def test_no_apply_uninstall_leaves_gtk_services_alone(self):
        self.install()
        with patch.object(m.subprocess, 'run') as run:
            self.uninstall()
        gtk = [call.args[0] for call in run.call_args_list
               if any(str(part).endswith(('gtk3.py', 'gtk4-libadwaita.py')) for part in call.args[0])]
        self.assertEqual(len(gtk), 2)
        for cmd in gtk:
            self.assertIn('--no-restart', cmd)
    def test_cli_has_only_uninstall(self):
        with patch('sys.stderr', io.StringIO()):
            for retired in ('--reinstall', '--light', '--theme-only', '--dry-run', '--no-apply', 'gtk'):
                with self.assertRaises(SystemExit, msg=retired):
                    m.main([retired])

class Generators(unittest.TestCase):
    """Palettes and files the hooks and build.py generate."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)/'user'
        self.home.mkdir()
    def test_gtk4_palette_generator(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('gtk4', ROOT/'scripts'/'gtk4-libadwaita.py')
        g = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(g)
        css = g.build_css(g.load_colors(ROOT/'colors.toml'))
        # Chosen and checked are green. Amber is only hover and warn.
        self.assertIn('@define-color accent_bg_color #77af8a;', css)
        self.assertIn('@define-color accent_color #77af8a;', css)
        self.assertIn('--window-bg-color: #0c040f;', css)
        self.assertIn('--view-bg-color: #0c040f;', css)
        self.assertIn('--accent-fg-color: #0c040f;', css)
        self.assertIn('--accent-color: #77af8a;', css)
        self.assertIn('--accent-bg-color: #77af8a;', css)
        self.assertNotIn('oklab(', css)
        self.assertIn('--headerbar-bg-color: #3f2c53;', css)
        self.assertIn('--card-bg-color: #181820;', css)
        self.assertIn('--sidebar-bg-color: #181820;', css)
        self.assertIn('--popover-bg-color: #181820;', css)
        self.assertIn('--headerbar-border-color: #9385a5;', css)
        self.assertIn('--warning-bg-color: #f0a202;', css)
        self.assertIn('--success-bg-color: #77af8a;', css)
        # Selection is the inactive border under bright_foreground.
        self.assertIn('@define-color theme_selected_bg_color #3f2c53;', css)
        self.assertIn('@define-color theme_selected_fg_color #fff3e6;', css)
        self.assertIn('@define-color link_color #d2bced;', css)
        self.assertIn('@define-color borders #9385a5;', css)
        # Rules carry the roles the variables cannot.
        self.assertIn('outline-color: #fff3e6;', css)
        self.assertIn('.navigation-sidebar > row:selected', css)
        self.assertNotIn('#a5ace1', css)
        self.assertIn('@define-color insensitive_fg_color #9385a5;', css)
        # Link buttons stay links on hover; destructive stays red.
        self.assertIn(':not(.destructive-action):not(.link),', css)
        self.assertIn('button.destructive-action:hover:not(:disabled) {\n  background-color: #ffa5ad;', css)
        self.assertIn('button.suggested-action:hover:not(:disabled) {\n  background-color: #9add6d;', css)
        home = self.home
        (home/'.local/state/omarchy/current').mkdir(parents=True, exist_ok=True)
        (home/'.local/state/omarchy/current/theme.name').write_text('dark-r\n')
        theme = home/'.local/state/omarchy/current/theme'
        theme.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT/'colors.toml', theme/'colors.toml')
        self.assertEqual(g.apply(home, restart=False), 0)
        gtk_css = (home/'.config/gtk-4.0/gtk.css').read_text()
        self.assertIn('omarchy-dark-r.css', gtk_css)
        self.assertIn('#f0a202', (home/'.config/gtk-4.0/omarchy-dark-r.css').read_text())
        (home/'.local/state/omarchy/current/theme.name').write_text('nord\n')
        self.assertEqual(g.apply(home, restart=False), 0)
        self.assertFalse((home/'.config/gtk-4.0/omarchy-dark-r.css').exists())
        self.assertFalse((home/'.config/gtk-4.0/gtk.css').exists())
        # Preserve foreign user CSS around the managed block.
        (home/'.local/state/omarchy/current/theme.name').write_text('dark-r\n')
        (home/'.config/gtk-4.0').mkdir(parents=True, exist_ok=True)
        (home/'.config/gtk-4.0/gtk.css').write_text('/* mine */\nwindow { opacity: 1; }\n')
        self.assertEqual(g.apply(home, restart=False), 0)
        text = (home/'.config/gtk-4.0/gtk.css').read_text()
        self.assertIn('/* mine */', text)
        self.assertIn('BEGIN omarchy-dark-r gtk4', text)
        self.assertEqual(g.apply(home, clear=True, restart=False), 0)
        self.assertEqual((home/'.config/gtk-4.0/gtk.css').read_text(), '/* mine */\nwindow { opacity: 1; }\n')
        self.assertFalse((home/'.config/gtk-4.0/omarchy-dark-r.css').exists())
    def test_vscode_surface_ramp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('vscode', ROOT/'scripts'/'vscode_surfaces.py')
        v = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(v)
        colors = common.load_colors(ROOT/'colors.toml')
        workbench = v.chrome(colors)
        # Regions: code well on background, chrome on the card, header strip.
        self.assertEqual(workbench['editor.background'], '#0c040f')
        self.assertEqual(workbench['sideBar.background'], '#181820')
        self.assertEqual(workbench['activityBar.background'], '#181820')
        self.assertEqual(workbench['panel.background'], '#181820')
        self.assertEqual(workbench['titleBar.activeBackground'], '#3f2c53')
        self.assertEqual(workbench['tab.activeBackground'], workbench['editor.background'])
        self.assertNotEqual(workbench['tab.activeBackground'], workbench['tab.inactiveBackground'])
        # Separators are quiet; magenta is not a split line.
        self.assertEqual(workbench['editorGroup.border'], '#3f2c53')
        self.assertEqual(workbench['activityBar.border'], '#3f2c53')
        # Current is sage.
        self.assertEqual(workbench['tab.activeForeground'], '#77af8a')
        self.assertEqual(workbench['tab.activeBorderTop'], '#77af8a')
        self.assertEqual(workbench['activityBar.foreground'], '#77af8a')
        self.assertEqual(workbench['list.activeSelectionForeground'], '#77af8a')
        self.assertEqual(workbench['button.background'], '#77af8a')
        # Hover and keyboard rows are solid amber with dark text.
        for key in ('tab.hoverBackground', 'quickInputList.focusBackground', 'menu.selectionBackground',
                    'menubar.selectionBackground', 'editorSuggestWidget.selectedBackground',
                    'statusBarItem.hoverBackground', 'list.focusOutline'):
            self.assertEqual(workbench[key], '#f0a202', key)
        for key in ('tab.hoverForeground', 'quickInputList.focusForeground', 'menu.selectionForeground',
                    'editorSuggestWidget.selectedForeground', 'list.focusHighlightForeground',
                    'editorSuggestWidget.focusHighlightForeground'):
            self.assertEqual(workbench[key], '#0c040f', key)
        # Lists keep amber matches readable, so their fills stay quiet.
        self.assertEqual(workbench['list.highlightForeground'], '#f0a202')
        self.assertEqual(workbench['list.hoverBackground'], '#3f2c53')
        self.assertGreaterEqual(common.contrast(workbench['list.highlightForeground'], workbench['list.hoverBackground']), 4.5)
        self.assertGreaterEqual(common.contrast(workbench['list.activeSelectionForeground'], workbench['list.activeSelectionBackground']), 4.5)
        # Focus, dim, cards, links, notices.
        self.assertEqual(workbench['focusBorder'], '#fff3e6')
        for key in ('input.border', 'dropdown.border', 'checkbox.border', 'editorWidget.border',
                    'notifications.border', 'widget.border', 'descriptionForeground', 'input.placeholderForeground'):
            self.assertEqual(workbench[key], '#9385a5', key)
        self.assertEqual(workbench['textLink.foreground'], '#d2bced')
        self.assertEqual(workbench['textLink.activeForeground'], '#efe3a6')
        self.assertEqual(workbench['editorWarning.foreground'], '#f0a202')
        self.assertEqual(workbench['editorInfo.foreground'], '#a5ace1')
        self.assertEqual(workbench['editorError.foreground'], '#ec8790')
        # Editor selection is the opaque inactive-border fill.
        self.assertEqual(workbench['editor.selectionBackground'], '#3f2c53')
        self.assertGreaterEqual(common.contrast(workbench['editor.selectionBackground'], workbench['editor.background']), 1.5)
        self.assertGreaterEqual(common.contrast('#e0e6e2', workbench['editor.selectionBackground']), 7)
        # No translucent washes for UI hover or selection.
        for key in ('tab.hoverBackground', 'toolbar.hoverBackground', 'list.hoverBackground',
                    'editor.selectionBackground', 'terminal.selectionBackground',
                    'menubar.selectionBackground', 'activityBar.activeBackground', 'list.focusOutline'):
            self.assertEqual(len(workbench[key]), 7, key)
        generated = {
            'name': 'Omarchy',
            'colors': {
                'editor.background': '#0c040f',
                'sideBar.background': '#0c040f',
                'activityBar.background': '#0c040f',
                'panel.background': '#0c040f',
                'tab.activeBackground': '#0c040f',
                'tab.inactiveBackground': '#0c040f',
            },
            'tokenColors': [{'name': 'Comment'}],
        }
        patched = v.patch_theme(generated, colors)
        self.assertEqual(patched['tokenColors'], [{'name': 'Comment'}])
        self.assertEqual(patched['colors']['editor.background'], '#0c040f')
        self.assertEqual(patched['colors']['sideBar.background'], workbench['sideBar.background'])
        self.assertEqual(patched['colors']['activityBar.background'], workbench['activityBar.background'])
        self.assertEqual(patched['colors']['panel.background'], workbench['panel.background'])
        self.assertEqual(patched['colors']['tab.inactiveBackground'], workbench['tab.inactiveBackground'])
        self.assertEqual(patched['colors']['titleBar.activeBackground'], '#3f2c53')
        self.assertEqual(generated['colors']['sideBar.background'], '#0c040f')
    def test_gtk4_restart_spares_processes_with_windows(self):
        g = load_script('gtk4-libadwaita')
        def run(cmd, **kwargs):
            if cmd[:2] == ['hyprctl', 'clients']:
                return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps([{'pid': 101}, {'pid': 7}]), stderr='')
            if cmd[:2] == ['pgrep', '-x']:
                return subprocess.CompletedProcess(cmd, 0, stdout='101\n202\n' if cmd[2] == 'nautilus' else '', stderr='')
            raise AssertionError(cmd)
        with patch.object(g.subprocess, 'run', side_effect=run), patch.object(g.os, 'kill') as kill:
            g.restart_gtk_services()
        kill.assert_called_once_with(202, g.signal.SIGTERM)
        # Without Hyprland nothing is stopped.
        with patch.object(g.subprocess, 'run', side_effect=OSError), patch.object(g.os, 'kill') as kill:
            g.restart_gtk_services()
        kill.assert_not_called()
    def test_chromium_seed(self):
        import colorsys
        import re
        spec = importlib.util.spec_from_file_location('build', ROOT/'scripts'/'build.py')
        b = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(b)
        text = (ROOT/'chromium.theme').read_text()
        self.assertEqual(text, b.build_chromium(ROOT))
        # The form browser_policy_theme_hex accepts; anything else falls back to #1c2027.
        match = re.fullmatch(r'\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*', text)
        self.assertIsNotNone(match)
        rgb = [int(part) for part in match.groups()]
        self.assertTrue(all(part < 256 for part in rgb))
        self.assertEqual(text, '9,7,12\n')
        # Dark, so Chromium stays in dark mode, with the hue of the Firefox toolbar.
        hue, lightness, _ = colorsys.rgb_to_hls(*(part / 255 for part in rgb))
        bar_hue, _, _ = colorsys.rgb_to_hls(*(int(common.roles(common.load_colors(ROOT/'colors.toml'))['bar'][i:i + 2], 16) / 255 for i in (1, 3, 5)))
        self.assertLess(lightness, 0.06)
        self.assertAlmostEqual(hue, bar_hue, delta=0.02)
    def test_firefox_palette(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('firefox', ROOT/'scripts'/'firefox-chrome.py')
        f = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(f)
        css = f.build_chrome(f.load_colors(ROOT/'colors.toml'))
        self.assertIn('--toolbar-background-color: #3f2c53 !important;', css)
        self.assertIn('--color-accent-primary: #77af8a !important;', css)
        self.assertIn('--link-color: #d2bced !important;', css)
        self.assertIn('--focus-outline-color: #fff3e6 !important;', css)
        self.assertIn('--urlbarview-background-color-selected: #f0a202 !important;', css)
        self.assertIn('--urlbarview-text-color-selected: #0c040f !important;', css)
        # Selected tab is sage; destructive stays red, brighter on hover.
        self.assertIn('--tab-border-color-selected: #77af8a !important;', css)
        self.assertIn('--tab-border-color-selected-leading: #77af8a !important;', css)
        self.assertIn('--tab-border-color-selected-trailing: #77af8a !important;', css)
        self.assertIn('--button-background-color-destructive: #ec8790 !important;', css)
        self.assertIn('--button-background-color-destructive-hover: #ffa5ad !important;', css)
        self.assertIn('--panel-background-color: #181820 !important;', css)
        self.assertNotIn('.tab-background', css)
        home = self.home
        state = home/'.local/state/omarchy/current'
        state.mkdir(parents=True, exist_ok=True)
        (state/'theme.name').write_text('dark-r\n')
        theme = state/'theme'
        theme.mkdir()
        shutil.copy2(ROOT/'colors.toml', theme/'colors.toml')
        profile = home/'.config/mozilla/firefox/abc.default-release'
        profile.mkdir(parents=True)
        webapp = home/'.config/mozilla/firefox/web.WebApps'
        webapp.mkdir()
        (home/'.config/mozilla/firefox/profiles.ini').write_text(
            '[Profile0]\nName=default-release\nIsRelative=1\nPath=abc.default-release\n'
            '\n[Profile1]\nName=WebApps\nIsRelative=1\nPath=web.WebApps\n'
        )
        (profile/'chrome').mkdir()
        (profile/'chrome/userChrome.css').write_text('/* mine */\n#urlbar { opacity: 1; }\n')
        (profile/'user.js').write_text('user_pref("browser.startup.page", 1);\n')
        self.assertEqual(f.apply(home), 0)
        chrome = (profile/'chrome/userChrome.css').read_text()
        self.assertIn('/* mine */', chrome)
        self.assertIn('omarchy-dark-r.css', chrome)
        sheet = (profile/'chrome/omarchy-dark-r.css').read_text()
        self.assertIn('#f0a202', sheet)
        self.assertIn('#3f2c53', sheet)
        self.assertIn('#77af8a', sheet)
        self.assertFalse((webapp/'chrome/omarchy-dark-r.css').exists())
        prefs = (profile/'user.js').read_text()
        self.assertIn('toolkit.legacyUserProfileCustomizations.stylesheets', prefs)
        self.assertIn('browser.startup.page', prefs)
        (state/'theme.name').write_text('nord\n')
        self.assertEqual(f.apply(home), 0)
        self.assertFalse((profile/'chrome/omarchy-dark-r.css').exists())
        self.assertEqual((profile/'chrome/userChrome.css').read_text(), '/* mine */\n#urlbar { opacity: 1; }\n')
        self.assertEqual((profile/'user.js').read_text(), 'user_pref("browser.startup.page", 1);\n')

class ThemeFiles(unittest.TestCase):
    """The files omarchy theme install delivers, with no installer."""
    # shell.toml keys Omarchy 4.5 reads. Checked against the installed Omarchy
    # below, so the list cannot quietly go stale.
    READ = {
        'bar': {'background', 'background-alpha', 'text', 'active', 'scale-with-font',
                'size-horizontal', 'size-vertical'},
        'controls': {'normal-color', 'normal-fill-alpha', 'normal-border-alpha', 'normal-border-width',
                     'hover-cursor-color', 'hover-cursor-fill-alpha', 'hover-cursor-border-alpha',
                     'hover-cursor-border-width', 'focus-color', 'focus-fill-alpha', 'focus-border-alpha',
                     'focus-border-width', 'selected-color', 'selected-fill-alpha', 'selected-border-alpha',
                     'selected-border-width', 'pressed-color', 'pressed-fill-alpha'},
        'popups': {'background', 'background-alpha', 'text', 'border', 'border-alpha', 'border-width'},
        'tooltip': {'background', 'background-alpha', 'text', 'border', 'border-alpha', 'border-width'},
        'notifications': {'background', 'background-alpha', 'text', 'border', 'border-alpha', 'border-width', 'countdown'},
        'menu': {'background', 'background-alpha', 'text', 'border', 'border-alpha', 'border-width', 'scrim',
                 'scrim-alpha', 'selected-background', 'selected-background-alpha', 'selected-text',
                 'selected-border', 'selected-border-alpha'},
        'polkit': {'background', 'background-alpha', 'text', 'text-error', 'border', 'border-error',
                   'border-alpha', 'scrim', 'scrim-alpha', 'accent'},
        'lock': {'background', 'background-alpha', 'text', 'placeholder', 'text-error', 'border',
                 'border-active', 'border-error', 'border-alpha', 'selection', 'selection-alpha'},
    }
    def shell(self):
        import tomllib
        return tomllib.loads((ROOT/'shell.toml').read_text())
    def test_shell_toml_sets_only_keys_omarchy_reads(self):
        for section, values in self.shell().items():
            if section == 'dark-r':
                continue
            self.assertIn(section, self.READ, section)
            self.assertLessEqual(set(values), self.READ[section], section)
    def test_read_list_matches_the_installed_omarchy(self):
        commons = Path(os.environ.get('OMARCHY_PATH', '/usr/share/omarchy'))/'shell/Commons'
        if not (commons/'Color.qml').is_file():
            self.skipTest('Omarchy is not installed')
        color = (commons/'Color.qml').read_text()
        style = (commons/'Style.qml').read_text()
        border = (commons/'Border.qml').read_text()
        for section, keys in self.READ.items():
            for key in keys:
                if section == 'controls' or key in ('scale-with-font', 'size-horizontal', 'size-vertical'):
                    found = f'"{key}"' in style
                elif key == 'border-width':
                    found = '"border-width"' in border
                else:
                    found = f'"{section}.{key}"' in color
                self.assertTrue(found, f'{section}.{key}')
    def test_dark_r_keys_are_the_ones_the_widgets_read(self):
        import re
        used = set()
        for qml in (ROOT/'plugins').rglob('*.qml'):
            text = qml.read_text()
            used |= set(re.findall(r'(?:pick\(|themeShellValues\[)"dark-r\.([a-z-]+)"', text))
            used |= set(re.findall(r'tone\("([a-z-]+)"', text))
        self.assertEqual(set(self.shell()['dark-r']), used)
    def test_resting_control_border_clears_three_to_one(self):
        import tomllib
        colors = tomllib.loads((ROOT/'colors.toml').read_text())
        controls = self.shell()['controls']
        border = common.blend(controls['normal-color'], colors['background'], controls['normal-border-alpha'])
        self.assertGreaterEqual(common.contrast(border, colors['background']), 3)
    def test_built_files_are_up_to_date(self):
        build = load_script('build')
        for name, text in build.outputs(ROOT).items():
            if text is None:
                continue  # Omarchy's renderer is not installed.
            self.assertEqual((ROOT/name).read_text(), text, name + ' is stale: run python3 scripts/build.py')
    def test_preview_compression_keeps_theme_colors_or_stays_lossless(self):
        try:
            import numpy  # noqa: F401
            from PIL import Image
        except ImportError:
            self.skipTest('numpy and Pillow are needed')
        build = load_script('build')
        theme = ['#ec8790', '#77af8a', '#0c040f']
        # A few flat theme swatches and a near-theme shade: 256 colors fit.
        flat = Image.new('RGB', (64, 64), '#0c040f')
        flat.paste(Image.new('RGB', (16, 16), '#ec8790'), (0, 0))
        flat.paste(Image.new('RGB', (16, 16), '#77af8a'), (16, 0))
        flat.paste(Image.new('RGB', (16, 16), '#eb8691'), (32, 0))
        result = build.quantize_keeping_palette(flat, theme)
        self.assertIsNotNone(result)
        self.assertEqual(result.convert('RGB').getpixel((4, 4)), (0xec, 0x87, 0x90))
        self.assertEqual(result.convert('RGB').getpixel((20, 4)), (0x77, 0xaf, 0x8a))
        # A full spectrum does not fit in 256 colors without visible change.
        import colorsys
        rainbow = Image.new('RGB', (256, 256))
        rainbow.putdata([tuple(int(c * 255) for c in colorsys.hsv_to_rgb(x / 256, y / 256, 1))
                         for y in range(256) for x in range(256)])
        self.assertIsNone(build.quantize_keeping_palette(rainbow, theme))
    def test_template_tokens_name_palette_keys(self):
        build = load_script('build')
        with self.assertRaises(ValueError):
            build.render('x = "{{ chartreuse }}"', build.palette(ROOT/'colors.toml'))
    def test_vscode_theme_carries_the_dark_r_chrome(self):
        import json as _json
        theme = _json.loads((ROOT/'vscode-theme.json').read_text())
        v = load_script('vscode_surfaces')
        for key, value in v.chrome(common.load_colors(ROOT/'colors.toml')).items():
            self.assertEqual(theme['colors'][key], value, key)
        self.assertTrue(theme['tokenColors'])

class Widgets(unittest.TestCase):
    """The QML of the Dark-R bar widgets, against the installed Omarchy."""
    def widgets(self):
        return sorted((ROOT/'plugins').rglob('*.qml'))
    def test_qml_parses(self):
        import re
        qmlformat = shutil.which('qmlformat')
        if not qmlformat:
            self.skipTest('qmlformat is not installed')
        with tempfile.TemporaryDirectory() as scratch:
            for qml in self.widgets():
                # qmlformat 1.0 stops at a typed function signature, which
                # Quickshell accepts, so drop the return type first.
                text = re.sub(r'\)\s*:\s*[A-Za-z_]+\s*\{', ') {', qml.read_text())
                check = Path(scratch)/qml.name
                check.write_text(text)
                result = subprocess.run([qmlformat, str(check)], capture_output=True)
                self.assertEqual(result.returncode, 0, str(qml.relative_to(ROOT)))
    def test_omarchy_members_exist(self):
        import re
        commons = Path(os.environ.get('OMARCHY_PATH', '/usr/share/omarchy'))/'shell/Commons'
        if not (commons/'Color.qml').is_file():
            self.skipTest('Omarchy is not installed')
        declared = {}
        for name in ('Color', 'Style', 'Util', 'I18n'):
            source = (commons/f'{name}.qml').read_text()
            declared[name] = set(re.findall(r'(?:property\s+[\w<>.]+\s+|function\s+)(\w+)', source))
        for qml in self.widgets():
            text = qml.read_text()
            for owner, member in re.findall(r'(?:(?<![\w.])|(?<=Commons\.))(Color|Style|Util|I18n)\.(\w+)', text):
                self.assertIn(member, declared[owner], f'{qml.relative_to(ROOT)}: {owner}.{member}')
    def test_color_is_qualified(self):
        # Qt Quick has a Color type of its own, which wins the bare name over
        # qs.Commons' Color: Color.pick is then not a function.
        import re
        for qml in self.widgets():
            self.assertFalse(re.findall(r'(?<![\w.])Color\.', qml.read_text()), str(qml.relative_to(ROOT)))
    def test_skins_hold_against_omarchy(self):
        if not (Path(os.environ.get('OMARCHY_PATH', '/usr/share/omarchy'))/'shell/Ui').is_dir():
            self.skipTest('Omarchy is not installed')
        result = subprocess.run(['bash', str(ROOT/'scripts/skin-check.sh')], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
    def test_no_hard_coded_install_path(self):
        for qml in self.widgets():
            self.assertFalse('/usr/share/omarchy' in qml.read_text(), str(qml.relative_to(ROOT)))
    def test_no_hex_colors_or_palette_sniffing(self):
        import re
        for qml in self.widgets():
            text = qml.read_text()
            self.assertFalse(re.findall(r'"#[0-9a-fA-F]{6,8}"', text), str(qml.relative_to(ROOT)))
    def test_motion_follows_the_animations_toggle(self):
        import re
        for qml in self.widgets():
            for value in re.findall(r'duration:\s*([^;}\n]+)', qml.read_text()):
                self.assertIn('Style.duration(', value, str(qml.relative_to(ROOT)))
    def test_ipc_goes_through_shellipc(self):
        for qml in self.widgets():
            self.assertFalse('IpcHandler' in qml.read_text(), str(qml.relative_to(ROOT)))
    def test_manifests_record_the_widget_they_skin(self):
        for manifest in sorted((ROOT/'plugins').glob('*/manifest.json')):
            data = json.loads(manifest.read_text())
            self.assertEqual(data['id'], manifest.parent.name)
            self.assertNotEqual(data['author'], 'Omarchy', manifest.parent.name)
            # A skin loads Omarchy's widget from the running shell instead of
            # copying it; it records the file and the release it was tried on.
            if manifest.parent.name in ('dark-r.clock', 'dark-r.menu', 'dark-r.workspaces'):
                self.assertNotIn('basedOn', data['omarchy'], manifest.parent.name)
                self.assertTrue(data['omarchy'].get('skins', '').endswith('.qml'), manifest.parent.name)
                self.assertNotIn('clonedFrom', data['omarchy'], manifest.parent.name)
                self.assertRegex(data['omarchy'].get('testedWith', ''), r'^\d+\.\d+\.\d+$', manifest.parent.name)
        # The menu skin is only a bar widget. Claiming omarchy.menu would route
        # the Omarchy menu itself to it.
        menu = json.loads((ROOT/'plugins/dark-r.menu/manifest.json').read_text())
        self.assertNotIn('clonedFrom', menu.get('omarchy', {}))

def load_script(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), ROOT/'scripts'/f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

class PaletteHooks(unittest.TestCase):
    """GTK3, GTK4 and Firefox paint the same Dark-R roles."""
    def setUp(self):
        self.gtk3 = load_script('gtk3')
        self.gtk = load_script('gtk4-libadwaita')
        self.firefox = load_script('firefox-chrome')
        self.colors = self.gtk.load_colors(ROOT/'colors.toml')
    def test_hooks_share_one_role_table(self):
        # Every hook reads its roles from dark_r_common; none keeps a copy.
        import ast
        for name in ('gtk3', 'gtk4-libadwaita', 'firefox-chrome', 'vscode_surfaces', 'wallpapers'):
            tree = ast.parse((ROOT/'scripts'/f'{name}.py').read_text())
            defined = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
            self.assertFalse(defined & {'roles', 'load_colors', 'contrast', 'luminance', 'on_color', 'active_theme_name'}, name)
        self.assertIs(self.gtk.roles, common.roles)
        self.assertIs(self.firefox.roles, common.roles)
    def outputs(self):
        vscode = load_script('vscode_surfaces')
        return {
            'gtk3': self.gtk3.build_css(self.colors),
            'gimp': self.gtk3.build_gimp_css(self.colors),
            'gtk4': self.gtk.build_css(self.colors),
            'firefox chrome': self.firefox.build_chrome(self.colors),
            'firefox content': self.firefox.build_content(self.colors),
            'vscode': json.dumps(vscode.chrome(common.load_colors(ROOT/'colors.toml'))),
        }
    def test_hooks_use_palette_colors_only(self):
        import re, tomllib
        palette = {v.lower() for v in tomllib.loads((ROOT/'colors.toml').read_text()).values()
                   if isinstance(v, str) and v.startswith('#')}
        for name, text in self.outputs().items():
            # A two-digit alpha suffix on a palette color is still the palette.
            for color in re.findall(r'#[0-9a-fA-F]{6}(?![0-9a-fA-F]{1}\b)', text):
                self.assertIn(color.lower(), palette, name)
            self.assertNotRegex(text, r'\b(alpha|rgba?|mix|shade|oklab)\(', name)
    def test_css_hooks_set_colors_not_shapes(self):
        import re
        for name in ('gtk3', 'gimp', 'gtk4', 'firefox chrome', 'firefox content'):
            text = self.outputs()[name]
            self.assertNotRegex(text, r'\b(border-width|border-style|border-radius|padding|margin|min-width|min-height|font|text-shadow|-gtk-icon-shadow)\s*:', name)
            self.assertNotRegex(text, r'\bbackground\s*:', name)
            # Box shadows only where Adwaita draws a line with one.
            for shadow in re.findall(r'box-shadow:\s*([^;]*);', text):
                self.assertRegex(shadow, r'^inset (0 0 0 1px|0 -?4px|-?4px 0) #', name)
    def test_gtk3_keeps_adwaita_shapes(self):
        css = self.gtk3.build_css(self.colors)
        r = self.gtk.roles(self.colors)
        self.assertIn(f'notebook > header.top > tabs > tab:checked {{ box-shadow: inset 0 -4px {r["primary"]}; }}', css)
        self.assertIn(f'infobar.error > revealer > box {{ border-bottom-color: {r["error"]}; }}', css)
        self.assertIn(':not(:link):not(:visited),', css)
        self.assertIn(f'button.destructive-action:hover:not(:disabled) {{\n  background-color: {r["error_hover"]};', css)
        self.assertNotIn('button:active', css)
    def test_header_and_menus_match(self):
        gtk = self.gtk.build_css(self.colors)
        firefox = self.firefox.build_chrome(self.colors)
        r = self.gtk.roles(self.colors)
        self.assertIn(f'--headerbar-bg-color: {r["bar"]};', gtk)
        self.assertIn(f'--toolbar-background-color: {r["bar"]} !important;', firefox)
        self.assertIn(f'--popover-bg-color: {r["card"]};', gtk)
        self.assertIn(f'--panel-background-color: {r["card"]} !important;', firefox)
        self.assertIn(f'--accent-bg-color: {r["primary"]};', gtk)
        self.assertIn(f'--color-accent-primary: {r["primary"]} !important;', firefox)
    def test_roles(self):
        r = self.gtk.roles(self.colors)
        self.assertEqual(r['bar'], '#3f2c53')
        # Cyan is the space in view: active window, focused field.
        self.assertEqual(r['active'], '#96c5cf')
        self.assertEqual(r['hover'], '#f0a202')
        self.assertEqual(r['primary'], '#77af8a')
        self.assertEqual(r['focus'], '#fff3e6')
        self.assertEqual(r['warn'], '#f0a202')
        self.assertEqual(r['link'], '#d2bced')
    def test_active_and_menu_roles(self):
        import tomllib
        shell = tomllib.loads((ROOT/'shell.toml').read_text())
        colors = tomllib.loads((ROOT/'colors.toml').read_text())
        self.assertEqual(colors['hyprland_active_border'], colors['cyan'])
        self.assertEqual(shell['lock']['border-active'], colors['cyan'])
        # The Omarchy menu and launcher highlight is sage.
        self.assertEqual(shell['menu']['selected-background'], colors['green'])
        self.assertNotIn('launcher', shell)
        bar = shell['dark-r']
        # Current crumb is sage, outlined in the active-window cyan. Inactive
        # hover is bright green. Occupied is the dim foreground, empty is the
        # inactive border.
        self.assertEqual(bar['crumb-current'], colors['green'])
        self.assertEqual(bar['crumb-current-border'], colors['hyprland_active_border'])
        self.assertEqual(bar['crumb-hover'], colors['bright_green'])
        self.assertEqual(bar['crumb-occupied'], colors['dark_foreground'])
        self.assertEqual(bar['crumb-empty'], colors['hyprland_inactive_border'])
        self.assertEqual((bar['pill'], bar['pill-hover']), (colors['green'], colors['bright_green']))
        self.assertEqual(shell['notifications']['border'], colors['accent'])
    def test_text_on_fills_reads(self):
        r = self.gtk.roles(self.colors)
        for fill in ('primary', 'hover', 'error', 'warn', 'ok'):
            text = self.gtk.on_color(r[fill], r['bg'], r['fg'])
            self.assertGreaterEqual(common.contrast(r[fill], text), 4.5, fill)
    def test_no_translucent_washes(self):
        # Translucent amber over the dark surfaces reads as brown.
        for css in (self.gtk3.build_css(self.colors), self.gtk.build_css(self.colors), self.firefox.build_chrome(self.colors),
                    self.firefox.build_content(self.colors)):
            self.assertNotIn('color-mix', css)
    def test_firefox_button_text_stays_light(self):
        # --button-text-color is also panel menu text.
        self.assertNotIn('--button-text-color:', self.firefox.build_chrome(self.colors))
    def test_gtk4_window_controls_hover_round(self):
        css = self.gtk.build_css(self.colors)
        button = css.index('windowcontrols > button:hover:not(')
        self.assertGreater(button, css.index('/* Hover: solid amber'))
        self.assertIn('background-color: transparent;', css[button:button + 200])
        image = css.index('windowcontrols > button:hover > image {')
        self.assertIn('#f0a202', css[image:image + 120])
    def test_hover_is_solid_amber_with_dark_text(self):
        gtk = self.gtk.build_css(self.colors)
        chrome = self.firefox.build_chrome(self.colors)
        self.assertIn('--toolbarbutton-background-color-hover: #f0a202 !important;', chrome)
        self.assertIn('--button-text-color-hover: #0c040f !important;', chrome)
        self.assertIn('background-color: #f0a202;\n  color: #0c040f;', gtk)

    def test_gtk3_roles(self):
        css = self.gtk3.build_css(self.colors)
        self.assertIn('headerbar,\n.titlebar:not(headerbar) {\n  background-color: #3f2c53;', css)
        self.assertIn('button:link > label {\n  color: #d2bced;', css)
        self.assertIn('background-color: #f0a202;\n  background-image: none;\n  color: #0c040f;', css)
        self.assertIn('@define-color theme_selected_bg_color #77af8a;', css)
    def test_gtk3_apply_and_clear_keep_user_css(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(self.gtk3, 'restart_portal') as portal:
            home = Path(tmp)
            state = home/'.local/state/omarchy/current'
            (state/'theme').mkdir(parents=True)
            shutil.copy2(ROOT/'colors.toml', state/'theme/colors.toml')
            (state/'theme.name').write_text('dark-r\n')
            user = home/'.config/gtk-3.0/gtk.css'
            user.parent.mkdir(parents=True)
            user.write_text('/* mine */\n')
            self.assertEqual(self.gtk3.apply(home), 0)
            self.assertIn('omarchy-dark-r.css', user.read_text())
            self.assertIn('/* mine */', user.read_text())
            self.assertTrue((home/'.config/gtk-3.0/omarchy-dark-r.css').is_file())
            (state/'theme.name').write_text('nord\n')
            self.assertEqual(self.gtk3.apply(home), 0)
            self.assertEqual(user.read_text(), '/* mine */\n')
            self.assertFalse((home/'.config/gtk-3.0/omarchy-dark-r.css').exists())
            self.assertEqual(portal.call_count, 2)
    def test_gtk3_fill_text_stays_out_of_popups(self):
        # A GTK3 menu or popover is a CSS child of the item that opened it, and
        # that item stays hovered or checked: "menuitem:hover *" made every
        # label in an open menubar menu dark on dark.
        import re
        css = self.gtk3.build_css(self.colors)
        rules = re.sub(r'/\*.*?\*/|@define-color[^;]*;', '', re.sub(r'\s+', ' ', css))
        selectors = [sel.strip() for block in re.findall(r'([^{}]+)\{', rules) for sel in block.split(',')]
        reaching = [sel for sel in selectors if re.search(r'(\s|>\s*)\*$', sel) and not sel.startswith('tooltip')]
        self.assertTrue(reaching)
        for sel in reaching:
            self.assertIn('> :not(window):not(popover) *', sel)
        self.assertIn('menuitem:hover > :not(window):not(popover),', css)
    def test_gimp_colors_cover_the_default_theme(self):
        # Every color GIMP's Default theme defines, so no gray is left over.
        css = self.gtk3.build_gimp_css(self.colors)
        names = ('fg-color', 'bg-color', 'border-color', 'dimmed-fg-color', 'disabled-fg-color',
                 'disabled-button-color', 'hover-color', 'widget-bg-color', 'selected-color',
                 'extreme-bg-color', 'extreme-selected-color', 'strong-border-color',
                 'stronger-border-color', 'edge-border-color', 'scrollbar-slider-color',
                 'scrollbar-trough-color', 'ruler-color')
        for name in names:
            self.assertRegex(css, rf'@define-color {name} +#[0-9a-f]{{6}};')
        r = self.gtk3.roles(self.colors)
        self.assertRegex(css, rf'@define-color fg-color +{r["fg"]};')
        self.assertRegex(css, rf'@define-color bg-color +{r["card"]};')
    def test_gimp_apply_and_clear_keep_user_css(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(self.gtk3, 'restart_portal'):
            home = Path(tmp)
            state = home/'.local/state/omarchy/current'
            (state/'theme').mkdir(parents=True)
            shutil.copy2(ROOT/'colors.toml', state/'theme/colors.toml')
            (state/'theme.name').write_text('dark-r\n')
            mine = home/'.config/GIMP/3.0/gimp.css'
            mine.parent.mkdir(parents=True)
            mine.write_text('/* mine */\n')
            fresh = home/'.config/GIMP/3.2/gimp.css'
            fresh.parent.mkdir(parents=True)
            (home/'.config/GIMP/2.10').mkdir()
            self.assertEqual(self.gtk3.apply(home), 0)
            self.assertEqual(self.gtk3.apply(home), 0)
            self.assertTrue(mine.read_text().startswith('/* mine */\n'))
            for path in (mine, fresh):
                self.assertEqual(path.read_text().count('BEGIN omarchy-dark-r gimp'), 1)
                self.assertIn('@define-color bg-color', path.read_text())
            self.assertFalse((home/'.config/GIMP/2.10/gimp.css').exists())
            (state/'theme.name').write_text('nord\n')
            self.assertEqual(self.gtk3.apply(home), 0)
            self.assertEqual(mine.read_text(), '/* mine */\n')
            self.assertFalse(fresh.exists())

class Wallpapers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)/'user'
        self.script = load_script('wallpapers')
        (self.home/'.local/state/omarchy/current').mkdir(parents=True)
        (self.home/'.local/state/omarchy/current/theme.name').write_text('dark-r\n')
        theme = self.home/'.config/omarchy/themes/dark-r/backgrounds'
        theme.mkdir(parents=True)
        (theme/'warp-cruise.png').write_bytes(b'bundled')
    def pictures(self, relative, contents, mtime):
        path = self.home/'Pictures/Wallpapers'/relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)
        os.utime(path, (mtime, mtime))
        return path
    def test_top_level_pictures_are_linked_and_newest_is_chosen(self):
        self.pictures('2tier/older.jpg', b'older', 30)
        newer = self.pictures('newer.png', b'newer', 20)
        (self.home/'Pictures/Wallpapers/notes.txt').write_text('skip')
        self.pictures('black-1px.jpg', b'tiny', 5)
        kept = self.home/'.config/omarchy/backgrounds/dark-r/mine.png'
        kept.parent.mkdir(parents=True)
        kept.write_bytes(b'mine')
        stale = kept.parent/'2tier__older.jpg'
        stale.write_bytes(b'stale')
        record = self.home/'.local/state/omarchy-dark-r/wallpapers.json'
        record.parent.mkdir(parents=True)
        record.write_text(json.dumps({'files': {'2tier__older.jpg': str(self.home/'Pictures/Wallpapers/2tier/older.jpg')}}))
        chosen = self.script.sync(self.home)
        directory = self.home/'.config/omarchy/backgrounds/dark-r'
        self.assertFalse(stale.exists())
        self.assertFalse((directory/'older.jpg').exists())
        self.assertEqual((directory/'newer.png').stat().st_ino, newer.stat().st_ino)
        self.assertEqual(chosen, directory/'newer.png')
        self.assertEqual(kept.read_bytes(), b'mine')
        self.assertFalse((directory/'notes.txt').exists())
        self.assertTrue((directory/'black-1px.jpg').exists())
        link = self.home/'.local/state/omarchy/current/background'
        link.symlink_to(chosen)
        self.assertIsNone(self.script.sync(self.home))
    def test_other_theme_links_without_choosing(self):
        self.pictures('one.jpg', b'one', 10)
        (self.home/'.local/state/omarchy/current/theme.name').write_text('nord\n')
        self.assertIsNone(self.script.sync(self.home))
        self.assertTrue((self.home/'.config/omarchy/backgrounds/dark-r/one.jpg').is_file())
    def test_empty_folder_uses_nothing_and_clear_removes_links(self):
        self.pictures('one.jpg', b'one', 10)
        chosen = self.script.sync(self.home)
        link = self.home/'.local/state/omarchy/current/background'
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(chosen)
        folder = self.home/'Pictures/Wallpapers'
        for path in folder.rglob('*'):
            if path.is_file():
                path.unlink()
        self.assertEqual(self.script.sync(self.home), self.home/'.config/omarchy/themes/dark-r/backgrounds/warp-cruise.png')
        self.assertFalse((self.home/'.config/omarchy/backgrounds/dark-r/one.jpg').exists())
        self.pictures('back.jpg', b'back', 30)
        shown = self.script.sync(self.home)
        link.unlink()
        link.symlink_to(shown)
        self.assertEqual(self.script.clear(self.home), self.home/'.config/omarchy/themes/dark-r/backgrounds/warp-cruise.png')
        self.assertFalse(shown.exists())
        self.assertFalse((self.home/'.local/state/omarchy-dark-r/wallpapers.json').exists())
    def test_missing_folder_leaves_the_bundled_wallpaper(self):
        self.assertIsNone(self.script.sync(self.home))
        self.assertFalse((self.home/'.config/omarchy/backgrounds/dark-r').exists())
    def test_extra_bundled_wallpapers_leave_warp_cruise_as_the_fallback(self):
        theme = self.home/'.config/omarchy/themes/dark-r/backgrounds'
        (theme/'3sync-4k.png').write_bytes(b'fluid')
        (theme/'omarchy.webp').write_bytes(b'wordmark')
        self.pictures('one.jpg', b'one', 10)
        chosen = self.script.sync(self.home)
        link = self.home/'.local/state/omarchy/current/background'
        link.symlink_to(chosen)
        for path in (self.home/'Pictures/Wallpapers').iterdir():
            if path.is_file():
                path.unlink()
        self.assertEqual(self.script.sync(self.home), theme/'warp-cruise.png')

if __name__ == '__main__': unittest.main()
