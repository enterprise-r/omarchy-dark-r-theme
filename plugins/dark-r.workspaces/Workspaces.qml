import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Omarchy's workspace indicator, drawn as Dark-R crumbs while Dark-R is the
// active theme on a horizontal bar. The widget is Omarchy's own, loaded from
// the running shell: each monitor's block of ten, scrolling, the layout of the
// shown workspace, and whatever a later Omarchy adds. This file only restyles
// its buttons. If an Omarchy update renames what the skin reads (the contract
// lists below), the stock widget shows unskinned and the shell log says what
// is missing.
BarWidget {
  id: root

  // The look follows the active theme's shell.toml, not the palette. Color is
  // qualified: Qt Quick has a Color type of its own that wins the bare name.
  readonly property bool darkR: Commons.Color.themeShellValues["dark-r.theme"] === "dark-r"

  function tone(key, fallback) {
    return Commons.Color.flatColor(Commons.Color.pick("dark-r." + key, ""), fallback)
  }

  Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  implicitWidth: stock.implicitWidth
  implicitHeight: stock.implicitHeight

  // broadcast() from the stock widget lands here; pass it on.
  function refresh() { stock.forward("refresh") }

  StockWidget {
    id: stock
    anchors.fill: parent
    stock: "plugins/bar/widgets/Workspaces.qml"
    contract: ["block", "blockOf", "workspaceIds"]
    elementContract: ["modelData", "index", "slot", "shown", "occupied", "workspace", "firstGuest",
                      "text", "foreground", "opacity", "fixedWidth", "tooltipText", "tooltipHovered"]
    enabled: root.darkR && !root.vertical

    bar: root.bar
    settings: root.settings
    moduleName: root.moduleName
    fixedEdge: root.fixedEdge
    inTraySection: root.inTraySection
    underFullscreen: root.underFullscreen

    decoration: Component {
      Item {
        id: crumb
        property Item element
        property Item widget
        anchors.fill: parent
        z: -1

        // A crumb starts or ends a run where the row starts or ends, and on
        // either side of the gap before visiting workspaces.
        readonly property var rowIds: widget.workspaceIds()
        readonly property bool own: widget.blockOf(element.modelData) === widget.block
        readonly property bool runStart: element.index === 0 || element.firstGuest
        readonly property bool runEnd: element.index === rowIds.length - 1
            || (own && element.index + 1 < rowIds.length && widget.blockOf(rowIds[element.index + 1]) !== widget.block)
        readonly property bool filled: element.shown || element.occupied || element.tooltipHovered
        readonly property int windows: element.workspace ? element.workspace.toplevels.values.length : 0

        // Numbers read 01-10. The shown crumb keeps Omarchy's layout glyph.
        Binding { target: crumb.element; property: "text"; when: !crumb.element.shown; value: String(crumb.element.slot).padStart(2, "0") }
        // Filled crumbs take the ink color. An empty crumb is the dark inactive
        // border, so its number is light.
        Binding { target: crumb.element; property: "foreground"; value: crumb.filled ? root.tone("ink", Commons.Color.background) : root.tone("crumb-empty-text", Commons.Color.foreground) }
        Binding { target: crumb.element; property: "opacity"; value: 1 }
        Binding { target: crumb.element; property: "fixedWidth"; value: Style.space(32) }
        Binding {
          target: crumb.element
          property: "tooltipText"
          value: crumb.element.occupied
              ? strings.tn("workspace.windows", crumb.windows).arg(crumb.element.slot).arg(I18n.formatNumber(crumb.windows))
              : strings.t("workspace.empty").arg(crumb.element.slot)
        }

        // The shown workspace is sage, outlined in the active-window cyan.
        // Occupied uses the dim foreground, empty the inactive border. Hover on
        // any other crumb is bright green.
        Rectangle {
          anchors.horizontalCenter: parent.horizontalCenter
          anchors.top: parent.top
          width: parent.width
          height: parent.height - 2
          topLeftRadius: crumb.runStart ? Style.cornerRadius : Math.min(2, Style.cornerRadius)
          bottomLeftRadius: topLeftRadius
          topRightRadius: crumb.runEnd ? Style.cornerRadius : Math.min(2, Style.cornerRadius)
          bottomRightRadius: topRightRadius
          color: crumb.element.shown ? root.tone("crumb-current", Commons.Color.accent)
              : crumb.element.tooltipHovered ? root.tone("crumb-hover", Commons.Color.accent)
              : crumb.element.occupied ? root.tone("crumb-occupied", Commons.Color.muted)
              : root.tone("crumb-empty", Commons.Color.background)
          border.width: crumb.element.shown ? 1 : 0
          border.color: root.tone("crumb-current-border", Commons.Color.foreground)
          Behavior on color { ColorAnimation { duration: Style.duration(120) } }
        }
      }
    }
  }
}
