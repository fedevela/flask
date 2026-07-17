import errno
import json
import os
import textwrap

import pytest

import flask


# config keys used for the TestConfig
TEST_KEY = "foo"
SECRET_KEY = "config"


def common_object_test(app):
    assert app.secret_key == "config"
    assert app.config["TEST_KEY"] == "foo"
    assert "TestConfig" not in app.config


def test_config_from_pyfile():
    app = flask.Flask(__name__)
    app.config.from_pyfile(f"{__file__.rsplit('.', 1)[0]}.py")
    common_object_test(app)


def test_config_from_object():
    app = flask.Flask(__name__)
    app.config.from_object(__name__)
    common_object_test(app)


def test_config_from_file():
    app = flask.Flask(__name__)
    current_dir = os.path.dirname(os.path.abspath(__file__))
    app.config.from_file(os.path.join(current_dir, "static", "config.json"), json.load)
    common_object_test(app)


def test_CFM_001_from_file_without_mode_opens_text_readable_stream(tmp_path):
    """GUID: CFM-001; omitted mode preserves text-readable file behavior."""
    config_file = tmp_path / "config.json"
    config_file.write_text('{"VALUE": "text"}')
    config = flask.Config(str(tmp_path))

    def load(file):
        assert file.readable()
        assert isinstance(file.read(0), str)
        file.seek(0)
        return json.load(file)

    assert config.from_file("config.json", load)
    assert config["VALUE"] == "text"


def test_CFM_002_from_file_with_binary_mode_opens_binary_readable_stream(tmp_path):
    """GUID: CFM-002; mode='b' provides a binary-readable file stream."""
    config_file = tmp_path / "config.json"
    config_file.write_bytes(b'{"VALUE": "binary"}')
    config = flask.Config(str(tmp_path))

    def load(file):
        assert file.readable()
        assert isinstance(file.read(0), bytes)
        file.seek(0)
        return json.load(file)

    assert config.from_file("config.json", load, mode="b")
    assert config["VALUE"] == "binary"


def test_CFM_003_from_file_passes_opened_file_object_directly_to_loader(
    tmp_path, monkeypatch
):
    """GUID: CFM-003; the loader receives the opened file object directly."""
    config_file = tmp_path / "config.json"
    config_file.write_text('{"VALUE": true}')
    config = flask.Config(str(tmp_path))
    real_open = open
    opened_file = None

    class OpenedFile:
        def __enter__(self):
            nonlocal opened_file
            opened_file = self.file = real_open(config_file, "rt")
            return opened_file

        def __exit__(self, *args):
            self.file.close()

    monkeypatch.setattr("builtins.open", lambda *args, **kwargs: OpenedFile())

    def load(file):
        assert file is opened_file
        return json.load(file)

    assert config.from_file("config.json", load)
    assert config["VALUE"] is True


@pytest.mark.parametrize(("mode", "content"), [(None, "text"), ("b", b"binary")])
def test_CFM_004_from_file_resolves_relative_path_under_root_in_each_mode(
    tmp_path, mode, content
):
    """GUID: CFM-004; relative paths resolve under root_path in both modes."""
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    config_file = config_dir / "value"

    if mode is None:
        config_file.write_text(content)
    else:
        config_file.write_bytes(content)

    config = flask.Config(str(config_dir))
    seen_name = None

    def load(file):
        nonlocal seen_name
        seen_name = file.name
        return {"VALUE": file.read()}

    if mode is None:
        assert config.from_file("value", load)
    else:
        assert config.from_file("value", load, mode=mode)
    assert seen_name == str(config_file)
    assert config["VALUE"] == content


def test_CFM_005_relative_toml_tomllib_binary_load_applies_mapping_without_type_error(
    tmp_path,
):
    """GUID: CFM-005; binary TOML loading populates config without TypeError."""
    tomllib = pytest.importorskip("tomllib")
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    toml_file = config_dir / "settings.toml"
    toml_file.write_bytes(b'TITLE = "binary TOML"\nCOUNT = 3\n')
    config = flask.Config(str(tmp_path))

    assert config.from_file("config/settings.toml", tomllib.load, mode="b")
    assert config["TITLE"] == "binary TOML"
    assert config["COUNT"] == 3


def test_CFM_006_binary_loader_mapping_matches_text_loader_key_value_semantics(
    tmp_path,
):
    """GUID: CFM-006; binary and text loader mappings use identical semantics."""
    text_file = tmp_path / "text.cfg"
    binary_file = tmp_path / "binary.cfg"
    text_file.write_text("content")
    binary_file.write_bytes(b"content")
    loaded_mapping = {
        "UPPER": "value",
        "NESTED": {"lower": True},
        "lower": "ignored",
        "Mixed": "ignored",
    }
    text_config = flask.Config(str(tmp_path))
    binary_config = flask.Config(str(tmp_path))

    def text_load(file):
        assert isinstance(file.read(), str)
        return loaded_mapping

    def binary_load(file):
        assert isinstance(file.read(), bytes)
        return loaded_mapping

    assert text_config.from_file("text.cfg", text_load)
    assert binary_config.from_file("binary.cfg", binary_load, mode="b")
    assert text_config == binary_config == {
        "UPPER": "value",
        "NESTED": {"lower": True},
    }


def test_CFM_007_unopenable_file_with_omitted_mode_preserves_established_failure(
    tmp_path,
):
    """GUID: CFM-007; an open failure keeps established behavior in text mode."""
    config = flask.Config(str(tmp_path))

    with pytest.raises(OSError) as error:
        config.from_file("missing.cfg", lambda file: {})

    assert error.value.errno == errno.ENOENT
    assert error.value.strerror == (
        "Unable to load configuration file (No such file or directory)"
    )
    assert error.value.filename == str(tmp_path / "missing.cfg")


def test_CFM_007_unopenable_file_with_binary_mode_preserves_established_failure(
    tmp_path,
):
    """GUID: CFM-007; an open failure keeps established behavior in binary mode."""
    config = flask.Config(str(tmp_path))

    with pytest.raises(OSError) as error:
        config.from_file("missing.cfg", lambda file: {}, mode="b")

    assert error.value.errno == errno.ENOENT
    assert error.value.strerror == (
        "Unable to load configuration file (No such file or directory)"
    )
    assert error.value.filename == str(tmp_path / "missing.cfg")


def test_CFM_007_loader_error_with_omitted_mode_preserves_established_failure(
    tmp_path,
):
    """GUID: CFM-007; a loader failure keeps established behavior in text mode."""
    config_file = tmp_path / "config.cfg"
    config_file.write_text("content")
    config = flask.Config(str(tmp_path))
    loader_error = ValueError("loader failed")

    def load(file):
        raise loader_error

    with pytest.raises(ValueError) as error:
        config.from_file("config.cfg", load)

    assert error.value is loader_error


def test_CFM_007_loader_error_with_binary_mode_preserves_established_failure(tmp_path):
    """GUID: CFM-007; a loader failure keeps established behavior in binary mode."""
    config_file = tmp_path / "config.cfg"
    config_file.write_bytes(b"content")
    config = flask.Config(str(tmp_path))
    loader_error = ValueError("loader failed")

    def load(file):
        raise loader_error

    with pytest.raises(ValueError) as error:
        config.from_file("config.cfg", load, mode="b")

    assert error.value is loader_error


def test_from_prefixed_env(monkeypatch):
    monkeypatch.setenv("FLASK_STRING", "value")
    monkeypatch.setenv("FLASK_BOOL", "true")
    monkeypatch.setenv("FLASK_INT", "1")
    monkeypatch.setenv("FLASK_FLOAT", "1.2")
    monkeypatch.setenv("FLASK_LIST", "[1, 2]")
    monkeypatch.setenv("FLASK_DICT", '{"k": "v"}')
    monkeypatch.setenv("NOT_FLASK_OTHER", "other")

    app = flask.Flask(__name__)
    app.config.from_prefixed_env()

    assert app.config["STRING"] == "value"
    assert app.config["BOOL"] is True
    assert app.config["INT"] == 1
    assert app.config["FLOAT"] == 1.2
    assert app.config["LIST"] == [1, 2]
    assert app.config["DICT"] == {"k": "v"}
    assert "OTHER" not in app.config


def test_from_prefixed_env_custom_prefix(monkeypatch):
    monkeypatch.setenv("FLASK_A", "a")
    monkeypatch.setenv("NOT_FLASK_A", "b")

    app = flask.Flask(__name__)
    app.config.from_prefixed_env("NOT_FLASK")

    assert app.config["A"] == "b"


def test_from_prefixed_env_nested(monkeypatch):
    monkeypatch.setenv("FLASK_EXIST__ok", "other")
    monkeypatch.setenv("FLASK_EXIST__inner__ik", "2")
    monkeypatch.setenv("FLASK_EXIST__new__more", '{"k": false}')
    monkeypatch.setenv("FLASK_NEW__K", "v")

    app = flask.Flask(__name__)
    app.config["EXIST"] = {"ok": "value", "flag": True, "inner": {"ik": 1}}
    app.config.from_prefixed_env()

    if os.name != "nt":
        assert app.config["EXIST"] == {
            "ok": "other",
            "flag": True,
            "inner": {"ik": 2},
            "new": {"more": {"k": False}},
        }
    else:
        # Windows env var keys are always uppercase.
        assert app.config["EXIST"] == {
            "ok": "value",
            "OK": "other",
            "flag": True,
            "inner": {"ik": 1},
            "INNER": {"IK": 2},
            "NEW": {"MORE": {"k": False}},
        }

    assert app.config["NEW"] == {"K": "v"}


def test_config_from_mapping():
    app = flask.Flask(__name__)
    app.config.from_mapping({"SECRET_KEY": "config", "TEST_KEY": "foo"})
    common_object_test(app)

    app = flask.Flask(__name__)
    app.config.from_mapping([("SECRET_KEY", "config"), ("TEST_KEY", "foo")])
    common_object_test(app)

    app = flask.Flask(__name__)
    app.config.from_mapping(SECRET_KEY="config", TEST_KEY="foo")
    common_object_test(app)

    app = flask.Flask(__name__)
    app.config.from_mapping(SECRET_KEY="config", TEST_KEY="foo", skip_key="skip")
    common_object_test(app)

    app = flask.Flask(__name__)
    with pytest.raises(TypeError):
        app.config.from_mapping({}, {})


def test_config_from_class():
    class Base:
        TEST_KEY = "foo"

    class Test(Base):
        SECRET_KEY = "config"

    app = flask.Flask(__name__)
    app.config.from_object(Test)
    common_object_test(app)


def test_config_from_envvar(monkeypatch):
    monkeypatch.setattr("os.environ", {})
    app = flask.Flask(__name__)

    with pytest.raises(RuntimeError) as e:
        app.config.from_envvar("FOO_SETTINGS")

    assert "'FOO_SETTINGS' is not set" in str(e.value)
    assert not app.config.from_envvar("FOO_SETTINGS", silent=True)

    monkeypatch.setattr(
        "os.environ", {"FOO_SETTINGS": f"{__file__.rsplit('.', 1)[0]}.py"}
    )
    assert app.config.from_envvar("FOO_SETTINGS")
    common_object_test(app)


def test_config_from_envvar_missing(monkeypatch):
    monkeypatch.setattr("os.environ", {"FOO_SETTINGS": "missing.cfg"})
    app = flask.Flask(__name__)
    with pytest.raises(IOError) as e:
        app.config.from_envvar("FOO_SETTINGS")
    msg = str(e.value)
    assert msg.startswith(
        "[Errno 2] Unable to load configuration file (No such file or directory):"
    )
    assert msg.endswith("missing.cfg'")
    assert not app.config.from_envvar("FOO_SETTINGS", silent=True)


def test_config_missing():
    app = flask.Flask(__name__)
    with pytest.raises(IOError) as e:
        app.config.from_pyfile("missing.cfg")
    msg = str(e.value)
    assert msg.startswith(
        "[Errno 2] Unable to load configuration file (No such file or directory):"
    )
    assert msg.endswith("missing.cfg'")
    assert not app.config.from_pyfile("missing.cfg", silent=True)


def test_config_missing_file():
    app = flask.Flask(__name__)
    with pytest.raises(IOError) as e:
        app.config.from_file("missing.json", load=json.load)
    msg = str(e.value)
    assert msg.startswith(
        "[Errno 2] Unable to load configuration file (No such file or directory):"
    )
    assert msg.endswith("missing.json'")
    assert not app.config.from_file("missing.json", load=json.load, silent=True)


def test_custom_config_class():
    class Config(flask.Config):
        pass

    class Flask(flask.Flask):
        config_class = Config

    app = Flask(__name__)
    assert isinstance(app.config, Config)
    app.config.from_object(__name__)
    common_object_test(app)


def test_session_lifetime():
    app = flask.Flask(__name__)
    app.config["PERMANENT_SESSION_LIFETIME"] = 42
    assert app.permanent_session_lifetime.seconds == 42


def test_get_namespace():
    app = flask.Flask(__name__)
    app.config["FOO_OPTION_1"] = "foo option 1"
    app.config["FOO_OPTION_2"] = "foo option 2"
    app.config["BAR_STUFF_1"] = "bar stuff 1"
    app.config["BAR_STUFF_2"] = "bar stuff 2"
    foo_options = app.config.get_namespace("FOO_")
    assert 2 == len(foo_options)
    assert "foo option 1" == foo_options["option_1"]
    assert "foo option 2" == foo_options["option_2"]
    bar_options = app.config.get_namespace("BAR_", lowercase=False)
    assert 2 == len(bar_options)
    assert "bar stuff 1" == bar_options["STUFF_1"]
    assert "bar stuff 2" == bar_options["STUFF_2"]
    foo_options = app.config.get_namespace("FOO_", trim_namespace=False)
    assert 2 == len(foo_options)
    assert "foo option 1" == foo_options["foo_option_1"]
    assert "foo option 2" == foo_options["foo_option_2"]
    bar_options = app.config.get_namespace(
        "BAR_", lowercase=False, trim_namespace=False
    )
    assert 2 == len(bar_options)
    assert "bar stuff 1" == bar_options["BAR_STUFF_1"]
    assert "bar stuff 2" == bar_options["BAR_STUFF_2"]


@pytest.mark.parametrize("encoding", ["utf-8", "iso-8859-15", "latin-1"])
def test_from_pyfile_weird_encoding(tmpdir, encoding):
    f = tmpdir.join("my_config.py")
    f.write_binary(
        textwrap.dedent(
            f"""
            # -*- coding: {encoding} -*-
            TEST_VALUE = "föö"
            """
        ).encode(encoding)
    )
    app = flask.Flask(__name__)
    app.config.from_pyfile(str(f))
    value = app.config["TEST_VALUE"]
    assert value == "föö"
