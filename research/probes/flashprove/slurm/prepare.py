"""Rebuild the caller's public dense inputs on a private GPU node, before proving."""

import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tarfile
from pathlib import Path

PROBES = Path(__file__).resolve().parents[2]
FLASH = PROBES / "flashprove"
DENSE = FLASH / "tinyllama"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check(path, pin):
    if path.stat().st_size != pin["bytes"] or digest(path) != pin["sha256"]:
        raise ValueError(f"{path.name} differs from its pin")


def download(url, path, pin):
    subprocess.run(
        ["curl", "-qfsSL", "--proto", "=https", "--max-time", "480", "-o", path, url],
        check=True,
    )
    check(path, pin)


PROFILE = FLASH / "readout/profile.json"


def patch_readout():
    profile = json.loads(PROFILE.read_bytes())
    patch = PROFILE.with_name("hp21.patch")
    if digest(patch) != profile["patch_sha256"]:
        raise ValueError("unexpected HP21 patch")
    subprocess.run(["git", "apply", "--whitespace=nowarn", patch], cwd="src", check=True)


def upstream():
    pin = json.loads((FLASH / "source.json").read_bytes())
    archive = Path("src.tar.gz")
    download(pin["url"], archive, pin)
    with tarfile.open(archive) as tar:
        tar.extractall(filter="data")
    Path("FlashProve-" + pin["revision"]).rename("src")
    return pin


def laya():
    upstream()
    model = json.loads((FLASH / "laya/model.json").read_bytes())
    name = "model.safetensors"
    url = f"https://huggingface.co/{model['model']}/resolve/{model['revision']}/{name}"
    download(url, Path(name), model["files"][name])
    pin = model["table"]
    Path("enrolled").write_text(f"{pin['configuration']} {pin['commitment']}\n")
    Path("table.sha256").write_text(f"{pin['sha256']}  table.bin\n")


def source():
    pin = upstream()
    patches = json.loads((DENSE / "patches.json").read_bytes())
    if pin["revision"] != patches["upstream_revision"]:
        raise ValueError("unexpected upstream")
    for name in patches["apply_order"]:
        patch = DENSE / name
        check(patch, patches["patches"][name])
        subprocess.run(["git", "apply", "--whitespace=nowarn", patch], cwd="src", check=True)
    print("Source", pin["revision"], digest(DENSE / "patches.json"))


def inputs():
    enrollment = json.loads((DENSE / "enrollment.json").read_bytes())
    kit_path = DENSE / "kit.json"
    kit = json.loads(kit_path.read_bytes())
    case_path = PROBES / "sash/response-case.json"
    if (
        digest(case_path) != enrollment["case_sha256"]
        or digest(kit_path) != enrollment["kit_json_sha256"]
        or digest(DENSE / "patches.json") != kit["patches_json_sha256"]
    ):
        raise ValueError("wrong caller enrollment")
    case = json.loads(case_path.read_bytes())
    model = case["model"]
    Path("model").mkdir()
    for name in ["config.json", "model.safetensors"]:
        url = f"https://huggingface.co/{model['id']}/resolve/{model['revision']}/{name}"
        download(url, Path("model") / name, model["files"][name])
    stage = Path("stage")
    stage.mkdir()
    for folder in ["config", "weights"]:
        (stage / folder).mkdir()
    manifest = {}
    for name in ["policy.txt", "KL.bin", "layout.txt", "wsums.txt", "fold.txt"]:
        relative = ("weights/" if name in {"fold.txt", "wsums.txt"} else "config/") + name
        shutil.copyfile(DENSE / "kit" / name, stage / relative)
        manifest[relative] = kit["files"][name]
    seed = enrollment["seed"]
    shutil.copyfile(Path("src") / seed["path"], stage / "public-seed.bin")
    manifest["public-seed.bin"] = seed["sha256"]
    req = kit["request"]
    ids = case["prompt_ids"] + case["answer_ids"]
    if req["r"] != len(case["prompt_ids"]) - 1 or req["e"] != len(ids) - 1:
        raise ValueError("shifted answer")
    words = ids + [req["filler"]] * (req["T"] - len(ids)) + [req["r"], req["e"]]
    request = stage / "example.req"
    request.write_bytes(struct.pack(f"<{req['T'] + 2}I", *words))
    manifest["example.req"] = digest(request)
    gguf = "weights/" + kit["gguf"]["name"]
    subprocess.run(
        ["venv/bin/python", "-I", DENSE / "export_gguf.py", "model", stage / gguf], check=True
    )
    check(stage / gguf, kit["gguf"])
    manifest[gguf] = kit["gguf"]["sha256"]
    (stage / "expected.sha256").write_text("".join(f"{h}  {n}\n" for n, h in manifest.items()))
    Path("caller-id").write_text(enrollment["commitment_id"] + "\n")


def layout(case, tree, config, verifier):
    """Derive the new layout from the planner. Compare all bytes to the Mac enrollment."""
    pins = json.loads(PROFILE.read_bytes())[case]
    path = config / "policy.txt"
    spec = path.read_text().replace("version H821\n", "version HP21\n")
    path.write_text(spec)
    log = next(s.split()[4] for s in spec.splitlines() if s.startswith("group link "))
    arrays = config.parent / "arrays.txt"
    with arrays.open("xb") as f:
        status = subprocess.run([verifier, "-plan", "arrays", config, "128"], stdout=f)
    if status.returncode != 4 or not arrays.read_text().endswith(
        "PLAN ONLY: no proof was checked\n"
    ):
        raise ValueError("incomplete array plan")
    command = [
        sys.executable,
        "-IB",
        tree / "prover/tools/pack_layout.py",
        "--arrays",
        arrays,
        log,
        "4",
    ]
    (config / "layout.txt").write_bytes(subprocess.check_output(command))
    if any(digest(config / n) != h for n, h in pins["configuration"].items()):
        raise ValueError("HP21 compilation differs from the caller")
    return pins


def hp21():
    seed = json.loads((DENSE / "enrollment.json").read_bytes())["seed"]
    for case in ["small", "dense"]:
        stage = Path("small" if case == "small" else "stage")
        config = stage / "config"
        if case == "small":
            kit = Path("src/prover/examples/target_small_f2_roomy")
            config.mkdir(parents=True)
            for name in ["policy.txt", "KL.bin"]:
                shutil.copyfile(kit / name, config / name)
            shutil.copyfile(kit / "own_choices.req", stage / "example.req")
            shutil.copyfile(Path("src") / seed["path"], stage / "public-seed.bin")
            manifest = {}
        else:
            manifest = {
                n: h
                for h, n in (
                    line.split() for line in (stage / "expected.sha256").read_text().splitlines()
                )
            }
        pins = layout(case, Path("src"), config, Path("src/bin/cp_verify"))
        manifest.update({"config/" + name: h for name, h in pins["configuration"].items()})
        manifest["example.req"] = pins["request_sha256"]
        manifest["public-seed.bin"] = seed["sha256"]
        (stage / "expected.sha256").write_text("".join(f"{h}  {n}\n" for n, h in manifest.items()))
        (stage / "caller-id").write_text(pins["commitment_id"] + "\n")


if __name__ == "__main__":
    {"laya": laya, "source": source, "inputs": inputs, "patch": patch_readout, "hp21": hp21}[
        sys.argv[1]
    ]()
