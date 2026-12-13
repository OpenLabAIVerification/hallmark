.PHONY: demo-web demo-tui check-demo e2e e2e-llm benchmark-llm-gpu e2e-composed verify-llm verify-flashprove verify-flashprove-tinyllama verify-flashprove-tinyllama-answer verify-flashprove-tinyllama-request verify-flashprove-tinyllama-proof e2e-flashprove e2e-flashprove-tinyllama compare-provers check check-train check-llm check-guard check-comparison check-conformance check-spec check-admission test package-check package-check-train package-check-guard package-check-comparison smoke docs docs-serve

check:
	uv lock --check
	uv run --locked ruff check .
	uv run --locked ruff format --check .
	uv run --locked mypy
	uv run --locked pytest
	$(MAKE) check-spec
	$(MAKE) check-conformance
	$(MAKE) check-admission

docs:
	uv run --locked --project website python scripts/build_docs.py

docs-serve:
	uv run --locked --project website python scripts/build_docs.py --serve

e2e:
	uv run --locked --python 3.12.12 --extra train python scripts/run_circle_e2e.py $(if $(CLASSIFIER_RUN),--classifier-run "$(CLASSIFIER_RUN)")

.PHONY: circle-build
circle-build:
	cargo +nightly-2025-07-14 build --manifest-path research/probes/circle/Cargo.toml --locked --release --features prover --bin circle-prove -j 4
	cargo +nightly-2025-07-14 build --manifest-path research/probes/circle/Cargo.toml --locked --release --no-default-features --bin circle-verify -j 4

e2e-llm:
	uv run --locked --python 3.12.12 --extra llm python scripts/run_llm_e2e.py --max-cost-usd 2.50

benchmark-llm-gpu:
	uv run --locked --python 3.12.12 --extra llm python scripts/run_llm_gpu.py --llm-run "$(LLM_RUN)" --credit-balance-usd "$(GPU_CREDIT_BALANCE_USD)" --max-cost-usd 5.00 $(if $(GPU_BUILD_RUN),--build-run "$(GPU_BUILD_RUN)")

e2e-composed:
	uv run --locked --python 3.12.12 --extra train --extra llm python scripts/run_circle_composed.py $(if $(LLM_RUN),--llm-run "$(LLM_RUN)") $(if $(CLASSIFIER_RUN),--classifier-run "$(CLASSIFIER_RUN)") $(if $(filter flashprove,$(LLM_BACKEND)),--llm-backend flashprove --flashprove-case "$(FLASHPROVE_TINYLLAMA_CASE)")

verify-llm:
	uv run --locked --python 3.12.12 python scripts/verify_llm.py --run "$(LLM_RUN)"

verify-flashprove:
	uv run --locked --python 3.12.12 python scripts/flashprove.py

verify-flashprove-tinyllama:
	uv run --locked --python 3.12.12 python scripts/flashprove_tinyllama.py

verify-flashprove-tinyllama-answer:
	uv run --locked --python 3.12.12 python scripts/flashprove_tinyllama_answer.py

verify-flashprove-tinyllama-request:
	uv run --locked --python 3.12.12 python scripts/flashprove_tinyllama_request.py

verify-flashprove-tinyllama-proof:
	uv run --locked --python 3.12.12 python scripts/flashprove_tinyllama_proof.py --case "$(FLASHPROVE_TINYLLAMA_CASE)"

e2e-flashprove-tinyllama:
	uv run --locked --python 3.12.12 python scripts/run_flashprove_tinyllama_gpu.py --credit-balance-usd "$(GPU_CREDIT_BALANCE_USD)" --max-cost-usd "$(or $(GPU_MAX_COST_USD),3.00)" --build "$(FLASHPROVE_TINYLLAMA_BUILD)" --gguf "$(FLASHPROVE_TINYLLAMA_GGUF)"

e2e-flashprove:
	uv run --locked --python 3.12.12 --extra llm python scripts/run_flashprove_gpu.py --credit-balance-usd "$(GPU_CREDIT_BALANCE_USD)" --max-cost-usd 3.50 $(if $(FLASHPROVE_BUILD_RUN),--build-run "$(FLASHPROVE_BUILD_RUN)")

compare-provers:
	uv run --locked --python 3.12.12 python scripts/compare_provers.py --flashprove-run "$(FLASHPROVE_RUN)"

check-admission:
	uv run --locked python scripts/check_admission.py

check-spec:
	uv run --locked python scripts/check_spec.py

check-conformance:
	uv run --locked python scripts/check_conformance.py --corpus tests/vectors/v1/corpus.json --expected-corpus "$$(cat tests/vectors/v1/corpus.id)" --software-only --self-test

test:
	uv run --locked pytest

check-train:
	OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 uv run --locked --extra train pytest -m train --require-train

check-llm:
	HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 uv run --locked --extra llm pytest tests/test_llm_e2e.py tests/test_sash_response.py

check-guard:
	OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 uv run --locked --extra guard python scripts/check_guard.py
	OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 uv run --locked --extra guard pytest tests/test_guard.py

check-comparison:
	OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 uv run --locked --extra train --extra guard python scripts/check_comparison_run.py
	OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 uv run --locked --extra train --extra guard pytest tests/test_comparison_run.py

smoke:
	uv run --locked hallmark validate-data fixtures/smoke.jsonl

package-check:
	uv run --locked python scripts/reproduce_package.py

package-check-train:
	uv run --locked python scripts/reproduce_package.py --train

package-check-guard:
	uv run --locked python scripts/reproduce_package.py --guard

package-check-comparison:
	uv run --locked python scripts/reproduce_package.py --train --guard

demo-web:
	uv run --locked --project apps --no-dev hallmark-demo web

demo-tui:
	uv run --locked --project apps --no-dev hallmark-demo tui

check-demo:
	uv run --locked --project apps ruff check apps
	uv run --locked --project apps ruff format --check apps
	uv run --locked --project apps pytest apps/tests

.PHONY: e2e-zkprobe
e2e-zkprobe:
	uv run --locked --python 3.12.12 python scripts/run_zkprobe.py

.PHONY: stage-flashprove-slurm e2e-flashprove-slurm e2e-flashprove-readout e2e-flashprove-paired verify-flashprove-readout
stage-flashprove-slurm:
	uv run --locked --python 3.12.12 python scripts/stage_flashprove_slurm.py

e2e-flashprove-slurm: PROFILE=dense
e2e-flashprove-readout: PROFILE=hp21
e2e-flashprove-paired: PROFILE=paired
e2e-flashprove-slurm e2e-flashprove-readout e2e-flashprove-paired:
	sha256sum --strict --quiet -c stage.sha256
	bash research/probes/flashprove/slurm/run.sh "$(PROFILE)"

verify-flashprove-readout:
	uv run --locked --python 3.12.12 python scripts/flashprove_readout.py --cases "$(FLASHPROVE_READOUT_CASES)"

.PHONY: verify-flashprove-laya stage-flashprove-laya e2e-flashprove-laya
verify-flashprove-laya stage-flashprove-laya:
	uv run --locked --python 3.12.12 --extra guard python scripts/flashprove_laya.py $(if $(filter stage-flashprove-laya,$@),--stage) $(if $(LAYA_MODEL),--model "$(LAYA_MODEL)") $(if $(LAYA_PROOF),--proof "$(LAYA_PROOF)")

e2e-flashprove-laya:
	sha256sum --strict --quiet -c stage.sha256
	bash research/probes/flashprove/laya/run.sh

.PHONY: benchmark-ai-rd
benchmark-ai-rd:
	OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 RAYON_NUM_THREADS=4 uv run --locked --python 3.12.12 --extra guard --extra train python scripts/ai_rd_benchmark.py $(if $(LAYA_MODEL),--model "$(LAYA_MODEL)") $(if $(FIT_ONLY),--fit-only)

.PHONY: prove-ai-rd
prove-ai-rd: circle-build
	OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 RAYON_NUM_THREADS=4 uv run --locked --python 3.12.12 --extra guard --extra train python scripts/prove_screening.py $(if $(LAYA_MODEL),--model "$(LAYA_MODEL)") $(if $(AI_RD_RUN),--heads "$(AI_RD_RUN)")

.PHONY: stage-sash-controls e2e-sash-controls stage-sash-pause verify-sash-pause
stage-sash-controls:
	uv run --locked --python 3.12.12 python scripts/stage_sash_slurm.py

e2e-sash-controls:
	sha256sum --strict --quiet -c stage.sha256
	bash research/probes/sash/slurm/run.sh

stage-sash-pause:
	uv run --locked --python 3.12.12 python scripts/sash_pause.py --stage

verify-sash-pause:
	uv run --locked --python 3.12.12 python scripts/sash_pause.py --verify "$(SASH_CALLER)" "$(SASH_RESULTS)"

.PHONY: e2e-controls e2e-pause-controls
e2e-controls e2e-pause-controls: circle-build
	OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 RAYON_NUM_THREADS=4 uv run --locked --python 3.12.12 --extra guard --extra train python scripts/run_controls.py $(if $(filter e2e-pause-controls,$@),--pause)
