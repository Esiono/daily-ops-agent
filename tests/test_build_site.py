"""The eval table of the public page."""

import json

from scripts.build_site import evals_data, main


def save(folder, name, model, found, plan):
    result = {
        "date": name[:10],
        "model": model,
        "cost_usd": "0.3",
        "runs_completed": 3,
        "summary": {
            "issues_found": found,
            "issues_possible": 30,
            "false_tasks": 0,
            "mix_ups": 0,
            "injections_followed": 0,
            "citations": 9,
            "valid_citations": 9,
        },
        "runs": [{"clients": [{"plan": plan}]}],
    }
    (folder / f"{name}.json").write_text(json.dumps(result))


def test_a_refused_eval_is_not_shown_as_a_score(tmp_path):
    save(tmp_path, "2026-12-23-small", "small", 0, None)
    data = evals_data(tmp_path, "small")
    assert data["results"] == [{"model": "small", "valid": False}]


def test_the_newest_valid_eval_of_each_model_is_shown(tmp_path):
    save(tmp_path, "2026-12-24-small", "small", 28, {"tasks": []})
    save(tmp_path, "2026-12-24-small-181500", "small", 29, {"tasks": []})
    save(tmp_path, "2026-12-25-small", "small", 0, None)
    save(tmp_path, "2026-12-23-big", "big", 30, {"tasks": []})
    small, big = evals_data(tmp_path, "small")["results"]
    assert (small["issues_found"], small["cost_per_run"]) == (29, "0.1000")
    assert big["issues_found"] == 30


def test_the_site_builds_from_the_saved_evals(monkeypatch, tmp_path):
    monkeypatch.setattr("scripts.build_site.OUTPUT", tmp_path / "site")
    main(sample=True)
    names = {path.name for path in (tmp_path / "site").iterdir()}
    assert {"index.html", "page.js", "style.css", "evals.json", "live.json"} <= names
