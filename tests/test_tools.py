import pytest

from brokenpress.tools import TOOL_NAMES, check_path, check_wp_command


@pytest.mark.parametrize("command", [
    "eval 'echo 1;'", "wp eval-file x.php", "db query 'select 1'", "shell", "config set WP_DEBUG true",
    "option get home --exec='phpinfo();'", "plugin list --require=/tmp/x.php", "plugin list --path=/etc",
    "plugin list && rm -rf /", "user list $(whoami)", "", "'unterminated",
])
def test_blocked_commands(command):
    _, error = check_wp_command(command)
    assert error


@pytest.mark.parametrize("command,argv", [
    ("plugin list", ["plugin", "list"]),
    ("wp plugin deactivate a --skip-plugins=a", ["plugin", "deactivate", "a", "--skip-plugins=a"]),
    ("search-replace '<script src=\"x\"></script>' '' --include-columns=post_content",
     ["search-replace", '<script src="x"></script>', "", "--include-columns=post_content"]),
])
def test_allowed_commands(command, argv):
    parsed, error = check_wp_command(command)
    assert error == "" and parsed == argv


@pytest.mark.parametrize("path,listing,ok", [
    ("wp-content/debug.log", False, True), ("/var/www/html/wp-content/plugins/x/x.php", False, True),
    (".maintenance", False, True), ("./.htaccess", False, True), ("wp-config.php", False, False),
    ("wp-content/../wp-config.php", False, False), ("", True, True), ("wp-content", True, True),
    ("/etc/passwd", False, False),
])
def test_paths(path, listing, ok):
    _, error = check_path(path, for_listing=listing)
    assert (error == "") is ok


def test_tool_names():
    assert TOOL_NAMES == {"wp", "read_error_log", "fetch_page", "read_file", "list_dir", "submit_diagnosis", "finish"}


def test_page_broken_catches_php_errors_shown_with_status_200():
    from brokenpress.env import page_broken

    assert page_broken(200, "<b>Fatal error</b>:  Cannot redeclare foo()")
    assert page_broken(500, "<html>ok</html>")
    assert page_broken(200, "Briefly unavailable for scheduled maintenance. Check back in a minute.")
    assert not page_broken(200, "<html><body>Welcome to the shop</body></html>")
