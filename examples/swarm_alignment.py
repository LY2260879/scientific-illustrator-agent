"""Map Illustrator document coordinates to its native canvas without screenshots."""
import math
import time


def map_artboard(artboard, view, viewport):
    left, top, right, bottom = viewport
    scale_x = (right - left) / (view[2] - view[0])
    scale_y = (bottom - top) / (view[1] - view[3])
    return [round(left + (artboard[0] - view[0]) * scale_x),
            round(top + (view[1] - artboard[1]) * scale_y),
            round((artboard[2] - artboard[0]) * scale_x),
            round((artboard[1] - artboard[3]) * scale_y)]


def view_geometry(client):
    raw = client.execute_jsx('''(function(){
        var d=app.activeDocument,v=d.views[0];
        return d.artboards[0].artboardRect.join(',')+'|'+v.bounds.join(',')+'|'+v.zoom;
    })();''')
    artboard_raw, view_raw, zoom_raw = raw.split('|')
    artboard = list(map(float, artboard_raw.split(',')))
    view = list(map(float, view_raw.split(',')))
    zoom = float(zoom_raw)
    if not all(math.isfinite(value) for value in artboard + view + [zoom]):
        raise ValueError('Illustrator returned non-finite view coordinates')
    expected_width = (view[2] - view[0]) * zoom
    expected_height = (view[1] - view[3]) * zoom
    if min(expected_width, expected_height) <= 0:
        raise ValueError('Illustrator view has no visible area')
    return artboard, view, expected_width, expected_height


def align_artboard(client, hwnd):
    import win32gui
    import win32api
    # IsWindowVisible alone accepts minimized windows at the Win32 parking
    # coordinates. Restore before sampling the COM view or its child viewport.
    if win32gui.IsIconic(hwnd):
        import win32con
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        for _ in range(20):
            time.sleep(.05)
            if not win32gui.IsIconic(hwnd):
                break
        if win32gui.IsIconic(hwnd):
            raise RuntimeError('Restore Illustrator before calibrating the swarm')
        client.execute_jsx('app.redraw(); "ready";')
    artboard, view, expected_width, expected_height = view_geometry(client)
    candidates = []

    def visit(child, unused):
        # Illustrator can mark the canvas hidden while its window is in the
        # background. Its geometry still matches the current document view.
        if win32gui.GetWindowText(child) == 'OS_ViewContainer':
            bounds = win32gui.GetWindowRect(child)
            width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
            if min(width, height) > 200:
                error = abs(width / expected_width - 1) + abs(height / expected_height - 1)
                candidates.append((error, bounds))
        return True

    win32gui.EnumChildWindows(hwnd, visit, None)
    if not candidates:
        raise RuntimeError('Illustrator canvas could not be located. Use --manual-align.')
    error, viewport = min(candidates)
    if error > .08:
        raise RuntimeError('Illustrator canvas geometry differs from its view. Use --manual-align.')
    rectangle = map_artboard(artboard, view, viewport)
    x, y, w, h = rectangle
    monitors = win32api.EnumDisplayMonitors()
    if win32gui.IsIconic(hwnd) or not any(
        max(x, left) < min(x+w, right) and max(y, top) < min(y+h, bottom)
        for _, _, (left, top, right, bottom) in monitors
    ):
        raise RuntimeError('Illustrator artboard is off screen. Restore the view before drawing.')
    return rectangle
