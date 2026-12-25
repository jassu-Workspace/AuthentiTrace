"""Generate the standalone notebook from the exact version-controlled training sources."""
import argparse
import hashlib
import json
import textwrap
from pathlib import Path


def build(destination, *, v2=False, v3=False):
    v2 = v2 or v3
    directory = Path(__file__).resolve().parent
    modules = {p.name: p.read_text(encoding="utf-8") for p in sorted(directory.glob("*.py")) if p.name != "build_notebook.py"}
    modules["sources.json"] = (directory / "sources.json").read_text()
    hashes = {name: hashlib.sha256(source.encode()).hexdigest() for name, source in modules.items()}
    cells = []

    def markdown(source):
        cells.append({"cell_type": "markdown", "metadata": {}, "source": textwrap.dedent(source).strip().splitlines(True)})

    def code(source, role=None):
        cells.append({"cell_type": "code", "execution_count": None, "metadata": {"authentitrace_role": role} if role else {},
                      "outputs": [], "source": textwrap.dedent(source).strip().splitlines(True)})

    if v3:
        markdown("""
        # AuthentiTrace V3 • Detect content manipulation and AI generation

        Attach the original V1 Kaggle output containing best.pt and best.pt.sha256 using Add Input.
        Select two T4 GPUs, enable Internet and run all cells in a fresh private session.
        This notebook transfers the V1 weights and starts a new optimizer. No V2 output is needed.

        **Routine brightness, resize and JPEG changes count as real on photographs.**
        Manipulated or generated content stays positive after the same processing.
        The binary model cannot locate altered pixels or identify a specific editing tool.
        Training reserves the last 45 minutes of a five-hour budget for evaluation and export.
        Download speed and hardware affect completion. This research model remains experimental.
        """)
    elif v2:
        markdown("""
        # AuthentiTrace V2 • fine-tune your V1 best.pt

        In **Add Input**, attach the saved V1 notebook output containing **best.pt** and **best.pt.sha256**.
        Use a private session with Internet and **GPU T4 ×2**, then select **Run All**.
        The inference ZIP alone cannot initialize training. V1 files remain read-only.

        The notebook recreates the original 200,000-image manifest. A changed digest stops training.
        Both GPUs fine-tune all 293,128,194 parameters from the V1 checkpoint at 512×512.
        Two epochs use a new optimizer at 2e-6. The five-hour target reserves 45 minutes for evaluation and export.
        Runtime and accuracy depend on the session. This experiment reuses V1 test data and requires independent validation.
        """)
    else:
        markdown("""
    # AuthentiTrace • 200,000 images at 512×512 on T4 ×2

    Select **GPU T4 ×2**, enable **Internet**, and click **Run All** in a fresh Kaggle session.
    No source checkout, API token, dataset attachments or annotation CSVs are required for the automatic sample.
    Keep the notebook and outputs private. Check each source's research and redistribution terms.

    The classifier fine-tunes **293,128,194 parameters**. It keeps 23 pretrained ViT-L/32 blocks,
    interpolates spatial embeddings to 512×512 and learns a binary head. All layers train jointly.
    Increasing resolution cannot restore missing detail. Larger models can still overfit.

    The five-hour target includes downloads. Training reserves the last 45 minutes for evaluation and export.
    Runtime, accuracy and GPU utilization depend on the actual session. No hard deadline is guaranteed.
    A synthetic benchmark cannot certify real-world edits. Automatic exports remain experimental.
    """)
    code("""
    import time
    started_at = time.time()
    import json
    import os
    import platform
    import subprocess
    import sys
    from pathlib import Path

    WORKSPACE = Path('/kaggle/working/authentitrace-code')
    EXPERIMENT = Path('/kaggle/working/authentitrace-200k-run')
    DATA = Path('/tmp/authentitrace-200k')
    train_until = started_at + 5 * 3600 - 45 * 60
    os.environ['AUTHENTITRACE_TRAIN_UNTIL'] = str(train_until)
    os.environ['OMP_NUM_THREADS'] = '1'
    os.environ['MKL_NUM_THREADS'] = '1'
    ARTIFACTS = EXPERIMENT / 'artifacts'
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    print('Python:', platform.python_version())
    """)
    if v3:
        code("""
        EXPERIMENT = Path('/kaggle/working/authentitrace-v3-run')
        DATA = Path('/tmp/authentitrace-v3')
        ARTIFACTS = EXPERIMENT / 'artifacts'
        """)
    elif v2:
        code("""
        EXPERIMENT = Path('/kaggle/working/authentitrace-v2-run')
        DATA = Path('/tmp/authentitrace-v2')
        ARTIFACTS = EXPERIMENT / 'artifacts'
        """)
    bundle = ("from pathlib import Path\nimport hashlib\nimport json\n"
              + "BUNDLED_SOURCES = " + repr(modules) + "\n"
              + "SOURCE_HASHES = " + repr(hashes) + "\n"
              + "package = Path(WORKSPACE) / 'training'\npackage.mkdir(parents=True, exist_ok=True)\n"
              + "for name, source in BUNDLED_SOURCES.items():\n"
              + "    if hashlib.sha256(source.encode()).hexdigest() != SOURCE_HASHES[name]:\n"
              + "        raise RuntimeError('Bundled source integrity check failed')\n"
              + "    (package / name).write_text(source, encoding='utf-8')\n"
              + "print('Verified and installed', len(BUNDLED_SOURCES), 'bundled files')\n")
    code(bundle, "source_bundle")
    markdown("""
    ## Dependencies and hardware
    Keep Kaggle's CUDA build of PyTorch and torchvision. Data preparation runs in a fresh Python process.
    The large model and optimizer run once per GPU. Memory does not pool between devices.
    """)
    code("""
    import shutil
    import torch
    import torchvision

    shared = Path('/tmp').stat().st_dev == EXPERIMENT.parent.stat().st_dev
    if shutil.disk_usage('/kaggle/working').free < 16 * 2**30 or shutil.disk_usage('/tmp').free < (48 if shared else 32) * 2**30:
        raise RuntimeError('Start with a clean session and free disk space for data and checkpoints.')
    packages = ['onnx==1.22.0', 'onnxruntime==1.28.0', 'pyarrow>=16', 'requests>=2.32', 'Pillow>=11']
    subprocess.run([sys.executable, '-m', 'pip', 'install', '--quiet', *packages], check=True)
    import importlib.util
    if not importlib.util.find_spec('cv2'):
        subprocess.run([sys.executable, '-m', 'pip', 'install', '--quiet', 'opencv-python-headless'], check=True)
    if tuple(int(p) for p in torch.__version__.split('+')[0].split('.')[:2]) < (2, 6):
        raise RuntimeError('Use a Kaggle image with torch >= 2.6 and its matching torchvision build')
    if not torch.cuda.is_available() or torch.cuda.device_count() != 2:
        raise RuntimeError('Select GPU T4 x2; two CUDA devices are required')
    subprocess.run(['nvidia-smi'], check=True)
    print('torch', torch.__version__, 'torchvision', torchvision.__version__)
    for index in range(2):
        props = torch.cuda.get_device_properties(index)
        print(index, props.name, 'VRAM GiB:', round(props.total_memory / 2**30, 2))
    sys.path.insert(0, str(WORKSPACE))
    os.environ['PYTHONPATH'] = str(WORKSPACE) + os.pathsep + os.environ.get('PYTHONPATH', '')
    """)
    if v2:
        code("""
        from training.v2 import find_parent
        from training.data import digest_file
        PARENT = find_parent(Path('/kaggle/input'))
        if digest_file(PARENT) != PARENT.with_suffix('.pt.sha256').read_text().strip():
            raise ValueError('V1 best.pt failed its checksum. Attach the matching checkpoint and sidecar.')
        print('V1 checkpoint:', PARENT)
        """)
    if v3:
        markdown("""
        ## Larger training pool and external evaluation

        Rebuild the V1 manifest to verify checkpoint provenance. Exclude its test rows and keep about one quarter of the synthetic content edits.
        Add COCO photographs, unused faces, [CASIAv1](https://huggingface.co/datasets/ThaneJoss/CASIAv1),
        [RealVisXL](https://huggingface.co/datasets/bitmind/realvis-xl) and [MagicBrush](https://huggingface.co/datasets/osunlp/MagicBrush) to training.
        MagicBrush supplies generative edits together with their untouched photographs. About 30% of its photographs, with their edits, go to validation and calibration.

        The final test uses only sources that training never sees:

        | Source | Tests |
        |---|---|
        | [Columbia](https://huggingface.co/datasets/ThaneJoss/Columbia) | 183 photographs, 180 splices |
        | [COVERAGE](https://huggingface.co/datasets/ThaneJoss/COVERAGE) | 100 photographs, 100 copy-move edits |
        | [NIST16](https://huggingface.co/datasets/ThaneJoss/NIST16) | 876 photographs, 564 edits of unlabeled type |
        | [Face swaps](https://huggingface.co/datasets/bitmind/face-swap) | Up to 1,200 swaps, no matching photographs |
        | [FLUX](https://huggingface.co/datasets/bitmind/MS-COCO-unique___FLUX.1-dev) | Up to 1,200 generated images |

        **Not tested independently:** face morphing, retouching and generative fill. Do not claim them as proven.
        Decoding, duplicate and near-duplicate checks can lower these counts. They cannot detect every crop, donor or reused identity.
        Use these datasets only under their source terms. Keep research outputs private.
        """)
        code("""
        from training.data import atomic_json
        from training.finish import GATES
        from training.train import validate_config
        EXPERIMENT.mkdir(parents=True,exist_ok=True)
        subprocess.run([sys.executable, '-m', 'training.v3', str(DATA)], cwd=WORKSPACE, check=True)
        for filename in ('dataset-lock.json','coverage.json','donors.json'):
            shutil.copyfile(DATA / filename, EXPERIMENT / filename)
        print((DATA/'coverage.json').read_text())
        TRAIN_CONFIG = validate_config(dict(v2=True, v3=True, pretrained=False, cover_all=True,
            base_digest=json.loads((DATA/'base/dataset-lock.json').read_text())['digest'],
            architecture='vit_l32_23', input_size=512, epochs=2, batch_per_gpu=4, accumulation=4,
            learning_rate=1e-6, weight_decay=.02, num_workers=1))
        atomic_json(EXPERIMENT/'train-config.json',TRAIN_CONFIG)
        atomic_json(EXPERIMENT/'gates.json',GATES)
        """)
        markdown("""
        ## Two-GPU fine-tuning

        20% of training draws use mild random low light, blur or repeated JPEG saves.
        The final stress test uses harsher fixed settings that training never applies. These simulations do not measure a specific platform.

        Train with JPEG quality 50–95, downscaling, crops, flips, mild blur, noise and exposure changes.
        Each epoch shuffles all training rows with minimal batch padding. Loss balances categories and uses 0.05 smoothing.
        No image counts more than ten times another image of the same class.
        Backbone and head peak learning rates are 1e-6 and 2e-5. Warm up for 10% of updates before cosine decay.
        Select the lowest class-balanced validation NLL. Compare validation AUC across epochs.
        """)
        code("""
        if time.time() >= train_until:
            raise RuntimeError('Preparation exhausted the training window')
        subprocess.run([sys.executable,'-m','torch.distributed.run','--standalone','--nproc_per_node=2',
                        '-m','training.train','--init-from',str(PARENT),'--manifest',str(DATA/'manifest.json'),
                        '--config',str(EXPERIMENT/'train-config.json'),'--output',str(EXPERIMENT/'checkpoints')],
                       cwd=WORKSPACE,check=True)
        """)
    else:
        markdown("""
        ## Public data and donor records

        Download selected training shards from [140k Real and Fake Faces](https://huggingface.co/datasets/TheKernel01/140k-Real-and-Fake-Faces),
        [MS COCO](https://huggingface.co/datasets/bitmind/MS-COCO-unique) and
        [SDXL](https://huggingface.co/datasets/bitmind/stable-diffusion-xl). Each file has a pinned revision and checksum.
        [IMD2020](https://huggingface.co/datasets/ThaneJoss/IMD2020) contributes 1,800 real-world edits and 200 photographs.
        The remaining sources supply 28,000 photographic faces, 5,000 COCO photographs, 20,000 StyleGAN and 4,000 SDXL images.
        The notebook generates 141,000 controlled edits. It checks for **200,000 distinct decoded images** across all splits.
        Four download workers overlap Parquet preparation. The temporary shard cache is released before edit generation.
        Photographic labels do not guarantee untouched originals.

        Up to four CPU workers create brightness, resize, JPEG, copy-move, splice and inpaint examples.
        Aligned face pairs also provide simple blends, masked face composites and smoothing as research proxies.
        Donor records track source files, not verified identities. Duplicate pixels and all known donors share a split.
        The sample does not download restricted benchmarks or reproduce their official donor annotations.
        """)
        code("""
        from training.data import atomic_json
        from training.finish import GATES
        from training.train import validate_config
        EXPERIMENT.mkdir(parents=True, exist_ok=True)
        TRAIN_CONFIG = validate_config({
            'cover_all': True, 'architecture': 'vit_l32_23', 'input_size': 512, 'epochs': 3,
            'batch_per_gpu': 4, 'accumulation': 4, 'num_workers': 1,
            'learning_rate': 1e-5, 'weight_decay': 0.05, 'seed': 1337,
        })
        """)
        if v2:
            code("""
            TRAIN_CONFIG = validate_config({**TRAIN_CONFIG, 'v2': True, 'pretrained': False,
                                            'epochs': 2, 'learning_rate': 2e-6, 'weight_decay': 0.02})
            """)
        code("""
        atomic_json(EXPERIMENT / 'train-config.json', TRAIN_CONFIG)
        atomic_json(EXPERIMENT / 'gates.json', GATES)
        subprocess.run([sys.executable, '-m', 'training.automatic', str(DATA)], cwd=WORKSPACE, check=True)
        for filename in ('dataset-lock.json', 'coverage.json', 'donors.json'):
            shutil.copyfile(DATA / filename, EXPERIMENT / filename)
        coverage = json.loads((DATA / 'coverage.json').read_text())
        totals = {key: sum(values.values()) for key, values in coverage.items()}
        if sum(totals.values()) != 200_000:
            raise RuntimeError('Expected 200,000 images across four partitions')
        print(json.dumps(coverage, indent=2), totals)
        seconds = train_until - time.time()
        if seconds <= 0:
            raise RuntimeError('Data preparation consumed the training window. Retain cached inputs for a new session.')
        print('Minutes remaining before evaluation reserve:', round(seconds / 60, 1))
        """)
        if v2:
            markdown("""
            ## Targeted full-model fine-tuning

            Each training photograph outside IMD2020 receives an additional brightness variant on demand.
            Factors range from 0.75 to 1.25. Existing brightness edits stay in the sample.
            IMD originals and manipulations receive equal total loss weight within that source.
            The model also sees all remaining categories. Validation, calibration and test samples remain unchanged.
            The checkpoint score combines 60% macro loss, 20% brightness loss and 20% class-balanced IMD loss.
            Lower scores win. V1 remains the fallback when neither epoch improves this score.
            Logs update every 250 optimizer steps. A partial epoch can occur when the session approaches the export reserve.
            """)
        else:
            markdown("""
        ## Joint training on both GPUs
        One distributed job trains all categories from the start. Each complete epoch covers the shuffled training partition once, with final batch padding.
        Loss weights balance originals against edits and give each edit category equal weight.
        Both GPUs validate and score held-out examples. Only the coordinator writes checkpoints.
        Every epoch saves full-state `last.pt`, best-validation `best.pt`, their SHA-256 sidecars, and `history.json`.
        The schedule updates all backbone parameters jointly. There is no capability-by-capability training ladder.
        Each rank caps PyTorch allocator memory at 80% of its GPU. CUDA context and NCCL add overhead.
        FP16, shared gradient buckets and accumulation give an effective batch of 32. CPU parallelism is bounded.
        Host RAM targets 24 GiB through streaming and small worker counts. This is not an OS memory limit.
        Check history.json for throughput, peak reserved memory, checkpoint selection and any partial epoch.
        Resume requires the original configuration, world size, locked data, and checkpoint hash sidecar.
        """)
        code("""
        command = [sys.executable, '-m', 'torch.distributed.run', '--standalone', '--nnodes=1', '--nproc_per_node=2',
                   '-m', 'training.train', '--config', str(EXPERIMENT / 'train-config.json'),
                   '--manifest', str(DATA / 'manifest.json'), '--output', str(EXPERIMENT / 'checkpoints')]
        """)
        if v2:
            code("""
            command.extend(['--init-from', str(PARENT)])
            """)
        else:
            code("""
            RESUME_CHECKPOINT = None
            if RESUME_CHECKPOINT is not None:
                command.extend(['--resume', str(RESUME_CHECKPOINT)])
            """)
        code("""
        subprocess.run(command, cwd=WORKSPACE, check=True)
        """)
    markdown("""
    ## Calibration, final evaluation, and ONNX export
    Validation loss selects the weights. Calibration uses a separate split. Transfer training fits a positive slope and an offset.
    Thresholds are selected on validation with per-subtype Wilson confidence bounds.
    The final test is claimed once for this experiment. An interrupted export can run again with the same checkpoint and data.
    A finished export or a different checkpoint is refused; retain the report.
    Do not change a model or thresholds after seeing the test and keep calling that same test an unbiased result.

    Export always records failures honestly. A failed gate yields an **experimental** ONNX artifact with zero legacy fusion weight.
    The OpenAI-compatible endpoint refuses experimental artifacts. Passing this research gate is not certification of production readiness.
    Latency, external data, deployment load, model drift and the existing full-pipeline fusion still need their own validation.
    """)
    code("""
    subprocess.run([sys.executable, '-m', 'training.finish', '--checkpoint', str(EXPERIMENT / 'checkpoints' / 'best.pt'),
                    '--manifest', str(DATA / 'manifest.json'), '--output', str(ARTIFACTS),
                    '--gates', str(EXPERIMENT / 'gates.json')], cwd=WORKSPACE, check=True)
    report = json.loads((ARTIFACTS / 'test-report.json').read_text())
    sidecar = json.loads((ARTIFACTS / 'detector.json').read_text())
    print('Release status:', sidecar['release_status'])
    print('Gate failures:', report['gate_failures'])
    print('Test sources:', list(report['by_source']))
    print(json.dumps(report['overall'], indent=2))
    for subtype, metrics in report['by_subtype'].items():
        print(subtype, json.dumps({k: metrics[k] for k in ['n', 'recall_fake', 'false_approval_rate', 'manual_review_rate']}))
    """)
    if v3:
        markdown("""
        ## Read the V3 release result

        V3 is **validated** only when every tested category passes its error limits and real photographs also pass all three stress tests.
        The sidecar lists `unproven_categories`. The API repeats that list with each result.
        """)
        code("""
        print('Not independently tested:', sidecar['unproven_categories'])
        for source, metrics in report['by_source'].items():
            print(source, {key:metrics[key] for key in ['n','accuracy_at_half','roc_auc_fake','ece']})
        development = json.loads((ARTIFACTS/'development-metrics.json').read_text())
        for cat in ['brightness','resize','recompression']:
            print(cat,'validation false alarm rate',development['by_subtype'][cat]['false_alarm_rate'])
        magic = development['by_source']['osunlp/MagicBrush']
        print('Generative edits, validation only:', {k:magic[k] for k in ('real_n','fake_n','recall_fake','false_alarm_rate','roc_auc_fake')})
        print('Do not compare V3 pooled accuracy directly with V1. Labels and test sources changed.')
        for condition, summary in report['stress_tests'].items():
            print(condition, {k:summary['overall'][k] for k in ('accuracy_at_half','roc_auc_fake','false_alarm_rate','false_alarm_upper95','ece')})
        """)
    elif v2:
        code("""
        imd = report['by_source']['ThaneJoss/IMD2020']
        print('Selected weights:', report['selected_weights'], 'V2 epoch:', report['selected_v2_epoch'])
        print('Development comparison on the reused split. V1 values come from the original Kaggle run.')
        for metric, old, new in [
            ('Brightness recall', .43658536585365854, report['by_subtype']['brightness']['recall_fake']),
            ('IMD accuracy', .8061224489795918, imd['accuracy_at_half']),
            ('IMD ROC AUC', .5877551020408164, imd['roc_auc_fake']),
            ('IMD original false alarm rate (lower is better)', .42857142857142855, imd['false_alarm_rate']),
            ('ECE (lower is better)', .07450602210591101, report['overall']['ece']),
            ('Overall accuracy', .9038971434288859, report['overall']['accuracy_at_half'])]:
            print(f'{metric}: V1 {old:.2%}, V2 {new:.2%}, change {100*(new-old):+.2f} percentage points')
        """)
    code("""
    import zipfile
    archive = EXPERIMENT / ('authentitrace-v3-model-bundle.zip' if TRAIN_CONFIG['v3'] else 'authentitrace-v2-model-bundle.zip' if TRAIN_CONFIG['v2'] else 'authentitrace-model-bundle.zip')
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_STORED) as bundle:
        for path in sorted(ARTIFACTS.iterdir()):
            if path.is_file() and path.name != 'test-predictions.json':
                bundle.write(path, path.name)
        for name in ('dataset-lock.json', 'coverage.json', 'donors.json'):
            bundle.write(EXPERIMENT / name, name)
        bundle.write(EXPERIMENT / 'train-config.json', 'train-config.json')
        bundle.write(EXPERIMENT / 'checkpoints' / 'history.json', 'history.json')
    print('Download bundle:', archive, 'Elapsed hours:', round((time.time()-started_at)/3600, 2))
    print('Save checkpoints and their SHA-256 sidecars separately before the session expires.')
    """)
    markdown("""
    ## AuthentiTrace deployment and OpenAI-compatible API
    Only externally reviewed and validated artifacts should be served. The automatic proxy benchmark stays experimental.
    Copy `detector.onnx` and `detector.json` together to the backend host.
    Set `IMAGE_MODEL_PATH` to its absolute path and configure `API_KEYS` and `REQUIRE_API_KEYS=true`.
    Restart the API and workers. `/v1/models` advertises only validated artifacts.
    Use `OpenAI(base_url='https://YOUR_HOST/v1', api_key=YOUR_AUTHENTITRACE_KEY)`.
    Send one base64 PNG/JPEG/WebP image to `/v1/chat/completions` with model `authentitrace-image`.
    The assistant content is fixed JSON with calibrated original/altered scores, decision, report ID and ledger hash.
    No LLM or paid OpenAI call is involved. Prompts do not change the classifier.
    Streaming, tools, remote URLs and multiple images are intentionally unsupported.
    Legacy `/api/v1` heuristic fusion keeps zero model weight until separately measured; the new endpoint uses the calibrated model directly.
    """)
    code("""
    # Run on your own API client after deploying a validated artifact; this cell makes no request.
    import base64
    def openai_request_for_file(path):
        path = Path(path)
        mime = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp'}[path.suffix.lower()]
        encoded = base64.b64encode(path.read_bytes()).decode('ascii')
        return {'model': 'authentitrace-image', 'stream': False,
                'response_format': {'type': 'json_object'},
                'messages': [{'role': 'user', 'content': [
                    {'type': 'text', 'text': 'Analyze this image.'},
                    {'type': 'image_url', 'image_url': {'url': f'data:{mime};base64,{encoded}'}}]}]}
    print('API: POST /v1/chat/completions; Authorization: Bearer <your AuthentiTrace API key>')
    """)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    notebook = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                 "language_info": {"name": "python", "version": "3.12"},
                 "kaggle": {"accelerator": "gpu", "isGpuEnabled": True, "isInternetEnabled": True}},
                "nbformat": 4, "nbformat_minor": 5}
    for i, cell in enumerate(cells):
        cell["id"] = f"authentitrace-{i:02}"
    destination.write_text(json.dumps(notebook, indent=1) + "\n", encoding="utf-8")
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path(__file__).parents[3] / "notebooks" / "AuthentiTrace_T4x2.ipynb")
    args = parser.parse_args()
    build(args.output)
    build(args.output.with_name("AuthentiTrace_V2_T4x2.ipynb"), v2=True)
    build(args.output.with_name("AuthentiTrace_V3_T4x2.ipynb"), v3=True)
