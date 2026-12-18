import start


def test_default_per_user_active_job_limit_is_twenty():
    import main

    assert main.MAX_ACTIVE_JOBS_PER_USER == 20


def test_start_defaults_to_lan_host(monkeypatch):
    monkeypatch.delenv("QC_HOST", raising=False)

    assert start.get_host() == "0.0.0.0"
