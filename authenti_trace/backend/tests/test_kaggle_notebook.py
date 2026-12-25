import json
from pathlib import Path


def test_embedded_notebook_sources_execute_without_repository_checkout(tmp_path):
    from training.build_notebook import build
    destination = tmp_path / "notebook.ipynb"
    build(destination)
    notebook = json.loads(destination.read_text())
    for index, cell in enumerate(notebook["cells"]):
        if cell["cell_type"] == "code":
            compile("".join(cell["source"]), f"cell-{index}", "exec")
    source_cell = next(c for c in notebook["cells"] if c.get("metadata", {}).get("authentitrace_role") == "source_bundle")
    exec("".join(source_cell["source"]), {"WORKSPACE": tmp_path / "standalone"})
    directory = Path(__file__).parents[1] / "training"
    for module in ("data.py", "model.py", "train.py", "finish.py", "export.py", "evaluation.py"):
        assert (tmp_path / "standalone" / "training" / module).read_bytes() == (directory / module).read_bytes()
