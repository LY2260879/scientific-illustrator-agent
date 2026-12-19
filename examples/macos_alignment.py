"""Match the active Illustrator view to an accessibility element on the primary display."""
from __future__ import annotations

import time

import AppKit as ak
import ApplicationServices as ax
import objc

from swarm_alignment import map_artboard, view_geometry


def check_access():
    # Query only. Never request or change the user's Accessibility permission.
    if not ax.AXIsProcessTrusted():
        raise PermissionError('Accessibility is unavailable for this process')


def _attribute(item, name):
    err, value = ax.AXUIElementCopyAttributeValue(item, name, None)
    return None if err else value


def _frame(item):
    if item is None:
        return None
    values = []
    for name in ('AXPosition', 'AXSize'):
        value = _attribute(item, name)
        if value is None:
            return None
        ok, pair = ax.AXValueGetValue(value, ax.AXValueGetType(value), None)
        if not ok:
            return None
        values.extend(pair)
    return values


def _viewport(app, width, height):
    # Illustrator can expose the canvas as AXUnknown, without a named child.
    # Hit-test only this app and accept a frame matching both JSX dimensions.
    window = _frame(_attribute(app, 'AXMainWindow'))
    if window is None:
        return None
    x, y, w, h = window
    for u, v in ((.5, .5), (.3, .35), (.3, .65), (.7, .5), (.5, .75)):
        err, item = ax.AXUIElementCopyElementAtPosition(app, x+w*u, y+h*v, None)
        bounds = None if err else _frame(item)
        if bounds:
            left, top, cw, ch = bounds
            if max(abs(cw-width), abs(ch-height)) <= 2:
                return left, top, left+cw, top+ch
    return None


class _UnstableView(RuntimeError):
    """The artboard is between views or temporarily outside the display."""


class MacCanvas:
    """Read geometry through the worker that owns the drawing client."""

    def __init__(self, client):
        self.client = client
        with objc.autorelease_pool():
            for attempt in range(3):
                if attempt:
                    time.sleep(.15)
                instances = [ax.AXUIElementCreateApplication(app.processIdentifier())
                             for app in ak.NSWorkspace.sharedWorkspace().runningApplications()
                             if (app.bundleIdentifier() or '').lower() == 'com.adobe.illustrator']
                windows = [app for app in instances if _attribute(app, 'AXMainWindow') is not None]
                if len(windows) == 1:
                    self.app = windows[0]
                    break
            else:
                raise RuntimeError(f'Found {len(windows)} Illustrator main windows. Use --manual-align.')
            self.primary = tuple(ak.NSScreen.screens()[0].frame().size)

    def locate(self):
        # During a resize, AppKit and Illustrator may publish new bounds at
        # different times. Refresh only the read-only measurements.
        fitted = False
        for attempt in range(4):
            if attempt:
                time.sleep(.12)
            artboard, view, width, height = view_geometry(self.client)
            with objc.autorelease_pool():
                viewport = _viewport(self.app, width, height)
            if viewport is None:
                continue
            left, top, right, bottom = viewport
            x, y, w, h = map_artboard(artboard, view, viewport)
            if (w <= 0 or h <= 0 or x < max(0, left-1) or y < max(0, top-1)
                    or x+w > min(self.primary[0], right+1) or y+h > min(self.primary[1], bottom+1)):
                # Shrinking a window may crop the presentation. Only fit our own
                # drawing, once, and only if the artboard no longer fits its view.
                if not fitted and (x < left-1 or y < top-1 or x+w > right+1 or y+h > bottom+1):
                    self.client.execute_jsx("app.executeMenuCommand('fitin'); app.redraw(); 'fit';")
                    fitted = True
                continue
            return [x, y, w, h]
        raise _UnstableView('Cannot match a fully visible artboard on the primary display. '
                           'Fit the artboard or use --manual-align.')

    def refresh(self, events, history):
        with objc.autorelease_pool():
            window = _attribute(self.app, 'AXMainWindow')
            if window is None or _attribute(window, 'AXMinimized'):
                self._measured = 0
                return
            # Follow moves immediately at a wave boundary, poll view-only
            # changes (zoom, panels) without an Apple event for every short wave.
            frame = _frame(window)
            if (frame and frame == getattr(self, '_last_frame', None)
                    and time.monotonic() - self._measured < .4):
                return
        try:
            rectangle = self.locate()
            # A drag can happen during the Apple event. Do not bind a new
            # artboard to the old window origin. The overlay can translate
            # the last confirmed pair until the next stable measurement.
            with objc.autorelease_pool():
                if frame and _frame(window) != frame:
                    self._measured = 0
                    return
            self._measured = time.monotonic()
        except _UnstableView:
            # Do not show stale cursors or cancel a valid drawing during a
            # transition. Apple event and document ownership errors still stop it.
            rectangle = None
            self._measured = 0
        changed = rectangle != history[-1]
        if changed:
            history.append(rectangle)
        if changed or frame != getattr(self, '_last_frame', None):
            self._last_frame = frame
            events.put({'type': 'alignment', 'rectangle': rectangle, 'frame': frame})
