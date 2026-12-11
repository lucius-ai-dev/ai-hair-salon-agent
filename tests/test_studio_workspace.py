from fastapi.testclient import TestClient

from app import create_app
from services.service_catalog import all_services


def test_workspace_uses_current_catalog_and_hours(monkeypatch):
    monkeypatch.setattr("config.time_config.time_config.get_business_hours", lambda: (9, 19))
    with TestClient(create_app()) as client:
        home = client.get("/")
        schedule = client.get("/stylist-schedule")
        assert home.status_code == schedule.status_code == 200
        assert "9:00–19:00" in home.text
        assert "9:00 - 19:00" in schedule.text
        for service in all_services():
            assert f'data-prompt="我想预约{service.name}"' in home.text
            assert f"{service.standard_duration} 分钟" in home.text
            assert f"¥{service.standard_price}" in home.text


def test_schedule_failure_shows_retry_instead_of_empty_day(monkeypatch):
    def unavailable(_date):
        raise RuntimeError("private database detail")

    monkeypatch.setattr("api.stylist.build_stylist_schedules", unavailable)
    with TestClient(create_app()) as client:
        page = client.get("/stylist-schedule?date=2040-11-02")
    assert page.context["selected_date"] == "2040-11-02"
    assert "排班暂时无法读取" in page.text
    assert "暂无排班信息" not in page.text
    assert "private database detail" not in page.text


def test_management_bookmarks_resolve_to_status():
    with TestClient(create_app()) as client:
        for path, location in [("/admin", "/status"), ("/admin/database", "/status#database")]:
            response = client.get(path, follow_redirects=False)
            assert response.status_code == 307
            assert response.headers["location"] == location
        assert 'id="database"' in client.get("/status").text
