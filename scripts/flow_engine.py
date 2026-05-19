"""
SoC Flow Automation Engine
- 3-level YAML config merging
- DAG-based step dependency tracking
- UUID-scoped job isolation
- QoR JSON database
"""
import yaml, json, os, subprocess, uuid, time, logging
from pathlib import Path
from datetime import datetime

# Setup logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler('logs/flow.log'),
        logging.StreamHandler()
    ]
)
log = logging.getLogger(__name__)

# ============================================================
# 1. CONFIG SYSTEM — 3-level YAML merge
# ============================================================
def deep_merge(base, override):
    """Merge override into base dict recursively"""
    result = base.copy()
    for k, v in override.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = deep_merge(result[k], v)
        else:
            result[k] = v
    return result

def load_config():
    """Load and merge 3-level config: base -> project -> user"""
    configs = [
        "config/base_config.yaml",
        "config/project_config.yaml",
        "config/user_config.yaml"
    ]
    merged = {}
    for cfg_path in configs:
        if os.path.exists(cfg_path):
            with open(cfg_path) as f:
                data = yaml.safe_load(f) or {}
            merged = deep_merge(merged, data)
            log.debug(f"Loaded config: {cfg_path}")
    return merged

# ============================================================
# 2. FLOW STEP BASE CLASS
# ============================================================
class FlowStep:
    def __init__(self, name, inputs, outputs, config):
        self.name    = name
        self.inputs  = inputs   # list of file paths
        self.outputs = outputs  # list of file paths
        self.config  = config
        self.job_id  = str(uuid.uuid4())  # UUID-scoped isolation
        self.work_dir = f"/tmp/flow_{self.job_id}"

    def needs_run(self):
        """Re-run only if any input newer than any output (make-style)"""
        for out in self.outputs:
            if not os.path.exists(out):
                return True
        if not self.inputs:
            return True
        newest_in  = max(os.path.getmtime(f) for f in self.inputs if os.path.exists(f))
        oldest_out = min(os.path.getmtime(f) for f in self.outputs if os.path.exists(f))
        return newest_in > oldest_out

    def run(self):
        raise NotImplementedError

    def execute(self):
        os.makedirs(self.work_dir, exist_ok=True)
        log.info(f"[{self.name}] Starting | job_id={self.job_id[:8]}")
        t0 = time.time()
        result = self.run()
        elapsed = time.time() - t0
        log.info(f"[{self.name}] Done in {elapsed:.2f}s | status={'PASS' if result else 'FAIL'}")
        return result, elapsed

# ============================================================
# 3. CONCRETE STEPS
# ============================================================
class LintStep(FlowStep):
    def __init__(self, config):
        rtl = config.get('project',{}).get('rtl_dir','../ml_accelerator/rtl')
        super().__init__("lint",
            inputs=[f"{rtl}/pe.sv"],
            outputs=["db/lint.log"],
            config=config)

    def run(self):
        rtl = self.config.get('project',{}).get('rtl_dir','../ml_accelerator/rtl')
        cmd = ["verilator","--lint-only","-Wall",f"{rtl}/pe.sv"]
        r = subprocess.run(cmd, capture_output=True, text=True)
        os.makedirs("db", exist_ok=True)
        with open("db/lint.log","w") as f:
            f.write(r.stdout + r.stderr)
        warnings = r.stdout.count("Warning") + r.stderr.count("Warning")
        errors   = r.stdout.count("Error")   + r.stderr.count("Error")
        log.info(f"  Lint: {warnings} warnings, {errors} errors")
        return r.returncode == 0

class SynthStep(FlowStep):
    def __init__(self, config):
        rtl = config.get('project',{}).get('rtl_dir','../ml_accelerator/rtl')
        super().__init__("synth",
            inputs=[f"{rtl}/pe.sv"],
            outputs=["db/synth_report.txt","db/pe_netlist.v"],
            config=config)

    def run(self):
        rtl = self.config.get('project',{}).get('rtl_dir','../ml_accelerator/rtl')
        lib = self.config.get('pdk',{}).get('liberty','../ml_accelerator/scripts/nangate45.lib')
        ys  = f"""
read_verilog -sv {rtl}/pe.sv
hierarchy -check -top pe
proc; opt; fsm; opt; memory; opt
synth -top pe
dfflibmap -liberty {lib}
abc -liberty {lib}
write_verilog -noattr db/pe_netlist.v
stat
stat
"""
        ys_path = f"{self.work_dir}/synth.ys"
        with open(ys_path,"w") as f: f.write(ys)
        r = subprocess.run(["yosys",ys_path], capture_output=True, text=True)
        os.makedirs("db", exist_ok=True)
        with open("db/synth_report.txt","w") as f:
            f.write(r.stdout)
        # Parse cell count
        for line in r.stdout.split('\n'):
            if 'Number of cells' in line:
                log.info(f"  Synth: {line.strip()}")
        return r.returncode == 0

class STAStep(FlowStep):
    def __init__(self, config):
        super().__init__("sta",
            inputs=["db/pe_netlist.v"],
            outputs=["db/sta_report.txt"],
            config=config)

    def run(self):
        lib    = self.config.get('pdk',{}).get('liberty','../ml_accelerator/scripts/nangate45.lib')
        period = self.config.get('defaults',{}).get('clock_period', 2.2)
        tcl = f"""
read_liberty {lib}
read_verilog db/pe_netlist.v
link_design pe
create_clock -name clk -period {period} [get_ports clk]
set_input_delay 0.1 -clock clk [all_inputs]
set_output_delay 0.1 -clock clk [all_outputs]
report_wns
report_tns
report_power
exit
"""
        tcl_path = f"{self.work_dir}/sta.tcl"
        with open(tcl_path,"w") as f: f.write(tcl)
        r = subprocess.run(["sta",tcl_path], capture_output=True, text=True)
        os.makedirs("db", exist_ok=True)
        with open("db/sta_report.txt","w") as f:
            f.write(r.stdout)
        # Parse WNS
        for line in r.stdout.split('\n'):
            if line.startswith('wns') or line.startswith('tns'):
                log.info(f"  STA: {line.strip()}")
        return r.returncode == 0

# ============================================================
# 4. QoR REPORT PARSER + JSON DATABASE
# ============================================================
def parse_qor(run_id):
    """Parse all reports and store as JSON"""
    qor = {"run_id": run_id, "timestamp": datetime.now().isoformat()}

    # Parse synth report
    if os.path.exists("db/synth_report.txt"):
        with open("db/synth_report.txt") as f:
            for line in f:
                if "Number of cells" in line:
                    try: qor["cells"] = int(line.split()[-1])
                    except: pass

    # Parse STA report
    if os.path.exists("db/sta_report.txt"):
        with open("db/sta_report.txt") as f:
            for line in f:
                line = line.strip()
                if line.startswith("wns"):
                    try: qor["wns"] = float(line.split()[1])
                    except: pass
                if line.startswith("tns"):
                    try: qor["tns"] = float(line.split()[1])
                    except: pass
                if "Total" in line and "e-" in line:
                    try: qor["power_W"] = float(line.split()[-2])
                    except: pass

    # Save to DB
    os.makedirs("db", exist_ok=True)
    db_path = f"db/qor_{run_id[:8]}.json"
    with open(db_path,"w") as f:
        json.dump(qor, f, indent=2)
    log.info(f"QoR saved: {db_path}")
    return qor

# ============================================================
# 5. MAIN FLOW RUNNER
# ============================================================
def run_flow():
    log.info("=" * 50)
    log.info("SoC Flow Automation Engine Starting")
    log.info("=" * 50)

    config   = load_config()
    run_id   = str(uuid.uuid4())
    log.info(f"Run ID: {run_id[:8]}")

    steps = [
        LintStep(config),
        SynthStep(config),
        STAStep(config),
    ]

    results = {}
    t_start = time.time()

    for step in steps:
        if step.needs_run():
            ok, elapsed = step.execute()
            results[step.name] = {"status": "PASS" if ok else "FAIL", "time": elapsed}
        else:
            log.info(f"[{step.name}] Skipping — outputs up to date")
            results[step.name] = {"status": "SKIP", "time": 0}

    total_time = time.time() - t_start

    # Parse QoR
    qor = parse_qor(run_id)

    # Summary
    log.info("=" * 50)
    log.info("FLOW SUMMARY")
    log.info("=" * 50)
    for name, r in results.items():
        log.info(f"  {name:10s}: {r['status']:4s} ({r['time']:.1f}s)")
    log.info(f"  Total time: {total_time:.1f}s")
    log.info(f"  Cells: {qor.get('cells','N/A')}")
    log.info(f"  WNS:   {qor.get('wns','N/A')} ns")
    log.info(f"  Power: {qor.get('power_W','N/A')} W")
    log.info("=" * 50)

    return results, qor

if __name__ == "__main__":
    run_flow()
