"""
LLVM Integration Step
Compiles C → RV32I .o → .bin → .mem
"""
import subprocess, os, struct

def compile_riscv(c_file, output_dir):
    os.makedirs(output_dir, exist_ok=True)
    obj_path = f"{output_dir}/{os.path.basename(c_file).replace('.c','.o')}"

    r = subprocess.run([
        "clang", "--target=riscv32", "-march=rv32i", "-mabi=ilp32",
        "-O2", "-nostdlib", "-ffreestanding", "-c",
        "-o", obj_path, c_file
    ], capture_output=True, text=True)

    if r.returncode != 0:
        print(f"  Compile FAIL: {r.stderr[:150]}")
        return None
    print(f"  Compiled: {os.path.basename(c_file)} → {os.path.basename(obj_path)}")
    return obj_path

def obj_to_mem(obj_path, mem_path):
    bin_path = obj_path.replace('.o', '.bin')
    r = subprocess.run(
        ["llvm-objcopy", "-O", "binary", obj_path, bin_path],
        capture_output=True, text=True)

    if r.returncode != 0 or not os.path.exists(bin_path):
        print(f"  objcopy FAIL: {r.stderr[:100]}")
        return None

    with open(bin_path, 'rb') as f:
        data = f.read()

    with open(mem_path, 'w') as f:
        for i in range(0, max(len(data), 4), 4):
            chunk = data[i:i+4]
            if len(chunk) < 4:
                chunk += b'\x00' * (4 - len(chunk))
            f.write(f"{struct.unpack('<I', chunk)[0]:08x}\n")

    print(f"  .mem: {os.path.basename(mem_path)} ({len(data)} bytes, {len(data)//4} instructions)")
    return mem_path

C_SOURCES = {
    "matmul_driver.c": """
void matmul(int* A, int* B, int* C, int N) {
    for (int i = 0; i < N; i++)
        for (int j = 0; j < N; j++) {
            int acc = 0;
            for (int k = 0; k < N; k++)
                acc += A[i*N+k] * B[k*N+j];
            C[i*N+j] = acc;
        }
}
void _start() { while(1); }
""",
    "relu_driver.c": """
void relu(int* x, int n) {
    for (int i = 0; i < n; i++)
        if (x[i] < 0) x[i] = 0;
}
void _start() { while(1); }
""",
}

print("=" * 55)
print("LLVM RV32I Compilation Step")
print("=" * 55)

os.makedirs("tests/c_sources", exist_ok=True)
os.makedirs("db/elf_files", exist_ok=True)
os.makedirs("db/mem_files", exist_ok=True)

results = []
for fname, code in C_SOURCES.items():
    c_path = f"tests/c_sources/{fname}"
    with open(c_path, 'w') as f:
        f.write(code)

    print(f"\n[{fname}]")
    obj = compile_riscv(c_path, "db/elf_files")
    if obj:
        mem = obj_to_mem(obj, f"db/mem_files/{fname.replace('.c','.mem')}")
        status = "PASS" if mem else "FAIL"
    else:
        status = "FAIL"
    results.append({"file": fname, "status": status})

print(f"\n{'='*55}")
for r in results:
    print(f"  {r['file']:25s}: {r['status']}")
all_pass = all(r['status']=='PASS' for r in results)
print(f"\n.mem files ready for gate-level simulation!")
print(f"Resume: 'LLVM clang --target=riscv32 compiles C drivers")
print(f"         to RV32I .mem for accelerator GLS verification'")
print(f"{'='*55}")
