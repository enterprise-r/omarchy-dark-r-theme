import QtQuick
import Quickshell

// Hosts one of Omarchy's own bar widgets, loaded from the shell that is
// running, and lets a skin restyle its elements from the outside.
//
// The widget's behavior stays Omarchy's: an Omarchy update reaches it with no
// copy to bring up to date. The skin touches only what its contract lists
// name. When the running Omarchy no longer has those names, the skin stays off
// and the stock widget draws as it is, so an update can cost the Dark-R look
// but never the widget. scripts/fork-drift.sh checks the lists against the
// installed Omarchy.
//
//   stock       path under the shell directory, e.g.
//               "plugins/bar/widgets/Workspaces.qml"
//   contract    property and function names the skin reads on the widget
//   elementContract
//               names an element must have to be skinned. Elements are found
//               anywhere under the widget, also ones a Repeater or Loader
//               adds later.
//   decoration  a Component made once per element, as its child, with
//               `element` and `widget` set. Use Binding in it, which hands
//               the stock value back when the skin turns off.
//   enabled     the skin is on (the stock widget is always shown)
//
// The bar finds widgets by the plugin's name, so the plugin passes calls the
// bar or broadcast() makes on it to the stock widget with forward().
Item {
  id: host

  property string stock: ""
  property var contract: []
  property var elementContract: []
  property Component decoration: null
  property bool enabled: true

  // Passed to the stock widget as the bar passes them to the plugin.
  property QtObject bar: null
  property var settings: ({})
  property string moduleName: ""
  property string fixedEdge: "center"
  property bool inTraySection: false
  property bool underFullscreen: false

  readonly property Item widget: loader.status === Loader.Ready ? loader.item : null
  readonly property var missing: widget ? host.absent(widget, contract) : []
  readonly property bool skinned: enabled && widget !== null && missing.length === 0

  implicitWidth: widget ? widget.implicitWidth : 0
  implicitHeight: widget ? widget.implicitHeight : 0

  property var decorated: []
  property var watched: []

  function absent(item, names) {
    var out = []
    for (var i = 0; i < names.length; i++)
      if (!(names[i] in item)) out.push(names[i])
    return out
  }

  function isElement(item) {
    return !!item && elementContract.length > 0 && absent(item, elementContract).length === 0
  }

  function watch(item) {
    if (watched.indexOf(item) >= 0) return
    watched.push(item)
    item.childrenChanged.connect(host.scheduleScan)
  }

  function scheduleScan() { scanTimer.restart() }

  function scan() {
    decorated = decorated.filter(function(entry) { return entry.element && entry.decoration })
    watched = watched.filter(function(item) { return !!item })
    if (!skinned || !decoration) return
    visit(widget, 0)
  }

  function visit(item, depth) {
    if (!item || depth > 24) return
    if (item !== widget && isElement(item)) {
      for (var i = 0; i < decorated.length; i++)
        if (decorated[i].element === item) return
      var made = decoration.createObject(item, { element: item, widget: widget })
      if (made) decorated.push({ element: item, decoration: made })
      else console.warn("Dark-R: skin decoration failed for", stock)
      return
    }
    watch(item)
    var kids = item.children || []
    for (var k = 0; k < kids.length; k++) visit(kids[k], depth + 1)
  }

  function unskin() {
    for (var i = 0; i < decorated.length; i++)
      if (decorated[i].decoration) decorated[i].decoration.destroy()
    decorated = []
  }

  onSkinnedChanged: skinned ? scheduleScan() : unskin()
  onMissingChanged: if (missing.length > 0)
    console.warn("Dark-R: " + stock + " has no " + missing.join(", ") + "; showing it unskinned")

  Timer { id: scanTimer; interval: 0; onTriggered: host.scan() }

  Loader {
    id: loader
    anchors.fill: parent
    source: host.stock ? "file://" + Quickshell.shellDir + "/" + host.stock : ""
    onStatusChanged: if (status === Loader.Error) console.warn("Dark-R: cannot load Omarchy's", host.stock)
  }

  Binding { target: host.widget; property: "bar"; value: host.bar; when: host.widget !== null }
  Binding { target: host.widget; property: "settings"; value: host.settings; when: host.widget !== null }
  Binding { target: host.widget; property: "moduleName"; value: host.moduleName; when: host.widget !== null && host.moduleName !== "" }
  Binding { target: host.widget; property: "fixedEdge"; value: host.fixedEdge; when: host.widget !== null }
  Binding { target: host.widget; property: "inTraySection"; value: host.inTraySection; when: host.widget !== null }
  Binding { target: host.widget; property: "underFullscreen"; value: host.underFullscreen; when: host.widget !== null }

  function forward(method) {
    if (!widget || typeof widget[method] !== "function") return undefined
    return widget[method].apply(widget, Array.prototype.slice.call(arguments, 1))
  }
}
