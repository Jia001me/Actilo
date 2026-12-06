import pytest
import requests

from scripts import smoke_legacy_installer as legacy


@pytest.mark.parametrize("status", (404, 410))
def test_missing_release_is_reported_as_unavailable(status):
    response = requests.Response()
    response.status_code = status
    with pytest.raises(legacy.HistoricalReleaseUnavailable, match=f"v1.5.0 setup download returned HTTP {status}"):
        legacy.require_historical_file(response, "1.5.0", "setup download")


@pytest.mark.parametrize("status", (403, 429, 503))
def test_other_download_failures_are_not_reported_as_unavailable(status):
    response = requests.Response()
    response.status_code = status
    with pytest.raises(requests.HTTPError):
        legacy.require_historical_file(response, "1.5.0", "release metadata")


def test_available_releases_are_verified_when_another_is_unavailable(monkeypatch, tmp_path):
    def check(_installer, _payload, _root, version, *, in_place):
        if version == "1.5.0":
            raise legacy.HistoricalReleaseUnavailable("archive missing")
        return {"from_version": version, "in_place": in_place}

    monkeypatch.setattr(legacy, "check", check)
    with pytest.raises(legacy.HistoricalReleaseUnavailable):
        legacy.check_matrix(None, None, tmp_path)
    verified, unavailable = legacy.check_matrix(None, None, tmp_path, allow_unavailable=True)
    assert [row["from_version"] for row in verified] == ["1.6.0", "1.7.0", "1.9.13"]
    assert verified[-1]["in_place"]
    assert unavailable == [{"version": "1.5.0", "reason": "archive missing"}]


def test_migration_failures_still_fail_even_when_downloads_may_be_unavailable(monkeypatch, tmp_path):
    def check(*_args, **_kwargs):
        raise AssertionError("installed files did not match")

    monkeypatch.setattr(legacy, "check", check)
    with pytest.raises(AssertionError, match="installed files did not match"):
        legacy.check_matrix(None, None, tmp_path, allow_unavailable=True)
