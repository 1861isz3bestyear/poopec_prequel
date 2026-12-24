from unittest.mock import Mock

import install_service


def test_install_user_unit_without_start(tmp_path, monkeypatch):
    (tmp_path / "bybitdemoapi.env").write_text(
        "BYBIT_API_KEY=test\nBYBIT_API_SECRET=test\n"
    )
    monkeypatch.setattr(install_service, "ROOT", tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    commands = Mock()
    monkeypatch.setattr(install_service.subprocess, "run", commands)
    install_service.install(tmp_path / "uv", start=False)
    path = tmp_path / "systemd/user/poopec_prequel.service"
    assert "poopec_prequel.cli run --resume" in path.read_text()
    assert [call.args[0][2] for call in commands.call_args_list] == [
        "verify",
        "daemon-reload",
        "enable",
    ]
