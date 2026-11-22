from delivery import render_template


def test_replaces_placeholders():
    assert render_template("Hello {{ name }}!", {"name": "Ali"}) == "Hello Ali!"
    assert render_template("{{name}} / {{  name  }}", {"name": "Ali"}) == "Ali / Ali"


def test_values_with_backslashes_and_dollars_are_kept_as_is():
    assert render_template("Path: {{ p }}", {"p": r"C:\new\docs"}) == r"Path: C:\new\docs"
    assert render_template("Total: {{ amount }}", {"amount": "$5 \\1"}) == "Total: $5 \\1"


def test_unknown_placeholders_become_empty():
    assert render_template("Hi {{ missing }}.", {}) == "Hi ."


def test_dotted_keys_and_non_strings():
    assert render_template("{{ order.id }} costs {{ price }}", {"order.id": 7, "price": 9.5}) == "7 costs 9.5"
