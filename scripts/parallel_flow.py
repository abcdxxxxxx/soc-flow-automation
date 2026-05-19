"""
Parallel job dispatch with UUID-scoped working directories
Measures sequential vs parallel time for resume metric
"""
import time, uuid, subprocess, os
from multiprocessing import Pool
from concurrent.futures import ProcessPoolExecutor
import json

def run_synth_job(args):
    """Single synthesis job — UUID isolated"""
    job_id, period, rtl_dir, lib = args
    work_dir = f"/tmp/flow_{job_id}"
    os.makedirs(work_dir, exist_ok=True)

    ys = f"""
read_verilog -sv {rtl_dir}/pe.sv
hierarchy -check -top pe
proc; opt; fsm; opt; memory; opt
synth -top pe
dfflibmap -liberty {lib}
abc -liberty {lib}
stat
"""
    ys_path = f"{work_dir}/synth.ys"
    with open(ys_path, 'w') as f:
        f.write(ys)

    t0 = time.time()
    r = subprocess.run(["yosys", ys_path], capture_output=True, text=True)
    elapsed = time.time() - t0

    cells = 0
    for line in r.stdout.split('\n'):
        if 'Number of cells' in line:
            try: cells = int(line.split()[-1])
            except: pass

    return {
        "job_id":  job_id[:8],
        "period":  period,
        "cells":   cells,
        "time":    elapsed,
        "status":  "PASS" if r.returncode == 0 else "FAIL"
    }

def run_sta_job(args):
    """Single STA job — UUID isolated"""
    job_id, period, lib = args
    work_dir = f"/tmp/flow_{job_id}"
    os.makedirs(work_dir, exist_ok=True)

    tcl = f"""
read_liberty {lib}
read_verilog db/pe_netlist.v
link_design pe
create_clock -name clk -period {period} [get_ports clk]
set_input_delay 0.1 -clock clk [all_inputs]
set_output_delay 0.1 -clock clk [all_outputs]
report_wns
exit
"""
    tcl_path = f"{work_dir}/sta.tcl"
    with open(tcl_path, 'w') as f:
        f.write(tcl)

    t0 = time.time()
    r = subprocess.run(["sta", tcl_path], capture_output=True, text=True)
    elapsed = time.time() - t0

    wns = None
    for line in r.stdout.split('\n'):
        if line.startswith('wns'):
            try: wns = float(line.split()[1])
            except: pass

    freq = round(1000/period)
    return {
        "job_id": job_id[:8],
        "period": period,
        "freq_MHz": freq,
        "wns":    wns,
        "time":   elapsed,
        "status": "PASS" if r.returncode == 0 else "FAIL"
    }

if __name__ == "__main__":
    RTL_DIR = "../ml_accelerator/rtl"
    LIB     = "scripts/nangate45.lib"

    # Multi-corner STA: test 4 frequencies
    corners = [
        (str(uuid.uuid4()), 2.0, LIB),  # 500 MHz
        (str(uuid.uuid4()), 2.2, LIB),  # 455 MHz
        (str(uuid.uuid4()), 2.5, LIB),  # 400 MHz
        (str(uuid.uuid4()), 3.0, LIB),  # 333 MHz
    ]

    print("=" * 55)
    print("Parallel Multi-Corner STA")
    print("=" * 55)

    # Sequential
    print("\n[Sequential]")
    t0 = time.time()
    seq_results = [run_sta_job(c) for c in corners]
    seq_time = time.time() - t0
    for r in seq_results:
        print(f"  {r['freq_MHz']} MHz: WNS={r['wns']:+.3f}ns | {r['time']:.2f}s | {r['status']}")
    print(f"  Total: {seq_time:.2f}s")

    # Parallel
    print("\n[Parallel — UUID isolated]")
    # Regenerate UUIDs for parallel run
    corners2 = [(str(uuid.uuid4()), p, LIB) for _, p, _ in corners]
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=4) as executor:
        par_results = list(executor.map(run_sta_job, corners2))
    par_time = time.time() - t0
    for r in par_results:
        print(f"  {r['freq_MHz']} MHz: WNS={r['wns']:+.3f}ns | {r['time']:.2f}s | {r['status']}")
    print(f"  Total: {par_time:.2f}s")

    # Results
    reduction = (seq_time - par_time) / seq_time * 100
    speedup   = seq_time / par_time

    print(f"\n{'='*55}")
    print(f"Sequential time: {seq_time:.2f}s")
    print(f"Parallel time:   {par_time:.2f}s")
    print(f"Speedup:         {speedup:.2f}x")
    print(f"Time reduction:  {reduction:.1f}%")
    print(f"\nResume metric:")
    print(f"  'Parallelised multi-corner STA reduced execution")
    print(f"   time by ~{reduction:.0f}% ({speedup:.1f}x speedup) using")
    print(f"   UUID-isolated job dispatch'")
    print(f"{'='*55}")

    # Save results
    os.makedirs("db", exist_ok=True)
    with open("db/parallel_results.json", "w") as f:
        json.dump({
            "sequential_time": seq_time,
            "parallel_time":   par_time,
            "speedup":         speedup,
            "reduction_pct":   reduction,
            "corners":         par_results
        }, f, indent=2)
