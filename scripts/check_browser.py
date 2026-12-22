"""Exercise the local mock UI with Playwright and installed Chrome, with hardware control disabled."""
import json
import os
import re
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright


def main():
    port = int(os.getenv("BARYTWIN_FRONTEND_PORT", "5173"))
    errors = []
    results = []

    def observe_frame(payload):
        message = json.loads(payload)
        if message.get("type") == "scan_complete":
            results.append(message["result"])
        elif message.get("type") == "error":
            errors.append(message["message"])

    def observe_socket(socket):
        if urlsplit(socket.url).path == "/ws/telemetry":
            socket.on("framereceived", observe_frame)

    def prevent_controls(route):
        if route.request.method == "POST":
            errors.append(f"Unexpected control or REST fallback: {route.request.url}")
            route.abort()
        else:
            route.continue_()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True, args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 920}, accept_downloads=True)
        page.set_default_timeout(20000)
        page.route("**/api/**", prevent_controls)
        page.on("websocket", observe_socket)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("response", lambda r: errors.append(f"HTTP {r.status} {r.url}") if r.status >= 400 else None)
        try:
            page.goto(f"http://127.0.0.1:{port}/")
            status = page.locator('div[role="status"]').filter(has_text="All inputs are synthetic")
            expect(status).to_be_visible()
            expect(page.locator("canvas").first).to_be_visible()
            for key in ["mesh", "com", "magnetic", "grasp", "coacd"]:
                button = page.locator(f"[data-layer={key}]")
                button.click()
                button.click()

            selector = page.locator("#profile-select")
            profile = "l_bracket" if selector.input_value() != "l_bracket" else "trick_cube"
            selector.select_option(profile)
            expect(status).to_contain_text(profile)
            surface = "Acrylic" if "fabric" in status.inner_text().lower() else "Fabric"
            page.locator('[aria-label="Friction Surface"]').get_by_text(surface).click()
            expect(status).to_contain_text("Selection changed")
            page.get_by_role("button", name=re.compile("Run Scan", re.I)).first.click()
            expect(status).to_contain_text(f"{profile} · {surface.lower()}")
            if len(results) != 2 or any(result["source"] != "mock" for result in results):
                raise AssertionError("Expected two mock WebSocket completions")
            scan_id = results[-1]["scan_id"]
            if not scan_id or scan_id == results[0]["scan_id"]:
                raise AssertionError("Expected a fresh scan ID")

            for fmt in ["urdf", "glb", "mjcf", "stl"]:
                # The UI downloads a local blob. Its source URL belongs to the fetch response.
                path = "hull/0.stl" if fmt == "stl" else fmt
                endpoint = f"/api/twin/export/{path}"
                with page.expect_response(lambda r: urlsplit(r.url).path == endpoint) as fetched, \
                        page.expect_download() as downloaded:
                    if fmt == "stl":
                        page.get_by_text("Hull 0 STL").first.click()
                    else:
                        page.locator(f"[data-export={fmt}]").click()
                file = downloaded.value
                response = fetched.value
                query = parse_qs(urlsplit(response.url).query)
                if (response.status != 200 or response.headers.get("x-scan-id") != scan_id
                        or response.headers.get("x-twin-source") != "mock"
                        or query.get("scan_id") != [scan_id] or scan_id.encode() not in file.path().read_bytes()
                        or not file.suggested_filename.endswith("." + fmt)):
                    raise AssertionError(f"Incorrect or stale {fmt} download")
                print(file.suggested_filename, file.path().stat().st_size)

            def stale_export(route):
                response = route.fetch()
                route.fulfill(response=response, headers={**response.headers, "x-scan-id": results[0]["scan_id"]})

            page.on("download", lambda file: errors.append(f"Unexpected download: {file.suggested_filename}"))
            page.route("**/api/twin/export/urdf?*", stale_export, times=1)
            page.locator("[data-export=urdf]").click()
            expect(page.get_by_role("alert").filter(has_text="Export blocked")).to_be_visible()

            page.locator("[data-view-tab=friction]").click()
            expect(page.get_by_text("RAPIER WASM READY")).to_be_visible()
            slider = page.locator("input[type=range]").first
            slider.press("End")
            expect(slider).to_have_value("40")
            page.locator("[data-view-tab=diagnostics]").click()
            page.locator("[data-view-tab=inspector]").click()
            page.locator("[data-hw-mode=serial]").click()
            expect(page.locator("select").nth(1)).to_be_visible()
            if errors:
                raise AssertionError(errors)
            print("PASS 3 tabs, 5 layer controls, 2 WS scans, 4 exports, stale rejection, Rapier and serial selector")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
