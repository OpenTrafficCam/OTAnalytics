"""Scripts of the canvas that run in the browser."""

from nicegui.elements.interactive_image import InteractiveImage, InteractiveImageLayer

from OTAnalytics.plugin_ui.nicegui_gui.pages.canvas_and_files_form.editor_svg import (
    EDITOR_ELEMENT_PREFIXES,
)

SCALE_EVENT = "scalechange"
RELEASE_ELSEWHERE_EVENT = "editorrelease"
# Items sized in screen pixels are scaled by --ota-s, the image pixels per
# screen pixel of the overlay.
# Recomputed when the overlay is resized or the image size changes. Installed
# once per svg, as it runs again on every reconnect.
SCALE_OBSERVER_JS = """{{
const svg = getHtmlElement({id})?.querySelector('svg');
if (svg && !svg.otaScale) {{
  svg.otaScale = () => {{
    if (svg.clientWidth > 0) {{
      const scale = svg.viewBox.baseVal.width / svg.clientWidth;
      svg.style.setProperty('--ota-s', scale);
      getHtmlElement({id}).dispatchEvent(
        new CustomEvent("scalechange", {{ detail: scale }})
      );
    }}
  }};
  new ResizeObserver(svg.otaScale).observe(svg);
  new MutationObserver(svg.otaScale).observe(svg, {{ attributeFilter: ['viewBox'] }});
  svg.otaScale();
}}
}}"""
# Guards the pointer input of the editor. Installed once per svg, like the scale
# observer.
# - Only the primary button presses the editor's elements. A press with another
#   button is stopped before it reaches the svg's listeners, so that e.g. a right
#   click on the pill's cancel button reaches the context menu, which finishes.
# - A release that neither the image nor an editor element of the svg reports,
#   e.g. outside of the canvas, and every cancelled pointer are reported as
#   "editorrelease", so that a dragged knob does not keep following the mouse.
POINTER_GUARD_JS = """{{
const svg = getHtmlElement({id})?.querySelector('svg');
if (svg && !svg.otaPointerGuard) {{
  svg.otaPointerGuard = true;
  const prefixes = {prefixes};
  const isEditorElement = (target) => svg.contains(target)
    && prefixes.some((prefix) => target.id?.startsWith(prefix));
  svg.addEventListener('pointerdown', (e) => {{
    if (e.button !== 0) e.stopImmediatePropagation();
  }}, true);
  const release = (e) => {{
    if (!svg.isConnected) {{
      window.removeEventListener('pointerup', release, true);
      window.removeEventListener('pointercancel', release, true);
      return;
    }}
    const cancelled = e.type === 'pointercancel';
    const image = getHtmlElement({canvas_id})?.querySelector(':scope > img');
    if (!cancelled && (e.target === image || isEditorElement(e.target))) return;
    getHtmlElement({id})?.dispatchEvent(
      new CustomEvent("editorrelease", {{ detail: cancelled }})
    );
  }};
  window.addEventListener('pointerup', release, true);
  window.addEventListener('pointercancel', release, true);
}}
}}"""
# Only the elements of the editor need the svg pointer events. Dropping all others
# in the browser avoids sending every mouse movement over a section to the server.
EDITOR_EVENTS_ONLY_JS = (
    "(e) => { "
    f"if ({list(EDITOR_ELEMENT_PREFIXES)}.some("
    "(prefix) => e.element_id?.startsWith(prefix))) emit(e); }"
)


def install_browser_scripts(
    overlay: InteractiveImageLayer, canvas: InteractiveImage
) -> None:
    """Install the scale observer and the pointer guard of the overlay."""
    client = overlay.client
    script = SCALE_OBSERVER_JS.format(id=overlay.id) + POINTER_GUARD_JS.format(
        id=overlay.id,
        canvas_id=canvas.id,
        prefixes=list(EDITOR_ELEMENT_PREFIXES),
    )
    # A reconnect may mount a new svg, which needs its own observer. The
    # script skips an svg that already has one.
    client.on_connect(lambda: client.run_javascript(script))
    if client.has_socket_connection:
        client.run_javascript(script)
