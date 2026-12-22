"""Always run tests on isolated in-memory devices and offline AI."""
import pytest

from backend import main


@pytest.fixture(autouse=True)
def offline_backend(monkeypatch):
    for prefix in ("BARYTWIN_", "TWINFORGE_"):
        for suffix in ("HARDWARE_MODE", "SERIAL_PORT", "LOAD_CELL_Z_OFFSET_M",
                       "Z_HOME_OFFSET_MM", "MAG_SENSOR_AZIMUTH_DEG"):
            monkeypatch.delenv(prefix + suffix, raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(main, "hardware_manager", main.HardwareModeManager())
    monkeypatch.setattr(main, "_latest_twin", None)
    monkeypatch.setattr(main, "list_serial_ports", lambda: [])
