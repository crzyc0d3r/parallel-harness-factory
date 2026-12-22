"""Turn bounded worker decisions into a small, reviewable JavaScript patch."""

import json
from agents import GRAMMAR


def compile_feature(name, config):
    if not isinstance(config, dict) or config.keys() != GRAMMAR[name].keys():
        raise ValueError("Change outside feature grammar")
    if name == "search":
        fields = config["fields"]
        if (not isinstance(fields, list) or not 1 <= len(fields) <= 2
                or not all(k in ("title", "byline") for k in fields)
                or len(set(fields)) != len(fields) or config["event"] not in ("input", "change")
                or type(config["fold_case"]) is not bool):
            raise ValueError("Invalid search implementation")
        fold = ".toLowerCase()" if config["fold_case"] else ""
        return f"""const search = document.createElement('input');
search.id = 'search';
search.type = 'search';
search.setAttribute('aria-label', 'Search papers');
search.placeholder = 'Search title or author';
document.querySelector('#tools').append(search);
search.addEventListener('{config["event"]}', () => {{
  const term = search.value.trim(){fold};
  render(papers.filter(row => {json.dumps(fields)}.some(
    key => row[key]{fold}.includes(term)
  )));
}});
"""
    if config["initial"] not in ("light", "dark") or type(config["remember"]) is not bool:
        raise ValueError("Invalid theme implementation")
    restore = "localStorage.getItem('mode') || " if config["remember"] else ""
    persist = "localStorage.setItem('mode', mode);" if config["remember"] else ""
    return f"""const toggle = document.createElement('button');
toggle.id = 'theme';
toggle.type = 'button';
document.querySelector('#tools').append(toggle);
function setMode(mode) {{
  document.documentElement.dataset.theme = mode;
  toggle.textContent = mode === 'dark' ? 'Light mode' : 'Dark mode';
  toggle.setAttribute('aria-pressed', String(mode === 'dark'));
  {persist}
}}
setMode({restore}'{config["initial"]}');
toggle.addEventListener('click', () => setMode(
  document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'
));
"""


def compile_all(programs, order):
    if not isinstance(order, list) or order != [k for k in GRAMMAR if k in programs]:
        raise ValueError("Resolution must retain each feature in keyboard order")
    if set(programs) != set(order):
        raise ValueError("Unknown feature")
    return "// Paper catalog controls\n" + (
        "\n".join(compile_feature(key, programs[key]) for key in order)
        if programs else "// Awaiting implementation\n")
