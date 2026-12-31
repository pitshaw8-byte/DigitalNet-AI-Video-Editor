"""Prepare an app-private runtime on older Windows without changing PATH."""
import hashlib
import os
from pathlib import Path

# Hashes of Authenticode-verified runtime 14.44.35211.0 from the tested Ollama install.
CHECKS = {
    "msvcp140_atomic_wait.dll":"39F0710B45593CD3870F7A96B13FB4781AA444C27DA00D6F6839386D520249B2",
    "msvcp140.dll":"F4B3F848EF2FE9D8675480DDFDDCD23AF2B8C0825FE582616B5CE6F1939D7AC3",
    "vcruntime140_1.dll":"87C6EDC498A312A777677F5ED1B3FA1A5BAB7E0BC6071190E427B4FE49A78C68",
    "vcruntime140_threads.dll":"C07C86C527F50E82E7D4C487FF501647984F460AE8CB284E40193AE5FF210024",
    "vcruntime140.dll":"AA608B3125B86FA47D3C8418659EDB7137E68AEAFDC30A6FCD7ACDA091999E1A"
}

def prepare():
    if os.name!="nt":return
    windows=Path(os.environ["SystemRoot"])/"System32"
    if all((windows/name).is_file() for name in CHECKS):return
    dest=Path(__file__).resolve().parent/"runtime-local"
    base=Path(os.environ["LOCALAPPDATA"])/"Programs/Ollama/lib/ollama"
    for source in [dest]+[base/v for v in ("cuda_v12","cuda_v13","vulkan","rocm_v7_1")]:
        try: data={name:(source/name).read_bytes() for name in CHECKS}
        except OSError:continue
        if any(hashlib.sha256(data[k]).hexdigest().upper()!=v for k,v in CHECKS.items()):continue
        dest.mkdir(exist_ok=True)
        for name,buf in data.items():
            target=dest/name
            if not target.exists():
                with target.open("xb") as stream:stream.write(buf)
            elif target.read_bytes()!=buf:raise SystemExit("Unexpected private runtime version. Use a fresh release folder.")
        print("Local VC runtime verified.")
        return
    raise SystemExit("Install the current Microsoft Visual C++ x64 Redistributable, then rerun setup.")

if __name__=="__main__":prepare()
