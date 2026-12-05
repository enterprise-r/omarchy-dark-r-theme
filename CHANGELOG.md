# Changelog

## 2.0.0 — 2026-12-05

Works with Omarchy 4.6.

- **A sturdier bar.** The Omarchy button, workspaces, and clock now use
  Omarchy's own widgets and only change how they look, so they keep up with
  Omarchy updates. If an update changes one too much, it shows Omarchy's
  normal look instead of breaking. This also fixes the workspaces on
  Omarchy 4.6.
- **Night light, Do not disturb, and Stay awake work from the bar.** The status
  icons are Omarchy's own once more. Active icons are no longer green.
- **The starfield and the plate behind the bar** are updated for Omarchy 4.6.
- **Simpler install.** `./install.sh` installs everything, and running it again
  repairs an install. `./install.sh --uninstall` takes it all out. The options
  to pick parts, preview, or reinstall are gone.
- **Updates need no reinstall.** `omarchy theme update` updates the bar and the
  app colors too. Run `omarchy theme set "Dark R"` afterwards.
- **Sage app icons.** Omarchy 4.6 draws its app icons in the theme's colors.
  They were amber; they are sage now, like the bar's Omarchy button.
- **Window gaps, borders, and corners are yours.** Dark-R no longer changes
  them; it only colors the window borders. Running `./install.sh` or
  `--uninstall` removes the settings an earlier version added to
  `~/.config/hypr/looknfeel.lua`.

Upgrading from 1.0.0: run `omarchy theme update`, then `./install.sh` from
`~/.config/omarchy/themes/dark-r`.

## 1.0.0 — 2026-11-21

Initial release of Dark R, originally based on
[yzingher/omarchy-lcars-theme](https://github.com/yzingher/omarchy-lcars-theme).

