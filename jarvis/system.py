"""Spoken snapshot of this Mac: chip, cores, memory, and pressure."""
import os
import re
import subprocess

import psutil

_HARDWARE = None
_THERMAL = {
    0: "nominal",
    1: "fair",
    2: "serious",
    3: "critical",
}
_VM_PRESSURE = {
    1: "normal",
    2: "warning",
    4: "critical",
}


def _hardware():
    global _HARDWARE
    if _HARDWARE:
        return _HARDWARE
    model = chip = cores = memory = ""
    try:
        out = subprocess.run(
            ["system_profiler", "SPHardwareDataType"],
            capture_output=True, text=True, timeout=20,
        ).stdout
    except Exception:
        out = ""
    for line in out.splitlines():
        if ":" not in line:
            continue
        key, value = [part.strip() for part in line.split(":", 1)]
        if key == "Model Name":
            model = value
        elif key == "Chip":
            chip = value
        elif key == "Total Number of Cores":
            cores = value
        elif key == "Memory":
            memory = value
    if not chip:
        try:
            chip = subprocess.check_output(
                ["sysctl", "-n", "machdep.cpu.brand_string"], text=True, timeout=4,
            ).strip()
        except Exception:
            chip = ""
    _HARDWARE = (model or "Mac", chip or "an unknown chip", cores, memory)
    return _HARDWARE


def _vm_pressure() -> str:
    try:
        level = int(subprocess.check_output(
            ["sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
            text=True, timeout=4,
        ).strip())
    except Exception:
        level = 0
    return _VM_PRESSURE.get(level, "unknown")


def _memory_free() -> str:
    try:
        out = subprocess.run(
            ["memory_pressure"], capture_output=True, text=True, timeout=8,
        ).stdout
    except Exception:
        return ""
    match = re.search(r"System-wide memory free percentage:\s*(\d+)%", out)
    return match.group(1) if match else ""


def _thermal() -> str:
    helper = os.path.expanduser("~/Library/Application Support/Jarvis/thermalstate")
    if not os.path.isfile(helper):
        os.makedirs(os.path.dirname(helper), exist_ok=True)
        src = helper + ".m"
        with open(src, "w") as fh:
            fh.write(
                "#import <Foundation/Foundation.h>\n"
                "int main(){ @autoreleasepool {\n"
                "printf(\"%ld\\n\", (long)[[NSProcessInfo processInfo] thermalState]);\n"
                "return 0; }}\n"
            )
        subprocess.run(
            ["clang", "-framework", "Foundation", src, "-o", helper],
            capture_output=True, timeout=30,
        )
    if not os.path.isfile(helper):
        return ""
    try:
        raw = subprocess.check_output([helper], text=True, timeout=4).strip()
        return _THERMAL.get(int(raw), "")
    except Exception:
        return ""


def system_report() -> str:
    model, chip, cores, installed = _hardware()
    mem = psutil.virtual_memory()
    used = mem.used / (1024 ** 3)
    total = mem.total / (1024 ** 3)
    cpu = psutil.cpu_percent(interval=0.4)
    if cpu < 30:
        cpu_pressure = "light"
    elif cpu < 70:
        cpu_pressure = "moderate"
    else:
        cpu_pressure = "heavy"
    thermal = _thermal()
    free = _memory_free()
    match = re.match(r"(\d+)\s*\((.+)\)", cores or "")
    if match:
        core_line = f"{match.group(1)} cores: {match.group(2)}"
    else:
        core_line = cores or f"{psutil.cpu_count(logical=False) or psutil.cpu_count()} cores"
    memory_name = re.sub(r"\bGB\b", "gigabytes", installed) or f"{total:.0f} gigabytes"
    chip_name = chip if re.match(r"an?\s", chip, re.I) else f"an {chip}"
    sentence = (
        f"This {model} has {chip_name}, with {core_line}. "
        f"Memory is {memory_name}, and {used:.1f} gigabytes, {mem.percent:.0f} percent, is in use. "
        f"Memory pressure is {_vm_pressure()}"
    )
    if free:
        sentence += f", with {free} percent free"
    sentence += (
        f". The CPU is at {cpu:.0f} percent, so pressure is {cpu_pressure}"
    )
    if thermal:
        sentence += f", and thermal pressure is {thermal}"
    sentence += ". macOS does not give me the chip temperature without an admin tool."
    return sentence
