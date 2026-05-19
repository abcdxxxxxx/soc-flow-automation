"""
Unit tests for SoC Flow Automation Framework
"""
import pytest, json, os, sys
sys.path.insert(0, 'scripts')
from flow_engine import load_config, deep_merge, LintStep, STAStep

# ===== Config System Tests =====
def test_deep_merge_basic():
    base     = {"a": 1, "b": {"x": 10, "y": 20}}
    override = {"b": {"y": 99, "z": 30}, "c": 3}
    result   = deep_merge(base, override)
    assert result["a"] == 1
    assert result["b"]["x"] == 10   # base preserved
    assert result["b"]["y"] == 99   # overridden
    assert result["b"]["z"] == 30   # new key added
    assert result["c"] == 3

def test_deep_merge_override_wins():
    base     = {"tools": {"yosys": "yosys_v1"}}
    override = {"tools": {"yosys": "yosys_v2"}}
    result   = deep_merge(base, override)
    assert result["tools"]["yosys"] == "yosys_v2"

def test_load_config_returns_dict():
    config = load_config()
    assert isinstance(config, dict)
    assert "tools" in config
    assert "pdk" in config
    assert "defaults" in config

def test_load_config_clock_period():
    config = load_config()
    period = config.get("defaults", {}).get("clock_period")
    assert period is not None
    assert 1.0 <= period <= 10.0  # sane range

def test_load_config_merge_order():
    """User config should override base"""
    config = load_config()
    # user_config.yaml sets job_slots=2
    assert config.get("user", {}).get("job_slots") == 2

# ===== Step Tests =====
def test_lint_step_creation():
    config = load_config()
    step   = LintStep(config)
    assert step.name == "lint"
    assert len(step.inputs) > 0
    assert len(step.outputs) > 0

def test_sta_step_creation():
    config = load_config()
    step   = STAStep(config)
    assert step.name == "sta"
    assert "db/pe_netlist.v" in step.inputs

def test_uuid_uniqueness():
    """Every job must get a unique UUID"""
    config = load_config()
    steps  = [LintStep(config) for _ in range(10)]
    ids    = [s.job_id for s in steps]
    assert len(set(ids)) == 10  # all unique

def test_needs_run_missing_output(tmp_path):
    """Step should run if output missing"""
    config = load_config()
    step   = LintStep(config)
    step.outputs = [str(tmp_path / "nonexistent.txt")]
    assert step.needs_run() == True

# ===== QoR Database Tests =====
def test_qor_json_valid():
    """Latest QoR JSON must have required fields"""
    import glob
    files = sorted(glob.glob("db/qor_*.json"))
    assert len(files) > 0, "No QoR files found"
    with open(files[-1]) as f:
        qor = json.load(f)
    assert "run_id" in qor
    assert "timestamp" in qor
    assert "cells" in qor

def test_qor_cells_positive():
    import glob
    files = sorted(glob.glob("db/qor_*.json"))
    with open(files[-1]) as f:
        qor = json.load(f)
    assert qor.get("cells", 0) > 0

def test_parallel_results_exist():
    assert os.path.exists("db/parallel_results.json")
    with open("db/parallel_results.json") as f:
        r = json.load(f)
    assert r["speedup"] > 1.0
    assert r["reduction_pct"] > 0

# ===== Report Parser Tests =====
def test_sta_report_parseable():
    if not os.path.exists("db/sta_report.txt"):
        pytest.skip("STA report not found")
    with open("db/sta_report.txt") as f:
        content = f.read()
    assert len(content) > 0

