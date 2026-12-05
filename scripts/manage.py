#!/usr/bin/env python3
"""Install or uninstall the Dark-R extras.

The theme works without this. omarchy theme install gives the palette, shell
colors, VS Code colors and wallpapers. This adds what a theme cannot ship:

  bar          the Dark-R bar widgets, linked from this checkout, and their
               place in ~/.config/omarchy/shell.json
  hooks        one theme-set hook that runs the checkout's scripts: GTK 3,
               GTK 4/libadwaita, GIMP and Firefox colors, and wallpapers
               from ~/Pictures/Wallpapers

Everything points into the checkout at ~/.config/omarchy/themes/dark-r, so
omarchy theme update updates it all; there is nothing to reinstall. Running
./install.sh again repairs an install. --uninstall takes it all back out and
leaves Dark-R selected.
"""
import argparse
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dark_r_common as common  # noqa: E402

THEME = common.THEME_NAME
# Stock widgets the bar swaps for a Dark-R skin of the same name.
SOURCES = ['menu', 'clock', 'workspaces']
# Skins Dark-R dropped. Omarchy's widget takes their place again.
RETIRED = {'dark-r.indicators': 'omarchy.indicators'}
# Dark-R widgets that only decorate, and have no stock widget behind them.
DECORATIONS = ['dark-r.stars', 'dark-r.band', 'dark-r.plate']
# Scripts the theme-set hook runs from the checkout, in this order.
HOOK_SCRIPTS = ('gtk3', 'gtk4-libadwaita', 'firefox-chrome', 'wallpapers')
HOOK_NAME = 'dark-r.sh'
CLUSTER = ('centerBegin', 'center', 'centerEnd')
# Window geometry that Dark-R once kept in looknfeel.lua. Window borders now
# come from the theme alone; install and uninstall take an old block out.
OLD_GEOMETRY_BLOCKS = (('-- BEGIN Dark-R geometry\n', '-- END Dark-R geometry\n'),
                       ('-- BEGIN Dark-R corners\n', '-- END Dark-R corners\n'))


STATE_RELATIVE = '.local/state/omarchy-dark-r'


def paths(home):
    return home / '.config/omarchy', home / STATE_RELATIVE


def write_json(path, data):
    # A symlink to a regular file is a versioned dotfile. Write that file so
    # the link stays.
    dest = path
    if path.is_symlink():
        dest = Path(os.path.realpath(path))
        if not dest.is_file():
            raise RuntimeError('Refusing to write through symlink: ' + str(path))
    dest.parent.mkdir(parents=True, exist_ok=True)
    temp = dest.with_name(dest.name + '.dark-r-tmp')
    temp.write_text(json.dumps(data, indent=2) + '\n')
    temp.replace(dest)


def remove(path):
    # is_dir() follows links. Unlink a symlink itself and leave its target.
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


# ---- The checkout ---------------------------------------------------------

def require_checkout(home, source):
    """This repository is the theme. The extras link into it, so it must be
    the checkout Omarchy cloned, and stay there."""
    checkout = paths(home)[0] / 'themes' / THEME
    if not (checkout.is_dir() and not checkout.is_symlink() and (checkout / '.git').exists()):
        raise RuntimeError(
            'Dark-R installs from the git checkout at ' + str(checkout) + '. '
            'Install the theme with omarchy theme install, then run ./install.sh from that directory.')
    if checkout.resolve() != Path(source).resolve():
        raise RuntimeError('Run ./install.sh from the theme checkout at ' + str(checkout) + '.')
    return checkout


# ---- Bar layout -----------------------------------------------------------

def find_entry(layout, widget_id):
    for section, entries in layout.items():
        if not isinstance(entries, list):
            continue
        for index, entry in enumerate(entries):
            if isinstance(entry, dict) and entry.get('id') == widget_id:
                return section, index
    return None, None


def retire_widgets(shell):
    """The bar with Omarchy's widget back where a dropped skin stands.
    Returns None when there is none."""
    d = copy.deepcopy(shell)
    changed = False
    for entries in (d.get('bar', {}).get('layout') or {}).values():
        for entry in entries if isinstance(entries, list) else []:
            if isinstance(entry, dict) and entry.get('id') in RETIRED:
                entry['id'] = RETIRED[entry['id']]
                changed = True
    return d if changed else None


def has_dark_r_widgets(shell):
    layout = (shell or {}).get('bar', {}).get('layout', {})
    return any(isinstance(entry, dict) and str(entry.get('id', '')).startswith('dark-r.')
               for entries in layout.values() if isinstance(entries, list) for entry in entries)


def exchange(layout, left_id, right_id):
    left = find_entry(layout, left_id)
    right = find_entry(layout, right_id)
    if left[0] is None or right[0] is None or left == right:
        return False
    layout[left[0]][left[1]], layout[right[0]][right[1]] = layout[right[0]][right[1]], layout[left[0]][left[1]]
    return True


def cluster_ids(layout):
    return {name: [entry.get('id') for entry in (layout.get(name) or []) if isinstance(entry, dict)]
            for name in CLUSTER}


def pin_workspaces(layout):
    """Keep the workspaces as the only widget in the center box.

    Buttons that share that box slide it when they grow. Neighbors hang off
    the side they were already on, which is where the bar lets them grow.
    """
    section, index = find_entry(layout, 'dark-r.workspaces')
    if section not in CLUSTER:
        return False
    entries = list(layout.get(section) or [])
    if section == 'center' and len(entries) == 1:
        return False
    before, widget, after = entries[:index], entries[index], entries[index + 1:]
    begin = list(layout.get('centerBegin') or [])
    center = list(layout.get('center') or [])
    end = list(layout.get('centerEnd') or [])
    if section == 'center':
        begin, end = begin + before, after + end
    elif section == 'centerBegin':
        begin, end = before, after + center + end
    else:
        begin, end = begin + center + before, after
    layout['centerBegin'], layout['center'], layout['centerEnd'] = begin, [widget], end
    return True


def restore_cluster(layout, before_ids):
    wanted_ids = {widget_id for name in CLUSTER for widget_id in before_ids.get(name, [])}
    found = {}
    leftover = {name: [] for name in CLUSTER}
    for name in CLUSTER:
        for entry in list(layout.get(name) or []):
            widget_id = entry.get('id') if isinstance(entry, dict) else None
            if widget_id in wanted_ids and widget_id not in found:
                found[widget_id] = entry
            else:
                leftover[name].append(entry)
    for name in CLUSTER:
        layout[name] = [found[i] for i in before_ids.get(name, []) if i in found] + leftover[name]


def place_calendar_and_workspaces(bar):
    """Trade the calendar with the workspaces, then center the workspaces.

    The returned record is what uninstall reverses.
    """
    placement = {'swapped': False, 'pinned': False, 'cluster': None, 'cleared_center_anchor': False}
    layout = bar['layout']
    if not exchange(layout, 'dark-r.clock', 'dark-r.workspaces'):
        return placement
    placement['swapped'] = True
    placement['cluster'] = cluster_ids(layout)
    placement['pinned'] = pin_workspaces(layout)
    if bar.get('centerAnchor') in ('dark-r.clock', 'omarchy.clock'):
        # The center section is the pin. A leftover clock anchor would follow
        # the calendar after it leaves the middle.
        bar.pop('centerAnchor', None)
        placement['cleared_center_anchor'] = True
    return placement


def patch_shell(original):
    d = copy.deepcopy(original)
    if d.get('version') != 1 or not isinstance(d.get('bar', {}).get('layout'), dict):
        raise RuntimeError('Unsupported shell.json format; nothing was changed.')
    if d['bar'].get('position', 'top') not in ('top', 'bottom'):
        raise RuntimeError('The Dark-R bar is horizontal. Move the bar first: omarchy bar position top')
    replaced = {}
    for entries in d['bar']['layout'].values():
        for entry in entries:
            source = entry.get('id', '')
            if source in ['omarchy.' + name for name in SOURCES]:
                target = source.replace('omarchy.', 'dark-r.', 1)
                replaced[target] = copy.deepcopy(entry)
                entry['id'] = target
    if d['bar'].get('centerAnchor') == 'omarchy.clock' and 'dark-r.clock' in replaced:
        d['bar']['centerAnchor'] = 'dark-r.clock'
    placement = place_calendar_and_workspaces(d['bar'])
    # Stars start hidden. A right-click on an empty part of the bar shows them.
    d['bar']['layout'].setdefault('left', []).append({'id': 'dark-r.stars', 'shown': False})
    d['bar']['layout'].setdefault('right', []).append({'id': 'dark-r.plate'})
    return d, replaced, placement


def unpatch_shell(current, record):
    """The bar with the stock widgets back. Edits made since install stay.

    Without a record (an install that lost it) each skin turns back into the
    stock widget of the same name where it stands.
    """
    d = retire_widgets(current) or copy.deepcopy(current)
    layout = d.get('bar', {}).get('layout', {})
    placement = record.get('bar_place') or {}
    replaced = record.get('replaced') or {}
    # Reverse the pin before the swap, so each entry keeps edits made after install.
    if find_entry(layout, 'dark-r.workspaces')[0] is not None:
        if placement.get('pinned') and placement.get('cluster'):
            restore_cluster(layout, placement['cluster'])
        if placement.get('swapped'):
            exchange(layout, 'dark-r.clock', 'dark-r.workspaces')
    for section, entries in layout.items():
        if not isinstance(entries, list):
            continue
        result = []
        for entry in entries:
            widget_id = entry.get('id') if isinstance(entry, dict) else None
            if widget_id in DECORATIONS:
                continue
            if widget_id in ['dark-r.' + name for name in SOURCES]:
                entry = copy.deepcopy(entry)
                entry['id'] = replaced.get(widget_id, {}).get('id', widget_id.replace('dark-r.', 'omarchy.', 1))
            result.append(entry)
        layout[section] = result
    before_bar = (record.get('before_shell') or {}).get('bar', {})
    if placement.get('cleared_center_anchor') and before_bar.get('centerAnchor'):
        d['bar']['centerAnchor'] = before_bar['centerAnchor']
    elif d.get('bar', {}).get('centerAnchor') == 'dark-r.clock':
        d['bar']['centerAnchor'] = 'omarchy.clock'
    before_layout = before_bar.get('layout', {})
    for name in CLUSTER:
        if name in layout and name not in before_layout and not layout[name]:
            layout.pop(name)
    return d


# ---- Links and hooks ------------------------------------------------------

def plugin_links(config, checkout):
    return [(config / 'plugins' / plugin.name, plugin)
            for plugin in sorted((checkout / 'plugins').iterdir()) if plugin.is_dir()]


def owned_plugins(config, checkout):
    """Dark-R plugins in the user's plugin folder: the checkout's, and links
    into the checkout left by a plugin it no longer has."""
    found = []
    folder = config / 'plugins'
    names = {plugin.name for plugin in (checkout / 'plugins').iterdir() if plugin.is_dir()}
    for path in sorted(folder.glob('dark-r.*')) if folder.is_dir() else []:
        into_checkout = path.is_symlink() and os.readlink(path).startswith(str(checkout) + os.sep)
        if path.name in names or into_checkout:
            found.append(path)
    return found


def hook_text(checkout):
    lines = ['#!/bin/bash',
             '# Written by the Dark-R ./install.sh. Runs the theme\'s hooks from its checkout;',
             '# ./install.sh --uninstall removes it.',
             f'scripts="{checkout}/scripts"',
             '[[ -d $scripts ]] || exit 0',
             'for hook in ' + ' '.join(HOOK_SCRIPTS) + '; do',
             '  python3 "$scripts/$hook.py" || echo "Dark-R: the $hook hook failed" >&2',
             'done',
             '# The shell watches its plugin folder without following links, so it misses',
             '# an omarchy theme update. Reload the plugins once the checkout has moved.',
             f'seen="{STATE_RELATIVE}/plugins-commit"',
             'commit=$(git -C "$scripts/.." rev-parse HEAD 2>/dev/null) || exit 0',
             'if [[ $commit != "$(cat "$HOME/$seen" 2>/dev/null)" ]]; then',
             '  mkdir -p "$(dirname "$HOME/$seen")" && omarchy-shell -q shell reloadPlugins >/dev/null 2>&1 && printf \'%s\\n\' "$commit" >"$HOME/$seen"',
             'fi', '']
    return '\n'.join(lines)


def old_hook_files(config):
    """Hook files a copying Dark-R installer left behind."""
    hooks = config / 'hooks'
    return sorted(set(hooks.glob('dark-r-*.py')) | set(hooks.glob('dark_r_common.py'))
                  | set((hooks / 'theme-set.d').glob('dark-r-*.sh')))


def link_extras(config, checkout):
    for target, plugin in plugin_links(config, checkout):
        if target.is_symlink() and Path(os.readlink(target)) == plugin:
            continue
        remove(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(plugin)
    wanted = {target for target, _ in plugin_links(config, checkout)}
    for path in owned_plugins(config, checkout):
        if path not in wanted:
            remove(path)
    for path in old_hook_files(config):
        remove(path)
    hook = config / 'hooks/theme-set.d' / HOOK_NAME
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(hook_text(checkout))
    hook.chmod(0o755)


def unlink_extras(config, checkout):
    for path in owned_plugins(config, checkout) + old_hook_files(config):
        remove(path)
    remove(config / 'hooks/theme-set.d' / HOOK_NAME)


def remove_old_geometry(home):
    """Take out a window geometry block an earlier Dark-R wrote. The rest of
    the file stays."""
    path = home / '.config/hypr/looknfeel.lua'
    if path.is_symlink():
        path = path.resolve()
        if not path.is_relative_to(home):
            return
    if not path.is_file():
        return
    original = text = path.read_text()
    for begin, end in OLD_GEOMETRY_BLOCKS:
        start = text.find(begin)
        stop = text.find(end, start) if start >= 0 else -1
        if stop < 0:
            continue
        if start >= 1 and text[start - 1] == '\n':
            start -= 1
        text = text[:start] + text[stop + len(end):]
    if text != original:
        path.write_text(text)


def check_hyprland():
    result = subprocess.run(['hyprctl', 'configerrors'], check=True, capture_output=True, text=True)
    if result.stdout.strip() not in ('', 'ok'):
        raise RuntimeError('Hyprland rejected the configuration: ' + result.stdout.strip())


# ---- Install and uninstall ------------------------------------------------

def load_record(state):
    try:
        record = json.loads((state / 'install.json').read_text())
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def install(home, source=ROOT, apply=True, omarchy_path=None):
    """Link the extras and put the Dark-R widgets on the bar. Safe to run again."""
    config, state = paths(home)
    checkout = require_checkout(home, source)
    omarchy_path = Path(omarchy_path or os.environ.get('OMARCHY_PATH', '/usr/share/omarchy'))
    if not (omarchy_path / 'shell/Ui/PluginBarApi.qml').exists():
        raise RuntimeError('The Dark-R bar needs the Omarchy 4 shell.')
    shell_file = config / 'shell.json'
    if not shell_file.exists():
        raise RuntimeError('No ' + str(shell_file) + '. Start Omarchy once first.')
    shell = json.loads(shell_file.read_text())
    retired = retire_widgets(shell)
    if retired is not None:
        shell = retired
    record = load_record(state)
    # The bar is patched once. Later runs leave it as the user arranged it,
    # unless the Dark-R widgets are gone from it (omarchy bar reset).
    patched = None
    if not has_dark_r_widgets(shell):
        patched, replaced, placement = patch_shell(shell)
        record.update({'before_shell': shell, 'replaced': replaced, 'bar_place': placement})

    link_extras(config, checkout)
    if patched is not None or retired is not None:
        write_json(shell_file, patched if patched is not None else shell)
    remove_old_geometry(home)
    record['version'] = 3
    write_json(state / 'install.json', record)
    if apply:
        try:
            subprocess.run(['omarchy', 'theme', 'set', THEME], check=True)
            subprocess.run(['omarchy', 'restart', 'shell'], check=True)
            subprocess.run(['hyprctl', 'reload'], check=True)
            check_hyprland()
        except (subprocess.CalledProcessError, RuntimeError) as exc:
            raise RuntimeError(f'{exc}. The extras are in place; ./install.sh --uninstall takes them out.') from exc
    return record


def uninstall(home, source=ROOT, apply=True):
    """Take the extras out. Dark-R stays the selected theme."""
    config, state = paths(home)
    checkout = require_checkout(home, source)
    record = load_record(state)
    shell_file = config / 'shell.json'
    if shell_file.exists():
        shell = json.loads(shell_file.read_text())
        if has_dark_r_widgets(shell):
            write_json(shell_file, unpatch_shell(shell, record))
    unlink_extras(config, checkout)
    remove_old_geometry(home)
    # What the hooks wrote: GTK, Firefox and wallpaper files.
    for name in ('gtk3', 'gtk4-libadwaita', 'firefox-chrome', 'wallpapers'):
        script = checkout / 'scripts' / f'{name}.py'
        extra = [] if apply or not name.startswith('gtk') else ['--no-restart']
        subprocess.run([sys.executable, str(script), '--clear', '--home', str(home), *extra], check=False)
    remove(state)
    if apply:
        subprocess.run(['omarchy', 'restart', 'shell'], check=True)
        subprocess.run(['hyprctl', 'reload'], check=True)
        check_hyprland()
    return record


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--uninstall', action='store_true', help='take the extras out again')
    args = p.parse_args(argv)
    if os.geteuid() == 0:
        p.error('Run as your desktop user, without sudo.')
    try:
        if args.uninstall:
            uninstall(Path.home())
            print('Dark-R extras removed. Dark-R stays the theme.')
        else:
            install(Path.home())
            print('Dark-R extras installed. Restart applications that do not follow the theme live.')
    except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        print('Dark-R:', exc, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
