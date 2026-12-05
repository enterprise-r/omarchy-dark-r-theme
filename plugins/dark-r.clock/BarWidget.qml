import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// The clock and calendar. On a horizontal bar with Dark-R the label is a
// fixed stardate chip, in capitals. The clock, its calendar, and their clicks
// are Omarchy's own, loaded from the running shell; this file only restyles
// the label (see StockWidget.qml). With any other theme, or if an Omarchy
// update renames what the skin reads, it is Omarchy's clock unchanged.
BarWidget {
  id: root

  // The look follows the active theme's shell.toml, not the palette. Color
  // is qualified: Qt Quick has a Color type of its own that wins the bare name.
  readonly property bool darkR: Commons.Color.themeShellValues["dark-r.theme"] === "dark-r"
  readonly property bool chip: root.darkR && !root.vertical
  readonly property string chipFormat: "yyyyMM.dd ddd HH:mm"

  function tone(key, fallback) {
    return Commons.Color.flatColor(Commons.Color.pick("dark-r." + key, ""), fallback)
  }

  // The chip shows its own format. Omarchy's clock reads the format from its
  // settings, so the chip's goes in there; shell.json keeps the one chosen
  // for other themes.
  readonly property var stockSettings: {
    if (!root.chip || !stock.skinned) return root.settings
    var entry = {}
    for (var key in root.settings) entry[key] = root.settings[key]
    entry.format = root.chipFormat
    return entry
  }

  implicitWidth: stock.implicitWidth
  implicitHeight: stock.implicitHeight

  // The bar opens and closes the calendar through these, and IPC reaches
  // them through broadcast(). They are the stock widget's.
  readonly property bool opened: stock.widget ? stock.widget.opened === true : false
  readonly property bool popoutSwitchClosing: stock.widget ? stock.widget.popoutSwitchClosing === true : false
  readonly property real openPanelIndicatorWidth: stock.widget ? stock.widget.openPanelIndicatorWidth : 0
  readonly property real openPanelIndicatorHeight: stock.widget ? stock.widget.openPanelIndicatorHeight : 0
  function open() { stock.forward("open") }
  function close() { stock.forward("close") }
  function togglePanel() { stock.forward("togglePanel") }
  function closeForPopoutSwitch() { stock.forward("closeForPopoutSwitch") }
  function refresh() { stock.forward("refresh") }
  function resync() { stock.forward("resync") }

  StockWidget {
    id: stock
    anchors.fill: parent
    stock: "plugins/panels/clock/BarWidget.qml"
    contract: ["displayText", "configuredFormat"]
    // The label: the one WidgetButton that is a press target with a label.
    elementContract: ["text", "foreground", "horizontalMargin", "tooltipText", "labelWidth", "pressFeedbackButtons"]
    enabled: root.chip

    bar: root.bar
    settings: root.stockSettings
    moduleName: root.moduleName
    fixedEdge: root.fixedEdge
    inTraySection: root.inTraySection
    underFullscreen: root.underFullscreen

    decoration: Component {
      Item {
        id: chip
        property Item element
        property Item widget
        anchors.fill: parent
        z: -1

        Binding { target: chip.element; property: "text"; value: chip.widget.displayText.toUpperCase() }
        Binding { target: chip.element; property: "foreground"; value: root.tone("ink", Commons.Color.background) }
        // Clears the chip's rounded ends.
        Binding { target: chip.element; property: "horizontalMargin"; value: 16 }
        // The chip keeps its format, so the right click that cycles formats
        // and its tooltip are off.
        Binding { target: chip.element; property: "tooltipText"; value: "" }

        MouseArea {
          parent: chip.element
          anchors.fill: parent
          z: 1
          acceptedButtons: Qt.RightButton
        }

        // Its height and radius match the Omarchy button pill.
        Rectangle {
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.top: parent.top
          height: parent.height - 2
          radius: Style.cornerRadius
          color: root.tone("clock", Commons.Color.muted)
        }
      }
    }
  }
}
