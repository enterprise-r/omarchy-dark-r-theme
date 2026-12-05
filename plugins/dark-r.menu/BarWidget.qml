import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// The Omarchy button. With Dark-R it is a sage pill that meets the screen
// edge. The button is Omarchy's own, loaded from the running shell, so its
// clicks are Omarchy's; this file only restyles it (see StockWidget.qml).
// With any other theme, or if an Omarchy update renames what the skin reads,
// it is Omarchy's button unchanged.
BarWidget {
  id: root

  // The look follows the active theme's shell.toml, not the palette, so a
  // colors.toml overlay keeps it. Color is qualified: Qt Quick has a Color
  // type of its own that wins the bare name.
  readonly property bool darkR: Commons.Color.themeShellValues["dark-r.theme"] === "dark-r"
  // The bar insets the left section by space(8). Cancel that so the pill
  // meets the screen edge. sideGap stays between this pill and the next control.
  readonly property int sideGap: Style.space(3)
  readonly property int edgeInset: Style.space(8)

  function tone(key, fallback) {
    return Commons.Color.flatColor(Commons.Color.pick("dark-r." + key, ""), fallback)
  }

  implicitWidth: stock.implicitWidth
  implicitHeight: stock.implicitHeight

  StockWidget {
    id: stock
    anchors.fill: parent
    stock: "plugins/menu/BarWidget.qml"
    // The button: a BarIconButton, told apart by its glyph measurements.
    elementContract: ["text", "fixedWidth", "foreground", "tooltipHovered", "fontFamily", "glyphPaintedWidth"]
    enabled: root.darkR && !root.vertical

    bar: root.bar
    settings: root.settings
    moduleName: root.moduleName
    fixedEdge: root.fixedEdge
    inTraySection: root.inTraySection
    underFullscreen: root.underFullscreen

    decoration: Component {
      Item {
        id: pill
        property Item element
        property Item widget
        anchors.fill: parent
        z: -1

        // The pill reaches the screen edge and stops sideGap short of the next
        // control; the button's click area goes with it.
        Binding { target: pill.element; property: "anchors.leftMargin"; value: -root.edgeInset }
        Binding { target: pill.element; property: "anchors.rightMargin"; value: root.sideGap }
        Binding { target: pill.element; property: "fixedWidth"; value: Style.space(32) - root.edgeInset + root.sideGap * 2 }
        // Omarchy's glyph sizes itself to the bar's icons and centers on the
        // full slot. The pill's mark is larger and centers on the pill, so it
        // is drawn here and Omarchy's is cleared.
        Binding { target: pill.element; property: "foreground"; value: "transparent" }

        Rectangle {
          id: shape
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.top: parent.top
          height: parent.height - 2
          // Same curve as the window corners. Style.cornerRadius tracks
          // Hyprland's decoration:rounding.
          radius: Style.cornerRadius
          // Resting sage. Hover matches an inactive workspace crumb.
          color: pill.element.tooltipHovered ? root.tone("pill-hover", Commons.Color.accent) : root.tone("pill", Commons.Color.accent)
          Behavior on color { ColorAnimation { duration: Style.duration(120) } }
        }

        Text {
          anchors.centerIn: shape
          anchors.horizontalCenterOffset: -0.5
          textFormat: Text.PlainText
          text: pill.element.text
          color: root.tone("ink", Commons.Color.background)
          font.family: pill.element.fontFamily
          font.pixelSize: 18
          renderType: Text.NativeRendering
        }
      }
    }
  }
}
